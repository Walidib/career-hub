# Booking calls: rules and design

This note records the rules for the booking feature (CH-020) and the data model
that enforces them. Later tasks (CH-021 to CH-031) build exactly this; change
the note first if a rule changes.

"Booker" below means the person booking: a recruiter or a hiring manager. The
site and its emails always say "recruiter or hiring manager", never a name.

## 1. Availability

| Rule | Value |
| --- | --- |
| Weekly windows | **Monday to Friday, 10:00–18:00** (Europe/London), every week |
| Blocked dates | Whole days the owner blocks for holidays and busy days |
| Time zone | Windows are defined in **Europe/London** local time, so they follow British Summer Time. Every stored time is **UTC** |
| Calendar sync | Not included. The owner keeps blocked dates up to date by hand (calendar sync is CH-051) |

The weekly windows are stored in the database and seeded with Monday to
Friday, 10:00–18:00, so the owner can change them later without a code change.

A call must fit entirely inside a window: a 90-minute call can start at 16:30
at the latest. The gap after a call (see below) may run past the window's end.

## 2. What can be booked

| Rule | Value |
| --- | --- |
| Call length | **15 to 90 minutes, in 15-minute steps**: 15, 30, 45, 60, 75 or 90. The booker chooses |
| Start times | Every **15 minutes**: :00, :15, :30, :45 |
| Gap between calls | **15 minutes** after every call |
| Minimum notice | **2 hours**: a call must start at least 2 hours after it is booked |
| How far ahead | **4 weeks** (28 days) from today |
| Daily maximum | **5 confirmed calls** per day (London date) |

With a 2-hour notice period, booking late in the evening for the next day
works as expected: at 23:00, a 10:00 call the next morning is 11 hours away
and can be booked.

## 3. The booking

| Rule | Value |
| --- | --- |
| Confirmation | **Automatic.** A booking is confirmed when it is made, and the owner is emailed |
| Booker's details | Name, email, company, role they're hiring for (optional), message (optional, up to 1,000 characters) |
| Bookings per person | At most **3 upcoming confirmed bookings** per email address, so a booker can hold several slots |

### How the call happens

The booker picks one of three methods. For video calls the booker sends the
invite, so they own the meeting, as recruiters usually prefer:

| Method | What happens | Setting |
| --- | --- | --- |
| **Phone** | The booker calls the owner. The owner's number is sent **only in the confirmation email**, never shown on the site | `OWNER_PHONE` |
| **Google Meet** | The confirmation email asks the booker to send a Google Meet invite to the owner's invite address | `INVITE_EMAIL` |
| **Microsoft Teams** | The confirmation email asks the booker to send a Teams invite to the owner's invite address | `INVITE_EMAIL` |

Phone appears on the form only when `OWNER_PHONE` is set; Google Meet and
Teams only when `INVITE_EMAIL` is set. Both are environment variables, not
content files, so neither is committed to Git or shown on a page.

Anyone who books receives the phone number and the invite address. The
protections below keep them from being harvested in bulk.

### Abuse protection

| Protection | Rule |
| --- | --- |
| Submissions per visitor | At most **20 an hour and 50 a day** per IP address, counting every submission of the details form (valid or not). Viewing the form isn't counted |
| Bookings per visitor | At most **4 bookings a day** per IP address, counting only bookings actually made. One visitor can't fill a whole day (5 calls), and a booker's 4th try with the same email still reaches the clearer message below |
| Bookings per email | At most **3 upcoming** (see the table above): "You already have 3 upcoming calls booked with this email address. Cancel or wait for one of them before booking another." |
| Honeypot | A field called `website`, moved off-screen and hidden from screen readers and the keyboard. People leave it empty; bots that fill in every field get "Your booking couldn't be sent. Please try again.", nothing is booked or emailed, and a warning is logged |
| Email | Checked by `email-validator` (no DNS lookup), with spaces trimmed and the address lower-cased, so the same address can't be typed differently to get round the limit |

