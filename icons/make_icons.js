// Writes every Drystone icon into overlay/, laid out like the Chromium source tree.
// Usage: node make_icons.js <Chromium 160 source with the original files>
// overlay-159/ holds the one file that sat elsewhere before Chromium 160.
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const M = require('./marks');
const src = process.argv[2], D = M;
if (!src) throw new Error('usage: node make_icons.js <chromium 160 src>');
const out = path.join(__dirname, 'overlay');
const old = path.join(__dirname, 'overlay-159');
for (const d of [out, old]) fs.rmSync(d, { recursive: true, force: true });
const put = (rel, data) => {
  if (!fs.existsSync(path.join(src, rel))) throw new Error('not in Chromium any more: ' + rel);
  fs.mkdirSync(path.dirname(path.join(out, rel)), { recursive: true });
  fs.writeFileSync(path.join(out, rel), data);
};

const draw = (paths, color) => paths.map(p => `<path d="${p.d}" fill="${color || D[p.role]}"/>`).join('');
// Up to 48px the mark is fitted to the pixel grid; above that it is the exact shape.
const badge = px => px <= 48
  ? `<svg width="${px}" height="${px}" viewBox="0 0 ${px} ${px}"><circle cx="${px / 2}" cy="${px / 2}" r="${px / 2}" fill="${D.bg}"/>${draw(D.fitted(px, px * 0.69))}</svg>`
  : `<svg width="${px}" height="${px}" viewBox="18 18 72 72"><circle cx="54" cy="54" r="36" fill="${D.bg}"/>${draw(D.paths())}</svg>`;
const glyph = (px, color) => `<svg width="${px}" height="${px}" viewBox="0 0 ${px} ${px}">${draw(D.fitted(px, px * 0.83), color)}</svg>`;
// Mark and name, centred in the picture. The badge's size has the same parity as the height, so it
// sits on whole pixels.
const word = (w, h, color) => {
  let b = Math.round(h * 0.92);
  if ((h - b) % 2) b -= 1;
  return `<div style="width:${w}px;height:${h}px;display:flex;align-items:center;justify-content:center;gap:${Math.round(h * 0.28)}px;font:500 ${h * 0.74}px/1 Inter;letter-spacing:-0.01em;color:${color}">${badge(b)}<span>Drystone</span></div>`;
};

const n = x => +x.toFixed(4);
const HEADER = '<?xml version="1.0" encoding="utf-8"?>\n<!-- Drystone icon, written by make_icons.js. -->\n';
const A = 'xmlns:android="http://schemas.android.com/apk/res/android"';
const vpaths = (paths, color, pad) => paths.map(p => `${pad}<path\n${pad}    android:fillColor="${color || D[p.role]}"\n${pad}    android:pathData="${p.d}" />`).join('\n');
const vector = (dp, vp, body, extra = '') => `${HEADER}<vector ${A}\n    android:width="${dp}dp"\n    android:height="${dp}dp"\n    android:viewportWidth="${vp}"\n    android:viewportHeight="${vp}"${extra}>\n${body}\n</vector>\n`;
const group = (scale, tx, ty, inner) => `  <group\n      android:scaleX="${n(scale)}"\n      android:scaleY="${n(scale)}"\n      android:translateX="${n(tx)}"\n      android:translateY="${n(ty)}">\n${inner}\n  </group>`;
const circle = 'M54,18A36,36 0 1 1 54,90A36,36 0 1 1 54,18Z';
const colourBadge = dp => vector(dp, dp, group(dp / 72, -dp / 4, -dp / 4,
  vpaths([{ d: circle }], D.bg, '    ') + '\n' + vpaths(D.paths(), null, '    ')));

const base = 'chrome/android/java/res_chromium_base', res = 'chrome/android/java/res';
const ui = 'components/browser_ui/styles/android/java';
const dens = { mdpi: 1, hdpi: 1.5, xhdpi: 2, xxhdpi: 3, xxxhdpi: 4 };

