# Two-tier data: each rider's own book, and insights across riders

Status: **design, not built.** Built on the PostgreSQL storage in `postgres.md`. The schema changes below are
migration **10** (both databases).

## 1. Where things stand

Today there is one tier. Every table belongs to one rider (`user_id`), and every insight Munshi gives is
computed from that rider's own rows at the moment they ask:

| Table | Holds | Tier |
|---|---|---|
| `users` | the rider, their language, their state | rider |
| `transactions` | income, expenses, savings; with area and shift when known | rider |
| `messages` | each exchange, for context and audit | rider |
| `pending` | what is waiting for the rider's "haan" | rider |
| `targets` | daily target history | rider |
| `presence` | where and when the app was used (opt-in location) | rider |

So Munshi can say "your best shift is Dinner", but not "riders in Koramangala usually make ₹X on a dinner
shift". The second needs data from many riders, summarised.

## 2. The two tiers

```
 Tier 1: per rider (live)                        Tier 2: global (derived, refreshed)
 users, transactions, messages, ...   ------->   global_insights        summaries across riders
 written on every message             refresh    global_refresh_runs    when each refresh ran, and how
 read only for that rider              (nightly,  NO user_id anywhere in tier 2
                                        or on demand)
```

- **Tier 1 stays the source of truth.** Nothing changes for how a rider's own book is written or read.
- **Tier 2 is derived.** It can be deleted and rebuilt from tier 1 at any time, so it needs no backup and no
  migration of its contents, only of its shape.
- **It is refreshed, not updated live.** Recomputing summaries on every message would slow every reply; a rider
  does not need city-wide numbers to the minute. A refresh runs nightly at 02:30 IST, and can be started by hand
  at any time (section 6).
- **One direction only.** Tier 2 is computed from tier 1; nothing in tier 2 points back to a rider.

## 3. Privacy rules (enforced by the refresh, tested)

Tier 2 must never let anyone work out one rider's earnings.

1. **Consent.** Only riders who said yes are counted. Munshi asks once, in plain words: "Kya aapki kamai,
   bina naam ke, doosre riders ke average mein gine? Isse sabko pata chalega kis area aur shift mein zyada
   kamai hai." Stored on `users`; "nahi" is respected and can be changed any time.
2. **At least 5 riders per number.** A summary row is published only if at least 5 different riders
   contributed to it (`MIN_RIDERS = 5`). Smaller groups are dropped, not shown with a warning.
3. **No identifiers.** Tier 2 has no `user_id`, no message text, no coordinates; only city, area, shift,
   weekday and app names.
4. **Rounded.** Amounts are rounded to the nearest ₹10.
5. **Real entries only.** Sample (demo) rows (`source = 'demo'`) are never counted.

## 4. Schema changes: migration 10

### 4.1 `users`: consent (new columns)

| Column | Type | Meaning |
|---|---|---|
| `share_insights` | `BOOLEAN` (SQLite `INTEGER` 0/1), NULL by default | NULL = not asked yet, true = yes, false = no |
| `share_insights_at` | `TIMESTAMPTZ` (SQLite `TEXT`) | when they answered, for the record |

### 4.2 `global_insights` (new table)

One row per **week x place x slice x measure**. A dimension that is not narrowed holds `'*'` ("all"), not NULL,
so the unique key works the same in both databases.

| Column | Type | Example | Meaning |
|---|---|---|---|
| `id` | identity | | |
| `week_start` | `DATE` | 2026-12-07 | the Monday of the week summarised |
| `city` | `TEXT NOT NULL` | Bengaluru | always narrowed: cities are never mixed |
| `area` | `TEXT NOT NULL` | Koramangala or `*` | |
| `shift` | `TEXT NOT NULL` | Dinner or `*` | the fixed bands from `app/core/places.py` |
| `weekday` | `TEXT NOT NULL` | Saturday or `*` | |
| `platform` | `TEXT NOT NULL` | Swiggy or `*` | |
| `measure` | `TEXT NOT NULL` | `income_per_day` | v1: income per rider-day; later `income_per_hour` (section 7) |
| `riders` | `INTEGER NOT NULL` | 12 | different riders behind the row; always >= 5 |
| `samples` | `INTEGER NOT NULL` | 41 | rider-days counted |
| `p25`, `median`, `p75` | `NUMERIC(12,2)` | 820, 1050, 1340 | the middle half of riders, and the typical rider |
| `computed_at` | `TIMESTAMPTZ` | | which refresh wrote it |

Unique key: `(week_start, city, area, shift, weekday, platform, measure)`. Index: `(city, measure, week_start)`.

The median and quartiles, not the average: one rider's ₹6,000 festival day would pull an average far from what
a typical rider makes.

