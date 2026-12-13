# Munshi: deck content for evaluation round 1

Content only, for review before any slides are made. It follows the four areas the jury scores (25% each).
Each area has 2–3 slides. For every slide:
- **Headline**: the one line the slide says;
- **On the slide**: what goes on it;
- **Say**: what the presenter says;
- **Sources**: where each number comes from.

Items marked **[TO FILL]** need something only the team has, such as rider interviews. Items marked
**[ESTIMATE]** are our own estimates or plans, not measured facts.

**Suggested deck: 12 slides**
1. Title
2. Area 1: who and what pain
3. Area 1: evidence
4. Area 1: market
5. Area 2: alternatives and competitors
6. Area 2: why switch, why voice, why hard to copy
7. Area 2: adoption
8. Area 3: how it works
9. Area 3: what we built
10. Area 3: voice end to end, in their language
11. Area 4: risks and fallbacks
12. Area 4: what we don't know yet, and close

---

## Slide 1: Title

- **Headline:** Munshi: the rider's voice accountant.
- **On the slide:**
  - "Gross is not net. Munshi tells India's delivery and ride-hailing riders what they really kept, by voice,
    in their own language."
  - The live demo link and the code link.
- **Say:** "Riders in India work about 62 hours a week, and more than half of what they earn goes on fuel and
  running costs. Most never find out what they really keep. Munshi tells them, by voice, without touching the
  phone."

---

# AREA 1: Problem and market opportunity (25%)

## Slide 2: Who exactly, and what it costs them

- **Headline:** A two-wheeler delivery rider earns ₹35,000 a month and spends about ₹18,500 of it on running
  costs, without knowing it.
- **On the slide:**

  **Our user (not "everyone"):**
  - A **two-wheeler food or quick-commerce delivery rider** in a big Indian city: Swiggy, Zomato, Blinkit,
    Zepto.
  - Aged roughly 20–35, on the road 10–11 hours a day.
  - Paid per order, by 2–3 apps, partly in cash and partly by UPI.
  - More at ease speaking Hindi, Hinglish or their own language than typing English.
  - The same app fits bike-taxi and cab drivers (Rapido, Uber, Ola), but we start with delivery riders.

  **The pain, how often, what it costs:**
  - **Every day:** money comes in from several apps and goes out on fuel, EMI, penalties and recharges.
    Nobody adds it up.
  - **Every month:** the rider can't say what they actually kept, or which app, day or area was worth it.
  - **The cost:** in a Bengaluru diary study, riders spent about **₹18,470 of ₹35,075** gross a month (about
    53%) on fuel, maintenance and running costs, and many think of gross as what they earned.
  - **The result:** about **₹75 an hour** after costs, for about **62 hours** a week.
  - **The far-away trap:** a late-night order takes the rider far from home, into an area where no orders come
    back. The rider rides home empty: the fuel and the hour cost them, and nothing pays for it. The rider can't
    tell beforehand whether the trip is worth it. **Munshi helps them judge before they go:**
    - how far the place is;
    - which areas actually paid them at that shift, from their own records;
    - so they can skip a trip that ends in an empty ride back.
  - **The other gap:** most riders don't know which government schemes apply to them: e-Shram, Ayushman
    health cover, ₹20-a-year accident insurance, the new gig-worker laws. Nor do they know what to do right
    after an accident or a theft.

  **Why they don't track it today:** hands on the handlebar, phone mounted, English forms. Typing an expense at a
  signal doesn't happen.
- **Say:** Tell it as one story. "Ravi, 27, delivers for Swiggy and Zomato in Bengaluru… at 11 pm an order
  takes him 12 km out, and he rides back empty." Land on: **gross is not net**.
- **Sources:**
  - ₹35,075 gross and ₹18,470 costs, and riders seeing gross as net: the Dvara Research diary study, as
    reported by NCAER.
  - 62 hours a week and about ₹75 an hour after costs: IDinsight.

## Slide 3: Evidence from real users

The jury asks for evidence from real users, not only desk research. **We have desk research and a working
product. We do not yet have rider interviews in the repo.** This slide needs the team's own field evidence.

