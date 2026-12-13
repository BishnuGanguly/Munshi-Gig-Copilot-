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
    accent1: "0F7B6F", accent2: "D98A2B", accent3: "3D5A80", accent4: "B4471B",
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

// A flow across the slide: [who, title, detail]. who picks the colour of its label.
const WHO = { sarvam: ["SARVAM AI", "accent1"], code: ["OUR CODE", "accent2"], db: ["POSTGRESQL", "accent3"],
  maps: ["GEOAPIFY", "accent4"], phone: ["THE PHONE", "accent5"], kb: ["KNOWLEDGE INDEX", "accent3"] };
function flow(s, steps, y = 2.2) {
  const n = steps.length, gap = 0.28, sw = (CW - gap * (n - 1)) / n;
  steps.forEach(([who, h, d], i) => {
    const x = M + i * (sw + gap), [label, col] = WHO[who];
    T(s, label, { x, y, w: sw, h: 0.28, fontSize: 11, bold: true, color: C[col], charSpacing: 1 });
    s.addShape(pres.shapes.RECTANGLE, { x, y: y + 0.34, w: sw, h: 0.05, fill: { color: C[col] }, line: { type: "none" } });
    T(s, h, { x, y: y + 0.55, w: sw, h: 0.45, fontSize: 18, bold: true, color: C.text2 });
    T(s, d, { x, y: y + 1.05, w: sw, h: 1.7, fontSize: 14, color: C.accent5 });
    if (i < n - 1) T(s, "›", { x: x + sw, y: y + 0.5, w: gap, h: 0.5, fontSize: 24, color: C.accent6, align: "center" });
  });
}
function example(s, rider, munshi, y = 5.2) {
  panel(s, M, y, CW, 0.95);
  T(s, [
    { text: "Rider  ", options: { color: C.accent5, fontSize: 13 } }, { text: rider + "      " },
    { text: "Munshi  ", options: { color: C.accent5, fontSize: 13 } }, { text: munshi, options: { color: C.accent1 } },
  ], { x: M + 0.3, y, w: CW - 0.6, h: 0.95, fontSize: 17, valign: "middle", fontFace: THEME.headFontFace, color: C.text2 });
}
function columns(s, cols, y = 2.15, size = 15) {
  const cw = CW / cols.length;
  cols.forEach(([h, list], i) => {
    const x = M + i * cw;
    T(s, h, { x, y, w: cw - 0.4, h: 0.45, fontSize: 19, bold: true, color: C.accent1 });
    T(s, list.map((t, k) => ({ text: t, options: { bullet: { indent: 14 }, paraSpaceAfter: 9, breakLine: k < list.length - 1 } })),
      { x, y: y + 0.55, w: cw - 0.45, h: 6.6 - y - 0.55, fontSize: size, color: C.text1 });
  });
}

