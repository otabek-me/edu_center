# EduCenter Platform

Django platform for managing an education center. Phases 1–12 cover the project foundation, account and student workflows, academic management, public content, quizzes and imports, competitions, rankings, notifications, billing, role-based dashboards, security checks, and deployment readiness.

## Requirements

- Docker Desktop with Docker Compose
- Git

## Local setup with Docker

```powershell
Copy-Item .env.example .env
```

Set a unique `DJANGO_SECRET_KEY` in `.env`. Change the database password consistently in both `POSTGRES_PASSWORD` and `DATABASE_URL`, then run:

```powershell
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
```

The release container runs migrations and collects static assets once before the web and worker containers start. Nginx serves the site at `http://localhost:8000`; Django Admin is at `/admin/`, `/health/` is a liveness check, and `/ready/` checks PostgreSQL and Redis. Account registration and login are under `/accounts/`. In development, email verification messages are printed in the web container log.

## Local Python setup

Use Python 3.12 or later. Create and activate a virtual environment, install `requirements-dev.txt`, and set the variables in `.env`. For a local-only setup, `DATABASE_URL` may point to SQLite and Redis-backed features should use Docker Compose.

The public site's Tailwind CSS bundle can be rebuilt with `npm ci` followed by `npm run build:css`. Docker builds compile this stylesheet automatically.

## Phase 1 API

- `POST /api/v1/auth/token/` — obtain JWT tokens using `email` and `password`
- `POST /api/v1/auth/token/refresh/` — rotate/refresh a JWT
- `GET /api/v1/auth/me/` — return the authenticated account
- `POST /api/v1/auth/phone/otp/request/` — request a rate-limited phone verification code
- `POST /api/v1/auth/phone/otp/verify/` — verify a one-time code and receive JWTs for an active account
- `GET /api/v1/students/me/` — approved student profile
- `GET /api/v1/students/me/enrollments/` — the authenticated student's course/group enrollments
- `GET /api/v1/students/me/attendance/` — the authenticated student's attendance history
- `GET /health/` — container health check

Public pages include `/`, `/courses/`, `/teachers/`, `/news/`, `/about/`, `/contact/`, `/faq/`, `/privacy/`, `/terms/`, `/sitemap.xml`, and `/robots.txt`.

Student endpoints require an authenticated, active and approved student. Teacher access is scoped to the teacher's own groups in Django Admin; teachers can submit attendance there, but cannot create or edit courses, groups, or enrollments.

Student registration requires email confirmation and creates a pending application. A center admin reviews it from Django Admin → Students → Student profiles; approval activates the account and allocates its student code. Staff accounts are provisioned by a superuser. Teachers need a teacher account and profile, then can see only their own groups and enrolled students and record their lesson attendance.

To configure an academic term, create a course category and course, create a teacher account and its teacher profile, then create a group and lessons. Admins enroll approved students using the Enrollment admin form; it checks group capacity and duplicate membership. Attendance is entered through the attendance admin form, which uses the same service-level group and role checks as the API layer.

Development OTP codes are printed to the web container log. Production SMS uses a configured JSON endpoint (`SMS_API_URL`) with bearer token (`SMS_API_TOKEN`); the endpoint must accept `sender_id`, `recipient`, and `message` and return a 2xx response.

Publish news from Django Admin → Content → Posts. Draft and future-dated posts stay private; only published posts appear publicly. Course and teacher pages are based on active records. Consultation forms require contact details and privacy consent, are limited to five submissions per IP per hour, and appear in the admin inbox.

## Phase 4 quiz engine

Administrators create a quiz in Django Admin → Quizzes, add questions and choices, then use the quiz list action to publish a version. Approved students see eligible quizzes in their dashboard and can take them from the quiz page. Single-choice questions require exactly one correct choice; multiple-choice questions require at least one; short answers are held for manual review. Publishing snapshots the quiz so later draft edits do not change existing attempts.