- **Headline:** [TO FILL] What riders told us, in their words.
- **On the slide (template):**
  - **[TO FILL]** "We spoke to **N** riders at **[place: restaurant cluster, dark store, hub]** in **[city]**
    on **[dates]**."
  - **[TO FILL]** 2–3 short quotes, translated, for example on:
    - not knowing their monthly take-home;
    - not typing expenses;
    - whether they would talk to an app.
  - **[TO FILL]** 3 numbers from those conversations, for example:
    - how many could say last month's earnings after costs;
    - how many track expenses at all, and how;
    - how many would try a voice app in their language.
  - **[TO FILL, if possible]** Did any rider try the live demo? What did they say, and which feature did they
    use first?
  - **Desk research that backs it up:** the diary study and IDinsight figures from slide 2.
- **Say:** "Here is what riders told us…". Then link back to the 53% figure.
- **Quick way to get this before the round** (one evening at a restaurant cluster or dark store):
  - 10–15 riders, 5 minutes each, the same 5 questions:
    1. How much did you earn last month after fuel and costs?
    2. Do you write down expenses? How?
    3. How many apps do you work on?
    4. Have you heard of e-Shram or PMSBY?
    5. Would you talk to an app in your language to keep the hisaab?
  - Let 3–5 of them try the live demo on your phone, and note what they say.

## Slide 4: How big the market is

- **Headline:** 12 million gig workers today, 23.5 million by 2029–30; about 6 million are our first market.
  (Our own rider targets are removed until the pilot gives us real numbers.)
- **On the slide:**

  | Layer | Size | Source |
  |---|---|---|
  | **Total** (gig and platform workers in India) | **12 million** (FY25), projected **23.5 million** by 2029–30 | Government of India estimates, cited in the Economic Survey 2025–26 |
  | **Serviceable** (monthly active delivery and ride-hailing workers) | **~6 million**: about 2.4M delivery, 3.4M ride-hailing | Redseer |
  | **Large platforms alone** | Swiggy about 6.9 lakh and Zomato about 8.9 lakh monthly transacting delivery partners | Company figures, as reported by third parties |

  - **Later:** other daily-paid, hands-busy workers (auto drivers, street vendors, domestic workers). The app
    already accepts any income source.
  - **Value per rider:** making about ₹18,000 a month of running costs visible to someone earning about
    ₹35,000 gross.
- **Say:** "Six million riders whose phone already knows their gross, but nobody tells them their net."

---

# AREA 2: Competitive edge and adoption potential (25%)

## Slide 5: How riders solve it today, and who else is there

- **Headline:** Today the hisaab is in the rider's head, or nowhere.
- **On the slide:**

  | What riders use today | What it does | What it misses |
  |---|---|---|
  | **Memory, a notebook, or nothing** | The most common "tool" [TO FILL: confirm with interviews] | No totals, no costs, forgotten by evening |
  | **A basic calculator** (phone calculator) | Adds up each app's payout at day end to get a total across apps | Typed by hand, nothing saved, no costs taken off, no history or comparison |
  | **Each gig app's earnings screen** (Swiggy, Zomato, Uber…) | Shows that app's own payouts | Only one app; no fuel, EMI or penalties; gross, not net |
  | **Expense trackers that read bank SMS** | Pick up UPI and card spends | Miss cash; English; no per-app earnings; no advice |
  | **General voice assistants** (Google Assistant, chatbots) | Answer general questions | Keep no ledger; can't add up the rider's own money; can invent numbers |
  | **Government portals and helplines** (e-Shram, 112, 1930) | The real schemes and help | Riders don't know which apply, or the number to call |

  - **Our competitor is the habit of not tracking,** not another app. No product we know of combines all
    platforms, cash and costs by voice in Indian languages for gig riders.
- **Say:** "A rider's phone already tells them their gross. Nobody tells them their net."

## Slide 6: Why they would switch, why voice, and why it is hard to copy

