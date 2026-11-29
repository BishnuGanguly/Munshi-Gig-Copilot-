// Browser tests of the voice-first page: hands-free answering, stopping on silence, typing, phone layout.
// Needs Node with Playwright and Chromium. From the repository root:
//     uv run python tests/browser/make_audio.py          (once: writes the fake-microphone WAV files)
//     uv run python tests/browser/server.py &            (a test server on port 3060 with scripted speech)
//     node tests/browser/hands_free.js
// Chromium's fake microphone plays a WAV file: silence, about a second of speech-like sound, silence.
const { chromium } = require('playwright');
const BASE = 'http://localhost:3060';
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

async function open(micFile, opts = {}) {
  const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
    `--use-file-for-fake-audio-capture=${__dirname}/${micFile}`] });
  const ctx = await browser.newContext({ viewport: opts.viewport || { width: 390, height: 844 }, colorScheme: opts.scheme || 'light',
                                         deviceScaleFactor: opts.dsf || 1 });
  await ctx.grantPermissions(['microphone'], { origin: BASE });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  await fetch(BASE + '/test/reset');
  await page.goto(BASE + '/');
  // record every state the line under the microphone shows
  await page.evaluate(() => {
    window.__states = [document.querySelector('#state').textContent];
    new MutationObserver(() => window.__states.push(document.querySelector('#state').textContent))
      .observe(document.querySelector('#state'), { childList: true, characterData: true, subtree: true });
  });
  return { browser, page, errors };
}
const bubbles = (page) => page.$$eval('#log .msg', ns => ns.map(n => (n.className.includes('rider') ? 'YOU: ' : 'MUNSHI: ') +
  n.querySelector('.who').nextSibling.textContent));
const result = {};