Approved students can access quizzes without a course enrollment; course quizzes are visible only to students with an active enrollment in that course. Attempt limits are counted across versions, deadlines are set by the server, and answer keys are not included in quiz or answer-submission responses. Short-answer grading is available from Django Admin → Quizzes → Answers after submission.

- `GET /api/v1/quizzes/` — quizzes available to the authenticated student
- `GET /api/v1/quizzes/{id}/` — quiz version and questions, without correct-answer flags
- `GET /api/v1/quizzes/{id}/attempts/` — latest own attempt and whether another attempt can start
- `POST /api/v1/quizzes/{id}/attempts/` — start an attempt
- `GET /api/v1/quizzes/attempts/{id}/answers/` — restore the student's saved answers
- `PUT /api/v1/quizzes/attempts/{id}/answers/` — save or replace one answer (`question_id`, `selected_choice_ids`, or `response_text`)
- `POST /api/v1/quizzes/attempts/{id}/submit/` — submit and score an attempt; repeated submissions are safe
- `GET /api/v1/quizzes/attempts/{id}/result/` — own submitted result and answer review

Starting again while an attempt is in progress resumes that attempt instead of consuming another attempt slot. Admins can grade submitted short answers in Django Admin → Quizzes → Answers; grades update the attempt score and audit log.

## Phase 5 quiz question imports

From Django Admin → Quizzes → Quiz imports, upload a TXT, CSV, XLSX, DOCX, or text-based PDF file and select a draft quiz. Parsing runs in the Celery worker. Imported questions and choices are added to the draft quiz and the import is marked “Needs review”; inspect and edit the questions in the quiz admin before publishing. Failed imports show an error and can be selected for retry.

TXT, DOCX, and PDF use this structure:

```text
Question: Savol matni
A) Birinchi variant
B) Ikkinchi variant
Answer: A
Points: 1
Explanation: Ixtiyoriy izoh
```

CSV and XLSX require `question`, `option_a`, `option_b`, and `correct` columns. Add optional `option_c` through `option_h`, `points`, or `explanation` columns. The `correct` value is one or more labels such as `A` or `A,C`. Text and CSV files must be UTF-8 encoded.

Uploads are limited to 10 MB, 500 questions per file, and 100 PDF pages. Office documents are checked for unsafe or oversized archives. The supported question limit is 8 choices; points must be greater than zero and at most 999999.99. Keep the Celery worker running (`docker compose up --build` starts the configured worker) to process imports; without it, uploads remain pending.

## Phase 6 competitions

Administrators create a competition in Django Admin → Competitions and link it to a published quiz version. Set its registration deadline, start/end time, participant cap, optional time limit and passing score, and publish its status to make it public. Competitions are free by default; set an entry fee to require payment before registration is activated.

Approved students can register once. A course-linked quiz requires an active enrollment in that course. Attempts use the competition's fixed quiz version and are separate from regular quiz attempts. By default, each registration gets one attempt; when multiple attempts are enabled, the linked quiz version's attempt limit applies. The server caps each deadline at the competition end time. The official result uses the highest score, then the shortest elapsed time, submission time, and student ID as stable tie-breakers. Unresolved short answers must be graded before results can be published.

After the competition ends, an administrator publishes results from Django Admin → Competitions → select competitions → “Publish selected competition results.” This closes expired attempts, calculates each student's best result and rank, and makes the leaderboard visible on the public competition page when enabled. Public pages include `/competitions/` and `/competitions/{slug}/`; registered students take part from the competition page.

- `GET /api/v1/competitions/` — public published competitions
- `GET /api/v1/competitions/{slug}/` — public competition details and registration state for the signed-in student
- `POST /api/v1/competitions/{id}/register/` — register an approved student
- `POST /api/v1/competitions/{id}/attempts/` — start or resume a competition attempt
- `GET /api/v1/competitions/{id}/state/` — the student's latest attempt and eligibility to start
- `GET /api/v1/competitions/{id}/quiz/` — the linked quiz version, available only during an active registered attempt
- `GET /api/v1/competitions/{slug}/leaderboard/` — published public results, when enabled

