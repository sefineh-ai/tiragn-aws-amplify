<div align="center">

<img src="logo/tiragn-logo-600.png" alt="Tiragn" width="240">

# Tiragn · ጥራኝ

### Our radiologists read your scan, day and night.

Tiragn is a teleradiology platform for Ethiopia. A clinic uploads a scan from a browser. Our verified radiologists read it, in Ethiopia during the Ethiopian day and in the United States during the Ethiopian night, and the clinic gets back a signed, tamper-evident report.

**[Live app](https://tiragn.amplify.app)** · **[Take the tour, no sign-in needed](https://tiragn.amplify.app/tour)** · **[Verify a signed report](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A)**

Built with AWS Amplify for the AWS "Amplify your Ideas" competition · Category **#social-good** · [MIT License](LICENSE)

</div>

![Tiragn landing page](docs/screenshots/landing.png)

---

## It is 2 a.m. in Addis Ababa

A patient arrives at a hospital in Addis Ababa with chest pain. The CT scan takes ten minutes. Then everyone waits, because there is no radiologist awake to read it.

> *"Ethiopia's estimated population is around 120 million, yet the radiologist-to-population ratio is alarmingly low at 1:350,000."*
> Mekonen et al., ["Artificial Intelligence in Radiology for Ethiopia"](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/), *Ethiopian Journal of Health Sciences*, 2024.

That is about 350 radiologists for the whole country, and most of them work in a few cities, during the day. The scanners are there, but too few people can read what they produce, so scans wait until morning. A patient with an emergency should not have to wait for the next day.

In New York at that same moment it is 6 p.m., and our radiologists there are on shift.

## What Tiragn does

**Send the Scan, not the patient.** Tiragn links every scan that is waiting to a qualified radiologist who is awake, wherever they are.

| | |
| --- | --- |
| **A clinic needs only a browser** | Physicians and patients upload X-ray, CT or MRI studies from a phone or PC. Uploads are split into parts and **resume after a dropped connection**, so they work on a slow link. |
| **Day and night coverage is built in** | Day cases (08:00 to 20:00 Ethiopian time) go to our radiologists in Ethiopia. Night cases (20:00 to 08:00) go to our radiologists in the United States, where it is still day or evening. A 24-hour coverage bar shows administrators who is on duty each hour. |
| **Emergencies cannot sit unread** | When a case arrives, a timer is set for that exact minute. If nobody claims an emergency case within 10 minutes (30 minutes for an urgent one), it escalates to every eligible radiologist and to the administrators. |
| **Only verified radiologists read** | Each radiologist uploads a practising license and a CV, and an administrator checks them. An expired license closes their queue at once. Patients see a verified badge next to the name of the radiologist who reads their case. |
| **One radiologist, one case** | Claiming a case is atomic. If ten radiologists press "Claim" at the same moment, exactly one of them gets it. Each radiologist works on one case at a time, and an abandoned claim returns the case to the queue automatically. |
| **A report you can trust** | Signing a report requires the radiologist's password again, plus their two-factor code if it is turned on. The signed report is locked, and corrections are added as signed addenda. Its SHA-256 fingerprint is checked every time the report is shown. |
| **Verifiable on paper** | The PDF has a handwritten-style signature, a seal, a report ID and a QR code. Anyone holding the printout can scan the code to confirm that the report is genuine and has not changed since signing. The verification page shows no patient details. |
| **Critical results reach the doctor** | A critical finding is always sent by SMS, whatever the person's notification settings, and also by email and in the app. |
| **Proof that it works** | The administrators' dashboard measures turnaround from upload to signed report, by priority and by the hour the case arrived. It compares night cases with day cases, which is the point of the whole platform. |

## See it working in five minutes, without an account

The **[judge tour](https://tiragn.amplify.app/tour)** follows one real night on the live platform: a referral sent at 02:00 in Addis Ababa and reported 39 minutes later by our radiologist in New York. These are real records, not mock-ups. The cases are rows in the production database, the images are public research CT scans served through the same access-checking image proxy, and the reports were signed by the same code that signs every report and turned into PDFs by the same job.

![The tour: a 02:00 emergency in Addis Ababa, reported in 39 minutes](docs/screenshots/tour.png)

<table>
<tr>
<td width="50%"><b>Who is awake.</b> The night minute by minute, in both time zones, and the radiologists on duty. Every hour of the day is covered.<br><br><img src="docs/screenshots/tour-team.png" alt="Timeline of the night and the 24-hour coverage bar"></td>
<td width="50%"><b>The report.</b> Signed, locked and fingerprinted. The referring physician gets an SMS and an in-app notification.<br><br><img src="docs/screenshots/tour-report.png" alt="Signed report, SMS and notifications"></td>
</tr>
<tr>
<td width="50%"><b>The signed PDF.</b> Signature, seal, report ID and a QR code that leads to the public verification page.<br><br><img src="docs/screenshots/report-pdf.png" alt="Signed PDF report with signature, seal and QR code"></td>
<td width="50%"><b>Verification.</b> Anyone can confirm a printed report is genuine and unchanged. The page shows no patient data.<br><br><img src="docs/screenshots/verify.png" alt="Public report verification page"></td>
</tr>
</table>

**The administrators' dashboard:** turnaround by priority against target, day against night, and by hour of submission.

![Administrators' dashboard](docs/screenshots/tour-dashboard.png)

## Who uses it

| Role | What they do on Tiragn |
| --- | --- |
| **Patient** | Uploads their own scan, follows its status and downloads the signed report. |
| **Referring physician** | Submits cases with clinical history and priority, receives reports and asks the radiologist follow-up questions. |
| **Radiologist** (Ethiopia or the United States) | Sees the queue for their modality and subspecialty, claims a case, reads it in the OHIF diagnostic viewer, and writes and signs the report from templates. |
| **Administrator** | Verifies licenses, watches turnaround and coverage, handles escalations, reviews the audit trail and exports the data. |

### Try it yourself: shared accounts

Sign in at **[tiragn.amplify.app](https://tiragn.amplify.app)** with any of these. The password is the same for all three: **`Tiragn-Judge-2027`**

| Role | Email | What to try |
| --- | --- | --- |
| Referring physician | `demo-physician@tiragn.com.et` | Send a Scan: fill in the case, attach a DICOM study or a photo of a film (JPEG or PNG), and choose Emergency. Then watch its status change. |
| Radiologist (Ethiopia) | `demo-radiologist@tiragn.com.et` | Open the queue, claim the case, read it in the viewer, write the report from a template and sign it with the password above. |
| Administrator | `demo-admin@tiragn.com.et` | See the dashboard, the 24-hour coverage bar, radiologists waiting for license checks, and the audit trail. |

Several people share these accounts, so their password, two-factor sign-in and profile cannot be changed, and the shared administrator cannot create or suspend users or change platform settings. To try those, [create your own account](https://tiragn.amplify.app). Anyone can sign up as a patient or referring physician. Radiologists can sign up too, but they see no cases until an administrator has checked their license.

## How it is built

Tiragn runs on **AWS Amplify** and serverless AWS services. The only always-on server is the image store, and the browser never talks to it directly.

```mermaid
flowchart LR
  subgraph Browser
    UI["React 19 app<br/>(Amplify Hosting)"]
    OHIF["OHIF Viewer v3"]
  end

  subgraph Amplify["AWS Amplify (Gen 3)"]
    AUTH["Sign-in<br/>(JWT, optional TOTP)"]
    PG[("Managed PostgreSQL")]
  end

  subgraph AWS["AWS (CDK, eu-north-1)"]
    API["FastAPI on Lambda<br/>API Gateway HTTP API"]
    WS["WebSocket API<br/>(live queue)"]
    PROXY["DICOMweb proxy Lambda<br/>(per-case access check,<br/>response streaming)"]
    S3[("S3: uploads, PDFs<br/>KMS, versioned")]
    SQS["SQS + DLQs"]
    JOBS["Lambda jobs:<br/>ingest · PDF · notify"]
    SCHED["EventBridge Scheduler<br/>(escalation at the exact minute)"]
    TIMERS["Timers Lambda<br/>(escalate · expire claims ·<br/>license check)"]
    SES["SES email · End User Messaging SMS"]
    ORTHANC[("Orthanc DICOMweb<br/>on EC2, private")]
  end

  UI -- "JWT" --> API
  UI <--> WS
  OHIF -- "JWT" --> PROXY
  UI -- "presigned multipart upload" --> S3
  UI --> AUTH
  API --> PG
  API --> SQS
  API --> SCHED
  SQS --> JOBS
  JOBS --> S3
  JOBS --> ORTHANC
  JOBS --> SES
  SCHED --> TIMERS
  TIMERS --> PG
  TIMERS --> SQS
  PROXY --> ORTHANC
```

| Part | Service | Why |
| --- | --- | --- |
| Website and hosting | **AWS Amplify Hosting** | Preview and production environments, each with its own URL. |
| Sign-in | **Amplify Gen 3 sign-in** | Email sign-in with optional TOTP two-factor. The API verifies every token against the backend's JWKS and loads the person's role from PostgreSQL. |
| Database | **Amplify managed PostgreSQL** | The schema is kept as SQL migrations in `frontend/migrations/` and applied by Amplify on deploy. |
| API | **FastAPI on AWS Lambda** behind API Gateway | Business rules Amplify does not provide: atomic claims, presigned multipart uploads, per-case access checks. |
| Images | **DICOMweb proxy Lambda** in front of **Orthanc on EC2** | Every image request is checked against the case before it is served. Large studies stream back through a Lambda function URL. |
| Background work | **Amazon SQS + Lambda**, each queue with a dead-letter queue | Image import and de-identification, PDF reports (WeasyPrint in a container image), email and SMS. Every job can safely run twice. |
| Exact-minute timers | **Amazon EventBridge Scheduler** | One schedule per case for escalation and claim expiry, plus a daily license check. |
| Live updates | **API Gateway WebSocket API** | New cases and status changes reach radiologists without a page reload. |
| Files | **Amazon S3** | Private, KMS-encrypted, versioned. Presigned links last 15 minutes at most. Raw uploads are deleted 7 days after import. |
| Messages | **Amazon SES**, **AWS End User Messaging** | Report-ready and critical-result email and SMS. Message bodies never contain patient names. |
| Operations | **Amazon CloudWatch** | Structured logs, plus alarms on dead-letter queues, API errors, queue age and report fingerprint mismatches. |

Every choice outside Amplify has its reason written down in [`docs/architecture.md`](docs/architecture.md).

### Security and privacy

- **Images are never exposed.** The browser holds no AWS or image-server credentials. Every image request goes through the proxy, which checks that this person may see this case, accepts only DICOMweb study paths and records refusals in the audit trail.
- **De-identified on import.** Uploaded DICOM is checked and de-identified, and each case gets its own study identifiers.
- **Least privilege.** Each Lambda has its own IAM role. Signed reports are locked by a database trigger as well as by the API.
- **Upload limits.** Each case and each person has a size limit, so one account cannot fill the store.
- **AI assistant with the user's own key.** Radiologists and administrators can use an AI assistant (Google, Anthropic, OpenAI or Amazon Bedrock) with their own API key. The key stays in the browser tab, is sent only to that provider, and a strict Content-Security-Policy stops the page from sending it anywhere else. The assistant never sees cases.
- **No real patient data.** The platform shown here contains only public, de-identified research scans (LIDC-IDRI, credited in [`docs/image-credits.md`](docs/image-credits.md)).

## Running costs

Tiragn is built to stay within the AWS free tier at the current volume. The serverless parts cost about **$0 a month**. The one always-on cost is the Orthanc image server (a `t4g.small` with its disk and public IP), about **$18 a month** per environment, which is covered by credits. Each resource and its cost is tracked in [`docs/costs.md`](docs/costs.md).

## Repository

```
frontend/   React 19 + TypeScript + Vite app, Amplify config (amplify.jsonc), SQL migrations, OHIF setup
backend/    FastAPI API (app/), Lambda jobs (jobs/), DICOMweb proxy, tests (pytest, real PostgreSQL)
infra/      AWS CDK stack for everything outside Amplify: Lambdas, queues, schedules, S3, Orthanc, alarms
docs/       Architecture decisions, costs, build log, image credits, screenshots
SRS.md      Full requirements; commits and code reference its IDs (FR-xxx, NFR-xxx, AC-xx)
```

### Run it yourself

You need an AWS account, Node.js 22, Python 3.12 with [uv](https://docs.astral.sh/uv/), Docker and the AWS CLI with the Amplify Gen 3 commands. The project was built with the AWS Agent Toolkit and its `aws-amplify` skill.

```bash
# 1. Amplify app: hosting, sign-in, PostgreSQL and migrations
cd frontend && npm ci
aws amplifygen3 deploy --region eu-north-1          # add -e production for production

# 2. Everything outside Amplify (API, jobs, proxy, queues, schedules, S3, Orthanc)
cd ../infra && npm ci
./scripts/build-lambda.sh
./scripts/cdk.sh preview deploy

# 3. Backend tests (needs a throwaway PostgreSQL 17 container)
cd ../backend && uv sync
uv run pytest
```

`infra/scripts/cdk.sh` reads the Amplify environment (sign-in URL, database relay, site URL) and passes it to the CDK stack, then the API and WebSocket URLs are set as Amplify variables for the frontend build. No secrets are kept in this repository.

### Quality

- **108 backend tests** run against real PostgreSQL with the real migrations. They cover concurrent claims (ten radiologists, one winner), claim expiry, escalation at the exact minute, per-case access with an audit record on refusal, resumable uploads after a dropped connection, tamper detection on signed reports, and addenda that leave the original unchanged.
- The frontend is type-checked (`tsc -b`) and linted (`oxlint`).
- [`docs/build-log.md`](docs/build-log.md) records, by date, what was built, the problems we hit and what we learned.

## Credits

- Chest CT scans: [LIDC-IDRI](https://www.cancerimagingarchive.net/collection/lidc-idri/), The Cancer Imaging Archive, CC BY 3.0. Tour reports are computed from the expert readers' nodule outlines in that dataset, not written by hand.
- Viewer: [OHIF Viewer v3](https://ohif.org). Image store: [Orthanc](https://www.orthanc-server.com). Signature font: Great Vibes (SIL Open Font License).

## License

[MIT](LICENSE). Contact: sefinehtesfa@gmail.com
