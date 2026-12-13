# Munshi: deck content for evaluation round 1

13 slides, built around the four areas the jury scores (25% each). Each slide has a headline (its one
message), what goes on it, and one line to say.

1. Title
2. Area 1: our users, and the pain
3. Area 1: the opportunity
4. Area 2: how riders manage today
5. Area 2: why riders switch, and why voice first
6. Area 2: why it's hard to copy, and how we grow
7. Area 3: how it works, on Sarvam AI
8. Area 3: how the AI touches the rider's data (three fenced paths, on Postgres)
9. Area 3: knowledge with sources (our RAG pipeline)
10. Area 3: guardrails
11. Area 3: the interface (screenshot)
12. Area 4: risks and fallbacks
13. Area 4: what we don't know yet, and close

---

## 1. Title

**Munshi: the rider's voice accountant**

A voice money assistant for gig riders. Know your real income. Earn more from every hour. Get help when something goes wrong.

Live demo · Code

> Say: "Riders work 60-hour weeks and spend about half of what they earn on running the vehicle. Most never
> find out what they really keep. Munshi tells them, without them touching the phone."

---

# Problem and market opportunity

## 2. Our users, and what it costs them

**Headline: India's gig riders earn all day, but never know what they really kept.**

**Our users: riders paid per trip, with their hands busy all day.**

| Kind of rider | Apps | What weighs on their money |
|---|---|---|
| **Food delivery** (where we start) | Swiggy, Zomato | Fuel every day, incentives and penalties, lunch and dinner rushes |
| **Quick commerce** | Blinkit, Zepto | Many short trips from dark stores; charging or fuel |
| **Bike taxi** | Rapido, Uber Moto | Commission per ride, long waits, peak hours |
| **Cab** | Uber, Ola | Bigger amounts: CNG, tolls, car EMI |

**What they share:**
- On the road 10–11 hours a day, phone mounted, hands on the handlebar or wheel.
- Paid by 2–3 apps at once, in cash and UPI.
- Speak Hindi, Hinglish or their own language more easily than they type English.

**Where we start:** two-wheeler food and quick-commerce riders in big cities. They are the busiest hands, carry
the heaviest running costs, and gather in the same places (restaurant clusters, dark stores).

**The pain, every day:**
1. **No view of their real income.** Fuel, EMI, penalties and recharges take **about half** of what they earn. No app adds
   it up, so the rider can't tell a good day from a busy one.
2. **The empty ride home.** A late-night order takes them far from home, into an area with no orders back.
   They ride home empty and lose the fuel and the hour, with no way to judge the trip before accepting it.
3. **Help they don't know about.** Accident insurance for ₹20 a year, free treatment after a road accident,
   health cover, what to do after a theft. It all exists, but nobody tells them, in their language, when they
   need it.

**Why it stays unsolved:** typing expenses into an app, in English, at a traffic signal, never happens.

> Say: "Ravi delivers for Swiggy and Zomato in Bengaluru. At 11 pm an order takes him 12 km out, and he rides
> back empty. At month end he can't say what he actually kept."

*Sources: Dvara Research diary study (as reported by NCAER), where running costs were about 53% of gross;
IDinsight on hours worked.*

## 3. The opportunity

**Headline: Millions of riders, and no tool built for them.**

- **12 million** gig workers in India today, heading to **23.5 million** by 2029–30.
- **About 6 million** of them are active delivery and ride-hailing workers: our first market.
- **The same need** exists among auto drivers, street vendors and other daily-paid workers: the next market.
- **For each rider:** making their monthly running costs visible, which is about half of what they earn.

> Say: "Every rider's phone already tells them their gross. Nobody tells them their net."

*Sources: Government of India estimates, cited in the Economic Survey 2025–26; Redseer.*

---

# Competitive edge and adoption potential

## 4. How riders manage today

**Headline: Today the hisaab is in the rider's head, or nowhere.**

| What they use | What it misses |
|---|---|
| **Memory or a notebook** | No totals, no costs, forgotten by evening |
| **A phone calculator**, adding up each app's payout | Typed by hand, nothing saved, costs not taken off |
| **Each app's earnings screen** | One app only, and gross only: no fuel, EMI or penalties |
| **Expense apps that read bank SMS** | Miss cash; English; nothing on earnings per app |
| **Voice assistants and chatbots** | Keep no record of the rider's money; can make numbers up |

