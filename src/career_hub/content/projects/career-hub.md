---
title: Career hub
summary: This site, built in the open with Flask. CV and portfolio pages, and call booking that PostgreSQL itself protects from race conditions (double bookings). Feature-complete with a Django rebuild coming next with enhanced and extended features.
status: in progress
tech: [Python 3.14, Flask, SQLAlchemy 2.1, PostgreSQL, Pydantic, Docker, pytest, Hypothesis, GitHub Actions]
repository: https://github.com/Walidib/career-hub
featured: true
order: 1
---

A Flask application written with type hints throughout and checked with
`mypy --strict`, built one small, tested task at a time. It's now
feature-complete: this page lists what it does, and what happens next.

## Built so far

- **CV and portfolio pages** generated from YAML and Markdown files. Pydantic
  models validate them when the app starts, so a typo stops the app with a
  message naming the field, instead of breaking a page.
- **Owner sign-in** as about 60 lines of typed code on Flask's signed session:
  argon2id password hashing, CSRF tokens on every form, session expiry, and a
  rate limit on failed sign-ins. Changing the password signs out every other
  session.
- **Security headers** on every response, including a strict Content Security
  Policy, plus HTTPS-only `__Host-` cookies in production.
- **Call booking** for recruiters and hiring managers. Open times come from a
  pure function checked with Hypothesis property tests. Each booking stores
  its time as a PostgreSQL range, and an exclusion constraint rejects
  overlapping calls, even when two people submit at the same moment. Advisory
  locks keep the daily and per-email limits exact. Bookers get confirmation
  emails with calendar files and a signed link to reschedule or cancel, and
  their details are removed 30 minutes after the call.
- **Accessible design** to WCAG 2.2 AA: every colour pair is checked for
  contrast by the tests, in light and dark mode, and every page works by
  keyboard and at 320px wide.
- **Database migrations** with Alembic, shipped inside the production image.
- **Tests against a real PostgreSQL database**, each inside a transaction that
  is rolled back afterwards. GitHub Actions runs the tests, linting,
  `mypy --strict` and secret scanning, and builds and smoke-tests the
  production Docker image.

## What happens next

- **Launch:** deployment to a public host, with continuous deployment from
  `main`. After that, this site gets polish and maintenance only.
- **A Django rebuild** in a new codebase: the same features, plus sign-in,
  AWS flashcards (spaced-repetition practice for the AWS Certified Developer
  exam), a job application tracker and more, followed by a FastAPI app.
