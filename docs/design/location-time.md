# Location and time from the app

**Goal:** Munshi knows *where* and *when* a rider is using it without the rider saying it. The details come from the phone the app runs on, and are stored with every message, ready for insights later.

## What the app sends

| With every message | Only with "Share location" on |
|---|---|
| `device_time`: the phone's clock (ISO 8601) | `lat`, `lon`: the phone's position |
| `device_tz`: its time zone (`Asia/Kolkata`) | `accuracy_m`: how precise the fix is |
| | `fix_time`: when the fix was taken (phone clock, ms) |

- **"Share location" is off until the rider turns it on.** The browser then asks for permission.
  - The choice is remembered on that phone.
  - If permission is refused, sharing switches off, the page says so, and Munshi works as before.
- **While sharing is on and the page is open,** the page also sends a light ping to `POST /location` when the rider has moved about 300 m, or every 10 minutes. A working day then has points between messages.
- **Under the mic,** the page shows "Near Koramangala, Bengaluru · Dinner shift" and a **Forget my places** button.

## What the server does (`app/core/presence.py`)

1. **Checks the location:**
   - real coordinates (not 0,0);
   - accuracy at most 5 km;
   - a fix no older than 15 minutes by the phone's own clock.

   A bad location is ignored with a warning (`location_ignored: ...`). It never blocks the message.
2. **Names the place offline** (`app/core/places.py`). No coordinates are sent to any map service.
   - **City and state:** about 45 cities. The state also updates the rider's region, so knowledge-base answers about state laws fit where they work. A region the app sends explicitly wins.
   - **Area:** named localities in Bengaluru, Delhi, Hyderabad and Chennai, within 2.5 km of a locality's centre. A fix less precise than 1.5 km gets a city only.
   - **Cell:** a ~1 km grid square, a stable key for places with no name yet.
   - **Shift:** from the server's IST time: Morning 6–11, Lunch 11–3, Afternoon 3–6, Dinner 6–11, Late night 11pm–6am. These are the same bands as the sessions design.
3. **Stores one `presence` row** (migration 8) for every message, with or without location, and for each kept ping. Message rows are linked to the message.

| Column | Meaning |
|---|---|
| `at`, `day`, `minute` | the server's time (IST); `day` is the ledger's day; `minute` gives the shift |
| `kind` | `message` or `ping` |
| `lat`, `lon` | rounded to 3 decimals, about 110 m; NULL without sharing |
| `accuracy_m`, `cell`, `city`, `area`, `region` | the fix's precision, and the named place |
| `device_time`, `device_tz` | the phone's clock, kept as given |
| `message_id`, `source` | the linked message; `demo` for sample rows |

### Why the server's clock is the time of record

A phone's clock can be wrong, or changed by hand. The ledger and the shift use the server's IST time. The phone's time is kept for two jobs:
- checking that a location fix is fresh;
- auditing, for example spotting a phone whose clock is far off.

## Privacy

- **Off by default,** and on only with the rider's choice and the browser's permission.
- **Coarse:** about 110 m is stored, which is enough for an area, not a doorstep.
- **No third parties:** places are named offline.
- **Limited:**
  - rows older than 120 days are deleted;
  - pings from the same spot within 2 minutes are dropped;
  - at most 400 rows per rider per day;
  - a ping cannot create a rider.
- **Forgettable:** "Forget my places" (`POST /location/forget`) deletes pings and clears the location of every message row. Message times stay, since they hold no place.

## What this enables next (not built here)

These rows are the raw material for:
- "which area pays best" and "which shift pays best";
- "move or stay";
- the sessions design (start and stop a work session without saying where).

Two limits to design around:
- **Riders often log at the end of the day, often at home.** The place of a message is not always where the money was earned. Home will need to be recognised and left out.
- **A web page cannot track in the background.** Points exist only while Munshi is open. Background tracking needs a native app.
