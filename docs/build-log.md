# Tiragn build log

Dated entries: what was built, problems hit, how they were solved. "Aha" moments, helpful resources and lessons are tagged so the article can be written from this log.

## 2026-12-07 — Sprint 1 day 1: foundation

**Built**
- Repository initialised; `frontend/` scaffolded with `npm create vite@latest` (React 19, TypeScript, Vite 8).
- Amplify Gen 3 project created with `aws amplifygen3 local init --type fullstack --app tiragn` (website + managed Postgres + sign-in). Client SDK added: `@aws-amplifygen3/backend-client-js`, `auth-js`, `postgrest-js`, `db-js`.
- First deploy to the `preview` environment (staging) in **eu-north-1**.

**Problems and fixes**
- `aws amplifygen3` → `invalid choice`: AWS CLI 2.36 predates Amplify Gen 3. Fixed by updating the user-local CLI to 2.43.3 (installer `-i ~/.local/share/aws-cli -b ~/.local/bin`, no sudo needed).
- `amplifygen3:ListApps` → explicit deny from our own AWS Organizations SCP. Cause: the SCP restricts the account to `eu-north-1`. Fixed by working in eu-north-1.
- AWS HealthImaging has no endpoint in eu-north-1 → planned split: everything in eu-north-1, HealthImaging data store in eu-west-1 (see `architecture.md`).
- `local init` timed out (300 s) installing the client SDK and reported `client_sdk: not installed`; ran the `npm install` from its `next_steps` manually.
- Node 18 too old: Gen 3 needs Node ≥ 22.12 for an app with a backend. Pinned `.nvmrc` to 22.

**Aha**
- Amplify Gen 3's sign-in is *not* a Cognito user pool. It is a built-in auth service living in the same Postgres as our data (`auth."user"`), with TOTP via a two-factor plugin. That removed a whole Lambda (the Cognito post-confirmation "mirror users into Postgres" trigger) from the design: users are already in the database. Roles moved into our own `users` table, and SRS v1.1 records the change.

**Lessons**
- Check organisation SCPs (region locks) before choosing a region; the error message names the exact policy.
- Email verification is off by default in Gen 3 sign-in (`requireEmailVerification`), and the default auth sender is capped at 100 emails/day per account: plan SES SMTP early.

**Resources**
- The `aws-amplify` skill in the AWS Agent Toolkit (`references/backend-*.md`), used for every Amplify step.

## 2026-12-07 — Sprint 1: sign-in settings and users table

**Built**
- `frontend/amplify.jsonc` `backend.auth`: `appName` "Tiragn", email verification required (FR-AUTH-02), 12-character minimum password (ASVS L2), `twoFactor` plugin for TOTP (FR-AUTH-05).
- Migration `20261207073940_create_users.sql`: `public.users` (role, status, time zone, E.164 phone check, case-insensitive unique email), RLS on, signed-in users may **read their own row only**; all writes go through the API so nobody can self-assign `admin` (FR-AUTH-08).
- Local stack (`aws amplifygen3 local run`) boots with the config and applies the migration.

**Tested (local stack, two throwaway users, deleted afterwards)**: A reads only its own row; B cannot see A's row; signed-out read → `42501`; insert, self-promotion to admin and delete through the Data API → 403; RLS on. 8/8.

**Aha**
- The token our API must verify is a standard ES256 JWT with a public JWKS endpoint, so FastAPI can verify it offline with a cached key and no AWS call per request.

**Problem**
- `aws amplifygen3 db query` against the *deployed* backend is refused at `signin:CreateOAuth2Token`, even though IAM simulation (role + SCP) says allowed. Not blocking: local development and deploys don't need it. To retest from the API Lambda's own IAM role.

## 2026-12-07 — Backend API, workers, proxy, tests; frontend for all four roles

**Built**
- FastAPI API (`backend/app`, 55 operations under `/api/v1`): onboarding, cases with resumable S3 multipart uploads and content-type checks by magic bytes (FR-SEC-09), queue, atomic claims, release, report drafts with auto-save, signing with password + TOTP re-check and SHA-256 hash, addenda, PDF links (15 minutes), messages, notifications, admin (verification, users, reassign, metrics, coverage, audit, settings, templates, CSV export), health check.
- DICOMweb proxy (`backend/dicomweb_proxy`): JWT → StudyInstanceUID → case → access check → audited → SigV4-signed HealthImaging call → streamed back.
- Workers (`backend/jobs`): DICOM ingestion (validate, de-identify, STOW-RS, ZIPs, partial failures listed), PDF + delivery, notification sender, timers (escalation, claim expiry, sweep, daily license check), WebSocket connect/disconnect.
- Local stack: `local/docker-compose.yml` (Orthanc, MinIO, ElasticMQ with DLQs), `backend/local_worker.py`, `backend/.env.example`.
- Frontend (React 19): sign-up/sign-in with the TOTP step, password reset, onboarding, TOTP enrolment gate for radiologists and admins, submitter case form + resumable uploader, case page with report and messages, radiologist queue / workspace / viewer / report editor / signing / profile and schedule, admin dashboard (24-hour coverage bar, turnaround by priority, by hour, day vs night), verification, cases, users, audit, settings.

**Tested**: 60 backend tests against real Postgres 17 with the real migrations, 90% coverage (target 70%). Includes 10 radiologists claiming the same case at once → exactly one winner (AC-03), claim expiry (AC-04), emergency escalation at 10 minutes to on-duty radiologists and admins only (AC-07), access rule + audit on denial (AC-08), resumable upload after a dropped connection (AC-02), addendum leaves the original unchanged (AC-09), the coverage bar across New York's midnight.

**Problems found by the tests (fixed)**
- An access denial for an unknown case id was rolled back with the failing request, so it never reached the audit log. Now committed before the 404.
- A failed SMS/email was marked `failed` and then the worker raised, which rolled the mark back. Now the failure is committed first, then raised so SQS retries and dead-letters.
- A draft left by a radiologist who released the case blocked the next claimer. The new claimer now takes the draft over; claim expiry only counts drafts saved during the current claim.

**Aha**
- The cause of the earlier `signin:CreateOAuth2Token` refusal: the CLI mints the database token in **us-east-2**, which our SCP denies. Minting it in eu-north-1 with boto3 (`create_oauth2_token_with_iam`) works, so the API Lambda reaches the deployed database through the relay.
- Amplify Gen 3 sign-in does not expose whether a user has two-factor on to the database role our API uses. So the server enforces TOTP where it matters most, at signing: it re-authenticates the radiologist against the sign-in service and refuses to sign unless the second step was required. The frontend gates radiologist and admin screens on the session's `twoFactorEnabled`.

**Lesson**
- Postgres row locks plus a conditional `UPDATE ... WHERE status = 'queued' RETURNING` make the atomic claim simple; the partial unique index (`claims(case_id) WHERE active`) is the belt-and-braces guard.

**Resources**
- aws-amplify skill: `backend-page-with-login.md` (client + Vite define), `backend-sdk-auth.md`, `backend-auth-signin.md` (two-step sign-in); the installed `@aws-amplifygen3/auth-js` type definitions for `twoFactor.enable` / `verifyTotp`.

## 2026-12-07 — Public landing page and brand color (FR-WEB-01..05, AC-11)

- SRS bumped to 1.2: new section 4.15 (FR-WEB) and AC-11.
- The landing page (`frontend/src/pages/Landing.tsx`) is shown at `/` to everyone; signed-in users see "Open Tiragn" (goes to `/home`, which redirects to their role home; the app logo links there too). Sign-in moved to `/sign-in`; other paths still show sign-in when signed out.
- Brand color `#025672` applied app-wide through `--brand` in `index.css`; new favicon; theme-color updated. Chart day/night colors unchanged.
- The page is static (no API calls), so it loads on slow links and while the backend is paused. The coverage bar has a text alternative and a legend.
- Lesson: "2 a.m. in Addis Ababa is 6 p.m. in New York" is only true outside US daylight saving time (7 p.m. in summer); the copy says "evening" instead.

## 2026-12-07 — Landing page made production-ready (FR-WEB-01, FR-WEB-06, FR-WEB-07)

