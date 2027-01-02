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

// The one-colour mark for the browser's own interface (the Settings header and the chip in the
// address bar), 20 units tall on a 24 unit square, as a vector icon and as a picture.
function glyph() {
  const x = v => +((v - 54) * 0.4 + 12).toFixed(2), r = v => +(v * 0.4).toFixed(2);
  const icon = [], d = [];
  const add = (name, args) => icon.push([name, ...args.map(v => Number.isInteger(v) ? v : `${v}f`)].join(', '));
  for (const { d: shape } of M.paths()) {
    for (const command of shape.match(/[MLAZ][^MLAZ]*/g)) {
      const type = command[0], n = command.slice(1).split(/[ ,]+/).filter(Boolean).map(Number);
      if (type === 'Z') {
        add('CLOSE', []);
        d.push('Z');
      } else if (type === 'A') {
        const a = [r(n[0]), r(n[1]), n[2], n[3], n[4], x(n[5]), x(n[6])];
        add('ARC_TO', a);
        d.push(`A${a.join(' ')}`);
      } else {
        for (let i = 0; i < n.length; i += 2) {
          const first = type === 'M' && i === 0;
          add(first ? 'MOVE_TO' : 'LINE_TO', [x(n[i]), x(n[i + 1])]);
          d.push(`${first ? 'M' : 'L'}${x(n[i])} ${x(n[i + 1])}`);
        }
      }
    }
  }
  return {
    icon: `// Drystone's mark, in place of Chromium's logo.\n\nCANVAS_DIMENSIONS, 24,\n${icon.join(',\n')}\n`,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="#E8EAED"><path d="${d.join('')}"/></svg>\n`,
  };
}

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
  const mark = glyph();
  // The last two are the chip in the address bar of the browser's own pages.
  for (const [file, text] of [['components/vector_icons/chromium/product.icon', mark.icon],
    ['ui/webui/resources/images/chrome_logo_dark.svg', mark.svg],
    ['components/omnibox/browser/vector_icons/chrome_product.icon', mark.icon],
    ['components/omnibox/browser/vector_icons/product_chrome_refresh_old.icon', mark.icon]]) {
    const target = path.join(__dirname, 'overlay', file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, text);
  }
})();
