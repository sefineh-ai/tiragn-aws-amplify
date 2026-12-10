# SRS: Tiragn Teleradiology Platform

Dec 4, 2026 · @Sefineh Tesfa · Version 1.3 (Dec 8, 2026)

> **Change in 1.3:** radiologists upload the license, the CV and each qualification in separate sections of their profile (FR-VER-01); administrators are notified of every document waiting for review (FR-ADM-01); adds the AI assistant for radiologists and administrators with their own API keys (section 4.16, FR-AI-01 to FR-AI-05) and the Content-Security-Policy that protects those keys (FR-SEC-16); makes two-factor sign-in optional for every role (FR-AUTH-05, FR-AUTH-09, FR-RPT-05); removes Sign out from the sign-in, confirm-email and onboarding screens (FR-AUTH-09); records how the first administrator is created (FR-AUTH-01). Radiologist verification now also covers a CV and qualifications, verified by an administrator (FR-VER-01, FR-VER-02, FR-VER-04).

> **Change in 1.2:** adds the public landing page, the brand color, photography and typography (section 4.15, FR-WEB-01 to FR-WEB-08, AC-11).

> **Change in 1.1:** sign-in uses Amplify Gen 3's built-in sign-in instead of an Amazon Cognito user pool. Amplify Gen 3, the Amplify generation that provides managed PostgreSQL, ships its own sign-in service; it has no Cognito groups or Cognito triggers. Roles are therefore stored in the `users` table, the API verifies tokens against the backend's JWKS endpoint, and the post-confirmation Lambda is replaced by first-sign-in onboarding (FR-AUTH-08). Affected: sections 2.3, 3, 3.1, 3.2, 4.2, 5, 6, 6.1, 8, 9.1, 9.2, 9.4 and 10.2.

## 1. Introduction

Tiragn is a cloud teleradiology platform: patients and referring physicians upload imaging studies, and verified radiologists in Ethiopia and the United States review them and return signed diagnostic reports, 24 hours a day. Ethiopian radiologists read cases during the Ethiopian day; radiologists in the United States read and complete cases overnight.

### 1.1 Purpose

This Software Requirements Specification (SRS) defines what version 1.0 of \[Product Name\] must do, how well it must do it, and the constraints it must respect. It is the single reference for developers, testers and the product owner during design, build and acceptance.

### 1.2 Scope

In scope for version 1.0:

- User registration, login and role-based access for patients, referring physicians, radiologists and administrators
- Radiologist license verification and approval
- Case submission with clinical history, urgency level and DICOM or image uploads
- DICOM ingestion into AWS HealthImaging and document storage in Amazon S3
- A live national case queue with routing by modality, subspecialty, urgency and on-duty status
- Case claiming with locking, and a browser-based DICOM viewer
- Structured reporting, digital sign-off, PDF generation and addenda
- Report delivery with email and SMS notifications
- Follow-up messaging between the referring party and the reporting radiologist
- Radiologist availability windows, day and night coverage, and escalation of unclaimed urgent cases
- Administrator dashboard and a full audit trail

Out of scope for version 1.0 (planned for later releases):

- Payments and radiologist payouts
- AI-assisted triage and draft reports
- Direct connection to hospital imaging systems (PACS / DICOM C-STORE from modalities)
- HL7 / FHIR integration with hospital information systems
- Native mobile apps

### 1.3 Definitions

| Term | Meaning |
| --- | --- |
| DICOM | Digital Imaging and Communications in Medicine, the standard format for medical images |
| AWS HealthImaging | Managed AWS service that stores, indexes and serves DICOM studies through DICOMweb APIs, with no servers to run |
| DICOMweb | REST services for DICOM: QIDO-RS (search), WADO-RS (retrieve), STOW-RS (store) |
| OHIF Viewer | Open-source web viewer for DICOM images, embedded in the React app |
| Study / Series / Instance | DICOM hierarchy: one examination, its image sets, and individual images |
| Case | One request for a radiology report: patient details, clinical history, studies and documents |
| Claim | A radiologist's exclusive, time-limited lock on a case |
| TAT | Turnaround time: from case submission to signed report |
| Priority | Urgency level of a case: Routine, Urgent or Emergency |
| PHI | Protected health information: any data that identifies a patient |
| RBAC | Role-based access control |
| Presigned URL | A short-lived, signed link that grants temporary access to one S3 object |

### 1.4 References

- DICOM Standard, PS3.18 Web Services (DICOMweb)
- AWS HealthImaging Developer Guide: data stores, DICOMweb APIs (STOW-RS, QIDO-RS, WADO-RS), import jobs, AWS Signature Version 4
- OHIF Viewer v3 documentation
- FastAPI and React documentation
- Tiragn problem and solution statement (Buser, 2022; Mekonen et al., 2024)

## 2. Overall description

Tiragn is a new, standalone web platform that connects scans waiting for interpretation with radiologists who have capacity to read them, wherever they are. A clinic needs only a browser and an internet connection; a radiologist needs only a laptop.

### 2.1 User classes

| Role | Who | Main goals | Device |
| --- | --- | --- | --- |
| Patient | Individual holding their own scan | Upload a scan, track status, download the report | Phone or PC |
| Referring physician | Doctor or clinic requesting a report | Submit cases with clinical history, receive reports, ask follow-up questions | PC or phone |
| Radiologist | Licensed radiologist in Ethiopia or the United States | Find cases matching their subspecialty, review images, write and sign reports | Desktop or laptop |
| Administrator | Platform operations staff | Verify radiologists, monitor turnaround, handle escalations, review audit logs | Desktop |
| System | Scheduled background jobs | Route cases, expire claims, escalate urgent cases, send notifications | n/a |

### 2.2 Operating environment

- **Browsers:** latest two versions of Chrome, Edge, Firefox and Safari.
- **Submitters:** responsive layout from 360 px wide phones upward; uploads must survive slow and unstable connections.
- **Radiologists:** desktop layout, minimum 1366 × 768, recommended 1920 × 1080 for image review.
- **Server:** serverless on AWS (Lambda, API Gateway, SQS, EventBridge); no servers to manage.

### 2.3 Design and implementation constraints