- **Headline:** Speak once, hear what you really kept.
- **On the slide:**

  **Why a rider would switch:**
  - **One sentence instead of a form:** "aaj Swiggy se 1400 aaye aur petrol 250 ka dala" becomes two entries.
  - **The answer they never had,** said out loud after every save: "₹1,150 bache, target ke liye ₹100 aur."
  - **All apps, cash and costs in one place,** and they can ask anything about it: "kaunsa din sabse accha
    tha?", "pichle hafte petrol pe kitna gaya?"
  - **Where to work:** which area and shift pays best, and how far a place is.
  - **Help when it matters:** "accident ho gaya kya karun" → call 112 or 108 first, then free treatment up to
    ₹1.5 lakh. Also schemes they're entitled to, with sources.
  - **Free to the rider** [ESTIMATE: business-model hypothesis].

  **Why voice fits this user:**
  - Hands on the handlebar for 10+ hours; typing at a signal is unsafe and doesn't happen.
  - They speak Hindi, Hinglish, Tamil, Bengali and other languages more easily than they type English.
  - One tap per conversation: Munshi listens for "haan" itself and speaks every reply.

  **Why it is hard to copy:**
  - **Trust by design:** nothing is saved without "haan". The AI never says a number that isn't in the rider's
    own records, because code computes every figure. A rider who catches one wrong number leaves; that is
    exactly what we engineered against.
  - **Data over time:** each rider's months of income, costs, areas and shifts make the answers better
    ("which area pays you best") and are not on any one platform.
  - **Data across riders (network effect) [planned]:** the more riders use Munshi, the more we learn about every
    area and shift. A **new rider**, or one going into an **area they've never worked**, can then hear what
    riders like them earned there, at that hour, and whether orders come back from it.
    - Shared only as anonymised, aggregated area figures; never another rider's own records.
    - Each new rider makes it more useful for the next, which a copy starting from zero can't match.
  - **Vetted knowledge:** 16 articles on schemes, laws and emergencies, each with an official source that an
    automatic check confirms against the government page.
  - **Distribution:** riders gather at restaurant clusters and dark stores. A phone that answers back is a
    30-second demo, and word of mouth spreads at the hub. Fleet and EV-rental operators can offer it to their
    riders. [ESTIMATE: plan]

  **Why the big platforms gain too:**
  - Captains who know what they really keep, avoid empty rides home and get their scheme benefits are less
    stressed and happier.
  - Happier captains stay longer, log in more hours, and are there at peak. That means more orders and rides
    served, and more revenue for Swiggy, Zomato, Uber and the rest.
  - So platforms have a reason to welcome Munshi or partner with it, not block it. [ESTIMATE: hypothesis to
    test with a platform or fleet partner]
- **Say:** "The AI understands and speaks. Our code decides what is true. And a happier captain is good for
  the platform too."

## Slide 7: A realistic adoption estimate

- **Headline:** Start with one pilot, and let real usage set the numbers.
- **On the slide:**

  | Stage | How we reach riders |
  |---|---|
  | **Pilot**, Bengaluru and Hyderabad, 6 weeks | Restaurant clusters, dark stores and hubs; rider collectives |
  | **City launch** | Hub demos, voice referral ("apne dost ko bhejo"), one or two fleet partners |
  | **Scale** | More cities and languages, fleet and EV-rental operators, then other daily-paid workers |

  - **No rider targets yet, on purpose:** the pilot's retention and referral rates will give a realistic
    estimate, instead of a guess.
  - **Why we expect adoption:**
    - We count active riders, not downloads.
    - The value shows on day one, on the first save.
    - Riders gather in the same places, so word of mouth travels fast.
  - **What the pilot must prove (our success measures):**
    - share of entries made fully hands-free;
    - entries per rider per day;
    - riders still active in week 4;
    - amounts recognised correctly;
    - riders who can say their real monthly earnings after costs.
  - **Business model (hypotheses):**
    - free for riders, and the core is never paywalled;
    - fleet and EV-rental partners pay per active rider;
    - later, an optional premium tier.
    - We sell no data, push no loans and never access riders' gig accounts.
- **Say:** "We'd rather show riders who use it every day than promise a million downloads."

---

# AREA 3: Technical depth and relevance (25%)

## Slide 8: How it works: the AI understands, our code decides

