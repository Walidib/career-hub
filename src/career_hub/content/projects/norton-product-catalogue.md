---
title: Norton Abrasives product catalogue
summary: A queue-driven product import for a Symfony-based product information platform, integrated with Aprimo and Asset Bank through a rate-limited queue worker.
employer: Catch Digital (now GAIN Ltd)
status: complete
tech: [PHP, Symfony, Drupal, MySQL, Queues, Docker, WireMock, Aprimo, Asset Bank]
order: 5
---

Client work at Catch Digital (now GAIN Ltd). The code is private, so this page
describes the work rather than linking to it.

## A queue-driven import

I **replaced the existing product import with a queue-driven migration
architecture**. The import is split into small, independently processed
operations run by scheduled jobs, so it is more resilient, stays in sync
automatically, can be repeated, and carries less performance risk on MySQL.

## Data that stays consistent

I **redesigned the relationships between product parts, product designs,
classifications and category taxonomies**, so related entities import in the
correct order and the data stays consistent. The migration code was
refactored to separate queuing, import processing, entity relationships and
event handling.

## Integrations

- **Extended a third-party PIM queue manager through Symfony service
  decoration**, without modifying the module, so upgrades stay safe.
- **Added a WireMock container** with mock APIs to the Docker environment, so
  developers could build against the integrations and catch errors early.
- **Integrated the platform with Aprimo and Asset Bank**, importing product and
  asset data through a rate-limited queue worker (10 requests per second to
  Aprimo).
