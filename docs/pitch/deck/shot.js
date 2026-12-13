const { chromium, devices } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 400, height: 1480 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const p = await ctx.newPage();
  let n = 0, saved = false;
  await p.route('**/today*', r => r.fulfill({ json: saved ? { income: 1400, expense: 250, kept: 1150, target: 1250, target_percent: 92 } : { income: 0, expense: 0, kept: 0, target: 1250, target_percent: 0 } }));
  await p.route('**/speak', r => r.fulfill({ status: 404, body: '' }));
  await p.route('**/process', r => {
    n++;
    if (n === 1) return r.fulfill({ json: { message_id: 0, awaiting: 'confirm',
      reply_user_language: 'Swiggy se ₹1,400 aaye, petrol ₹250. Sahi hai?',
      reply_english: 'Swiggy ₹1,400 income, petrol ₹250. Is that right?',
      entries: [{ amount: 1400, type: 'income', platform: 'Swiggy', status: 'pending_confirmation' }, { amount: 250, type: 'expense', category: 'fuel', status: 'pending_confirmation' }] } });
    saved = true;
    return r.fulfill({ json: { message_id: 0,
      reply_user_language: 'Save ho gaya. Kharche ke baad ₹1,150 bache. Target ke liye ₹100 aur.',
      reply_english: 'Saved. After costs you kept ₹1,150. ₹100 more to your target.',
      entries: [{ amount: 1400, type: 'income', platform: 'Swiggy', status: 'saved' }, { amount: 250, type: 'expense', category: 'fuel', status: 'saved' }] } });
  });
  await p.goto('http://localhost:8077/');
  await p.waitForTimeout(800);
  const send = async t => { await p.evaluate(() => document.querySelector('#typebox').open = true); await p.fill('#text', t); await p.click('#composer button[type=submit]'); await p.waitForTimeout(900); };
  await send('aaj Swiggy se 1400 aaye aur petrol 250 ka dala');
  await send('haan');
  await p.evaluate(() => { document.querySelector('#typebox').open = false; document.querySelectorAll('.took').forEach(e => e.remove()); });
  await p.evaluate(() => { document.querySelector('#status').remove(); const o = document.querySelector('#riders'); o.innerHTML = '<option>Ravi</option>'; });
  await p.waitForTimeout(500);
  await p.screenshot({ path: 'interface.png' });
  const box = async s => await p.evaluate(s => { const r = document.querySelectorAll(s); const e = r[r.length - 1].getBoundingClientRect(); return { y: e.top, b: e.bottom }; }, s);
  const msgs = await p.evaluate(() => [...document.querySelectorAll('.msg')].map(e => { const r = e.getBoundingClientRect(); return { y: r.top, b: r.bottom }; }));
  const dock = await box('.opts');
  await p.screenshot({ path: 'shot-a.png', clip: { x: 0, y: 0, width: 400, height: msgs[1].b + 12 } });
  await p.screenshot({ path: 'shot-b.png', clip: { x: 0, y: msgs[2].y - 12, width: 400, height: dock.b + 16 - (msgs[2].y - 12) } });
  await b.close();
})();