// A 3 x 2 grid of guardrails: [never-do / rule, what it means, a real example].
function guards(s, list, tone) {
  const gap = 0.3, cw = (CW - 2 * gap) / 3, ch = 2.1;
  list.forEach(([h, d, eg], i) => {
    const x = M + (i % 3) * (cw + gap), y = 2.05 + Math.floor(i / 3) * (ch + gap);
    panel(s, x, y, cw, ch);
    T(s, String(i + 1).padStart(2, "0"), { x: x + 0.3, y: y + 0.22, w: 0.8, h: 0.4, fontSize: 16, color: tone ? C.accent3 : C.accent1, fontFace: THEME.headFontFace });
    T(s, h, { x: x + 0.3, y: y + 0.6, w: cw - 0.5, h: 0.45, fontSize: 20, bold: true, color: C.text2 });
    T(s, d, { x: x + 0.3, y: y + 1.05, w: cw - 0.5, h: 0.6, fontSize: 14, color: C.text1 });
    T(s, eg, { x: x + 0.3, y: y + 1.62, w: cw - 0.5, h: 0.35, fontSize: 13, italic: true, color: C.accent1, fontFace: THEME.headFontFace });
  });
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
      const y = 2.2 + i * 0.6;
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
      ["Real income, tracked", "Every app, cash and cost, logged by voice.", "“Aaj ₹1,150 bache.”"],
      ["More from every hour", "Which time, area and app pays them best, from their own data.", "“Whitefield jaana worth hai?”"],
      ["Help when it goes wrong", "Accident, theft, police: what to do first, and the help they're entitled to.", "“Accident ho gaya” → call 112 / 108"],
    ];
    gets.forEach(([h, d, q], i) => {
      const x = M + i * cw;
      T(s, String(i + 1), { x, y: 2.2, w: 1, h: 0.8, fontSize: 40, color: C.accent1, fontFace: THEME.headFontFace });
      T(s, h, { x, y: 3.05, w: cw - 0.15, h: 0.5, fontSize: 22, bold: true, color: C.text2 });
      T(s, d, { x, y: 3.65, w: cw - 0.5, h: 1.2, fontSize: 18, color: C.text1 });
      T(s, q, { x, y: 5.15, w: cw - 0.5, h: 0.5, fontSize: 17, italic: true, color: C.accent1, fontFace: THEME.headFontFace });
    });
    T(s, "Free for riders. Sign up by voice, no forms. Every reply spoken in their language.", { x: M, y: 6.0, w: CW, h: 0.45, fontSize: 18, color: C.accent5 });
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
    const s = slide("How it works: three Sarvam AI models, our code in between", "The AI understands. Our code decides what is true", D,
      "Sarvam AI speech to text, in 10 Indian languages and English. Our code cleans up numbers ('5 sau', '2 lakh', '3k') and hears 'haan' / 'nahi' itself. Sarvam AI's language model picks one of 12 actions by tool calling and fills it in: log money; correct, delete or change entries; summaries; best app, day, area or shift; a tip; targets and progress; how far a place is; ask anything; help. Our code validates the action, computes every rupee and reads it back. Guardrails check the reply. Sarvam AI words it in the rider's language and script, and Sarvam AI's voice speaks it. New riders sign up by voice: four spoken questions (name, city, apps, and whether to start with a sample book built for their city and apps), each read by our code, not the AI: a city is matched against the cities Munshi knows, apps against known spellings, and an answer that can't be read is asked again with a hint, never guessed. Nothing is stored until the last answer. Maps: Geoapify.");
    const steps = [["Hear", "Sarvam speech-to-text model"], ["Understand", "Sarvam language model picks 1 of 12 actions"], ["Compute", "our code and PostgreSQL, every rupee"], ["Check", "our guardrails"], ["Speak", "Sarvam language model words it; Sarvam voice model speaks it"]];
    const sw = CW / 5;
    steps.forEach(([h, d], i) => {
      const x = M + i * sw, code = i === 2 || i === 3;
      s.addShape(pres.shapes.OVAL, { x, y: 2.25, w: 0.62, h: 0.62, fill: { color: code ? C.accent2 : C.accent1 }, line: { type: "none" } });
      T(s, String(i + 1), { x, y: 2.25, w: 0.62, h: 0.62, fontSize: 20, color: C.background1, align: "center", valign: "middle" });
      if (i < 4) s.addShape(pres.shapes.LINE, { x: x + 0.75, y: 2.56, w: sw - 0.9, h: 0, line: { color: C.accent6, width: 1.5 } });
      T(s, h, { x, y: 3.15, w: sw - 0.2, h: 0.5, fontSize: 24, color: C.text2, bold: true });
      T(s, d, { x, y: 3.65, w: sw - 0.3, h: 0.8, fontSize: 16, color: C.accent5 });
    });
    T(s, [
      { text: "●  ", options: { color: C.accent1 } }, { text: "Sarvam AI      " },
      { text: "●  ", options: { color: C.accent2 } }, { text: "Our code      " },
      { text: "Maps: Geoapify", options: { color: C.accent5 } },
    ], { x: M, y: 5.0, w: CW, h: 0.4, fontSize: 16 });
    panel(s, M, 5.6, CW, 0.95);
    T(s, [
      { text: "New rider? Sign-up is voice too. ", options: { bold: true, color: C.accent1 } },
      { text: "Name, city and apps: four spoken questions, no form. Our code reads each answer and asks again rather than guess." },
    ], { x: M + 0.3, y: 5.6, w: CW - 0.6, h: 0.95, fontSize: 17, valign: "middle", color: C.text2 });
  }

  // ------------------------------------------------------------ DB
  {
    const s = slide("The database we maintain", "PostgreSQL holds every rider's book", D,
      "PostgreSQL in production, SQLite for local development, with versioned schema migrations applied safely at start-up. Tables: users (language, state); transactions (amount, type, category, app, day, and the area and shift it was earned in); targets (the daily income target and when it applies from); pending (an entry or change waiting for the rider's yes, dropped after 30 minutes); messages (every exchange: what was heard, the reply, the language, how long it took, which action ran); presence (where and when the app was used, only with location sharing on, rounded to about 110 m, deleted after 120 days). Every query is filtered by rider. The knowledge base has its own index, apart from the money database: articles with their source and review date, the passages, a whole-word index and a 3-letter-piece index for misheard words, and a trace of every question asked.");
    const rows = [
      ["transactions", "every income, cost and saving: app, day, area, shift"],
      ["targets", "the rider's daily income target"],
      ["pending", "what is waiting for “haan” (30 minutes)"],
      ["messages", "every exchange: heard, replied, language, time"],
      ["presence", "where and when (opt-in, rounded, 120 days)"],
      ["users", "language and state"],
    ];
    rows.forEach(([t, d], i) => {
      const y = 2.2 + i * 0.6;
      T(s, t, { x: M, y, w: 2.3, h: 0.45, fontSize: 19, bold: true, color: C.accent3 });
      T(s, d, { x: M + 2.4, y, w: 5.0, h: 0.45, fontSize: 17, color: C.text1 });
    });
    panel(s, 8.6, 2.15, W - M - 8.6, 3.55);
    T(s, "Knowledge index", { x: 8.9, y: 2.4, w: 3.5, h: 0.4, fontSize: 19, bold: true, color: C.accent3 });
    T(s, ["16 official articles, each with a source and review date", "Passages, searched two ways", "A trace of every question"].map((t, k, a) => ({ text: t, options: { bullet: { indent: 14 }, paraSpaceAfter: 8, breakLine: k < a.length - 1 } })),
      { x: 8.9, y: 2.95, w: W - M - 9.2, h: 2.6, fontSize: 16, color: C.text1 });
    T(s, "Every query is filtered by rider. Migrations run safely at start-up.", { x: M, y: 6.05, w: CW, h: 0.45, fontSize: 17, color: C.accent5 });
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

  // ------------------------------------------------------------ Flow: logging
  {
    const s = slide("Flow 1: logging money", "One sentence in, a checked entry in the database", D,
      "Sarvam speech-to-text turns the voice note into text in the rider's language. Our code turns amounts in words into digits ('dhai sau' → 250) and answers yes/no itself. The Sarvam language model picks log_entries and fills in app, amount and type (tool calling). Our code drops any amount the rider never said, checks range, date, app and category, asks 'income or expense?' when unclear, and stamps the area and shift from the phone. The entry waits in the pending table and is read back; only on 'haan' is it written to transactions. Our code then computes today's income, costs, what is left and the gap to the target; the Sarvam language model rewords that sentence (it may not add or drop a number), and the Sarvam voice model speaks it.");
    flow(s, [
      ["sarvam", "Hear", "Speech-to-text, in the rider's language"],
      ["sarvam", "Understand", "The language model picks “log money”, fills app, amount, type"],
      ["code", "Check", "Amounts the rider said? Valid app, date, range? Area and shift added"],
      ["db", "Wait, then save", "Held in pending, read back, written to transactions on “haan”"],
      ["code", "Compute", "Today's earnings, costs, what's left, gap to target"],
      ["sarvam", "Reply", "Reworded in their language, numbers checked, spoken"],
    ]);
    example(s, "“aaj Swiggy se 1400, petrol 250”", "“Sahi hai?” … “Save ho gaya. ₹1,150 bache.”");
  }

  // ------------------------------------------------------------ Flow: insights
  {
    const s = slide("Flow 2: insights", "The AI chooses what to look at. Our code finds the answer", D,
      "Questions like 'kaunsa din sabse accha jaata hai?', 'kaunsi app zyada deti hai?' or 'kya karun?'. The Sarvam language model picks what to look at: analyze (weekday, app, area, shift, cost or week), suggest, or, when no action fits, it writes one read-only SQL query (ask_data). Our code computes the table from PostgreSQL, per working day so days off don't distort it, leaving out today and part weeks. For a tip, our code finds the candidates with enough data (rest day, rising cost, target that rarely fits, the app that pays most per day after its own costs, penalties adding up); the language model chooses the one that fits the rider and words it. Every number it says must be in the computed facts, or the fixed sentence is said instead. After every save, our code also picks one insight by fixed priority: target reached, how far above or below it, a cost's share of the week, or the day's profit.");
    flow(s, [
      ["sarvam", "Hear", "“kaunsi app zyada deti hai?”"],
      ["sarvam", "Choose", "The language model picks what to compare: day, app, area, shift, cost"],
      ["db", "Compute", "Our code reads PostgreSQL, per working day, after the app's own costs"],
      ["code", "Pick", "Only findings with enough data; the model chooses the best fit"],
      ["sarvam", "Reply", "Worded from the computed facts only, spoken"],
    ]);
    example(s, "“kaunsi app zyada deti hai?”", "Which app pays them more per working day, after its own costs.");
  }

  // ------------------------------------------------------------ Flow: location
  {
    const s = slide("Flow 3: location-based insights", "Where and when they earn best, from their own GPS", D,
      "With Share location on, the phone sends its position with each message and now and then while the app is open. Our code rounds it to about 110 m and turns it into a city, a named area and a shift, offline, with no map call; each entry is stamped with that area and shift. 'Which area pays me best at dinner?' is computed from the rider's own entries per working day in each area and shift. 'Whitefield kitna door hai, jaana worth hai?': the spoken name is matched to our list of areas, then searched near the rider on Geoapify (place search and road distance and time; a straight line if the route fails; a match more than 50 km away is refused; a position older than 30 minutes is not used). Our code then compares what the rider earned a day in that area over 30 days with their usual day. 'Main kahan hoon?' names where they are. Free questions can also use the rider's position: the SQL sandbox has here_area() and km().");
    flow(s, [
      ["phone", "Where am I", "GPS, opt-in, rounded to ~110 m"],
      ["code", "Area and shift", "Named area and shift worked out offline; stamped on every entry"],
      ["maps", "How far", "Geoapify finds the place and road distance and time"],
      ["db", "Worth it?", "Their earnings in that area vs their usual day"],
      ["sarvam", "Reply", "Worded in their language, numbers checked, spoken"],
    ]);
    example(s, "“Whitefield jaana worth hai?”", "Road distance and time, and what they earned there vs a usual day.");
  }

  // ------------------------------------------------------------ Flow: retrieval
  {
    const s = slide("Flow 4: retrieval (RAG)", "Official sources, or “I don't know”", D,
      "16 articles from official sources (PIB, ministries, state acts): e-Shram, Ayushman, accident and life insurance, pension; Karnataka and Rajasthan gig-worker laws and the Social Security Code; emergencies (112 / 108, PM-RAHAT road-accident treatment, Good Samaritan protection, police and FIR, Women Helpline); heat safety; online fraud. Search: two full-text indexes, whole words (BM25) and 3-letter pieces (so 'ishram' finds e-Shram), merged by Reciprocal Rank Fusion. Filter: a relevance gate (enough of the question's words in the passage), state laws only for the rider's state, articles past their review date never used, the 'call 112 / 108' passage first in an emergency, at most 3 passages per article. If nothing passes, the Sarvam language model rewrites the question into an English search, or resolves a follow-up ('aur documents?') from the conversation, and we search again. The language model answers only from the passages and cites them; the answer is rejected if it cites nothing, adds a number or a scheme name not in the passages, is too long, or is in the wrong language. In an emergency the checked passage itself is spoken, translated. All within a 10-second budget; a monthly job re-checks every source page.");
    flow(s, [
      ["sarvam", "Hear", "The question, any language"],
      ["kb", "Search", "Two indexes (words and 3-letter pieces), merged by rank"],
      ["code", "Filter", "Fits the question? Right state? Still current?"],
      ["sarvam", "Rewrite", "Nothing found: rewritten in English, or a follow-up resolved, then searched again"],
      ["sarvam", "Answer", "Only from those passages, source named"],
      ["code", "Verify", "Citations, numbers, scheme names, language"],
    ]);
    panel(s, M, 5.2, CW, 0.95, "FBEFE8");
    T(s, [
      { text: "In an emergency, ", options: { bold: true, color: C.accent4 } },
      { text: "“call 112 or 108” always comes first. Never “I don't know”." },
    ], { x: M + 0.3, y: 5.2, w: CW - 0.6, h: 0.95, fontSize: 19, valign: "middle", color: C.text2 });
  }

  // ------------------------------------------------------------ Guardrails 1
  {
    const s = slide("Guardrails 1 of 2: the AI", "What the AI is never allowed to do", D,
      "Each of these is enforced in code, and each was added after we saw the failure in testing with the real model. 1. Invent a number: any amount in the AI's action that the rider never said is refused (the number guard); the same check runs on every reworded reply, insight and tip, which may only use numbers our code computed. 2. Do the maths: every rupee is computed by our code and the database; the AI only words it. 3. Save without a yes: every entry, change or deletion is read back and waits for 'haan'; a waiting entry expires after 30 minutes. 4. Write to the database: the AI never touches the live database; it only proposes an action or a statement, which runs on a throwaway copy, and our code checks it and saves only after 'haan'. (Also: income is never said without what was kept and the gap to the target.) 5. Guess: if it's unclear whether money came in or went out, Munshi asks; a correction that names a different entry goes to that entry, not the last one. 6. Reply in the wrong script: a Tamil question must get Tamil script; one retry, then a safe fixed reply. Also: the rider's words are passed as data and instructions inside them are ignored; amounts must be ₹1 to ₹50,000, with no future dates and nothing older than 90 days.");
    guards(s, [
      ["Invent a number", "Any amount the rider never said is refused, in actions and in replies.", "Rider said 610, the AI wrote 650: blocked"],
      ["Do the maths", "Every rupee comes from our code and the database. The AI only words it.", "“₹1,150 bache” is computed, not generated"],
      ["Save without a yes", "Every entry, change or deletion is read back and waits for “haan”.", "“Swiggy ₹1,400, petrol ₹250. Sahi hai?”"],
      ["Write to the database", "It never touches the live database. Our code makes every write itself.", "Its UPDATE is discarded; our code applies it"],
      ["Fill in the blanks", "Unclear? It asks. A correction goes to the entry the rider named.", "“1400 aaye ya gaye?”"],
      ["Reply in the wrong script", "A Tamil question gets a Tamil answer, or one retry, then a safe reply.", "Tamil in Roman letters: rejected"],
    ]);
  }

  // ------------------------------------------------------------ Guardrails 2
  {
    const s = slide("Guardrails 2 of 2: the data", "How the rider's records and answers stay safe", D,
      "1. Never left hanging: if a model call fails or is slow, the rider still gets a safe fixed reply in time (every step has a time budget; knowledge answers 10 seconds); if the voice fails, the text reply still arrives. 2. One rider, one book: every query is filtered by rider; the AI's own SQL runs on a throwaway copy holding only this rider's rows, under an authorizer that allows reading and nothing else, with a time and row limit. (Also: changes the AI writes are dry-run on a copy, at most 20 rows, no new rows, applied all or nothing and only if the entries haven't changed since; if its statement fails, the entry is found from the rider's own words.) 3. Wrong-looking answers are asked again: a query kept to today when no day was named, one that skips two rows, an area left blank, or a date expression that would silently return nothing; plus one self-repair on error. 4. Sources or silence: a passage is used only if it fits the question; state laws only for that state; expired articles never; the answer must cite passages and add no number or scheme name. 5. Emergency first: 'call 112 or 108' always first; if the AI's answer fails a check, the checked passage itself is spoken, translated. 6. Location stays private: opt-in, rounded to about 110 m, deleted after 120 days, and 'forget' deletes it; a stale position or a place found far away is not used.");
    guards(s, [
      ["Never left hanging", "If the AI fails or is slow, a safe fixed reply comes in time.", "Every step has a time budget"],
      ["One rider, one book", "Every query is filtered by rider. The AI's own SQL sees only their rows.", "Read-only: no other rider, no write, no file"],
      ["Odd answers re-asked", "A query that looks wrong gets one guided retry.", "“kul kitna kamaya” kept to today: re-asked"],
      ["Sources, or silence", "Only passages that fit; must cite; no new numbers or scheme names.", "No match: “I don't know”, not a guess"],
      ["Emergency first", "“Call 112 or 108” always leads, even if the AI's answer fails.", "“accident ho gaya” → 112 / 108"],
      ["Location stays private", "Opt-in, rounded to ~110 m, deleted after 120 days.", "“forget” deletes every place"],
    ], "red");
  }

  // ------------------------------------------------------------ Risks we handle
  pres.addSection({ title: R });
  {
    const s = slide("Risks and challenges 1 of 2", "Risks we have already handled", R,
      "Speech on real roads: the input is processed before the AI sees it (spoken amounts to digits, misheard app names corrected, noise and silence checked), and every entry is read back and saved only after 'haan'; any entry is fixable by voice. The AI gets a number or fact wrong: our code computes every figure; numbers the rider didn't say are blocked; scheme answers only from official sources. AI service down or slow: every step has a time budget and a safe fixed reply, so the rider is never left waiting; speech-to-text has a backup provider and the voice falls back to an older Sarvam voice model; the text reply always shows. Wrong answer in an emergency: 'call 112 or 108' first. Maps down or wrong place: straight-line distance, says which place it found; areas work offline. Scheme rules change: every article has a review date and is not used past it; a monthly job re-checks each source page. Data privacy: every query is filtered by rider, so no rider can see another's records; location is opt-in, rounded and deleted after 120 days; no data sold.");
    const rows = [
      ["Speech on real roads", "Input cleaned first; read back before saving"],
      ["AI gets a number wrong", "Our code computes; unsaid numbers blocked"],
      ["AI service down or slow", "Safe fixed reply in time; backup voice model"],
      ["Wrong answer in an emergency", "“Call 112 / 108” always first"],
      ["Maps service down", "Straight-line distance instead"],
      ["Scheme rules change", "Articles expire; sources re-checked monthly"],
      ["Data privacy", "No rider can see another rider's data"],
    ];
    rows.forEach(([a, b], i) => {
      const y = 2.2 + i * 0.6;
      T(s, a, { x: M, y, w: 5.0, h: 0.5, fontSize: 20, color: C.text2 });
      T(s, b, { x: M + 5.2, y, w: CW - 5.2, h: 0.5, fontSize: 20, color: C.accent5 });
    });
  }

  // ------------------------------------------------------------ Challenges still open
  {
    const s = slide("Risks and challenges 2 of 2", "Challenges still open", R,
      "Habit adoption: whether riders talk to Munshi every day is unknown until a pilot; our first bet is a useful answer on every entry, plus targets and streaks. Trust: riders may hesitate to tell an app what they really earn; records are private, no rider sees another's, no data is sold. API cost: every voice message calls speech-to-text, the language model and the voice model; we already skip the model for yes/no and keep replies short, and we are exploring a local text-to-speech model, the largest per-message cost. Patchy network: every reply needs a connection and there is no offline mode yet; the text reply shows first and the voice follows. Hands-free on the bike: today it is tap-to-talk in a browser; next is an Android hands-free app. Who pays: free for riders, so revenue must come from partners (fleets, EV, insurers) or platforms. Also: regional-language test sentences still need review by native speakers.");
    guards(s, [
      ["Habit adoption", "Will riders talk to it every day? Unknown until a pilot.", "First bet: targets and streaks"],
      ["Trust with real income", "Riders may hesitate to tell an app what they earn.", "Private by design; no data sold"],
      ["API cost", "Every voice message calls three AI models.", "Exploring a local text-to-speech model"],
      ["Patchy network", "Every reply needs a connection; no offline mode yet.", "Text shows first, voice follows"],
      ["Hands-free on the bike", "Today it is tap-to-talk in a browser.", "Next: an Android hands-free app"],
      ["Who pays", "Free for riders, so revenue must come from others.", "Fleet, EV and insurance partners"],
    ], "red");
  }

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
