// Builds the evaluation round 1 deck: node build_deck.js [out.pptx]
// Content source: docs/pitch/EVALUATION_ROUND1_CONTENT.md. Edit text here, rebuild, re-check.
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require(process.env.APPLY_THEME || "./apply_theme.js");

const OUT = process.argv[2] || "Munshi_Evaluation_Round1.pptx";
const IMG = (f) => path.join(__dirname, "img", f);

const THEME = {
  name: "Munshi",
  headFontFace: "Arial",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "13302C", lt1: "FFFFFF", dk2: "0B3B36", lt2: "EAF5F2",
    accent1: "0F8C7E", accent2: "E8962E", accent3: "2E7D32", accent4: "B4471B",
    accent5: "5B6B68", accent6: "C9E7E0", hlink: "0F8C7E", folHlink: "5B6B68",
  },
};
const HEX = THEME.colors;
const LIVE = "bishnuganguly-munshi-gig-copilot.hf.space";
const CODE = "github.com/BishnuGanguly/Munshi-Gig-Copilot-";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Munshi: evaluation round 1";
const C = pres.SchemeColor;

// ---------------------------------------------------------------- layouts
const W = 13.333, M = 0.6, CW = W - 2 * M;
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { text: { text: "Munshi  ·  Evaluation round 1", options: { x: M, y: 7.08, w: 6, h: 0.28, fontSize: 10, color: C.accent5, margin: 0 } } },
    { placeholder: { options: { name: "kicker", type: "body", x: M, y: 0.32, w: CW, h: 0.3, fontSize: 12, bold: true, color: C.accent1, charSpacing: 2, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.62, w: CW, h: 0.95, fontSize: 28, bold: true, color: C.text2, valign: "top", align: "left", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: W - M - 0.6, y: 7.08, w: 0.6, h: 0.28, fontSize: 10, color: C.accent5, align: "right" },
});
pres.defineSlideMaster({
  title: "DARK",
  background: { color: C.text2 },
  objects: [],
});

// ---------------------------------------------------------------- helpers
const icons = {};
async function icon(name, color) {
  const key = name + color;
  if (!icons[key]) {
    const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(fa[name], { color: "#" + color, size: 256 }));
    const buf = await sharp(Buffer.from(svg)).png().toBuffer();
    icons[key] = "image/png;base64," + buf.toString("base64");
  }
  return icons[key];
}
const shadow = () => ({ type: "outer", color: "0B3B36", opacity: 0.12, blur: 8, offset: 2, angle: 90 });
function card(s, x, y, w, h, opts = {}) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, rectRadius: 0.12, fill: { color: opts.fill || C.background1 },
    line: opts.line ? { color: opts.line, width: 1 } : { type: "none" },
    shadow: opts.flat ? undefined : shadow(), objectName: opts.name,
  });
}
function T(s, text, o) {
  s.addText(text, { isTextBox: true, margin: 0, fontSize: 14, color: C.text1, valign: "top", fontFace: undefined, ...o });
}
async function iconDot(s, x, y, d, name, fill = C.accent1, fg = "FFFFFF") {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { type: "none" } });
  const p = d * 0.27;
  s.addImage({ data: await icon(name, fg), x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p });
}
function numDot(s, x, y, d, n, fill = C.accent1) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { type: "none" } });
  T(s, String(n), { x, y, w: d, h: d, align: "center", valign: "middle", bold: true, color: C.background1, fontSize: 14 });
}
// Bulleted paragraphs, each "lead" in bold followed by the rest.
function items(list, o = {}) {
  const runs = [];
  list.forEach((it, i) => {
    const last = i === list.length - 1;
    const [lead, rest] = Array.isArray(it) ? it : [null, it];
    const para = { bullet: lead || o.bullet === false ? false : { indent: 14 }, paraSpaceAfter: o.gap ?? 6 };
    if (lead) {
      runs.push({ text: lead + (rest ? " " : ""), options: { ...para, bold: true, color: o.leadColor || C.text2, breakLine: !rest && !last } });
      if (rest) runs.push({ text: rest, options: { breakLine: !last } });
    } else runs.push({ text: rest, options: { ...para, breakLine: !last } });
  });
  return runs;
}
function slide(kicker, title, section) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  return s;
}
function source(s, text) {
  T(s, text, { x: M, y: 6.72, w: CW, h: 0.3, fontSize: 10, italic: true, color: C.accent5 });
}

