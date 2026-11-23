# Backlog

The work is split into epics, and each epic into tasks small enough for one branch and one pull request. Task IDs follow the `CH-xxx` commit prefix. Each task says what "done" means so it is clear when to close it.

## Order of work

Epics are numbered by topic, not by the order they're done in. The plan:

1. **Foundations, sign-in and content** (Epics 0-2): done.
2. **Booking** (Epic 4, CH-020 to CH-030; CH-031 reminders are optional).
3. **Launch** (Epic 3), in the order listed there: content review, deploy, production email (needed before booking goes live), error tracking, backups, custom domain, continuous deployment, link previews.
4. **Optional:** the job tracker (Epic 5), flashcards (Epic 6) and extras (Epic 8), as time allows.
5. **Wrap-up** (Epic 7): the final README, once the scope is settled.

## Epic 0: Foundations

- [x] **CH-002 Project setup with uv.** `pyproject.toml`, Python 3.14, `src/career_hub` package layout, dev dependencies (pytest, mypy, ruff, pre-commit).
  *Done when:* `uv sync` works and `uv run pytest` runs.
- [x] **CH-003 Code quality tooling.** ruff rules and formatting, `mypy --strict`, pre-commit hooks for ruff, mypy and gitleaks.
  *Done when:* `pre-commit run --all-files` passes.
- [x] **CH-004 App factory and config.** `create_app()`, typed settings loaded from environment variables, separate development, test and production config, a `/healthz` endpoint.
  *Done when:* a test calls `/healthz` and gets 200.
- [x] **CH-005 Docker.** Multi-stage `Dockerfile` running as a non-root user; `docker-compose.yml` with the app, PostgreSQL and Mailpit; `.env.example`.
  *Done when:* `docker compose up` serves `/healthz`.
- [x] **CH-006 Database setup.** SQLAlchemy 2.0 engine and session handling, Alembic migrations, a first empty migration.
  *Done when:* `flask db upgrade` runs against the Compose database.
- [x] **CH-007 Test infrastructure.** pytest fixtures for the app, test client and a real PostgreSQL test database, with each test rolled back afterwards.
  *Done when:* a test writes to the database and the next test sees a clean one.
- [ ] **CH-008 Continuous integration.** GitHub Actions running ruff, mypy and pytest with a PostgreSQL service container, plus a coverage report.
  *Done when:* the workflow passes on a pull request.
- [x] **CH-009 Base layout.** Base Jinja template, navigation, a small CSS setup, flash messages, 404 and 500 pages.
  *Done when:* an unknown URL shows the custom 404 page.

## Epic 1: Owner sign-in and security

- [x] **CH-010 Owner account.** User model, password hashing with argon2, a `flask create-owner` CLI command.
  *Done when:* the command creates the owner and stores only a hash.
- [x] **CH-011 Sign-in and `@owner_required`.** Typed session sign-in (instead of Flask-Login), WTForms with CSRF protection, sign-in and sign-out pages, a decorator for private pages.
  *Done when:* tests show a private page redirects visitors and loads for the owner.
- [x] **CH-012 Security baseline.** Secure session cookies, security headers including a Content Security Policy, rate limiting on sign-in, session expiry.
  *Done when:* tests check the headers and the sign-in rate limit.

## Epic 2: CV and portfolio

- [x] **CH-013 Content storage.** CV and projects stored as YAML and Markdown files in `src/career_hub/content/`, validated with Pydantic models at start-up.
  *Done when:* invalid content fails with a clear error message.
- [x] **CH-014 CV page.** Experience, skills, certifications and contact options, with no phone number or other private details.
  *Done when:* the page renders from `content/`.
- [x] **CH-015 Portfolio pages.** A projects list and a page per project, with links to GitHub and live demos.
  *Done when:* adding a project file adds a page without code changes.
- [x] **CH-016 Page metadata.** Page titles, meta descriptions and Open Graph tags, so links shared on LinkedIn show a proper preview.
  *Done when:* each public page has its own title and description.

## Epic 3: Launch

- [x] **CH-017 Production setup.** gunicorn, production config, static files, a health check used by the host.
  *Done when:* the production Docker image runs locally with production settings.
- [ ] **CH-049 Review content before launch.** Read every public page and content file (CV, profile, home page, project write-ups) for accuracy, private details and typos, and check each claim against the code and the PDF CV.
  *Done when:* every public page has been read in full and its content matches the CV and what the code actually does.