- **Headline:** Sarvam gives us ears, a brain for language and a voice. Everything that decides what is true
  is our code.
- **On the slide (the pipeline):**

  ```
  new rider  ─► signs up BY VOICE: name, city, apps ─► added to the rider list, with a sample month for that
               city and those apps
  rider speaks ─► Saarika (speech to text, Indian languages)
               ─► our text cleanup: Hindi and English number words, "5 sau", "2 lakh", "3k", Devanagari digits
               ─► "haan" or "nahi"? decided on the phone side, without the AI
               ─► Sarvam-105b picks ONE of 12 actions and fills it in (tool calling)
               ─► OUR CODE checks it, computes every rupee, and reads it back
               ─► guards: no number the rider didn't say; a reply that states income must also state what was kept
               ─► Sarvam-105b words the reply in the rider's language and script
               ─► Bulbul (text to speech) speaks it
  ```

  - **Voice sign-up:** a new rider registers by speaking.
    - Munshi asks their name, their city and the apps they work on, in Hindi, Hinglish or English, and reads
      it back.
    - No typing, no form.
  - **The 12 actions:**
    - money: log entries, correct the last entry, delete the last entry, change older entries;
    - summaries and analysis: today, a week, best app, best day, best area or shift, a tip;
    - targets: set a daily target, progress and streak;
    - places: how far a place is;
    - **ask anything** about the rider's own data;
    - help.
  - **Three fenced ways the AI reaches the rider's data:**
    1. **Fixed actions,** computed by our code.
    2. **Free questions:** the model writes one read-only SQL query. It runs on a private copy of only this
       rider's data, with a 1-second limit and at most 25 rows.
    3. **Changes:** the model writes one UPDATE or DELETE. It is dry-run on a copy, every changed row is
       validated, it is read back, and it is applied only after "haan".
- **Say:** "It's not a chatbot. The AI never writes to the database and never computes a number we say."

## Slide 9: What we built ourselves, on top of the APIs

- **Headline:** Everything between the APIs is ours, and it's tested.
- **On the slide:**

  **Money brain:**
  - several amounts in one sentence;
  - a read-back before every save;
  - after-cost earnings ("asli kamai") on every save;
  - loss days;
  - daily targets and streaks;
  - comparisons by app, day, area and shift.

  **Free questions and changes** on the rider's own data:
  - an SQL sandbox;
  - an authorizer;
  - a dry run;
  - row validation;
  - a fallback that finds the entry from the rider's own words if the model's change fails.

  **Places:**
  - areas and shifts for Bengaluru, Delhi, Hyderabad and Chennai;
  - opt-in location;
  - "which area pays best"; "how far is Koramangala".

  **Knowledge base (our own RAG),** for scheme, law and emergency questions:
  - two searches merged (whole words, and 3-letter pieces for misheard words) with Reciprocal Rank Fusion;
  - a relevance gate, so Munshi says "I don't know" instead of answering from the wrong passage;
  - if nothing is found, the model writes an English search query and Munshi searches again;
  - answers come from the passages only, with sources; numbers not in the sources are rejected;
  - state laws apply only to riders in that state;
  - **emergencies:** "call 112 or 108" always comes first; if the answer is rejected, the vetted passage is
    said in the rider's language. Never "I don't know".

  **Voice sign-up:**
  - name, city and apps by voice;
  - a realistic sample month for that city and those apps.

  **Conversation:**
  - memory of the last 6 exchanges;
  - follow-ups ("aur documents?");
  - "phir se bolo".

  **Reliability:**
  - Postgres or SQLite;
  - every model call has a fallback;
  - a time budget per answer;
  - demo rate limits.

  **Proof (latest runs, 13 Dec 2026):**
  - **95 real-rider conversation scenarios** with the real Sarvam model, run on every change:
    - robustness, places, languages, changes, edge cases, core;
    - **emergency: 52/52 runs**.
  - **Routing:** 100% amount accuracy on labelled messages.
  - **Knowledge retrieval:** 80/80 questions find the right article in the top 3; 14/14 that must find nothing
    don't.
  - **All 16 knowledge articles** are checked against their government source pages automatically.
