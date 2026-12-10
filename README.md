<div align="center">

![Tiragn: our radiologists read your scan, day and night](docs/screenshots/banner.png)

**[Live app](https://tiragn.amplify.app)** &nbsp;·&nbsp; **[Five-minute tour, no sign-in](https://tiragn.amplify.app/tour)** &nbsp;·&nbsp; **[Try every role](#try-it-yourself)** &nbsp;·&nbsp; **[Verify a signed report](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A)**

[![CI](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/ci.yml/badge.svg)](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/ci.yml)
![Built on AWS Amplify](https://img.shields.io/badge/built%20on-AWS%20Amplify-FF9900)
![Category](https://img.shields.io/badge/category-%23social--good-2e7d32)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## The problem

**Ethiopia has one radiologist for every 350,000 people:** about 350 radiologists for 120 million people.¹ Most of them work in a few cities, and they work by day. Hospitals have CT, X-ray and MRI scanners, but too few people can read the images. A scan taken at 2 a.m. waits until morning, even when it is an emergency.

## The solution

**Tiragn sends the Scan, not the patient.** A clinic uploads the scan from any browser, even on a slow connection. Our verified radiologists in Ethiopia read it during the Ethiopian day. During the Ethiopian night it is still day or evening in the United States, and our radiologists there read it. The clinic gets back a signed report by SMS and email, and anyone can check that the report is genuine by scanning its QR code.

The tour on the live platform shows a 2 a.m. emergency in Addis Ababa, read by our radiologist in New York and **signed 39 minutes after upload.**

<sub>¹ Mekonen et al., ["Artificial Intelligence in Radiology for Ethiopia"](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/), *Ethiopian Journal of Health Sciences*, 2024: "Ethiopia's estimated population is around 120 million, yet the radiologist-to-population ratio is alarmingly low at 1:350,000."</sub>

---

## How it works

| 1. Upload | 2. Read by whoever is awake | 3. Signed report |
| :-- | :-- | :-- |
| A physician or patient sends X-ray, CT or MRI images from a phone or PC. **Uploads resume after a dropped connection.** Images are de-identified on arrival. | The case goes to the radiologists on duty: **in Ethiopia from 08:00 to 20:00, in the United States from 20:00 to 08:00** (Addis Ababa time). One of them claims it, and **if nobody claims an emergency within 10 minutes, it escalates.** | The radiologist reads it in a diagnostic viewer and signs with their password. The physician gets **an SMS and an email**, and a PDF with a signature, a seal and a **QR code** that proves the report is genuine. |

![The judge tour: a 02:00 emergency in Addis Ababa, reported in 39 minutes](docs/screenshots/tour.png)

## What makes it different

- **Coverage around the clock, built on time zones.** Radiologists in Ethiopia read by day and radiologists in the United States read during the Ethiopian night. A 24-hour coverage bar shows administrators which hours have someone on duty.
- **Emergencies cannot wait unseen.** Each case gets its own timer in Amazon EventBridge Scheduler, set for the exact minute. An emergency nobody has claimed after 10 minutes alerts every eligible radiologist and the administrators.
- **Images are never exposed.** The browser never holds AWS or image-server credentials. Every image request goes through a proxy that checks this person may see this case.
- **Reports can be trusted.** Signing requires the radiologist's password again. A signed report is locked, corrections become signed addenda, and a SHA-256 fingerprint is checked every time the report is shown.
- **Paper that verifies itself.** The QR code on every PDF opens a [public verification page](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A) that shows no patient data.
- **Only verified radiologists.** Administrators check each radiologist's license and CV before they can see any case, and an expired license closes their queue at once.
- **Built for slow connections.** Uploads go straight to Amazon S3 in parts, and the quick image viewer works on a phone.
- **Impact you can measure.** The administrators' dashboard shows turnaround from upload to signed report by priority and by the hour the case arrived, and compares night cases with day cases.

<table>
<tr>
<td width="50%"><b>Who is awake at 2 a.m.</b><br>The night minute by minute, in both time zones, and a 24-hour coverage bar.<br><br><img src="docs/screenshots/tour-team.png" alt="Timeline of the night and the 24-hour coverage bar"></td>
<td width="50%"><b>The signed report</b><br>Locked and fingerprinted. The physician gets an SMS and an in-app notification.<br><br><img src="docs/screenshots/tour-report.png" alt="Signed report, SMS and notifications"></td>
</tr>
<tr>
<td width="50%"><b>The PDF</b><br>Signature, seal, report ID and a QR code that opens the verification page.<br><br><img src="docs/screenshots/report-pdf.png" alt="Signed PDF report with signature, seal and QR code"></td>
<td width="50%"><b>Anyone can verify it</b><br>Genuine and unchanged since signing, with no patient data shown.<br><br><img src="docs/screenshots/verify.png" alt="Public report verification page"></td>
</tr>
</table>

---

## Try it yourself

**No account needed:** the **[five-minute tour](https://tiragn.amplify.app/tour)** follows one real night on the live platform, as the physician, the radiologists and the administrators see it. Its cases are real database records, with public research CT scans and reports signed by the same code that signs every report.

**Every role:** sign in at **[tiragn.amplify.app/sign-in](https://tiragn.amplify.app/sign-in)** with one of these accounts.

| Role | Email | Password | Try this |
| --- | --- | --- | --- |
| Referring physician | `demo-physician@tiragn.com.et` | `Tiragn-Judge-2027` | Send a Scan with a DICOM study or a photo of a film (JPEG or PNG), mark it Emergency, and watch its status change. |
| Radiologist (Ethiopia) | `demo-radiologist@tiragn.com.et` | `Tiragn-Judge-2027` | Claim the case from the queue, read it in the viewer, write the report from a template and sign it with the password. |
| Administrator | `demo-admin@tiragn.com.et` | `Tiragn-Judge-2027` | Open the dashboard, the 24-hour coverage bar, the license reviews and the audit trail. |

<sub>Several people share these accounts, so their password, two-factor sign-in and profile are locked, and the shared administrator cannot create or suspend users or change platform settings. To try those, [create your own account](https://tiragn.amplify.app/sign-up).</sub>

---

## How it is built

![Tiragn architecture: AWS Amplify, serverless AWS and an image proxy](docs/screenshots/architecture.png)

**AWS Amplify** runs the app: hosting, sign-in and the managed PostgreSQL database. **Serverless AWS**, defined with the AWS CDK, does the work Amplify does not do: the API, background jobs, exact-minute timers and live updates. The only always-on server is the private image store, and only the proxy can reach it.

**Built with the AWS Agent Toolkit.** Every Amplify step used the toolkit's `aws-amplify` skill. [See the installed skills](docs/proof/agent-toolkit-skills.png) (output of `aws agent-toolkit list-installed-skills`).

<details>
<summary><b>Every service and why it was chosen</b></summary>

| Part | Service | Why |
| --- | --- | --- |
| Website and hosting | **AWS Amplify Hosting** | Preview and production environments, each with its own URL. |
| Sign-in | **Amplify Gen 3 sign-in** | Email sign-in with optional TOTP two-factor. The API verifies every token against the backend's JWKS and loads the person's role from PostgreSQL. |
| Database | **Amplify managed PostgreSQL** | The schema is kept as SQL migrations in `frontend/migrations/` and applied by Amplify on each deploy. |
| API | **FastAPI on AWS Lambda** behind API Gateway | The business rules Amplify does not provide: atomic claims, presigned multipart uploads and per-case access checks. |
| Images | **DICOMweb proxy Lambda** in front of **Orthanc on EC2** | Every image request is checked against the case before it is served. Large studies stream back through a Lambda function URL. |
| Background work | **Amazon SQS + Lambda**, with a dead-letter queue for each | Image import and de-identification, PDF reports (WeasyPrint in a container image), email and SMS. Every job can safely run twice. |
| Exact-minute timers | **Amazon EventBridge Scheduler** | One schedule per case for escalation and claim expiry, plus a daily license check. |
| Live updates | **API Gateway WebSocket API** | New cases and status changes reach radiologists without a page reload. |
| Files | **Amazon S3** | Private, KMS-encrypted and versioned. Presigned links last 15 minutes at most, and raw uploads are deleted 7 days after import. |
| Messages | **Amazon SES** and **AWS End User Messaging** | Report-ready and critical-result email and SMS. Message bodies never contain patient names. |
| Operations | **Amazon CloudWatch** | Structured logs, plus alarms on dead-letter queues, API errors, queue age and report fingerprint mismatches. |

The reason for every choice outside Amplify is written down in [`docs/architecture.md`](docs/architecture.md).
</details>

<details>
<summary><b>Security and privacy</b></summary>

- **Images are never exposed.** The proxy checks that the person may see the case, accepts only DICOMweb study paths, and records every refusal in the audit trail.
- **De-identified on import.** Uploaded DICOM is checked and de-identified, and each case gets its own study identifiers.
- **Least privilege.** Each Lambda function has its own IAM role. Signed reports are locked by a database trigger as well as by the API.
- **Upload limits.** Each case and each person has a size limit, so no single account can fill the store.
- **AI assistant with the user's own key.** Radiologists and administrators can use an AI assistant from Google, Anthropic, OpenAI or Amazon Bedrock with their own API key. The key stays in the browser tab and is sent only to that provider, and a strict Content-Security-Policy stops the page from sending it anywhere else. The assistant never sees cases.
- **No real patient data.** The live platform holds only public, de-identified research scans (LIDC-IDRI, credited in [`docs/image-credits.md`](docs/image-credits.md)).
</details>

<details>
<summary><b>Quality and tests</b></summary>

- **109 backend tests** run against real PostgreSQL with the real migrations, with a coverage floor of 70% (currently about 90%). They cover concurrent claims (ten radiologists, one winner), claim expiry, escalation at the exact minute, per-case access with an audit record on refusal, resumable uploads after a dropped connection, tamper detection on signed reports, and addenda that leave the original unchanged.
- **CI** on every push: backend lint and tests, a frontend type check, lint and build, and a CDK type check.
- [`docs/build-log.md`](docs/build-log.md) records, by date, what we built, the problems we hit and what we learned.
</details>

<details>
<summary><b>Run it yourself</b></summary>

You need an AWS account, Node.js 22, Python 3.12 with [uv](https://docs.astral.sh/uv/), Docker, and the AWS CLI with the Amplify Gen 3 commands. The project was built with the AWS Agent Toolkit and its `aws-amplify` skill.

```bash
# 1. Amplify app: hosting, sign-in, PostgreSQL and migrations
cd frontend && npm ci
aws amplifygen3 deploy --region eu-north-1          # add -e production for production

# 2. Everything outside Amplify: API, jobs, proxy, queues, schedules, S3, Orthanc
cd ../infra && npm ci
./scripts/build-lambda.sh
./scripts/cdk.sh preview deploy

# 3. Backend tests (needs a throwaway PostgreSQL 17 container)
cd ../backend && uv sync
uv run pytest
```

`infra/scripts/cdk.sh` reads the Amplify environment (sign-in URL, database relay and site URL) and passes it to the CDK stack. The API and WebSocket URLs are then set as Amplify variables for the frontend build. This repository contains no secrets.

```
frontend/   React 19 + TypeScript + Vite app, Amplify config (amplify.jsonc), SQL migrations, OHIF setup
backend/    FastAPI API (app/), Lambda jobs (jobs/), DICOMweb proxy, tests (pytest, real PostgreSQL)
infra/      AWS CDK stack for everything outside Amplify
docs/       Architecture decisions, costs, build log, image credits, screenshots
SRS.md      Full requirements; code and commits reference their IDs (FR-xxx, NFR-xxx, AC-xx)
```
</details>

## What it costs to run

The serverless parts stay within the AWS free tier at current volume: about **$0 a month**. The one always-on cost is the private image server (an EC2 `t4g.small` with its disk and public IP), about **$18 a month** per environment, which is covered by credits. Every resource and its cost is tracked in [`docs/costs.md`](docs/costs.md).

## Credits

Chest CT scans from [LIDC-IDRI](https://www.cancerimagingarchive.net/collection/lidc-idri/) (The Cancer Imaging Archive, CC BY 3.0); the tour reports are computed from the expert readers' nodule outlines in that dataset. Viewer: [OHIF Viewer v3](https://ohif.org). Image store: [Orthanc](https://www.orthanc-server.com). Signature font: Great Vibes (SIL Open Font License).

---

<div align="center">

Built for the AWS **Amplify your Ideas** competition · **#social-good** · [MIT License](LICENSE) · sefinehtesfa@gmail.com

</div>