- Feedback: the first version lacked a navbar, had an unnecessary "Open Tiragn" button and a "Why Tiragn" label, used no photography, and the fonts were not liked.
- Rebuilt `Landing.tsx`: sticky navbar (logo → `/`, section links, Sign in / Create account, phone menu with Escape to close), full-bleed hero photo, unlabeled problem statement with three feature facts, day/night photo pair with the coverage bar, split sections for audiences and safety, closing call to action, footer with credits. The in-app logo also goes to `/`.
- Photos: five Unsplash-licensed photos (Accuray, Vitaly Gariev, Ninthgrid), 4K masters resized to 640–3840 px in AVIF/WebP/JPEG by `frontend/scripts/landing-images.sh`. A 4K AVIF hero is ~150 KB; a phone gets ~19 KB. Credits in `docs/image-credits.md`.
- Problem hit: one candidate photo had the photographer's credit burned into the corner. Rather than crop out someone's credit, swapped it for another photo.
- Fonts: Plus Jakarta Sans (headings), Inter (body), Noto Sans Ethiopic (Amharic), self-hosted via Fontsource; no Google Fonts requests.
- Performance: signed-in screens are now lazy-loaded, so the landing page's main bundle dropped from 157 KB to 141 KB gzipped (the rest is mostly the Amplify sign-in SDK).
- Lesson: headless Chrome screenshots of a very tall window can show lazy or large images as blank; screenshot one viewport at a time to check images.

## 2026-12-07 — Logo and new hero photo (FR-WEB-06, FR-WEB-08)

- Logo: five concepts sketched (24-hour dial, ጥ monogram, signal arcs, eclipse, aperture). The signal arcs were dropped because they read as the RSS icon. The user chose the 24-hour dial.
- Aha: a single needle on an arc reads as a speedometer, not a clock. Adding hour ticks and a second (minute) hand made it read as a clock instantly. The hands show 2 a.m., the AC-07 scenario.
- All logo files (favicon, app icons 180/192/512, web manifest icons, outlined light/dark lockups) come from `frontend/scripts/logo.py`, which outlines the wordmark from the self-hosted fonts with fontTools. One source, no hand-edited SVGs. Brand notes are in `logo/README.md`.
- Hero photo: the user did not like the first image (a radiologist seen mostly from behind, darkened by an overlay). It is replaced with a 4K photo of a radiologist reading a skull X-ray, and the hero became a split layout (text left, photo right, unobscured; photo first on a phone).