- **Say:** "We tested it the way a judge would: misheard numbers, mixed languages, made-up questions,
  emergencies."
- **Before presenting:** refresh these numbers from the latest run.

## Slide 10: The main task, end to end by voice, in their language

- **Headline:** One tap. Speak. Hear what you really kept.
- **On the slide (the core loop, as in the demo):**
  1. 🎤 "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
  2. 🔊 "Swiggy se ₹1,400 income, petrol ₹250 kharcha. Sahi hai?"
  3. 🎤 "haan" (Munshi was already listening; no tap)
  4. 🔊 "Save ho gaya. Kharche ke baad ₹1,150 bache… ₹1,500 ke target ke liye ₹100 aur."
  5. 🎤 "kal ki Zomato 610 wali entry 650 karo" → read back → "haan" → changed.
  6. 🎤 "accident ho gaya kya karun" → "Pehle 112 ya 108 par call karein…", with the source named.

  - **Languages:**
    - **10 Indian languages:** Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi,
      Odia.
    - **Plus English and Hinglish.**
    - Munshi replies in the rider's own language and script; a Tamil question is never answered in Hindi.
    - Every language is tested end to end on the live model.
  - **Hands-free:**
    - one tap opens the conversation;
    - Munshi listens for "haan" or "nahi" itself;
    - it speaks every reply, including long scheme answers;
    - it repeats on "phir se bolo".
  - **Speed:** a few seconds a turn on the live Space [TO FILL: quote the latest "replied in" time from the
    demo].
- **Say:** Show it live. Point at the Today strip after "haan".

---

# AREA 4: Risks and challenges (25%)

## Slide 11: Key risks and our fallback for each

- **Headline:** We built the fallbacks before we needed them.
- **On the slide:**

  | Risk | What could go wrong | Fallback, already built or planned |
  |---|---|---|
  | **Speech accuracy** | Traffic noise; "610" heard as "650" | Every entry is **read back** and saved only after "haan". Number words and Indian digit forms are normalised. Any entry can be fixed by voice. **Built.** |
  | **AI accuracy / hallucination** | The AI invents a number or a fact | **Code computes every figure.** A reply with a number the rider didn't say is refused. Knowledge answers come only from vetted passages, are refused if a number or scheme name isn't in their sources, and name the source. **Built.** |
  | **Wrong change to the rider's data** | The AI edits the wrong entries | Changes are dry-run on a copy, validated (amounts, dates, apps; up to 20 rows), read back, and applied only after "haan". **Built.** |
  | **Emergency answers** | A wrong or missing answer in an accident | "Call 112 / 108" always comes first. If the AI's answer fails a check, the vetted passage is said in the rider's language. Tested on 26 emergency questions in 8 languages. **Built.** |
  | **API cost** | About ₹110 per active rider a month at list prices (10 voice exchanges a day; voice replies are most of it) | Target about ₹50 [ESTIMATE]: local speech-to-text and text-to-speech where quality allows, yes/no on the phone, cached and shorter replies, volume pricing. |
  | **Single vendor (Sarvam)** | Price, outage, model changes | Every provider sits behind one interface in code; we already tested another model through it. A fixed fallback sentence when a model call fails. Model and voice auto-fallbacks. **Built.** |
  | **Latency** | Waiting 5+ seconds in traffic | A time budget per answer (the knowledge base gives up after 10 s and replies at once). Planned: streamed voice, yes/no on the phone. |
  | **Consent and privacy** | Money and location are sensitive | Location is **opt-in** and used only for areas. Each rider's records are private. No access to gig accounts. No selling of data. Deletion on request. Public demo notice: "don't enter real financial details". |
  | **Stale scheme or legal information** | A rule changes | Every article has a review-by date and is not served after it. An automatic check confirms each article against its source page every month (this caught and fixed the e-Shram age rule). |
  | **Habit** | Riders try it once and stop | Value on every save (what was kept, target left), an evening check-in [planned], streaks. |
  | **Phone limits** | Background mic limits, battery savers, no network in basements | Android app with a foreground service and headset button [planned]; offline queue for voice notes [planned]. |

