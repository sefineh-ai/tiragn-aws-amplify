# Tiragn architecture decisions

Every component outside Amplify needs a written reason here (CLAUDE.md). Full requirements: `SRS.md` (v1.1).

## Regions

| Part | Region | Reason |
| --- | --- | --- |
| Amplify app (hosting, managed Postgres, sign-in), API Lambda, SQS, EventBridge Scheduler, S3, SES | eu-north-1 (Stockholm) | Our AWS Organization's SCP limits the account to eu-north-1. Verified 2026-12-07 that Amplify Gen 3 works there. |
| AWS HealthImaging data store (not used: SCP denies it; Orthanc on EC2 instead) | eu-west-1 (Ireland) | HealthImaging has no endpoint in eu-north-1 (verified 2026-12-07). Ireland is the nearest region that offers it. The DICOMweb proxy Lambda stays in eu-north-1 and signs SigV4 requests for eu-west-1; the browser never calls HealthImaging. |

## Sign-in: Amplify Gen 3 sign-in (not Cognito)

Amplify Gen 3, the Amplify generation with managed PostgreSQL, has its own sign-in service; it has no Cognito groups or triggers. Decision (2026-12-07):
- Roles (`patient`, `physician`, `radiologist`, `admin`) live in `public.users`, created by first-sign-in onboarding (`POST /me/onboarding`, FR-AUTH-08).
- FastAPI verifies the sign-in JWT against the backend's `/auth/jwks` (signature, `exp`, `iss`, `aud`, `email_verified`) and loads role and status from Postgres on every request. Verified on the local stack 2026-12-07: **ES256** (EC P-256, `kid` in header), 15-minute lifetime, `iss` = `aud` = the backend URL, claims `sub, email, email_verified, name, role, sid, iat, exp`.
- Optional TOTP for every user via the sign-in `twoFactor` plugin, turned on or off in Settings (FR-AUTH-05).

## Outside Amplify, with reasons

| Component | Why not on Amplify |
| --- | --- |
| FastAPI on Lambda + API Gateway (HTTP API) | Amplify Gen 3 backend provides Postgres, sign-in and a PostgREST Data API, but no custom server functions for our business rules (atomic claims, presigned multipart uploads, SigV4 calls). |
| DICOMweb proxy Lambda (response streaming) | Must stream large DICOM responses and sign HealthImaging requests with an IAM role. |
| API Gateway WebSocket API | The Gen 3 backend has no WebSockets or realtime subscriptions (`backend-available.md`). |
| EventBridge Scheduler | The Gen 3 backend has no cron or scheduled jobs; escalation must fire at the exact minute. |
| SQS + Lambda workers | Background ingestion, PDF and notification jobs with dead-letter queues. |
| Orthanc on one EC2 instance (`infra/lib/orthanc.ts`) | Amplify has no imaging store, and AWS HealthImaging is denied by our organization's SCP (checked 2026-12-07). Decision 2026-12-07: Orthanc on a free-tier `t4g.small` in eu-north-1, encrypted EBS, behind Caddy (TLS, only `/dicom-web/*` exposed) with basic auth whose password is in SSM Parameter Store. The browser never reaches it: only the DICOMweb proxy Lambda (per-case access check) and the ingest Lambda call it. This is the one always-on server; it replaces HealthImaging if the SCP exemption is granted (the code supports both by configuration). |
| Amazon S3 | The Gen 3 CLI has no storage commands; an existing bucket is connected with the `s3` integration. |
| Amazon SES (domain `tiragn.com.et`, sender `verify@tiragn.com.et`) | The Gen 3 backend sends only its own sign-in email; report-ready and critical-result email comes from our notify worker. |

## How FastAPI reaches the Amplify database

Through the branch's Postgres relay, with a token minted from the Lambda's IAM role (`amplifygen3:Connect` on the branch, `signin:CreateOAuth2Token` on the `amplifygen3.amazonaws.com` service principal). It connects as `amplify_admin`, which bypasses RLS, so FastAPI's per-case access check (FR-SEC-01/02) is the gate for every API path. Verified 2026-12-07: boto3's `signin` client mints the token (`create_oauth2_token_with_iam`), and the API's engine logs in to the preview relay with `sslmode=verify-full`.

## Where the AWS resources are defined

