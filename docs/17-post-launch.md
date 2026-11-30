# Frontrow: post-launch review (v4 "In your pocket")

**Lifecycle step:** 17 of 17 · **Written:** 2026-11-30 · **Covers:** v4, cut scope (confirmed by Viraj on 30 Nov 2026), PRs #41 (M1) → #42 (M5) → #43 (M5b) → M7

v1 to v3 are live on frontrow.virajdomadia.com. v4 adds one piece of engineering, proven and demonstrated: **door scanning that keeps working with no signal, on several phones at once, without ever counting a ticket twice.**

## What shipped

| | |
|---|---|
| Scope | M1 app shell + sign-in (owner and staff only), M5 door scanner + Today board, M5b offline scans + sync, M7 ship (EAS config, gated "Get the app" section) |
| Dropped on purpose | M2 customer booking in React Native (the website already does it), M3 offline wallet, M4 push, M6 staff approvals on the phone. Block seats and counter sale on the phone (nice-to-have) were skipped too |
| App | `mobile/`: Expo SDK 58, Expo Router, expo-camera, expo-sqlite, expo-haptics, expo-secure-store, expo-network, tweetnacl (Ed25519 verify) |
| api | Migration 0011 `checkins`; `GET /owner/shows/{id}/scan-list`, `POST /checkins/sync`, `GET /owner/shows/{id}/flagged`, `GET /scan-list/key`, `POST /auth/demo/token`; `cryptography` for Ed25519 signing |
| Tests | api: +10 (`test_checkins` 9 incl. both sync orders, `test_app_demo` 1). mobile: 7 (node:test). web: +3 (`app-links`). New CI job `mobile` (typecheck + tests) |
| Not done by Claude | No Expo account exists yet, so there is no APK and no Expo Go link. Everything is ready up to `eas build`; the steps are in the M7 PR |

## What worked

**Reusing the online door's one atomic step.** The online check-in already stamped a ticket with `UPDATE ... WHERE checked_in_at IS NULL`. Offline sync runs the same statement, one transaction per scan. "Who was first" then needs no clock and no merge logic: the first commit wins, the rest see zero rows. Online and offline scans of the same ticket reconcile with no extra code.

**Hashing the tokens in the list.** The phone only needs to recognise a QR, not mint one, so the list carries `sha512(token)[:16]`. A list copied off a lost phone opens no doors. That took one function on each side and a cross-language test vector.

**Signing the payload string, not a JSON object.** The server signs the exact bytes it sends and the phone verifies those bytes before parsing. No canonical-JSON problem, and the same check runs every time the list is read back from SQLite.

**Keeping the logic pure.** `mobile/src/scan/core.ts` has no React Native imports, so Node runs it for the unit tests and for `scripts/two-scanners.ts`, which replays two phones against a real local api.

## What did not / limits

- **Two phones can each let one ticket in while both are offline.** No offline design can stop that; this one makes it visible (the flagged list, with the seat and who was first) and counts it once.
- **A ticket refunded while a phone is offline is let in**, then shows as `rejected` in the flagged list.
- **The demo owner can't scan or download lists** (view-only, as on the web), so recruiters see the scanner through the video and the replay script, not hands-on.
- **Email sign-in is still off on production** (no SMTP), so only the demo buttons work in the app until SMTP is set.
- **Not tested on a physical phone by Claude.** The camera, haptics and SQLite paths were checked in `expo start --web` with headless Chrome (API requests cut to simulate the outage), plus the api and unit tests. The two-phone recording is Viraj's (`docs/demo-offline-scan.md`).
- **Two payout tests fail on `main` since Monday 30 Nov** (`test_money::test_statement_is_sales_minus_fee_to_the_paisa`, `test_review_v3::test_refund_after_payout_is_clawed_back_to_the_paisa`). They are date-dependent, not caused by v4, and they make the api CI job red on every PR until fixed.

## Metrics

| | |
|---|---|
| Online scan, local api | 20 sequential `POST /checkin` in 2.9 s, far inside "20 scans a minute" |
| Duplicate across two offline phones | 1 confirmed + 1 duplicate_flagged in both sync orders; counted once (CI) |
| Re-sent batch | same answers, no new rows, count unchanged (CI) |
| Four simultaneous syncs of one ticket | admitted once (CI) |

## What's next (not planned)
Push the flagged list to the other phones live; let a phone hand its saved list to another over a QR when neither has signal (the signature already makes that safe); M3 offline wallet if a second recruiter-visible piece is wanted.
