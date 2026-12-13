# Munshi: deck content for evaluation round 1

11 slides, built around the four areas the jury scores (25% each). Each slide has a headline (its one
message), what goes on it, and one line to say.

1. Title
2. Area 1: the rider and the pain
3. Area 1: the opportunity
4. Area 2: how riders manage today
5. Area 2: why riders switch, and why voice
6. Area 2: why it's hard to copy, and how we grow
7. Area 3: how it works
8. Area 3: what we built on top of the AI
9. Area 3: the main task, end to end by voice
10. Area 4: risks and fallbacks
11. Area 4: what we don't know yet, and close

---

## 1. Title

**Munshi: the rider's voice accountant**

Gross is not net. Munshi tells India's delivery riders what they really kept, by voice, in their own language.

Live demo · Code

> Say: "Riders work 60-hour weeks and spend about half of what they earn on running the vehicle. Most never
> find out what they really keep. Munshi tells them, without them touching the phone."

---

# Problem and market opportunity

## 2. The rider, and what it costs them

**Headline: A delivery rider earns all day, but never knows what they really kept.**

**Who:** a two-wheeler delivery rider in a big Indian city.
- Works for 2–3 apps at once (Swiggy, Zomato, Blinkit, Zepto).
- On the road 10–11 hours a day, phone mounted, hands on the handlebar.
- Paid per order, in cash and UPI.
- Speaks Hindi, Hinglish or their own language more easily than they type English.

**The pain, every day:**
1. **Gross is not net.** Fuel, EMI, penalties and recharges take **about half** of what they earn. No app adds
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

## 5. Why riders switch, and why voice

**Headline: Speak once, hear what you really kept.**

**Why they switch:**
- **One sentence, done.** "aaj Swiggy se 1400 aaye aur petrol 250 ka dala" saves both.
- **The answer they never had,** after every entry: "₹1,150 bache. Target ke liye ₹100 aur."
- **Ask anything about their own money:** "kaunsa din sabse accha tha?", "is hafte petrol pe kitna gaya?"
- **Where to work:** which area and shift pays them best, and how far a place is. They can skip the far trip
  that ends in an empty ride home.
- **Help when it matters:** "accident ho gaya" → "call 112 or 108 first", then the free treatment they're
  entitled to. Government schemes, with the source named.
- **Free for riders.**

**Why voice:**
- Hands are on the handlebar 10 hours a day. Voice is the only input that works on the move.
- Riders speak their language more easily than they type English.
- One tap starts the conversation. Munshi listens for "haan" and speaks every reply.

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

## 7. How it works

**Headline: The AI understands and speaks. Our code decides what is true.**

```
New rider    →  signs up by voice: name, city, apps. No form.

Rider speaks →  speech to text, in their language
             →  our code cleans up numbers ("5 sau", "2 lakh", "3k") and hears "haan" / "nahi" itself
             →  the AI picks what the rider wants (log, ask, compare, change, where to go, a scheme…)
             →  OUR CODE checks it and computes every rupee
             →  read back; saved only after "haan"
             →  the AI words the reply in the rider's language
             →  text to speech
```

- Built on Sarvam's Indian-language speech, language and voice models.
- The AI never writes to the rider's records directly and never calculates a number we say.

## 8. What we built on top of the AI

**Headline: Not a chatbot: a money assistant with guard rails.**

- **Money engine:** several amounts in one sentence; what was really kept after costs; loss days; daily target
  and streak; best app, day, area and shift.
- **Ask anything about your own money:** the AI writes the question as a database query, which runs read-only,
  on that rider's records alone.
- **Fix anything by voice:** "kal ki Zomato 610 wali entry 650 karo". The change is tried on a copy first,
  checked, read back, and applied only after "haan".
- **Where to work:** areas and shifts per city, distance, and which area pays best. Location is opt-in.
- **Knowledge with sources:** our own search over official documents on schemes, laws and emergencies. Answers
  come only from those documents. If it doesn't know, it says so instead of guessing.
- **Emergencies first:** "call 112 or 108" always comes first, in the rider's language, even if the AI's answer
  fails a check.
- **Voice sign-up:** a new rider registers by speaking, and starts with a sample month for their city and apps.
- **Guard rails throughout:** no number the rider didn't say; no scheme name that isn't in the source; a safe
  fallback whenever the AI is slow or wrong.

## 9. The main task, end to end by voice

**Headline: One tap. Speak. Hear what you really kept.**

1. 🎤 "aaj Swiggy se 1400 aaye aur petrol 250 ka dala"
2. 🔊 "Swiggy se ₹1,400, petrol ₹250. Sahi hai?"
3. 🎤 "haan" (no tap; Munshi was listening)
4. 🔊 "Save ho gaya. Kharche ke baad ₹1,150 bache. Target ke liye ₹100 aur."

Also by voice: fix an old entry, compare days and apps, ask which area pays best, ask "accident ho gaya kya
karun".

**In their language:** Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi and Odia,
plus English and Hinglish. Munshi always replies in the rider's own language and script.

> Show it live.

---

# Risks and challenges

## 10. Risks, and our fallback for each

**Headline: We built the fallbacks before we needed them.**

| Risk | Fallback |
|---|---|
| **Speech mistakes** (traffic noise, "610" heard as "650") | Every entry is read back and saved only after "haan"; any entry can be fixed by voice |
| **The AI gets a number or a fact wrong** | Our code computes every figure; answers with numbers the rider didn't say are blocked; scheme answers come only from official sources, with the source named |
| **A wrong change to the rider's records** | Tried on a copy, checked, read back, applied only after "haan" |
| **A wrong answer in an emergency** | "Call 112 or 108" always comes first, from a checked source, in the rider's language |
| **API cost** | Fewer AI calls (yes/no handled on the phone), shorter and cached replies, cheaper local speech models where quality allows |
| **Depending on one AI provider** | Any provider can be swapped in; a safe fixed reply if a call fails |
| **Consent and privacy** | Location is opt-in; each rider's records are private; no access to their gig accounts; no data sold; deletion on request |
| **Scheme rules change** | Every article has an expiry date, and its source is re-checked automatically |
| **Riders don't form the habit** | A useful answer on every entry, plus targets and streaks |

## 11. What we don't know yet, and close

**Headline: What the pilot must answer.**

- **Speech accuracy on real roads.** How well speech recognition works on riders' real voices, in traffic, on a
  mounted phone.
- **The daily habit.** Whether riders keep logging after the first few weeks.
- **Cost at scale.** The real cost per rider once usage is real.
- **Who pays.** Free for riders is fixed. Whether fleet partners or platforms pay is still to test.
- **Trust.** Whether riders will tell an app their real income.

**What we need next:** an Android hands-free app, pilot partners (rider groups, fleet and EV-rental operators),
and a pilot in two cities.

> Close: "Gross is not net. Munshi tells a rider what they really kept, every time, by voice, in their
> language. Nothing is saved without 'haan', and the AI never says a number that isn't theirs."
