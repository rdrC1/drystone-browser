// Writes the icons that only a PC build shows into overlay/, laid out like the Chromium source.
// The other ones come from ../../icons/overlay. Usage: node make_icons.js
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const M = require('../../icons/marks');
const out = path.join(__dirname, 'overlay/chrome/app/theme/chromium');

const draw = (paths, color) => paths.map(p => `<path d="${p.d}" fill="${color || M[p.role]}"/>`).join('');
// The same mark as on the phone: fitted to the pixel grid up to 48px, exact above.
const badge = px => px <= 48
  ? `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="0 0 ${px} ${px}"><circle cx="${px / 2}" cy="${px / 2}" r="${px / 2}" fill="${M.bg}"/>${draw(M.fitted(px, px * 0.8))}</svg>`
  : `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="18 18 72 72"><circle cx="54" cy="54" r="36" fill="${M.bg}"/>${draw(M.paths())}</svg>`;

(async () => {
  fs.rmSync(path.join(__dirname, 'overlay'), { recursive: true, force: true });
  fs.mkdirSync(path.join(out, 'linux'), { recursive: true });
  const browser = await chromium.launch();
  const png = async (file, px, svg) => {
    const page = await browser.newPage({ viewport: { width: px, height: px } });
    await page.setContent(`<style>body{margin:0}svg{display:block}</style>${svg}`);
    fs.writeFileSync(path.join(out, file), await page.screenshot({ omitBackground: true }));
    await page.close();
  };
  for (const px of [16, 24, 48, 64, 128, 256]) await png(`product_logo_${px}.png`, px, badge(px));
  for (const px of [24, 48, 64, 128, 256]) await png(`linux/product_logo_${px}.png`, px, badge(px));
  await png('product_logo_22_mono.png', 22,
    `<svg width="22" height="22" viewBox="0 0 22 22">${draw(M.fitted(22, 18), '#ffffff')}</svg>`);
  fs.writeFileSync(path.join(out, 'product_logo.svg'), badge(192) + '\n');
  fs.writeFileSync(path.join(out, 'product_logo_animation.svg'), badge(192) + '\n');
  await browser.close();
})();
