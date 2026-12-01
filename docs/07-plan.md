# Frontrow — Development Plan

**Lifecycle step:** 7 of 17 · **Re-planned:** 2026-11-15/16 (movies only, three roles) · **Total:** ~70.25 h over 33 rows (v4 +2 h for multi-scanner offline check-in, Viraj, 2026-11-19) · **Inputs:** [03-requirements.md](03-requirements.md), [04-technical-design.md](04-technical-design.md), [06-data-and-api.md](06-data-and-api.md).
**Tracker:** https://claude.ai/artifact/SYCP9jsFMK9fgkoyCyq8DA — the same rows with live status, updated per milestone.

**How to read it:** each version is split by role. Row numbers give the build order inside a version (B1 → B11, L1 → L8, A1 → A6, M1 → M7). Every row is one branch and one PR, squash-merged, starts in a new chat, and ships something visible.
**Already built (reused):** S1 brand + tokens (PR #2, #4) · S2 API, database, seed (#11) · S3 shows pages (#12) · F1 seat map (#13). B1 reworks them from events into films, cinemas and screens.
**Lean rules:** plain CI only (web typecheck + build, api ruff + pytest); tests only where a demo bug would embarrass; accounts and keys in the row that first needs them (Upstash + Gmail in B2, Razorpay in B6, Expo/EAS in M1); free tiers only; no browser storage.

---

## v1 — Box office (≈ 26.0 h)

Movies only, in Bengaluru. The full loop for all three roles: a customer books on a phone and is scanned in at the door; a theatre owner sets up screens and schedules shows; staff run the film catalogue and approvals. Rows are grouped by role; numbers give the build order. About 7 h already built (brand, API + database, shows pages, seat map) is reused inside B1 and B3–B5.

### All roles · foundation (≈ 6.0 h)
Films, cinemas and screens replace events; the new look; a catalogue that never empties; three sign-in doors on email codes with demo buttons.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| B1 | **Films, cinemas, screens + fresh seed + new look** | Restyle to the chosen look: paper pages, oxblood header with the torn-stub edge (globals.css tokens; Box office style otherwise unchanged). Rewrite the landing page for movies (no concert copy). Home and movie pages read films; cinema and screen names on showtimes. Arena template dropped. Reuses what is built: S1 brand, S2 API + database, S3 shows pages. | Rework events → shared films catalogue (title, poster, synopsis, cast, runtime, certificate, genres, languages, formats, trailer link, release date, status); businesses → cinemas → screens (layout from grid / stalls+balcony, tiers, formats); shows = film + language + format + screen + time + tier prices. Seed: 3 cinema businesses, 8 fictional films with CC photos, repeating schedules materialised lazily so the next 14 days always exist (no cron). | 3.5 h | Prod is paper + oxblood, the landing talks about movies, and home lists films today and still does a month later without a reseed. |
| B2 | **Sign-in: email code, three doors** | Customer /sign-in (email → 6-digit code → name if new; also mid-booking), business door /business (register + sign-in), hidden staff door /staff. Landing demo buttons: customer, theatre owner, staff. Account page. | Upstash Redis created here (codes, rate limits; later holds). Code hashed in Redis, 10-min TTL, 5 tries, per-email + per-IP limits; staff door answers the same for any email. Gmail SMTP from a Frontrow Gmail (ported from Tripsmith). One email = one person; business membership and staff flag on top; 30-day cookie session; bearer tokens for v4. Tests: access rules, code expiry/tries, rate limit. | 2.5 h | Each demo signs in with one click; a real email gets a code; access tests green. |

### Customer (≈ 10.25 h)
BookMyShow's flow: home, movie, language/format, showtimes, how many seats, seat map with holds, summary, Razorpay, M-ticket.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| B3 | **Home, search, movie page** | Home: Now showing + search box. Movie page: poster, banner, synopsis, cast and crew, certificate, runtime, trailer link, Book tickets. | GET /home, /films?q=, /films/{slug}; cached s-maxage=60. | 1.5 h | Search finds a film by title; movie page renders at 390 and 1440 px. |
| B4 | **Language/format + showtimes** | Language and format picker (e.g. Hindi · 2D) when a film has more than one; showtimes page with a date strip, cinemas list, times coloured by availability, sold out greyed. | GET /films/{slug}/shows?date=&lang=&format= grouped by cinema; fill from sold + held. | 1.5 h | Times show the right colour for available / filling fast / sold out. |
| B5 | **How many seats + seat map + 10-minute holds** | Certificate notice before seats when needed (e.g. 'A: 18+ only, ID may be checked'). Then 'How many seats?' (1–10) before the map; tapping a seat picks that many together; seats held 10 minutes, grey for others (5 s poll); countdown in page and tab title; 'F7 was just taken'; 'seats released, pick again'. | Lua all-or-none holds in Redis + version counter; sold set cached in Redis, version-gated poll so Neon stays asleep; fr_sid cookie adopted on sign-in. Tests: 20-way race → one winner; all-or-none; expiry frees seats. Reuses the F1 seat map (core.ts, SVG renderer); its arena code goes. | 3.25 h | Two tabs can never hold the same seat; hold tests green in CI. |
| B6 | **Summary + Razorpay** | Summary with ticket price and convenience fee shown separately, demo test-card note, Pay; Razorpay test mode; confirming state; failed payment keeps seats held; paid-too-late refund page. | Razorpay test account + webhook created here. Orders with server totals; verify fast path; webhook HMAC + dedupe; confirm transaction with UNIQUE(show, seat); paid after expiry: free → sell, sold → refund. Tests: signature, replay, both refund branches, totals. | 2.5 h | Test payment produces tickets; webhook replay does nothing. |
| B7 | **M-ticket + email + my tickets** | Ticket page: QR per seat, booking ID, receipt, add to calendar, tear-off motion. My tickets upcoming / past. Confirmation email with the ticket link. | Signed ticket token per seat; owner-only ticket pages (others → 404); email via the B2 sender. | 1.5 h | QR decodes to a token the API verifies; email arrives. |

### Theatre owner (≈ 7.0 h)
Register, cinemas, screens, pick films, bulk shows, bookings, scan at the door.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| B8 | **Owner: register, cinemas, screens** | Business registration (account → business details) with Pending verification; add cinemas (address, facilities); add screens from a layout template with live preview, tiers and formats. | Businesses, cinemas, screens CRUD scoped to the owner (other business → 404). | 3 h | A new owner sets up a cinema with two screens in under 3 minutes. |
| B9 | **Owner: films, bulk shows, bookings** | Pick a film from the catalogue, or request a missing one (staff handle it in B11); bulk-schedule: language + format + screen + days + times + tier prices; overlap warning; publish; bookings list per show + CSV. | Bulk show creation with overlap check (runtime + cleaning gap); public only when the business is verified. | 2.5 h | Scheduled shows appear on the film's page under that cinema after approval. |
| B10 | **Scan at the door** | Check-in page for ushers: phone camera (BarcodeDetector) or paste; Valid / Already checked in HH:MM / Wrong show / Not a ticket. Customer's ticket shows Checked in. | POST /checkin single-use update; show + cinema match. | 1.5 h | Second scan says 'already checked in'. |

### Frontrow staff (≈ 2.75 h)
Film catalogue, film requests, cinema approvals. v1 tagged.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| B11 | **Staff: film catalogue, film requests, approvals** | Hidden staff area: add / edit films with all details and status (coming soon / now showing / ended); film requests from owners (add the film, or decline with a reason); approvals queue for new businesses with Approve / Reject + reason. Demo staff view-only. v1 close: README section on how holds work. | Staff-only routes; approval flips public listing on. | 2.75 h | A new owner's shows go public after approval; v1 tagged. |

---

## v2 — Live hall (≈ 13.75 h)

Seats change live for everyone and the landing page shows it side by side; a cinema runs its whole day on Frontrow (today board with live sales, blocked seats, counter sales, cancel a show); staff get cinema suspension, support and the marketplace view. Live updates push only on change to stay inside the free tiers.

### Customer (≈ 4.5 h)
Seats change live for everyone; the landing page shows it side by side.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| L1 | **Live seat updates** | Seat map updates live without refresh; falls back to polling; ripple when someone else takes a seat. | Server push only on change (no 1/s polling) so Upstash, Vercel and Neon stay inside free limits; design settled at the start of the row. | 3 h | Two tabs: a hold shows in the other in under a second. |
| L2 | **'Try it live' on the landing page** | Two mini seat maps of one show side by side, driven by the real updates. | — | 1.5 h | The wow works without opening two tabs. |

### Theatre owner (≈ 6.0 h)
Today board with live sales and blocked seats, counter sales, cancel a show.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| L3 | **Today board + live sales + block seats** | Every show today with fill and a live seat map, plus today's revenue, tickets sold and recent orders updating live; block seats (broken, staff, guests). | Blocked seats stored per show; counted as unavailable. | 2.5 h | A purchase in another tab updates the board; blocked seats can't be booked online. |
| L4 | **Counter sales** | Cashier taps seats on the same live map and marks them paid in cash; prints nothing, shows a QR to scan. | Counter orders without Razorpay; same UNIQUE guard. | 2 h | Online and counter can never sell the same seat. |
| L5 | **Cancel a show** | Owner cancels a show with a reason; every buyer is refunded and emailed; the show disappears. | Razorpay refunds per order; idempotent. | 1.5 h | All test orders refunded once, emails sent. |

### Frontrow staff (≈ 3.25 h)
Cinema list + suspend, customer support, marketplace view.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| L6 | **Staff: cinema list + suspend** | Every business and its cinemas with status; suspend a cinema (hides its shows, existing tickets unaffected). | — | 0.75 h | A suspended cinema's shows disappear; its ticket holders still get in. |
| L7 | **Staff: customer support** | Find a booking by ID or email; see seats, payment, scan status; resend ticket email; refund. | Staff support routes, audited. | 1.5 h | A booking can be found and refunded in under a minute. |
| L8 | **Staff: marketplace view** | Tickets sold, total sales, Frontrow fee, busiest films and cinemas (today / week / month). | Aggregates; cached. | 1 h | Numbers match seeded + test orders. |


### v2 as built (2026-11-29)
All eight rows shipped as stacked PRs #27–#34 (L1 → L8), each with a review-fix commit. Migrations: **0004** blocked seats (L3), **0005** counter sales (L4), **0006** email outbox (L5), **0007** staff audit log (L7); no new env vars. Tests: api 128 (from 86 at v1), web 20. Departures from the rows above, honestly:
- **L1:** the stream sends a full snapshot on every change, not the design's `diff` events (a snapshot is a few KB and the client already merges by version). A seat freed outside the hold scripts (the demo-customer reset) reaches open maps on their next reconnect (at most 4 minutes), not instantly. At most 6 open streams per network.
- **L2:** the side-by-side maps run on a sandbox hall that needs no sign-in and can't touch real shows; a `fixed` prop stops the map's pan/zoom from hijacking page scroll.
- **L3:** only the selected show's map is pushed live; the other shows' totals on the Today board refresh every 20 s.
- **L4:** counter sales take an idempotency key (a lost answer replays, never sells twice); fee 0, payment "cash". Prints nothing, as planned.
- **L5:** a cancel refunds 25 orders per call and the dialog repeats the call until done (no worker); emails go through a new outbox table and are sent within those calls, so an email can never fail or undo a refund. **Orders with a ticket already scanned in are not refunded by a cancel** (reported as `admitted` for the owner to settle). Counter buyers are refunded in cash at the box office. SMTP is still off on prod, so buyer emails are recorded as `not_sent` and readable in Staff → Emails.
- **L6:** suspension is per **business** (all its cinemas), the `businesses.status = 'suspended'` the data design specifies, not per cinema as the row says. Every public read already wants a verified business, so no new filter. The owner of a suspended business can still sell at their own counter.
- **L7:** staff can't refund a counter sale (cash at the box office) or a booking with a ticket already scanned in; both are 409. The audit log also records business decisions (approve, reject, suspend, reinstate). Demo staff find only demo bookings, masked, and can't resend or refund. Building it found a real bug in the shared refund path (a second concurrent refund read a stale `paid` order and refunded twice); every `FOR UPDATE` read of an order now re-reads the row.
- **L8:** "week" and "month" are the last 7 and 30 days, "today" is since IST midnight; refunded orders are left out; numbers are cached in Redis for a minute.
- **Not verified on prod:** a real Razorpay test refund (all refund paths are tested against mocked gateways), SSE through Vercel's rewrite (falls back to polling if it buffers), and real email delivery.

---

## v3 — Full house (≈ 10.0 h)

Reviews after scan-in, waitlist for sold-out shows, sales reports, payouts, seat heatmap and review moderation.

### Customer (≈ 5 h)
Reviews after scan-in; waitlist for sold-out shows.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| A1 | **Reviews and ratings** | After being scanned in, rate and review the film; rating % on the movie page. | Review only with a checked-in ticket. | 2 h | A customer who wasn't scanned in can't review. |
| A2 | **Waitlist** | Join a sold-out show's waitlist; when seats free up the next person gets a 10-minute exclusive hold by email. | Offer on release / refund; unclaimed → next. Test: lapse → offer → claim. | 3 h | Test green; offers never double-hold. |

### Theatre owner (≈ 4.5 h)
Sales reports, payouts, seat heatmap.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| A3 | **Sales reports** | By film, show and day, with CSV. | Report aggregates. | 1.5 h | Report totals match orders. |
| A4 | **Payouts** | Owner: weekly statement (sales − Frontrow fee). Staff: what each cinema is owed, mark as paid. Ledger only. | Payout ledger. | 2 h | Statement equals sales minus fee, to the paisa. |
| A5 | **Seat heatmap** | Which seats sell first across shows, on the seat map. | Aggregate per screen. | 1 h | Heatmap matches seeded sales. |

### Frontrow staff (≈ 0.5 h)
Review moderation (payout settling sits in A4).

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| A6 | **Staff: review moderation** | Remove abusive reviews with a reason. | — | 0.5 h | Removed review disappears from the movie page. |

### v3 as built (2026-11-29)
All six rows shipped as three stacked PRs: **L1** customer (A1 + A2) #36, **L2** owner money (A3–A5) #37, **L3** staff moderation (A6) + this note #38, each with a review-fix commit. Migrations: **0008** reviews + waitlist (L1), **0009** payouts (L2); no new env vars. Departures from the rows above, honestly:
- **A1:** one review per customer per film (the data design said one per ticket). Only online tickets count (a counter sale's tickets are on the cashier's account). The movie page shows the share who liked it (4–5 stars) and the average. The shared demo customer's reviews are visible only to the demo and cleared after 15 minutes. The movie page is cached a minute, so a new or removed review takes up to that long to show.
- **A2:** email is off in production, so the offer is **in the app first**: the seat map and My tickets show it with its countdown and Claim; the email goes through the L5 outbox (`not_sent` without SMTP). An offer is a real Redis hold under the holder `wl:{entry}`; claiming moves it to the customer's `fr_sid` (a `TRANSFER` script, all or none). No cron: offers are made on releases, staff refunds, unblocks, seat-map reads, hold attempts and the waitlist reads, so a hold that lapses with nobody looking waits for the next visitor. Strict queue order; seats in an order still being paid are never offered.
- **A3:** sales are ticket sales before the fee (as on Today and the marketplace) by the IST day paid; up to 92 days.
- **A4:** the statement is collected online − Frontrow's fee = owed (= ticket price), to the paisa; counter cash is shown beside it. Weeks are Monday–Sunday IST by when paid. A paid week's numbers are frozen; a later refund isn't clawed back (no adjustment rows yet).
- **A5:** heat = how early a seat sells (its place in each show's order of sales by `paid_at`), averaged over the last 30 days' shows; on each screen's page as its own seat plan, not on the live map.
- **A6:** removed reviews stay in the table with the reason, shown to their author; the removal is in the staff audit log. Demo staff see emails masked and can't remove.
- **Also (Viraj, 29 Nov):** a suspended business can't sell at its counter (403 `business_suspended`); its sold tickets still scan.
- **Seed:** three weeks of past shows (scanned in, ~7% counter walk-ins), the bookers' reviews and a payout ledger (all closed weeks but the last paid), made once; seeded sales of played shows are now kept 35 days (was 2); the demo customer is kept first in line for a sold-out show with an offer to claim at each sign-in.

---

## v4 — In your pocket · one app, three roles (≈ 20.5 h)

One Expo app (Android build + Expo Go). Sign in and it shows your role. Customers get the whole booking flow plus an offline wallet and push. Theatre owners and staff get the jobs done on their feet (scanner, today board, counter; approvals, support); setup, scheduling, reports and catalogue work stay on the website.

### All roles (≈ 5 h)
App shell with role tabs, push notifications, Android build.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| M1 | **App shell + sign-in + role tabs** | Expo Router; email-code sign-in; tabs by role (customer / owner / staff); brand look; generated API types. Expo + EAS accounts created here. | — (bearer tokens from B2) | 2 h | Each demo role signs in on a phone and sees its own tabs. |
| M4 | **Push notifications** | '2 minutes left on your hold' scheduled on the phone itself; confirmations, waitlist offers and staff approval alerts from the server. | Device tokens; sends on events (no cron). | 2 h | Backgrounded hold → reminder at T-2:00. |
| M7 | **Ship** | EAS Android build, Expo Go link, 'Get the app' on the landing page with QR. | — | 1 h | A reviewer installs the app in under a minute. |

### Customer (≈ 7.5 h)
Booking flow, reviews, waitlist, offline wallet.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| M2 | **Customer: browse, book, pay** | Home, search, movie, language/format, showtimes, certificate notice, how many seats, seat map over the shared seat-map core with pinch/pan, holds, Razorpay RN, ticket, review after the show, join a waitlist. | — | 5.5 h | Test payment in the app produces a ticket that scans. |
| M3 | **Offline wallet** | Tickets saved on the device, open in airplane mode, brightness up, add to calendar. | — | 2 h | Airplane mode: ticket opens and scans. |

### Theatre owner (≈ 6 h)
Door scanner (many phones, honest offline), today board with live sales, blocked seats, counter.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| M5 | **Owner: scanner, today, counter** | Door scanner with camera, haptics and running count; today board with live sales; block seats; counter sale on the phone. Setup, scheduling, reports and payouts stay on the website. | — (v1/v2 routes) | 4 h | 20 scans a minute; duplicate refused. |
| M5b | **Offline scans + sync** (Viraj, 2026-11-19) | Pre-doors scan-list download to SQLite; offline provisional accept + queue (ticket, scanner, `scanned_at`); same-phone rescan blocked; counter: confirmed · pending sync; flagged list | `checkins` table; `GET /owner/shows/{id}/scan-list` (Ed25519-signed), `POST /checkins/sync` (batch, idempotent per `client_scan_id`), reconcile by server commit order | 2 h | Two offline scans of one ticket, synced in either order → 1 `confirmed` + 1 `duplicate_flagged`, counted once (test); pending never shown as confirmed |

### Frontrow staff (≈ 2 h)
Approvals queue, booking lookup and resend.

| # | Part | web/ (or mobile/) | api/ | Est. | Done when |
|---|---|---|---|---|---|
| M6 | **Staff: approvals + support** | Approvals queue, booking lookup and resend on the phone. Catalogue editing, requests, suspend, refunds, marketplace, payouts and moderation stay on the website. | — | 2 h | Approve a cinema from the phone. |

### v4 as built (2026-11-30/12-01: the cut scope first, then the full plan, both at Viraj's request)
Ten stacked PRs. The cut scope (≈10 h): **M1** #41 (Expo app shell, email-code sign-in with bearer tokens, `POST /auth/demo/token`), **M5** #42 (door scanner on `POST /checkin` with haptics and a running count, Today board), **M5b** #43 (signed scan list, offline queue in SQLite, `POST /checkins/sync`, flagged list; migration **0011** `checkins`; env `SCAN_LIST_SIGNING_KEY`), **M7** #44 (EAS config with an Android APK profile, a "Get the app" landing section hidden until `APP_EXPO_GO_URL` / `APP_APK_URL` is set). Then the rest of the plan:
- **M2** customer booking in the app: home and search, film page with language/format, day and showtimes, certificate notice, seat count, the live seat map over the web's own `seat-map/core.ts` and `viewbox.ts` with pinch and pan, holds, pay, M-ticket with QR codes, review after the show, waitlist. api: demo customer token, sign-up through `POST /auth/token` with a name, and mobile sessions get their own `sid` so holds key on the token. Payment: Razorpay's native SDK (`react-native-razorpay`) in the APK or a dev build; checkout.js in the browser build; Expo Go has no Razorpay SDK, so it hands off to the website's new `/app-pay` page and comes back to the app with the payment id and signature, which the api verifies (the webhook confirms it too).
- **M3** offline wallet: every ticket the app opens is saved in SQLite (cleared on sign-out); the Tickets tab saves each upcoming order; offline, the saved copy opens and scans; brightness up while a ticket is open; add to calendar with the website's own `googleCalendarUrl`.
- **M4** push: the hold reminder is scheduled on the phone (`expo-notifications`, 2 minutes before the hold ends, on the server's clock). Server push through Expo's push API on events (booking confirmed, waitlist offer, a cinema to approve), no cron; migration **0012** `device_tokens`; off unless `PUSH_ENABLED`. A shared demo account's push reaches only the phone whose session caused it.
- **M6** staff on the phone: approvals queue (approve, or reject with a reason) and support (find a booking, resend its ticket).
- **M5, the skipped half:** the owner's Counter tab, block seats and sell at the counter on the live owner map.
- **Demo door** (not in the plan): the demo owner was view-only, so recruiters couldn't try the scanner. `POST /demo/door` gives it a sandbox business (made on first use; `rejected`, so never public, in the money or in the approvals queue) with one show and eight demo tickets. The door's routes let the demo owner act for that sandbox only; it resets after 15 idle minutes or on Reset.

Departures: the list carries a hash of each QR token, not the token (M5b); reconciliation is by server commit order with the online door's own atomic update; no Expo account yet, so no build or Expo Go link exists and the landing section stays hidden (M7); remote push needs the APK or a dev build (Expo Go on Android no longer gets it), the on-phone hold reminder works everywhere.

---

## Summary

| Version | Hours | Proves |
|---|---|---|
| v1 Box office | 26.0 | The full loop for all three roles |
| v2 Live hall | 13.75 | Live seats; a cinema runs its day on Frontrow |
| v3 Full house | 10.0 | Reviews, waitlist, the money side |
| v4 In your pocket | 20.5 | One app, three roles; honest offline door scanning; a demo door anyone can try |
| **Total** | **70.25** | |

## Dropped on 2026-11-16 (carried from the old plan, not in the role flows)
Cinema pages and favourites · reminder email · coming soon + notify me · pick for me · view from your seat · ticket transfer · dynamic pricing · a separate live sales dashboard (folded into the today board). The old add-on bucket is retired with the old plan.
