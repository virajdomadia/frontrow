# Demo script: two phones, no signal, one ticket

A 60 to 90 second video for the case study. Two phones scan tickets at a door with the network off. Both let the same ticket in. When they come back online the server counts it once and flags the second scan.

You need two Android phones with Expo Go (or the APK), a laptop, and a second screen or a printout to show the QR codes. Record the phones with a third phone, or screen-record both and cut them side by side.

## 0. Before recording (about 10 minutes)

**Option A: local api (works today, no email or Expo account needed)**
1. Laptop and both phones on the same wifi. Find the laptop's LAN address (`ipconfig`, e.g. `192.168.1.10`).
2. api, from `api/`:
   ```
   uv run alembic upgrade head && uv run python -m app.seed
   uv run uvicorn app.main:app --host 0.0.0.0 --port 8002
   ```
3. Door tickets and an usher account, from `api/` (local databases only; it refuses any other):
   ```
   uv run python -m scripts.rehearsal --api http://localhost:8002 --out ../rehearsal.json --count 6
   ```
   This adds `usher@rehearsal.example` as an owner of the seeded Orbit Cinemas and sells 6 counter tickets for Orbit's next show. `rehearsal.json` holds their QR tokens.
4. Show the QR codes: open the web app (`cd web && pnpm dev`), sign in at `/business` as `usher@rehearsal.example` (the code is printed in the api log), open the show under Today, and its counter sale shows the tickets' QRs. Or paste each `qr_token` from `rehearsal.json` into any QR generator and print them.
5. The app, from `mobile/`: `.env.local` with `EXPO_PUBLIC_API_URL=http://192.168.1.10:8002`, then `npx expo start`. Scan the terminal QR with Expo Go on **both** phones.
6. On both phones, sign in as `usher@rehearsal.example` (a code each; they're in the api log), open **Door** and pick the rehearsal show. Each phone says **Offline list saved at HH:MM, N tickets**.

**Option C: the demo door (no account, no local api; once v4 is deployed)**
1. Both phones: open the app, tap **Demo theatre owner**, then **Door**. Both show the same demo show and eight demo tickets, and each saves its offline list. If a demo ticket is already in, tap **Reset the demo door** once.
2. For the QR codes, open the app on a third phone (or `npx expo start --web` on a laptop) as the demo owner: its Door shows the same demo tickets' QR codes, large enough to scan.
3. Record the shot list below with demo ticket A1 as "ticket 1". It works the same, and nobody needs a cinema account.

**Option B: the live site** (once SMTP and `SCAN_LIST_SIGNING_KEY` are set and the APK is built). The same steps, with a real cinema account and a counter sale on the live site for the QR codes.

## 1. Shot list

| # | Shot | Say (or caption) |
|---|---|---|
| 1 | Both phones on Door, **Online**, the counter at 0 in | "Two ushers, one door. Each phone has downloaded tonight's signed ticket list." |
| 2 | Swipe down, turn on **airplane mode** on both. The pill turns **Offline** | "The lobby loses signal." |
| 3 | Phone A scans ticket 1 → green **Let in: N1**, "offline: pending sync". The counter shows **1 pending sync** | "The phone checks the ticket against its signed list: valid, so it's let in, and queued." |
| 4 | Phone A scans ticket 1 again → red **Already scanned on this phone** | "The same phone won't take it twice." |
| 5 | Hand the same ticket to phone B → green **Let in: N1**, 1 pending | "But phone B can't know. Someone shows the same ticket at the next lane." |
| 6 | Phone B scans tickets 2 and 3 → two more pending. Close-up of the counter: **0 in, confirmed / 3 pending sync** | "Pending is never counted as confirmed." |
| 7 | Airplane mode off on phone B first. Within seconds: **3 in, confirmed / 0 pending** | "Phone B syncs first. The server takes each scan in its own transaction." |
| 8 | Airplane mode off on phone A. Its counter shows **3 in, confirmed**; **Flagged** lists **N1, scanned twice, first in at HH:MM, phone-xxxx** | "Phone A's scan of N1 arrives second, so it's flagged, not counted. Someone checks seat N1." |
| 9 | Optional: on the laptop, run the phone-free replay (below) and show the output | "Same result whichever phone syncs first; a re-sent batch changes nothing. Both are tests in CI." |

Tips: turn the phones' brightness up and haptics on (each result buzzes). Keep the QR codes large. A good take is under 90 seconds; cut the waits.

## 2. The same thing without phones

From `mobile/`, against the local api and `rehearsal.json` from step 0:
```
node scripts/two-scanners.ts ../rehearsal.json
```
It downloads and verifies the list twice (an edited copy is refused), lets the same ticket in on two simulated offline phones, syncs B then A, re-sends B's batch, and prints the counters and the flagged list, using the app's own `src/scan/core.ts`.

## 3. If something looks wrong
- **"No offline list"**: the phone was never online on that show. Go online, open Door, pick the show.
- **"The scan list didn't verify"**: the app was built with a different `EXPO_PUBLIC_SCAN_LIST_KEY` than the api's `SCAN_LIST_SIGNING_KEY`. For the local api, leave both unset (development key).
- **Codes don't arrive**: locally they're in the api log, and only one code a minute per email.
- **The demo door shows tickets already in**: another visitor used it in the last 15 minutes. Tap Reset the demo door.
- **The phone can't reach the api**: same wifi, `--host 0.0.0.0`, and Windows Firewall allowing Python on private networks.
