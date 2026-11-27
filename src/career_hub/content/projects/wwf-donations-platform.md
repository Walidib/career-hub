---
title: WWF donations platform
summary: A Drupal Commerce platform built on Symfony that takes donations for a global charity through Stripe and direct debit. Technical lead for three developers; 5% conversion uplift, proved by A/B testing.
employer: Catch Digital (now GAIN Ltd)
status: complete
tech: [PHP 8, Symfony, Drupal Commerce, React, REST APIs, Stripe, PayPal, Direct debit, Sentry]
featured: true
order: 3
---

Client work at Catch Digital (now GAIN Ltd), since February 2022. The code is
private, so this page describes the work rather than linking to it.

## My role

**Technical lead** for a Drupal Commerce platform built on Symfony, leading
three developers and shipping biweekly releases in Agile delivery.

## Results

- **5% uplift in donation conversion.** Analytics showed most donors were on
  mobile and gave a single item, so I built a standalone in-page React
  checkout that removed the basket for single-item gifts, and proved the gain
  through A/B testing.
- **One donation journey instead of many.** I designed the API architecture
  behind a multi-step React checkout (REST contracts, data flow, error
  handling, authentication and session access checks for anonymous users) and
  unified every donation journey into one consistent, easier-to-extend
  experience.

## Back-end design

- **Payments behind one interface.** Stripe (including PayPal, Google Pay and
  Apple Pay) and a direct debit flow, all behind a common gateway interface.
- **A CRM pipeline that recovers from failure.** Event subscribers create a JSON
  transaction when checkout completes (Symfony Serializer and name converters).
  Scheduled senders deliver them with explicit transaction states, a failure
  report and manual resend, and a unique external reference so resent records
  are recognised.
- **Decoupled with Symfony components.** REST endpoints on HttpFoundation and
  routing, services wired through the dependency injection container, custom
  validator constraints, and event subscribers that keep checkout, payments
  and CRM independent.
- **Reliable releases.** Sentry, structured logging and proactive monitoring,
  plus regression and deployment-validation checks in CI/CD.