(async () => {
  // A. Hands-free: one tap, the whole confirm-and-save conversation by voice.
  {
    const { browser, page, errors } = await open('speech.wav');
    let taps = 0;
    await page.click('#mic'); taps++;
    await page.waitForFunction(() => [...document.querySelectorAll('#log .msg')].some(m => m.textContent.includes('Saved')),
                               null, { timeout: 40000 });
    const log = await bubbles(page);
    const states = await page.evaluate(() => window.__states);
    const took = await page.$$eval('.took', ns => ns.map(n => n.textContent));
    await page.waitForTimeout(6000);   // after "Saved" (no question) it must NOT listen again
    const after = await page.evaluate(() => document.querySelector('#state').textContent);
    const heard = await (await fetch(BASE + '/test/heard')).json();
    result.A_handsfree = { taps, log, states: [...new Set(states)], took, stateAfterSave: after, heard, errors };
    await browser.close();
  }
  // B. Nothing said: listening gives up by itself and sends nothing.
  {
    const { browser, page, errors } = await open('silent.wav');
    await page.click('#mic');
    await page.waitForFunction(() => document.querySelector('#state').textContent.startsWith("Didn't hear"), null, { timeout: 15000 });
    result.B_silence = { state: await page.textContent('#state'), bubbles: (await bubbles(page)).length,
                         heard: await (await fetch(BASE + '/test/heard')).json(), errors };
    await browser.close();
  }
  // C. Hands-free off: after the question, it waits for a tap.
  {
    const { browser, page, errors } = await open('speech.wav');
    await page.uncheck('#handsfree');
    await page.click('#mic');
    await page.waitForFunction(() => document.querySelector('#state').textContent === 'Tap and speak' &&
      [...document.querySelectorAll('#log .msg')].some(m => m.textContent.includes('Is that correct')), null, { timeout: 30000 });
    await page.waitForTimeout(5000);
    result.C_handsfree_off = { log: await bubbles(page), state: await page.textContent('#state'),
                               heard: await (await fetch(BASE + '/test/heard')).json(), errors };
    await browser.close();
  }
  // D. Typing still works, and a typed message never opens the microphone.
  {
    const { browser, page, errors } = await open('speech.wav');
    await page.click('#typebox summary');
    await page.fill('#text', 'aaj ka hisaab');
    await page.press('#text', 'Enter');
    await page.waitForFunction(() => document.querySelectorAll('#log .msg').length >= 2, null, { timeout: 15000 });
    await page.waitForTimeout(3000);
    result.D_typing = { log: await bubbles(page), state: await page.textContent('#state'),
                        heard: await (await fetch(BASE + '/test/heard')).json(), errors };
    await browser.close();
  }
  // E. Tap to stop early still sends what was said.
  {
    const { browser, page, errors } = await open('speech.wav');
    await page.click('#mic');
    await page.waitForTimeout(2200);           // after the speech, before the silence timeout
    await page.click('#mic');
    await page.waitForFunction(() => [...document.querySelectorAll('#log .msg')].some(m => m.textContent.includes('Is that correct')),
                               null, { timeout: 20000 });
    result.E_tap_to_stop = { log: (await bubbles(page)).slice(0, 2), errors };
    await browser.close();
  }
  // G. Text first, voice after: with a slow voice (SLOW_VOICE on the test server), the text reply is on screen
  //    well before the voice note arrives, and hands-free still listens once the voice has played.
  {
    const { browser, page, errors } = await open('speech.wav');
    await page.evaluate(() => {
      window.__t = {};
      new MutationObserver(() => {
        const msgs = [...document.querySelectorAll('#log .msg')];
        if (!window.__t.text && msgs.some(m => m.textContent.includes('Is that correct'))) window.__t.text = performance.now();
        if (!window.__t.audio && document.querySelector('#log audio')) window.__t.audio = performance.now();
      }).observe(document.querySelector('#log'), { childList: true, subtree: true });
    });
    await page.click('#mic');
    await page.waitForFunction(() => [...document.querySelectorAll('#log .msg')].some(m => m.textContent.includes('Saved')),
                               null, { timeout: 40000 });
    const t = await page.evaluate(() => window.__t);
    const took = await page.$$eval('.took', ns => ns.map(n => n.textContent));
    result.G_text_first = { text_before_voice_s: +((t.audio - t.text) / 1000).toFixed(2), took, errors };
    await browser.close();
  }
  // H. A tap while the voice is still being made skips it: the mic listens at once, and the late voice never plays.
  {
    const { browser, page, errors } = await open('speech.wav');
    await page.click('#mic');
    await page.waitForFunction(() => document.querySelector('#state').textContent.startsWith('Preparing'), null, { timeout: 30000 });
    await page.click('#mic');
    await page.waitForFunction(() => document.querySelector('#state').textContent.startsWith('Listening'), null, { timeout: 5000 });
    const state = await page.textContent('#state');
    await page.waitForTimeout(2500);                          // longer than the slow voice takes
    const audios = await page.$$eval('#log audio', ns => ns.length);
    result.H_skip_voice = { stateAfterTap: state, audioElementsAfterWaiting: audios, errors };
    await browser.close();
  }
  // I. "Phir se bolo" in the middle of a confirmation: the reply is not the English question, yet the page keeps
  //    listening because the server says a yes is still awaited; "haan" then saves. Still one tap.
  {
    const { browser, page, errors } = await open('speech.wav');
    await fetch(BASE + '/test/script?steps=' + encodeURIComponent('aaj swiggy se 1400 aaye aur petrol 250 ka dala|phir se bolo|haan'));
    await page.click('#mic');
    await page.waitForFunction(() => [...document.querySelectorAll('#log .msg')].some(m => m.textContent.includes('Saved')),
                               null, { timeout: 60000 });
    result.I_repeat_then_yes = { log: await bubbles(page), heard: await (await fetch(BASE + '/test/heard')).json(), errors };
    await fetch(BASE + '/test/script?steps=' + encodeURIComponent('aaj swiggy se 1400 aaye aur petrol 250 ka dala|haan|aaj ka hisaab'));
    await browser.close();
  }
  // F. Phone layout, light and dark: no sideways scroll; screenshots for a person to look at.
  for (const scheme of ['light', 'dark']) {
    const { browser, page, errors } = await open('speech.wav', { scheme, dsf: 2 });
    await page.waitForSelector('#status .note');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    const micBox = await page.$eval('#mic', n => { const r = n.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; });
    await page.screenshot({ path: `${__dirname}/phone-${scheme}.png` });
    result['F_layout_' + scheme] = { overflow, micBox, errors };
    await browser.close();
  }
  console.log(JSON.stringify(result, null, 1));
})().catch(e => { console.error('FAILED', e); console.log(JSON.stringify(result, null, 1)); process.exit(1); });
