// Renders deck.html to Munshi_Finale_Deck_v2.pdf (16:9 slides) with Playwright's Chromium.
//     node docs/idea-deck/build_pdf.js
const path = require('path');
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await page.goto('file://' + path.join(__dirname, 'deck.html'), { waitUntil: 'networkidle' });
  await page.pdf({ path: path.join(__dirname, 'Munshi_Finale_Deck_v2.pdf'), width: '1280px', height: '720px',
                   printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log('wrote', path.join(__dirname, 'Munshi_Finale_Deck_v2.pdf'));
})();
