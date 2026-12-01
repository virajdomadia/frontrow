# Frontrow

**Pick your seat, live.** A movie ticketing marketplace for Bengaluru with a live seat map: a seat is held for 10 minutes the moment you tap it and greys out for everyone else. Cinemas run their shows on it; Frontrow staff run the marketplace.

> Status: **v1 Box office built (2026-11-26); v2 Live hall built (2026-11-29, PRs #27–#34, merging in order) — movies only, three roles.** Customers find a film, pick a show and seats on a live map with 10-minute holds (other people's taps appear in under a second), sign in with an emailed code, pay (Razorpay test mode or a labelled test payment) and get one QR per seat; the landing page shows two live maps of one hall side by side. Theatre owners register, set up cinemas and screens, schedule a month of shows in one go, run the day on a live Today board (sales, blocked seats, cash sales at the counter), cancel a show (every buyer refunded once and emailed) and scan tickets at the door. Frontrow staff keep the film catalogue, answer film requests, approve and suspend cinemas, support customers (find a booking, resend the ticket, refund it, all audited) and watch the marketplace (tickets, sales, Frontrow's fee, busiest films and cinemas). One of four portfolio projects by [Viraj Domadia](https://virajdomadia.vercel.app). **Live:** https://frontrow-viraj.vercel.app — moving to `frontrow.virajdomadia.com`.

## What it proves
Concurrency-safe seat holds (Redis Lua, all-or-none) · a Postgres unique guard on confirm · idempotent Razorpay webhooks incl. paid-after-expiry refunds · counter and online sales on one live map · a three-sided marketplace (customers, theatre owners, staff) with per-business access · live updates on serverless inside free tiers · a showcase-grade SVG seat map

## Versions
| | Ships | ~Hours |
|---|---|---|
| **v1 Box office** | Customer: BookMyShow's flow with an email code (home, movie, language/format, showtimes, how many seats, seat map + holds, Razorpay, M-ticket). Theatre owner: register, cinemas, screens, pick films, bulk shows, bookings, door scanning. Staff: film catalogue, requests, approvals | 26 left (+7 built) |
| **v2 Live hall** | Live seats, "Try it live" on the landing page, today board with live sales, blocked seats, counter sales, cancel a show; staff support, suspend, marketplace view | 13.75 |
| **v3 Full house** | Reviews after scan-in, waitlist, sales reports, payouts, seat heatmap, review moderation | 10 |
| **v4 In your pocket** (cut 30 Nov) | One Expo app for theatre owners and staff: door scanner with offline scan lists and multi-phone sync (duplicates flagged, each ticket counted once), Today board, a read-only staff tab. Customers keep the website (booking in React Native, offline wallet, push and staff approvals dropped) | ≈10 |

## How the hold engine works
Two people, one seat, the same second — exactly one gets it.

```mermaid
sequenceDiagram
  participant A as Tab A
  participant B as Tab B
  participant API as FastAPI
  participant R as Redis
  participant PG as Postgres
  A->>API: POST /shows/7/holds {F6, F7}
  API->>PG: any of these sold? (tickets)
  API->>R: Lua: every hold:{7}:seat free or mine? → SET PX 600 000 all, else none
  R-->>API: granted, expires_at
  B->>API: POST /shows/7/holds {F7}
  API->>R: same Lua — F7 belongs to A
  API-->>B: 409 seat_taken {taken: [F7]}
  Note over B: toast "F7 was just taken", seat greys
  Note over R: the Lua also PUBLISHes on live:{7}
  R-->>API: B's open stream (GET /shows/7/stream) wakes
  API-->>B: SSE snapshot: F6, F7 held (B's map greys them)
  A->>API: POST /orders → Razorpay → verify / webhook
  API->>PG: one tx: INSERT tickets (UNIQUE show_id, seat_id) · order paid
  API->>R: DEL holds · INCR version
```

- **Holds live only in Redis** (`api/app/services/holds.py`). One Lua script checks every requested `hold:{show}:{seat}` key and sets them all or none, so there is no window between check and set. One holder's seats share one deadline: the clock starts at the first tap. A `holds:{show}` hash mirrors them for a one-round-trip snapshot, and `st:{show}:v` counts every change. Every script that changes a hold also publishes on `live:{show}`, and open seat maps listen on a server-sent-event stream that wakes only for a publish or the next hold deadline: a change reaches every open map in well under a second, and a quiet hall costs no Redis commands. Without the stream (no Redis, an old browser, a proxy that buffers) the map polls `GET /shows/{id}/seats` every 5 s. Holds are keyed on an anonymous `fr_sid` cookie, so a visitor can hold before signing in and keeps the seats after.
- **Sales live only in Postgres.** `tickets` has `UNIQUE (show_id, seat_id)`; confirming an order inserts its tickets in one transaction under a row lock on the order. Redis is the fast path, Postgres is the guard: even if a hold lapses mid-payment, a seat cannot be sold twice.
- **Payments are idempotent.** The Checkout `verify` call, the Razorpay webhook (HMAC-checked, deduplicated by event id) and the demo payment all call the same `confirm()`; whichever lands first issues tickets, the rest are no-ops.
- **Paid after the hold expired:** seats still free → sold anyway; someone else bought one meanwhile → the insert hits the unique constraint, the payment is refunded through Razorpay and the order shows "refunded — seat sold".
- Proven by tests that run in CI: 20 concurrent holders → exactly one wins; all-or-none; expiry; two orders paid for one seat → one ticket + one refund; webhook signature + replay; both paid-after-expiry branches; server-side totals.

## How offline door scanning works (v4)
Two phones at one door, no signal, one ticket shown to both. The ticket gets in once on the books, and the second scan is flagged for a person to check.

```mermaid
sequenceDiagram
  participant A as Phone A
  participant B as Phone B
  participant API as FastAPI
  participant PG as Postgres
  A->>API: GET /owner/shows/7/scan-list (before doors)
  API-->>A: payload + Ed25519 signature
  B->>API: same
  Note over A,B: signal drops
  A->>A: QR → sha512 hash on the list? accept, queue (pending)
  B->>B: same ticket → accept, queue (pending)
  Note over A,B: signal back
  B->>API: POST /checkins/sync [{client_scan_id, ticket, scanned_at}]
  API->>PG: UPDATE tickets SET checked_in_at WHERE checked_in_at IS NULL → 1 row
  API-->>B: confirmed
  A->>API: POST /checkins/sync
  API->>PG: same UPDATE → 0 rows
  API-->>A: duplicate_flagged (first in at 19:42, seat F7)
```

- **The list is signed, and it can't open doors.** `GET /owner/shows/{id}/scan-list` returns the show's tickets as a JSON payload with an Ed25519 signature (`api/app/services/scanlist.py`, key `SCAN_LIST_SIGNING_KEY`). The app pins the public key and checks the signature every time it opens the list from SQLite, so an edited or foreign list is refused. Each ticket appears as `sha512(QR token)[:16]`, never the token, so a list copied off a phone can't be turned into tickets.
- **Offline, the phone decides provisionally** (`mobile/src/scan/core.ts`): on the list and not yet scanned on this phone → let in and queue as *pending*. A rescan on the same phone is refused; a ticket the list already knew was in → "already checked in"; anything else → "not on this show's list".
- **The server decides for real, in commit order.** `POST /checkins/sync` takes each scan in its own transaction, using the same atomic `UPDATE ... WHERE checked_in_at IS NULL` as the online door. The first scan of a ticket to commit is `confirmed`, a later one `duplicate_flagged`, whichever phone synced first and whatever their clocks said. A ticket refunded since the list was made is `rejected`. `client_scan_id` is unique, so a batch re-sent after a lost answer returns the first answers and changes nothing.
- **The counter never lies.** The door shows *in, confirmed* (the server's count) and *pending sync* side by side; pending is never added to confirmed. The flagged list (`GET /owner/shows/{id}/flagged`) shows every phone's duplicates with the seat and when it was first let in.
- **Online scans and offline scans mix.** An online scan (`POST /checkin`) before a late offline sync makes the offline one `duplicate_flagged`. An offline one synced first makes the online rescan "already checked in".
- Proven by tests in CI: two offline scanners on one ticket synced **in either order** → 1 confirmed + 1 duplicate_flagged, counted once; re-sending both batches changes nothing; online + offline both ways; four simultaneous syncs admit once (`api/tests/test_checkins.py`). On the phone side: the hash and signature match the api byte for byte, a tampered list is refused, and pending is never counted as confirmed (`mobile/tests/core.test.ts`). `mobile/scripts/two-scanners.ts` replays two phones against a local api; [docs/demo-offline-scan.md](docs/demo-offline-scan.md) is the script for recording it with real phones.

## Stack
`web/` Next.js 15 (App Router) · TypeScript · Tailwind 4 — `api/` FastAPI (Python 3.12) · SQLAlchemy + Alembic · Neon Postgres · Upstash Redis · Razorpay · Gmail SMTP — Vercel for both — `mobile/` (v4) Expo · React Native · TypeScript

## Live artifacts
[Tracker](https://claude.ai/artifact/SYCP9jsFMK9fgkoyCyq8DA) — plan v1–v4 by role with row status, every doc rendered, mockups, project data

## Docs (steps 1–7)
[PRD](PRD.md) · [Requirements](docs/03-requirements.md) · [User flows + screen index](docs/03-user-flows.md) · [Technical design](docs/04-technical-design.md) · [UI mockups](docs/04-ui-mockups.md) · [Architecture](docs/05-architecture.md) · [Data + API](docs/06-data-and-api.md) · [Development plan](docs/07-plan.md)

## In this repo
```
web/        Next.js app — customer site, owner console (/owner), staff console (/staff), seat map, typed api client, CC photos (public/img)
api/        FastAPI backend — models + Alembic, screen templates, hold engine, orders/payments, email codes, seed (python -m app.seed)
mobile/     Expo app (v4): sign-in, owner Today board and door scanner with offline scan lists (SQLite) and sync; staff marketplace
docs/       lifecycle steps 3–7 (re-planned 2026-11-15/16)
mockups/    direction-variants.html (B chosen) · screens.html + landing.html (before the re-plan) · img/ CC photos
brand/      logo, mark, favicon
PRD.md      product requirements with locked decisions
```

### Run it
```
# api — needs Postgres (api/.env.example has a local URL); uv installs Python 3.12
cd api && uv sync && cp .env.example .env.local
uv run alembic upgrade head && uv run python -m app.seed      # seed is idempotent
uv run uvicorn app.main:app --reload --port 8002               # http://localhost:8002/docs

# web — proxies /api/* to API_URL (web/.env.example)
cd web && pnpm install && cp .env.example .env.local && pnpm dev

pnpm gen:api   # in web/: regenerate api/openapi.json + src/lib/api-types.ts after changing the contract

# mobile — Expo SDK 58; open in Expo Go on a phone on the same wifi (api: uvicorn --host 0.0.0.0)
cd mobile && npm install && cp .env.example .env.local   # EXPO_PUBLIC_API_URL=http://<your LAN IP>:8002
npx expo start            # scan the QR with Expo Go; `npm test` runs the scan-logic tests
npm run gen:api           # regenerate src/lib/api-types.ts
```
Sign-in is by emailed 6-digit code only — three doors: `/sign-in` (customers), `/business` (theatre owners), `/staff` (hidden; seeded staff only, `STAFF_EMAILS`). Locally, with no `SMTP_*` set, the code is printed in the api log. The home page has one-click demo buttons for all three roles: the demo customer (always has an upcoming and a past booking), the demo theatre owner (Orbit Cinemas, view only, customer details masked) and demo staff (view only, owner contacts masked; in Support they find only demo bookings, masked, and can't resend or refund). What visitors book as the demo customer is undone on a later demo sign-in.

The catalogue is real films (Hindi and Hollywood in Indian cinemas, late Nov 2026 – Jan 2027: `api/app/seed/content.py`) at fictional cinemas; posters are original typographic art (`api/scripts/make_posters.py`), never studio artwork. It never empties: seeded cinemas have open-ended weekly schedules whose shows are created 14 days ahead the first time someone reads after the horizon moves (no cron, no reseed), and a coming-soon film gets shows from its release date and turns now-showing that day. `python -m app.seed` is idempotent and never deletes shows of current films; it retires the films listed in `RETIRED_FILMS` (keeping only shows a real visitor holds tickets for).

Payments: with `RAZORPAY_KEY_ID` + `RAZORPAY_KEY_SECRET` set on the api, checkout opens Razorpay in test mode (card 4111 1111 1111 1111). The api captures each authorized payment itself before selling, rather than rely on auto-capture timing; point the Razorpay webhook at `/webhooks/razorpay` with `payment.authorized`, `payment.captured` and `payment.failed`. Without them the api runs a built-in demo gateway: checkout shows a clearly-labelled test payment that confirms through the same code path as the webhook.

Tests: `cd api && TEST_DATABASE_URL=… TEST_REDIS_URL=redis://localhost:6379/15 uv run pytest` (128) · `cd web && pnpm test` (20).

Ports 3000/8000 are used by another project on this machine, so the examples use 8002.

### Deploy
GitHub Actions only: `.github/workflows/vercel.yml` builds both apps on GitHub's runner after CI passes on `main` and uploads the output to Vercel. Vercel's Git deployments are off (`git.deploymentEnabled: false` in `api/vercel.json` and `web/vercel.json`), so pushing never starts a Vercel build.