- Hero photo replaced again with the team's own image (radiologists reviewing CT, chest X-ray and MRI). It is 1280 × 695, so it is served at 640 and 1280 px only; `Photo` gained a `widths` prop rather than upscaling to fake 4K.
- Hero: the photo column had a visible edge where its fade met the text column. Replaced with a CSS mask: the photo itself fades to transparent into the background (left on desktop, bottom on a phone), so there is no separator between photo and text.
- Fonts changed again at the user's request: seven pairings were rendered on the real hero for comparison, and the user chose Fraunces (serif headlines) + DM Sans (text). Inter removed; Plus Jakarta Sans kept only for the logo wordmark so it matches the outlined logo files.
- Footer notice removed at the user's request (the "Demonstration only" text and the photo credit line). Photo credits remain in `docs/image-credits.md`; the Unsplash License does not require on-page attribution.
- Problem and solution sections rewritten from the team's problem statement: headline figure "1 radiologist for every 350,000 people", four consequences, and the solution "Tiragn removes distance from diagnostic imaging" with three pillars (browser, laptop, today's workforce). Navbar gained "The problem" and "The solution".
- Verification: the 1:350,000 ratio and ~120 million population were confirmed by web search (Mekonen et al., Ethiop J Health Sci 2024, PMC11674759) and are cited on the page. The "five training hospitals / fewer than 60 residencies" and equipment-availability percentages (ultrasound, X-ray, CT) could not be confirmed (PMC showed a bot check, AJOL returned 403), so they are left off the page until checked.
- Resource: Mekonen et al., "Artificial Intelligence in Radiology for Ethiopia", https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11674759/
- Day/night wording made exact at the user's request ("this is critical; wording matters"): one statement, "Day cases are read by radiologists in Ethiopia. Night cases are read by radiologists in the United States, where it is still day or evening", now sits directly under the hero headline with the same blue/orange markers as the coverage bar, and every other mention (section title, photo captions, coverage legend, solution pillar, fact, radiologist role, meta description) uses "day cases" / "night cases". Fixed in SRS FR-WEB-02.
- Lesson: "where it is still day or evening" was checked against the clock: 20:00 to 08:00 in Addis Ababa is 12:00 to 00:00 in New York (EST) and 09:00 to 21:00 in Los Angeles (PST).
- Hero headline: "day or night" changed to "day and night" at the user's request. Tiragn reads around the clock, not one or the other.
- Added the promise line under the day/night statement: "Your scan never waits for morning." (the user asked for one strong, short sentence on why the split matters to patients and physicians).
- Promise line refined with the user: "Your scan doesn’t wait for morning. Emergencies escalate in minutes." The exception is now a safety net (FR-SHF-04 escalation) instead of an overpromise; "in minutes" rather than "10 minutes" because the user felt the number sounded slow.
- Solution proof point "10 minutes" changed to "In minutes" to match the promise line.
- Solution headline changed to "Send the scan, not the patient." (user choice from four options; answers the "costly travel" problem directly).
- Solution section restyled: one-line headline "Send the scan, *not the patient.*" (teal italic Fraunces, two lines on phones) and the three cards replaced with a flow, The scan → Tiragn → The radiologist, joined by an animated dashed line (still for reduced-motion users). The first step was renamed "The scan" (flow: The scan → Tiragn → The radiologist) so it covers every sender. Senders are patients and referring physicians, not only clinics: the hero now says "from a hospital, a clinic or home".
- Copy rule from the user: each description is one full sentence, not two short ones. Applied to the hero text, the solution text, the flow steps, the How it works steps, the day/night section text, the radiologist role and the closing call to action (the approved promise line and day/night title keep their two-part form).
- Flow now shows the way back: a U-shaped return path runs from The radiologist back up to The scan, through the label "The signed report comes back to whoever sent the scan, with a text message to the referring physician if the finding is critical." On phones it is the last step under the flow.
- Whole flow animated (one 6-second loop): an orange dot carries the scan along each forward line, each step lights up as the scan reaches it (Tiragn, then the radiologist), the report label lights up, dashes move down/left/up along the return path, and The scan lights up when the report arrives. The return path is three dashed segments rather than one border so its dashes can move. Everything is still under prefers-reduced-motion.
- Flow polish: the forward scan is a small DICOM film (18 px) instead of a dot, and a small PDF report travels back along the return path; dashed connectors now touch the boxes they join (desktop and phone); the return arrow reaches up to The scan; the return path has smooth rounded corners (the PDF follows the curve).
- PDF return trip fixed per user: no pause at the start, no fading, one constant speed the whole way (keyframe spacing proportional to distance, linear timing, rounded corners); it appears at the radiologist and disappears as it reaches The scan, which then lights up.
- Return path redesigned per user: the report goes back the way the scan came, through Tiragn, not straight to the sender. A straight orange dashed line runs just below the teal forward line (The radiologist → Tiragn → The scan) with arrowheads touching each box; the PDF rides it at one constant speed, passing behind Tiragn, and waits hidden behind a box between trips. Tiragn lights up for both the scan and the report. The U-shaped path was removed; the caption now says "comes back through Tiragn to whoever sent the scan". The lines show without animation for reduced-motion users.
- Bug: removing the U-shaped path left a stray "}" in index.css, so the browser discarded the whole following animation block (forward scan, dash motion, glows). Removed it and checked that all braces balance. Forward trip rebuilt like the return: one DICOM film rides the forward line at one constant speed from The scan through Tiragn to The radiologist, with no fading or stops. Lesson: after cutting CSS blocks with a script, check the braces balance before taking screenshots.
- Scan and report shown moving at the same time in the live tab: a hot reload restarted one animation and not the other. Fixed for good: a single "courier" element makes the whole round trip. It carries the DICOM film forward to the radiologist, swaps to the PDF while hidden behind the radiologist box, then carries the report back through Tiragn, so the two can never move together and the scan always reaches the radiologist first. Icons are in public/img/landing/flow-scan.svg and flow-pdf.svg.
- Removed the "signed report comes back" caption under the flow at the user's request; the orange return line and the travelling PDF now show the way back on their own.
- Problem headline now reads "One radiologist for every 350,000 people." (word instead of digit, user request); SRS FR-WEB-02 updated.
- Day and night heading restyled (large, bold Fraunces, one line each on desktop, country names in the coverage colours) and reworded per user to name where the radiologists reside: "Day cases: radiologists residing in Ethiopia. Night cases: radiologists residing in the United States."
- Day and night heading redesigned (user found the one-sentence version unappealing): two panels instead of a sentence, a light Day panel (sun icon, "Day cases", "Radiologists residing in", large "Ethiopia") and a dark Night panel (moon icon, "Night cases", large "the United States"). The h2 still reads as one heading for screen readers.
- Night panel: "the" moved onto the "Radiologists residing in the" line, so the large line is only the country name ("United States").
- Day and night line now reads "Night in Ethiopia is day or evening in the United States, so every night case is read the same night." (user picked option 1), set larger in the serif display font.
- Country names in the day/night sentence highlighted in the panel colours (Ethiopia blue, the United States orange, italic, never split across lines).
- Day/night panels: contents centred so the panels, the section label and the sentence share one centre line.
- 2026-12-07: Day/night sentence: only the country names are highlighted; "the" before United States is now plain text.
- 2026-12-07: Landing paragraphs: every paragraph in a centred section (solution lead, flow steps, facts, day/night sentence, call to action) now has left-aligned lines inside a block that stays centred; the day/night sentence breaks after the comma on wide screens.
- 2026-12-07: Solution facts row now uses the flow's grid (1040px, 3 columns, 2rem gap), so 24 hours / In minutes / 1 text message sit under The scan / Tiragn / The radiologist. Fact descriptions share the step descriptions' 19rem measure, so their left edges line up too.
- 2026-12-07: Solution steps and facts: each title now starts on its description's left edge (one 19rem left-aligned column per step and fact), so The scan / 24 hours, Tiragn / In minutes and The radiologist / 1 text message share one vertical edge. Checked by measuring element positions at 390, 900 and 1440 px through the Chrome DevTools protocol.
- 2026-12-07: Day/night panels: contents left-aligned (label, 'Radiologists residing in', country share one left edge per panel, matching the solution columns); the night panel got a transparent 1px border so its lines sit at exactly the same height as the day panel's (measured).
- 2026-12-07: Added public Privacy Policy (/privacy) and Terms of Service (/terms) (FR-WEB-09, new in SRS), shared site footer (landing + legal pages, section links point to /#section), and a terms/privacy note on the sign-up form. Every statement was checked against the code: claims for features that don't exist (notification preferences, the Ethiopian SMS gateway, self-service profile edits, change notices) were removed. Contact address: CONTACT_EMAIL in Legal.tsx (set to the team address the user chose).
- 2026-12-07: How it works restyled: each step is a card with a large outlined serif numeral (01-03), a solid icon tile (teal; orange for Report, the return colour of the flow), a Fraunces title and a round arrow badge in the gap to the next card (right on wide screens, down on phones); the step number stays readable to screen readers.
- 2026-12-07: How it works: no longer cards. Nothing there is clickable, so the steps are open items with no border, background or hover lift; the icons are joined by a dashed line with an arrowhead like the solution flow (across on wide screens, down on phones), and the outlined numeral sits before each title (01 Upload). Caught a stray brace from a scripted CSS edit with the brace-balance check before it shipped.
- 2026-12-07: Site footer rebuilt (shared by landing, privacy and terms): brand column (logo, day/night line, contact email), Platform / Account / Legal link columns with headings, and a bottom bar with copyright ('Built on AWS Amplify') and the demonstration notice; 4 columns from 900px, 2 on phones.
- 2026-12-07: Footer bottom bar: demonstration notice removed at the user's request (it stays at the top of the privacy and terms pages).
- 2026-12-07: Signed-in app restyled (shell, My cases, New case): pill navigation, avatar with initials and role, bell icon; Fraunces page heads; case list with status filter chips and counts, cards with a priority edge, monospace case number, scan line, status and time, a 'Add the images to send it' prompt on drafts, and a designed empty state; New case as a 3-step stepper (Details, Images, Report) and four titled sections (Patient, Scan, How urgent is it?, Clinical details) with custom priority tiles (teal/amber/red when chosen), soft inputs with a focus ring, inline Optional tags and a Cancel / Continue to images bar. All on-screen demonstration notices removed (New case, privacy, terms) at the user's request: the no-real-data rule is enforced in data and docs, not in UI copy.
- 2026-12-07: New case form: one card for the whole form (sections divided by thin lines, actions in a footer strip) instead of one card per section, at the user's request.
- 2026-12-07: Cases page showed New case twice (menu item and page button). The menu now has only My cases / Cases for patients and physicians; the page button is the one way in, and it hides when the list is empty because the empty state has its own.
- 2026-12-07: Sign out moved out of the header into an account menu: the avatar, name and role open a dropdown with the full name, email, role tag and Sign out (closes on outside click or Escape); on phones the avatar alone opens it.
- 2026-12-07: Settings page (/settings, FR-AUTH-09, new in SRS) for every role, opened from the avatar in the header (the dropdown menu is gone): Profile (name, mobile, time zone; email read-only) via PATCH /me, Notifications as a switch table over the existing /me/notification-preferences API (critical-finding SMS locked on), Password via the Gen 3 sign-in changePassword (aws-amplify skill, backend-sdk-auth.md), Two-factor status, and Sign out. Tested in the browser: notification and profile saves persist after reload; a wrong current password shows an error. Privacy policy now mentions Settings (the preferences API already existed; the earlier grep only checked the frontend).
- 2026-12-07: Profile icon drops down a menu again (name, email, role tag, Settings, Sign out) instead of opening Settings directly; Settings opens the page and the menu closes. Checked in the browser.
- 2026-12-07: Settings page styled: teal profile hero (large avatar, name, email, role tag, member-since date), a section nav with icons (sticky on the left on wide screens, scrollable chips on phones) that highlights the section in view, icon tiles on each section head, a status panel for two-factor (green when on), switch-table rows that highlight on hover, and a red-tinted Sign out section.
- 2026-12-07: Solution headline now reads "Send the Scan, not the patient." with "Scan" capitalized, in the brand teal, over a soft light-teal marker stroke (FR-WEB-02 updated).
- 2026-12-07: "Scan" highlight changed: the light-teal marker box was not appealing; "Scan" is now simply the warm orange accent (#e8601c), upright, beside the teal italic "not the patient."
- 2026-12-07: One highlight colour: --accent (#e8601c) in :root, used by every emphasised word and figure (Scan, One, 350,000, the 'Your scan doesn't wait for morning' promise, United States in the day/night sentence, the Night cases label). Replaces three different oranges (#f9a06e, #d9631f, #e8601c). Chart series and line colours (--us, arrows) are unchanged.
- 2026-12-07: Hero text block designed instead of reading as one paragraph: day and night cases are two glass rows with a sun (blue) / moon (accent orange) icon tile; the promise is two lines over an accent rule (orange first line, white second); the upload sentence sits below a thin divider, above the buttons. Wording unchanged (FR-WEB-02).
- 2026-12-07: Hero: the day cases / night cases rows removed (the Day and night section already says it); the first screen is now the headline, the two-line promise, the upload sentence and the buttons. FR-WEB-02 updated to match.
- 2026-12-07: Hero promise is now one line in a news-style ticker: 'Your scan doesn't wait for morning.' (accent) and 'Emergencies escalate in minutes.' (white) scroll left on a seamless loop (two identical groups, -50% translate, 26 s, linear, pauses on hover; static for reduced motion; screen readers read the sentence once). No bullets between sentences and no accent bar, at the user's request. Fixed a phone overflow: the max-content track widened the hero grid item, solved with min-width: 0 on .lp-hero-inner.
- 2026-12-07: Ticker moved out of the hero text column to a full-width band pinned to the bottom edge of the hero image (dark translucent, blurred), like a news crawl; on phones it is the last band of the hero. Caught a JSX nesting slip from the scripted move (an indented closing tag matched as a substring) by reading the result before building.
- 2026-12-07: Ticker now carries six full sentences chosen by the user (no trip to Addis, escalation, critical SMS, verified radiologists, browser upload that resumes, day/night coverage), alternating accent and white. The loop's duration is computed from the measured text width (80 px/s, about 100 s per loop) so it reads at the same speed whatever the text length or screen; re-measured after fonts load and on resize. Sentence 1 says 'day cases are read by radiologists in Ethiopia, and night cases by…' rather than 'by day / by night' (FR-WEB-02 wording).
- 2026-12-07: Ticker colours: orange/white alternation was not appealing; now a brand-teal translucent band with sentences alternating white and the soft logo teal (#a9dcec), medium weight.
- 2026-12-07: Ticker font: Fraunces serif replaced with DM Sans semibold (the body font), slightly smaller, the usual look of a news crawl; the speed adapts because the loop duration is measured from the text width.
- 2026-12-07: "Scan" capitalized in every user-facing text that means the medical image (27 places: landing, ticker, sign-up roles, case list, new case, uploader, privacy, terms, page metadata), by a scripted replace that skipped class names, identifiers and comments; the QR-code line in two-factor setup ('Can't scan it?') keeps lowercase because it is not the medical image. FR-WEB-02 records the rule.
- 2026-12-07: 'An Emergency case…' changed to 'An emergency case…' in the ticker sentence and the matching notification label in Settings.
- 2026-12-07: 'Scan' highlighted in the accent colour everywhere it appears in landing-page text (hero headline, ticker, problem list, solution headline and lead, 'The Scan' flow step, Who it is for heading and roles, closing call to action) through one <S /> component and an hl() helper for plain strings; bold inside body text. Button labels and image descriptions are not coloured. Contrast note: the accent on the teal ticker band and on white body text is below WCAG AA for small text (about 2.4:1 and 3.4:1).
- 2026-12-07: Landing nav shows the profile menu to signed-in users (the app's Account component, now exported and shared): avatar beside the work-area link on wide screens, beside the menu button on phones; the dropdown also links to the work area. FR-WEB-01 updated.
- 2026-12-07: Landing profile avatar is now the last item in the bar on every width (after the menu button on phones); measured flush with the bar's right edge at 390 and 1440 px.
- 2026-12-07: Landing nav: only the profile avatar moved to the window's right end on wide screens (absolutely positioned, like the app header); logo, section links and the work-area link stay in the content column, which reserves room so they never overlap (measured at 390, 1000, 1200, 1440, 1920 px). Ticker band background animated: a slow light-teal sheen sweeps across and faint diagonal light lines drift, constant speed (9 s loop), still for reduced motion.
- 2026-12-07: Ticker background animation redone (sheen + diagonal lines was not great): the band's teal now flows from deep to bright and back (seamless 200% gradient, 16 s) and a thin light streak runs along its top edge (5 s), both linear and looping.
- 2026-12-07: Ticker background calmed (the streak and faster colour flow looked like shimmering): one slow, low-contrast drift of the band's teal (30 s, linear, seamless), moving opposite to the text, no streaks or lines.
- 2026-12-07: Ticker background animation made clearly visible but smooth, themed on a scanner: a fine imaging-screen grid drifting slowly and a soft scan beam (bright line with a wide halo) sweeping across the band left to right every 7 s, behind the text; constant speed, still for reduced motion.
- 2026-12-07: Ticker background animation chosen by the user (after sheen, gradient flow and scan beam were rejected): a sun (light day blue) and a moon (soft night orange) travel slowly across the band behind the sentences, half a lap apart, turning gently; 28 s per crossing, linear; hidden for reduced motion. The band itself is a still teal gradient.
- 2026-12-07: Ticker sun and moon brightened: solid golden sun (#ffd166) and pale moonlight moon (#fff3d6), full opacity, slightly larger (38 px), each with a soft glow.
- 2026-12-07: Ticker colours swapped at the user's request: the sun is bright light (near-white #fffdf2 with a two-layer warm glow), the moon solid gold (#f5b82e with a gold glow).
- 2026-12-07: Ticker sun redrawn (it read as a gear): a larger round disc (r 5.2) with eight thin rays set apart from it, instead of short thick rays touching a small ring.
- 2026-12-07: Ticker sun now casts long thin rays reaching up over the hero photo and down over the next section (a conic-gradient ray burst, masked to fade out, carried with the sun). Restructured: band background on a wrapper, sky layer between band and text, hero overflow-x: clip / overflow-y: visible so the rays can spill below it. A desktop rule earlier in the file was overridden by the new wrapper rule (band became 158 px tall); caught by measuring the layers, fixed by restating the desktop pinning after it. Moon redrawn as a real full moon: gold disc lit from the top left, darker limb, shaded craters, soft gold glow.
- 2026-12-07: Moon redrawn again (the crater dots looked like an emoji): a gold full moon with a soft light-to-limb gradient, mottled surface texture from SVG fractal noise, blurred darker 'seas' (maria) and a shaded rim, 44 px, soft gold glow; checked at 3x zoom.
- 2026-12-07: Moon glow replaced by a small, dim halo of moonlight (radial gradient 12 px beyond the disc, fading from 32% to 0), instead of the bright drop-shadow glow.
- 2026-12-07: Moon halo made a clear circle: a dim round disc of moonlight with a faint edge 11 px around the moon, and a fainter outer ring at 22 px.
- 2026-12-07: Sun centre made blazing: a white-hot core (radial gradient white → pale gold) with a three-layer glow (white, warm gold, wide soft amber corona).
- 2026-12-07: Sun rays now turn slowly around the sun (24 s per turn, linear): the conic-gradient start angle is animated through a registered @property (--ray-turn), so only the rays rotate while their tall up-and-down reach stays fixed; still for reduced motion.
- 2026-12-07: Sun ray turn slowed from 24 s to 90 s per turn (4 degrees a second) at the user's request.
- 2026-12-07: Moon brightened a little (brightness 1.18 and a small soft gold glow at its edge); halo rings unchanged.
- 2026-12-07: Sun and moon now take turns, day then night: the sun crosses the band and sets at the right, then the moon rises at the left and crosses, then the sun again (56 s cycle, 28 s per crossing; each waits off screen while the other crosses). Checked positions through a full cycle by seeking the animations.
- 2026-12-07: Sun-to-moon hand-over made immediate: each body starts and ends just out of sight (sun rays 75 px, moon halo 44 px), and the cycle is 54 s with 28 s crossings offset by 27 s, so the moon rises at the left as soon as the sun's disc has gone at the right (and the sun as soon as the moon has gone). Checked by seeking the animations around both hand-overs.
- 2026-12-07: Sun core brightened again: larger pure-white centre (30 px, white to 50%) and a stronger four-layer glow (white, warm white, gold, wide amber).
- 2026-12-07: Fixed the sun trembling. Cause: the turning rays were a conic gradient whose angle was animated (repainted every frame, hard 1-px ray edges aliasing differently each frame) and the moving sun carried a drop-shadow filter recomputed every frame over the rays. Fix: the rays are a square layer inside the tall fading window, turned with transform: rotate (GPU-composited, drawn once), with soft ray edges; no filter on the moving sun (the core's own glow remains); will-change: transform on sun and moon. Measured a steady 0.94-0.95 px per frame across the band.
- 2026-12-07: Notification list now closes on a click or tap anywhere outside the bell and its list, and on Escape (pointerdown listener, same pattern as the account menu); clicking the bell again still toggles it. Checked in the browser.
- 2026-12-07: 'Tiragn' wordmark restyled (user chose day-to-night gradient): letters filled with the logo dial's colours, day teal (#025672 → #0a7a9c) flowing into night orange (#c9602a → #f47230); lighter teal → orange on dark backgrounds (footer); plain system text colour in forced-colours mode. Applies everywhere the Logo component is used (landing, app header, sign-in, legal pages, footer).
- 2026-12-07: Amharic wordmark 'ጥራኝ' given the same day-to-night gradient as 'Tiragn' (light and dark versions, forced-colours fallback); sized to its own width so the full teal-to-orange run shows across its three letters.
- 2026-12-07: Whole navbar restyled, landing bar and app header alike: frosted glass, a thin day-to-night line (teal → orange) along the bottom edge, page links in one soft capsule with a white pill on the current item (landing: scroll-spy, the pill slides to the section in view; app: the current page), work-area link as a tinted pill with an arrow, round white bell (unread count badge on its corner) and account buttons, SVG menu icon. Phones: the menu opens as a floating rounded card with large rows and chevrons. Fixed on the way: on phones the hero grid column grew to the ticker's full sentence width (headline 576 px wide on a 390 px screen) — now minmax(0,1fr); the phone menu card let the hero show through (translucent background under the blurred bar) — now solid white.
- 2026-12-07: Navbar redone after feedback (the link capsule and white pill were ugly; the user wanted the bar itself styled). Capsule, sliding pill and bottom gradient line removed; links are plain text again (current one teal, semibold, scroll-spy kept on the landing page). Tried a floating rounded island; the user asked for it end to end, so both bars (landing and app) now span the full window, flush with the top and sides: frosted glass over the page and hero photo, a hairline bottom edge, a deeper soft shadow once scrolled; logo at the left end, profile menu at the right end. Phone menus open as a rounded card under the bar.
- 2026-12-07: Hero photo moved back below the navbar (the floating-island version had pulled the page up under the bar); the bar takes its own 64 px again, and the hero, legal pages and section scroll offsets are as before. Measured: bar bottom = hero top = photo top = 64 px on desktop and phone.
- 2026-12-07: Navbar back to its original 68 px height, so the hero photo starts at exactly the same place as before the navbar work (68 px from the top on desktop and phone); compared pixel by pixel with a screenshot taken before the change: the photo matches, the only differences are the moving ticker and sun.
- 2026-12-07: Hero text block (eyebrow, headline, lead) moved left and up on wide screens: its left edge now lines up with the logo at the bar's left end (32 px at 1440 px), and it starts near the top of the hero (72 px below the bar) instead of being vertically centred. Phones unchanged.
- 2026-12-07: Hero headline set in exactly two lines on wide screens: 'A radiologist reads your Scan,' / 'day and night.' (each line a block, no wrapping). The long first line is about 13x the font size wide, so the size now scales with the window (52 px at 1440, 64 px max) to keep the line on the dark side of the hero, clear of the people in the photo; verified 2 lines at 1000, 1280, 1440 and 1920 px. Phones keep three lines (a 390 px screen would need a 27 px headline for two).
- 2026-12-07: Hero headline lines changed to 'A radiologist reads' / 'your Scan, day and night.'; the longer second line sets the size (61.5 px at 1440, 64 px max), still clear of the photo's people; 2 lines verified at 1000-1920 px.
- 2026-12-07: Hero headline now 'Our radiologists read your Scan, day and night.' (lines: 'Our radiologists read' / 'your Scan, day and night.'; verb made plural to match). FR-WEB-02 updated.
- 2026-12-07: Headline: 'Radiologists' capitalized and highlighted in the accent orange, like 'Scan' ('Our Radiologists read your Scan, day and night.'). FR-WEB-02 updated.
- 2026-12-07: Hero lead rewritten: 'Upload your X-ray, CT or MRI Scan from a hospital, a clinic or home, and our radiologists send you a signed report. If they find something critical, you also get a text message right away.' (says 'our radiologists', never 'a radiologist'; the old critical-finding clause was unclear).
- 2026-12-07: Hero lead wording: 'from a hospital, clinic or home' (one article for the list).
- 2026-12-07: Hero lead now says the radiologists study the case before signing (user's choice): 'Upload your X-ray, CT or MRI Scan from a hospital, clinic or home. Our radiologists study your case carefully, then send you a signed report. If they find something critical, you also get a text message right away.'
- 2026-12-07: Hero lead: critical findings now described as 'you also get an email right away' (user's choice; true: report.critical goes by email as well as SMS by default, notify.py).
- 2026-12-07: Problem lead: 'Roughly 350 radiologists serve 120 million Ethiopians, and training new radiologists takes many years.' replaces the unsourced prediction 'the gap will not close for years'.
- 2026-12-07: Problem lead made professional and attributed: 'According to a 2024 study in the Ethiopian Journal of Health Sciences, Ethiopia has roughly 350 radiologists for a population of 120 million, far fewer than its hospitals and clinics need.' (the cited study, Mekonen et al. 2024, is already linked in the section's source line).
- 2026-12-07: The Problem: the lead sentence is now the cited study's own words, verbatim, as an italic quotation with the reference directly under it (and the separate source line at the bottom of the section removed): “Ethiopia’s estimated population is around 120 million, yet the radiologist-to-population ratio is alarmingly low at 1:350,000.” — Mekonen et al., Ethiop J Health Sci 2024 (vol. 34, special issue 1). PMC blocks automated readers (reCAPTCHA); the text was read from Europe PMC's full-text API instead. Note: the study gives the ratio and the population, not a count of 350 radiologists, so the page no longer states that count.
- 2026-12-07: The Problem headline 'One radiologist for every 350,000 people.' on one line from 600 px up: no wrapping, size fitted to the width (the line is ~19x its font size; 57 px max). Bug found on the way: 'text-wrap: initial' (a shorthand) silently reset the 'white-space: nowrap' set before it, so the line still wrapped between 600 and 1000 px; replaced by 'text-wrap: nowrap'. Phones (<600 px) keep the large wrapped headline (one line would need a 19 px headline). Verified 1 line at 600, 768, 1000, 1440, 1920.
- 2026-12-07: The Problem: the four consequence items (delayed diagnosis, costly travel, unconfirmed treatment, wasted capacity) removed at the user's request (they read as unprofessional); the section is now the headline and the cited quotation. Unused Harm component removed; FR-WEB-02 updated.
- 2026-12-07: Hero lead moved three lines down: gap under the headline is now the original 20 px plus three of the lead's lines (77 px), 97 px in all, on desktop and phone.
- 2026-12-07: Hero lead paragraph made exactly as wide as the headline on wide screens, so its lines stop where 'night.' ends (text block shrinks to the headline's width; the paragraph contributes no width of its own). Measured: right edge = end of 'night.' at 1000, 1440, 1920 px; 3 lines at 1440.
- 2026-12-07: Hero: the headline (not the paragraph) is now sized so 'night.' ends at the paragraph's right edge (text column 36rem): about 51 px on wide screens, ends at 609 px vs the column edge at 608 px from 1280 px up. The paragraph keeps its original 36rem width and 16 px text (the earlier attempt that widened the paragraph to the headline was reverted).

## 2026-12-07 (evening): moving off local stand-ins, onto AWS through Amplify

**Decision.** The user ruled that Tiragn runs on real AWS resources connected through AWS Amplify, not on the Docker stand-ins (MinIO, Orthanc, ElasticMQ) that the local-development plan used. The local stack was stopped.

**Built**
- `infra/`: an AWS CDK (TypeScript) stack per Amplify environment for what the Gen 3 backend does not run (its skill lists no server functions, cron or WebSockets): S3 file bucket, FastAPI Lambda + HTTP API, SQS queues with dead-letter queues and their workers (ingest, PDF, notify), EventBridge Scheduler (group, daily license check, 5-minute safety sweep), WebSocket API. `infra/scripts/cdk.sh <env>` reads the Amplify side (branch ARN, relay host, sign-in URL, site URL, publishable key) from the Amplify CLI, so nothing is copied by hand.
- Lambda bundle built without Docker: `uv pip install --python-platform aarch64-manylinux_2_28` downloads Linux arm64 wheels on the laptop (105 MB unzipped). Only the PDF worker is a container image, because WeasyPrint needs Pango.
- FR-MSG-02 message attachments: upload gate for `message_attachment` (anyone in the thread, after submission, max 20 MB, PDF/JPEG/PNG by content), file name and type in the thread, attach button in the UI.
- FR-Q-05 / FR-SUB-02: one fixed subspecialty list used by the case form, the queue filter and the radiologist profile (exact matches for routing); folder upload by picker and by drag-and-drop (walks nested folders, skips DICOMDIR and system files).

**Problems and fixes**
- 28 backend tests "needed MinIO". Wrong diagnosis: the tests use moto, but `backend/.env` set `TIRAGN_S3_ENDPOINT_URL=http://localhost:9000`, which pydantic-settings read and boto3 obeyed. The test setup now blanks the endpoints; 61/61 pass.
- **Aha:** the open item "can boto3 mint the Amplify relay token?" is closed. `boto3.client("signin").create_oauth2_token_with_iam(...)` works, and the API's own engine logged in to the deployed preview database as `amplify_admin` through `source-upload-…db.amplify.app` with `sslmode=verify-full`.
- AWS HealthImaging is still denied by the organization SCP in eu-west-1 (`explicit deny in a service control policy`). The DICOMweb proxy is not deployed until the exemption is granted; image (JPEG/PNG) and PDF cases work without it.
- A Docker pull from ghcr.io stalled at 0 bytes; the PDF image now installs `uv` from PyPI instead.

## 2026-12-07 (night): Orthanc on AWS, image proxy streaming, email domain

- **Decision (user):** use Orthanc, since HealthImaging is denied by the SCP. It runs on AWS, not locally: one free-tier `t4g.small` (`infra/lib/orthanc.ts`) with an encrypted 30 GB disk. Caddy in front gets a Let's Encrypt certificate for `<elastic-ip>.sslip.io` (no domain needed) and exposes only `/dicom-web/*`; Orthanc requires basic auth, with a password generated on the server at first boot and kept in SSM Parameter Store (SecureString). Checked from outside: `/` and Orthanc Explorer 404, `/dicom-web` 401 without the password, 200 with it.
- **DICOMweb proxy deployed:** uvicorn behind the AWS Lambda Web Adapter layer (`LambdaAdapterLayerArm64:30`), function URL in `RESPONSE_STREAM` mode, so studies stream instead of hitting Lambda's 6 MB buffered limit. `/health` 200; any image path without a sign-in token 401.
- **Tip:** sslip.io turns an IP into a hostname (`13.63.16.30.sslip.io`), which is all Caddy needs for a real certificate. No Route 53 zone, no ACM, no load balancer.
- **Email:** the user's domain is `tiragn.com.et` (DNS at Ethio Telecom). SES domain identity created with Easy DKIM; it verifies once the three DKIM CNAME records are added at the registrar. Sender: `verify@tiragn.com.et`.
- **Problem:** Docker inside this laptop's builds kept timing out on registries (ghcr.io stalled at 0 bytes, PyPI timeouts). Fix: download Linux wheels on the host with `uv pip install --python-platform` and only `COPY` them into the PDF image.
- **Email live (preview):** SES verified `tiragn.com.et` (DKIM SUCCESS) and the stack was redeployed with `SES_FROM=verify@tiragn.com.et`, so `TIRAGN_NOTIFY_BACKEND=aws` on the API and Notify functions. SES is still in the sandbox (200 emails a day, verified recipients only) until production access is granted. Production access requested the same night (transactional) and granted within the hour: 50,000 emails a day; bounces and complaints already go to the account-level suppression list.
- **Problem:** Ethio Telecom's DNS panel appends the zone to both the record name and a CNAME value, so pasting full names produced `…_domainkey.tiragn.com.et.tiragn.com.et`. **Tip:** enter the short name only and end CNAME values with a dot. Check with DNS over HTTPS (`cloudflare-dns.com/dns-query`); Google's resolver cached the earlier "not found" answer for up to 30 minutes.


## 2026-12-07 (late night): full review against the SRS, defects fixed

A line-by-line review of the backend, workers, proxy, frontend and stack against the SRS found real defects. Fixed and tested (72 backend tests, 89% coverage; frontend builds):

- **Lost work (the worst one).** The API sent SQS messages and WebSocket events *before* its transaction committed. A fast worker could read the old rows and skip the job for good: a signed report never got its PDF (the worker saw "not signed"), a submitted case never ingested (it saw "draft"), a notification vanished. **Fix:** `app.db.after_commit` queues the send and runs it only after commit (dropped on rollback). The 5-minute sweep now also re-sends anything left waiting: submitted cases, signed reports without a PDF, queued notifications. **Aha:** "send the message last in the handler" is not the same as "after commit"; FastAPI commits in the dependency teardown, after the handler returns.
- **Image proxy path traversal.** `studies/<uid>/../../patients` reached the image server's own REST API with the server's credentials, because httpx resolves `..` segments. The proxy now accepts only DICOMweb study paths (one regular expression), forwards only known query parameters, and pins a study search to the one study it checked.
- **Same study in two cases.** The access check looked up one case per StudyInstanceUID, so a second upload of the same public dataset could lock out the first owner. Now any case the user belongs to counts, and de-identification gives every case its own UIDs (PS3.15), so studies no longer collide in Orthanc.
- **Upload size not enforced.** Presigned part URLs cannot cap size, and the server trusted the declared size. Completion now rejects a file larger than declared.
- **Audit IP spoofable.** The first `X-Forwarded-For` entry is whatever the caller sends; the API now uses API Gateway's source IP (and the last, AWS-added entry behind the Lambda Web Adapter).
- **Suspension.** Suspending a radiologist now returns their claimed cases to the queue and bans the sign-in account through the Amplify sign-in admin routes (SigV4 as `service_role`, no key: `<backend>/auth/admin/ban-user`), which also ends their sessions (FR-SEC-04).
- **Two-factor and licenses on the server.** Radiologist and admin requests are refused when the sign-in service reports two-factor off (FR-AUTH-05); an expired license closes the queue at once, not at the next daily check (FR-VER-04).
- **Day and night disagreed.** The dashboard counted night as 18:00–06:00; the logo and landing page say 20:00–08:00. One constant now drives both.
- **Viewer (FR-VIEW-02).** Added length and angle measurement in millimetres (from PixelSpacing, or ImagerPixelSpacing marked approximate), CT window presets done by the image store (`/rendered?window=center,width,linear`), two series side by side, keyboard scrolling; Ctrl+scroll no longer zooms the whole page. **Resource:** the Orthanc DICOMweb plugin NEWS file confirms the `window` parameter (added 2019).
- **Smaller fixes:** live notification bell with an alert for emergency cases, escalations and critical results (FR-Q-06); cases near their target highlighted in the queue (FR-SHF-05); subspecialties on the verified badge (FR-VER-05); email and SMS link to the case (FR-NTF-01); ingestion retries when the image store is down instead of telling the submitter their images are unreadable; raw uploads expire 7 days after ingestion (FR-DCM-05, S3 lifecycle on an `ingested` tag); CSV export quotes formula-like cells; template renames cannot crash; message attachments must be the sender's own; copy says "our radiologists".
- **Observability (NFR-14):** eight CloudWatch alarms (three dead-letter queues, ingest queue age, API errors, API 5xx, timer errors, report hash mismatch) on an SNS topic. A code comment had claimed the hash-mismatch alarm existed; now it does.
- **Lesson:** reading the code against each requirement ID found more than the tests did, because the tests were written by the same hand as the code.

## 2026-12-07 (night): OHIF Viewer v3 integrated (FR-VIEW-01)
- **What:** our radiologists now read in OHIF v3 inside the workspace (window/level, measurements, layouts, MPR, hanging protocols); the light quick viewer stays one click away and is the default for patients and physicians.
- **How:** no OHIF fork and no monorepo build. `frontend/scripts/ohif.mjs` runs after `vite build`: it downloads `@ohif/app` 3.13.18 from npm, checks the registry's SHA-512, copies `dist/` without the 136 MB ONNX models, and patches the public path from `/` to `/ohif/` (8 bundles, the page, the CSS font URLs). `amplify.jsonc` routes `/ohif/viewer*` to OHIF's page and adds `spa_fallback`, which also fixed a 404 on reloading any app page such as `/cases/42`.
- **Aha:** OHIF reads `?token=` once, but our sign-in tokens last 15 minutes. Instead, `app-config.js` wraps `fetch` and `XMLHttpRequest` and adds the *current* token (read from the parent page at send time) to proxy requests only, so a long read does not fail mid-study.
- **Problems hit:** Orthanc writes its own host into BulkDataURI (fixed with OHIF's `bulkDataURI.transform` plus an instance-level `/bulk/` path in the proxy, traversal-tested); OHIF searches for prior studies by patient ID, which the proxy now answers with `[]` rather than passing on.
- **Verified:** headless Chrome against a local harness with a synthetic CT slice: every DICOMweb request carried the token and the image rendered. Deployed to preview; `/ohif/viewer` answers 200.
- **Known issue:** Amplify serves OHIF's 17.6 MB main bundle uncompressed (3.4 MB gzipped), which is slow on a weak link. Our radiologists load it once per session; patients never load it.

## 2026-12-08: daily upload limit per person (FR-SEC-09)
- **What:** each person can upload at most 1 GB in any 24 hours, across all their cases (images, documents and message attachments together). Files we rejected don't count. The 2 GB per-case limit stays. Admins change the daily limit in Settings (in MB).
- **Why:** the per-case limit alone let one account fill Orthanc's 20 GB store in an afternoon and push us out of the free tier before judging ends.
- **How:** checked when an upload starts, using a new migration (a settings row plus an index on `case_files (uploaded_by, created_at)`; nothing removed). The refusal says how much is left; the app also shows, in the person's own time zone, when the file will fit again.
- **Tests:** 73 pass, including the 1 GB limit across two cases, the remaining allowance, and the reset after 24 hours. Deployed to preview; the migration applied.

## 2026-12-08: official competition rules read against our plan
- The official Terms and Conditions differ from our notes: the deadline is January 30, 2027 (11:59 p.m. PT), but judging starts January 16, so we keep January 15 as our target. The criteria are now Technical innovation and originality (also the tie-breaker), Craft and execution, Usefulness and impact, and Creativity and storytelling, scored first by an AI system plus human review.
- New requirements we lacked: an OSI open-source license (added `LICENSE`, MIT), a video that names the competition out loud with `#AWSAmplifyCompetition` at the start of its description, and an article that states the category and links to the app, repo and video. CLAUDE.md and the SRS timeline are updated.
- **Lesson:** read the official rules, not the announcement. The rules added a pass/fail "ship gate" that includes being reachable by an AI scorer, which turns our public pages and demo-account sign-in into requirements, not polish.

## 2026-12-08: public judge tour with realistic sample cases
- **Why:** judges rarely sign in and test by themselves, and our radiologist and admin accounts need two-factor codes. `/tour` shows the whole product with no sign-in, as each role sees it.
- **What:** twelve chest CT cases on the live platform: a 2 a.m. emergency reported in 39 minutes by our radiologist in the United States and not yet opened by the referring physician; one case waiting in the queue; ten reported and read over ten days, by day in Ethiopia and by night in the United States. The page shows the timeline in both time zones, the OHIF viewer with the case's own images, the signed report with its verified hash and PDF, the SMS, the physician's notifications, the queue, the ten cases and the dashboard over them.
- **How:** real rows, images and signed reports, made by the same ingest and signing code as real cases, marked with `cases.tour_key` and kept out of the queue, claims, escalation and the real dashboard. The DICOMweb proxy serves tour studies without a token and nothing else.
- **Aha:** the LIDC-IDRI collection ships expert nodule segmentations, so each tour report could be *computed* (sizes from the readers' outlines, side from the scan coordinates, Fleischner 2017 recommendations) instead of written by someone who is not a radiologist. The generator is in `backend/scripts/tour_generate.py`.
- **Problems hit:** the sign-in admin search refused an email with `@` until it was URL-encoded (it broke the SigV4 signature); signed reports cannot be edited, by design, so a wording fix ("mass" for lesions of 30 mm or more) applies to the next seed, not to the preview cases already signed.
- **Resource:** The Cancer Imaging Archive's NBIA REST API (`getSeries`, `getImage`) needs no account for public collections.
- **Verified:** 79 backend tests pass (coverage 89%); on preview, all 12 cases seeded (1,588 slices), and the page renders the real CT through the proxy with no sign-in, full 24-hour coverage and verified report hashes.

## 2026-12-08: one case at a time for each radiologist
- **Rule:** any eligible radiologist may claim any queued case, but must sign its report, or release it, before claiming another (FR-CLM-05, now Must; it replaces the old setting of up to 3 open claims).
- **How:** the claim locks the radiologist's own row before counting their open claims, so two claims sent at the same moment by the same person cannot both succeed. The refusal names the case they hold, and the queue shows it with an "Open your case" button and turns the Claim buttons off. The admin setting was removed.
- **Verified:** 79 backend tests pass, including the new "one case at a time" test (claim, refuse the second, release, claim again). Deployed to preview.

## 2026-12-08: diagnostic viewer for our radiologists and admins only
- Patients and referring physicians now see their own images in Quick view only; the OHIF diagnostic viewer and its switch are hidden for them (FR-VIEW-05 updated). Radiologists and admins keep both. Payments stay out of scope for version 1.0, by decision.

## 2026-12-08: every license is checked by an administrator, including renewals
- **Problem found:** anyone can sign up as a radiologist, but sees nothing until an administrator approves them (FR-VER-02). Two gaps remained: (1) an administrator could approve someone whose license scan was never uploaded; (2) access was granted by *any* unexpired license row, so an approved radiologist whose license expired could type in a new license with a far-off expiry date and keep their access without anyone checking it.
- **Fix:** licenses now carry `verified_at` / `verified_by`. Only a verified, unexpired license gives access; approving checks that the scan exists in S3 and verifies that license. A renewal puts the radiologist back on the administrators' review list ("new license to check"), and the queue tells them it is waiting. Existing approved licenses were marked verified by the migration.
- **Verified:** 80 backend tests pass, including the "fake renewal" case.

## 2026-12-08: end-to-end review of the license and claim changes
A review of the day's work against the code paths it touches found nine defects, all fixed:
1. **Coverage and reassignment still trusted unchecked licenses.** The eligibility list behind the coverage bar, escalation alerts and admin reassignment counted any unexpired license. It now counts only verified ones.
2. **No way to refuse a bad renewal.** Rejecting removed the radiologist's access even when their current license was verified, the declined license stayed on the review list for good, and a later approval would have verified it. Licenses now carry `declined_at` and `declined_reason` (a new, additive migration). For an approved radiologist, "Decline new license" refuses only that license and keeps their access.
3. **"Scan uploaded" was always true.** The S3 key is set before the browser uploads, so a failed upload showed as "waiting for an administrator" forever, while administrators never saw it. The profile now asks S3, and the queue explains that the scan did not arrive.
4. **Reassigning to a busy radiologist** released the current reader's claim (changing EventBridge timers that a database rollback cannot undo) before refusing. The check now runs first, with a message written for the administrator.
5. **Rejecting an applicant left their open case claimed** until the claim timed out. It now returns to the queue, like a suspension.
6. **An already-expired license could be submitted.** It is now refused.
7. **Wording after approving a renewal** said "You can now see the case queue" to someone who already could.
8. **The assign dialog** listed the suspended tour radiologists and showed its errors behind the dialog.
9. **The profile kept a stale status** after a license upload moved it from expired or rejected back to pending.
- **Lesson:** a database rollback does not undo calls already made to other services. Check every rule that can refuse a request before the first call that has effects outside the database.
- **Verified:** 86 backend tests pass (6 new), and the frontend builds.

## 2026-12-08: CV and qualifications alongside the practising license
- **What:** radiologists now submit a CV and may add qualifications (a degree, a specialty certificate, an MSc, a PhD) next to their practising license (FR-VER-01). An administrator checks each document. Approval needs a verified, unexpired practising license and a CV; qualifications need no expiry date and never give access on their own (FR-VER-02).
- **Why a license and not a degree:** a degree shows training, but only a current license from the Ministry of Health or a state medical board lets a doctor report on patients, and a degree never expires, so it cannot carry the expiry protection of FR-VER-04.
- **How:** one additive migration (`licenses.kind` = license, qualification or cv, a `title`, and checks that keep every license field required for a license). The expiry job, the eligibility list and the access check look only at practising licenses.
- **Problem hit:** a scripted edit of the profile page replaced a range that also held the weekly schedule and "available now" components. They were restored from the session's earlier full write of the file and checked string by string against the live preview bundle. **Lesson:** replace a function by its own boundaries, never by "from here to the next thing I added", and keep the code in git (the repository has no commits yet).
- **Verified:** 87 backend tests pass, including a PhD with no expiry that cannot give access on its own, and the CV required for approval.

## 2026-12-08 — Production live, AI keys hardened

**Built**
- Production deployed: Amplify environment `production` (https://tiragn.amplify.app) and CDK stack `Tiragn-production` (API, jobs, WebSocket, DICOMweb proxy, file bucket, its own Orthanc server).
- AI assistant keys hardened: a strict Content-Security-Policy on the site (`frontend/csp.ts`) lets the page talk only to our own backend hosts and the four AI providers; OHIF gets its own policy that allows only our site and the DICOMweb proxy. Keys are now kept for the tab's session only (no "remember on this device"), and the key form tells each radiologist how to make a limited key for their provider.
- Clearer AI errors: a model outside the provider's free tier now says so; replies are plain text so drafts paste cleanly into a report.

**Problems and fixes**
- *Admin could not sign in ("confirm your email first").* Accounts created by an operator were never confirmed. Fix: `aws amplifygen3 backend user edit --email-verified` right after creating an admin.
- *Production stack stuck downloading a 149 MB image.* The PDF worker's base image used a floating tag, and AWS had published a new version, so the build re-downloaded it over a slow link. Fix: pin `public.ecr.aws/lambda/python:3.12` by digest; builds are now reproducible and use the cache.
- *Amplify uploads failed ("The upload did not complete").* The TLS handshake to the upload host took 13 s while the image download saturated the connection. Fixed itself once the download stopped; retry loops covered the gap.
- *Second stack collided on the launch template name.* `ec2.Instance` with `requireImdsv2` names its template `ServerLaunchTemplate` in every stack. Fix: the CDK flag `@aws-cdk/aws-ec2:uniqueImdsv2TemplateName`, set only for non-preview stacks so preview's Orthanc server is not replaced.

**Aha**
- Keeping user API keys in the browser is safer than a central key store only if the page cannot send them anywhere else: the Content-Security-Policy `connect-src` list is what turns "keys in the browser" from a liability into a defensible design.
- A free Gemini key works with Gemini 3.5 Flash but not with Gemini 4 models (429 with a `FreeTier` quota id).

## 2026-12-08 — Two-factor sign-in made optional

- Decision: two-factor sign-in (TOTP) is optional for every role, including radiologists and admins (FR-AUTH-05 updated in SRS.md).
- The forced enrolment screen is gone; turning two-factor on or off now lives in a Settings card. Signing a report asks for the authenticator code only when two-factor is on.
- The API no longer refuses radiologists and admins without two-factor; tests updated (`test_two_factor_is_optional`, `test_signing_without_two_factor`).
- Auth screens no longer show "Sign out": the confirm-email and onboarding screens offer "Use a different account" instead.

## 2026-12-08 — AI assistant redesign, documents, admin notifications, tour

- AI assistant is now a full-page workspace: model list by provider on the left (a drawer on phones), one scrolling conversation pane that follows a reply only while the reader is at the bottom (the page itself never scrolls), a growing message box with icon buttons, a typing indicator and suggestion cards. Conversations live only in page memory, never in the database or the browser.
- Radiologist documents: separate sections for the practising license (required), CV (required) and qualifications (optional, several). Country for licenses and qualifications is Ethiopia or the United States only, enforced by the API.
- Admins are notified (in app and by email) whenever a radiologist submits a document for review (`radiologist.pending`).
- Production judge tour seeded (10 cases); "Take the tour" added to the landing navigation.
- *Lesson:* "notifications don't work" was two things. The admin notification had never been built, and the report-ready path had simply never fired with email on preview (only tour reports, which deliberately get no email). A read-only operator command (`{"ops":"notification_stats"}`) now shows notification counts by type, channel and status, with the last error.
- Report PDF redesigned (FR-RPT-06): Tiragn logo letterhead, patient and examination panel, critical-finding banner, section headings, addendum boxes, a signature block with Tiragn's round stamp (ring text set letter by letter in SVG, since WeasyPrint has no reliable `textPath`), and a footer with the case number and "Page n of m". Checked by rendering a sample inside the real PDF worker image. *Gotcha:* running the image with a custom entrypoint leaves `/var/task` off `sys.path`, so WeasyPrint silently fell back to the plain-text PDF; the Lambda runtime adds it.

### 2026-12-09 — Judge tour redesign
- Rebuilt `/tour` as a numbered story (01–08). The hero shows the same minute as two clocks, 02:00 in Addis Ababa and 18:00 in New York. The referral is a physician card. The image viewer opens only when a judge clicks its poster, so the page no longer shows a large black frame or loads OHIF on a slow link. The ten past cases are cards that show the shift, priority, the reader and turnaround against target, instead of a wide table. The stack is shown as cards, and a closing call to action ends the page.
- Widened the y-axis of the hourly turnaround chart so labels such as "4 h 10 min" are no longer clipped.
- Lesson: check full-page screenshots of public pages on desktop and phone after every redesign. The clipped chart labels and the black viewer frame were only visible that way.

### 2026-12-09 — Report PDF: signature, seal, report ID and QR code
- The tour's "Open the signed PDF" still showed the old layout. Signed PDFs are never redrawn (recipients keep what they received), so the tour PDFs made at seeding kept the old template. A new operator command, `{"ops":"tour_pdfs"}`, redraws the tour reports only; real reports are never touched.
- Signature: the radiologist's name in a script font (Great Vibes, SIL Open Font License, bundled in `backend/app/assets`) on a signature line, next to the stamp.
- Stamp redesigned as a clean seal: "TIRAGN TELERADIOLOGY" across the top, "ADDIS ABABA, ETHIOPIA" across the bottom, "ELECTRONICALLY SIGNED" and the date in the middle; no bullets or stars. Bug fixed: the stamp showed only the day ("08") instead of the date.
- Report ID (e.g. RPT-9F6B-61C3-948D, from the report's UUID, no patient data) and a QR code (segno, pure Python) on every PDF. The QR opens `/verify/<report ID>`, a public page that says whether the report is genuine and unchanged since signing (hash recomputed), who signed it and when, and never shows patient details.
- *Gotcha:* ring text placed at a fixed angle per letter looks uneven; spacing each letter by its real advance width (DejaVu Sans Bold) fixes it. Checked the QR by decoding the rendered PDF.
- Verified badge: a blue check rosette (like Twitter's) next to an approved radiologist's name replaces the "Verified radiologist" text, on the PDF, the case page and the tour (FR-VER-05).
- *Bug found through it:* the daily license check had set the tour's sample radiologists to "expired" (they have no license document), so the badge was missing. The check now skips tour accounts, and `{"ops":"tour_pdfs"}` puts them back to approved.

### 2026-12-09 — Shared demo accounts for judges, README, CI
- **What:** three shared accounts (administrator, radiologist in Ethiopia, referring physician) with one password, listed in the README, so judges can try every role. An operator command creates or restores them (`{"ops":"demo_accounts","password":…}` on the Ingest Lambda): it creates missing accounts, resets the password, re-approves the radiologist, and gives the radiologist a verified license and CV.
- **Why the guards:** several strangers share each account, so one of them must not be able to lock out the rest. Shared accounts cannot change their password, two-factor sign-in or profile (hidden in Settings, refused by the API), and the shared administrator cannot create or suspend users, reject radiologists, change platform settings or edit report templates. Shared accounts get in-app notifications only: their mailboxes do not exist, and bounced email would hurt our SES sending reputation.
- **README** rewritten for judges and the AI scorer: the 2 a.m. story first, then what the platform does, live screenshots of the tour, the signed PDF and the verification page, the architecture and its reasons, security, costs, and how to run it.
- **CI:** GitHub Actions runs the backend tests against PostgreSQL 17 (with lint and the 70% coverage floor), type-checks, lints and builds the frontend, and type-checks the CDK stack.
- **Verified:** 108 backend tests pass (5 new for the shared accounts).
- **Problem found (shared accounts):** the app hides two-factor for shared accounts, but the sign-in service's own routes still let anyone turn it on and lock the others out. Reproduced on preview: enable, confirm with a computed TOTP code, and sign-in then asked for a code nobody else had.
- **Fix:** the 5-minute sweep asks the sign-in service whether any shared account has two-factor on, and turns it off with the admin `updateUser` route (`twoFactorEnabled: false`). Verified on preview: locked, sweep reported `demo_two_factor_reset: 1`, sign-in worked again without a code.
- **Lesson:** our database role cannot change the sign-in tables in the `auth` schema (permission denied), and `information_schema` hides what a role cannot use, so a lookup there silently finds nothing. Go through the sign-in admin API, and look in `pg_catalog` when checking what exists.

### 2026-12-09 — Icons: no emoji, no typed symbols
- The README used emoji as icons, and the app used typed symbols (⚠, !, ✓, ✕, ×) for badges, close buttons and status labels. Both look unfinished. The README now uses plain bold lead-ins. The app uses one small set of line icons (`IconAlert`, `IconCheck`, `IconClose` in `components/ui.tsx`), drawn like the rest of its icons, and the tour now uses the shared priority badge.
- Problem hit: `.chart svg { width: 100% }` stretched an icon inside a dashboard label to the full chart width. Icons inside charts now have a fixed size.
