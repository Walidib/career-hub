# Backlog

The work is split into epics, and each epic into tasks small enough for one branch and one pull request. Task IDs follow the `CH-xxx` commit prefix. Each task says what "done" means so it is clear when to close it.

Work through the epics in order. Epic 3 deploys the app early, while it is still small, so later features ship to a live site from the start.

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

## Epic 3: First deployment

- [x] **CH-017 Production setup.** gunicorn, production config, static files, a health check used by the host.
  *Done when:* the production Docker image runs locally with production settings.
- [ ] **CH-018 Deploy.** Pick a host (Render or Fly.io for now, AWS later), managed PostgreSQL, HTTPS.
  *Done when:* the CV pages are live at a public URL.
- [ ] **CH-019 Continuous deployment.** GitHub Actions deploys `main` after the checks pass.
  *Done when:* merging to `main` updates the live site.

## Epic 4: Booking (the core feature)

- [ ] **CH-020 Booking design note.** Write down the data model and rules in `docs/`: call lengths (for example 20, 30 or 45 minutes), minimum notice, how far ahead people can book, gaps between calls, and booking states (confirmed, cancelled, completed).
  *Done when:* the note answers every rule question the later tasks need.
- [ ] **CH-021 Availability windows.** Model, migration and owner pages to add, edit and delete windows.
  *Done when:* the owner can publish next week's availability.
- [ ] **CH-022 Booking model and exclusion constraint.** `tstzrange` column, the `EXCLUDE USING gist` constraint for confirmed bookings, and tests, including one where two database connections book the same time at once.
  *Done when:* the database rejects the second, overlapping booking.
- [ ] **CH-023 Open-times calculation.** A pure, typed function (using a generator) that returns bookable start times from the windows, existing bookings and the rules. Tested with Hypothesis.
  *Done when:* property tests show it never returns a time that overlaps a booking or falls outside a window.
- [ ] **CH-024 Unit of work.** A context manager that wraps each transaction and turns the constraint error into a `SlotTaken` domain error.
  *Done when:* a booking that loses a race shows "that time was just taken".
- [ ] **CH-025 Public booking flow.** Pick a date, then a time, then fill in name, email, company and message, then see a confirmation page. Times show in the visitor's time zone.
  *Done when:* a recruiter can book end to end in a browser.
- [ ] **CH-026 Email sending.** A typed email interface with SMTP (Mailpit in development) and a fake for tests. Sends a confirmation to the recruiter, with a calendar (`.ics`) attachment, and a notification to the owner.
  *Done when:* both emails appear in Mailpit after a booking.
- [ ] **CH-027 Reschedule and cancel links.** Signed, expiring links in the confirmation email. Rescheduling cancels the old booking and creates the new one in a single transaction.
  *Done when:* tests cover valid, expired and tampered links.
- [ ] **CH-028 Owner bookings page.** Upcoming and past calls, and cancelling a call with an email to the recruiter.
  *Done when:* the owner can cancel a call and the recruiter is told.
- [ ] **CH-029 Abuse protection.** Rate limit on the booking form, a hidden honeypot field, email validation.
  *Done when:* tests show repeated submissions are blocked.
- [ ] **CH-030 Data retention and privacy page.** A CLI command that deletes recruiter details a set number of days after the call, and a short privacy notice.
  *Done when:* the command removes old personal data and keeps anonymous counts.
- [ ] **CH-031 Reminder emails (optional).** An email to both sides the day before the call, sent by a scheduled job.
  *Done when:* the scheduled job sends each reminder only once.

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

## Epic 7: Operations and polish

- [ ] **CH-044 Production email.** A real email provider, with sender records (SPF, DKIM) set up for the domain.
  *Done when:* confirmation emails reach a Gmail inbox, not spam.
- [ ] **CH-045 Logging and error tracking.** Structured logs, plus error tracking (for example Sentry's free tier).
  *Done when:* a deliberate error shows up in the tracker with its request details.
- [ ] **CH-046 Backups.** Scheduled database backups and a tested restore.
  *Done when:* a restore into a fresh database works.
- [ ] **CH-047 Custom domain.** Point a domain at the app, with HTTPS.
  *Done when:* the site loads on the domain with a valid certificate.
- [ ] **CH-048 Final README.** Screenshots, an architecture diagram, a coverage badge, and the real measured numbers.
  *Done when:* someone new can understand and run the project from the README alone.