(async () => {
  // ================================================================ 1. Title
  pres.addSection({ title: "Opening" });
  {
    const s = pres.addSlide({ masterName: "DARK", sectionTitle: "Opening" });
    await iconDot(s, M, 0.9, 0.9, "FaRupeeSign", C.accent1);
    T(s, "Munshi", { x: M, y: 2.0, w: 7, h: 1.1, fontSize: 60, bold: true, color: C.background1, fontFace: THEME.headFontFace });
    T(s, "The rider's voice accountant", { x: M, y: 3.1, w: 7, h: 0.6, fontSize: 26, color: C.accent6 });
    T(s, [
      { text: "Gross is not net. ", options: { bold: true, color: C.accent2 } },
      { text: "Munshi tells India's gig riders what they really kept, by voice, in their own language." },
    ], { x: M, y: 3.95, w: 6.6, h: 1.0, fontSize: 18, color: C.background1 });
    T(s, [
      { text: "Live: ", options: { bold: true, color: C.accent6 } },
      { text: LIVE, options: { hyperlink: { url: "https://" + LIVE }, color: C.background1, breakLine: true } },
      { text: "Code: ", options: { bold: true, color: C.accent6 } },
      { text: CODE, options: { hyperlink: { url: "https://" + CODE }, color: C.background1 } },
    ], { x: M, y: 5.45, w: 7, h: 0.7, fontSize: 13 });
    T(s, "Built on Sarvam AI  ·  Scaler × Wispr Flow hackathon  ·  Evaluation round 1",
      { x: M, y: 6.7, w: 8, h: 0.3, fontSize: 11, color: C.accent6 });
    s.addImage({ path: IMG("shot-a.png"), x: 8.7, y: 0.55, w: 3.85, h: 3.85 * 1342 / 800, rounding: false,
      objectName: "App screenshot", altText: "Munshi app: today's earnings and a logged entry" });
    s.addNotes("Riders work 60-hour weeks and spend about half of what they earn on running the vehicle. Most never find out what they really keep. Munshi tells them, without them touching the phone.");
  }

  // ================================================================ 2. Users and pain
  pres.addSection({ title: "Problem and market opportunity" });
  {
    const s = slide("Problem  ·  Our users", "Gig riders earn all day, but never know what they really kept", "Problem and market opportunity");
    const riders = [
      ["FaUtensils", "Food delivery", "Swiggy, Zomato", "Fuel every day, incentives and penalties", true],
      ["FaShoppingBag", "Quick commerce", "Blinkit, Zepto", "Many short trips from dark stores", true],
      ["FaMotorcycle", "Bike taxi", "Rapido, Uber Moto", "Commission per ride, long waits", false],
      ["FaCar", "Cab", "Uber, Ola", "CNG, tolls, car EMI", false],
    ];
    const cw = (CW - 3 * 0.2) / 4;
    for (let i = 0; i < 4; i++) {
      const [ic, name, apps, cost, start] = riders[i];
      const x = M + i * (cw + 0.2), y = 1.6;
      card(s, x, y, cw, 1.42, { fill: start ? C.background2 : C.background1, name: "Rider " + name });
      await iconDot(s, x + 0.2, y + 0.2, 0.5, ic);
      T(s, name, { x: x + 0.82, y: y + 0.2, w: cw - 0.95, h: 0.3, fontSize: 15, bold: true, color: C.text2 });
      T(s, apps, { x: x + 0.82, y: y + 0.5, w: cw - 0.95, h: 0.25, fontSize: 12, color: C.accent5 });
      T(s, cost, { x: x + 0.2, y: y + 0.88, w: cw - 0.4, h: 0.45, fontSize: 12.5, color: C.text1 });
      if (start) {
        s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x + cw - 1.25, y: y - 0.14, w: 1.1, h: 0.28, rectRadius: 0.14, fill: { color: C.accent2 }, line: { type: "none" } });
        T(s, "Where we start", { x: x + cw - 1.25, y: y - 0.14, w: 1.1, h: 0.28, fontSize: 9.5, bold: true, color: C.background1, align: "center", valign: "middle" });
      }
    }
    T(s, [
      { text: "What they share:  ", options: { bold: true, color: C.text2 } },
      { text: "10–11 hours a day on the road, phone mounted  ·  paid by 2–3 apps at once, in cash and UPI  ·  speak their own language more easily than they type English" },
    ], { x: M, y: 3.2, w: CW, h: 0.5, fontSize: 13 });
    const pains = [
      ["Gross is not net", "Fuel, EMI, penalties and recharges take about half of what they earn. No app adds it up, so a busy day can look like a good one."],
      ["The empty ride home", "A late-night order takes them far from home, into an area with no orders back. They ride back empty, losing fuel and an hour, with no way to judge the trip first."],
      ["Help they don't know about", "₹20-a-year accident insurance, free treatment after a road accident, what to do after a theft. It exists, but nobody tells them, in their language, when they need it."],
    ];
    const pw = (CW - 2 * 0.25) / 3;
    pains.forEach(([h, b], i) => {
      const x = M + i * (pw + 0.25), y = 3.85;
      card(s, x, y, pw, 2.2, { name: "Pain " + (i + 1) });
      numDot(s, x + 0.22, y + 0.22, 0.42, i + 1, C.accent4);
      T(s, h, { x: x + 0.78, y: y + 0.26, w: pw - 0.95, h: 0.36, fontSize: 16, bold: true, color: C.text2 });
      T(s, b, { x: x + 0.22, y: y + 0.8, w: pw - 0.44, h: 1.3, fontSize: 13 });
    });
    T(s, [
      { text: "Why it stays unsolved: ", options: { bold: true, color: C.accent4 } },
      { text: "typing expenses into an app, in English, at a traffic signal, never happens." },
    ], { x: M, y: 6.22, w: CW, h: 0.35, fontSize: 14 });
    source(s, "Sources: Dvara Research diary study as reported by NCAER (running costs about 53% of gross); IDinsight (hours worked).");
    s.addNotes("Ravi delivers for Swiggy and Zomato in Bengaluru. At 11 pm an order takes him 12 km out, and he rides back empty. At month end he can't say what he actually kept.");
  }

  // ================================================================ 3. Opportunity
  {
    const s = slide("Market opportunity", "Millions of riders, and no tool built for them", "Problem and market opportunity");
    const stats = [
      ["23.5M", "gig workers in India by 2029–30, up from 12M today"],
      ["~6M", "active delivery and ride-hailing workers: our first market"],
      ["~½", "of what a rider earns goes on running costs that nobody shows them"],
    ];
    const sw = (CW - 2 * 0.3) / 3;
    stats.forEach(([n, l], i) => {
      const x = M + i * (sw + 0.3), y = 1.85;
      card(s, x, y, sw, 2.3, { fill: i === 0 ? C.text2 : C.background2, flat: true, name: "Stat " + (i + 1) });
      T(s, n, { x: x + 0.3, y: y + 0.35, w: sw - 0.6, h: 0.95, fontSize: 48, bold: true, color: i === 0 ? C.background1 : C.accent1, fontFace: THEME.headFontFace });
      T(s, l, { x: x + 0.3, y: y + 1.35, w: sw - 0.6, h: 0.8, fontSize: 15, color: i === 0 ? C.accent6 : C.text1 });
    });
    await iconDot(s, M, 4.55, 0.55, "FaArrowRight", C.accent2);
    T(s, [
      { text: "The next market: ", options: { bold: true, color: C.text2 } },
      { text: "auto drivers, street vendors and other daily-paid workers have the same need: money that comes in all day, and costs nobody adds up." },
    ], { x: M + 0.8, y: 4.55, w: CW - 0.8, h: 0.6, fontSize: 15, valign: "middle" });
    card(s, M, 5.4, CW, 1.05, { fill: C.background2, flat: true, name: "Quote" });
    T(s, "“Every rider's phone already tells them their gross. Nobody tells them their net.”",
      { x: M + 0.35, y: 5.4, w: CW - 0.7, h: 1.05, fontSize: 22, italic: true, bold: true, color: C.text2, valign: "middle" });
    source(s, "Sources: Government of India estimates cited in the Economic Survey 2025–26; Redseer.");
    s.addNotes("Every rider's phone already tells them their gross. Nobody tells them their net.");
  }

  // ================================================================ 4. Today
  pres.addSection({ title: "Competitive edge and adoption potential" });
  {
    const s = slide("Competition  ·  How riders manage today", "Today the hisaab is in the rider's head, or nowhere", "Competitive edge and adoption potential");
    const rows = [
      ["Memory or a notebook", "No totals, no costs, forgotten by evening"],
      ["A phone calculator, adding each app's payout", "Typed by hand, nothing saved, costs not taken off"],
      ["Each app's earnings screen", "One app only, and gross only: no fuel, EMI or penalties"],
      ["Expense apps that read bank SMS", "Miss cash; English; nothing on earnings per app"],
      ["Voice assistants and chatbots", "Keep no record of the rider's money; can make numbers up"],
    ];
    const head = { bold: true, color: C.background1, fill: { color: C.accent1 }, fontSize: 14 };
    s.addTable([
      [{ text: "What they use", options: head }, { text: "What it misses", options: head }],
      ...rows.map(([a, b]) => [{ text: a, options: { bold: true, color: C.text2 } }, { text: b }]),
    ], { x: M, y: 1.75, w: 7.9, colW: [3.4, 4.5], fontSize: 14, color: C.text1, rowH: 0.72, valign: "middle",
      border: { type: "solid", pt: 0.75, color: "C9E7E0" }, fill: { color: "FFFFFF" }, margin: [4, 8, 4, 8] });
    card(s, 9.0, 1.75, CW - 8.4, 4.32, { fill: C.text2, name: "Competitor callout" });
    await iconDot(s, 9.35, 2.1, 0.7, "FaRedo", C.accent2);
    T(s, "Our real competitor is the habit of not tracking", { x: 9.35, y: 3.0, w: 3.05, h: 1.2, fontSize: 21, bold: true, color: C.background1 });
    T(s, "No product we know of brings together all apps, cash and costs, by voice, in Indian languages, for gig riders.",
      { x: 9.35, y: 4.3, w: 3.05, h: 1.6, fontSize: 14, color: C.accent6 });
  }

  // ================================================================ 5. Switch + voice first
  {
    const s = slide("Adoption  ·  Why riders switch", "Speak once, hear what you really kept, and why it has to be voice", "Competitive edge and adoption potential");
    const colW = (CW - 0.3) / 2;
    card(s, M, 1.7, colW, 4.85, { name: "Why they switch" });
    await iconDot(s, M + 0.3, 1.92, 0.5, "FaThumbsUp");
    T(s, "Why they switch", { x: M + 0.95, y: 1.97, w: 4, h: 0.4, fontSize: 18, bold: true, color: C.text2 });
    T(s, items([
      ["One sentence, done.", "“aaj Swiggy se 1400 aaye aur petrol 250 ka dala” saves both."],
      ["The answer they never had,", "after every entry: “₹1,150 bache. Target ke liye ₹100 aur.”"],
      ["Ask anything about their money:", "“is hafte petrol pe kitna gaya?”"],
      ["Where to work, from GPS:", "real road distance, and what they earned in that area against their usual day. Skip the far trip that ends empty."],
      ["Help when it matters:", "“accident ho gaya” → “call 112 or 108 first”, then the free treatment they're entitled to."],
      ["Free for riders.", ""],
    ], { gap: 7 }), { x: M + 0.3, y: 2.6, w: colW - 0.6, h: 3.85, fontSize: 13.5 });
    const x2 = M + colW + 0.3;
    card(s, x2, 1.7, colW, 4.85, { fill: C.background2, flat: true, name: "Why voice first" });
    await iconDot(s, x2 + 0.3, 1.92, 0.5, "FaMicrophone", C.accent2);
    T(s, "Why voice first is required", { x: x2 + 0.95, y: 1.97, w: 5, h: 0.4, fontSize: 18, bold: true, color: C.text2 });
    T(s, items([
      ["The money moves while they ride.", "A payout between orders, fuel at a pump: captured in the moment, not forgotten by night."],
      ["Safety.", "Hands on the handlebar, eyes on the road. Speaking to a mounted phone is safe; typing is not."],
      ["Language, not literacy.", "Riders speak Hindi, Bengali, Tamil or Hinglish easily; forms and menus are in English."],
      ["Speed.", "One sentence replaces several form fields. A habit has to take seconds."],
      ["Answers they can hear.", "“₹1,150 bache” is spoken: no screen while riding."],
      ["Hands-free, start to finish.", "One tap, then Munshi listens for “haan” itself."],
    ], { gap: 7 }), { x: x2 + 0.3, y: 2.6, w: colW - 0.6, h: 3.85, fontSize: 13.5 });
  }

  // ================================================================ 6. Edge and growth
  {
    const s = slide("Competitive edge  ·  Adoption", "Trust, data and the rider hub", "Competitive edge and adoption potential");
    const colW = (CW - 2 * 0.25) / 3;
    const cols = [
      ["FaLock", "Hard to copy", [
        ["Trust.", "Nothing is saved without “haan”. Every number comes from the rider's own records, computed by our code, never invented by the AI."],
        ["Data that grows with every rider.", "Across riders (anonymised, by area), a new rider, or one in an unfamiliar area, hears what riders like them earn there, at that hour, and whether orders come back."],
        ["Checked knowledge.", "Schemes, laws and emergency steps only from official sources, re-checked automatically."],
      ]],
      ["FaUsers", "How we grow", [
        ["Go where riders wait:", "restaurant clusters, dark stores, hubs. A phone that talks back is a 30-second demo."],
        ["Word of mouth", "at the hub, plus a voice referral: “apne dost ko bhejo”."],
        ["Partners:", "fleet and EV-rental operators offering Munshi to their riders."],
        ["A pilot in two cities,", "and real usage sets our targets."],
      ]],
      ["FaHandshake", "Why the platforms gain too", [
        ["Happier captains stay.", "Riders who know what they keep, avoid empty rides and get their benefits are happier."],
        ["More peak hours,", "more orders served, more revenue for the platforms."],
        ["On their side.", "Munshi works with the platforms, not against them."],
      ]],
    ];
    for (let i = 0; i < 3; i++) {
      const [ic, h, list] = cols[i];
      const x = M + i * (colW + 0.25);
      card(s, x, 1.7, colW, 4.85, { fill: i === 2 ? C.background2 : C.background1, flat: i === 2, name: h });
      await iconDot(s, x + 0.28, 1.92, 0.5, ic, i === 2 ? C.accent2 : C.accent1);
      T(s, h, { x: x + 0.92, y: 1.92, w: colW - 1.1, h: 0.5, fontSize: 17, bold: true, color: C.text2, valign: "middle" });
      T(s, items(list, { gap: 9 }), { x: x + 0.28, y: 2.65, w: colW - 0.5, h: 3.8, fontSize: 13.5 });
    }
  }

  // ================================================================ 7. Sarvam pipeline
  pres.addSection({ title: "Technical depth and relevance" });
  {
    const s = slide("Technical depth  ·  How it works", "The AI understands and speaks. Our code decides what is true", "Technical depth and relevance");
    // providers
    const prov = [
      ["Saarika v2.5", "Speech to text, 10 Indian languages and English"],
      ["Sarvam-105b", "Chooses the action by tool calling; words each reply in the rider's language"],
      ["Bulbul v4", "Natural Indian voice; falls back to Bulbul v3 automatically"],
    ];
    T(s, "AI provider: Sarvam AI", { x: M, y: 1.68, w: 3.7, h: 0.35, fontSize: 15, bold: true, color: C.accent1 });
    prov.forEach(([n, d], i) => {
      const y = 2.1 + i * 1.05;
      card(s, M, y, 3.7, 0.92, { fill: C.background2, flat: true, name: n });
      T(s, n, { x: M + 0.2, y: y + 0.1, w: 3.3, h: 0.3, fontSize: 14, bold: true, color: C.text2 });
      T(s, d, { x: M + 0.2, y: y + 0.4, w: 3.3, h: 0.5, fontSize: 12, color: C.text1 });
    });
    T(s, "Maps provider: Geoapify", { x: M, y: 5.28, w: 3.7, h: 0.35, fontSize: 15, bold: true, color: C.accent1 });
    card(s, M, 5.68, 3.7, 0.88, { fill: C.background2, flat: true, name: "Geoapify" });
    T(s, "Place search, road distance and time, naming where the rider is (OpenStreetMap data)", { x: M + 0.2, y: 5.76, w: 3.3, h: 0.75, fontSize: 12 });
    // pipeline
    const steps = [
      ["ai", "Saarika", "speech to text"],
      ["code", "Our code", "cleans numbers (“5 sau”, “2 lakh”, “3k”); hears “haan” / “nahi” itself"],
      ["ai", "Sarvam-105b", "picks ONE of 12 actions and fills it in (tool calling)"],
      ["code", "Our code", "validates it, computes every rupee, reads it back"],
      ["code", "Guardrails", "check the reply before the rider hears it"],
      ["ai", "Sarvam-105b", "words the reply in the rider's language and script"],
      ["ai", "Bulbul", "speaks it"],
    ];
    const px = 4.6, pw = 4.95, sh = 0.56, gap = 0.14;
    T(s, "Rider speaks", { x: px, y: 1.68, w: pw, h: 0.35, fontSize: 15, bold: true, color: C.text2 });
    steps.forEach(([k, who, what], i) => {
      const y = 2.1 + i * (sh + gap);
      const ai = k === "ai";
      s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: px, y, w: pw, h: sh, rectRadius: 0.08,
        fill: { color: ai ? C.accent1 : C.background1 }, line: ai ? { type: "none" } : { color: C.accent1, width: 1.25 } });
      T(s, [
        { text: who + "  ", options: { bold: true } },
        { text: what },
      ], { x: px + 0.18, y, w: pw - 0.3, h: sh, fontSize: 12.5, valign: "middle", color: ai ? C.background1 : C.text1 });
      if (i < steps.length - 1) s.addShape(pres.shapes.DOWN_ARROW, { x: px + pw / 2 - 0.09, y: y + sh + 0.015, w: 0.18, h: gap - 0.03, fill: { color: C.accent5 }, line: { type: "none" } });
    });
    // legend + actions
    const rx = 9.85, rw = W - M - rx;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: rx, y: 1.75, w: 0.3, h: 0.22, rectRadius: 0.05, fill: { color: C.accent1 }, line: { type: "none" } });
    T(s, "Sarvam AI", { x: rx + 0.4, y: 1.7, w: 1.2, h: 0.3, fontSize: 12, valign: "middle" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: rx + 1.55, y: 1.75, w: 0.3, h: 0.22, rectRadius: 0.05, fill: { color: C.background1 }, line: { color: C.accent1, width: 1.25 } });
    T(s, "Our code", { x: rx + 1.95, y: 1.7, w: 1.0, h: 0.3, fontSize: 12, valign: "middle" });
    card(s, rx, 2.1, rw, 1.15, { fill: C.text2, name: "Voice sign-up" });
    T(s, [
      { text: "New rider? ", options: { bold: true, color: C.accent2 } },
      { text: "Signs up by voice: name, city, apps. No form.", options: { color: C.background1 } },
    ], { x: rx + 0.2, y: 2.1, w: rw - 0.4, h: 1.15, fontSize: 13.5, valign: "middle" });
    card(s, rx, 3.4, rw, 3.16, { name: "12 actions" });
    T(s, "The 12 actions", { x: rx + 0.2, y: 3.5, w: rw - 0.4, h: 0.32, fontSize: 14, bold: true, color: C.text2 });
    T(s, items([
      [null, "Log money"], [null, "Correct, delete or change entries"], [null, "Summaries"],
      [null, "Best app, day, area or shift"], [null, "A tip; targets and progress"], [null, "How far a place is"],
      [null, "Ask anything (text-to-SQL)"], [null, "Help and knowledge"],
    ], { gap: 3 }), { x: rx + 0.2, y: 3.88, w: rw - 0.35, h: 2.6, fontSize: 12.5 });
  }

  // ================================================================ 8. GPS
  {
    const s = slide("Technical depth  ·  Location-aware", "Where to work: GPS-aware answers from the rider's own book", "Technical depth and relevance");
    const lw = 4.7;
    card(s, M, 1.7, lw, 4.85, { fill: C.background2, flat: true, name: "Example" });
    T(s, "EXAMPLE", { x: M + 0.3, y: 1.9, w: 2, h: 0.25, fontSize: 10, bold: true, color: C.accent5, charSpacing: 2 });
    card(s, M + 0.9, 2.25, lw - 1.2, 1.0, { name: "Rider asks" });
    T(s, [{ text: "Rider  ", options: { bold: true, color: C.accent1, fontSize: 11, breakLine: true } },
      { text: "“Whitefield kitna door hai, jaana worth hai?”" }], { x: M + 1.1, y: 2.35, w: lw - 1.6, h: 0.85, fontSize: 14 });
    card(s, M + 0.3, 3.45, lw - 1.0, 1.45, { name: "Munshi answers" });
    T(s, [{ text: "Munshi  ", options: { bold: true, color: C.accent1, fontSize: 11, breakLine: true } },
      { text: "Road distance and time from where you are, then: what you earned a day in Whitefield over the last 30 days, against your usual day." }],
      { x: M + 0.5, y: 3.55, w: lw - 1.4, h: 1.3, fontSize: 13.5 });
    T(s, "Also: “main kahan hoon?” names the spot the rider is at. No maps app can say whether a trip is worth it: only Munshi has the rider's book.",
      { x: M + 0.3, y: 5.15, w: lw - 0.6, h: 1.0, fontSize: 12.5, italic: true, color: C.text2 });
    const rows = [
      ["FaMapMarkerAlt", "Where the rider is", "The phone's GPS, only if the rider turns on Share location; rounded to about 110 m."],
      ["FaClock", "Areas and shifts, offline", "Our code turns each point into a city, a named area (“Koramangala”) and a shift, with no map call. Every entry knows where and when it was earned."],
      ["FaRoute", "“How far is X”", "A misheard name (“madapur”) is matched to our list of areas, then searched near the rider on Geoapify. Road distance and time, or a straight line if the route fails."],
      ["FaChartLine", "“Is it worth going”", "Our code compares the rider's own earnings in that area with their usual day."],
      ["FaBalanceScale", "State-aware help", "The city tells the knowledge base which state's gig-worker law applies."],
    ];
    const rx = M + lw + 0.35, rw = W - M - rx;
    for (let i = 0; i < rows.length; i++) {
      const [ic, h, d] = rows[i];
      const y = 1.72 + i * 0.97;
      await iconDot(s, rx, y + 0.05, 0.5, ic);
      T(s, h, { x: rx + 0.68, y, w: rw - 0.7, h: 0.3, fontSize: 15, bold: true, color: C.text2 });
      T(s, d, { x: rx + 0.68, y: y + 0.32, w: rw - 0.7, h: 0.62, fontSize: 12.5 });
    }
  }

  // ================================================================ 9. Data paths
  {
    const s = slide("Technical depth  ·  The rider's data", "The AI never writes to the database, and never does the maths", "Technical depth and relevance");
    card(s, M, 1.68, CW, 0.62, { fill: C.text2, flat: true, name: "Postgres" });
    await iconDot(s, M + 0.15, 1.74, 0.5, "FaDatabase", C.accent2);
    T(s, [
      { text: "PostgreSQL in production", options: { bold: true, color: C.background1 } },
      { text: " (SQLite for development)  ·  every query filtered by rider: no rider ever sees another's records  ·  versioned migrations, applied safely at start-up", options: { color: C.accent6 } },
    ], { x: M + 0.8, y: 1.68, w: CW - 1.0, h: 0.62, fontSize: 13, valign: "middle" });
    const colW = (CW - 2 * 0.25) / 3;
    const paths = [
      ["1", "Fixed actions", "Known requests: log, summaries, targets, best app or area", [
        [null, "The AI only fills in the action's fields."],
        [null, "Our code validates them and does every calculation."],
        [null, "The number guard checks the reply."],
      ]],
      ["2", "Free questions: text-to-SQL", "When no action fits: “which weekday did I earn most after costs?”", [
        [null, "Sarvam-105b writes one SQL query, run on a private, read-only copy of only this rider's records."],
        [null, "A database authorizer blocks any write, schema change or file access."],
        [null, "One statement, 1-second limit, at most 25 rows."],
        [null, "Self-repair: on an error the AI sees it and gets one more try."],
        [null, "Results checked (e.g. wrongly limited to today) before the AI explains them."],
      ]],
      ["3", "Changes by voice", "“kal ki Zomato 610 wali entry 650 karo”", [
        [null, "One UPDATE or DELETE, dry-run first on a copy: only editable fields, nothing added."],
        [null, "Every changed row validated (amount, type, app, date; at most 20 rows)."],
        [null, "Read back: “₹610 → ₹650, sahi hai?”, applied only after “haan”, all or nothing."],
        [null, "Fallback: if the AI's statement fails, the entry is found from the rider's own words."],
      ]],
    ];
    paths.forEach(([n, h, sub, list], i) => {
      const x = M + i * (colW + 0.25), y = 2.5;
      card(s, x, y, colW, 4.1, { fill: i === 0 ? C.background2 : C.background1, flat: i === 0, name: "Path " + n });
      numDot(s, x + 0.25, y + 0.22, 0.45, n, i === 0 ? C.accent5 : C.accent1);
      T(s, h, { x: x + 0.85, y: y + 0.22, w: colW - 1.0, h: 0.45, fontSize: 16, bold: true, color: C.text2, valign: "middle" });
      T(s, sub, { x: x + 0.25, y: y + 0.78, w: colW - 0.5, h: 0.5, fontSize: 12, italic: true, color: C.accent5 });
      T(s, items(list, { gap: 5 }), { x: x + 0.25, y: y + 1.32, w: colW - 0.45, h: 2.7, fontSize: 12.5 });
    });
  }

  // ================================================================ 10. RAG
  {
    const s = slide("Technical depth  ·  Knowledge with sources (RAG)", "Schemes, laws and emergencies: official sources only", "Technical depth and relevance");
    const c1 = 3.2, c3 = 3.7, c2 = CW - c1 - c3 - 0.5;
    const y0 = 1.75, h0 = 4.85;
    card(s, M, y0, c1, h0, { fill: C.background2, flat: true, name: "Documents" });
    await iconDot(s, M + 0.25, y0 + 0.22, 0.5, "FaBook");
    T(s, "16 official articles", { x: M + 0.88, y: y0 + 0.22, w: c1 - 1.0, h: 0.5, fontSize: 15, bold: true, color: C.text2, valign: "middle" });
    T(s, "From PIB, ministries and state acts:", { x: M + 0.25, y: y0 + 0.85, w: c1 - 0.45, h: 0.3, fontSize: 12, italic: true, color: C.accent5 });
    T(s, items([
      [null, "e-Shram, Ayushman health cover, accident and life insurance, pension"],
      [null, "Karnataka and Rajasthan gig-worker laws; the Social Security Code"],
      [null, "Emergencies: 112 / 108, road-accident treatment (PM-RAHAT), Good Samaritan protection, police and FIR, Women Helpline"],
      [null, "Heat safety, online fraud"],
    ], { gap: 6 }), { x: M + 0.25, y: y0 + 1.2, w: c1 - 0.45, h: 3.5, fontSize: 12.5 });
    const x2 = M + c1 + 0.25;
    T(s, "Retrieval, built by us", { x: x2, y: y0, w: c2, h: 0.35, fontSize: 15, bold: true, color: C.accent1 });
    const steps = [
      ["Two searches, merged", "BM25 word search + 3-letter-piece search (“ishram” finds e-Shram), merged by Reciprocal Rank Fusion"],
      ["Relevance gate", "A passage is used only if it covers enough of the question; otherwise “I don't know”"],
      ["Query rewrite", "A Tamil or Bengali question that finds nothing is rewritten into an English search"],
      ["Follow-ups", "“aur documents kya chahiye?” resolved from the conversation"],
      ["Right state, still current", "State laws only for that state; past-review articles never used"],
    ];
    steps.forEach(([h, d], i) => {
      const y = y0 + 0.45 + i * 0.89;
      numDot(s, x2, y + 0.04, 0.36, i + 1);
      T(s, h, { x: x2 + 0.5, y, w: c2 - 0.5, h: 0.28, fontSize: 13.5, bold: true, color: C.text2 });
      T(s, d, { x: x2 + 0.5, y: y + 0.28, w: c2 - 0.5, h: 0.58, fontSize: 11.5 });
    });
    const x3 = W - M - c3;
    card(s, x3, y0, c3, 2.45, { name: "Grounded answer" });
    T(s, "Grounded answer", { x: x3 + 0.25, y: y0 + 0.15, w: c3 - 0.5, h: 0.32, fontSize: 15, bold: true, color: C.text2 });
    T(s, "Sarvam-105b answers only from the passages, in the rider's language, naming the source. Rejected if it:",
      { x: x3 + 0.25, y: y0 + 0.5, w: c3 - 0.5, h: 0.62, fontSize: 12 });
    T(s, items([[null, "cites no passage, or one it wasn't given"], [null, "states a number not in the passages"],
      [null, "names a scheme they don't mention"], [null, "is in the wrong language"]], { gap: 2 }),
      { x: x3 + 0.25, y: y0 + 1.15, w: c3 - 0.45, h: 1.25, fontSize: 12 });
    card(s, x3, y0 + 2.6, c3, 1.35, { fill: C.accent4, name: "Emergencies" });
    T(s, [
      { text: "Emergencies: ", options: { bold: true } },
      { text: "“Call 112 or 108” is always ranked first. If the AI's answer fails a check, the checked passage itself is spoken, translated. Never “I don't know”." },
    ], { x: x3 + 0.25, y: y0 + 2.6, w: c3 - 0.5, h: 1.35, fontSize: 12, color: C.background1, valign: "middle" });
    card(s, x3, y0 + 4.1, c3, 0.75, { fill: C.background2, flat: true, name: "Kept current" });
    T(s, [{ text: "Kept current: ", options: { bold: true } }, { text: "a monthly job re-reads every source page and flags stale facts." }],
      { x: x3 + 0.25, y: y0 + 4.1, w: c3 - 0.5, h: 0.75, fontSize: 12, valign: "middle" });
  }

  // ================================================================ 11. Guardrails
  {
    const s = slide("Technical depth  ·  Guardrails", "Every reply passes our checks before the rider hears it", "Technical depth and relevance");
    const g = [
      ["Read back, then “haan”", "Nothing saved, changed or deleted without the rider's spoken yes"],
      ["Number guard", "Blocks any amount the rider never said, or that isn't in their records"],
      ["Code computes every figure", "The AI never does arithmetic; it only words what our code calculated"],
      ["“Say what was kept”", "Income is never stated without what was left after costs, or the gap to target"],
      ["Fenced data access", "No writes from free questions; no change without a dry run; no rider sees another's data"],
      ["Source check on knowledge", "No uncited answers, numbers or scheme names not in the source, or stale articles"],
      ["Emergency first", "“Call 112 / 108” always comes first; never “I don't know”"],
      ["Right language and script", "No Tamil question answered in Hindi; no Hinglish answered in Devanagari"],
      ["Answer fits the question", "“Total so far” is not answered with today only; overviews list every feature"],
      ["Self-repair, then a safe fallback", "One guided retry for a failed query or change; a fixed safe reply, never a crash"],
      ["“haan” / “nahi” heard by our code", "A simple yes or no is never misread by the AI"],
      ["Location only when needed", "Sent to maps only for a place question, rounded to ~110 m; stale or far-off fixes refused"],
      ["Time limits", "Every step has a time budget and falls back in time"],
    ];
    const tbl = (rows) => rows.map(([a, b], i) => [
      { text: a, options: { bold: true, color: C.text2, fill: { color: i % 2 ? "FFFFFF" : "EAF5F2" } } },
      { text: b, options: { fill: { color: i % 2 ? "FFFFFF" : "EAF5F2" } } },
    ]);
    const tw = (CW - 0.3) / 2, opts = { fontSize: 12, color: C.text1, valign: "middle", margin: [3, 7, 3, 7], border: { type: "none" } };
    s.addTable(tbl(g.slice(0, 7)), { x: M, y: 1.72, w: tw, colW: [2.15, tw - 2.15], rowH: 0.69, ...opts });
    s.addTable(tbl(g.slice(7)), { x: M + tw + 0.3, y: 1.72, w: tw, colW: [2.15, tw - 2.15], rowH: 0.69, ...opts });
  }

  // ================================================================ 12. Interface
  {
    const s = slide("Technical depth  ·  The interface", "One button. Speak. Hear what you really kept", "Technical depth and relevance");
    const h = 5.0, wa = h * 800 / 1342, wb = h * 800 / 1342;
    const hb = wb * 1086 / 800;
    s.addImage({ path: IMG("shot-a.png"), x: M, y: 1.65, w: wa, h, objectName: "Screenshot: entry read back", altText: "Munshi reads the entry back and waits for yes; today's earned, spent and really kept" });
    s.addImage({ path: IMG("shot-b2.png"), x: M + wa + 0.3, y: 1.65, w: wb, h: hb, objectName: "Screenshot: saved", altText: "After haan: saved, with what was kept and the gap to target; the big mic button" });
    const rx = M + wa + wb + 0.8, rw = W - M - rx;
    const notes = [
      ["FaMicrophone", "One big button", "Tap once and speak. With hands-free on, Munshi listens for “haan” by itself."],
      ["FaCheckCircle", "Read back, then saved", "Every entry waits for “haan”. Nothing is saved on a guess."],
      ["FaRupeeSign", "Today, at a glance", "Earned, spent, really kept, and the daily target."],
      ["FaVolumeUp", "Spoken in their language", "Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia, English, Hinglish."],
    ];
    for (let i = 0; i < notes.length; i++) {
      const [ic, t, d] = notes[i];
      const y = 1.7 + i * 1.08;
      await iconDot(s, rx, y, 0.5, ic, i === 0 ? C.accent2 : C.accent1);
      T(s, t, { x: rx + 0.68, y: y - 0.02, w: rw - 0.7, h: 0.3, fontSize: 15, bold: true, color: C.text2 });
      T(s, d, { x: rx + 0.68, y: y + 0.3, w: rw - 0.7, h: 0.72, fontSize: 12.5 });
    }
    card(s, rx, 6.0, rw, 0.6, { fill: C.text2, flat: true, name: "Live link" });
    T(s, [{ text: "Try it live: ", options: { bold: true, color: C.accent2 } },
      { text: LIVE, options: { color: C.background1, hyperlink: { url: "https://" + LIVE } } }],
      { x: rx + 0.2, y: 6.0, w: rw - 0.3, h: 0.6, fontSize: 13, valign: "middle" });
  }

  // ================================================================ 13. Risks
  pres.addSection({ title: "Risks and challenges" });
  {
    const s = slide("Risks and challenges", "We built the fallbacks before we needed them", "Risks and challenges");
    const r = [
      ["Speech mistakes (traffic noise, “610” heard as “650”)", "Every entry is read back and saved only after “haan”; any entry can be fixed by voice"],
      ["The AI gets a number or a fact wrong", "Our code computes every figure; replies with numbers the rider didn't say are blocked; scheme answers only from official sources, source named"],
      ["A wrong change to the rider's records", "Tried on a copy, checked, read back, applied only after “haan”"],
      ["A wrong answer in an emergency", "“Call 112 or 108” always first, from a checked source, in the rider's language"],
      ["Maps service down, or the wrong place found", "Straight-line distance instead; says which place it found when unsure; areas and shifts work offline"],
      ["API cost", "Fewer AI calls (yes / no handled by our code), short and cached replies, cheaper speech models where quality allows"],
      ["Depending on one AI provider", "Any provider can be swapped in; a safe fixed reply if a call fails"],
      ["Consent and privacy", "Location is opt-in; records private per rider; no access to gig accounts; no data sold; deletion on request"],
      ["Scheme rules change", "Every article has an expiry date; its source is re-checked automatically"],
      ["Riders don't form the habit", "A useful answer on every entry, plus targets and streaks"],
    ];
    const head = { bold: true, color: C.background1, fill: { color: C.accent4 }, fontSize: 13 };
    s.addTable([
      [{ text: "Risk", options: head }, { text: "Our fallback", options: head }],
      ...r.map(([a, b], i) => [
        { text: a, options: { bold: true, color: C.text2, fill: { color: i % 2 ? "FFFFFF" : "F6EDE8" } } },
        { text: b, options: { fill: { color: i % 2 ? "FFFFFF" : "F6EDE8" } } },
      ]),
    ], { x: M, y: 1.68, w: CW, colW: [4.3, CW - 4.3], rowH: 0.44, fontSize: 12, color: C.text1, valign: "middle",
      margin: [2, 8, 2, 8], border: { type: "none" } });
  }

  // ================================================================ 14. Unknowns + close
  {
    const s = pres.addSlide({ masterName: "DARK", sectionTitle: "Risks and challenges" });
    T(s, "RISKS AND CHALLENGES  ·  WHAT WE DON'T KNOW YET", { x: M, y: 0.32, w: CW, h: 0.3, fontSize: 12, bold: true, color: C.accent2, charSpacing: 2 });
    T(s, "What the pilot must answer", { x: M, y: 0.62, w: CW, h: 0.7, fontSize: 28, bold: true, color: C.background1 });
    const u = [
      ["Speech on real roads:", "riders' real voices, in traffic, on a mounted phone"],
      ["The daily habit:", "whether riders keep logging after the first weeks"],
      ["Cost at scale:", "the real cost per rider once usage is real"],
      ["Who pays:", "free for riders is fixed; fleet partners or platforms, still to test"],
      ["Trust:", "whether riders will tell an app their real income"],
    ];
    T(s, items(u, { gap: 9, leadColor: C.accent6 }), { x: M, y: 1.65, w: 6.6, h: 3.4, fontSize: 15, color: C.background1 });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 7.6, y: 1.7, w: W - M - 7.6, h: 2.75, rectRadius: 0.12, fill: { color: C.accent1 }, line: { type: "none" } });
    T(s, "What we need next", { x: 7.9, y: 1.9, w: 4.5, h: 0.4, fontSize: 18, bold: true, color: C.background1 });
    T(s, items([[null, "An Android hands-free app"], [null, "Pilot partners: rider groups, fleet and EV-rental operators"], [null, "A pilot in two cities"]], { gap: 8 }),
      { x: 7.9, y: 2.45, w: 4.5, h: 2.3, fontSize: 15, color: C.background1 });
    T(s, [
      { text: "Gross is not net. ", options: { bold: true, color: C.accent2 } },
      { text: "Munshi tells a rider what they really kept, every time, by voice, in their language. Nothing is saved without “haan”, and the AI never says a number that isn't theirs." },
    ], { x: M, y: 5.3, w: CW, h: 1.1, fontSize: 20, color: C.background1 });
    T(s, "Live: " + LIVE + "   ·   Code: " + CODE, { x: M, y: 6.75, w: CW, h: 0.3, fontSize: 11, color: C.accent6 });
    s.addNotes("Close: Gross is not net. Munshi tells a rider what they really kept, every time, by voice, in their language. Nothing is saved without 'haan', and the AI never says a number that isn't theirs.");
  }

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