Competition answers and submissions use the quiz attempt endpoints listed above.

## Phase 7 rankings and rewards

Each finalized regular quiz attempt awards points equal to its score. Attempts with short answers earn points only after all answers are reviewed; later grading corrections are recorded as additional ledger entries. Competition attempts do not receive regular quiz points. After an administrator publishes competition results, each participant's best result awards points once. Point transactions are immutable, and the global leaderboard shows at most 100 approved, active students by student code and points (not their names or email addresses).

The public leaderboard is at `/leaderboard/`; students can also see their points, badges, and certificates on the dashboard.

- `GET /api/v1/rankings/leaderboard/` — public global leaderboard (top 100)

Administrators create badges and award them from Django Admin → Rankings and rewards → Student badges. Badges are awarded manually in this phase. For competitions that should issue certificates, enable “Certificates enabled” before publishing the results. Students who meet the competition's passing score receive one certificate when results are published. Its shareable verification page is `/certificates/{verification-code}/`.

## Phase 8 notifications

The authenticated inbox is at `/notifications/`; students also see recent notifications on their dashboard. Notifications are private to the recipient and can be marked read in the inbox or through the API. Application decisions, finalized regular quiz results, competition registrations and published results, and badge awards create in-app notifications and queue an email after the database transaction commits. Competition attempts do not send regular-quiz result notifications. Email delivery runs through the Celery worker and retries transient SMTP failures; the development email backend prints messages to the console.

- `GET /api/v1/notifications/` — latest 100 notifications for the authenticated user
- `GET /api/v1/notifications/unread-count/` — unread notification count
- `POST /api/v1/notifications/{id}/read/` — mark one of the user's notifications read

Configure SMTP using the `DJANGO_EMAIL_*` settings. Set `DJANGO_SITE_URL` to the public HTTPS origin in production; it is used to make notification links absolute.

## Phase 9 billing

All billing is denominated in UZS. Course invoices use the course's current price; administrators can set a competition entry fee in Django Admin → Competitions. Approved students can find open paid course groups with `GET /api/v1/billing/course-groups/` and create a pending enrollment invoice with `POST /api/v1/billing/course-invoices/` (`group_id`). A paid competition's existing registration endpoint (`POST /api/v1/competitions/{id}/register/`) creates a pending registration and invoice instead of granting access. Free competitions keep their existing registration flow.

Students create a payment attempt with `POST /api/v1/billing/invoices/{id}/payments/`, providing `provider` (`payme` or `click`) and optionally `amount` for an installment. The response includes the Payme redirect URL or the signed Click checkout form fields. Only one online attempt per invoice can be in progress at a time; each payment is checked against its fixed amount. Invoices accept multiple payments, but a course enrollment or competition registration becomes active only after the full balance is verified. Check invoice status with `GET /api/v1/billing/invoices/{id}/`. Offline payments can be recorded by center administrators from Django Admin → Billing → Payment transactions; records are append-only and require a unique receipt/bank reference.

An unprepared online checkout attempt expires after 30 minutes and releases its invoice reservation; the payment API returns that expiry timestamp. Once Payme or Click creates/prepares the provider transaction, its local expiry is extended to 12 hours.

Configure merchant credentials outside source control using `PAYME_MERCHANT_ID`, `PAYME_MERCHANT_KEY`, `CLICK_MERCHANT_ID`, `CLICK_MERCHANT_USER_ID`, `CLICK_SERVICE_ID`, and `CLICK_SECRET_KEY`. Configure Payme's merchant account field as `payment_id`, which carries the payment transaction's opaque UUID. Optional checkout host overrides are `PAYME_CHECKOUT_URL` and `CLICK_CHECKOUT_URL`. Register these HTTPS callback endpoints in the provider dashboards:

- Payme Merchant API (JSON-RPC): `/api/v1/billing/payme/`
- Click SHOP API `Prepare`: `/api/v1/billing/click/prepare/`
- Click SHOP API `Complete`: `/api/v1/billing/click/complete/`

