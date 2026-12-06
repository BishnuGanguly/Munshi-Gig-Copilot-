# Work sessions: design

Status: agreed direction, not built yet. Branch: `claude/rider-data`.

A **session** is one stretch of work in one area on a fixed set of apps: "HSR, Swiggy + Zomato, 6:10pm to
9:40pm". Sessions give Munshi the hours behind the money, so it can answer in ₹ per hour by platform, area,
day and shift, for one rider (local) and, combined, for all riders (global).

## 1. Three levels

| Level | What it is | Shared by | Holds |
|---|---|---|---|
| **Work day** | One rider's working day. Starts at 4am, so a session past midnight belongs to the day it started | Every session that day | Date, weekday, day type, city, vehicle, day-level costs (fuel, food), target, festival or holiday |
| **Session** | One stretch in one area on one set of apps | — | Area, apps, start, end, breaks, income in that stretch |
| **Shift** | A fixed time band, the same for every rider and every day | Sessions across all days | Morning 6–11, Lunch 11–3, Afternoon 3–6, Dinner 6–11, Late night 11pm–6am |

Sessions are stored once. Shifts are not stored on the session: when a session closes, it is cut into **shift
slices** (6:10–9:40pm is all Dinner; 4:30–8pm is 1h30 Afternoon + 2h Dinner), and every statistic is built from
slices. That is how "shift" stays common across days while the day's details stay on the work day.

## 2. What a session holds

| Field | Example | Source |
|---|---|---|
| Rider, work day | web-k3x9…, 6 Dec | automatic |
| Area (canonical) | HSR Layout | matched from speech, or one-tap GPS |
| Area as said | "sector 2 wala" | the rider's words, kept |
| How the area was given | spoken / gps / carried over / unknown | automatic |
| Apps on | Swiggy, Zomato | spoken, or the rider's usual apps |
| Start, end | 18:10, 21:40 | time of speaking, or a spoken time |
| How start and end were given | said / inferred / auto-closed | automatic |
| Status | open / closed / auto-closed | automatic |
| Breaks | 19:50–20:05 chai | "chai break", "wapas" |
| Orders (optional) | 9 | "9 order hue" |
| Derived on close | active minutes, shift slices, income, ₹/hour, orders/hour | computed |

Rules: one open session per rider; sessions never overlap; a session longer than 14 hours, or one that ends
before it starts, is not saved without a question.

## 3. Voice flows

Munshi takes the time from the moment the rider speaks, so times rarely need saying. At most one question per
turn; "baad mein" skips it. Session changes are saved straight away and read back ("galat ho to bolo"), because
a yes/no step on every start and stop is too slow on a bike. Money keeps its yes/no confirmation.

| Rider says | Munshi does | Munshi says |
|---|---|---|
| "Duty shuru, HSR mein, Swiggy Zomato" | Opens a session now | "Shuru: HSR, Swiggy aur Zomato, 6:10. All the best!" |
| "Shuru kar raha hoon" (nothing else) | Opens it with the last area and usual apps, then asks once | "Shuru, 6:10. HSR hi ho?" |
| "Ab Koramangala aa gaya" | Closes HSR now, opens Koramangala with the same apps | "Theek, ab Koramangala. HSR mein 1 ghanta 40 minute." |
| "Chai break" / "wapas shuru" | Break start / end | "Break shuru." / "Wapas, 15 minute ka break." |
| "₹80 mila" (session open, one app) | Income for that app, linked to the session | Usual readback and yes/no |
| "₹80 mila" (two apps on) | Asks which app | "Swiggy ya Zomato?" |
| "Aaj Swiggy se 1400 aaye" (day total) | Income for the work day, not one session; shared out over that day's Swiggy sessions by hours | Usual readback |
| "₹80 mila" (no session open) | Saves the money, then asks once | "Kaam pe ho? Kis area mein?" — the answer opens a session from now |
| "Band kar raha hoon" / "duty off" | Closes the session; day summary | "Aaj 2 session, 6 ghante 50 minute, ₹1,240: ₹182 ghanta. Sabse accha: Koramangala, dinner." |
| "Subah 9 se 1 tak HSR mein Swiggy chalaya" | Adds a closed past session | "Jod diya: HSR, Swiggy, 9 se 1." |
| "HSR nahi, Koramangala tha" | Changes the area of the current or last session | "Badal diya: Koramangala." |
| "6 baje shuru kiya tha" | Changes the start time; 6 means 6pm if it is now evening | "Shuru 6 baje kar diya." |
| "Aaj kitne ghante kaam kiya" | Hours from today's sessions | "5 ghante 30 minute, break chhod ke." |