Over a limit, the visitor gets the 429 "Too many attempts" page with a
`Retry-After` header. The counts live in `RATELIMIT_STORAGE_URI` (Redis in
production, shared by every worker), and the visitor's real IP address comes
from `X-Forwarded-For` only when `TRUSTED_PROXIES` is set.

## 4. Changing and cancelling

| Who | Rule |
| --- | --- |
| Booker cancels | **Any time before the call starts**, from the link in their confirmation email |
| Booker reschedules | Up to **15 minutes before** the call, at most **2 times** per booking. The new time follows every rule above, including the 2-hour notice |
| Owner cancels | Any time until the call ends, from the owner's bookings page, with an optional reason that is emailed to the booker |

The manage link in the email is signed, so it can't be guessed or edited, and
it stops working once the call has started.

### States

| Status | Meaning |
| --- | --- |
| `confirmed` | The call is on. Only confirmed bookings block time |
| `cancelled` | Cancelled, with `cancelled_by` set to `booker` (shown as "recruiter or hiring manager") or `owner` |

"Upcoming" and "past" are not stored: they come from comparing the call's
time with now.

A reschedule changes the existing booking's time and adds one to its
`reschedule_count`; it does not create a second booking.

### The manage page

- The link is `/book/manage/<token>`. The token is the booking id signed with
  `SECRET_KEY` (itsdangerous, with its own salt). A bad or edited token, an
  unknown booking, or one whose personal data is gone gives a 404.
- The page shows the call and, while it's allowed, a "Choose a new time" button
  and a "Cancel this call" button. Once the call has started it only says so.
- Rescheduling uses the same month calendar as booking, then the day's times as
  button-style choices (real radio inputs, hidden from sight) with a
  "Move the call" button, keeping
  the call's length. The call's own time doesn't count as taken, so it can move
  to a time next to (or overlapping) where it is now.
- Cancel and reschedule lock the booking row, so a cancel and a move sent at
  the same moment can't both happen.
- After a move or a cancel, the booker and the owner get an email. The booker's
  calendar file keeps the same UID with a higher `SEQUENCE`, so calendars update
  or remove the existing entry instead of adding a new one.
- Every booked and moved email includes the manage link; the confirmation page
  links to it too.

### The owner's bookings pages

- `/owner/bookings/` (linked from the dashboard) lists **Upcoming** calls (not
  yet ended, so a call in progress is marked "Now") soonest first, then the 50
  most recent **Past** calls. Each row shows the time, length, method, the
  booker's name and company (or "Details removed" once they're gone), and the
  status: "Confirmed", "Cancelled by the recruiter or hiring manager" or
  "Cancelled by you".
- `/owner/bookings/<id>` shows one call with the booker's details and, while the
  call is confirmed and hasn't ended, a Cancel form with an optional reason (up
  to 1,000 characters).
- Cancelling emails the booker ("I'm sorry, but I've had to cancel our call",
  the reason if given, and the calendar file that removes the call) and sends
  the owner a copy for the record. If the email fails, the call stays
  cancelled and the page says to contact the booker directly.

## 5. Blocking double bookings in the database

Each booking stores a **`blocked` time range: from the call's start to its end
plus the 15-minute gap**. A PostgreSQL exclusion constraint rejects any
confirmed booking whose `blocked` range overlaps another's:

```sql
ALTER TABLE booking
  ADD CONSTRAINT booking_no_overlap
  EXCLUDE USING gist (blocked WITH &&)
  WHERE (status = 'confirmed');
```

Ranges are half-open (`[start, end)`), so a booking blocked until 11:15 and the
next one starting at 11:15 don't overlap. Adding the gap after each call only
(not before and after) enforces exactly 15 minutes between calls; padding both
sides would demand 30.

Because the database enforces this, two bookers who submit the same time at
the same moment can't both succeed: the second insert fails, the transaction
rolls back, and the booker sees "that time was just taken".

### Limits the constraint can't express

The daily maximum (5 per day) and the per-email maximum (3 upcoming) count
rows, which an exclusion constraint can't do. The booking transaction takes a
PostgreSQL **advisory lock** for the London date and for the email address
before counting, so two simultaneous bookings can't both see "4 so far" and
both succeed.

