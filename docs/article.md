# Send the Scan, not the patient: round-the-clock teleradiology for Ethiopia on AWS Amplify

*Ethiopia has one radiologist for every 350,000 people, and a scan taken at night can wait until morning to be read, even in an emergency. But when it is 2 a.m. in Addis Ababa, it is 6 p.m. in New York. Tiragn turns that time difference into a night shift: our radiologists in Ethiopia read by day, our radiologists in the United States read through the Ethiopian night, and no scan has to wait for morning.*

![Tiragn: our radiologists read your Scan, day and night](https://raw.githubusercontent.com/sefineh-ai/tiragn-aws-amplify/main/docs/screenshots/banner.png)

**At a glance**

- **The crisis:** Ethiopia has one radiologist for every 350,000 people.<sup>[[1]](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/)</sup> After dark, even an emergency scan can wait hours for morning, and researchers in Ethiopia have recorded delays in diagnosis that ended in "disease complications or sometimes death".<sup>[[3]](https://doi.org/10.1186/s12913-023-09652-9)</sup>
- **The insight:** Ethiopia's missing night shift already exists, in the United States. When it is 2 a.m. in Addis Ababa, it is 6 p.m. in New York, and our radiologists there are wide awake.
- **The solution:** Tiragn, a live teleradiology platform on AWS Amplify. Our radiologists in Ethiopia read by day, our radiologists in the United States read through the Ethiopian night, and every hour is covered without anyone working a night shift.
- **The proof:** in our public tour, a 2 a.m. emergency chest CT is read in New York and signed 39 minutes after upload, more than five hours before the morning shift would have opened it.
- **The trust:** every report is signed with an AWS KMS key, and the QR code on it lets anyone prove in seconds, with no account, that the report is genuine and unchanged.
- **The language:** patients and physicians can write in Amharic, and our radiologists read in English. Amazon Translate carries every case between the two, and our own clinical term list stops it from turning tuberculosis into lung cancer.
- **The build:** AWS Amplify Gen 3 and 20 more AWS services, including Amazon EventBridge Scheduler, which escalates an unclaimed emergency at its exact minute. 145 backend tests, a browser test of the whole 2 a.m. story, CloudWatch alarms and an outside uptime check every 15 minutes keep it running.
- **The cost:** about $19 a month in production, roughly 63 cents a day.
- **See it live:** [tiragn.amplify.app](https://tiragn.amplify.app) and the [five-minute tour](https://tiragn.amplify.app/tour), no sign-in needed. Category: **#social-good**.

## A scan at 2 a.m.

It is 2 a.m. in Addis Ababa. A patient has coughed up blood twice tonight and is short of breath. The referring physician, Dr. Selam Getachew, has a chest CT but no radiologist to read it. The next shift starts at 08:00, six hours away.

On Tiragn, Dr. Getachew uploads the CT from a browser, writes the history in Amharic and marks the case Emergency. In New York it is 6 p.m., and our radiologists there are on duty. Three minutes after upload, the images are checked, de-identified and at the top of their queue, with an alert on their screens. Dr. Rachel Morgan claims the case four minutes later, before the 10-minute mark at which an unclaimed emergency alerts all of our eligible radiologists and the administrators. The history appears in English, translated by Amazon Translate, beside the Amharic original.

Dr. Morgan reads the CT slice by slice, finds a 32 mm mass in the left lung that is suspicious for cancer, and recommends further imaging and an urgent referral to a chest physician. The report is signed at 02:39, 39 minutes after upload and well inside the one-hour target for an emergency. Dr. Getachew gets a text message at once and reads the report in Amharic, beside the signed English. The QR code on the PDF lets anyone confirm it is genuine.

| The tour's 2 a.m. case | Waiting for the day shift | With Tiragn |
| --- | --- | --- |
| Signed report | After 08:00: six hours before anyone opens the scan | At 02:39, 39 minutes after upload |
| The physician hears the result | In the morning | By text message, as soon as the report is signed |
| The patient | May travel to a hospital that has a radiologist | Stays where they are: the scan travels |

This night opens the public tour of our live platform, which anyone can follow without signing in. The doctors are sample accounts, but the scan is real: a de-identified CT from a public research archive, imported and signed by the same code that handles every case. We did not write its findings by hand. We computed them from the nodule outlines that thoracic radiologists drew in the public LIDC-IDRI dataset, with recommendations based on the Fleischner Society 2017 guidelines.<sup>[[5]](https://doi.org/10.1118/1.3528204) [[6]](https://doi.org/10.1148/radiol.2017161659)</sup>

![The tour: a 02:00 emergency in Addis Ababa, reported in 39 minutes](https://raw.githubusercontent.com/sefineh-ai/tiragn-aws-amplify/main/docs/screenshots/tour.png)

## Why it matters: the problem Tiragn solves

**The scanner is not the bottleneck; the radiologist is.** A scan helps a patient only once a qualified radiologist has read it. Ethiopia has about 120 million people and, in the words of a 2024 editorial in the *Ethiopian Journal of Health Sciences*, a radiologist-to-population ratio that is "alarmingly low at 1:350,000".<sup>[[1]](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/)</sup> At that ratio, about 340 radiologists serve the entire country.

**Patients travel, and patients wait.** Of the radiologists trained at St. Paul's Hospital Millennium Medical College, one of Ethiopia's main teaching hospitals, 64% work in Addis Ababa.<sup>[[2]](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674757/)</sup> In public hospitals in the Amhara region, researchers found that patients "had to travel long distances" for imaging consultation, and recorded the price of waiting: "Delay in service and hence diagnosis resulted in disease complications or sometimes death."<sup>[[3]](https://doi.org/10.1186/s12913-023-09652-9)</sup>

**The night is the widest gap.** Remote reading already works in Ethiopia: when public hospitals in the northwest added teleradiology, the median patient waiting time fell from 43.5 hours to 4.6 hours.<sup>[[4]](https://doi.org/10.1186/s12913-025-12545-8)</sup> But remote reading still needs a radiologist who is awake. With so few radiologists, few hospitals can keep one on duty all night, so a scan taken at 2 a.m. can sit unread until the morning shift, even in an emergency.

**Tiragn's answer is the clock.** Addis Ababa is eight hours ahead of New York in winter and seven in summer. Our radiologists in Ethiopia read from 08:00 to 20:00, Addis Ababa time. At 20:00, our radiologists in the United States take over until 08:00, which in winter is noon to midnight in New York and 9 a.m. to 9 p.m. in Los Angeles. Ethiopia's night cases are read by radiologists who are wide awake, every hour is covered, and nobody works a night shift.

**Who it helps:**

- **Referring physicians** send a scan from any browser and set its priority. When the report is signed, they get a text message and can open the PDF at once.
- **Patients** send their own scan from a phone instead of traveling to a city to find a radiologist. Tiragn's screens, emails and text messages are in Amharic or English, whichever they choose.
- **Our radiologists** read on a laptop, in hours they choose: in Ethiopia by day, and in the United States during their afternoon and evening.
- **Administrators** verify every radiologist's license, see who is on duty hour by hour, and are warned days ahead about any hour that nobody covers.

## Overview of the build: what Tiragn does

Every case moves through three steps.

**1. Upload, even on a weak connection.** A physician or patient sends a DICOM study, or a photo of a film, from a phone or a computer. The browser uploads straight to Amazon S3 in 5 MB parts, so a dropped connection resumes where it stopped instead of starting over. Every DICOM study is checked and de-identified on arrival.

**2. Read by our radiologists on duty.** The case appears at once in the queue of our radiologists on duty, and an Emergency case raises an alert on their screens. Claims are atomic: if ten of our radiologists press Claim at the same instant, exactly one of them gets the case, and each radiologist holds one case at a time. If nobody claims an emergency within 10 minutes, Tiragn alerts all of our eligible radiologists on duty and the administrators at that exact minute, in the app, by email and by text message.

**3. A signed report that anyone can verify.** Our radiologists read in the OHIF viewer and write from templates that save as they type. Signing asks for their password again, and for their authenticator code when two-factor sign-in is on. A signed report is locked, corrections become signed addenda, and critical findings always go out by text message.

Only verified radiologists see cases. An administrator checks each practicing license and CV first, and an expired license closes that radiologist's queue at once. The admin dashboard measures the promise itself: turnaround from upload to signed report, by priority and by the hour a case arrived, and the share of night cases and of day cases reported within their target. The night brings a different mix of emergencies and routine cases, so the share within target is the fair comparison. Whether the night is read as fast as the day is something Tiragn measures, not something we ask anyone to take on trust.

![The signed PDF for a physician who reads Tiragn in Amharic: each section in Amharic, translated by Amazon Translate, beside the signed English, with a signature, a seal and a QR code](https://raw.githubusercontent.com/sefineh-ai/tiragn-aws-amplify/main/docs/screenshots/report-pdf.png)

## What makes Tiragn different

- **The night shift is a time zone.** Each of our radiologists sets weekly hours in their own time zone, even across midnight, and Tiragn assembles them into a 24-hour coverage bar in Addis Ababa time, so "who is on duty at 2 a.m.?" always has a live answer. Every evening a scheduled job looks seven days ahead and warns the administrators about any hour that nobody covers, while there is still time to fill it.
- **Every case has its own alarm clock.** Each case gets a one-time schedule in Amazon EventBridge Scheduler, created when the case is queued or claimed and deleted when it is claimed or signed. An unclaimed emergency escalates at its exact minute, not at the next run of a polling job, and an idle claim expires on time and returns the case to the queue.
- **Every report proves itself.** At signing, the report's SHA-256 fingerprint is signed with an asymmetric AWS KMS key (ECC P-256) whose private half never leaves AWS. The QR code on the PDF opens a public page that checks the signature against our published public key. Anyone can confirm that a report is genuine and unchanged, with no account and without seeing patient data.
- **Two languages, one official record.** Patients and referring physicians can write and read in Amharic; our radiologists read and write in English. Amazon Translate puts each translation beside its original for the history, the messages and the signed report, on screen and in the PDF. Every translation is labeled as the work of Amazon Translate, and the signed English stays the official record, so the KMS signature covers exactly what our radiologist signed.
- **A viewer that holds no credentials.** OHIF never sees an AWS or image-server credential. The app hands OHIF a fresh 15-minute sign-in token every minute, and a small wrapper adds it to each image request as it is sent, so a long read never fails halfway through a study.
- **AI help with no keys on our servers.** Our radiologists and administrators can bring their own key for Google, Anthropic, OpenAI or Amazon Bedrock. A strict Content-Security-Policy lets the key reach only that provider, and the assistant never sees a case.

![The public verification page: genuine and unchanged since signing, with no patient details](https://raw.githubusercontent.com/sefineh-ai/tiragn-aws-amplify/main/docs/screenshots/verify.png)

## How we built it on AWS Amplify

We built Tiragn with the AWS Agent Toolkit and used its `aws-amplify` skill for every Amplify step ([the installed skills](https://github.com/sefineh-ai/tiragn-aws-amplify/blob/main/docs/proof/agent-toolkit-skills.png)).

![Tiragn architecture: AWS Amplify, 20 more AWS services and an image proxy](https://raw.githubusercontent.com/sefineh-ai/tiragn-aws-amplify/main/docs/screenshots/architecture.png)

**AWS Amplify runs the core.** One `amplify.jsonc` file and one deploy command give us the hosted React site, sign-in with email verification and optional two-factor codes, and a managed PostgreSQL database whose schema is a set of SQL migrations applied on every deploy. Amplify also serves the OHIF viewer as a second single-page app under `/ohif/`, from a pinned release whose SHA-512 hash the build checks, and its managed firewall, AWS WAF with three AWS managed rule groups, guards the site and the backend. We run a preview and a production environment, and nothing reaches production before it has passed on preview.

**Sign-in shaped the design early.** Amplify Gen 3 sign-in is not an Amazon Cognito user pool: its users live in the same PostgreSQL database as our data, so the Lambda trigger we had planned, to copy each new user into the database, was never needed. The API verifies each sign-in token, a standard ES256 JWT, offline against the backend's published keys, and when an administrator suspends one of our radiologists, the sign-in service's admin routes ban the account, which ends their sessions at once.

**Serverless AWS does what Amplify does not.** One AWS CDK stack per environment reads the Amplify environment's details from the Amplify CLI and adds the rest. Each AWS service has one job:

| AWS service | Its job in Tiragn |
| --- | --- |
| AWS Amplify Hosting | The React app and the OHIF viewer, in preview and production |
| Amplify Gen 3 sign-in | Email sign-in, optional TOTP two-factor and ES256 tokens |
| Amplify managed PostgreSQL | Cases, reports, shifts, translations and the audit trail, with the schema in SQL migrations; our Lambda functions connect through IAM, with no password |
| AWS WAF (Amplify's managed firewall) | Three AWS managed rule groups in front of the site and the backend |
| AWS Lambda | Seven functions, six of them on Graviton: the API, the image proxy, image import, PDFs, notifications, timers and WebSockets, each with versions and a `live` alias for instant rollback |
| Amazon API Gateway | A throttled HTTP API with JSON access logs, and a WebSocket API that brings new cases to our radiologists as they arrive |
| Amazon SQS | Three job queues, each with a dead-letter queue; every job is safe to run twice |
| Amazon EventBridge Scheduler | A one-time schedule per case, daily license and coverage checks, and a five-minute safety sweep |
| Amazon S3 | Resumable multipart uploads and PDFs: private, versioned and encrypted, with links that expire within 15 minutes |
| AWS KMS | The ECC P-256 key that signs each report, and encryption for every stored file |
| Amazon Translate | Amharic to English and back, with our clinical term list |
| Amazon SES | Email in Amharic or English |
| AWS End User Messaging | Text messages for ready reports and critical results |
| Amazon EC2 | Orthanc, the image server, on a Graviton `t4g.small` with an encrypted disk |
| AWS Systems Manager | The image server's password in Parameter Store, and Session Manager instead of SSH |
| Amazon ECR | The PDF function's container image, with WeasyPrint and an Ethiopic font |
| Amazon CloudWatch | Structured logs, a dashboard per environment, report turnaround by shift as a metric, saved Logs Insights queries and 9 alarms per environment |
| Amazon SNS | The topic every alarm publishes to, which emails our team |
| AWS X-Ray | Active tracing on every Lambda function |
| AWS IAM | A least-privilege role for each function |
| AWS CloudFormation, through the AWS CDK | One stack per environment, with a change-set diff read before deploying |
| AWS Budgets | A monthly cost budget for the account, with email alerts on actual and forecast spend |
| AWS Cost Anomaly Detection | A monitor on every AWS service that emails us about any unexpected cost spike |

**The browser never touches the image store.** Our image viewers talk only to a DICOMweb proxy, a Lambda function that checks that this person may see this case, accepts only DICOMweb study paths and streams the images back through a response-streaming function URL with the AWS Lambda Web Adapter, so large studies are not cut off at Lambda's 6 MB response limit. Behind it runs Orthanc, an open-source image server, on one small EC2 instance whose password only our Lambda functions hold. We had planned on AWS HealthImaging, but our organization's policy allows only one region, which does not offer it. We chose Orthanc and kept the code able to switch to HealthImaging by configuration.

**Built to keep running.**

- **Tests:** 145 backend tests run against a real PostgreSQL database with the real migrations, at about 90% coverage. They include ten radiologists claiming one case at once, escalation at the exact minute, resumable uploads after a dropped connection and tamper detection on signed reports. GitHub Actions runs them on every push, with the frontend and CDK checks.
- **The whole story in a browser:** before every production deploy, a Playwright test plays the 2 a.m. story on preview, from a history written in Amharic to a report whose KMS signature the public page verifies.
- **Watching production:** a CloudWatch dashboard per environment, with report turnaround by shift written as a metric straight from the logs (CloudWatch's embedded metric format, so no extra API call); alarms on the dead-letter queues, API and image-proxy errors, queue age and fingerprint mismatches, emailed to our team through Amazon SNS; X-Ray traces; and an uptime check from outside AWS that opens the app, the tour, the API with its database and the image proxy every 15 minutes.
- **Recovery:** every trigger calls each function's `live` alias, so rolling a function back is one `aws lambda update-alias` command, with no deploy. Two operator commands find cases whose images are missing from the image store and restore them. We have already needed them, as the lessons below explain.

## Our "aha" moments

### 1. Amazon Translate turned "pulmonary tuberculosis" into "lung cancer"

We added Amazon Translate so that a physician could write in Amharic and our radiologists in the United States could still read the history. A code review found nine defects around the translation, from timeouts to character sets, and we fixed them all. Then we ran a fixed set of clinical sentences through the live service and read every translation back. The plumbing was fine. The translations were not. From Amharic, የሳንባ ነቀርሳ (pulmonary tuberculosis) came back as "lung cancer", አክታ (sputum) as "aunt" or "acne", and ደም አስሏል (coughed up blood) as "bled". From English, "mass" became the Amharic for "weight", and "suspicious for malignancy" became "suspected of an odor". In a medical report, one wrong word can change a diagnosis.

Amazon Translate is what makes Amharic possible for us at all, so we set out to make it safe for clinical words. Its custom terminology feature was our first try, but for Amharic it often left the wrong word in place, and once put "swelling" where the 32 of "32 x 27 mm" had been. So we keep our own clinical term list. Before a text goes to Amazon Translate, each listed term becomes a placeholder that Translate leaves alone, and afterwards the placeholder becomes the reviewed translation. Numbers are never touched, and if Translate drops or repeats a placeholder, we fall back to its plain output (simplified):

```python
def translate_chunk(text: str, source: str, target: str) -> str:
    text = glossary.prepare(text, source)              # "Recommend CT" -> "We recommend CT"
    protected, terms = glossary.protect(text, source)  # "32 mm mass" -> "32 mm QXA"
    if terms:
        out = glossary.restore(call_translate(protected, source, target), terms, target)
        if out is not None:                            # None: Translate lost a placeholder
            return out                                 # QXA -> እብጠት, a swelling
    return call_translate(text, source, target)        # Amazon Translate's plain output
```

Every translation is labeled "translated by Amazon Translate", the original is never replaced, and a change to the term list renews the stored translations. **The aha: check a feature's real output before its plumbing.** We had even loosened a browser test to accept "bled"; it now requires "coughed up blood" again.

### 2. The bug that could lose a signed report without a trace

Late on our first night of building, a line-by-line review against the requirements found the worst bug of the project. The API sent its SQS messages on the last line of each request handler, which looked safe (simplified):

```python
@router.post("/reports/{report_id}/sign")
def sign_report(report_id: UUID, db: Session = Depends(get_session)):
    report = reports.sign(db, report_id)
    queue.send(PDF_QUEUE, {"report_id": str(report.id)})  # the last line, so it looked safe
    return report  # but get_session commits only after this returns
```

It was not safe. FastAPI runs the commit in the dependency's teardown, after the handler has returned, so a fast worker could receive the message before the commit, read the old rows and decide there was nothing to do. A signed report might never get its PDF, a submitted case might never be imported, and nobody would know.

The fix is small: an `after_commit` helper holds each message and sends it only once the transaction has committed, and drops it if the transaction rolls back (simplified):

```python
from sqlalchemy import event
from sqlalchemy.orm import Session

def after_commit(db: Session, action) -> None:
    db.info.setdefault("after_commit", []).append(action)

@event.listens_for(Session, "after_commit")
def _send(session: Session) -> None:
    for action in session.info.pop("after_commit", []):
        action()

@event.listens_for(Session, "after_rollback")
def _drop(session: Session) -> None:
    session.info.pop("after_commit", None)
```

As a safety net, a sweep on EventBridge Scheduler runs every five minutes and re-sends anything a lost message could leave behind: cases not yet imported, signed reports without a PDF and notifications still waiting. **The aha: when a lost message can mean a lost report, "the last line" and "after the commit" are not the same thing.**

## A resource and a tip that helped us

**The resource: the `aws-amplify` skill in the AWS Agent Toolkit.** Its reference pages gave us the current Amplify Gen 3 commands and client APIs for each step, from the sign-in page and the two-step sign-in to the database migrations. Its list of what the Gen 3 backend provides told us on the first day which parts had to live outside Amplify: custom server functions, scheduled jobs and WebSockets. We designed the CDK stack around those gaps instead of finding them halfway through the build.

**The tip: connect your own Lambda functions to Amplify's managed PostgreSQL without a password.** Each Amplify Gen 3 environment has a database relay. Give the function's IAM role `amplifygen3:Connect` on the Amplify branch and `signin:CreateOAuth2Token` on the `amplifygen3.amazonaws.com` service principal, then mint a short-lived token and use it as the database password:

```python
import boto3
import certifi
from sqlalchemy import create_engine, event

def relay_token() -> str:
    signin = boto3.client("signin", region_name="eu-north-1")  # your app's region
    resp = signin.create_oauth2_token_with_iam(
        grantType="client_credentials", resource="amplifygen3.amazonaws.com"
    )
    return resp["accessToken"]  # lasts about 15 minutes: cache it and refresh it

engine = create_engine(
    f"postgresql+psycopg://amplify_admin@{RELAY_HOST}:5432/amplify",
    connect_args={"sslmode": "verify-full", "sslrootcert": certifi.where()},
)

@event.listens_for(engine, "do_connect")
def _password(dialect, conn_rec, cargs, cparams):
    cparams["password"] = relay_token()  # each new connection gets a valid token
```

Two details cost us time. The AWS CLI mints this token in another region, which our organization's region lock refused, while boto3 in our own region worked. And the relay signs you in as `amplify_admin`, which bypasses row-level security, so your API's own checks become the only gate. In Tiragn, every API path that touches a case checks access to that case first.

## What we learned, and what we would do differently

- **Pin what a stateful server is built from.** Our image server was built from "the latest Amazon Linux 2023 image", which CloudFormation looks up again on every deploy. When AWS released a new image, our next deploy replaced the server, and its disk, holding every study, was deleted with it. Every case came back, because de-identification derives each new UID from the case and the original UID: an operator command re-imported each study from its source, the public archive or the upload kept in S3 for seven days, under the same UIDs. The image is now pinned, and we read the change-set diff before every deploy that touches a stateful resource. Next time we would keep the data on a separate, retained volume from the first day.
- **Check the account's guardrails before drawing the architecture.** We designed around AWS HealthImaging before finding that our organization's policy ruled it out. Next time we would check the account's policies, and which regions offer each service, on day one.
- **Give every outside call a deadline, and keep it out of any lock.** The first version of translation waited on Amazon Translate while holding a case's row lock, with the SDK's default 60-second timeout, longer than API Gateway's 29 seconds. Code that holds a lock now uses stored translations only, and a page waits at most 10 seconds for new ones.
- **A database rollback does not undo calls to other services.** Reassigning a case to one of our radiologists who already held a case released the current claim, and changed its EventBridge schedules, before the request was refused; the rollback restored the database but not the schedules. Now every rule that can refuse a request runs before the first call outside the database.
- **Test public pages signed in as well as signed out.** The tour's viewer worked for visitors but failed for anyone signed in, because the proxy then ran the normal per-case check. We now check every public page both ways.
- **A review against the requirements found more than the tests did.** Tests written by the same hand as the code share its blind spots. Reading the code against each requirement found the lost-message bug, a path-traversal hole in the image proxy and an audit log that trusted a client-supplied IP address.

## What it costs to run

Almost everything runs inside the AWS free tier. These are the monthly costs for each of our two environments, preview and production:

| Part | Monthly cost |
| --- | --- |
| AWS Amplify: hosting, sign-in, managed PostgreSQL and its firewall (Basic plan) | $0 within the included usage |
| AWS Lambda, API Gateway, Amazon SQS, EventBridge Scheduler, Amazon S3, AWS X-Ray, Amazon SNS, AWS Systems Manager | About $0 at current volume |
| AWS KMS key that signs the reports | $1 |
| Amazon Translate, between Amharic and English | $15 per million characters: less than one cent for a 500-character clinical history, and nothing is translated twice |
| Amazon SES | $0.10 per 1,000 emails |
| Text messages (AWS End User Messaging) | Per message, at the destination country's rate |
| Amazon CloudWatch: 9 alarms, a dashboard and 2 custom metrics per environment | About $0.40 (the first 10 alarms, 3 dashboards and 10 custom metrics in the account are free) |
| AWS Budgets and AWS Cost Anomaly Detection, one of each for the account | $0 |
| Amazon ECR: the PDF function's container images, one repository for both environments | Under $1 a month in all |
| Orthanc image server: EC2 `t4g.small`, 30 GB encrypted disk, public IPv4 address | About $18 ($12 instance, $2.40 disk, $3.65 address) |

**The bottom line: about $19 a month per environment, roughly 63 cents a day.** The image server is nearly all of it; the serverless parts cost nothing when nobody is using them. What grows with use is image storage, translation and text messages. One guard keeps storage predictable: each person can upload at most 1 GB in 24 hours, so no single account can fill the image server's disk. Preview and production together cost about $40 a month, all of it covered by our AWS credits, and we track every resource and its cost in `docs/costs.md` in the repository.

## What's next

Version 1.0 does the core job: a scan goes in, and a signed report comes back, day or night. Next:

- **A clinical review of the Amharic.** Our clinical term list is a draft. Amharic-speaking clinicians must review every entry before Tiragn serves real patients.
- **Connect to where scans are made:** a direct link to hospital imaging systems (PACS), so a scanner can send a study without anyone uploading it, and HL7 and FHIR links to hospital records.
- **A lasting service:** payments for our radiologists, so the night shift can grow, and AI-assisted triage that puts the most urgent scans first.

## Category: #social-good

We entered Tiragn in the #social-good category because it takes on one of the most basic gaps in health care in Ethiopia: getting a scan read by a qualified radiologist, quickly, at any hour, in a language the patient reads. Training enough radiologists will take Ethiopia many years, and tonight's patients cannot wait for them. The time difference is something we can use tonight: when it is 2 a.m. in Addis Ababa, it is 6 p.m. in New York, and the scan does not have to wait for morning.

## Try Tiragn

- **Live app:** [https://tiragn.amplify.app](https://tiragn.amplify.app)
- **Five-minute tour, no sign-in:** [https://tiragn.amplify.app/tour](https://tiragn.amplify.app/tour)
- **Source code (MIT License):** [https://github.com/sefineh-ai/tiragn-aws-amplify](https://github.com/sefineh-ai/tiragn-aws-amplify)
- **Demo video:** [https://youtu.be/cnoTKR24YcA](https://youtu.be/cnoTKR24YcA)
- **Check a signed report:** [https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A](https://tiragn.amplify.app/verify/RPT-4CAB-E798-235A)
- **The reason for every design choice:** [docs/architecture.md](https://github.com/sefineh-ai/tiragn-aws-amplify/blob/main/docs/architecture.md), and the dated [build log](https://github.com/sefineh-ai/tiragn-aws-amplify/blob/main/docs/build-log.md) this article was written from

Shared sign-in accounts for the referring physician, radiologist and administrator roles are listed in the repository's README, so you can try every role. The README also explains how to deploy your own copy.

## Sources

1. Mekonen KA, Mohammed SH, Kebede T, Bedane A, Buser AA. "Artificial Intelligence in Radiology for Ethiopia." *Ethiopian Journal of Health Sciences* 34 (Special Issue 1):1–2, 2024. [https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674759/)
2. Bedane A, Mekonen KA, Buser AA, Kebede T, Mohammed SH. "Tracer Study of St. Paul's Hospital Millennium Medical College Radiology Graduates: Career and Curriculum Insights." *Ethiopian Journal of Health Sciences* 34 (Special Issue 1):11–16, 2024. [https://pmc.ncbi.nlm.nih.gov/articles/PMC11674757/](https://pmc.ncbi.nlm.nih.gov/articles/PMC11674757/)
3. Nigatu AM, Yilma TM, Gezie LD, et al. "Medical imaging consultation practices and challenges at public hospitals in the Amhara regional state, Northwest Ethiopia: a descriptive phenomenological study." *BMC Health Services Research* 23:787, 2023. [https://doi.org/10.1186/s12913-023-09652-9](https://doi.org/10.1186/s12913-023-09652-9)
4. Nigatu AM, et al. "Effect of teleradiology on patient waiting time and service satisfaction in public hospitals, Northwest Ethiopia: a quasi-experimental study." *BMC Health Services Research* 25:603, 2025. [https://doi.org/10.1186/s12913-025-12545-8](https://doi.org/10.1186/s12913-025-12545-8)
5. Armato SG III, McLennan G, Bidaut L, et al. "The Lung Image Database Consortium (LIDC) and Image Database Resource Initiative (IDRI): a completed reference database of lung nodules on CT scans." *Medical Physics* 38(2):915–931, 2011. [https://doi.org/10.1118/1.3528204](https://doi.org/10.1118/1.3528204). Data: Armato SG III, et al. Data from LIDC-IDRI. The Cancer Imaging Archive, 2015 (CC BY 3.0). [https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX](https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX)
6. MacMahon H, Naidich DP, Goo JM, et al. "Guidelines for Management of Incidental Pulmonary Nodules Detected on CT Images: From the Fleischner Society 2017." *Radiology* 284(1):228–243, 2017. [https://doi.org/10.1148/radiol.2017161659](https://doi.org/10.1148/radiol.2017161659)