- **AWS first:** every component uses a managed AWS service where one exists; anything else needs a written reason in `docs/architecture.md`.
- **Frontend:** React 19 with TypeScript and Vite, OHIF Viewer v3 for image review, hosted on AWS Amplify Hosting.
- **Sign-in:** Amplify Gen 3 sign-in (email and password, email verification, password reset) with optional TOTP two-factor sign-in through its two-factor plugin. Roles (patient, physician, radiologist, admin) are stored in the application's `users` table, because Gen 3 tokens carry no custom group claims.
- **API:** Python 3.12 FastAPI running on AWS Lambda behind Amazon API Gateway (HTTP API), protected by AWS WAF; SQLAlchemy 2.0 and Pydantic v2. The schema is a series of SQL migrations in `frontend/migrations/`, applied by Amplify Gen 3 on every deploy (Gen 3 applies only its own migrations, so Alembic is not used).
- **DICOMweb proxy:** a separate Lambda function with response streaming (function URL), so large image responses are streamed rather than buffered.
- **Real time:** Amazon API Gateway WebSocket API with Lambda.
- **Database:** Amplify managed PostgreSQL.
- **Imaging:** AWS HealthImaging, one data store per environment, accessed through its DICOMweb APIs. For local development only, Orthanc with the DICOMweb plugin stands in for HealthImaging.
- **Documents:** Amazon S3 for every non-DICOM file: license documents, non-DICOM images, referral letters and report PDFs.
- **Background work:** Amazon SQS queues processed by Lambda; S3 event notifications start ingestion; Amazon EventBridge Scheduler fires one-time timers for claim expiry and escalation.
- **Notifications:** Amazon SES for email and AWS End User Messaging for SMS.
- **Infrastructure as code:** AWS CDK for everything outside the Amplify app.
- **Time:** every timestamp is stored in UTC; each user sees times in their own time zone.
- **Network:** the browser never calls AWS HealthImaging directly and never holds AWS credentials; the API checks permissions on every request, then signs the call to HealthImaging with AWS Signature Version 4 using its IAM role.
- **Demo data:** the public deployment uses only anonymized, publicly available datasets.

### 2.4 Assumptions and dependencies

- Submitting facilities have internet access, even if slow.
- Every radiologist holds a valid license that an administrator can verify.
- Email is sent through Amazon SES and SMS through AWS End User Messaging; a local Ethiopian SMS gateway is the fallback if delivery to Ethiopian numbers is not supported.
- Patients or physicians hold the right to share the images they upload.
- Open question: which Ethiopian regulatory approvals apply to cross-border reporting before a clinical launch.

## 3. System architecture

Tiragn runs serverless on AWS: Amplify hosts the React app and provides sign-in and the database, API Gateway and Lambda run the FastAPI API, and SQS, EventBridge Scheduler and Lambda run background work. Every part is a managed AWS service, so there are no servers to patch and idle cost is close to zero.

&#91;embedded content: System architecture · serverless on AWS\]

The FastAPI API on Lambda is the single gatekeeper: it verifies the Amplify sign-in token (JWT, checked against the backend's JWKS endpoint), loads the user's role from PostgreSQL, checks per-case access, and signs every DICOMweb call to AWS HealthImaging with its IAM role. Background work is event-driven: SQS carries ingestion, PDF and notification jobs, and EventBridge Scheduler fires claim expiry and escalation at exact times.

### 3.1 Components

| Component | AWS service / technology | Responsibility |
| --- | --- | --- |
| Web app | React 19, TypeScript, Vite, TanStack Query, Tailwind CSS on AWS Amplify Hosting | All user screens: submission, queue, reporting, admin |
| Image viewer | OHIF Viewer v3 (Cornerstone3D, HTJ2K decoding) | DICOM review, loaded through the DICOMweb proxy |
| Sign-in | Amplify Gen 3 sign-in (email and password, optional TOTP two-factor); roles in the `users` table | Accounts, email verification, password reset, optional two-factor |
| API | FastAPI on AWS Lambda, Amazon API Gateway (HTTP API), AWS WAF | Business rules, per-case access, claims, presigned URLs |
| DICOMweb proxy | AWS Lambda with response streaming (function URL) | Access check, SigV4 signing, streaming images from HealthImaging |
| Real-time events | Amazon API Gateway WebSocket API + Lambda | Queue, status, escalation and message events |
| Database | Amplify managed PostgreSQL | Users, cases, claims, reports, messages, audit, WebSocket connections |
| Background jobs | Amazon SQS (with dead-letter queues) + Lambda | Ingestion, PDF generation (WeasyPrint in a Lambda container image), notifications |
| Timers | Amazon EventBridge Scheduler | One-time schedules per case (claim expiry, escalation); daily license expiry check |
| Medical imaging store | AWS HealthImaging | Store, index and serve DICOM studies through DICOMweb |
| Object storage | Amazon S3 | Uploads, documents, non-DICOM images, report PDFs, license scans |
| Notifications | Amazon SES; AWS End User Messaging (SMS) | Email and SMS alerts |
| Security and operations | AWS Secrets Manager, AWS KMS, Amazon CloudWatch, AWS X-Ray, AWS CloudTrail, AWS Budgets | Secrets, encryption, logs, traces, AWS-level audit, cost alarms |
| Infrastructure | AWS CDK | Everything outside the Amplify app defined as code |

### 3.2 Key flows

**Upload and ingestion**

1. The browser creates a draft case through the API and receives multipart presigned S3 URLs.
2. The browser uploads directly to S3, resuming any interrupted part.
3. On submit, the API marks the case Submitted and sends an ingestion message to SQS.
4. The ingestion Lambda validates the files and imports DICOM into HealthImaging with STOW-RS; studies over 1 GB use a HealthImaging import job that reads directly from S3.
5. The Lambda links the image sets to the case, sets status to Queued, pushes `queue.case_added` over the WebSocket API to on-duty radiologists, and creates an EventBridge schedule to escalate the case if nobody claims it in time.

**Image review**

1. A radiologist claims the case; the API records the claim atomically in PostgreSQL, deletes the escalation schedule and creates a claim-expiry schedule.
2. The OHIF viewer requests studies from the DICOMweb proxy with the user's Amplify sign-in token.
3. The proxy checks that this radiologist holds the active claim, signs the request with SigV4 and streams the response from HealthImaging.

**Report delivery**

1. The radiologist signs; the API locks the report, stores its hash, deletes the claim-expiry schedule and sends a delivery job to SQS.
2. A Lambda renders the PDF to S3, then sends email through SES and SMS through AWS End User Messaging.
3. The submitter opens the link; the API checks access and returns a 15-minute presigned URL to the PDF.

## 4. Functional requirements

Every requirement has an ID for tracing to code and tests. Priority: **Must** = required for launch, **Should** = expected for launch, **Could** = if time allows.

### 4.1 Case lifecycle

A case moves through these statuses in order; side exits are noted.

1. **Draft**: created, files uploading. Can be cancelled.
2. **Submitted**: submitter confirmed; ingestion starts.
3. **Ingesting**: DICOM files imported into HealthImaging and validated. On failure → **Ingest failed**, submitter notified to re-upload.
4. **Queued**: visible to eligible on-duty radiologists. Can be cancelled by the submitter.
5. **Claimed**: locked to one radiologist. Released or expired → back to **Queued**.
6. **In review**: report draft saved at least once.
7. **Reported**: report signed and delivered. Final.
8. **Amended**: an addendum signed after reporting. Final.

### 4.2 Accounts and authentication (FR-AUTH)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-AUTH-01 | Users register with name, email and password through Amplify Gen 3 sign-in, then complete their profile with phone and role (patient, physician or radiologist). Administrators are created only by another administrator; the first administrator of each environment (admin@tiragn.com.et) is created by an operator command with the email already confirmed. | Must |
| FR-AUTH-02 | Amplify sign-in verifies email ownership by emailed link before first login (`emailAndPassword.requireEmailVerification: true` in `amplify.jsonc`; it is off by default); the API also rejects tokens whose `email_verified` claim is false. Auth email is sent through our own Amazon SES SMTP server (`platform.customEmail.smtp`), because the default shared sender is capped at 100 emails per account per day. | Must |
| FR-AUTH-03 | Users sign in through Amplify sign-in and receive a session and a signed JWT; the API verifies the token's signature (against the backend's JWKS), expiry, issuer and audience on every request, then loads the user's role and status from the `users` table. | Must |
| FR-AUTH-04 | Users reset forgotten passwords through Amplify sign-in's emailed reset link (valid 1 hour). | Must |
| FR-AUTH-05 | Every user may turn on TOTP two-factor sign-in (Amplify sign-in two-factor plugin) from Settings, and turn it off with their password. It is optional for every role. When it is on, sign-in and report signing also ask for the authenticator code. | Should |
| FR-AUTH-06 | Every API request is authorized by role and, for case data, by the per-case access rule in FR-SEC. | Must |
| FR-AUTH-07 | Users set their time zone; it defaults to the browser's time zone. | Must |
| FR-AUTH-08 | On first sign-in the user completes onboarding (`POST /me/onboarding`), which creates their `users` row linked to the sign-in account; the role is stored there, `admin` can never be self-selected, and only administrators can change a role afterwards. | Must |
| FR-AUTH-09 | Every signed-in user has a Settings page at `/settings`, opened from the profile menu (the avatar in the header drops down the name, email, role, Settings and Sign out): profile (full name, mobile number, time zone; email shown read-only) saved with `PATCH /me`; notification channels per type (FR-NTF-04; the critical-finding text message cannot be turned off, FR-NTF-03); password change through Amplify Gen 3 sign-in; two-factor sign-in, turned on or off there (FR-AUTH-05); and Sign out. The sign-in, confirm-email and onboarding screens have no Sign out button; the confirm-email and onboarding screens offer "Use a different account" instead. | Must |

