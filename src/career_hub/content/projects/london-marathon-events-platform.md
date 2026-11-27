---
title: London Marathon Events data platform
summary: Three websites consolidated into one multi-site Drupal platform on PostgreSQL, with a participant portal on AWS Cognito single sign-on and a caching layer that cut page load times by 20%.
employer: Catch Digital (now GAIN Ltd)
status: complete
tech: [PHP, Symfony, Drupal, PostgreSQL, AWS Cognito, Python, REST APIs, Azure]
order: 4
---

Client work at Catch Digital (now GAIN Ltd). The code is private, so this page
describes the work rather than linking to it.

## What I delivered

- **One codebase instead of three.** I led technical delivery of a multi-site
  Drupal platform, built on Symfony components, that consolidated three
  websites into one maintainable codebase with shared configuration, running
  on PostgreSQL.
- **A participant portal on single sign-on.** Built on AWS Cognito, covering
  registration, secure authentication and self-service account management,
  with architecture and process-flow documentation.
- **Python scripts to update Cognito users in bulk.**

## Performance

**Page load times cut by 20%** with a resilient caching layer in front of REST
API integrations to an Azure data warehouse. Requests authenticate with an
access token saved in the state and generated again automatically when it
expires. The layer keeps requests within rate limits under heavy traffic while
synchronising participant and event data in near real time.
