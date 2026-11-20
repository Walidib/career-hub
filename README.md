# career-hub

[![CI](https://github.com/Walidib/career-hub/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Walidib/career-hub/actions/workflows/ci.yml)

Personal career hub built with Flask and type hints: recruiters book calls via a public scheduler (PostgreSQL exclusion constraints prevent double bookings), plus a private job application tracker and DVA-C03 spaced-repetition flashcards.

> **Status: work in progress.** Development started in November 2026. The [roadmap](#roadmap) shows what is done and what is next.

## What it does

The app has one owner (me) and two kinds of visitor.

**Public pages, no sign-in needed**

- **CV and portfolio:** my experience, skills and projects.
- **Book a call:** recruiters pick a time inside my published availability, enter their name and email, and get a confirmation email with a private link to reschedule or cancel.

**Private pages, owner sign-in only**

- **Availability and bookings:** publish availability windows and see upcoming calls.
- **Job application tracker:** a board of applications (applied → interview → offer → closed) with notes, follow-up reminders, a stats page and CSV export.
- **DVA-C03 flashcards:** AWS Certified Developer exam questions scheduled with the SM-2 spaced-repetition algorithm, so each day shows only the cards that are due.

## Design decisions

### Double bookings are blocked by the database

I publish availability *windows* (for example, Tuesday 10:00–16:00), and recruiters choose a start time and length inside them. Two recruiters can submit overlapping times at the same moment, so a check in Python alone is not enough. Each booking stores its time as a `tstzrange`, and a PostgreSQL exclusion constraint rejects any confirmed booking that overlaps another:

```sql
ALTER TABLE booking
  ADD CONSTRAINT booking_no_overlap
  EXCLUDE USING gist (during WITH &&)
  WHERE (status = 'confirmed');
```

The booking runs inside a transaction context manager. If the constraint fires, the transaction rolls back and the recruiter sees "that time was just taken" instead of an error page.

### Sign-in is small, typed code instead of Flask-Login

Flask-Login and Flask-WTF ship no type hints, so `mypy --strict` couldn't check code that uses them. Sign-in is instead about 60 lines in `accounts/auth.py`, using Flask's signed session cookie, and forms use WTForms (which has type stubs) with its session-based CSRF tokens.

- Signing in clears the old session first, so a planted session can't be reused (session fixation).
- The session stores a fingerprint of the password hash: changing the password signs out every other session.
- A wrong email takes as long to reject as a wrong password, and both show the same message, so the form doesn't reveal which addresses have accounts.
- Signing out is a POST with a CSRF token, and `next` redirects only accept paths on this site.

### Security baseline

- **Headers on every response** (`security.py`): a strict Content Security Policy (this site only, no inline scripts, no framing), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, and HSTS in production.
- **Session cookie:** HttpOnly and SameSite=Lax everywhere. In production it is also Secure and named `__Host-session`, which browsers only accept over HTTPS, for the whole site, without a Domain.
- **Session expiry:** a session ends after 2 hours without activity, and 12 hours after signing in, whichever comes first.
- **Sign-in rate limit:** 5 failed attempts per minute and 20 per hour per IP address (Flask-Limiter). Successful sign-ins and simply viewing the form don't count. Once blocked, even the right password is refused until the limit resets.

### Recruiters do not create accounts

Nobody signs up to book a 20-minute call. A booking needs only a name and email, and the confirmation email carries a signed, single-purpose link for rescheduling or cancelling. Only the owner has a login.

### Time zones

All times are stored in UTC. Each page shows times in the visitor's time zone, and confirmation emails include both the recruiter's local time and mine.

### Python idioms where they earn their place

- **Decorator:** `@owner_required` protects the private pages.
- **Context manager:** a unit of work wraps each database transaction and turns constraint errors into domain errors.
- **Generator:** the CSV export streams rows instead of building the whole file in memory.
- **Pure, typed functions:** the SM-2 scheduler has no database or Flask dependencies, so it is tested with property-based tests (Hypothesis).

### Accessibility

The site is built to WCAG 2.2 AA, and the tests check it: every colour pair in the stylesheet is checked for contrast in light and dark mode, and every page is parsed for headings, labels, link names, alt text and unique ids. Design decisions, tokens and the manual checks are in [docs/design.md](docs/design.md).

### Personal data

Recruiter contact details are deleted 30 minutes after the call ends, and straight away when a call is cancelled; only the call's time, length and method are kept. Server logs leave out IP addresses. The repository contains only made-up seed data; real CV content, tracker entries and bookings never go into Git.

## Tech stack

| Area | Tools |
| --- | --- |
| Language | Python 3.14, type hints throughout, `mypy --strict` |
| Web | Flask (app factory, blueprints), Jinja2 templates, WTForms, HTMX |
| Data | PostgreSQL, SQLAlchemy 2.0 typed models (`Mapped[...]`), Alembic migrations |
| Auth and security | Session-based sign-in (typed, no Flask-Login), WTForms CSRF tokens, argon2id, Flask-Limiter on public forms |
| Email | Mailpit in development |
| Tooling | uv, ruff, pre-commit |
| Testing | pytest against a real PostgreSQL database, Hypothesis, coverage |
| Delivery | Docker, Docker Compose, GitHub Actions |

## Getting started

You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Walidib/career-hub.git
cd career-hub
cp .env.example .env
docker compose up --watch
```

`--watch` rebuilds the app image and restarts it whenever `uv.lock`, `pyproject.toml` or the `Dockerfile` changes, so new dependencies are installed without restarting the stack by hand. Code changes in `src/` reload the app without a rebuild. Plain `docker compose up` works too, and rebuilds the image each time it starts.

| Service | Address | Notes |
| --- | --- | --- |
| App | <http://localhost:8000> | Reloads when files in `src/` change |
| Mailpit | <http://localhost:8025> | Inbox for emails sent in development |
| Retention job | (no address) | Removes bookers' details every 15 minutes (`flask bookings remove-personal-data --repeat`) |
| PostgreSQL | `localhost:5433` | Published on 5433 so it doesn't clash with a PostgreSQL installed on the Mac |

To run the app outside Docker (the Compose database stays available on port 5433):

```bash
uv sync
uv run flask db upgrade
uv run flask run --debug
```

`.flaskenv` tells the `flask` command which app to load, and your `.env` is read automatically.

### Owner account

The private pages are for the site owner only, and there is exactly one account. Create it once; the password is typed at a hidden prompt and stored only as an argon2id hash:

```bash
uv run flask create-owner
```

To change the password later:

```bash
uv run flask set-owner-password
```

Passwords must be 12 to 256 characters and different from the email address.

### Removing bookers' details

Bookers' details are removed 30 minutes after their call's scheduled end, and straight away when a call is cancelled ([docs/booking.md](docs/booking.md), section 9). The `retention` service in both compose files runs this every 15 minutes. To run it once by hand:

```bash
uv run flask bookings remove-personal-data
```

On a host with a scheduler, run that command every 15 minutes instead of the `--repeat` service.

Sign in at <http://localhost:8000/sign-in>. The private pages live under `/owner/`.

### Database migrations

Migrations use Alembic and live in `src/career_hub/migrations/`, so they ship inside the production image. The `flask db` commands wrap Alembic with the app's own settings:

| Command | What it does |
| --- | --- |
| `flask db upgrade` | Apply all pending migrations |
| `flask db downgrade` | Undo the last migration |
| `flask db revision -m "add booking table" --autogenerate` | Create a migration by comparing the models with the database |
| `flask db current` / `flask db history` | Show where the database is, and all migrations |
| `flask db upgrade --sql` | Print the SQL instead of running it |

New migration files are linted and formatted with ruff as they are generated.

### Docker images

The `Dockerfile` has three stages:

- `builder` installs the locked dependencies and the app into a virtual environment.
- `dev` adds the dev tools and runs Flask with auto-reload. Docker Compose uses this stage.
- `runtime` is the production image: the virtual environment only, a non-root user, gunicorn (settings in `src/career_hub/gunicorn_conf.py`) and a health check.

```bash
docker build --target runtime -t career-hub .
```

### Running the production image locally

`compose.prod.yml` runs the production image as it will run when deployed: `APP_ENV=production`, gunicorn with two workers, PostgreSQL, Redis for rate-limit counters, the data-retention job, and migrations as a separate step that must succeed before the app starts.

```bash
PROD_SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))") docker compose -f compose.prod.yml up --build
```

Then open <http://localhost:8080>. Stop it with `docker compose -f compose.prod.yml down`.

## Content

The CV and portfolio are files in `src/career_hub/content/`, so they ship inside the production image:

- `cv.yaml`: profile, experience, skills, certifications, education and links.
- `projects/<slug>.md`: one file per project. YAML front matter (title, summary, status, tech, links, order) between two `---` lines, then the write-up in Markdown. The file name becomes the page's URL.

Pydantic models in `content.py` validate every file when the app starts. A missing field, a misspelled key or a badly formatted date stops the app with a message naming the file and field:

```text
career_hub.content.ContentError: cv.yaml is invalid:
  - profile.headline: Field required
  - profile.headlne: Extra inputs are not permitted
```

The CV is shown at `/cv`, with empty sections hidden and a print stylesheet, so the page also prints as a clean paper CV. Projects are listed at `/projects`, and each file in `projects/` gets its own page at `/projects/<slug>`: adding a project needs no code change.

Every public page has its own title and description, a canonical link and Open Graph tags, so links shared on LinkedIn, Slack or X show a proper preview with a 1200×630 image (`static/img/og-default.png`). Sign-in, the owner's pages and error pages carry `noindex`, so search engines leave them out.

Unknown keys are always rejected, which also keeps private fields such as a phone number off the public site. Raw HTML in Markdown is not rendered. Set `CONTENT_DIR` to load content from another folder.

## Configuration

Settings are read from environment variables into a typed `Settings` object (`src/career_hub/config.py`). The app refuses to start if they are invalid.

| Variable | Values | Notes |
| --- | --- | --- |
| `APP_ENV` | `development` (default), `testing`, `production` | Picks debug, testing and cookie behaviour |
| `SECRET_KEY` | At least 32 characters | Required in production. In development and testing a random key is generated at start-up |
| `RATELIMIT_STORAGE_URI` | `memory://` (default), `redis://host:6379` | Where rate-limit counters are kept. Memory is per process; production with several workers needs shared storage such as Redis |
| `TRUSTED_PROXIES` | `0` (default), `1` … | How many proxies in front of the app add `X-Forwarded-*` headers. Set to `1` behind a hosting platform's proxy, so rate limits see visitors' real IP addresses and HTTPS is detected |
| `PORT`, `WEB_CONCURRENCY` | Port (default `8000`), worker count (default `2`) | Read by gunicorn; hosting platforms usually set them |
| `OWNER_PHONE` | A phone number | Offers phone calls on the booking page. Sent only in the confirmation email, never shown on a page |
| `INVITE_EMAIL` | An email address | Offers Google Meet and Teams; the recruiter sends the invite to this address. Sent only in the confirmation email |
| `MAIL_SERVER`, `MAIL_PORT` | Default `localhost`, `1025` (Mailpit) | The SMTP server for booking emails. Required in production |
| `MAIL_FROM` | `Name <address>` | The sender of booking emails. Required in production |
| `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD` | `true` / a login | For an email provider: STARTTLS and a login |
| `SITE_URL` | `https://your-domain` | The public address, used for canonical links and link previews. Locally the request's address is used; set it in production |
| `CONTENT_DIR` | A folder path | Optional. Loads `cv.yaml` and `projects/` from there instead of the package |
| `DATABASE_URL` | PostgreSQL URL | Required in production. `postgres://` URLs are accepted. Locally it is built from the `POSTGRES_*` values in `.env` and points at the Compose database |

Health checks:

- `/healthz` (liveness) returns `{"status": "ok"}` while the web process runs. It doesn't touch the database, so a database outage can't make the host restart a healthy app in a loop.
- `/readyz` (readiness) also runs `SELECT 1`, returning 503 when the database is unreachable.

In production, static files are cached by browsers for a year. Every static URL carries `?v=<hash of the file>`, so a changed file gets a new URL and is fetched again.

## Project layout

```text
src/career_hub/
├── app.py            # create_app(): wires settings, database, blueprints and error pages
├── accounts/         # owner account: User model, passwords, sign-in, @owner_required
├── booking/          # booking rules, availability (weekly hours, blocked dates); see docs/booking.md
├── owner.py          # private pages under /owner/
├── forms.py          # SecureForm: WTForms with CSRF tokens
├── security.py       # security headers and the rate limiter
├── serving.py        # proxy headers and cache-busting static URLs
├── gunicorn_conf.py  # production web server settings
├── content.py        # loads and validates the CV and projects (Pydantic)
├── content/          # cv.yaml and projects/*.md
├── config.py         # typed Settings from environment variables
├── db.py             # SQLAlchemy Base, engine and one session per request
├── cli.py            # flask db ... commands (Alembic)
├── pages.py          # public pages and shared template values (navigation)
├── errors.py         # custom 404 and 500 pages
├── health.py         # /healthz
├── migrations/       # Alembic migrations, shipped in the production image
├── templates/        # Jinja templates: base layout, flash messages, pages, errors
└── static/css/       # main.css, with light and dark themes
```

## Tests and code quality

Tests run against a real PostgreSQL database, not SQLite, so they exercise the same constraints and SQL as production. Start the Compose database first:

```bash
docker compose up -d db
```

- The test run creates `<POSTGRES_DB>_test` on that server, recreates it, and applies every migration once per run. Set `TEST_DATABASE_URL` to use a different server, as CI does.
- Each test runs inside a transaction that is rolled back afterwards, so tests never see each other's data, even when the code under test commits.
- The migration tests check that every migration upgrades and downgrades cleanly, and that the models match the migrations.

```bash
uv run pytest --cov
uv run mypy
uv run ruff check .
uv run ruff format --check .
```

Pre-commit runs ruff, mypy, gitleaks (secret scanning) and basic file checks before every commit. Install the Git hook once after cloning:

```bash
uv run pre-commit install
```

To run every hook on the whole repository:

```bash
uv run pre-commit run --all-files
```

GitHub Actions (`.github/workflows/ci.yml`) runs on pushes to `main` and `develop` and on pull requests into them (not on feature branch pushes), in three parallel jobs:

- **Lint, types and secrets:** the same pre-commit hooks as a local commit (file checks, gitleaks, ruff, `mypy --strict`).
- **Tests:** the pytest suite against a PostgreSQL 18 service container. The run fails below 90% coverage, and the coverage table appears in the run summary.
- **Docker image builds:** builds the production image, starts it and checks `/healthz`.

## Roadmap

- [ ] App skeleton: app factory, blueprints, owner sign-in, Docker Compose with PostgreSQL, CI
- [x] CV and portfolio pages
- [ ] Booking: availability windows, exclusion constraint, time zones, confirmation emails, reschedule and cancel links
- [ ] Job application tracker: board, notes, reminders, stats, CSV export
- [ ] DVA-C03 flashcards with SM-2 scheduling
- [ ] Deployment to a public host

## License

The code is released under the [MIT License](LICENSE).

CV and portfolio content (text and images in `src/career_hub/content/`) is © Walid Ibrahim, all rights reserved, and is not covered by the MIT License.