**Our real competitor is the habit of not tracking.** No product we know of brings together all apps, cash and
costs, by voice, in Indian languages, for gig riders.

## 5. Why riders switch, and why voice first

**Headline: Speak once, hear what you really kept.**

**Why they switch:**
- **One sentence, done.** "aaj Swiggy se 1400 aaye aur petrol 250 ka dala" saves both.
- **The answer they never had,** after every entry: "₹1,150 bache. Target ke liye ₹100 aur."
- **Ask anything about their own money:** "kaunsa din sabse accha tha?", "is hafte petrol pe kitna gaya?"
- **Where to work, from their GPS:** "Whitefield kitna door hai, jaana worth hai?" Munshi knows where the rider
  is from the phone's GPS, gives the real road distance and time, and says what *they* earned a day in that area
  over the last 30 days against their usual day. They can skip the far trip that ends in an empty ride home.
  "Main kahan hoon?" names the spot they are at. No maps app can say this, because only Munshi has their book.
- **Help when it matters:** "accident ho gaya" → "call 112 or 108 first", then the free treatment they're
  entitled to. Government schemes, with the source named.
- **Free for riders.**

**Why voice first is required, not a nice extra:**
- **The money moves while they ride.** Earnings and costs happen on the road: a payout between orders, fuel at a
  pump. A typed app gets opened at night, if ever, and the day is forgotten by then. Voice captures it in the
  moment.
- **Safety.** Hands are on the handlebar and eyes on the road. Typing at a signal is unsafe. Speaking to a mounted
  phone, and listening to the answer, is not.
- **Language, not literacy.** Riders speak Hindi, Bengali, Tamil or Hinglish easily, but forms and menus are in
  English. With voice, the language barrier disappears.
- **Speed.** One sentence ("1400 Swiggy se, 250 petrol") replaces several form fields. A habit has to take
  seconds to last.
- **Answers they can hear.** The reply is spoken ("₹1,150 bache"), so the rider never has to look at a screen
  while riding.
- **Hands-free from start to finish:** one tap opens the conversation, Munshi listens for "haan" itself and
  speaks every reply.

## 6. Why it's hard to copy, and how we grow

**Headline: Trust, data and the rider hub.**

**Hard to copy:**
- **Trust.** Nothing is saved without "haan". Every number the rider hears comes from their own records,
  computed by our code and never invented by the AI. With money, one wrong number loses a user, and we built
  against exactly that.
- **Data that grows with every rider.** Each rider's history makes their own answers sharper. Across many
  riders (anonymised, by area), a **new rider, or one entering an unfamiliar area,** can hear what riders like
  them earn there, at that hour, and whether orders come back from it. A copy starting from zero can't match
  that.
- **Checked knowledge.** Schemes, laws and emergency steps come only from official sources, and the sources
  are re-checked automatically.

**How we grow:**
- **Go where riders wait:** restaurant clusters, dark stores, hubs. A phone that talks back is a 30-second demo.
- **Word of mouth** at the hub, plus a voice referral: "apne dost ko bhejo".
- **Partners:** fleet and EV-rental operators offering Munshi to their riders.
- **Start with a pilot in two cities,** and let real usage, not guesses, set our targets.

**Why the platforms gain too:** captains who know what they keep, avoid empty rides and get their benefits are
happier. Happier captains stay longer and work more peak hours, which means more orders served and more revenue
for the platforms. Munshi is on their side, not against them.

---

# Technical depth and relevance

## 7. How it works, on Sarvam AI

**Headline: The AI understands and speaks. Our code decides what is true.**

**Our AI provider: Sarvam AI**, built for Indian languages:
- **Speech to text**, in 10 Indian languages and English.
- **Language model:** It chooses what the rider wants through tool calling, and words each reply
  in the rider's language.
- **Text to speech**, in a natural Indian voice, with an automatic fallback voice.

**Our maps provider: Geoapify** (OpenStreetMap data), for place search, road distance and time, and naming
where the rider is.

