<div align="center">

![Tiragn: our radiologists read your scan, day and night](docs/screenshots/banner.png)

**[Live app](https://tiragn.amplify.app)** &nbsp;·&nbsp; **[Five-minute tour, no sign-in](https://tiragn.amplify.app/tour)** &nbsp;·&nbsp; **[Demo video](https://youtu.be/cnoTKR24YcA)** &nbsp;·&nbsp; **[Try every role](#try-it-yourself)** &nbsp;·&nbsp; **[Verify a signed report](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A)**

[![CI](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/ci.yml/badge.svg)](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/ci.yml)
[![Uptime](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/uptime.yml/badge.svg)](https://github.com/sefineh-ai/tiragn-aws-amplify/actions/workflows/uptime.yml)
![Built on AWS Amplify](https://img.shields.io/badge/built%20on-AWS%20Amplify-FF9900)
![Category](https://img.shields.io/badge/category-%23social--good-2e7d32)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

**Tiragn** (ጥራኝ) is a teleradiology platform for Ethiopia. A hospital, a clinic or a patient uploads an X-ray, CT or MRI scan from a web browser. Our verified radiologists in Ethiopia read it by day, and our radiologists in the United States read it through the Ethiopian night. The signed report comes back with a QR code that lets anyone prove it is genuine. **No scan has to wait for morning.**

## The problem

**The scanner is not the bottleneck; the radiologist is.** Ethiopia has about 120 million people and a radiologist-to-population ratio that a 2024 editorial calls "alarmingly low at 1:350,000".<sup>[1]</sup> At that ratio, about 340 radiologists serve the entire country. Of the radiologists trained at one of Ethiopia's main teaching hospitals, 64% work in Addis Ababa.<sup>[2]</sup> In public hospitals in the Amhara region, patients "had to travel long distances" for imaging consultation, and "delay in service and hence diagnosis resulted in disease complications or sometimes death."<sup>[3]</sup>

**The night is the widest gap.** Remote reading already works in Ethiopia: when public hospitals in the northwest added teleradiology, the median patient waiting time fell from 43.5 hours to 4.6 hours.<sup>[4]</sup> But remote reading still needs a radiologist who is awake. With so few radiologists, few hospitals can keep one on duty all night, so a scan taken at 2 a.m. can sit unread until the morning shift, even in an emergency.

## The solution: the clock

**Ethiopia's missing night shift already exists, in the United States.** When it is 2 a.m. in Addis Ababa, it is 6 p.m. in New York. Our radiologists in Ethiopia read from 08:00 to 20:00, Addis Ababa time, and our radiologists in the United States take over from 20:00 to 08:00, which in winter is noon to midnight in New York and 9 a.m. to 9 p.m. in Los Angeles. Every hour is covered by radiologists who are wide awake, and nobody works a night shift. Tiragn sends the Scan, not the patient.

The [tour](https://tiragn.amplify.app/tour) follows one such night on the live platform: an emergency chest CT sent at 02:00 in Addis Ababa, written in Amharic, read by our radiologist in New York and **signed 39 minutes after upload.**

![The tour: a 02:00 emergency in Addis Ababa, reported in 39 minutes](docs/screenshots/tour.png)

| | Waiting for the day shift | With Tiragn (the tour's 2 a.m. case) |
| --- | --- | --- |
| Signed report | After 08:00: six hours before anyone opens the scan | 39 minutes after upload |
| The physician hears the result | In the morning | By text message, as soon as the report is signed |
| The patient | May travel to a hospital that has a radiologist | Stays where they are: the scan travels |

<sub>[1] Mekonen KA et al. "Artificial Intelligence in Radiology for Ethiopia." *Ethiop J Health Sci* 34(Spec Iss 1):1–2, 2024. [PMC11674759](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/) · [2] Bedane A et al. "Tracer Study of St. Paul's Hospital Millennium Medical College Radiology Graduates." *Ethiop J Health Sci* 34(Spec Iss 1):11–16, 2024. [PMC11674757](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674757/) · [3] Nigatu AM et al. *BMC Health Serv Res* 23:787, 2023. [doi:10.1186/s12913-023-09652-9](https://doi.org/10.1186/s12913-023-09652-9) · [4] Nigatu AM et al. *BMC Health Serv Res* 25:603, 2025. [doi:10.1186/s12913-025-12545-8](https://doi.org/10.1186/s12913-025-12545-8)</sub>

---

## How it works

| 1. Upload | 2. Read by our radiologists on duty | 3. Signed report |
| :-- | :-- | :-- |
| A referring physician or a patient sends DICOM files, a ZIP or photos of the films from a phone or a computer. **Uploads resume after a dropped connection**, and images are de-identified on arrival. | The case goes to our radiologists on duty: **in Ethiopia from 08:00 to 20:00, in the United States from 20:00 to 08:00** (Addis Ababa time). One of them claims it; **an emergency nobody claims within 10 minutes escalates.** | Our radiologist reads it in the OHIF viewer and signs with their password. The physician gets **a text message and an email**, and a PDF with a signature, a seal and a **QR code** that proves the report is genuine. |

## What makes it different

- **Coverage around the clock, built on time zones.** Each radiologist sets their weekly shifts in their own time zone. A 24-hour coverage bar shows the administrators who is on duty each hour, and a daily check warns them about any hour in the next seven days with nobody scheduled.
- **Emergencies cannot wait unseen.** Each case gets its own timer in Amazon EventBridge Scheduler, set for the exact minute. An emergency nobody has claimed after 10 minutes alerts the administrators and all of our eligible radiologists, and a new case reaches our radiologists' open queue at once over a WebSocket.
- **Night cases are measured against day cases.** The administrators' dashboard shows turnaround from upload to signed report by priority and by the hour the case arrived, and the share of night cases and of day cases reported within their priority's target. The same turnaround goes to Amazon CloudWatch as a metric by shift.
- **Images are never exposed.** The browser never holds AWS or image-server credentials. Every image request goes through our DICOMweb proxy, which first checks that this person may see this case.
- **Reports can be trusted.** Signing requires our radiologist's password again (and their two-factor code when it is on). A signed report is locked, corrections become signed addenda, and a SHA-256 fingerprint is checked every time the report is shown. The fingerprint is signed with an AWS KMS key whose private half never leaves AWS, and the QR code on every PDF opens a [public verification page](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A) that shows no patient data.
- **One case in two languages.** Patients and referring physicians use Tiragn in Amharic or English and may write in Amharic. Amazon Translate puts each translation beside its original, with our clinical term list protecting terms that Translate alone gets wrong (it read "pulmonary tuberculosis" as "lung cancer"). The signed English report stays the official record.
- **Only verified radiologists.** Administrators check each radiologist's license and CV before they can see any case, and an expired license closes their queue at once.
- **Built for slow connections.** Uploads go straight to Amazon S3 in 5 MB parts, and the quick image viewer works on a phone.

<table>
<tr>
<td width="50%"><b>Who is awake at 2 a.m.</b><br>The night minute by minute, in both time zones, and a 24-hour coverage bar.<br><br><img src="docs/screenshots/tour-team.png" alt="Timeline of the night and the 24-hour coverage bar"></td>
<td width="50%"><b>The signed report</b><br>Locked and fingerprinted. The physician gets a text message and an in-app notification.<br><br><img src="docs/screenshots/tour-report.png" alt="Signed report, text message and notifications"></td>
</tr>
<tr>
<td width="50%"><b>The PDF, in Amharic and English</b><br>Signature, seal, report ID and a QR code that opens the verification page.<br><br><img src="docs/screenshots/report-pdf.png" alt="Signed PDF report with Amharic beside the English, signature, seal and QR code"></td>
<td width="50%"><b>Anyone can verify it</b><br>Genuine and unchanged since signing, with no patient data shown.<br><br><img src="docs/screenshots/verify.png" alt="Public report verification page"></td>
</tr>
</table>

---

## Try it yourself

**No account needed:** the **[five-minute tour](https://tiragn.amplify.app/tour)** follows one night on the live platform, as the referring physician, our radiologists and our administrators see it. Its cases are real database records, with public research CT scans and reports signed by the same code that signs every report.

**Every role:** sign in at **[tiragn.amplify.app/sign-in](https://tiragn.amplify.app/sign-in)** with one of these accounts.

| Role | Email | Password |
| --- | --- | --- |
| Referring physician | `demo-physician@tiragn.com.et` | `Tiragn-Judge-2027` |
| Radiologist (Ethiopia) | `demo-radiologist@tiragn.com.et` | `Tiragn-Judge-2027` |
| Administrator | `demo-admin@tiragn.com.et` | `Tiragn-Judge-2027` |

**The whole journey in five minutes:**

1. Download the [sample chest X-ray](docs/samples/chest-xray-sample.dcm) (a de-identified DICOM file from a public research collection; see [its license](docs/samples/README.md)).
2. Sign in as the **referring physician** and choose **New case**. Enter a made-up patient, choose X-ray (DX), enter Chest as the body part, mark it **Emergency**, upload the file and submit. Within a minute or two the case is waiting for our radiologists.
3. Sign in as the **radiologist** and open the **Queue**. Claim the case, look at the images, write the findings and impression (a template is ready) and sign with the password above. The demo radiologist works Ethiopian day hours and may show as off duty; claiming still works.
4. Sign in as the **referring physician** again: the signed report is on the case, with its PDF. The QR code on the PDF opens the public verification page.
5. Sign in as the **administrator** to see the dashboard, the 24-hour coverage bar, the license reviews and the audit trail.

<sub>Several people share these accounts, so their password, two-factor sign-in and profile are locked, and the shared administrator cannot create or suspend users or change platform settings. If the shared radiologist already holds a case, finish it from **My cases** first: each radiologist reads one case at a time. To try everything, [create your own account](https://tiragn.amplify.app/sign-up).</sub>

---

## How it is built

![Tiragn architecture: AWS Amplify, serverless AWS and an image proxy](docs/screenshots/architecture.png)

**AWS Amplify Gen 3** runs the app: hosting, sign-in, the managed PostgreSQL database and the firewall in front of them. **Serverless AWS**, defined in one AWS CDK stack per environment, does what Amplify does not do: the API, background jobs, exact-minute timers, live updates, translation and report signing. The only always-on server is the image store (Orthanc), which answers only to a password that our Lambda functions read from Parameter Store, so every image a browser sees has passed the proxy's access check. In all, Tiragn uses **AWS Amplify Gen 3 and 20 more AWS services**, each for a job listed below.

**Built with the AWS Agent Toolkit.** Every Amplify step used the toolkit's `aws-amplify` skill. [See the installed skills](docs/proof/agent-toolkit-skills.png) (output of `aws agent-toolkit list-installed-skills`).

<details>
<summary><b>Every AWS service and its job</b></summary>

| AWS service | Its job in Tiragn |
| --- | --- |
| **AWS Amplify Hosting** | The React app and the OHIF viewer, in preview and production, each with its own URL |
| **Amplify Gen 3 sign-in** | Email sign-in, optional TOTP two-factor and ES256 tokens; the API verifies every token against the backend's JWKS and loads the person's role from PostgreSQL |
| **Amplify managed PostgreSQL** | Cases, reports, shifts, translations and the audit trail, with the schema in SQL migrations (`frontend/migrations/`); our Lambda functions connect through IAM, with no password |
| **AWS WAF** (Amplify's managed firewall) | Three AWS managed rule groups in front of the site and the backend |
| **AWS Lambda** | Seven functions, six of them on Graviton: the API (FastAPI), the image proxy, image import, PDFs, notifications, timers and WebSockets; each has versions and a `live` alias |
| **Amazon API Gateway** | A throttled HTTP API with JSON access logs, and a WebSocket API that brings new cases to our radiologists as they arrive |
| **Amazon SQS** | Three job queues, each with a dead-letter queue; every job is safe to run twice |
| **Amazon EventBridge Scheduler** | A one-time schedule per case for escalation and claim expiry, daily license and coverage checks, and a five-minute safety sweep |
| **Amazon S3** | Resumable multipart uploads and PDFs: private, versioned and encrypted, with links that expire within 15 minutes |
| **AWS KMS** | The ECC P-256 key that signs each report, and encryption for every stored file |
| **Amazon Translate** | Amharic to English and back, with our clinical term list |
| **Amazon SES** | Email in Amharic or English |
| **AWS End User Messaging** | Text messages for ready reports and critical results |
| **Amazon EC2** | Orthanc, the image server, on a Graviton `t4g.small` with an encrypted disk |
| **AWS Systems Manager** | The image server's password in Parameter Store, and Session Manager instead of SSH |
| **Amazon ECR** | The PDF function's container image, with WeasyPrint and an Ethiopic font |
| **Amazon CloudWatch** | Structured logs, a dashboard per environment, report turnaround by shift as a metric, saved Logs Insights queries and 9 alarms per environment |
| **Amazon SNS** | The topic every alarm publishes to |
| **AWS X-Ray** | Active tracing on every Lambda function |
| **AWS IAM** | A least-privilege role for each function |
| **AWS CloudFormation**, through the AWS CDK | One stack per environment, with a change-set diff read before every deploy |
| **AWS Budgets** | A monthly cost budget for the account, with alerts on actual and forecast spend |
| **AWS Cost Anomaly Detection** | A monitor on every AWS service, to catch an unexpected cost spike early |

The reason for every choice outside Amplify is written down in [`docs/architecture.md`](docs/architecture.md).
</details>

<details>
<summary><b>Operations: monitoring, rollback and cost guardrails</b></summary>

- **Dashboard.** Each environment has a CloudWatch dashboard (`tiragn-preview`, `tiragn-production`): report turnaround by shift, API traffic, errors and latency, Lambda errors and duration, job queues and dead-letter queues, and the state of every alarm.
- **Alarms.** Nine per environment: a message in any dead-letter queue, a study waiting more than 15 minutes for import, API errors, API 5xx responses, image proxy errors, a failed timer, and a signed report whose fingerprint no longer matches. Each one emails our team through an Amazon SNS topic.
- **Logs.** Every function writes JSON logs that carry case IDs only, never patient names. The HTTP API writes one access-log line per request. Saved Logs Insights queries find all errors, one case's whole story, and slow requests.
- **Instant rollback.** Every deploy publishes a new version of each function that changed, and every trigger calls the function's `live` alias, so one command rolls a function back with no deploy: `aws lambda update-alias --function-name <name> --name live --function-version <previous>`. The site rolls back with `aws amplifygen3 rollback --env production`.
- **Uptime.** A [scheduled check](.github/workflows/uptime.yml) every 15 minutes opens the production site, the tour, the verification page, the API, the database and the image proxy.
- **Cost guardrails.** An AWS Budgets monthly budget and an AWS Cost Anomaly Detection monitor watch the account ([`infra/scripts/cost-guardrails.sh`](infra/scripts/cost-guardrails.sh)).
</details>

<details>
<summary><b>Security and privacy</b></summary>

- **Images are never exposed.** The proxy checks that the person may see the case, accepts only DICOMweb study paths, and records every refusal in the audit trail.
- **De-identified on import.** Uploaded DICOM is checked and de-identified, and each case gets its own study identifiers.
- **Least privilege.** Each Lambda function has its own IAM role. Signed reports are locked by a database trigger as well as by the API.
- **Upload limits.** Each person can upload at most 1 GB in 24 hours, so no single account can fill the image store.
- **AI assistant with the user's own key.** Radiologists and administrators can use an AI assistant from Google, Anthropic, OpenAI or Amazon Bedrock with their own API key. The key stays in the browser tab and is sent only to that provider, and a strict Content-Security-Policy stops the page from sending it anywhere else. The assistant never sees cases.
- **No real patient data.** The live platform holds only public, de-identified research scans (LIDC-IDRI, credited in [`docs/image-credits.md`](docs/image-credits.md)).
</details>

<details>
<summary><b>Quality and tests</b></summary>

- **145 backend tests** run against real PostgreSQL with the real migrations, with a coverage floor of 70% (currently about 90%). They cover concurrent claims (ten radiologists, one winner), claim expiry, escalation at the exact minute, per-case access with an audit record on refusal, resumable uploads after a dropped connection, tamper detection on signed reports, addenda that leave the original unchanged, and the clinical term list in translation.
- **An end-to-end test** ([`frontend/e2e/two-am-emergency.spec.ts`](frontend/e2e/two-am-emergency.spec.ts)) plays the 2 a.m. story on preview in a real browser: a test physician sends an Emergency case written in Amharic, a test radiologist claims and signs it, and the public page confirms the KMS signature.
- **CI** on every push: backend lint and tests, a frontend type check, lint and build, and a CDK type check.
- [`docs/build-log.md`](docs/build-log.md) records, by date, what we built, the problems we hit and what we learned.
</details>

<details>
<summary><b>Run it yourself</b></summary>

You need an AWS account, Node.js 22, Python 3.12 with [uv](https://docs.astral.sh/uv/), Docker, and the AWS CLI with the Amplify Gen 3 commands (`aws amplifygen3`). The project was built with the AWS Agent Toolkit and its `aws-amplify` skill. We deploy to `eu-north-1`.

```bash
# 1. The Amplify app: hosting, sign-in, PostgreSQL and its migrations (frontend/amplify.jsonc)
cd frontend && npm ci && npm run build
aws amplifygen3 deploy --region eu-north-1               # preview; add -e production for production

# 2. Everything outside Amplify: API, jobs, image proxy and server, queues, schedules, S3, dashboard
cd ../infra && npm ci
./scripts/build-lambda.sh
./scripts/cdk.sh preview diff                            # read the change set first
SES_FROM=you@example.com ./scripts/cdk.sh preview deploy # optional: ALARM_EMAIL=... subscribes to the alarms

# 3. Point the site at the stack's outputs (ApiUrl, WsUrl, DicomwebLiveUrl), then deploy the site again
cd ../frontend
aws amplifygen3 var set TIRAGN_API_URL <ApiUrl> -e preview --region eu-north-1
aws amplifygen3 var set TIRAGN_WS_URL <WsUrl> -e preview --region eu-north-1
aws amplifygen3 var set TIRAGN_DICOMWEB_URL <DicomwebLiveUrl> -e preview --region eu-north-1
aws amplifygen3 deploy --region eu-north-1

# 4. Once per account: the monthly budget and the cost anomaly monitor
ALARM_EMAIL=you@example.com ../infra/scripts/cost-guardrails.sh

# 5. Backend tests, against a throwaway PostgreSQL 17
docker run -d --name tiragn-test-pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:17-alpine
cd ../backend && uv sync && uv run pytest
```

`infra/scripts/cdk.sh` reads the Amplify environment (sign-in URL, database relay, site URL and publishable key) from the Amplify CLI and passes it to the CDK stack. This repository contains no secrets.

```
frontend/   React 19 + TypeScript + Vite app, Amplify config (amplify.jsonc), SQL migrations, OHIF setup, e2e test
backend/    FastAPI API (app/), Lambda jobs (jobs/), DICOMweb proxy, tests (pytest, real PostgreSQL)
infra/      AWS CDK stack for everything outside Amplify, and the account's cost guardrails script
docs/       Architecture decisions, costs, build log, image credits, screenshots, a sample scan
SRS.md      Full requirements; code and commits reference their IDs (FR-xxx, NFR-xxx, AC-xx)
```
</details>

## What it costs to run

At current volume, almost everything stays within the AWS free tier. Monthly costs for each of our two environments, preview and production:

| Part | Monthly cost |
| --- | --- |
| AWS Amplify: hosting, sign-in, managed PostgreSQL and its firewall (Basic plan) | $0 within the included usage |
| AWS Lambda, API Gateway, Amazon SQS, EventBridge Scheduler, Amazon S3, AWS X-Ray, Amazon SNS, AWS Systems Manager | About $0 at current volume |
| AWS KMS key that signs the reports | $1 |
| Amazon Translate | $15 per million characters: less than one cent for a 500-character clinical history, and nothing is translated twice |
| Amazon SES and AWS End User Messaging | $0.10 per 1,000 emails; text messages at the destination country's rate |
| Amazon CloudWatch: 9 alarms, a dashboard, logs and 2 custom metrics per environment | About $0.40 (the first 10 alarms, 3 dashboards and 10 custom metrics in the account are free) |
| AWS Budgets and AWS Cost Anomaly Detection (one of each for the account) | $0 |
| Amazon ECR: the PDF function's container images, shared by both environments | Under $1 in all |
| Orthanc image server: EC2 `t4g.small`, 30 GB encrypted disk, public IPv4 address | About $18 |

**About $19 a month per environment, or about $40 for preview and production together**, covered by our AWS credits. Every resource and its cost is tracked in [`docs/costs.md`](docs/costs.md).

## Credits

Chest CT scans and the sample chest X-ray from [LIDC-IDRI](https://www.cancerimagingarchive.net/collection/lidc-idri/) (The Cancer Imaging Archive, CC BY 3.0); the tour reports are computed from the expert readers' nodule outlines in that dataset, following the Fleischner Society 2017 guidelines. Viewer: [OHIF Viewer v3](https://ohif.org). Image store: [Orthanc](https://www.orthanc-server.com). Signature font: Great Vibes (SIL Open Font License).

---

<div align="center">

Built for the AWS **Amplify Your Ideas** competition · **#social-good** · [MIT License](LICENSE) · sefinehtesfa@gmail.com

</div>
