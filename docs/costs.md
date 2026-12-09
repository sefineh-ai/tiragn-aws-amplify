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

## Planned, cost to confirm before adding

| Resource | Known cost driver |
| --- | --- |
| AWS WAF on API Gateway | Not free: per Web ACL, per rule, per million requests |
| AWS KMS customer-managed keys | Per key per month |
| AWS Secrets Manager | Per secret per month |
| Amazon SES (SMTP for sign-in email) | Per 1,000 emails |
| AWS End User Messaging SMS (Ethiopia) | Per message, country-specific |
| AWS Budgets alarm | Required; check whether the SCP allows `budgets:*` |

## Local only (no AWS cost)

| Date added | What | Notes |
| --- | --- | --- |
| 2026-12-07 | Throwaway Postgres 17 container for backend tests (`tiragn-test-pg`, port 55432) | Tests only. |
| 2026-12-08 | Production stack `Tiragn-production`: second Orthanc server (EC2 `t4g.small` + 30 GB gp3 + Elastic IP) plus serverless parts (API Gateway, Lambda, SQS, S3, Scheduler) | eu-north-1 | Serverless parts within free tier at demo traffic; Orthanc as for preview | ≈ $18/month for Orthanc (instance, disk, public IPv4), covered by credits; serverless parts ≈ $0 | Always on through judging; stop both Orthanc servers after the end of February 2027. |