**Forgotten stop:** a session with no word from the rider for 3 hours is closed at the last thing they said plus
30 minutes and marked *auto-closed*. Next time Munshi asks once: "Kal ka kaam 10:30 baje band maana. Theek?"

**Spoken times:** "6 baje", "saade 6", "paune 7", "shaam 7", "aadha ghanta pehle". A bare hour is read as the
nearest past time that fits (at 7pm, "6" is 6pm).

**Areas:** what the rider says is matched against the city's area list with its other names and common
mishearings ("kormangala", "kora" → Koramangala). The rider's own names ("station wala adda") are learnt once and
mapped to an area. An unmatched name is kept and the area left unknown; Munshi asks "Woh kaunsa area hai?" once.

**Without the language model** (BRAIN=none), simple phrases still work through a word matcher, like yes/no
today: "duty shuru", "duty off", "break", "wapas".

## 4. Tables

Shared reference (the same for everyone):

```
cities        (id, name)
areas         (id, city_id, name, lat, lon)
area_aliases  (area_id, alias)                         -- other names and mishearings
shifts        (id, name, start_min, end_min)           -- minutes from midnight; late night wraps
```

Local, one rider (private; deleted by "meri jagah bhool jao"):

```
riders        user_id, city_id, vehicle, usual_platforms, share_global (0/1)    -- columns on users
rider_places  (user_id, said, area_id)                 -- the rider's own words for an area
work_days     (id, user_id, day, weekday, day_type, city_id, vehicle, started_at, ended_at)
              UNIQUE (user_id, day)
sessions      (id, user_id, work_day_id, area_id, area_said, area_source,
               started_at, ended_at, start_source, end_source, status, orders, created_at)
session_platforms (session_id, platform)
session_events    (id, session_id, kind, at, note)     -- break_start, break_end, moved, note
session_slices    (session_id, shift_id, active_min)   -- derived on close
transactions  + occurred_at, work_day_id, session_id   -- session_id NULL for day-level money
```

Derived (recomputed, never typed in):

```
rider_cell_stats  (user_id, area_id, platform, weekday, shift_id,
                   active_min, income, orders, sessions, updated_at)
global_cell_stats (city_id, area_id, platform, day_type, shift_id,
                   riders, active_min, median_per_hour, p25_per_hour, p75_per_hour,
                   orders_per_hour, window_from, window_to, updated_at)
```

`global_cell_stats` is rebuilt by a job from the `rider_cell_stats` of riders who share: one value per rider
per cell, last 4–8 weeks, kept only with 10+ riders. Day type: Mon–Thu, Fri, Sat, Sun.

**Money and sessions.** Money said during an open session on one app goes to that session. A day total
("aaj Swiggy se 1400") stays on the work day and is shared over that day's sessions on that app by their active
hours, for statistics only; the rider's book keeps the one entry as said. Fuel and food are day-level costs.

**Two apps at once.** Hours are shared: a 3-hour session on Swiggy and Zomato counts 3 hours for the session.
Per-app ₹/hour uses each app's income over the session's hours, and says so ("with both apps on").

## 5. Language-model actions

| Action | Arguments | Saves |
|---|---|---|
| `session` | op: start · move · break · resume · end · correct; area, platforms, at (spoken time) | straight away, with readback |
| `log_past_session` | area, platforms, from, to, day | straight away, with readback |
| `query_summary` | new kind `hours` | — |
| `analyze` | new groups `shift`, `area` | — |

## 6. Build order

1. Reference tables: Bengaluru areas with other names and mishearings; shifts. Area matcher + tests.
2. Work days, sessions, events, slices; time parsing; one-open-session and no-overlap rules; auto-close.
3. Voice: the `session` and `log_past_session` actions, the word matcher, readbacks; money linked to sessions.
4. Hours and ₹/hour in summaries; `analyze` by shift and area; end-of-day summary.
5. Rider and global cell statistics, the 10-rider rule, falling back to broader levels.
6. Page: an "On duty · HSR · 1h 20m" pill with start, break and stop buttons as a non-voice fallback.
7. Sample riders with sessions (the personas, plus the Bengaluru sample built from the dataset) so the demo
   can answer "kaunsa shift best hai" and "kahan zyada milta hai".

Each step comes with tests and stays on the branch until approved.
