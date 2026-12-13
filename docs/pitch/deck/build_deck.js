// Builds the evaluation round 1 deck: node build_deck.js [out.pptx]
// Simple by design: one idea per slide, big type, few shapes. Detail lives in the speaker notes.
// Content source: docs/pitch/EVALUATION_ROUND1_CONTENT.md.
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.APPLY_THEME || "./apply_theme.js");

const OUT = process.argv[2] || "Munshi_Evaluation_Round1.pptx";
const IMG = (f) => path.join(__dirname, "img", f);

const THEME = {
  name: "Munshi",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1F2A28", lt1: "FFFFFF", dk2: "0B3B36", lt2: "F1F6F5",
    accent1: "0F7B6F", accent2: "D98A2B", accent3: "2E7D32", accent4: "B4471B",
    accent5: "6B7774", accent6: "BFDFD8", hlink: "0F7B6F", folHlink: "6B7774",
  },
};
const LIVE = "bishnuganguly-munshi-gig-copilot.hf.space";
const CODE = "github.com/BishnuGanguly/Munshi-Gig-Copilot-";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Munshi: evaluation round 1";
const C = pres.SchemeColor;
const W = 13.333, M = 0.9, CW = W - 2 * M;

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 0.55, w: CW, h: 0.3, fontSize: 13, color: C.accent1, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.9, w: CW, h: 0.9, fontSize: 34, bold: false, color: C.text2, align: "left", valign: "top", margin: 0, fontFace: THEME.headFontFace }, text: "" } },
  ],
  slideNumber: { x: W - M - 0.5, y: 6.85, w: 0.5, h: 0.3, fontSize: 11, color: C.accent5, align: "right" },
});
pres.defineSlideMaster({ title: "DARK", background: { color: C.text2 }, objects: [] });

function T(s, text, o) {
  s.addText(text, { isTextBox: true, margin: 0, fontSize: 20, color: C.text1, valign: "top", ...o });
}
function slide(kicker, title, section, notes) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker, { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  if (notes) s.addNotes(notes);
  return s;
}
// A short list: bold lead, then a plain line under it (or after it).
function points(s, list, x, y, w, o = {}) {
  const gap = o.gap ?? 1.05;
  list.forEach(([lead, rest], i) => {
    T(s, lead, { x, y: y + i * gap, w, h: 0.45, fontSize: o.lead ?? 21, bold: true, color: o.leadColor || C.text2 });
    if (rest) T(s, rest, { x, y: y + i * gap + 0.42, w, h: 0.55, fontSize: o.size ?? 17, color: o.color || C.accent5 });
  });
}
function small(s, text, y = 6.85) {
  T(s, text, { x: M, y, w: CW - 1, h: 0.3, fontSize: 11, color: C.accent5 });
}
function panel(s, x, y, w, h, color = C.background2) {
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color }, line: { type: "none" } });
}

const P = "Problem and market opportunity", A = "Competitive edge and adoption", D = "Technical depth", R = "Risks and challenges";

