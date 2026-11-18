---
title: Career hub
summary: This site. Recruiters book calls through a public scheduler, and I track job applications and study for AWS on private pages.
status: in progress
tech: [Python 3.14, Flask, SQLAlchemy 2.1, PostgreSQL, Docker, pytest, GitHub Actions]
repository: https://github.com/Walidib/career-hub
featured: true
order: 1
---

A Flask application written with type hints throughout and checked with
`mypy --strict`.

## What it does

- **Public pages:** my CV, this portfolio, and a page where recruiters book a
  call in my published availability.
- **Private pages:** a job application tracker and spaced-repetition
  flashcards for the AWS Certified Developer exam.

## Design decisions

- **Double bookings are blocked by the database.** Each booking stores its time
  as a range, and a PostgreSQL exclusion constraint rejects overlaps, even when
  two people submit at the same moment.
- **Sign-in is small, typed code.** About 60 lines on top of Flask's signed
  session, with CSRF tokens, rate limiting and session expiry.
- **Content is validated at start-up.** This page comes from a Markdown file
  checked by Pydantic models, so a mistake stops the app instead of breaking
  a page.

## Quality

Tests run against a real PostgreSQL database, each inside a transaction that
is rolled back afterwards. GitHub Actions runs the tests, linting, type checks
and secret scanning, and builds the production Docker image.