**GPS-aware, built in:**
- **Where the rider is:** the phone's GPS (opt-in "Share location"), rounded to about 110 m.
- **Areas and shifts, offline:** our code turns each point into a city, a named locality ("Koramangala") and a
  shift, with no map service called. So every entry knows *where and when* it was earned, without the rider
  saying it.
- **"How far is X":** a spoken place name ("madapur", misheard) is matched to our list of localities first,
  then searched near the rider with Geoapify. Our code calculates the road distance and time, or a straight-line
  distance if the route fails.
- **"Is it worth going":** our code compares the rider's own earnings in that area with their usual day.
- **State-aware help:** the city tells the knowledge base which state's laws apply (slide 9).

```
New rider    →  signs up by voice: name, city, apps. No form.

Rider speaks →  Sarvam AI: speech to text
             →  OUR CODE: cleans up numbers ("5 sau", "2 lakh", "3k", Indian digits); hears "haan" / "nahi" itself
             →  Sarvam AI: picks ONE of 12 actions and fills it in (tool calling)
             →  OUR CODE: validates it, computes every rupee, reads it back
             →  GUARDRAILS: check the reply before the rider hears it (slide 10)
             →  Sarvam AI: words the reply in the rider's language and script
             →  Sarvam AI: speaks it
```

**The 12 actions:**
- log money;
- correct, delete or change entries;
- summaries;
- best app, day, area or shift;
- a tip;
- set a target and track progress;
- how far a place is;
- **ask anything**;
- help.

## 8. How the AI touches the rider's data: three fenced paths, on Postgres

**Headline: The AI never writes to the database and never calculates a number we say.**

**Database: PostgreSQL** in production, with SQLite for local development.
- Every query is filtered by rider: one rider's records are never visible to another.
- Versioned schema migrations, applied safely at start-up.

**Path 1: Fixed actions.** For known requests (log, summaries, targets, best app or area), the AI only fills in
the action's fields. Our code validates them and does every calculation.