`infra/` (AWS CDK, TypeScript): one stack per Amplify environment (`Tiragn-preview`, `Tiragn-production`). `infra/scripts/cdk.sh <env> deploy` reads the Amplify branch, relay host, sign-in URL, site URL and publishable key from the Amplify CLI and passes them in as context. The file bucket is then connected to the Amplify app with `aws amplifygen3 integration connect s3`, and the API and WebSocket URLs are set as Amplify variables (`TIRAGN_API_URL`, `TIRAGN_WS_URL`) for the frontend build. There are no local stand-ins: development and tests use these AWS resources or moto in tests.

## Two-factor sign-in (FR-AUTH-05)

Two-factor sign-in is optional for every role (decision of 2026-12-08). Each person turns it on in Settings (password, then scan the QR code and confirm a code) and can turn it off with their password. When it is on, the sign-in service asks for the code at sign-in, and `POST /reports/{id}/sign` and addenda re-authenticate the radiologist against `/auth/sign-in/email`, which then requires the TOTP code too. When it is off, signing asks for the password only.

## Image viewer

Two viewers share the DICOMweb proxy. **OHIF Viewer v3** (FR-VIEW-01) is the diagnostic viewer for our radiologists and admins: the build downloads the prebuilt `@ohif/app` release (pinned version, SHA-512 checked), drops the AI models, microscopy viewer and service worker, re-bases it to `/ohif/`, and Tiragn's `frontend/ohif/app-config.js` points its only data source at the proxy. It runs in a same-origin iframe; the app hands it the current sign-in token (renewed every minute) and the config adds it to every proxy request, so OHIF never holds AWS or Orthanc credentials. The proxy rewrites nothing: OHIF's `bulkDataURI.transform` sends the image store's own bulk-data links back through the proxy, which allows instance-level `/bulk/<tag>` paths only, and answers open study searches (OHIF's prior-studies lookup by patient ID) with an empty list. The **quick viewer** (QIDO + WADO-RS `/rendered`) stays the default for patients and physicians on phones and slow links.

## Schema migrations

The Gen 3 backend applies only SQL files in `frontend/migrations/` (created with `aws amplifygen3 local migration create`). These replace Alembic as the source of truth for the schema; SQLAlchemy is used as the ORM only. (SRS §2.3 still names Alembic: to be updated.)

## Diagram

![Tiragn architecture](screenshots/architecture.png)

The same picture is in the README. It is drawn as an image rather than a Mermaid block, because some GitHub views (such as the mobile app) cannot render Mermaid.

## Public judge tour (/tour)

Judges rarely sign in and test by themselves, so `/tour` shows Tiragn working end to end with no sign-in, as each role sees it: a referral sent at 2 a.m. in Addis Ababa and reported overnight by our radiologist in the United States (report not yet opened by the referring physician), a case waiting in the queue, ten reported cases by day and by night, and the administrators' dashboard over those cases.

- **Real records, not mock-ups.** The twelve cases are rows in the same database with real images in Orthanc, signed reports with their SHA-256 hashes, and PDFs made by the PDF job. They are marked by `cases.tour_key`. The Ingest Lambda creates them one per run (`aws lambda invoke --payload '{"tour":"seed"}'`, repeated until `remaining` is 0), and running it again changes nothing.
- **Images:** public LIDC-IDRI chest CT (CC BY 3.0, credited in `image-credits.md`), validated and de-identified by the normal ingest code. Reports are generated from the dataset's expert nodule segmentations (`backend/scripts/tour_generate.py`), never invented.
- **Accounts:** one referring physician and four radiologists (two in Ethiopia, two in New York, with shifts that cover all 24 hours in Addis Ababa). They are suspended in Tiragn and banned in sign-in, so nobody can sign in as them and they are never emailed or texted (the PDF job skips tour cases).
- **Isolated from real work:** tour cases never appear in a radiologist's queue, cannot be claimed, never escalate, and are left out of the admin dashboard, the CSV export and the real coverage bar. The sweep keeps the waiting case about 20 minutes old (it has no report, so no signed record changes).
- **Access exception (FR-SEC-02):** the DICOMweb proxy serves a request **without** a token only when the study belongs to a tour case; every other study still needs a signed-in person with access to the case, and a request with a bad token is refused even for tour studies. `GET /api/v1/tour` returns no patient names and no per-radiologist table from the real dashboard.
