# career-hub

[![CI](https://github.com/Walidib/career-hub/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Walidib/career-hub/actions/workflows/ci.yml)
![Coverage 98.7%](https://img.shields.io/badge/coverage-98.7%25-brightgreen)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)
![mypy --strict](https://img.shields.io/badge/mypy-strict-blue)
![WCAG 2.2 AA](https://img.shields.io/badge/WCAG-2.2%20AA-blue)
[![MIT License](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

My CV, portfolio and a call-booking system for recruiters, built with Flask, typed throughout and tested against a real PostgreSQL database. Recruiters book calls through a public scheduler; PostgreSQL itself makes double bookings impossible, even when two people submit at the same moment.

**Live site:** <https://walid-ibrahim.onrender.com>

![The home page: "Software engineering for platforms people depend on.", with key facts and featured projects](docs/screenshots/home.png)

<details>
<summary>More screenshots: CV, projects, booking, dark mode</summary>

![The CV page, with the professional profile and skills](docs/screenshots/cv.png)

![The projects page: four project cards, each marked as employment or a personal project](docs/screenshots/projects.png)

![The booking page: call lengths, a month calendar with free days outlined, and the chosen day's start times](docs/screenshots/booking.png)

![The home page in dark mode](docs/screenshots/home-dark.png)

</details>

## At a glance

Measured on 23 November 2026.

| | |
| --- | --- |
| Tests | **562**, against a real PostgreSQL 18 database, in about 17 seconds |
| Coverage | **98.7%** (lines and branches); CI fails below 90% |
| Type checking | `mypy --strict`: no errors in 81 files (app and tests) |
| Accessibility | **WCAG 2.2 AA**; 69 automated checks (contrast of every colour pair in both themes, and the structure of every page) |
| Page weight | about 10–12 KB gzipped per page, in 2 requests (3 on booking pages); no third-party requests, fonts or trackers |
| Code | about 3,900 lines of Python in the app and 4,600 in the tests (not counting blank lines or migrations) |

## What it does

**Public pages, no sign-in**

- **CV and portfolio:** the CV, and a page per project, generated from YAML and Markdown files.
- **Book a call:** recruiters and hiring managers choose a length (15 minutes to 1½ hours), a day on a month calendar and a start time inside my published hours, then choose phone, Google Meet or Teams. They get a confirmation email with a calendar file and a signed link to reschedule or cancel.

**Private pages, owner sign-in only**

- **Availability:** weekly hours and blocked dates.
- **Bookings:** upcoming and past calls; cancelling a call with a reason that is emailed to the booker.

The full booking rules are in [docs/booking.md](docs/booking.md).

## Architecture

```mermaid
flowchart LR
    visitor["Visitor's browser"] -->|HTTPS| gunicorn
    subgraph app["Flask app"]
        gunicorn["gunicorn"] --> blueprints
        blueprints["Blueprints<br/>pages · booking · manage<br/>owner · availability · bookings · auth"]
        blueprints --> content["content.py<br/>CV and projects,<br/>validated by Pydantic"]
        blueprints --> service["booking/service.py<br/>rules, locks,<br/>unit of work"]
        service --> opentimes["open_times.py<br/>pure function"]
        blueprints --> emails["emails.py<br/>Mailer protocol"]
    end
    content --> files[("cv.yaml<br/>projects/*.md")]
    service --> postgres[("PostgreSQL<br/>exclusion constraint<br/>advisory locks")]
    blueprints --> redis[("Redis<br/>rate-limit counters")]
    emails -->|SMTP| smtp["Email provider<br/>(Mailpit locally)"]
    retention["Retention job<br/>(scheduler calls /tasks/…)"] --> blueprints
```

How a booking is protected from double booking:

```mermaid
sequenceDiagram
    participant B as Booker
    participant V as Booking view
    participant S as Booking service
    participant P as PostgreSQL
    B->>V: Submit details (CSRF token, honeypot, rate limit)
    V->>S: create_booking()
    S->>P: Lock the London date and the email (advisory locks)
    S->>P: Count calls that day and the email's upcoming calls
    S->>P: INSERT the booking
    alt The time overlaps a confirmed call
        P-->>S: Exclusion constraint violation
        S-->>V: SlotTakenError
        V-->>B: "That time was just taken. Please choose another."
    else The time is free
        P-->>S: Saved, committed
        S-->>V: The booking
        V-->>B: Confirmation page, then emails with a calendar file
    end
```

- **Hosting:** Render (Docker web service, Postgres 18 and Key Value, free plan, Frankfurt), Brevo for email, and cron-job.org starting the retention job. Set up from [`render.yaml`](render.yaml); see [docs/deploy.md](docs/deploy.md).

## Design decisions

### Double bookings are blocked by the database

Two people can submit overlapping times at the same moment, so a check in Python alone isn't enough. Each booking stores the time it blocks as a `tstzrange` (the call plus a 15-minute gap), and an exclusion constraint rejects any confirmed booking that overlaps another:

```sql
ALTER TABLE booking
  ADD CONSTRAINT ex_booking_no_overlap
  EXCLUDE USING gist (blocked WITH &&)
  WHERE (status = 'confirmed');
```

The limits a constraint can't express (at most 5 calls a day, 3 upcoming calls per email) are counted inside a transaction that first takes PostgreSQL advisory locks on the date and the email, so simultaneous bookings take turns. A unit-of-work context manager commits or rolls back, and turns the constraint violation into a clear "that time was just taken" message.

### Open times come from a pure function

`open_start_times()` takes the weekly hours, the taken times, the calls per day, the length and "now" as arguments, and touches no database or clock. That makes it easy to test exhaustively: Hypothesis generates hundreds of random weeks around both British Summer Time changes, and checks every offered time against every rule and against a brute-force check of each quarter hour.

### Bookers don't create accounts

Nobody signs up to book a 20-minute call. A booking needs a name, email and company; the confirmation email carries a signed link (itsdangerous, with its own salt) to reschedule up to 15 minutes before the call, at most twice, or to cancel. Only the owner has a login.

### Sign-in is small, typed code instead of Flask-Login

Flask-Login and Flask-WTF ship no type hints, so `mypy --strict` couldn't check code that uses them. Sign-in is about 60 lines in `accounts/auth.py`, on Flask's signed session cookie, and forms use WTForms (which has type stubs) with session-based CSRF tokens.

- Signing in clears the old session first, so a planted session can't be reused (session fixation).
- The session stores a fingerprint of the password hash: changing the password signs out every other session.
- A wrong email takes as long to reject as a wrong password, with the same message, so the form doesn't reveal which addresses have accounts.

### Security baseline

- **Headers on every response:** a strict Content Security Policy (this site only, no inline scripts, no framing), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, and HSTS in production.
- **Cookies:** HttpOnly and SameSite=Lax; in production also Secure and named `__Host-session`.
- **Rate limits** (Flask-Limiter, Redis in production): 5 failed sign-ins a minute; 20 booking submissions an hour and 4 bookings a day per IP address.
- **Booking form:** a hidden honeypot field, email validation, and the phone number and invite address sent only by email, never shown on a page.

### Time zones

All times are stored in UTC and the rules work in London time (Europe/London), so they follow British Summer Time. Pages and emails show London time; a small script relabels times in the visitor's own time zone when it differs. Without JavaScript, the booking flow still works.

### Python idioms where they earn their place

- **Decorator:** `@owner_required` protects the private pages.
- **Context manager:** `unit_of_work()` wraps each booking transaction.
- **Generator:** `open_start_times()` yields start times one at a time.
- **Protocol:** code that sends email depends on a `Mailer` interface; tests swap in an in-memory mailer.
- **Frozen dataclasses and `StrEnum`s** for settings and booking states.

### Accessibility

Built to WCAG 2.2 AA, and the tests check it: every colour pair in the stylesheet is checked for contrast in light and dark mode, and every page is parsed for one `<h1>`, heading order, labels, link names, alt text and unique ids. Pages work by keyboard and at 320px wide. Design decisions, colour tokens and the manual checklist are in [docs/design.md](docs/design.md).

### Personal data

Bookers' details are deleted 30 minutes after the call ends (leaving room for overruns), and straight away when a call is cancelled; only the call's time, length and method are kept. A privacy notice on the booking form says so. Server logs leave out IP addresses. The repository holds no real bookings.

## Tech stack

| Area | Tools |
| --- | --- |
| Language | Python 3.14, type hints throughout, `mypy --strict` |
| Web | Flask (app factory, blueprints), Jinja2, WTForms, gunicorn |
| Data | PostgreSQL 18, SQLAlchemy 2.1 typed models, Alembic, Redis |
| Content | Pydantic (validation), PyYAML, markdown-it-py |
| Security | argon2id, CSRF tokens, Flask-Limiter, itsdangerous signed links |
| Email | SMTP with iCalendar attachments; Mailpit in development |
| Testing | pytest, Hypothesis, coverage |
| Tooling | uv, ruff, pre-commit, gitleaks |
| Delivery | Docker (multi-stage), Docker Compose, GitHub Actions |

## Getting started

You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Walidib/career-hub.git
cd career-hub
cp .env.example .env
docker compose up --watch
```

`--watch` rebuilds the app image when `uv.lock`, `pyproject.toml` or the `Dockerfile` changes; code changes in `src/` reload the app without a rebuild.

| Service | Address | Notes |
| --- | --- | --- |
| App | <http://localhost:8000> | Reloads when files in `src/` change |
| Mailpit | <http://localhost:8025> | Inbox for every email the app sends |
| PostgreSQL | `localhost:5433` | Published on 5433 so it doesn't clash with a local PostgreSQL |
| Retention job | (none) | Removes bookers' details every 15 minutes |

Then create the owner account (the password is typed at a hidden prompt and stored only as an argon2id hash):

```bash
uv run flask create-owner
```

Sign in at <http://localhost:8000/sign-in>; the private pages are under `/owner/`. To offer calls, set `OWNER_PHONE` and/or `INVITE_EMAIL` in `.env` (see [Configuration](#configuration)).

To run the app outside Docker, with the Compose database still on port 5433:

```bash
uv sync
uv run flask db upgrade
uv run flask run --debug
```

### Everyday commands

| Command | What it does |
| --- | --- |
| `uv run flask set-owner-password` | Change the owner's password |
| `uv run flask bookings remove-personal-data` | Run the retention job once (`--repeat` keeps it running) |
| `uv run flask db upgrade` / `downgrade` | Apply or undo migrations |
| `uv run flask db revision -m "…" --autogenerate` | Create a migration from model changes |

### Running the production image locally

`compose.prod.yml` runs the production image as it will run when deployed: `APP_ENV=production`, gunicorn with two workers, PostgreSQL, Redis, the retention job, Mailpit standing in for an email provider, and migrations as a step that must succeed before the app starts.

```bash
PROD_SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))") docker compose -f compose.prod.yml up --build
```

Then open <http://localhost:8080> (emails at <http://localhost:8026>).

## Deployment

The site runs on Render's free plan, described as code in [`render.yaml`](render.yaml) (a Render Blueprint): the web service from the production Docker image, PostgreSQL 18, and a Key Value (Redis-compatible) instance for the rate limiter, all in Frankfurt. [docs/deploy.md](docs/deploy.md) has the first deployment step by step, the checks after it, and the free plan's limits.

- **Migrations** run as the container starts (`deploy/start-web.sh`: `flask db upgrade`, then gunicorn), since free services have no pre-deploy step.
- **Secrets** (`SECRET_KEY`, `TASKS_TOKEN`) are generated by Render; email login, phone and invite address are entered in the dashboard. None are in the repository.
- **Email** goes through Brevo's SMTP relay on port 2525, as Render's free services can't use the usual email ports.
- **The retention job** runs inside the app: cron-job.org calls `POST /tasks/remove-personal-data` every 10 minutes with a bearer token, which also keeps the free service from sleeping. Elsewhere, run `flask bookings remove-personal-data` every 15 minutes, or the `--repeat` process.
- **Health checks:** Render waits for `/healthz` before switching traffic to a new version; `/readyz` also checks the database.
- **Deploys** start by hand from the dashboard until CH-019 automates them.

## Content

The CV and portfolio are files in `src/career_hub/content/`, shipped inside the image:

- `cv.yaml`: profile, home page text, skills, the Python project, experience, education and certifications, and links.
- `projects/<slug>.md`: one file per project: YAML front matter (title, summary, status, tech, employer, links, order) then a Markdown write-up. The file name becomes the URL; adding a project needs no code.

Pydantic models in `content.py` validate every file when the app starts. A missing field, a misspelled key or a bad date stops the app with a message naming the file and field:

```text
career_hub.content.ContentError: cv.yaml is invalid:
  - profile.headline: Field required
  - profile.headlne: Extra inputs are not permitted
```

Unknown keys are rejected, which also keeps private fields such as a phone number off the public site. The CV page prints as a clean paper CV, and every public page has its own title, description, canonical link and Open Graph preview.

## Configuration

Settings are read from environment variables into a typed `Settings` object (`config.py`); the app refuses to start if they are invalid.

| Variable | Values | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` (default), `testing`, `production` | Debug, testing and cookie behaviour |
| `SECRET_KEY` | At least 32 characters | Required in production; generated at start-up otherwise |
| `DATABASE_URL` | PostgreSQL URL | Required in production; locally built from the `POSTGRES_*` values in `.env` |
| `SITE_URL` | `https://your-domain` | Used for canonical links, previews and email links. On Render, `RENDER_EXTERNAL_URL` is used when it isn't set |
| `OWNER_PHONE` | A phone number | Offers phone calls; sent only in the confirmation email |
| `INVITE_EMAIL` | An email address | Offers Google Meet and Teams; the booker sends the invite here |
| `MAIL_SERVER`, `MAIL_PORT` | Default `localhost`, `1025` | SMTP server; required in production |
| `MAIL_FROM` | `Name <address>` | Sender of booking emails; required in production |
| `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD` | `true` / a login | For a real email provider |
| `RATELIMIT_STORAGE_URI` | `memory://` (default), `redis://host:6379` | Shared storage (Redis) when there are several workers |
| `TRUSTED_PROXIES` | `0` (default), `1`, `2`, `3` … | Proxies that add to `X-Forwarded-For`; `3` on Render (Cloudflare, Render's edge, Render's internal proxy) |
| `TASKS_TOKEN` | At least 32 characters | Turns on `POST /tasks/remove-personal-data` for an outside scheduler; unset, it answers 404 |
| `PORT`, `WEB_CONCURRENCY` | Default `8000`, `2` | Read by gunicorn |
| `CONTENT_DIR` | A folder | Optional: load the CV and projects from elsewhere |

## Project layout

```text
src/career_hub/
├── app.py            # create_app(): settings, database, blueprints, error pages
├── config.py         # typed Settings from environment variables
├── db.py             # SQLAlchemy Base, engine, one session per request
├── content.py        # loads and validates the CV and projects (Pydantic)
├── content/          # cv.yaml and projects/*.md
├── pages.py          # home, CV and project pages; navigation
├── accounts/         # owner account: model, argon2id passwords, sign-in, CLI
├── booking/          # booking (see docs/booking.md):
│   ├── rules.py          # the booking rules as constants
│   ├── open_times.py     # pure function: the open start times
│   ├── service.py        # create, cancel, reschedule (locks, unit of work)
│   ├── public_views.py   # /book/ pages
│   ├── manage_views.py   # signed reschedule and cancel links
│   ├── owner_views.py    # availability (owner)
│   ├── bookings_views.py # upcoming and past bookings (owner)
│   ├── emails.py, ics.py # emails and calendar files
│   └── retention.py, cli.py  # removing personal data, and its command
├── mail.py           # Mailer protocol: SMTP, and in-memory for tests
├── forms.py          # SecureForm: WTForms with CSRF tokens
├── security.py       # security headers and the rate limiter
├── serving.py        # proxy headers and cache-busting static URLs
├── tasks.py          # scheduled tasks started over HTTP (retention on Render)
├── gunicorn_conf.py  # production web server settings
├── migrations/       # Alembic migrations, shipped in the image
├── templates/        # Jinja templates
└── static/           # main.css (light and dark), local-times.js
docs/
├── booking.md        # booking rules and data model
├── design.md         # design tokens and accessibility checks
├── deploy.md         # deploying to Render, checks and free-plan limits
└── backlog.md        # every task, CH-001 onwards
```

## Tests and code quality

Tests run against a real PostgreSQL database, not SQLite, so they exercise the same constraints, locks and SQL as production. Start the Compose database first:

```bash
docker compose up -d db
uv run pytest --cov
```

- The run creates `<POSTGRES_DB>_test`, applies every migration once, and runs each test inside a transaction that is rolled back afterwards, so tests never see each other's data.
- Concurrency tests start real simultaneous bookings in separate connections and check that only one wins.
- Migration tests check that every migration upgrades and downgrades cleanly, and that the models match.

```bash
uv run mypy
uv run ruff check .
uv run ruff format --check .
uv run pre-commit run --all-files   # everything a commit runs: ruff, mypy, gitleaks, file checks
```

Install the pre-commit hook once after cloning with `uv run pre-commit install`.

GitHub Actions runs on pushes to `main` and `develop` and on pull requests into them, in three parallel jobs: the pre-commit hooks; the tests against a PostgreSQL 18 service (failing below 90% coverage); and a build of the production image, started and checked at `/healthz`.

## Roadmap

- [x] App skeleton: app factory, owner sign-in, Docker Compose, CI
- [x] CV and portfolio pages
- [x] Booking: availability, exclusion constraint, emails with calendar files, reschedule and cancel links, owner bookings page, abuse protection, data retention
- [x] Design refresh to WCAG 2.2 AA
- [ ] Deployment: host, production email, error tracking, backups, custom domain, continuous deployment
- [ ] Next, in a separate codebase: a live quiz app in Django and FastAPI, deployed serverless on AWS (this site stays in Flask)

## License

The code is released under the [MIT License](LICENSE).

CV and portfolio content (text and images in `src/career_hub/content/`) is © Walid Ibrahim, all rights reserved, and is not covered by the MIT License.