- [x] **CH-053 Design refresh.** A developer-modern design built to WCAG 2.2 AA: colour tokens for light and dark mode, IBM Plex type with system fallbacks, a stronger home page, and restyled CV, project and booking pages. Automated contrast and page-structure checks. See `docs/design.md`.
  *Done when:* every colour pair passes AA in both themes, every page passes the structure checks and works at 320px wide, and keyboard focus is always visible.
- [ ] **CH-018 Deploy.** Pick a host (Render or Fly.io for now, AWS later), managed PostgreSQL, HTTPS.
  *Done when:* the public pages and booking are live at a public URL.
- [ ] **CH-044 Production email.** A real email provider, with sender records (SPF, DKIM) set up for the domain.
  *Done when:* confirmation emails reach a Gmail inbox, not spam.
- [ ] **CH-045 Logging and error tracking.** Structured logs, plus error tracking (for example Sentry's free tier).
  *Done when:* a deliberate error shows up in the tracker with its request details.
- [ ] **CH-046 Backups.** Scheduled database backups and a tested restore.
  *Done when:* a restore into a fresh database works.
- [ ] **CH-047 Custom domain.** Point a domain at the app, with HTTPS.
  *Done when:* the site loads on the domain with a valid certificate.
- [ ] **CH-019 Continuous deployment.** GitHub Actions deploys `main` after the checks pass.
  *Done when:* merging to `main` updates the live site.
- [ ] **CH-050 Check link previews after deployment.** Real link previews can't be tested on localhost: after deployment, run the home, CV and project pages through LinkedIn's Post Inspector.
  *Done when:* LinkedIn shows the right title, description and image for each public page.

## Epic 4: Booking (the core feature)

- [x] **CH-020 Booking design note.** Write down the data model and rules in `docs/booking.md`: call lengths, minimum notice, how far ahead people can book, gaps between calls, call methods, limits, and booking states.
  *Done when:* the note answers every rule question the later tasks need.
- [x] **CH-021 Availability windows.** Models and migrations for weekly availability windows (seeded Monday to Friday, 10:00–18:00 Europe/London) and whole-day blocked dates, plus owner pages to edit the weekly hours and add or remove blocked dates. See `docs/booking.md`.
  *Done when:* the owner can change the weekly hours and block a date, and a blocked date offers no times.
- [x] **CH-022 Booking model and exclusion constraint.** The `booking` table from `docs/booking.md`: `blocked` range of `[start, end + 15 minutes)`, method (phone, Google Meet, Teams), status (confirmed or cancelled), `cancelled_by` (booker or owner), `reschedule_count`, and check constraints (15–90 minutes in 15-minute steps, at most 2 reschedules). An `EXCLUDE USING gist` constraint on confirmed bookings, tested with two database connections booking at once.
  *Done when:* the database rejects a confirmed booking that overlaps another or starts less than 15 minutes after one ends, including when both arrive at the same moment.
- [x] **CH-023 Open-times calculation.** A pure, typed function (using a generator) that returns bookable start times for a chosen length: inside the weekly windows (London time), not on blocked dates, starting every 15 minutes, fitting entirely inside the window, keeping 15 minutes after every booking, at least 2 hours from now, at most 4 weeks ahead, and never on a day that already has 5 calls. Tested with Hypothesis.
  *Done when:* property tests show it never returns a time that breaks any of these rules, across summer-time changes.
- [x] **CH-024 Unit of work and booking limits.** A context manager that wraps each booking transaction, turns the exclusion constraint error into a `SlotTakenError`, and takes PostgreSQL advisory locks for the London date and the email address before checking the daily maximum (5) and the per-email maximum (3 upcoming).
  *Done when:* a booking that loses a race shows "that time was just taken", and simultaneous bookings can't exceed 5 a day or 3 per email.
- [x] **CH-025 Public booking flow.** A "Book a call" page: choose a length (15–90 minutes), a date and a time (shown in the visitor's time zone), and how to talk (phone, Google Meet or Teams, each shown only when configured), then enter name, email, company, optional hiring role and optional message (up to 1,000 characters), then see a confirmation page.
  *Done when:* a recruiter or hiring manager can book a call end to end in a browser.
- [x] **CH-026 Email sending.** A typed email interface with SMTP (Mailpit in development) and a fake for tests. The booker's confirmation includes a calendar (`.ics`) file and the call's instructions: for phone, the owner's number (`OWNER_PHONE`); for Google Meet or Teams, a request to send an invite to the owner's invite address (`INVITE_EMAIL`). The owner is notified of every booking.
  *Done when:* both emails appear in Mailpit with the right instructions for each method, and the phone number never appears on a web page.
- [x] **CH-027 Reschedule and cancel links.** Signed links in the confirmation email that stop working when the call starts. The booker can cancel any time before the call, and reschedule up to 15 minutes before it, at most twice; the new time follows every booking rule, and the same booking is updated.
  *Done when:* tests cover valid, expired and tampered links, cancelling close to the call, and the 15-minute and two-reschedule limits.
- [x] **CH-028 Owner bookings page.** Upcoming and past calls with their method and status. The owner can cancel any call with an optional reason, which is emailed to the booker. Cancelled calls show who cancelled as "recruiter or hiring manager" or "you", never a name.
  *Done when:* the owner can cancel a call and the booker receives the reason.
- [x] **CH-029 Abuse protection.** Rate limit on the booking form, a hidden honeypot field, email validation, and a clear message when an email already has 3 upcoming bookings.
  *Done when:* tests show repeated submissions are blocked and a fourth upcoming booking for the same email is refused.
- [x] **CH-030 Data retention and privacy page.** A scheduled command, run every 15 minutes, that removes bookers' details (name, email, company, role, message) 30 minutes after their call's scheduled end (leaving room for calls that overrun), and straight away for cancelled bookings, keeping anonymous fields. A short privacy notice on the booking page.
  *Done when:* the command removes personal data from bookings that ended 30 minutes ago and from cancelled bookings, leaves calls that ended less than 30 minutes ago untouched, and keeps the anonymous fields.
- [ ] **CH-031 Reminder emails (optional).** An email to the booker and the owner a few hours before the call, sent by a scheduled job, repeating the call's instructions (phone number or invite request).
  *Done when:* the scheduled job sends each reminder only once, before the call's details are removed.

## Epic 5: Job application tracker

- [ ] **CH-032 Tracker models.** Company, Application (stage, dates, source, link, salary range), Note and Reminder, with migrations.
  *Done when:* the migration applies and the models are fully typed.
- [ ] **CH-033 Application pages.** Create, view, edit and delete applications and their notes.
  *Done when:* the owner can manage applications without the database console.
- [ ] **CH-034 Board view.** Columns per stage, with HTMX drag-and-drop to move an application. Every move is recorded in a stage history table.
  *Done when:* dragging a card changes its stage and adds a history row.
- [ ] **CH-035 Follow-up reminders.** A list of due follow-ups on the owner dashboard.
  *Done when:* overdue reminders are shown at the top.
- [ ] **CH-036 Stats page.** Applications per stage, conversion between stages and time to first response, calculated with SQL aggregation.
  *Done when:* the numbers match a hand-checked test data set.
- [ ] **CH-037 CSV export.** A streamed download built with a generator.
  *Done when:* the export works for thousands of rows without loading them all into memory.
- [ ] **CH-038 Link bookings to applications.** Attach a recruiter call to an application, so the tracker shows the whole history.
  *Done when:* an application page lists its calls.

## Epic 6: DVA-C03 flashcards

- [ ] **CH-039 Flashcard models.** Deck, Card (question, answer, explanation, exam domain), ReviewState and ReviewLog, with migrations.
  *Done when:* the migration applies and the models are fully typed.
- [ ] **CH-040 SM-2 scheduler.** Pure functions working on dataclasses, tested with Hypothesis (for example: the ease factor never drops below 1.3 and intervals never go down after a correct answer).
  *Done when:* the property tests pass and the module has 100% coverage.
- [ ] **CH-041 Card import.** A CLI command that imports cards from CSV or Markdown and skips duplicates.
  *Done when:* importing the same file twice adds no cards.
- [ ] **CH-042 Review session.** Show due cards, reveal the answer, grade it, then move to the next card with HTMX.
  *Done when:* grading a card schedules its next review.
- [ ] **CH-043 Progress page.** Cards due, accuracy per exam domain, review streak.
  *Done when:* the weakest domain is easy to spot.

## Epic 7: Wrap-up

- [x] **CH-048 Final README.** Screenshots, an architecture diagram, a coverage badge, and the real measured numbers.
  *Done when:* someone new can understand and run the project from the README alone.

## Epic 8: Optional extras

- [ ] **CH-051 Calendar sync with Outlook.** Read busy times from the owner's Outlook calendar (Microsoft Graph) and hide them from the booking page, so blocked dates don't have to be kept up to date by hand.
  *Done when:* a busy event in Outlook removes the matching times from the booking page.
- [ ] **CH-052 CV upload mapping.** Upload a CV (PDF or Word) on a private page and map it to `cv.yaml`, possibly with an AI model extracting the sections, for review before saving.
  *Done when:* uploading a CV produces a validated `cv.yaml` draft the owner can review and save.