(async () => {
  // ------------------------------------------------------------ 1. Title
  pres.addSection({ title: "Opening" });
  {
    const s = pres.addSlide({ masterName: "DARK", sectionTitle: "Opening" });
    T(s, "Munshi", { x: M, y: 2.1, w: 7, h: 1.2, fontSize: 66, color: C.background1, fontFace: THEME.headFontFace });
    T(s, "A voice money assistant for gig riders", { x: M, y: 3.35, w: 7.5, h: 0.6, fontSize: 26, color: C.accent6 });
    T(s, [
      { text: "Know your real income.", options: { breakLine: true } },
      { text: "Earn more from every hour.", options: { breakLine: true } },
      { text: "Get help when something goes wrong." },
    ], { x: M, y: 4.2, w: 7.5, h: 1.3, fontSize: 20, color: C.accent2, paraSpaceAfter: 4 });
    T(s, [
      { text: LIVE, options: { hyperlink: { url: "https://" + LIVE }, breakLine: true } },
      { text: CODE, options: { hyperlink: { url: "https://" + CODE } } },
    ], { x: M, y: 5.9, w: 7, h: 0.7, fontSize: 13, color: C.accent6 });
    s.addImage({ path: IMG("shot-a.png"), x: 8.75, y: 0.8, w: 3.5, h: 3.5 * 1342 / 800, altText: "The Munshi app on a phone" });
    s.addNotes("Riders work 60-hour weeks across several apps. Munshi tracks their real income, tells them which time, place and app pays them best, and helps when something unexpected happens. All of it by voice, in their own language, without them touching the phone. Built on Sarvam AI.");
  }

  // ------------------------------------------------------------ 2. Who
  pres.addSection({ title: P });
  {
    const s = slide("Our users", "Gig riders: paid per trip, hands busy all day", P,
      "Food delivery (Swiggy, Zomato), quick commerce (Blinkit, Zepto), bike taxi (Rapido, Uber Moto) and cab (Uber, Ola). They share: 10–11 hours a day on the road with the phone mounted; paid by 2–3 apps at once, in cash and UPI; they speak Hindi, Hinglish or their own language more easily than they type English. We start with two-wheeler food and quick-commerce riders in big cities: the busiest hands, the heaviest running costs, and they gather in the same places.");
    const kinds = [["Food delivery", "Swiggy, Zomato"], ["Quick commerce", "Blinkit, Zepto"], ["Bike taxi", "Rapido, Uber Moto"], ["Cab", "Uber, Ola"]];
    const cw = CW / 4;
    kinds.forEach(([k, a], i) => {
      T(s, k, { x: M + i * cw, y: 2.4, w: cw - 0.3, h: 0.5, fontSize: 24, color: i < 2 ? C.accent1 : C.text2 });
      T(s, a, { x: M + i * cw, y: 2.95, w: cw - 0.3, h: 0.4, fontSize: 17, color: C.accent5 });
    });
    T(s, "We start here  ↑", { x: M, y: 3.55, w: 4, h: 0.4, fontSize: 15, color: C.accent1, italic: true });
    T(s, "10–11 hours a day on the road.  Paid by 2–3 apps at once.  More at ease speaking than typing English.",
      { x: M, y: 4.6, w: CW, h: 0.9, fontSize: 21, color: C.text1 });
  }

  // ------------------------------------------------------------ 3. Pain
  {
    const s = slide("The problem", "Long days, little clarity, and no help when it goes wrong", P,
      "No view of real income: earnings come from 2–3 apps, in cash and UPI, and fuel, EMI, penalties and recharges take about half (Dvara Research diary study as reported by NCAER: running costs about 53% of gross). Nobody adds it up. Hours and kilometres wasted: they guess which time, area and app pays best; the empty ride home: a late-night order takes them far from home into an area with no orders back; they ride back empty and lose fuel and an hour. Alone when something goes wrong: after an accident, a theft or a police problem they don't know what to do, or that ₹20-a-year accident insurance, free treatment after a road accident, what to do after a theft. Why it stays unsolved: typing expenses into an app, in English, at a traffic signal, never happens. Story: Ravi delivers for Swiggy and Zomato in Bengaluru. At 11 pm an order takes him 12 km out, and he rides back empty. At month end he can't say what he actually kept.");
    const pains = [
      ["1", "No view of their real income", "Several apps, cash and costs. Nobody adds it up."],
      ["2", "Hours and kilometres wasted", "Wrong time, wrong area, a far order with no ride back."],
      ["3", "Alone when something goes wrong", "Accident, theft, police: no idea what to do or what help exists."],
    ];
    pains.forEach(([n, h, d], i) => {
      const y = 2.25 + i * 1.3;
      T(s, n, { x: M, y: y - 0.05, w: 0.6, h: 0.7, fontSize: 36, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, h, { x: M + 0.8, y, w: 10, h: 0.5, fontSize: 24, color: C.text2, bold: true });
      T(s, d, { x: M + 0.8, y: y + 0.5, w: 10, h: 0.45, fontSize: 18, color: C.accent5 });
    });
    small(s, "Sources: Dvara Research diary study (via NCAER); IDinsight.");
  }

  // ------------------------------------------------------------ 4. Market
  {
    const s = slide("The opportunity", "Millions of riders, and no tool built for them", P,
      "12 million gig workers in India today, heading to 23.5 million by 2029–30 (Government of India estimates, cited in the Economic Survey 2025–26). About 6 million are active delivery and ride-hailing workers: our first market (Redseer). The same need exists among auto drivers, street vendors and other daily-paid workers: the next market. Line: every rider has an app for orders; none has one for their own money.");
    const stats = [["23.5M", "gig workers by 2029–30"], ["6M", "delivery and ride-hailing riders: our first market"], ["½", "of earnings goes on running costs"]];
    const sw = CW / 3;
    stats.forEach(([n, l], i) => {
      T(s, n, { x: M + i * sw, y: 2.3, w: sw - 0.4, h: 1.2, fontSize: 64, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, l, { x: M + i * sw, y: 3.55, w: sw - 0.6, h: 0.8, fontSize: 18, color: C.text1 });
    });
    T(s, "“Every rider has an app for orders. None has one for their own money.”",
      { x: M, y: 5.05, w: CW, h: 0.6, fontSize: 22, italic: true, color: C.text2, fontFace: THEME.headFontFace });
    small(s, "Sources: Economic Survey 2025–26; Redseer.");
  }

  // ------------------------------------------------------------ 5. Today
  pres.addSection({ title: A });
  {
    const s = slide("How riders manage today", "The hisaab is in their head, or nowhere", A,
      "Memory or a notebook: no totals, no costs. A phone calculator adding each app's payout: typed by hand, nothing saved, costs not taken off. Each app's earnings screen: one app only, gross only. Expense apps that read bank SMS: miss cash, English only, nothing on earnings per app. Voice assistants and chatbots: keep no record of the rider's money, and can make numbers up. No product we know of brings together all apps, cash and costs, by voice, in Indian languages, for gig riders.");
    const rows = [
      ["Memory or a notebook", "no totals, no costs"],
      ["Phone calculator", "nothing saved"],
      ["Each app's earnings screen", "one app, gross only"],
      ["SMS expense apps", "miss cash, English only"],
      ["Chatbots", "no record; can invent numbers"],
    ];
    rows.forEach(([a, b], i) => {
      const y = 2.25 + i * 0.68;
      T(s, a, { x: M, y, w: 4.1, h: 0.5, fontSize: 19, color: C.text2 });
      T(s, b, { x: M + 4.2, y, w: 3.3, h: 0.5, fontSize: 19, color: C.accent5 });
    });
    panel(s, 8.9, 2.2, W - M - 8.9, 3.4);
    T(s, "Our real competitor is the habit of not tracking.", { x: 9.25, y: 2.6, w: W - M - 9.6, h: 2.6, fontSize: 26, color: C.text2, fontFace: THEME.headFontFace });
  }

  // ------------------------------------------------------------ 6. Voice first
  {
    const s = slide("Why voice first", "Voice is not a nice extra. It is the only way this works", A,
      "The money moves while they ride: a payout between orders, fuel at a pump. A typed app gets opened at night, if ever. Safety: hands on the handlebar, eyes on the road; speaking to a mounted phone is safe, typing is not. Language, not literacy: riders speak Hindi, Bengali, Tamil or Hinglish easily, but forms and menus are in English. Speed: one sentence replaces several form fields. Answers they can hear: the reply is spoken, so no screen while riding. Hands-free: one tap, then Munshi listens for 'haan' itself.");
    const half = CW / 2;
    points(s, [["The money moves while they ride", "Captured in the moment, not forgotten by night"], ["Safety", "Hands on the handlebar, eyes on the road"]], M, 2.3, half - 0.4, { gap: 1.5 });
    points(s, [["Language, not literacy", "Hindi, Bengali, Tamil, Hinglish, not English menus"], ["Speed", "One sentence instead of a form"]], M + half, 2.3, half - 0.4, { gap: 1.5 });
    T(s, "And the answer is spoken back, so they never look at the screen.", { x: M, y: 5.3, w: CW, h: 0.5, fontSize: 20, color: C.accent1 });
  }

  // ------------------------------------------------------------ 7. What it does
  {
    const s = slide("Why riders switch", "Three things a rider gets", A,
      "1. Real income: one sentence logs every app, cash and cost; every entry is read back and saved only after 'haan'; after each entry they hear what they kept and the gap to their target. 2. More from every hour: insights by time, location and platform from their own records. They can ask anything about their money ('is hafte petrol pe kitna gaya?'), ask where to work (real road distance, and what they earned in that area against their usual day), and get help in an emergency ('accident ho gaya': call 112 or 108 first, then the free treatment they're entitled to). Free for riders.");
    const cw = CW / 3;
    const gets = [
      ["Real income, tracked", "Every app, cash and cost, logged by voice.", "“Aaj kharche ke baad ₹1,150 bache.”"],
      ["More from every hour", "Which time, area and app pays them best, from their own data.", "“Whitefield jaana worth hai?”"],
      ["Help when it goes wrong", "Accident, theft, police: what to do first, and the help they're entitled to.", "“Accident ho gaya” → call 112 / 108"],
    ];
    gets.forEach(([h, d, q], i) => {
      const x = M + i * cw;
      T(s, String(i + 1), { x, y: 2.2, w: 1, h: 0.8, fontSize: 40, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, h, { x, y: 3.05, w: cw - 0.45, h: 0.5, fontSize: 24, bold: true, color: C.text2 });
      T(s, d, { x, y: 3.65, w: cw - 0.5, h: 1.2, fontSize: 18, color: C.text1 });
      T(s, q, { x, y: 5.15, w: cw - 0.5, h: 0.5, fontSize: 17, italic: true, color: C.accent1, fontFace: THEME.headFontFace });
    });
    T(s, "Free for riders. Spoken back in their own language.", { x: M, y: 6.0, w: CW, h: 0.45, fontSize: 18, color: C.accent5 });
  }

  // ------------------------------------------------------------ 8. Edge
  {
    const s = slide("Competitive edge and growth", "Hard to copy, easy to spread", A,
      "Hard to copy: trust (nothing saved without 'haan'; every number from the rider's own records, computed by our code). Data that grows with every rider: across riders, anonymised by area, a new rider or one in an unfamiliar area hears what riders like them earn there, at that hour, and whether orders come back. Checked knowledge: only official sources, re-checked automatically. How we grow: go where riders wait (restaurant clusters, dark stores, hubs); a phone that talks back is a 30-second demo; word of mouth plus a voice referral; fleet and EV-rental partners; a pilot in two cities. Platforms gain too: happier captains stay longer and work more peak hours, which means more orders served and more revenue for the platforms.");
    const half = CW / 2;
    T(s, "Hard to copy", { x: M, y: 2.2, w: half, h: 0.4, fontSize: 16, color: C.accent1 });
    points(s, [["Trust", "Nothing saved without “haan”"], ["Data across riders", "New riders learn which areas pay"], ["Checked knowledge", "Official sources only"]], M, 2.7, half - 0.5, { gap: 1.05 });
    T(s, "How we grow", { x: M + half, y: 2.2, w: half, h: 0.4, fontSize: 16, color: C.accent1 });
    points(s, [["Where riders wait", "Hubs, dark stores: a 30-second demo"], ["Word of mouth", "Plus a voice referral"], ["Fleet and EV partners", "Then a two-city pilot"]], M + half, 2.7, half - 0.5, { gap: 1.05 });
    T(s, "Happier captains stay longer and serve more orders. The platforms gain too.", { x: M, y: 6.05, w: CW, h: 0.45, fontSize: 18, color: C.text2, italic: true });
  }

  // ------------------------------------------------------------ 9. How it works
  pres.addSection({ title: D });
  {
    const s = slide("How it works, on Sarvam AI", "The AI understands. Our code decides what is true", D,
      "Sarvam AI speech to text, in 10 Indian languages and English. Our code cleans up numbers ('5 sau', '2 lakh', '3k') and hears 'haan' / 'nahi' itself. Sarvam AI's language model picks one of 12 actions by tool calling and fills it in: log money; correct, delete or change entries; summaries; best app, day, area or shift; a tip; targets and progress; how far a place is; ask anything; help. Our code validates the action, computes every rupee and reads it back. Guardrails check the reply. Sarvam AI words it in the rider's language and script, and Sarvam AI's voice speaks it. New riders sign up by voice: name, city, apps, no form. Maps: Geoapify.");
    const steps = [["Hear", "Sarvam AI, speech to text"], ["Understand", "Sarvam AI picks 1 of 12 actions"], ["Compute", "our code, every rupee"], ["Check", "our guardrails"], ["Speak", "Sarvam AI voice, in their language"]];
    const sw = CW / 5;
    steps.forEach(([h, d], i) => {
      const x = M + i * sw, code = i === 2 || i === 3;
      s.addShape(pres.shapes.OVAL, { x, y: 2.75, w: 0.62, h: 0.62, fill: { color: code ? C.accent2 : C.accent1 }, line: { type: "none" } });
      T(s, String(i + 1), { x, y: 2.75, w: 0.62, h: 0.62, fontSize: 20, color: C.background1, align: "center", valign: "middle" });
      if (i < 4) s.addShape(pres.shapes.LINE, { x: x + 0.75, y: 3.06, w: sw - 0.9, h: 0, line: { color: C.accent6, width: 1.5 } });
      T(s, h, { x, y: 3.65, w: sw - 0.2, h: 0.5, fontSize: 24, color: C.text2, bold: true });
      T(s, d, { x, y: 4.15, w: sw - 0.3, h: 0.8, fontSize: 16, color: C.accent5 });
    });
    T(s, [
      { text: "●  ", options: { color: C.accent1 } }, { text: "Sarvam AI      " },
      { text: "●  ", options: { color: C.accent2 } }, { text: "Our code      " },
      { text: "Maps: Geoapify      New riders sign up by voice", options: { color: C.accent5 } },
    ], { x: M, y: 5.6, w: CW, h: 0.4, fontSize: 16 });
  }

  // ------------------------------------------------------------ 10. GPS
  {
    const s = slide("Location-aware, on Geoapify", "Is that far trip worth it?", D,
      "The phone's GPS (opt-in Share location), rounded to about 110 m. Our code turns each point into a city, a named area and a shift, offline, so every entry knows where and when it was earned. 'How far is X': a misheard name ('madapur') is matched to our list of areas, then searched near the rider on Geoapify; road distance and time, or a straight line if the route fails. 'Is it worth going': our code compares the rider's own earnings in that area over the last 30 days with their usual day. 'Main kahan hoon?' names where they are. The city also tells the knowledge base which state's law applies. No maps app can say whether a trip is worth it: only Munshi has the rider's book.");
    panel(s, M, 2.2, 5.6, 3.3);
    T(s, [
      { text: "Rider", options: { fontSize: 14, color: C.accent5, breakLine: true } },
      { text: "“Whitefield kitna door hai, jaana worth hai?”", options: { breakLine: true } },
      { text: " ", options: { fontSize: 10, breakLine: true } },
      { text: "Munshi", options: { fontSize: 14, color: C.accent5, breakLine: true } },
      { text: "Road distance and time, and what you earned there against your usual day.", options: { color: C.accent1 } },
    ], { x: M + 0.4, y: 2.55, w: 4.8, h: 2.8, fontSize: 20, fontFace: THEME.headFontFace, color: C.text2 });
    points(s, [["Phone GPS", "Opt-in, rounded to about 110 m"], ["Areas and shifts", "Worked out offline by our code"], ["Road distance", "Geoapify, with a straight-line fallback"]], 7.2, 2.2, W - M - 7.2, { gap: 1.15 });
  }

  // ------------------------------------------------------------ 11. Data
  {
    const s = slide("The rider's data, on PostgreSQL", "The AI never writes to the database", D,
      "PostgreSQL in production (SQLite for development); every query filtered by rider; versioned migrations at start-up. Path 1, fixed actions: the AI only fills in fields; our code validates and calculates. Path 2, free questions (text-to-SQL): when no action fits, Sarvam AI writes one SQL query, run on a private read-only copy of only this rider's records; a database authorizer blocks writes, schema changes and file access; one statement, 1-second limit, 25 rows; one self-repair try on error; results checked. Path 3, changes by voice: one UPDATE or DELETE, dry-run on a copy, every row validated (at most 20), read back ('₹610 → ₹650, sahi hai?'), applied only after 'haan', all or nothing; if the AI's statement fails, the entry is found from the rider's own words.");
    const cw = CW / 3;
    const cols = [
      ["Fixed actions", "Log, summaries, targets", "The AI fills in fields. Our code does the maths."],
      ["Ask anything", "Text-to-SQL, when no action fits", "Read-only copy of one rider's data. 1 second, 25 rows."],
      ["Change by voice", "“610 wali entry 650 karo”", "Dry run, read back, applied only after “haan”."],
    ];
    cols.forEach(([h, sub, d], i) => {
      const x = M + i * cw;
      T(s, String(i + 1), { x, y: 2.25, w: 1, h: 0.8, fontSize: 40, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, h, { x, y: 3.1, w: cw - 0.4, h: 0.5, fontSize: 24, bold: true, color: C.text2 });
      T(s, sub, { x, y: 3.6, w: cw - 0.4, h: 0.45, fontSize: 16, italic: true, color: C.accent5 });
      T(s, d, { x, y: 4.15, w: cw - 0.5, h: 1.0, fontSize: 18, color: C.text1 });
    });
    T(s, "Every query is filtered by rider. No rider ever sees another's records.", { x: M, y: 5.85, w: CW, h: 0.45, fontSize: 18, color: C.accent1 });
  }

  // ------------------------------------------------------------ 12. RAG
  {
    const s = slide("Knowledge with sources (RAG)", "Official sources, or “I don't know”", D,
      "16 articles from official sources (PIB, ministries, state acts): e-Shram, Ayushman, accident and life insurance, pension; Karnataka and Rajasthan gig-worker laws and the Social Security Code; emergencies (112 / 108, PM-RAHAT road-accident treatment, Good Samaritan protection, police and FIR, Women Helpline); heat safety; online fraud. Retrieval, built by us: BM25 word search plus a search on 3-letter pieces of words (so 'ishram' finds e-Shram), merged with Reciprocal Rank Fusion; a relevance gate; a query rewrite into English for other scripts; follow-ups resolved from the conversation; state laws only for that state; past-review articles never used. Sarvam AI answers only from the passages and names the source; the answer is rejected if it cites nothing, states a number or names a scheme not in the passages, or is in the wrong language. Emergencies: 'call 112 or 108' always first, and the checked passage itself is spoken if the AI's answer fails a check. A monthly job re-checks every source page.");
    const steps = [["Search", "Two searches, merged (BM25 + RRF)"], ["Filter", "Only passages that fit the question"], ["Answer", "Only from those passages, source named"], ["Check", "Numbers, schemes and language verified"]];
    const sw = CW / 4;
    steps.forEach(([h, d], i) => {
      const x = M + i * sw;
      T(s, h, { x, y: 2.35, w: sw - 0.3, h: 0.5, fontSize: 26, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, d, { x, y: 2.95, w: sw - 0.5, h: 0.9, fontSize: 18, color: C.text1 });
    });
    panel(s, M, 4.5, CW, 1.3, "FBEFE8");
    T(s, [
      { text: "In an emergency, ", options: { bold: true, color: C.accent4 } },
      { text: "“call 112 or 108” always comes first. Never “I don't know”." },
    ], { x: M + 0.4, y: 4.5, w: CW - 0.8, h: 1.3, fontSize: 21, valign: "middle", color: C.text2 });
    small(s, "16 articles: e-Shram, Ayushman, insurance, pension, gig-worker laws, accident treatment, police, helplines.", 6.1);
  }

  // ------------------------------------------------------------ 13. Guardrails
  {
    const s = slide("Guardrails", "Every reply is checked before it is spoken", D,
      "Read back, then 'haan': nothing saved, changed or deleted without the rider's spoken yes. Number guard: blocks an amount the rider never said, or that isn't in their records. Code computes every figure. 'Say what was kept': income is never stated without what was left after costs. Fenced data access: no writes from free questions; no change without a dry run; no rider sees another's data. Source check on knowledge. Emergency first. Right language and script. Answer fits the question. Self-repair, then a safe fixed reply, never a crash. 'haan' and 'nahi' heard by our code. Location sent to maps only for a place question, rounded. Time limits on every step.");
    const half = CW / 2;
    points(s, [["Nothing saved without “haan”", null], ["No number the rider didn't say", null], ["Our code does every calculation", null], ["Always says what was kept", null]], M, 2.35, half - 0.4, { gap: 0.85, lead: 22 });
    points(s, [["Official sources only", null], ["Emergency help first", null], ["Their language and script", null], ["Safe fallback, never a crash", null]], M + half, 2.35, half - 0.4, { gap: 0.85, lead: 22 });
    small(s, "13 guardrails in total; the full list is in the speaker notes.", 6.1);
  }

  // ------------------------------------------------------------ 14. Interface
  {
    const s = slide("The interface", "One button. Speak. Hear what you kept", D,
      "Left: Munshi reads the entry back and waits for 'haan'; the Today strip shows earned, spent, really kept and the daily target. Right: after 'haan' it is saved, and the big mic button stays ready. With hands-free on, Munshi listens for 'haan' by itself. Replies come in Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia, English and Hinglish.");
    const h = 4.6, wa = h * 800 / 1342, wb = wa, hb = wb * 1086 / 800;
    s.addImage({ path: IMG("shot-a.png"), x: M, y: 2.05, w: wa, h, altText: "Entry read back, waiting for yes" });
    s.addImage({ path: IMG("shot-b2.png"), x: M + wa + 0.35, y: 2.05, w: wb, h: hb, altText: "Saved, with the big mic button" });
    const rx = M + wa + wb + 1.0;
    points(s, [["One big mic button", "Hands-free after the first tap"], ["Read back, then saved", "Nothing saved on a guess"], ["12 languages", "Spoken back in the rider's own"]], rx, 2.15, W - M - rx, { gap: 1.15 });
    T(s, [{ text: "Live: ", options: { color: C.accent5 } }, { text: LIVE, options: { hyperlink: { url: "https://" + LIVE } } }],
      { x: rx, y: 5.9, w: W - M - rx, h: 0.4, fontSize: 15 });
  }

  // ------------------------------------------------------------ 15. Risks
  pres.addSection({ title: R });
  {
    const s = slide("Risks and challenges", "We built the fallbacks first", R,
      "Speech mistakes: every entry read back and saved only after 'haan'; any entry fixable by voice. The AI gets a number or fact wrong: our code computes every figure; numbers the rider didn't say are blocked; scheme answers only from official sources. A wrong change: tried on a copy, read back, applied after 'haan'. Wrong answer in an emergency: 'call 112 or 108' first. Maps down or wrong place: straight-line distance, says which place it found; areas work offline. API cost: fewer AI calls, cached replies, cheaper speech models where quality allows. One AI provider: providers can be swapped; safe fixed reply on failure. Privacy: location opt-in, records private, no data sold, deletion on request. Scheme rules change: articles expire, sources re-checked. Habit: a useful answer on every entry, plus targets and streaks.");
    const rows = [
      ["Speech mistakes", "Read back, saved only after “haan”"],
      ["AI gets a number wrong", "Our code computes; unsaid numbers blocked"],
      ["Wrong answer in an emergency", "“Call 112 / 108” always first"],
      ["Maps service down", "Straight-line distance instead"],
      ["Privacy", "Location opt-in; no data sold"],
      ["Riders don't form the habit", "A useful answer on every entry"],
    ];
    rows.forEach(([a, b], i) => {
      const y = 2.25 + i * 0.68;
      T(s, a, { x: M, y, w: 5.0, h: 0.5, fontSize: 20, color: C.text2 });
      T(s, b, { x: M + 5.2, y, w: CW - 5.2, h: 0.5, fontSize: 20, color: C.accent5 });
    });
  }

  // ------------------------------------------------------------ 16. Close
  {
    const s = pres.addSlide({ masterName: "DARK", sectionTitle: R });
    T(s, "What the pilot must answer", { x: M, y: 0.9, w: CW, h: 0.8, fontSize: 34, color: C.background1, fontFace: THEME.headFontFace });
    T(s, [
      { text: "Speech accuracy on real roads", options: { breakLine: true } },
      { text: "Whether the daily habit sticks", options: { breakLine: true } },
      { text: "Cost per rider at scale", options: { breakLine: true } },
      { text: "Who pays: partners or platforms", options: {} },
    ], { x: M, y: 2.0, w: 6, h: 2.4, fontSize: 21, color: C.accent6, paraSpaceAfter: 8 });
    T(s, [
      { text: "Next", options: { color: C.accent2, breakLine: true } },
      { text: "Android hands-free app", options: { breakLine: true } },
      { text: "Rider groups, fleet and EV partners", options: { breakLine: true } },
      { text: "A pilot in two cities" },
    ], { x: 7.4, y: 2.0, w: W - M - 7.4, h: 2.4, fontSize: 21, color: C.background1, paraSpaceAfter: 8 });
    T(s, "Munshi helps riders know their real income, earn more from every hour, and get help when it matters. By voice, in their language.",
      { x: M, y: 5.0, w: CW, h: 1.0, fontSize: 26, color: C.background1, fontFace: THEME.headFontFace });
    T(s, LIVE + "   ·   " + CODE, { x: M, y: 6.75, w: CW, h: 0.3, fontSize: 12, color: C.accent6 });
    s.addNotes("Also unknown: whether riders will trust an app with their real income. Close: Munshi helps riders know their real income, earn more from every hour, and get help when it matters, by voice, in their language. Nothing is saved without 'haan', and the AI never says a number that isn't theirs.");
  }

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