**Path 2: Free questions, when no action fits.** For questions no action covers ("which weekday did I earn most
after costs?", "how much did I spend on food in November?"), Sarvam AI writes **one SQL query**. It runs inside a
sandbox:
- on a **private, read-only copy** of only this rider's records, never the live database;
- **reads only:** a database authorizer blocks any write, schema change or file access;
- **one statement,** a **1-second time limit**, and **at most 25 rows** back;
- **self-repair:** if the query fails, the AI sees the error and gets one more try;
- **checked results:** a query that wrongly limits itself to today, or skips a row, is caught and re-asked;
- the AI then explains the result, and the number guard (slide 10) still applies.

**Path 3: Changes to older or several entries.** "kal ki Zomato 610 wali entry 650 karo": Sarvam AI writes one
UPDATE or DELETE, which:
- runs first as a **dry run on a copy**, where only editable fields can change and nothing can be added;
- has every changed row **validated** (amount range, type, category, app, no future dates; at most 20 rows);
- is **read back** to the rider ("₹610 → ₹650, sahi hai?");
- is applied only after **"haan"**, by entry, all or nothing, and only if the entries haven't changed since;
- has a **fallback:** if the AI's statement fails, the entry is found from the rider's own words (app, day, old
  amount).

## 9. Knowledge with sources: our RAG pipeline

**Headline: Answers on schemes, laws and emergencies come only from official documents, or not at all.**

**The documents:** 16 articles, written from official sources (PIB, ministries, state acts). They cover:
- e-Shram, Ayushman health cover, accident and life insurance, pension;
- the Karnataka and Rajasthan gig-worker laws and the Social Security Code;
- emergencies: 112 / 108, road-accident treatment (PM-RAHAT), Good Samaritan protection, police and FIR, the
  Women Helpline;
- heat safety and online fraud.

**Retrieval (built by us):**
1. **Two searches, merged:** whole-word search (BM25), plus a search on 3-letter pieces of words, so misheard
   words still match ("ishram" finds e-Shram). The two rankings are merged with **Reciprocal Rank Fusion**.
2. **Relevance gate:** a passage is used only if it covers enough of the question. Otherwise Munshi says it
   doesn't know, instead of answering from the wrong passage.
3. **Query rewrite:** a question in Tamil, Bengali or another script that finds nothing is rewritten by the AI
   into an English search query and searched again.
4. **Follow-ups:** "aur documents kya chahiye?" is resolved using the conversation ("e-Shram documents").
5. **Right state, still current:** state laws apply only to riders in that state. An article past its review
   date is never used.

**Answer (grounded generation):** Sarvam AI answers **only from the passages it is given**, in the rider's
language, and names its source. The answer is **rejected** if it:
- cites no passage, or one it wasn't given;
- states a number not in the passages;
- names a scheme the passages don't mention;
- is in the wrong language.

**Emergencies:** "Call 112 or 108" is always ranked first. If the AI's answer fails a check, the checked passage
itself is spoken, translated into the rider's language. An emergency never gets "I don't know".

**Kept current:** an automatic job re-reads every source page each month and flags any article whose facts are
no longer on it.

## 10. Guardrails: what the rider never hears

**Headline: Every reply passes our checks before it is spoken.**

| Guardrail | What it stops |
|---|---|
| **Read back, then "haan"** | Nothing is saved, changed or deleted without the rider's spoken yes |
| **Number guard** | A reply or an action with an amount the rider never said, or that isn't in their records |
| **Code computes every figure** | The AI doing arithmetic; it only words what our code calculated |
| **"Say what was kept"** | A reply that states income but leaves out what was left after costs, or the gap to the target |
| **Fenced data access** | Writes from free questions; changes without a dry run; one rider seeing another's records |
| **Source check on knowledge** | Uncited answers, numbers or scheme names not in the source, and out-of-date articles |
| **Emergency first** | Anything other than "call 112 / 108" first, or "I don't know", in an emergency |
| **Right language and script** | A Tamil question answered in Hindi, or Hinglish answered in Devanagari |
| **Answers checked against the question** | "Total so far" answered with today only; a "what can you do" answer that leaves features out |
| **Self-repair, then a safe fallback** | A failed query or change gets one guided retry; a slow or failing AI call gets a fixed safe reply, never a crash |
| **"haan" and "nahi" heard by our code** | A simple yes or no misread by the AI |
| **Location only when needed** | Position sent to the maps provider only for a place question, rounded to ~110 m; a stale fix (over 30 min) is not used as "where you are"; a far-away match (over 50 km) is refused |
| **Time limits** | A rider waiting too long: each step has a time budget and falls back in time |

---

# Risks and challenges

## 12. Risks, and our fallback for each

**Headline: We built the fallbacks before we needed them.**

| Risk | Fallback |
|---|---|
| **Speech mistakes** (traffic noise, "610" heard as "650") | Every entry is read back and saved only after "haan"; any entry can be fixed by voice |
| **The AI gets a number or a fact wrong** | Our code computes every figure; answers with numbers the rider didn't say are blocked; scheme answers come only from official sources, with the source named |
| **A wrong change to the rider's records** | Tried on a copy, checked, read back, applied only after "haan" |
| **A wrong answer in an emergency** | "Call 112 or 108" always comes first, from a checked source, in the rider's language |
| **API cost** | Fewer AI calls (yes/no handled on the phone), shorter and cached replies, cheaper local speech models where quality allows |
| **Maps service down or wrong place found** | Straight-line distance instead of road distance; when unsure, Munshi says which place it found; areas and shifts work offline |
| **Depending on one AI provider** | Any provider can be swapped in; a safe fixed reply if a call fails |
| **Consent and privacy** | Location is opt-in; each rider's records are private; no access to their gig accounts; no data sold; deletion on request |
| **Scheme rules change** | Every article has an expiry date, and its source is re-checked automatically |
| **Riders don't form the habit** | A useful answer on every entry, plus targets and streaks |

## 13. What we don't know yet, and close

**Headline: What the pilot must answer.**

- **Speech accuracy on real roads.** How well speech recognition works on riders' real voices, in traffic, on a
  mounted phone.
- **The daily habit.** Whether riders keep logging after the first few weeks.
- **Cost at scale.** The real cost per rider once usage is real.
- **Who pays.** Free for riders is fixed. Whether fleet partners or platforms pay is still to test.
- **Trust.** Whether riders will tell an app their real income.

**What we need next:** an Android hands-free app, pilot partners (rider groups, fleet and EV-rental operators),
and a pilot in two cities.

> Close: "Munshi helps riders know their real income, earn more from every hour, and get help when it matters, by voice, in their
> language. Nothing is saved without 'haan', and the AI never says a number that isn't theirs."

---

# Added in the deck (v3): database, four flows, full guardrail list

**Interface slide removed** (the live link is submitted separately).

**Deck order (slides 9 to 15):** how it works → the database we maintain → the rider's data on PostgreSQL (three paths) → Flow 1 logging → Flow 2 insights → Flow 3 location → Flow 4 retrieval. The two PostgreSQL slides sit together, and the four flows follow one after another.

## The database we maintain (PostgreSQL)
- transactions: every income, cost and saving, with app, day, area and shift.
- targets: the daily income target and when it applies from.
- pending: an entry or change waiting for "haan" (dropped after 30 minutes).
- messages: every exchange (what was heard, the reply, language, time taken, action).
- presence: where and when the app was used (opt-in, rounded to ~110 m, deleted after 120 days).
- users: language and state.
- Knowledge index (separate): 16 articles with source and review date, passages, a word index and a 3-letter-piece
  index, and a trace of every question.

## Flows (three Sarvam AI models: speech-to-text, language model, voice; our code in between)
1. **Logging:** hear → language model picks "log money" → our code checks amounts, app, date, adds area and shift →
   pending, read back, saved to transactions on "haan" → our code computes what's left and the target gap →
   reworded (numbers checked) and spoken.
2. **Insights:** hear → language model picks what to compare (day, app, area, shift, cost) or writes a read-only
   query → our code computes from PostgreSQL per working day → only findings with enough data, the model picks the
   best fit → worded from computed facts only, spoken.
3. **Location:** phone GPS (opt-in, rounded) → our code names area and shift offline and stamps every entry →
   Geoapify finds the place and road distance → our code compares their earnings there with a usual day → spoken.
4. **Retrieval:** hear → search two indexes, merged by rank → filter (fits the question, right state, current) →
   nothing found: rewritten in English or follow-up resolved → answer only from passages, source named → verify
   citations, numbers, scheme names, language. Emergency: 112 / 108 first.

## Guardrails (v4: 12, each with a real example)
**What the AI is never allowed to do**
1. Invent a number: any amount the rider never said is refused, in actions and replies (said 610, AI wrote 650: blocked).
2. Do the maths: every rupee comes from our code and the database; the AI only words it.
3. Save without a yes: every entry, change or deletion is read back and waits for "haan".
4. Write to the database: it never touches the live database; even a change it writes is discarded after the dry run, and our code applies the difference itself, entry by entry.
5. Fill in the blanks: unclear income or expense, it asks; a correction goes to the entry the rider named.
6. Reply in the wrong script: a Tamil question gets a Tamil answer, or one retry, then a safe reply.

**How the rider's records and answers stay safe**
1. Never left hanging: if the AI fails or is slow, a safe fixed reply comes in time; every step has a time budget.
2. One rider, one book: every query is filtered by rider; the AI's own SQL sees only their rows, read-only.
3. Odd answers re-asked: a query that looks wrong ("kul kitna kamaya" kept to today) gets one guided retry.
4. Sources, or silence: only passages that fit; must cite; no new numbers or scheme names.
5. Emergency first: "call 112 or 108" always leads, even if the AI's answer fails.
6. Location stays private: opt-in, rounded to ~110 m, deleted after 120 days; "forget" deletes every place.

Left out on purpose (low value for a judge): demo rate limits, SQL time and row limits, maps-only-when-asked,
rider identity, yes/no read by code.

## Risks and challenges (v6): two slides at the end, 19 slides

The closing slide is gone; the deck ends on risks.

**Slide 18, risks already handled:** speech on real roads (input cleaned first; read back before saving) · AI
gets a number wrong · AI service down or slow (safe fixed reply in time; backup voice model) · wrong answer in
an emergency · maps service down · scheme rules change (articles expire; sources re-checked monthly) · data
privacy (no rider can see another rider's data).

**Slide 19, challenges still open:** habit adoption (unknown until a pilot) · trust with real income · API cost
(exploring a local text-to-speech model) · patchy network (no offline mode yet; text shows first) · hands-free
on the bike (next: Android app) · who pays (fleet, EV and insurance partners).
