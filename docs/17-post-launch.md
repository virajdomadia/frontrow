# Frontrow: post-launch review (v4 "In your pocket")

**Lifecycle step:** 17 of 17 · **Written:** 2026-11-30, updated 2026-12-01 for the full plan · **Covers:** v4, PRs #41 (M1) → #42 (M5) → #43 (M5b) → #44 (M7), then M2, M3, M4, M6, the rest of M5, the demo door and these docs (see `docs/07-plan.md`, "v4 as built")

v1 to v3 are live on frontrow.virajdomadia.com. v4 is one Expo app for all three roles. Its piece of engineering, proven and demonstrated: **door scanning that keeps working with no signal, on several phones at once, without ever counting a ticket twice**, and now a **demo door** so a recruiter can try it in under two minutes.

## What shipped

| | |
|---|---|
| Customers (M2, M3) | Browse and search, film page, language/format, showtimes, certificate notice, seat count, the live seat map (the web's own seat-map core, pinch and pan), holds, Razorpay test mode (native SDK in the APK, checkout.js on web, a website hand-off from Expo Go), M-ticket with QR codes, review after the show, waitlist. Tickets saved on the phone open and scan in airplane mode; brightness up; add to calendar |
| Push (M4) | The hold reminder scheduled on the phone; server push on events through Expo (confirmation, waitlist offer, staff approval alert), gated on `PUSH_ENABLED` |
| Theatre owners (M5, M5b) | Today board, door scanner with offline signed scan lists and multi-phone sync, flagged list, counter sale and blocked seats on the phone |
| Staff (M6) | Today's marketplace, approvals queue, booking lookup and resend |
| Demo door | The demo owner scans eight demo tickets in a sandbox business that resets itself and is walled off from real cinemas, tickets and money |
| api | Migrations 0011 `checkins`, 0012 `device_tokens`; scan list, sync, flagged; `PUT/DELETE /devices`; `POST /demo/door`; demo customer token; app sign-up with a name; mobile sessions get their own hold id |
| web | `/app-pay` (the Expo Go payment hand-off) and the gated "Get the app" section |
| Not done by Claude | No Expo or Firebase account exists, so there is no APK, no Expo Go link and no remote push yet. Everything is ready up to `eas build`; the steps are in the M7 PR and the M4 PR |

## What worked

**Reusing the online door's one atomic step.** The online check-in already stamped a ticket with `UPDATE ... WHERE checked_in_at IS NULL`. Offline sync runs the same statement, one transaction per scan. "Who was first" then needs no clock and no merge logic: the first commit wins, the rest see zero rows.

**Hashing the tokens in the list, and signing the exact bytes.** A list copied off a lost phone opens no doors, and the phone verifies the payload string before parsing it, every time it reads it back from SQLite.

**Sharing the website's pure code instead of porting it.** The seat map's layout index, hit testing and camera maths, the hold helpers ("how many seats" picking, the countdown) and the calendar link are imported from `web/src` unchanged; Metro watches those folders and Node runs the same files in the app's tests.

**The demo wall is the business wall.** The demo door didn't need a second set of rules: the door's routes already refuse any show that isn't the caller's business. The demo owner simply acts for a sandbox business on those routes, so it can't reach Orbit's real tickets, and tests prove it.

## What did not / limits

- **Two phones can each let one ticket in while both are offline.** No offline design can stop that; this one makes it visible (the flagged list) and counts it once.
- **A ticket refunded while a phone is offline is let in**, then shows as `rejected` in the flagged list.
- **Razorpay's SDK can't run in Expo Go.** The APK uses it; Expo Go pays on the website and comes back. Neither path was run against Razorpay by Claude: the api's verify step is tested with a stubbed Razorpay, and the app was checked end to end with the demo gateway.
- **The demo door is shared.** Every visitor sees the same eight tickets; it resets after 15 idle minutes or on Reset, so two recruiters at once can see each other's scans.
- **Email sign-in is still off on production** (no SMTP), so only the demo buttons sign in until SMTP is set.
- **Not tested on a physical phone by Claude.** Every screen was driven in `expo start --web` with headless Chrome at 390 px: a demo customer booked and paid and the ticket's QR (decoded from the screenshot) scanned at the door; the saved ticket opened with the network off and scanned; a real staff member approved a cinema; a real owner sold two seats and blocked one; the demo owner scanned a demo ticket twice. Camera, haptics, brightness, push and the native Razorpay sheet need a phone.

## Metrics

| | |
|---|---|
| Online scan, local api | 20 sequential `POST /checkin` in 2.9 s, far inside "20 scans a minute" |
| Duplicate across two offline phones | 1 confirmed + 1 duplicate_flagged in both sync orders; counted once (CI) |
| Re-sent batch | same answers, no new rows, count unchanged (CI) |
| Four simultaneous syncs of one ticket | admitted once (CI) |
| Demo door wall | can't scan, list, flag or sync a real ticket; not public, not in money, not approvable (CI) |

## What's next (not planned)
Push the flagged list to the other phones live; let a phone hand its saved list to another over a QR when neither has signal; a per-visitor demo door if two recruiters at once becomes common.
