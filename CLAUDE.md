# CLAUDE.md — Tiragn Teleradiology Platform
Role: Principal Software Engineer. 
Adhere strictly to the following instructions.
## Mission
Build a teleradiology platform for Ethiopia: patients and referring physicians upload scans; verified radiologists in Ethiopia (by day) and the United States (overnight) review them and send signed reports. This is our entry for the AWS "Amplify your Ideas" Competition (category: #social-good). Every decision must help us score high on the four judging criteria below. The official rules (Terms and Conditions, last updated December 7, 2026) override anything here that disagrees with them.

The full specification is in `SRS.md`. Read it before starting any feature and reference requirement IDs (FR-xxx, NFR-xxx, AC-xx) in commits and PRs.

## Hackathon hard requirements (missing any = disqualified)
Ship gate (pass/fail, no exceptions): the app must be live on Amplify at a public URL, reachable by the **AI scoring system** and human judges, with the article, repo and video all present.
- [ ] AWS Agent Toolkit with the `aws-amplify` skill installed and used to build the app; screenshot of `aws agent-toolkit list-installed-skills` saved in `docs/proof/`
- [ ] Web app with an Amplify front end, deployed on AWS Amplify, built within the Amplify free tier
- [ ] App live at a public URL through judging (January 16 – February 12, 2027), the one-week finalist revision window, and the winner announcement; keep it up until at least the end of February 2027
- [ ] Public GitHub repo with all code, a complete README, and an OSI-approved open-source license (`LICENSE`, MIT)
- [ ] Demo video under 3 minutes, public on YouTube, Vimeo, Facebook Video or Youku; it says the competition's name out loud; its description starts with `#AWSAmplifyCompetition`; no third-party trademarks or copyrighted music without permission
- [ ] Article of 500+ words published on AWS Builder Center covering: (a) overview, why it matters, the problem it solves; (b) a key insight or "aha" moment; (c) a tip or resource for the builder community; (d) what we learned and would do differently; (e) what the app costs to run; (f) the category (#social-good); (g) links to the live app, the repo and the video
- [ ] One category tag on Builder Center: #social-good
- [ ] Original work, not published before December 7, 2026
- Eligibility: 18+, a builder.aws.com profile, not an Amazon employee or family member; one entry per person or team (up to 5 people). Ethiopia is not an excluded country.
- Official submission deadline: January 30, 2027, 11:59 p.m. PT. **Our target stays January 15, 2027**, because the rules also say judging starts January 16.

## Judging criteria (25% each) and what they mean for code
Gate 1 is AI scoring plus human review (top 100 advance); Gate 2 and Gate 3 are AWS expert panels. Ties go to the higher **Technical innovation and originality** score.

An automated judge sees mainly what is public: the landing page, the public pages and the README must explain the whole product without signing in, and the demo accounts must be usable by a judge (two-factor sign-in is optional).

1. **Usefulness and impact** — the app must visibly solve the radiologist shortage:
   - Track and display turnaround time (upload to signed report), per priority and per hour of day
   - Show that night cases (Ethiopian time) are reported as fast as day cases
   - Admin dashboard with a 24-hour coverage bar (FR-SHF-06, FR-ADM-04)
2. **Craft and execution** — built well on Amplify, polished, and runs reliably:
   - Use the `aws-amplify` skill for every Amplify task; follow its commands rather than guessing
   - Put as much as possible on Amplify (hosting, sign-in, database, Data API); anything outside Amplify (e.g. AWS HealthImaging for DICOM) must have a clear, written reason in `docs/architecture.md`
   - Atomic claims, resumable uploads, per-case access checks, escalation jobs must all work and have tests
   - Health checks, structured logs, and alarms; nothing may crash on bad input
3. **Creativity and storytelling** — tell a real story (a 2 a.m. emergency in Addis Ababa, read overnight by our radiologist in the United States) in the video, article and landing page; keep `docs/build-log.md` updated as we go, since the article is written from it:
   - Dated entries: what was built, problems hit, how they were solved
   - Record every "aha" moment, helpful resource, and lesson as it happens (the article is written from this log)
   - Keep the architecture diagram current
4. **Technical innovation and originality** (also the tie-breaker) — protect and highlight the unique parts:
   - Day-and-night coverage (Ethiopia by day, United States overnight) must be a real, working feature, not just a claim
   - Critical-result SMS alerts, presigned uploads built for slow connections, AWS HealthImaging behind an access-checking, SigV4-signing proxy
   - Event-driven escalation with EventBridge Scheduler: an unclaimed emergency case escalates at the exact minute

## Stack (AWS first, serverless)
Use a managed AWS service wherever one exists. Anything that is not AWS-managed needs a written reason in `docs/architecture.md`. No always-on servers.

| Part | Use |
| --- | --- |
| Frontend | React 19 + TypeScript + Vite, OHIF Viewer v3, on AWS Amplify Hosting |
| AI assistant | Browser-only: the radiologist's or admin's own API key (Google, Anthropic, OpenAI, Amazon Bedrock), kept for the session only and sent only to that provider; no Tiragn server involved (FR-AI) |
| Sign-in and roles | Amplify Gen 3 sign-in (not a Cognito user pool: Gen 3 has its own sign-in service); roles patient, physician, radiologist, admin stored in the `users` table, set by first-sign-in onboarding; optional TOTP two-factor (two-factor plugin) for every user, turned on or off in Settings |
| Database | Amplify managed PostgreSQL; schema as SQL migrations in `frontend/migrations/` (created with `aws amplifygen3 local migration create`, applied by `deploy`); SQLAlchemy 2.0 as the ORM (no Alembic: Gen 3 applies only its own migrations) |
| API | FastAPI (Python 3.12, Pydantic v2) on AWS Lambda behind Amazon API Gateway (HTTP API), protected by AWS WAF; verify the Amplify sign-in JWT against the backend's JWKS on every request and load the role from PostgreSQL |
| DICOMweb proxy | Separate Lambda with response streaming (function URL): access check → SigV4-signed call to HealthImaging → stream back |
| Real time | Amazon API Gateway WebSocket API + Lambda; connection IDs in PostgreSQL |
| Background jobs | Amazon SQS (with dead-letter queues) + Lambda: ingestion, PDF generation (WeasyPrint in a Lambda container image), notifications |
| Timers | Amazon EventBridge Scheduler: one-time schedule per case for escalation and claim expiry (create on queue/claim, delete on claim/sign); daily license expiry check |
| Medical images | AWS HealthImaging, one data store per environment |
| Files | Amazon S3: private buckets, KMS encryption, versioning, presigned URLs ≤ 15 minutes |
| Email / SMS | Amazon SES; AWS End User Messaging for SMS (confirm delivery to Ethiopian numbers; keep a local SMS gateway as fallback) |
| Secrets / ops | AWS Secrets Manager, AWS KMS, Amazon CloudWatch, AWS X-Ray, AWS CloudTrail, AWS Budgets alarm |
| Infrastructure | AWS CDK for everything outside the Amplify app |

HealthImaging details:
- Import: STOW-RS for studies up to 1 GB; a HealthImaging import job reading from S3 for larger studies
- Search and retrieve: QIDO-RS and WADO-RS, called only by the proxy Lambda, signed with AWS Signature Version 4 (IAM role)
- The OHIF viewer talks only to the DICOMweb proxy, never to HealthImaging directly
- Store `datastore_id` and `image_set_id` with each case study
- Confirm HealthImaging is available in the chosen AWS region before creating resources

Development uses real AWS resources through AWS Amplify: no local stand-ins (no MinIO, Orthanc or ElasticMQ). The Amplify app and its backend run on Amplify; everything Amplify does not run is defined in `infra/` (AWS CDK) and connected to the app. Backend tests fake AWS in memory with moto.

All timestamps stored in UTC; shown in each user's own time zone.

Lambda rules:
- Keep handlers small; share code through the `backend/app` package
- Set timeouts and memory deliberately; every SQS consumer has a dead-letter queue and is idempotent
- Use Lambda versions and aliases so any release can be rolled back instantly

## Non-negotiable rules
- **No real patient data.** Use only anonymized public datasets (e.g. NIH ChestX-ray14, TCIA samples). De-identify on ingestion in staging and demo.
- **Never expose imaging directly.** The browser never gets AWS credentials or calls HealthImaging; every image request goes through the DICOMweb proxy with a per-case access check (FR-SEC-01, FR-SEC-02). IAM roles are least-privilege and scoped to one data store.
- **Watch HealthImaging costs.** It bills for storage, requests and data transfer beyond the free tier: keep demo datasets small and log usage in `docs/costs.md`.
- **No secrets in code or git.** Use environment variables and AWS Secrets Manager; keep `.env` in `.gitignore`.
- **Admin login per environment** lives in the root env file for that environment (`.env.production` for production: `TIRAGN_ADMIN_EMAIL`, `TIRAGN_ADMIN_PASSWORD`, plus the production `TIRAGN_*` URLs); these files are git-ignored and never committed or printed.
- **Stay in the free tier.** Before adding any AWS resource, check its cost and note it in `docs/costs.md`. Prefer serverless and scale-to-zero. Set an AWS budget alarm.
- **Never break the live app.** Deploy to staging first; production only after acceptance checks pass.
- Do not log patient names or identifiers; log case IDs only.

## Working style
- Build in the sprint order in the SRS (section 10.2). Finish and deploy one vertical slice before starting the next.
- Small commits with clear messages referencing requirement IDs.
- Write tests with each feature; backend coverage target ≥ 70%.
- Ask before deleting data, changing the database schema destructively, or adding paid AWS services.
- When unsure about Amplify behavior, consult the `aws-amplify` skill and AWS docs through the Agent Toolkit before writing code.

## Definition of done for every feature
- [ ] Meets its FR requirements and acceptance criteria in the SRS
- [ ] Tests pass in CI
- [ ] Works on a slow connection and on a phone (for submitter screens)
- [ ] Deployed to staging and checked
- [ ] `docs/build-log.md` updated
- [ ] `docs/costs.md` updated if any AWS resource was added

## Final-week checklist (January 9–15)
- [ ] Production live on Amplify; public URL tested from a clean browser
- [ ] Demo accounts for each role (patient, physician, radiologist in Ethiopia, radiologist in the United States, admin) listed in the README
- [ ] Seeded demo cases including an Emergency case uploaded at "2 a.m. Ethiopian time"
- [ ] README: problem, solution, architecture diagram, setup steps, demo accounts, Amplify skill proof, costs
- [ ] Article drafted from `docs/build-log.md`, all six required topics as headings, sources cited
- [ ] Video under 3 minutes: problem → upload → US radiologist reads overnight → report by SMS → dashboard; competition named out loud; description starts with `#AWSAmplifyCompetition`; public on YouTube or Vimeo; no copyrighted music
- [ ] Article published on Builder Center with the category and links to the live app, repo and video
- [ ] Public pages and README checked as an outsider (and an AI scorer) would see them, signed out
- [ ] Repo made public with `LICENSE`, category tag #social-good set, submitted by January 15 (official deadline January 30, 2027, 11:59 p.m. PT)