The Payme endpoint implements `CheckPerformTransaction`, `CreateTransaction`, `PerformTransaction`, `CancelTransaction`, `CheckTransaction`, and `GetStatement`, with Basic authentication and idempotent transaction state. Click callbacks validate the SHOP API MD5 signatures and provider service ID. Test credentials and callback URLs in the provider sandbox before enabling production traffic. Stripe remains deferred because it is not currently supported for Uzbekistan.

## Phase 10 dashboards

Signed-in students continue to use `/students/dashboard/`. Teachers and center staff can open `/dashboard/`: teachers see only their own active/planned groups, enrolled-student counts, and upcoming lessons; center administrators see operational metrics, pending applications and quiz imports, upcoming competitions, recent audit events, and the admin sections their account may access. The dashboard link in the site navigation routes each role to the appropriate panel.

## Phase 11 security and CI

The GitHub Actions workflow runs the test suite, Django checks, migration-drift check, Ruff, CSS build, production `check --deploy`, and `pip-audit` against runtime dependencies. CI uses placeholder-only credentials and does not connect to production services.

## Phase 12 deployment

For production, copy `.env.production.example` to `.env`, replace every placeholder, and set `DJANGO_SETTINGS_MODULE=config.settings.production`. The production settings require PostgreSQL, HTTPS, SMTP, a 50-character secret key, and a private S3-compatible media bucket. Use an instance/task role where available; otherwise provide both `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. For S3-compatible providers, set `DJANGO_MEDIA_ENDPOINT_URL` and its HTTPS `DJANGO_MEDIA_CUSTOM_DOMAIN`; AWS S3 can use the default endpoint or a custom media domain. Media URLs are signed for one hour.

The Compose stack builds one application image for the release, web, and worker services; web startup does not run migrations. The Nginx container is bound to `127.0.0.1:8000`; place a trusted TLS ingress in front of it, configure that ingress to send `X-Forwarded-Proto: https` and replace `X-Forwarded-For` with the client address, and do not expose the web container directly. The proxy uses the forwarded client address for rate limits. Quiz-import files are not served from the public media path.

Before deploying, run `docker compose config --quiet`, then `docker compose up --build -d`; verify `/ready/`, inspect `docker compose ps` and logs, and test the release in staging with a recent backup. Store database backups off-host and encrypt them. On a Linux host, create a custom-format database backup with:

```sh
mkdir -p backups
docker compose exec -T db pg_dump -Fc -U educenter educenter > "backups/educenter-$(date -u +%Y%m%dT%H%M%SZ).dump"
```

For a restore drill, stop writes first. The following replaces database contents and must only be run against the intended recovery target:

```sh
docker compose stop web worker
cat backups/educenter-backup.dump | docker compose exec -T db pg_restore --clean --if-exists --no-owner -U educenter -d educenter
docker compose run --rm release
docker compose up -d
```

Enable versioning/retention for the S3-compatible media bucket and include object recovery in restore drills. Keep the prior image tag and a verified database backup for releases; do not blindly reverse database migrations during code rollback.

## Tests and checks

```powershell
py -m pytest
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
```

The current tests cover account/application approval, student API access, enrollment capacity, role-based dashboards and teacher data scope, attendance authorization, public content visibility/search, consultation validation/rate limits, sitemap output, quiz publishing/version snapshots, quiz access and attempt limits, deadline handling, answer scoring/manual review, competition results, point awards, leaderboard privacy/order, signed and idempotent billing callbacks, partial payment accounting, and access gating.

## Production settings

Set `DJANGO_SETTINGS_MODULE=config.settings.production`, `DJANGO_DEBUG=False`, a strong secret, strict `DJANGO_ALLOWED_HOSTS`, `DJANGO_SITE_URL` to the public HTTPS origin, trusted HTTPS origins, PostgreSQL and Redis URLs, and SMTP credentials. Terminate TLS at a trusted reverse proxy and set `DJANGO_SECURE_HSTS_SECONDS` only after HTTPS is confirmed working end to end.