## Slide 12: What we don't know yet, and what we need

- **Headline:** What the pilot must answer.
- **On the slide (honest unknowns):**
  - **Real-world speech accuracy.** Our live tests send text to the real model and simulate speech. We have not
    yet measured speech-to-text on riders' real voices, with traffic noise, on a mounted phone.
  - **Daily habit.** Will riders log every day after week 2? Nothing measures that except a pilot.
  - **Real unit cost.** Sarvam-105b's token price comes from a third-party figure, and Bulbul v4's price is
    still to verify. Real usage per rider is unknown.
  - **Who pays.** Free for riders is a principle. Whether fleet or EV-rental partners pay per rider is a
    hypothesis to test.
  - **Trust in an AI with money.** Will riders tell an app their real income? [TO FILL: what interviews said]
  - **Languages beyond our tests.** Every language is tested, but on our scenarios. Dialects and code-mixing in
    the wild will differ.
  - **Knowledge coverage.** 16 articles cover the main schemes, two state laws and emergencies. Riders will ask
    things we haven't written yet. Munshi says "I don't know" then, which is safe but not helpful.

  **What we need:**
  - mobile engineering for the Android hands-free app;
  - pilot partners: rider collectives, fleet and EV-rental operators;
  - 200 riders in two cities for 6 weeks;
  - Sarvam credits for the pilot.
- **Close (say slowly):** "Gross is not net. Munshi tells a rider what they really kept, every time, by voice,
  in their language. Nothing is saved without 'haan', and the AI never says a number that isn't theirs."

---

## Our core capabilities, and where each is covered

| Capability | Slide |
|---|---|
| Voice logging, several amounts in one sentence, read back, saved only after "haan" | 6, 8, 10 |
| After-cost earnings ("asli kamai") on every save; loss days | 2, 6, 10 |
| Daily target, progress, streak | 6, 10 |
| Summaries: today, yesterday, week, month; best app, day, area, shift; tips | 6, 8 |
| Free questions on the rider's own data (read-only SQL sandbox) | 8, 9 |
| Fix or delete the last entry; change older or several entries (dry run, "haan") | 8, 9, 10, 11 |
| Places: areas and shifts, opt-in location, "how far"; avoiding far trips with no return orders | 2, 6, 9 |
| Insights for new riders and unknown areas from many riders' data (planned) | 6 |
| Knowledge base: schemes, laws, emergencies; sources named; source check | 6, 9, 11 |
| Emergency safety net: call 112 / 108 first, never "I don't know" | 6, 9, 10, 11 |
| 10 Indian languages, English and Hinglish, replies in the rider's script | 6, 10 |
| Hands-free: one tap, listens for "haan", speaks every reply, "phir se bolo" | 6, 10 |
| Voice sign-up with a city- and app-specific sample month | 8, 9 |
| Conversation memory and follow-ups | 9 |
| Guards and fallbacks: number guard, time budgets, provider fallbacks | 9, 11 |
| Tested on real-model rider conversations, emergencies and source checks | 9 |

## Sources

- **Costs against gross** (₹35,075 gross, ₹18,470 costs) **and gross seen as net:** Dvara Research diary
  study, as reported by NCAER.
- **62.2 hours a week, about ₹75 an hour after costs:** IDinsight, as reported by The Morning Voice.
- **12 million gig workers (FY25), 23.5 million by 2029–30:** Government of India estimates (All India Radio,
  Nov 2024; Economic Survey 2025–26).
- **About 6 million monthly active delivery and ride-hailing workers:** Redseer, 2026.
- **Swiggy about 6.9 lakh, Eternal (Zomato) about 8.9 lakh monthly delivery partners:** company figures, as
  reported by third parties.
- **Sarvam prices:** sarvam.ai/api-pricing. The Sarvam-105b token price is a third-party figure, to verify.
- **Knowledge articles:** each names its own PIB or ministry source in `app/knowledge/content/`.
- **Test figures:** this repository's test suite and GitHub Actions runs of 13 Dec 2026.
- **Unit cost, rollout and business model:** our own estimates and plans.
