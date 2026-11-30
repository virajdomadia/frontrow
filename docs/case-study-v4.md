# Case study draft: the door that works without signal

*Frontrow v4. Draft for virajdomadia.com; Viraj edits and publishes. The video comes from `docs/demo-offline-scan.md`.*

## The problem
A cinema fills most of its seats in the last few minutes before a show. Two ushers scan tickets at the door. The lobby is a concrete box and mobile data drops in and out. A scanner that needs the server for every ticket stalls the queue. A scanner that works offline risks letting the same ticket in twice, once at each lane, and nobody finds out.

## The constraint I set
Offline is fine, but the numbers must stay honest:
- each ticket is counted once, whatever order the phones reconnect in;
- a scan the server hasn't seen is never shown as "in";
- a ticket used twice is surfaced to a person, not silently dropped.

## What I built
- **A signed scan list.** Before the doors open, each phone downloads the show's ticket list. The server signs it with Ed25519; the app has the public key built in and checks it every time it reads the list back from its local database, so an edited list is refused. The list holds a hash of each ticket's QR code, never the code itself, so a list copied off a lost phone can't be turned into tickets.
- **Provisional offline scans.** Offline, the phone hashes the QR, finds it on the list and lets the person in, queuing the scan with an id the phone made. The same phone refuses a second scan of the ticket.
- **Server order decides.** On reconnect, each queued scan becomes its own database transaction, running the same atomic "stamp this ticket if it isn't stamped" step as the online scanner. The first scan to commit is confirmed; any later one is flagged as a duplicate. No clocks, no merging. A batch re-sent after a lost answer returns the same answers and changes nothing.
- **An honest counter.** The door shows "in, confirmed" and "pending sync" side by side, and a flagged list with the seat, which phone, and when the ticket was first let in.

## How I know it works
- A test runs two offline scanners on one ticket and syncs them **in both orders**: one confirmed, one flagged, counted once. Re-sending both batches changes nothing. Four phones syncing the same ticket at the same instant admit it once. An online scan and an offline scan of the same ticket reconcile both ways.
- On the phone side, tests prove the hash and the signature match the server byte for byte, a tampered list is refused, and pending is never counted as confirmed.
- A replay script runs two simulated phones against the real api using the app's own logic, and the video shows two real phones doing it in airplane mode.

## Try it
Open the app, tap **Demo theatre owner**, then **Door**. Eight demo tickets sit above the camera: scan them with a second phone, or tap Scan. Scan one twice and it says "Already checked in". Turn on airplane mode and keep scanning: the counter shows "pending sync" until the signal is back. The demo tickets live in a sandbox business with its own show, walled off from real cinemas, tickets and money, and it resets itself after 15 idle minutes.

## What I'd do differently, and what I left out
I first cut the plan to the door alone, then built the rest of the app on top: customers book on the same live seat map as the website (its pure seat-map code is shared, not ported), keep their tickets offline and get push. The honest limit stays: two offline phones can each let one ticket in. No offline design prevents that; this one makes it visible and counts it once.

**Stack:** Expo (React Native) · SQLite on the phone · FastAPI · Postgres · Ed25519 (`cryptography` on the server, `tweetnacl` on the phone) · Expo push.