(async () => {
  const browser = await chromium.launch();
  const render = async (w, h, html, bg) => {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    await page.setContent(`<style>body{margin:0;width:${w}px;height:${h}px;overflow:hidden}svg{display:block}</style>${html}`);
    await page.evaluate(() => document.fonts.ready);
    const png = await page.screenshot({ omitBackground: !bg });
    await page.close();
    return png;
  };
  const png = async (rel, w, h, html) => put(rel, await render(w, h, html));

  for (const [d, s] of Object.entries(dens)) {
    const icon = 48 * s, layer = 108 * s;
    await png(`${base}/mipmap-${d}/app_icon.png`, icon, icon,
      `<div style="padding:${2 * s}px;filter:drop-shadow(0 ${s}px ${s}px rgba(0,0,0,.25))">${badge(44 * s)}</div>`);
    await png(`${base}/mipmap-${d}/layered_app_icon.png`, layer, layer,
      `<svg width="${layer}" height="${layer}" viewBox="0 0 108 108">${draw(D.paths())}</svg>`);
    await png(`${base}/mipmap-${d}/layered_app_icon_background.png`, layer, layer,
      `<div style="width:${layer}px;height:${layer}px;background:${D.bg}"></div>`);
    await png(`${ui}/res_chromium/drawable-${d}/fre_product_logo.png`, 130 * s, 130 * s, badge(130 * s));
    const [w, h] = { mdpi: [103, 21], hdpi: [155, 32], xhdpi: [206, 42], xxhdpi: [309, 63], xxxhdpi: [412, 84] }[d];
    await png(`${ui}/res_chromium/drawable-${d}/product_logo_name.png`, w, h, word(w, h, '#6b7075'));
    await png(`${res}/drawable-${d}/chrome_logo_blue.png`, 24 * s, 24 * s, glyph(24 * s, '#5f7a6e'));
    await png(`chrome/browser/ui/android/favicon/java/res/drawable-${d}/chromelogo16.png`, 16 * s, 16 * s, glyph(16 * s, '#3c4043'));
  }
  for (const s of [1, 2]) {
    const c = `components/resources/default_${s}00_percent/chromium`, t = `chrome/app/theme/default_${s}00_percent/chromium`;
    await png(`${c}/favicon_product.png`, 16 * s, 16 * s, badge(16 * s));
    await png(`${c}/product_logo.png`, 171 * s, 32 * s, word(171 * s, 32 * s, '#6b7075'));
    await png(`${c}/product_logo_white.png`, 171 * s, 32 * s, word(171 * s, 32 * s, '#fff'));
    await png(`${t}/product_logo_16.png`, 16 * s, 16 * s, badge(16 * s));
    await png(`${t}/product_logo_32.png`, 32 * s, 32 * s, badge(32 * s));
    await png(`${t}/product_logo_name_22.png`, 97 * s, 22 * s, word(97 * s, 22 * s, '#3c4043'));
    await png(`${t}/product_logo_name_22_white.png`, 97 * s, 22 * s, word(97 * s, 22 * s, '#fff'));
  }
  // The search widget's picture in the widget list: paint over the logo in it.
  const preview = 'chrome/browser/ui/android/quickactionsearchwidget/java/res/drawable-nodpi/quick_action_search_widget_small_preview.png';
  const original = fs.readFileSync(path.join(src, preview)).toString('base64');
  await png(preview, 760, 208, `<img src="data:image/png;base64,${original}" style="display:block"><div style="position:absolute;left:54px;top:74px">${badge(60)}</div>`);

  // Adaptive launcher icon. Both variants use the same layers.
  const adaptive = `${HEADER}<adaptive-icon ${A}>\n    <background android:drawable="@mipmap/layered_app_icon_background"/>\n    <foreground android:drawable="@mipmap/layered_app_icon"/>\n    <monochrome android:drawable="@drawable/themed_app_icon"/>\n</adaptive-icon>\n`;
  put('chrome/android/java/res_base/drawable/ic_launcher.xml', adaptive);
  put('chrome/android/java/res_base/drawable/ic_launcher_round.xml', adaptive);
  put(`${base}/drawable/themed_app_icon.xml`, vector(108, 108, group(0.92, 54 * 0.08, 54 * 0.08, vpaths(D.paths(), '#000000', '    '))));

  // Notification icon and the other single-colour glyphs: 20 of 24dp, edges on whole dp.
  const flat = tint => vector(24, 24, vpaths(D.fitted(24, 20), '@android:color/white', '  '),
    tint ? `\n    android:tint="${tint}"` : '');
  put(`${ui}/res/drawable/ic_chrome.xml`, flat('@macro/default_icon_color'));
  put(`${res}/drawable/settings_chrome_product_24dp.xml`, flat('@macro/default_icon_color'));
  put('components/autofill/android/browser/java/res/drawable/chrome_product.xml', flat('?attr/colorControlNormal'));
  put('components/browser_ui/media/android/java/res/drawable/chrome_product_vd_24.xml', flat());
  put('chrome/browser/ui/android/theme/java/res/drawable/chrome_logo_24dp.xml', colourBadge(24));
  const before160 = path.join(old, res, 'drawable');
  fs.mkdirSync(before160, { recursive: true });
  fs.writeFileSync(path.join(before160, 'chrome_logo_24dp.xml'), colourBadge(24));

  // Chromium draws this one as a smaller circle inside a 31dp square; keep its place and size.
  const ck = 10.1429 / 36;
  put(`${res}/drawable/chrome_logo_on_circular_background.xml`, vector(31, 31, group(ck, 15.8572 - 54 * ck, 15.1429 - 54 * ck,
    vpaths([{ d: circle }], D.bg, '    ') + '\n' + vpaths(D.paths(), null, '    '))));
  put('chrome/browser/ui/android/signin/java/res/drawable/chrome_sync_logo.xml', colourBadge(24));

  // "Set as default browser" picture: swap only the logo in the middle of it.
  const promo = `${res}/drawable/default_browser_promo_fre_logo_illustration.xml`;
  const xml = fs.readFileSync(path.join(src, promo), 'utf8');
  // One entry per <path>: the glow behind, then the six that draw the logo, then the decorations.
  const parts = xml.split(/(?=  <path\b)/).slice(1);
  if (!parts[1].includes('#ffffff') || !parts[7].includes('#6DD58C')) throw new Error('the default browser picture changed, check it by eye');
  const k = 34 / 36;
  const mine = group(k, 187.79 - 54 * k, 129.8 - 54 * k, vpaths([{ d: circle }], D.bg, '    ') + '\n' + vpaths(D.paths(), null, '    ')) + '\n';
  put(promo, xml.replace(parts.slice(1, 7).join(''), () => mine));

  // Tip cards with a logo inside a bigger picture: swap the one group that draws it.
  const swapGroup = (rel, clip, mine) => {
    const x = fs.readFileSync(path.join(src, rel), 'utf8');
    const at = x.indexOf(clip);
    const open = x.lastIndexOf('<group', x.lastIndexOf('<clip-path', at));
    const end = x.indexOf('</group>', at) + '</group>'.length;
    if (at < 0 || open < 0 || x.slice(open + 6, end - 8).includes('<group')) throw new Error('a tip picture changed, check it by eye: ' + rel);
    put(rel, x.slice(0, open) + mine.trimStart() + x.slice(end));
  };
  const tip = 'chrome/browser/educational_tip/java/res/drawable';
  const t = 22 / 50;
  swapGroup(`${tip}/default_browser_promo_logo.xml`, 'M24,24h24v24h-24z',
    group(t, 36 - 54 * t, 36 - 54 * t, vpaths(D.paths(3), '@color/educational_tip_card_logo_color_6', '    ')));
  const u = 21 / 36;
  swapGroup(`${tip}/setup_list_celebratory_promo_logo.xml`, 'M168,45h42v42h-42z',
    group(u, 189 - 54 * u, 66 - 54 * u, vpaths([{ d: circle }], D.bg, '    ') + '\n' + vpaths(D.paths(), null, '    ')));

  await browser.close();
})();
