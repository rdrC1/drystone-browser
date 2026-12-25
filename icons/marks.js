// Drystone's mark, a letter D built of stones, in the 108-unit space of an Android adaptive icon.
const f = n => +n.toFixed(2);
const P = pts => 'M' + pts.map(p => p.map(f).join(',')).join('L') + 'Z';

// One curved stone between two angles (degrees, 180 = left), with parallel joints of width g.
function sector(cx, cy, R, r, a0, a1, g, j0 = true, j1 = true) {
  const d = (rad, on) => on ? Math.asin(g / 2 / rad) * 180 / Math.PI : 0;
  const pt = (rad, a) => [f(cx + rad * Math.cos(a * Math.PI / 180)), f(cy - rad * Math.sin(a * Math.PI / 180))].join(',');
  return `M${pt(R, a0 - d(R, j0))}A${R},${R} 0 0 1 ${pt(R, a1 + d(R, j1))}L${pt(r, a1 + d(r, j1))}A${r},${r} 0 0 0 ${pt(r, a0 - d(r, j0))}Z`;
}

// x0..x1 is the stem, top..bot the height; h is the end blocks' height, m the middle one's.
function build({ x0, x1, top, bot, g, h, m, cx, R, r }) {
  const out = [], cy = (top + bot) / 2;
  const rect = (a, b) => out.push({ d: P([[x0, a], [x1, a], [x1, b], [x0, b]]), role: 'stone' });
  rect(top, top + h); rect(top + h + g, top + h + g + m); rect(bot - h, bot);
  [[90, 30], [30, -30], [-30, -90]].forEach(([a0, a1], i) =>
    out.push({ d: sector(cx, cy, R, r, a0, a1, g, i > 0, i < 2), role: i === 1 ? 'accent' : 'stone' }));
  return out;
}

// The stem is heavy, so the shape's area, not its outline, is put on the centre (54): the outline
// sits 3 units right of centred. Centred by outline it looks well left of centre.
function monogram(g = 2.4) {
  const h = (50 - 2 * g) / 3;
  return build({ x0: 36, x1: 49, top: 29, bot: 79, g, h, m: h, cx: 49 + g, R: 25, r: 12 });
}

// For small sizes: the same mark drawn on an N by N pixel grid, about `height` pixels tall, with the
// stem, the outer edges and the stem's joints on whole pixels.
function fitted(N, height) {
  let H = Math.round(height);
  if ((N - H) % 2) H += 1;
  const g = Math.max(1, Math.round(H / 20)), h = Math.round((H - 2 * g) / 3), w = Math.round(0.26 * H);
  // At 16px the half pixel left over goes to the left: rounded the other way the mark reads as right of centre.
  const x0 = Math.round(N / 2 - 0.355 * H - (N <= 16 ? 0.5 : 0)), top = (N - H) / 2;
  return build({ x0, x1: x0 + w, top, bot: top + H, g, h, m: H - 2 * h - 2 * g, cx: x0 + w + g, R: H / 2, r: Math.round(0.48 * H) / 2 });
}

module.exports = { paths: monogram, fitted, bg: '#E0D4B8', stone: '#2F3A36', accent: '#A9552F' };
