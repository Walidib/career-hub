# Deployment (Render, free plan)

The site runs on [Render](https://render.com), set up from `render.yaml` in the
repository root (a Render "Blueprint"). This note covers the first deployment,
the checks after it, and the free plan's limits.

## What runs where

| Piece | Where | Notes |
| --- | --- | --- |
| Web app | Render web service, free plan, Frankfurt | The production Docker image; runs `flask db upgrade`, then gunicorn with two workers |
| Database | Render Postgres 18, free plan | Expires 30 days after it's created (see [Limits](#free-plan-limits)) |
| Rate-limit counters | Render Key Value (Redis-compatible), free plan | Private network only; counters reset when it restarts |
| Email | [Brevo](https://www.brevo.com) SMTP relay, free plan (300 emails a day) | Port 2525: Render's free services can't use ports 25, 465 or 587 |
| Data-retention job | [cron-job.org](https://cron-job.org), free | Calls `POST /tasks/remove-personal-data` every 10 minutes |

Free Render services have no cron jobs or background workers, so the
retention job (docs/booking.md, section 9) runs inside the web app, started by
an outside scheduler over HTTP with a secret token (`career_hub/tasks.py`).
Calling every 10 minutes also keeps the web service awake: a free service
otherwise sleeps after 15 minutes without visits, and the next visitor waits
about a minute for it to start.

## First deployment

Render deploys the `main` branch, so `develop` is merged into `main` first.

### 1. Email (Brevo)

1. Create a free Brevo account.
2. **Senders, domains & dedicated IPs → Senders → Add a sender**: the name
   and address booking emails come from. Brevo emails a link to confirm the
   address.
3. **SMTP & API → SMTP**: note the **login** (it looks like
   `…@smtp-brevo.com`) and create an **SMTP key**. The key is the password.

Without a domain of my own, emails are sent from a personal address, which
fails the receiving server's sender checks (DMARC), so they may land in spam,
or Brevo may rewrite the sender. CH-044 fixes this with a domain and its SPF
and DKIM records.

### 2. Render

1. **New → Blueprint**, connect GitHub, and pick the `career-hub` repository
   (it's private, so Render needs access to it).
2. Render reads `render.yaml` and lists the web service, the database and the
   Key Value instance. It asks for the values marked `sync: false`:

   | Variable | Value |
   | --- | --- |
   | `MAIL_USERNAME` | The Brevo SMTP login |
   | `MAIL_PASSWORD` | The Brevo SMTP key |
   | `MAIL_FROM` | `Walid Ibrahim <the confirmed sender address>` |
   | `OWNER_PHONE` | The phone number for phone calls (emailed, never shown on a page), or empty |
   | `INVITE_EMAIL` | The address that receives Google Meet and Teams invites, or empty |

3. **Apply**. The first build takes a few minutes. The deploy log ends with
   gunicorn's "Booting worker" lines, and the service turns **Live**.

The site's address is shown at the top of the service's page, for example
`https://walid-ibrahim.onrender.com` (Render adds a suffix if the name is taken).

### 3. The owner account

Free services have no shell, so the owner account is created from the Mac,
connecting to the database over the internet:

1. On the database's page in Render, copy the **External Database URL**.
2. In the project folder:

   ```bash
   DATABASE_URL='<External Database URL>' uv run flask create-owner
   ```

   It asks for the email and the password (hidden). The URL is set for this
   one command only, so it isn't saved anywhere.

### 4. The retention job (cron-job.org)

1. On the web service's **Environment** page in Render, reveal and copy
   `TASKS_TOKEN`.
2. Create a free cron-job.org account and a new cron job:
   - **URL:** `https://<site address>/tasks/remove-personal-data`
   - **Schedule:** every 10 minutes
   - **Advanced → Request method:** `POST`
   - **Advanced → Headers:** `Authorization` = `Bearer <TASKS_TOKEN>`
   - **Notifications:** on failure
3. **Test run**: the response is `200` with `{"removed": 0}`. A `401` means
   the token is wrong; a `404` means `TASKS_TOKEN` isn't set.

The same call by hand, from the Mac:

```bash
curl -X POST -H "Authorization: Bearer $TASKS_TOKEN" https://<site address>/tasks/remove-personal-data
```

## Checks after deploying

1. `https://<site address>/healthz` and `/readyz` return `{"status": "ok", …}`.
2. Home, CV, projects and a project page load, in light and dark mode.
3. Book a call end to end with a personal email address: the confirmation
   (with its calendar file) and the owner's notification both arrive. The
   links in them use the site's address, not `localhost`.
4. The manage link in the confirmation opens the booking; cancel it, and both
   cancellation emails arrive.
5. Sign in at `/sign-in`, and see the cancelled call under **Bookings**.
6. The response headers include `Strict-Transport-Security`, and the session
   cookie is called `__Host-session`.
7. Rate limits count each real visitor. `GET /tasks/client-ip` (with the
   token) shows the address the rate limiter counts. Send it a made-up
   `X-Forwarded-For`:

   ```bash
   curl -H "Authorization: Bearer $TASKS_TOKEN" -H "X-Forwarded-For: 198.51.100.66" https://<site address>/tasks/client-ip
   ```

   `client_ip` must be your own public address (compare with a "what's my
   IP" site), and `forwarded_for` shows the whole chain. If `client_ip` is
   `198.51.100.66`, the made-up address is trusted: `TRUSTED_PROXIES` is too
   high. If it's a Cloudflare address (104.x, 172.64–71.x and others), every
   visitor shares one limit: it's too low. On Render it's 3. Reading
   `forwarded_for` from the right: Render's internal proxy (10.x), Cloudflare,
   then the visitor, with anything the visitor made up further left.

## Free plan limits

- **The database expires 30 days after it's created**, and is deleted 14
  days after that unless it's upgraded. Before day 30, upgrade it to a paid
  plan (Basic, about $6 a month) from its page in Render; the data is kept.
- **No database backups** on the free plan. CH-046 adds backups.
- **750 free hours a month** for web services: one service running all
  month (about 744 hours) fits, as long as it's the only free web service.
- **Key Value keeps nothing across restarts**, so rate-limit counts start
  again after a restart. Nothing else is stored there.
- **Builds and restarts take a minute or two**, during which the old version
  keeps serving.

## Updating the site

Until CH-019 automates it: merge into `main`, then **Manual Deploy → Deploy
latest commit** on the web service. New migrations run automatically when the
new version starts. Logs are under the service's **Logs** tab.