### In code

`booking/service.py` puts this together in `create_booking()`, inside
`unit_of_work()` (one transaction: all or nothing):

1. Take the advisory locks: the date first, then the email (always in that
   order, so two bookings can't deadlock).
2. Refuse if the email already has 3 upcoming confirmed calls.
3. Check the time is still open, with the same rules engine as the booking
   page (`open_start_times()`), which also applies the daily maximum.
4. Insert and flush. If the exclusion constraint fires, the booking lost a
   race and `unit_of_work()` turns the error into `SlotTakenError`.

Each refusal is a `BookingError` subclass with a message safe to show the
booker:

| Error | Message |
| --- | --- |
| `SlotTakenError` | That time was just taken. Please choose another. |
| `SlotUnavailableError` | That time is no longer available. Please choose another. |
| `DailyLimitReachedError` | That day is now fully booked. Please choose another day. |
| `TooManyUpcomingError` | You already have 3 upcoming calls booked with this email address … |
| `InvalidBookingDetailsError` | Please enter a valid email address. |

## 6. Working out the open times

`booking/open_times.py` turns the rules in section 2 into a list of start
times for a chosen call length:

- `open_start_times()` is a **pure function** (a generator): it takes the
  windows, the taken ranges, the calls per day, the length and "now" as
  arguments, and touches no database or clock. Each window is walked in
  15-minute steps; a start is offered only if the call fits inside the window,
  starts at least 2 hours from now and less than 4 weeks ahead, its
  `[start, end + 15 minutes)` overlaps no confirmed booking's blocked range,
  and its London date has fewer than 5 calls.
- `find_open_times()` reads the weekly hours, blocked dates and confirmed
  bookings from the database, then calls it.

Property tests (Hypothesis) generate hundreds of random weeks around both
summer-time changes and check that every offered time follows every rule,
and that the results match a brute-force check of every quarter hour.

## 7. The booking pages

`booking/public_views.py`, under `/book/`:

1. `/book/`: choose a length (15 minutes to 1 hour 30 minutes).
2. `/book/?length=30`: choose a day; only days with free times are listed.
3. `/book/?length=30&date=…`: choose a time.
4. `/book/details?length=…&start=…`: choose phone, Google Meet or Teams, and
   enter name, email, company, optional role and message. Submitting calls
   `create_booking()`.
5. `/book/confirmed`: the booking just made, found through the visitor's
   session, so nobody else can see it.

Every step but the last is an ordinary link, so the flow works without
JavaScript and with the Back button. Lengths and times are links styled as
buttons (one click moves on); the chosen length is marked with
`aria-current` and filled with the accent colour. The day is chosen on
a month calendar. Times are written in London time inside
`<time datetime="…">` elements; `static/js/local-times.js` relabels them in the
visitor's own time zone when it isn't London. If a time is taken meanwhile,
the booker is sent back to that day's times with the reason. The phone
number and invite address never appear on these pages.

### Emails

After each booking (`booking/emails.py`, sent through the `Mailer` in `mail.py`):

- **To the booker:** the time in London time, the length and method, the
  instructions (for phone, the owner's number from `OWNER_PHONE`; for Google
  Meet or Teams, a request to send an invite to `INVITE_EMAIL`) and a
  `call.ics` calendar file. Replies go to the owner. This email is the only
  place the phone number and invite address are ever sent.
- **To the owner** (the owner account's email): the booker's details and
  message. Replies go to the booker.

The booking is saved before the emails are sent, so a mail failure never
undoes it: the error is logged, and the confirmation page says the email
couldn't be sent instead of promising it. In development, Mailpit catches
every email at <http://localhost:8025>.

## 8. Data model

### `availability_window`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer | primary key |
| `weekday` | smallint | 0 = Monday … 6 = Sunday |
| `starts` | time | London local time, e.g. 10:00 |
| `ends` | time | London local time, e.g. 17:00; after `starts` |

### `blocked_date`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer | primary key |
| `day` | date | unique; London date |
| `reason` | text, optional | only the owner sees it |

### `booking`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer | primary key |
| `starts_at` | timestamptz | UTC; on a 15-minute boundary |
| `ends_at` | timestamptz | `starts_at` + 15 to 90 minutes |
| `blocked` | tstzrange | `[starts_at, ends_at + 15 minutes)`, used by the exclusion constraint. Set by `Booking.set_time()`; a check constraint refuses any other value. (Not a generated column: PostgreSQL only allows immutable expressions there, and adding an interval to a `timestamptz` isn't.) |
| `method` | enum | `phone`, `google_meet` or `teams` |
| `status` | enum | `confirmed` or `cancelled` |
| `cancelled_by` | enum, optional | `booker` or `owner`; set when cancelled |
| `cancel_reason` | text, optional | owner's reason, emailed to the booker |
| `reschedule_count` | smallint | 0 to 2 |
| `name`, `email`, `company` | text | personal data; required until removed after the call (section 9) |
| `hiring_role`, `message` | text, optional | personal data; removed after the call |
| `created_at` | timestamptz | |
| `anonymised_at` | timestamptz, optional | when the personal data was removed |

Check constraints keep the data valid even if application code has a bug:

- call length between 15 and 90 minutes in 15-minute steps;
- `starts_at` on a quarter hour;
- `blocked` exactly `[starts_at, ends_at + 15 minutes)`;
- `cancelled_by` set if and only if the status is `cancelled`, and
  `cancel_reason` only on cancelled bookings;
- `reschedule_count` between 0 and 2;
- name, email and company present until `anonymised_at` is set, and every
  personal field empty after it;
- `method`, `status` and `cancelled_by` limited to their allowed values (stored
  as text with a check, not PostgreSQL enum types, so adding a value later is
  a simple migration).

Indexes on `starts_at` and `email` keep the time and per-email lookups fast.

## 9. Personal data

- **Removed 30 minutes after the call's scheduled end**, leaving room for a
  call that overruns. `flask bookings remove-personal-data`
  (`booking/retention.py`) clears name, email, company, role and message from
  every booking whose end time was at least 30 minutes ago, in one `UPDATE`,
  and records `anonymised_at`. It runs every 15 minutes, so details go
  between 30 and 45 minutes after the end.
- **Cancelled bookings are cleared straight away**, right after the
  cancellation emails are sent (they need the booker's address). The job
  also clears any cancelled booking that still has details, as a safety net.
  After cancelling, the booker lands on the start of booking, since the
  manage link stops working once the details are gone.
- **Kept, anonymously:** time, length, method, status, who cancelled, the
  owner's cancellation reason and the reschedule count, for simple
  statistics.
- **Running the job:** the `retention` service in `docker-compose.yml` and
  `compose.prod.yml` runs the command with `--repeat`, which keeps running
  and repeats every 15 minutes; a failed run is logged and the next one still
  happens. On a host with a scheduler, run the command without `--repeat`
  every 15 minutes instead. On Render's free plan, which has neither, an
  outside scheduler calls `POST /tasks/remove-personal-data` with a secret
  token every 10 minutes (`career_hub/tasks.py`, `docs/deploy.md`), so
  details go between 30 and 40 minutes after the end.
- **IP addresses** are used only by the rate limiter, whose counters expire
  within a day. Gunicorn's access log leaves them out
  (`access_log_format` in `gunicorn_conf.py`).
- The owner should save anything worth keeping (for example, into the job
  tracker, CH-038) before or during the call. Once removed, it can't be
  recovered.
- **Privacy notice:** the details form says what is collected, why, how long
  it's kept, and how IP addresses are used.

## 10. Out of scope for now

- Syncing with Outlook or Google Calendar (CH-051).
- Partial-day blocks, and one-off extra windows outside the weekly hours.
- Automatically blocking UK bank holidays (block them by hand for now).
- Payments, or bookings by anyone other than recruiters and hiring managers.
