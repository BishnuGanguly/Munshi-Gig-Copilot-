# Location and time from the app

**Goal:** Munshi knows *where* and *when* a rider is using it without the rider saying it. The details come from the phone the app runs on, are stored with every message and saved entry, and drive insights by area and shift (see below).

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

## Insights by area and shift

Insights use **shifts** (the fixed bands above), never exact times, and **areas**, never coordinates.

### Tagging each entry
When an entry is saved, it gets the time and place of logging (migration 9 adds `transactions.area` and `.shift`):
- **`shift`:** from the server time of the save. Always known.
- **`area`:** the named area the app reported in the last 15 minutes. None if sharing is off or the area has no name.
- **Today's entries only.** "Kal 1400 mile", said today, was not earned in today's shift or wherever the rider is now, so it gets neither.

### Pattern questions (`analyze`, new groups `area` and `shift`)
- "Kis area mein zyada kamai hoti hai", "kaunsa shift sabse accha hai".
- **Earnings per day worked there, on average:** the total in that area or shift divided by the days it had entries. A place visited often does not look better just for that.
- **Earnings only:** costs like fuel serve the whole day. "After costs" by shift would blame the morning for the day's fuel.
- **Left out:** today (still going), and entries without a tag.
- **Not enough data:** with too few areas, Munshi says to turn on "Share location" and keep logging.

### After every save
The fact sheet the model chooses from gains:
- `logged_in_shift` and `logged_in_area`;
- `today_income_this_shift`;
- the rider's best shift and area over the last 30 days, with their income per day;
- `now_in_best_shift` and `now_in_best_area`.

The prompt tells the model that working in their best shift or area can be worth saying. As always, every number comes from code.

### Sample riders
The four sample riders (Bengaluru, Delhi, Hyderabad, Chennai) have their entries tagged, so the demo shows these insights at once:
- **Areas:** each working day is spent mostly in one of three areas. Busy weekends are more often in the first, which pays best.
- **Shifts:** the bigger earning of the day is in Dinner and the smaller at Lunch.
- **Costs:** fuel is filled in the Morning.

Amounts are exactly as before, because tags use their own random generator.

## Known limits

- **Riders often log at the end of the day, often at home.** An entry's shift and area are when and where it was *logged*. Per-order logging makes them accurate, and end-of-day logging puts the day in Dinner. The facts say so (`based_on`). Home detection and work sessions (start and stop) are the next step.
- **A web page cannot track in the background.** Points exist only while Munshi is open. Background tracking needs a native app.