**Which combinations are computed** (not every possible one, to keep the table small and each row well filled):

| View | city | area | shift | weekday | platform |
|---|---|---|---|---|---|
| city overall | yes | `*` | `*` | `*` | `*` |
| by shift | yes | `*` | yes | `*` | `*` |
| by area | yes | yes | `*` | `*` | `*` |
| area x shift | yes | yes | yes | `*` | `*` |
| by weekday | yes | `*` | `*` | yes | `*` |
| by app | yes | `*` | `*` | `*` | yes |

Kept for 12 weeks; older rows are deleted by the refresh.

### 4.3 `global_refresh_runs` (new table)

| Column | Type | Meaning |
|---|---|---|
| `id` | identity | |
| `started_at`, `finished_at` | `TIMESTAMPTZ` | |
| `status` | `TEXT` | `ok` or `failed` |
| `riders_counted` | `INTEGER` | consenting riders with real entries in the window |
| `rows_written`, `rows_suppressed` | `INTEGER` | published rows, and rows dropped for having < 5 riders |
| `error` | `TEXT` | why it failed |

### 4.4 Both databases

As every schema change: number 10 in `db.MIGRATIONS` (SQLite: `ALTER TABLE users ADD COLUMN ...`,
`CREATE TABLE ...`) **and** in `pg.MIGRATIONS` (PostgreSQL types above). `tests/test_postgres.py` already fails if
the two versions differ.

## 5. How a refresh works

`app/core/global_insights.py`, `refresh(conn, today)`:

1. Read, from tier 1, one row per **rider-day-place**: city and area (from the entry, or the rider's presence that
   day), shift, weekday, platform, and the income. Only consenting riders, only `source IS NULL`, last 12
   weeks. Plain `GROUP BY` SQL that runs on both databases.
2. In Python, for each view and week, group those rows; keep groups with >= 5 riders; compute p25, median, p75;
   round to ₹10.
3. In **one transaction**: delete the window's old rows, insert the new ones, record the run. Readers see either
   the old numbers or the new ones, never half of each.

At today's scale (hundreds of riders) this takes well under a second. Past roughly 100,000 rider-days a week it
should move into SQL (Postgres `percentile_cont` and a materialized view refreshed with
`REFRESH MATERIALIZED VIEW CONCURRENTLY`), keeping the same table shape for readers.

**Considered and not chosen now:** a Postgres materialized view from the start. It is the textbook tool, but it
is Postgres-only, so local runs and most tests (SQLite) could not cover it, and the privacy rules are clearer and
easier to test in Python.

## 6. When it runs

- **Nightly:** a GitHub Actions workflow on a schedule (02:30 IST) runs `scripts/refresh_global.py` against the
  database. It needs `DATABASE_URL` as a GitHub **secret** too (Settings, Secrets and variables, Actions), in
  addition to the Space's.
- **On demand ("at will"):** the same workflow has a "Run workflow" button (`workflow_dispatch`), and the script
  runs locally with `DATABASE_URL` in `.env`.
- Not inside the app: the free Space sleeps when idle, so a timer in the app would not fire reliably.

## 7. How riders see it

- A new `analyze` comparison, for example "mere area mein log kitna kamate hain" or "dinner shift mein baaki
  riders kitna kamate hain": Munshi reads tier 2 for the rider's city (and area, shift), and their own number
  from tier 1, and the model words both under the usual number guard: "Koramangala mein dinner shift ka typical
  rider ₹1,050 kamata hai; aap ₹1,240."
- If no row passes the 5-rider rule, Munshi says so ("abhi itne riders nahi hain"), never a guess.
- **Income per hour** becomes a measure once work sessions exist (`sessions.md` on `claude/rider-data`): same
  table, `measure = 'income_per_hour'`. Until then, area and shift come from when and where entries were
  logged, a known limit already noted in `location-time.md`.

## 8. Tests to write with it

- A group of 4 riders is never published; 5 is.
- A rider who said no, or was never asked, is not counted; nor are sample rows.
- No column of tier 2 can hold a rider id (schema test).
- A refresh is atomic: a failure half way leaves the previous numbers in place and records `failed`.
- The same refresh on SQLite and on Postgres gives the same rows.
- Migration 10 on both databases, and the version check.

## 9. Order of work

1. Migration 10 and the consent question (asked once, stored).
2. `global_insights.refresh` and its tests; the script; the scheduled workflow.
3. The rider-facing comparison in `analyze`.
4. Later: `income_per_hour` from sessions.

Before step 3 is worth shipping, the pilot needs enough consenting riders in one city (at least 5 per area and
shift for the most useful rows).
