# Tiragn running costs

Rule (CLAUDE.md): check and record the cost of every AWS resource before adding it. Prefer free tier and scale-to-zero.

## Resources in use

| Date added | Resource | Region | Plan / tier | Expected cost | Notes |
| --- | --- | --- | --- | --- | --- |
| 2026-12-07 | Amplify Gen 3 app `tiragn` (hosting + managed Postgres + sign-in), environment `preview` | eu-north-1 | Amplify **Basic** plan, activated 2026-12-07 07:30 GMT (AWS email confirmation), no monthly price | $0 within included usage | Free plan pauses an unused backend after 7 days and when monthly BCU-hours run out. Needs a heartbeat during judging (to Feb 28, 2027). Check usage: `aws amplifygen3 app get --app tiragn --region eu-north-1`. |
| 2026-12-07 | CDK bootstrap stack `CDKToolkit` (staging S3 bucket, ECR repository, deploy roles) | eu-north-1 | S3 + ECR free tier | ≈ $0 (a few MB of assets; ECR 500 MB free for 12 months, then $0.10/GB-month) | One-time setup for `infra/`. |
| 2026-12-07 | Stack `Tiragn-preview` (`infra/`): S3 file bucket (SSE-KMS with the AWS-managed key, versioned), 3 SQS queues + 3 dead-letter queues, 6 Lambdas (arm64 except the PDF container), HTTP API, WebSocket API, EventBridge Scheduler group + 2 recurring schedules, CloudWatch log groups (2-week retention) | eu-north-1 | Always-free: Lambda 1M requests + 400k GB-s, SQS 1M requests, Scheduler 14M invocations; 12-month: S3 5 GB, API Gateway 1M HTTP + 1M WebSocket messages | ≈ $0 at demo volume | The 5-minute sweep is ≈ 8,900 invocations/month. KMS: AWS-managed key (no monthly fee), bucket keys on to keep KMS requests in the free 20k/month. No WAF yet (paid: ask first). |
| 2026-12-07 | Orthanc server: EC2 `t4g.small` + 30 GB gp3 (encrypted) + Elastic IP, in stack `Tiragn-preview` | eu-north-1 | Free-tier-eligible instance type; account on the paid plan with $198.97 credits (checked 2026-12-07) | List price ≈ $12/month instance + $2.40 disk + $3.65 public IPv4, covered by credits | Always on (the one exception to "no always-on servers"; reason in architecture.md). Stop it after judging (end of February 2027). |
| 2026-12-07 | SES domain identity `tiragn.com.et` | eu-north-1 | $0.10 per 1,000 emails | ≈ $0 | Production access granted 2026-12-07 (50,000 emails a day). |
| 2026-12-07 | 8 CloudWatch alarms + 1 log metric filter + SNS topic `Alarms`, in stack `Tiragn-preview` | eu-north-1 | Always-free: 10 alarms, 10 custom metrics; SNS 1,000 email notifications/month | $0 (8 of 10 free alarms per environment; a production stack would add 8 more, 16 in all, about $0.60/month beyond the free 10) | NFR-14. Subscribe an address with `ALARM_EMAIL=... scripts/cdk.sh preview deploy`. |
| 2026-12-08 | Judge-tour data: 12 public CT series (TCIA LIDC-IDRI, 1,588 slices, about 0.85 GB) on the existing Orthanc disk; 5 banned sign-in accounts; 12 rows of cases with reports and PDFs | eu-north-1 | Existing resources | $0 extra (fits the 30 GB disk; seeding took 12 Lambda runs of about 30 s; downloads from TCIA are free) | Seed again per environment with the Ingest Lambda (`{"tour":"seed"}` until `remaining` is 0). Keep demo data small: do not add more tour cases without checking disk use. |
| 2026-12-10 | AWS KMS customer-managed key `alias/tiragn-preview-report-signing` (ECC P-256, sign and verify) | eu-north-1 | None (20,000 requests/month free) | $1/month per key; a second for production | Approved 2026-12-10. Signs each report's fingerprint (FR-RPT, verification page). Kept on stack deletion (RETAIN). |
| 2026-12-10 | Amazon Translate (TranslateText, Amharic <-> English), no standing resource | eu-north-1 | Depends on the account's free tier | $15 per million characters ($0.000015 each); about $0.0075 for a 500-character history; nothing when unused | Approved 2026-12-10 (FR-WEB-11). Each text is translated once and stored; draft reports are not translated. |
| 2026-12-10 (found) | Amazon ECR: the PDF function's container images in the CDK assets repository (shared by both environments) | eu-north-1 | 500 MB free for 12 months on new accounts, then $0.10 per GB-month | Under $1/month (36 images, 9.6 GB listed; shared layers are stored once, so the billed size is lower) | Grows with every change to the PDF image. A lifecycle rule for old untagged images would cap it (ask first: it deletes images). |
| 2026-12-10 (found) | AWS X-Ray: active tracing on all seven Lambda functions, in both stacks since they were created | eu-north-1 | Always free: 100,000 traces recorded and 1,000,000 retrieved or scanned per month | $0 at current volume | Recorded late: tracing was on from the first deploy. |
| 2026-12-11 | Lambda versions and a `live` alias for each of the seven functions (both stacks); every trigger calls the alias | eu-north-1 | Lambda | $0 | Versions and aliases are free. Each version keeps its code: the zip versions count toward Lambda's 75 GB code storage limit, and the PDF versions keep their container images in ECR (see the ECR row), so old versions should be deleted from time to time. Rollback: `aws lambda update-alias --function-name <name> --name live --function-version <n>`. |
| 2026-12-11 | Second function URL for the DICOMweb proxy, on its `live` alias (both stacks) | eu-north-1 | Lambda function URLs | $0 | The old URL on the unversioned function stays until the site uses the new one; then it can be removed. |
| 2026-12-11 | HTTP API access logs (one JSON line per request) to a CloudWatch log group, 14 days in preview, 90 days in production | eu-north-1 | CloudWatch Logs | About $0 | $0.50 per GB ingested after the first 5 GB a month in the account; a request's line is about 300 bytes. |
| 2026-12-11 | CloudWatch dashboard per environment (`tiragn-preview`, `tiragn-production`), 27 metrics each | eu-north-1 | CloudWatch | $0 | The first 3 dashboards (up to 50 metrics each) in the account are free; we use 2. |
| 2026-12-11 | Custom metric `Tiragn/ReportTurnaroundMinutes` by Environment and Shift, from embedded metric format log lines (API function) | eu-north-1 | CloudWatch | $0 | 4 metrics (2 shifts x 2 environments) plus the 2 existing `ReportHashMismatch` metrics = 6 of the 10 free custom metrics. A new dimension value adds a metric: check before adding one. |
| 2026-12-11 | Three saved CloudWatch Logs Insights queries per environment (errors, one case, slow requests) | eu-north-1 | CloudWatch Logs | $0 to keep | Running a query costs $0.005 per GB scanned. |
| 2026-12-11 | AWS Budgets: monthly cost budget `tiragn-monthly`, 60 USD, for the whole account (`infra/scripts/cost-guardrails.sh`) | global | AWS Budgets | $0 | Budgets without actions are free. Alerts (80% of actual, 100% of forecast) are added when the script runs with `ALARM_EMAIL`. No CloudFormation type for Budgets in eu-north-1, so a script makes it. |
| 2026-12-11 | AWS Cost Anomaly Detection: monitor `tiragn-services` on every AWS service (same script) | us-east-1 (Cost Explorer) | Cost Anomaly Detection | $0 | Free. A daily email for anomalies of $5 or more is added when the script runs with `ALARM_EMAIL`. |
| 2026-12-11 | CloudWatch alarm `ProxyErrors` on the DICOMweb proxy (3 or more errors in 5 minutes), one per environment | eu-north-1 | CloudWatch | $0.10 a month each | The account now has 18 alarms; the first 10 are free, so all alarms together cost about $0.80 a month. |
| 2026-12-11 | Alert email: SNS email subscription on each environment's alarm topic, Budgets alerts (80% actual, 100% forecast) and a daily Cost Anomaly Detection email for anomalies of $5 or more | eu-north-1, global | SNS, Budgets, Cost Anomaly Detection | $0 | SNS email: the first 1,000 a month are free. The address lives in the git-ignored root env files. |
| 2026-12-11 (tried) | IAM Access Analyzer | eu-north-1 | - | - | Not created: the organization's service control policy denies `access-analyzer:*` in this account. |

## Planned, cost to confirm before adding

| Resource | Known cost driver |
| --- | --- |
| AWS WAF on API Gateway | Not free: per Web ACL, per rule, per million requests |
| AWS Secrets Manager | Per secret per month |
| Amazon SES (SMTP for sign-in email) | Per 1,000 emails |
| AWS End User Messaging SMS (Ethiopia) | Per message, country-specific |
| AWS Budgets alarm | Required; check whether the SCP allows `budgets:*` |

## Local only (no AWS cost)

| Date added | What | Notes |
| --- | --- | --- |
| 2026-12-07 | Throwaway Postgres 17 container for backend tests (`tiragn-test-pg`, port 55432) | Tests only. |
| 2026-12-08 | Production stack `Tiragn-production`: second Orthanc server (EC2 `t4g.small` + 30 GB gp3 + Elastic IP) plus serverless parts (API Gateway, Lambda, SQS, S3, Scheduler) | eu-north-1 | Serverless parts within free tier at demo traffic; Orthanc as for preview | ≈ $18/month for Orthanc (instance, disk, public IPv4), covered by credits; serverless parts ≈ $0 | Always on through judging; stop both Orthanc servers after the end of February 2027. |