### 4.3 Radiologist verification (FR-VER)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-VER-01 | A radiologist submits license number, issuing authority, country (Ethiopia or the United States, the only two choices), expiry date, subspecialties and a scan of the license (PDF or image, stored in S3), and a CV. They may add qualifications (a degree, a specialty certificate, an MSc or a PhD), each with its name, institution and scan; a qualification needs no expiry date. | Must |
| FR-VER-02 | A radiologist cannot see the queue or any case until an administrator approves them. Approval needs a verified, unexpired practising license and a CV; qualifications support the decision but never give access on their own. | Must |
| FR-VER-03 | Administrators approve or reject with a written reason; the radiologist is notified by email. | Must |
| FR-VER-04 | The system suspends access automatically when a license passes its expiry date and notifies the radiologist 30 days before. Administrators verify each license, including renewals: only a verified, unexpired license with its uploaded scan gives access. An administrator can decline a single new license without removing access that rests on another verified license. | Should |
| FR-VER-05 | Approved radiologists display a verified badge with name, country and subspecialties on their reports. | Must |

### 4.4 Case submission (FR-SUB)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-SUB-01 | A submitter creates a case with patient name, sex, date of birth, modality (CR/DX, CT, MR, US, MG, other), body part, clinical history, clinical question and priority. | Must |
| FR-SUB-02 | A submitter uploads DICOM files individually, as folders or as a ZIP archive. | Must |
| FR-SUB-03 | A submitter can upload non-DICOM images (JPEG, PNG) such as photos of printed film, and supporting documents (PDF) such as referral letters and prior reports. | Must |
| FR-SUB-04 | Uploads go directly from the browser to S3 using resumable multipart presigned URLs, so an interrupted upload continues where it stopped. | Must |
| FR-SUB-05 | The upload screen shows per-file progress and a clear error for any rejected file. | Must |
| FR-SUB-06 | A physician can submit on behalf of a patient and remains the case owner. | Must |
| FR-SUB-07 | A submitter can cancel a case until it is claimed. | Must |
| FR-SUB-08 | A submitter sees the live status of each case and its timestamps. | Must |

### 4.5 DICOM ingestion and storage (FR-DCM)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-DCM-01 | After submission, a worker reads the uploaded files from S3, validates them as DICOM (preamble and DICM marker) and imports them into AWS HealthImaging through STOW-RS; studies larger than 1 GB use a HealthImaging import job that reads directly from S3. | Must |
| FR-DCM-02 | The system links each study to its case by StudyInstanceUID and HealthImaging image set ID. | Must |
| FR-DCM-03 | Non-DICOM images are kept in S3 and shown in a simple image viewer alongside the case. | Must |
| FR-DCM-04 | Files that fail validation are listed to the submitter with the reason; valid files in the same case still ingest. | Must |
| FR-DCM-05 | Raw upload files in the S3 staging prefix are deleted 7 days after successful ingestion. | Should |
| FR-DCM-06 | Ingestion of a 300-image CT study completes within 5 minutes of submission under normal load. | Should |
| FR-DCM-07 | An option strips patient-identifying DICOM tags on ingestion, used for the public demo. | Should |

### 4.6 Case queue and routing (FR-Q)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-Q-01 | Approved radiologists see a live queue of Queued cases matching their declared modalities and subspecialties. | Must |
| FR-Q-02 | The queue is sorted by priority (Emergency, Urgent, Routine), then by time waiting, oldest first. | Must |
| FR-Q-03 | Each queue row shows priority, modality, body part, image count, clinical question, time waiting and time left to the target turnaround. | Must |
| FR-Q-04 | The queue updates in real time (within 2 seconds) when cases are added, claimed or released, without a page reload. | Must |
| FR-Q-05 | Radiologists filter the queue by modality, priority and subspecialty. | Must |
| FR-Q-06 | A new Emergency case triggers an in-app alert to every eligible on-duty radiologist. | Must |

### 4.7 Claiming (FR-CLM)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-CLM-01 | A radiologist claims a case in one click; the claim is atomic, so if two radiologists click at once, exactly one succeeds and the other is told the case was taken. | Must |
| FR-CLM-02 | A claimed case disappears from every other radiologist's queue immediately. | Must |
| FR-CLM-03 | A radiologist can release a claim with a reason; the case returns to the queue. | Must |
| FR-CLM-04 | A claim expires and the case returns to the queue if no report draft is saved within the claim timeout (default 30 minutes for Emergency, 60 minutes otherwise; configurable). | Must |
| FR-CLM-05 | A radiologist reads one case at a time: they must sign the report on their current case, or release it, before claiming another. Any eligible radiologist may claim any queued case. | Must |

