---
title: Live quiz app
summary: A live pub-quiz web app, built in Django and FastAPI and deployed on AWS. Players join on their phones with a game code and questions run on timers. Built as a real product, with accounts and billing in Stripe test mode.
status: in progress
tech: [Python, Django, FastAPI, PostgreSQL, HTMX, TypeScript, AWS Lambda, API Gateway, DynamoDB, Step Functions, EventBridge, SQS, AWS CDK, Stripe]
featured: true
order: 1
---

My next project, started in November 2026: a live pub quiz that friends play
on their phones. Real-time traffic spikes, timed game steps and payments give
WebSockets, event-driven design and AWS's serverless services a genuine job.
I'll play it weekly with friends. The working name is still open, and the
code and a demo will be linked here once they're public.

## How a game works

- A host signs in, picks a question pack or writes questions, sets the
  number of rounds and seconds per question, and starts a game.
- Players open the link or scan the QR code, type a nickname and join. No
  account is needed to play.

## How it's built

- **Django runs the platform:** host accounts, a question bank with a draft,
  review and published workflow, the quiz builder, game history, plans and
  billing, and the admin.
- **FastAPI serves the live game:** joining, the current game state and
  answers, and later the WebSocket server. It scales separately from Django.
- **The game rules are plain, typed Python** with no framework: a state
  machine for the game, answer checking and scoring, tested with Hypothesis.
- **Ports and adapters:** the event bus, game state store, timers and
  payments sit behind interfaces, so the same rules run in tests, locally on
  Kubernetes with Kafka and Redis, and on AWS with SQS, EventBridge,
  DynamoDB and Step Functions.
- **Serverless on AWS**, defined with the CDK and designed to cost a few
  pounds a month when idle. Each cost decision is written down.
- **Payments in Stripe test mode,** clearly marked as a demo: a free tier and
  a one-off game pass, with signed webhooks handled idempotently through
  EventBridge. No real money is taken.
- **The same standards as this site:** `mypy --strict`, ruff, pre-commit with
  secret scanning, tests against a real PostgreSQL database, and CI on every
  pull request.

## Plan

- **The first version, live on AWS in early January 2027:** individual
  players, timed multiple-choice questions, curated question packs, and
  updates by polling.
- **Then:** WebSockets with a measured load test against polling, teams,
  more question types, and AI-generated questions with Amazon Bedrock and
  Guardrails.
- **Alongside it:** the AWS Certified Developer – Associate exam, at the end
  of January 2027, with much of the hands-on practice done in this app.