### 4.8 Image viewing (FR-VIEW)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-VIEW-01 | The claiming radiologist opens the study in an embedded OHIF viewer that loads images through the FastAPI DICOMweb proxy. | Must |
| FR-VIEW-02 | The viewer supports scroll, zoom, pan, window/level presets, length and angle measurement, and multi-series layout. | Must |
| FR-VIEW-03 | The case panel beside the viewer shows clinical history, clinical question, priority, attachments and prior messages. | Must |
| FR-VIEW-04 | The first image of a chest X-ray displays within 5 seconds on a 10 Mbps connection. | Should |
| FR-VIEW-05 | Case owners (the submitter and the referring physician) do not see the images or DICOM studies of their cases: they sent them. Only radiologists (with a claim or the signed report) and admins view images; the DICOMweb proxy and image file downloads refuse case owners. Owners still open the documents they attached and the signed report. | Must |

### 4.9 Reporting (FR-RPT)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-RPT-01 | A radiologist writes the report in a structured template with sections: Clinical information, Technique, Comparison, Findings, Impression and Recommendations. | Must |
| FR-RPT-02 | Templates exist per modality and body part (for example Chest X-ray, CT Brain, Abdominal ultrasound); administrators can add and edit templates. | Must |
| FR-RPT-03 | Drafts auto-save every 15 seconds and on every section change. | Must |
| FR-RPT-04 | The radiologist can flag a critical finding, which marks the report and triggers the critical-result notification in FR-NTF-03. | Must |
| FR-RPT-05 | Signing requires the radiologist to re-enter their password, plus their TOTP code when two-factor is on; the signed report is locked and stored with signer, time and a content hash. | Must |
| FR-RPT-06 | On signing, the system generates a PDF with facility details, patient details, report sections, radiologist name, credentials and signature block (the radiologist's signature and the Tiragn stamp), a report ID (e.g. RPT-9F6B-61C3-948D) and a QR code, and stores it in S3. The QR code opens a public verification page (`/verify/<report ID>`) that shows, without sign-in and without patient details, whether the report is genuine and unchanged since signing, and who signed it and when. | Must |
| FR-RPT-07 | After signing, corrections are made only through a signed addendum; the original report stays unchanged and visible. | Must |

### 4.10 Delivery and notifications (FR-NTF)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-NTF-01 | When a report is signed, the submitter receives an email and an SMS with a secure link to the report. | Must |
| FR-NTF-02 | Reports are downloaded only through presigned S3 URLs valid for 15 minutes, issued after an access check. | Must |
| FR-NTF-03 | A report with a critical finding sends an additional SMS marked critical to the submitter and the referring physician. | Must |
| FR-NTF-04 | Users receive notifications for case status changes, claim, report, addendum and new messages, and can choose email, SMS or in-app for each type. | Should |
| FR-NTF-05 | Every notification attempt and its delivery status is logged. | Must |

### 4.11 Follow-up messaging (FR-MSG)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-MSG-01 | Each case has a message thread between the submitter and the claiming or reporting radiologist. | Must |
| FR-MSG-02 | Messages support text and file attachments stored in S3. | Should |
| FR-MSG-03 | The thread stays open for 30 days after the report is signed, then becomes read-only. | Should |

### 4.12 Availability, coverage and escalation (FR-SHF)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-SHF-01 | Radiologists set weekly availability windows in their own time zone, plus one-off unavailable dates. | Must |
| FR-SHF-02 | The system computes who is on duty at any moment from these windows, so Ethiopian radiologists cover the Ethiopian day and radiologists in the United States cover the Ethiopian night. | Must |
| FR-SHF-03 | A radiologist can switch "Available now" on or off at any time, overriding the schedule. | Must |
| FR-SHF-04 | An Emergency case not claimed within 10 minutes, or an Urgent case within 30 minutes (configurable), is escalated: alerts go to every eligible radiologist, including off-duty ones who opted in, and to administrators. | Must |
| FR-SHF-05 | Target turnaround times are configurable per priority (defaults: Emergency 1 hour, Urgent 4 hours, Routine 24 hours); cases near or past target are highlighted in the queue and dashboard. | Must |
| FR-SHF-06 | The administrator dashboard shows a 24-hour coverage bar (in Ethiopian time) with the number of on-duty radiologists per hour, highlighting uncovered hours. | Should |

### 4.13 Administration (FR-ADM)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-ADM-01 | Administrators review pending radiologist applications with their license documents. Every active administrator is notified in the app and by email each time a radiologist submits a license, CV or qualification for review. | Must |
| FR-ADM-02 | Administrators see all cases with filters by status, priority, modality, radiologist and date. | Must |
| FR-ADM-03 | Administrators can reassign or release a claim and suspend any user, with a mandatory reason. | Must |
| FR-ADM-04 | The dashboard shows median and 90th-percentile turnaround time overall, per priority and per hour of submission (Ethiopian time), cases per day, and cases per radiologist. | Must |
| FR-ADM-05 | Administrators manage report templates, priority targets, claim timeouts and escalation thresholds. | Must |
| FR-ADM-06 | Administrators export case and turnaround data as CSV. | Should |

### 4.14 Audit (FR-AUD)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-AUD-01 | The system records every login, case view, image access, file download, claim, release, report save, sign, addendum, and administrative action, with user, time, IP address and case. | Must |
| FR-AUD-02 | Audit records are append-only; no user, including administrators, can edit or delete them through the application. | Must |
| FR-AUD-03 | Administrators search the audit log by user, case, action and date range. | Must |

### 4.15 Public landing page (FR-WEB)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-WEB-01 | Everyone opening `/` sees the public landing page, signed in or not. It has a sticky navigation bar: the logo at the top left always goes to `/` (in the app too), section links (How it works, Day and night, Who it is for, Safety) scroll to their sections, and the right side shows "Sign in" and "Create account" to signed-out visitors, or, to signed-in users, a link to their own work area (My cases, Cases, Reading queue or Dashboard) and the same profile menu as the app (avatar → name, email, role, work area, Settings, Sign out; FR-AUTH-09). On a phone the links fold into a menu button. Sign-in is at `/sign-in`, and any other path a signed-out visitor opens shows sign-in. | Must |
| FR-WEB-02 | The landing page states the problem and the solution strongly and concisely. **Problem:** the radiologist shortage as one headline figure (One radiologist for every 350,000 people; about 350 radiologists for 120 million people), with the cited study's own sentence quoted in italics and its reference directly under it (no list of consequences). **Solution:** "Send the Scan, not the patient." ("Scan" capitalized and highlighted): one secure platform links every waiting scan to a qualified radiologist wherever they are; a clinic needs only a browser, a radiologist only a laptop; a national service built on today's workforce. It also explains how it works (upload, read, report), day-and-night coverage with a 24-hour coverage bar in Ethiopian time, who it is for, and the safeguards, with "Create account" and "Sign in" links. The headline is "Our Radiologists read your Scan, day and night." (in two lines: "Our Radiologists read" / "your Scan, day and night."; "Radiologists" and "Scan" capitalized and highlighted in the accent colour) (never "day or night"); the day-and-night split (day cases read by radiologists in Ethiopia, night cases by radiologists in the United States) is shown once, in the Day and night section, not repeated in the first screen. Directly under the headline comes the line that says why it matters: "**Your scan doesn’t wait for morning. Emergencies escalate in minutes.**" (an unclaimed Emergency case alerts every eligible radiologist and the administrators after the escalation timeout, 10 minutes by default; FR-SHF-04) Day and night mean the hour a case arrives in Ethiopian time; captions, the coverage bar legend, role descriptions and page metadata say "day cases" and "night cases", never "by day" / "overnight" or "covers". Wherever the text means the medical image (the DICOM study or photos of films), "Scan" is capitalized: "Scan", "Scans", "Send a Scan". | Must |
| FR-WEB-03 | The landing page states every claim truthfully: features only if they exist, and statistics only if they come from a published source that is cited on the page beside them (currently Mekonen et al., *Artificial Intelligence in Radiology for Ethiopia*, Ethiopian Journal of Health Sciences, 2024). | Must |
| FR-WEB-04 | The landing page is static: it makes no API calls, so it loads quickly on a slow connection and still works while the backend is paused. It works on a phone and meets WCAG 2.1 AA (the coverage bar has a text alternative and a legend, so color is never the only cue). | Must |
| FR-WEB-05 | The brand color is `#025672` (RGB 2, 86, 114; HSL 195°, 97%, 23%). It is used for the logo, primary buttons, links and focus outlines across the app. The day (Ethiopia) and night (United States) series colors on charts stay as they are. | Must |
| FR-WEB-06 | The landing page uses real photographs of radiologists and clinicians at work: the first screen shows radiologists reviewing a CT scan and a chest X-ray, uncovered beside the headline (text on the left, photo on the right; photo above the text on a phone); further photos show scans being read by day and by night, and a doctor with a patient. They are licensed for commercial use and credited in `docs/image-credits.md`. Each photo is kept at 3840 px wide (4K) where the original allows (the team-supplied first-screen photo is 1280 px and is never upscaled) and served responsively in AVIF, WebP and JPEG at 640, 1280, 1920 and 3840 px, so a 4K screen gets the full-resolution image and a phone on a slow connection downloads only the small one. Images below the first screen load lazily; every photo has descriptive alternative text and fixed dimensions so the page does not shift while loading. | Must |
| FR-WEB-07 | Typography: landing page and sign-in headlines use Fraunces (a serif with optical sizing), all other text uses DM Sans, the logo wordmark uses Plus Jakarta Sans, and Amharic text uses Noto Sans Ethiopic. Fonts are self-hosted with the app (no third-party font requests) and split by character set, so the browser downloads only what a page uses. | Should |
| FR-WEB-08 | Logo: a 24-hour dial in Ethiopian time. The teal arc is the day shift (08:00 to 20:00, Ethiopia), the orange arc the night shift (20:00 to 08:00, United States), and the hands show 2 a.m. It is used with the wordmark "Tiragn" and "ጥራኝ" in the navigation bar, footer, app header and sign-in pages, and on its own (on a teal tile) as the favicon and app icons. All logo files are generated from one script (`frontend/scripts/logo.py`) and kept in `logo/` (at the repo root). | Should |

### 4.16 AI assistant (FR-AI)

Our radiologists and administrators can use an AI chat to help with their work, such as preparing reports and summarizing. The AI service is the user's own: they bring their own API key; Tiragn provides no AI service.

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-AI-01 | A chat page at `/assistant`, opened from "AI assistant" in the navigation, is available to radiologists and administrators only. Patients and physicians do not see it. | Must |
| FR-AI-02 | The chat accepts typed text and images (attach, paste or drag; up to 4 per message), streams the reply, and offers Stop, New chat and Copy on each reply. Images are only those the user adds; the assistant has no access to cases or other Tiragn data. | Must |
| FR-AI-03 | The user picks a model: Gemini 4 Neon (preselected), Gemini 4 Carbon, Claude Opus 5.5, Claude Fable 5.2, GPT-6 Astra, GPT-6.2 Sol, and Amazon Ergo 1.0 (text only). No model is labelled as recommended. | Must |
| FR-AI-04 | The user adds their own API key for the model's provider (Google, Anthropic, OpenAI or Amazon Bedrock). The key stays in the user's browser for the session only: it is removed when the tab closes and at sign-out, and is never stored on the device. The browser sends it only to that provider; Tiragn's servers never receive the key or the conversation. | Must |
| FR-AI-05 | The key form explains, for each provider, how to create a limited key (restricted to the model API and with a spending limit), and links to the provider's key page. | Must |
| FR-WEB-09 | A Privacy Policy at `/privacy` and Terms of Service at `/terms` are public (signed in or not), static, linked from the site footer and from the sign-up form ("By creating an account, you agree to…"). They describe only how Tiragn actually works (FR-WEB-03): the data collected, who can see a case (FR-SEC-01), where data is stored (AWS, eu-north-1; images in eu-west-1), the processors (AWS, SES, End User Messaging), retention (FR-SEC-14), the demonstration notice (no real patient data), and that Tiragn is not for emergencies. They must be reviewed by a lawyer before any clinical use. | Must |
| FR-WEB-10 | Patients and referring physicians can use Tiragn in Amharic or English: one switch on the public pages, sign-in pages and their own screens, kept in the browser and saved to the profile (`users.language`). In-app notifications, emails and text messages to that person are sent in the chosen language. Radiologist and administrator screens stay in English. | Should |
| FR-WEB-11 | Text written in Amharic (clinical history and question, messages) is translated into English with Amazon Translate for our radiologists in Ethiopia and in the United States; English from our radiologists (messages, signed reports and addenda) is translated into Amharic when a patient or referring physician on the case uses Amharic. Both are shown side by side, Amharic on the left and English on the right, with the translated side marked as machine translation. The original is never replaced; the signed English report, its fingerprint and its signature stay the official record. A failed translation never blocks the case. | Should |

## 5. Data model

Amplify managed PostgreSQL holds application data; AWS HealthImaging holds DICOM studies; S3 holds every other file. All primary keys are UUIDs and every table carries `created_at` and `updated_at` in UTC.

| Table | Key fields | Notes |
| --- | --- | --- |
| users | id, email (unique), phone, auth\_user\_id (unique; the Amplify sign-in user id, JWT `sub`), full\_name, role (patient, physician, radiologist, admin), status (active, suspended), timezone | One row per account |
| radiologist\_profiles | user\_id, country, subspecialties\[\], modalities\[\], verification\_status (pending, approved, rejected, expired), verified\_by, verified\_at, rejection\_reason, available\_now | Gate for queue access |
| licenses | id, radiologist\_id, license\_number, issuing\_authority, country, expires\_on, document\_s3\_key | Scan of the license in S3 |
| availability\_windows | id, radiologist\_id, weekday, start\_local, end\_local, timezone | Weekly schedule in the radiologist's own zone |
| unavailable\_dates | id, radiologist\_id, date\_from, date\_to | Leave and exceptions |
| cases | id, case\_number (human-readable), submitter\_id, referring\_physician\_id, patient\_name, patient\_sex, patient\_dob, modality, body\_part, clinical\_history, clinical\_question, priority, status, target\_due\_at, submitted\_at, reported\_at, cancelled\_at | Core entity; status follows section 4.1 |
| case\_studies | id, case\_id, datastore\_id, image\_set\_id, study\_instance\_uid, series\_count, instance\_count, ingest\_status, ingest\_error | Link between a case and HealthImaging |
| case\_files | id, case\_id, kind (dicom\_upload, image, document, message\_attachment), s3\_key, file\_name, mime\_type, size\_bytes, sha256, uploaded\_by | Every S3 object tied to a case |
| claims | id, case\_id, radiologist\_id, claimed\_at, expires\_at, released\_at, release\_reason, active | Partial unique index on (case\_id) where active = true guarantees one active claim |
| report\_templates | id, name, modality, body\_part, sections (JSON), active | Managed by administrators |
| reports | id, case\_id, radiologist\_id, template\_id, sections (JSON), critical\_finding, status (draft, signed), signed\_at, content\_sha256, pdf\_s3\_key | One report per case |
| addenda | id, report\_id, radiologist\_id, text, signed\_at, content\_sha256, pdf\_s3\_key | Corrections after signing |
| messages | id, case\_id, sender\_id, body, attachment\_file\_id, created\_at | Follow-up thread |
| notifications | id, user\_id, case\_id, channel (email, sms, in\_app), type, status (queued, sent, failed), provider\_message\_id, sent\_at | Delivery log |
| escalations | id, case\_id, level, triggered\_at, notified\_user\_ids\[\] | Record of each escalation |
| settings | key, value (JSON) | Targets, timeouts, thresholds |
| audit\_logs | id, actor\_id, action, case\_id, target\_type, target\_id, ip\_address, user\_agent, details (JSON), created\_at | Append-only; application role has INSERT and SELECT only |

**S3 layout** (one private bucket per environment):

- `uploads/{case_id}/{upload_id}/...` staging for raw uploads, deleted after ingestion
- `cases/{case_id}/images/...` non-DICOM images
- `cases/{case_id}/documents/...` referral letters and prior reports
- `reports/{case_id}/{report_id}.pdf` and `reports/{case_id}/addenda/{addendum_id}.pdf`
- `licenses/{radiologist_id}/{license_id}.{ext}`
- `messages/{case_id}/{message_id}/...`

## 6. API specification

FastAPI on AWS Lambda exposes a versioned REST API under `/api/v1` through Amazon API Gateway, documented automatically with OpenAPI at `/api/docs`. Every request carries an Amplify sign-in JWT (`Authorization: Bearer`). Requests and responses are JSON; errors use a consistent body `{"error": {"code", "message", "details"}}`. Real-time events use a separate API Gateway WebSocket API, and DICOMweb is served by a streaming Lambda function (section 6.5).

### 6.1 Authentication

Sign-up, email verification, sign-in, session refresh, password reset and two-factor run through Amplify Gen 3 sign-in in the frontend; the API owns the user profile and role.

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET, PATCH | /me | Authenticated | Read and update own profile and time zone |
| POST | /me/onboarding | Authenticated, no profile yet | Create the users row with phone, role (patient, physician or radiologist) and time zone |
| POST | /admin/users | Admin | Create an administrator account |

### 6.2 Radiologists

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET, PUT | /radiologists/me/profile | Radiologist | Subspecialties, modalities, country |
| POST | /radiologists/me/licenses | Radiologist | Submit license details and get presigned upload URL |
| GET, PUT | /radiologists/me/availability | Radiologist | Weekly windows and unavailable dates |
| POST | /radiologists/me/available-now | Radiologist | Toggle on-duty override |

### 6.3 Cases and uploads

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| POST | /cases | Patient, Physician | Create draft case |
| POST | /cases/{id}/uploads | Owner | Start multipart upload; returns upload ID and presigned part URLs |
| POST | /cases/{id}/uploads/{upload\_id}/complete | Owner | Complete multipart upload and register file |
| POST | /cases/{id}/submit | Owner | Submit case; queues ingestion job |
| POST | /cases/{id}/cancel | Owner | Cancel before claim |
| GET | /cases | Owner, Admin | List own cases (admin: all, with filters) |
| GET | /cases/{id} | Owner, Claiming or reporting radiologist, Admin | Case detail, studies, files, status history |
| GET | /cases/{id}/files/{file\_id}/download | Same as above | Presigned download URL (15 minutes) |

### 6.4 Queue and claims

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | /queue | Approved radiologist | Eligible queued cases; filters: modality, priority, subspecialty |
| POST | /cases/{id}/claim | Approved radiologist | Atomic claim; 409 Conflict if already claimed |
| POST | /cases/{id}/release | Claiming radiologist, Admin | Release claim with reason |
| GET | /me/claims | Radiologist | Open claims with expiry times |

### 6.5 Imaging (DICOMweb proxy)

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | /dicomweb/studies?StudyInstanceUID=... | Authorized for the case | QIDO-RS search, signed and forwarded to HealthImaging |
| GET | /dicomweb/studies/{study}/series/... | Authorized for the case | WADO-RS metadata and frames, signed and forwarded to HealthImaging |

The proxy resolves the StudyInstanceUID to its case and runs the per-case access check on every request before forwarding. It streams responses and never buffers whole studies in memory.

### 6.6 Reports

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | /report-templates?modality=&body\_part= | Radiologist | Matching templates |
| POST | /cases/{id}/report | Claiming radiologist | Create draft from template |
| PUT | /reports/{id} | Claiming radiologist | Save draft sections and critical flag |
| POST | /reports/{id}/sign | Claiming radiologist | Re-authenticate, lock, hash, generate PDF, notify |
| POST | /reports/{id}/addenda | Reporting radiologist | Create and sign addendum |
| GET | /reports/{id}/pdf | Owner, Reporting radiologist, Admin | Presigned PDF URL (15 minutes) |

### 6.7 Messages and notifications

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET, POST | /cases/{id}/messages | Owner, Claiming or reporting radiologist | Read and post follow-up messages |
| GET | /notifications | Authenticated | In-app notifications |
| PUT | /me/notification-preferences | Authenticated | Channel per notification type |

### 6.8 Administration

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | /admin/radiologists?status=pending | Admin | Applications to review |
| POST | /admin/radiologists/{id}/approve, /reject | Admin | Decision with reason |
| POST | /admin/users/{id}/suspend, /reactivate | Admin | Account control |
| POST | /admin/cases/{id}/reassign | Admin | Move claim to another radiologist |
| GET | /admin/metrics | Admin | Turnaround, volume, coverage by hour |
| GET | /admin/audit | Admin | Search audit log |
| GET, PUT | /admin/settings, /admin/report-templates | Admin | Configuration |
| GET | /admin/export/cases.csv | Admin | CSV export |

### 6.9 WebSocket events

| Event | Sent to | Payload |
| --- | --- | --- |
| queue.case\_added | Eligible on-duty radiologists | Case summary |
| queue.case\_removed | Eligible radiologists | Case ID (claimed or cancelled) |
| case.status\_changed | Case owner, claiming radiologist | Case ID, new status, time |
| case.escalated | Eligible radiologists, admins | Case ID, priority, minutes waiting |
| message.created | Thread participants | Message |

## 7. Non-functional requirements

The platform must stay fast for radiologists, forgiving for clinics on slow connections, and available around the clock.

| ID | Category | Requirement |
| --- | --- | --- |
| NFR-01 | Performance | API responses (excluding image and file transfer) complete within 300 ms at the 95th percentile under 100 concurrent users. |
| NFR-02 | Performance | Queue and status changes reach connected browsers within 2 seconds. |
| NFR-03 | Performance | The first image of a chest X-ray displays within 5 seconds on a 10 Mbps connection; a 300-image CT is scrollable within 20 seconds. |
| NFR-04 | Uploads | Uploads complete on connections as slow as 1 Mbps and resume after interruption without restarting from zero. |
| NFR-05 | Availability | 99.5% monthly uptime target for the API, viewer and queue, measured by external health checks. |
| NFR-06 | Scalability | API and job functions run on Lambda and scale automatically; HealthImaging storage scales automatically with no imaging servers to manage. |
| NFR-07 | Capacity | Version 1.0 supports 1,000 cases per day, 200 registered radiologists and 2 TB of imaging data. |
| NFR-08 | Reliability | No acknowledged upload or signed report is ever lost: S3 versioning, automated database backups. |
| NFR-09 | Usability | A radiologist reaches the viewer from the queue in at most 2 clicks; a submitter creates and submits a case in under 3 minutes. |
| NFR-10 | Time zones | All timestamps stored in UTC and displayed in the viewer's own time zone, with the zone shown. |
| NFR-11 | Accessibility | Submitter and admin screens meet WCAG 2.1 AA. |
| NFR-12 | Compatibility | Works in the browsers listed in section 2.2 with no plugin or install. |
| NFR-13 | Maintainability | Backend test coverage of at least 70%; typed TypeScript frontend; linting and formatting enforced in CI. |
| NFR-14 | Observability | Structured JSON logs in Amazon CloudWatch, AWS X-Ray traces across API Gateway, Lambda and SQS, and alarms for error rate, queue age, dead-letter messages and job failures. |

## 8. Security and privacy

Every request is authenticated, every case is visible only to the people involved in it, and every access is recorded.

| ID | Requirement |
| --- | --- |
| FR-SEC-01 | **Per-case access rule:** a user may access a case only if they are its submitter, its referring physician, the radiologist holding the active claim, the radiologist who signed its report, or an administrator. Approved radiologists see only the queue summary (no patient name) until they claim. |
| FR-SEC-02 | The access rule is enforced in FastAPI on every case, file, report, message and DICOMweb request; the frontend is never trusted for access decisions. |
| FR-SEC-03 | All traffic uses TLS 1.2 or higher; HTTP redirects to HTTPS; HSTS enabled. |
| FR-SEC-04 | Amplify sign-in stores and verifies passwords; the JWT lasts 15 minutes and is renewed from the session; sessions last at most 7 days and are revoked on sign-out or ban (the backend refuses the session's JWT within 30 seconds); the API verifies token signature (JWKS), expiry, issuer and audience on every request and reads the role and account status from the database, never from the client, so a suspended user is refused immediately. |
| FR-SEC-05 | AWS WAF on API Gateway rate-limits requests and blocks common web attacks; Amplify sign-in rate-limits every sign-in endpoint per client address (HTTP 429) and locks a user's second-factor step for up to 15 minutes after 10 wrong codes; the Amplify Hosting managed firewall protects the web app. |
| FR-SEC-06 | AWS HealthImaging is reachable only through IAM: FastAPI and the workers use least-privilege IAM roles limited to one data store, and the browser never receives AWS credentials. |
| FR-SEC-07 | S3 buckets block all public access, use server-side encryption with AWS KMS, and have versioning on; access is only through presigned URLs valid for at most 15 minutes. |
| FR-SEC-08 | The PostgreSQL database and backups are encrypted at rest. |
| FR-SEC-09 | Uploaded files are checked by type and content (DICOM marker, image and PDF signatures) and by size limit (default 2 GB per case); executables and unknown types are rejected. |
| FR-SEC-10 | Secrets (database credentials, SMS gateway keys) are kept in AWS Secrets Manager, never in code or images. |
| FR-SEC-11 | Patient names and identifiers are never written to application logs; logs reference case IDs only. |
| FR-SEC-12 | Signed reports carry a SHA-256 content hash; any mismatch on retrieval raises an alert. |
| FR-SEC-13 | The public demo runs with de-identification on ingestion (FR-DCM-07) and only anonymized public datasets. |
| FR-SEC-14 | Data retention periods for images and reports are configurable; the clinical-launch defaults are an open question pending Ethiopian regulatory guidance. |
| FR-SEC-15 | The application follows the OWASP Application Security Verification Standard (ASVS) Level 2 and passes an OWASP Top 10 review before launch. |
| FR-SEC-16 | The site sends a strict Content-Security-Policy: scripts load only from Tiragn's own site, and the page may connect only to Tiragn's own backend (sign-in, API, WebSocket, DICOMweb proxy, upload bucket) and the AI providers of FR-AI-04, so an injected script cannot send data (such as a user's AI key) anywhere else. The OHIF viewer has its own policy that allows only Tiragn's site and the DICOMweb proxy. |

## 9. Deployment and environments

Tiragn deploys as one Amplify app plus one AWS CDK stack per environment, with no servers to run. Amplify hosts the frontend and provides sign-in and the database; the CDK stack holds the Lambda functions, API Gateway, SQS, EventBridge Scheduler, HealthImaging and S3 resources.

### 9.1 Environments

| Environment | Purpose | How it runs |
| --- | --- | --- |
| Local | Development | React dev server against the `preview` AWS resources (Amplify backend, S3, SQS from `infra/`); no local stand-ins |
| Staging | Testing and demos | Full AWS stack; anonymized data only |
| Production | Live service | Full AWS stack, layout below |

### 9.2 Production layout on AWS

| Component | AWS service | Notes |
| --- | --- | --- |
| React frontend + OHIF viewer | AWS Amplify Hosting | Built from the main branch; custom domain with HTTPS |
| Sign-in | Amplify Gen 3 sign-in | Four roles in the `users` table; optional TOTP two-factor for every user |
| Database | Amplify managed PostgreSQL | Amplify Gen 3 SQL migrations; automated backups |
| API | Amazon API Gateway (HTTP API) + AWS Lambda (FastAPI) + AWS WAF | Scales to zero; Lambda versions and aliases for instant rollback |
| DICOMweb proxy | AWS Lambda function URL with response streaming | Separate function so large images stream to the viewer |
| Real-time events | Amazon API Gateway WebSocket API + Lambda | Connection IDs stored in PostgreSQL |
| Background jobs | Amazon SQS with dead-letter queues + Lambda | Ingestion, PDF generation, notifications |
| Timers | Amazon EventBridge Scheduler | Claim expiry, escalation, daily license expiry check |
| Medical imaging store | AWS HealthImaging | One data store per environment; access through IAM roles only |
| Files | Amazon S3 | Private buckets, KMS encryption, versioning, lifecycle rule for the staging prefix |
| Email and SMS | Amazon SES; AWS End User Messaging (SMS) | Verified sending domain; SMS delivery to Ethiopia confirmed before launch |
| Secrets and keys | AWS Secrets Manager; AWS KMS | Injected into Lambda at start |
| Monitoring and cost | Amazon CloudWatch, AWS X-Ray, AWS CloudTrail, AWS Budgets | Logs, traces, alarms, AWS-level audit, budget alert |

### 9.3 Delivery pipeline

1. Every pull request runs linting, type checks, unit tests and API tests in GitHub Actions.
2. Merging to `main` deploys the frontend through Amplify and runs `cdk deploy` to staging; Lambda code ships as zip packages or container images in Amazon ECR.
3. Schema migrations in `frontend/migrations/` are applied by `aws amplifygen3 deploy` before the new site version goes live; each migration stays compatible with the API version already running.
4. Production deploys from a tagged release after staging checks pass; Lambda aliases allow instant rollback.

### 9.4 Repository structure

- `frontend/`: React app, Amplify sign-in, OHIF viewer integration, API client generated from OpenAPI
- `backend/app/`: FastAPI routers, services, models, schemas, per-case access rules
- `backend/dicomweb_proxy/`: streaming Lambda that checks access and signs HealthImaging requests
- `backend/jobs/`: Lambda handlers for SQS and EventBridge Scheduler events: ingestion, PDF, notifications, claim expiry, escalation, license expiry
- `frontend/migrations/`: Amplify Gen 3 SQL migrations (schema, grants, row-level security)
- `infra/`: AWS CDK app
- `local/`: Docker Compose and Orthanc configuration for local development
- `docs/`: this SRS, architecture notes, build log, costs, proof screenshots

## 10. Acceptance criteria and build milestones

Version 1.0 is accepted when every Must requirement passes its tests and the end-to-end scenarios below succeed on staging.

### 10.1 End-to-end acceptance scenarios

| # | Scenario | Expected result |
| --- | --- | --- |
| AC-01 | A radiologist registers and uploads a license; an admin approves it. | The radiologist sees the queue only after approval and receives an approval email. |
| AC-02 | A physician creates an Urgent chest X-ray case and uploads a ZIP of DICOM files over a throttled 1 Mbps connection, interrupted once. | Upload resumes, case reaches Queued, study appears in HealthImaging linked to the case. |
| AC-03 | Two radiologists click Claim on the same case at the same moment. | Exactly one claim succeeds; the other sees "case already claimed"; the case leaves both queues. |
| AC-04 | A radiologist claims a case and saves no draft for 60 minutes. | The claim expires and the case returns to the queue with an audit entry. |
| AC-05 | A radiologist reviews the study in the viewer, writes a report with a critical finding and signs it. | PDF is generated and stored in S3; submitter gets email, SMS and a critical-result SMS; status is Reported. |
| AC-06 | The submitter downloads the report after 20 minutes using an old link. | The old link has expired; a fresh link is issued after the access check. |
| AC-07 | An Emergency case is submitted at 02:00 Ethiopian time. | Only radiologists on duty at that hour (in the United States) are alerted; if unclaimed after 10 minutes, the case escalates to all eligible radiologists and admins. |
| AC-08 | A user who is not part of a case requests its files, report or DICOMweb URLs directly. | Every request returns 403 and is written to the audit log. |
| AC-09 | The reporting radiologist adds an addendum. | Original report unchanged; addendum PDF delivered; status Amended. |
| AC-10 | An admin opens the dashboard. | Turnaround by priority and by hour of submission, 24-hour coverage bar and case volume are shown and match the database. |
| AC-11 | A signed-out visitor opens the public URL on a phone. | The landing page loads without calling the API, shows the coverage bar, and its "Sign in" and "Create account" links open those pages. |

### 10.2 Build milestones

Version 1.0 is built in six one-week sprints, each ending with its features deployed to staging, so the platform is live and submitted by January 15, 2027: our own target, two weeks ahead of the official deadline (January 30, 2027, 11:59 p.m. PT), because the official rules also say judging starts January 16. The app stays live through judging (to February 12, 2027), the finalist revision week and the winner announcement.

&#91;embedded content: Build timeline · 6 weekly sprints to January 15, 2027\]

| Sprint | Delivers | Requirements |
| --- | --- | --- |
| 1. Foundation and auth | Repo, Amplify app, AWS CDK stack, database schema, Amplify sign-in, roles, time zones | FR-AUTH, FR-SEC-01 to 05 |
| 2. Case submission and ingest | Case form, resumable S3 uploads, HealthImaging ingestion, case status | FR-SUB, FR-DCM |
| 3. Queue, claims and viewer | Live queue, atomic claims, claim expiry, OHIF viewer via DICOMweb proxy | FR-Q, FR-CLM, FR-VIEW |
| 4. Reporting and delivery | Templates, drafts, signing, PDF, email and SMS, messages | FR-RPT, FR-NTF, FR-MSG |
| 5. Admin, coverage, escalation | License approval, availability windows, escalation, dashboard, audit log | FR-VER, FR-SHF, FR-ADM, FR-AUD |
| 6. Deploy, test, demo, article | AWS production deploy, acceptance scenarios AC-01 to AC-10, demo data, video, article | Section 10.1 |
