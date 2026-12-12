// Skin maker maths: derive() builds a complete skin from three seed colours (background, text, accent) plus light/dark.
// Everything else follows from the seeds, the way basetoken / bernankez theme generators work. The output must pass
// remix/skins.py's sanitizer: #hex for solid colours, rgba(r,g,b,a) for translucent ones.
const SKIN_SOLID = ['bg', 'ink', 'mute', 'accent', 'on-accent', 'w1', 'w2', 'w3', 'vox', 'inst', 'drm', 'bass', 'oth'];
const SKIN_GLASS = ['glass', 'glass2', 'edge', 'hi', 'line', 'shadow'];
const SKIN_KEYS = ['color-scheme', ...SKIN_SOLID, ...SKIN_GLASS, 'wash', 'radius'];

const hexRgb = h => {
  h = h.replace('#', '');
  if (h.length < 6) h = [...h].map(c => c + c).join('');
  return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
};
const rgbHex = c => '#' + c.map(x => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, '0')).join('');
const rgbaStr = (c, a) => `rgba(${c.map(x => Math.round(x)).join(',')},${+a.toFixed(2)})`;
const mixRgb = (a, b, t) => a.map((x, i) => x + (b[i] - x) * t);  // t = 0 gives a, 1 gives b
function rgbHsl([r, g, b]) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}
function hslRgb(h, s, l) {
  const f = n => { const k = (n + h / 30) % 12; return 255 * (l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))) };
  return [f(0), f(8), f(4)];
}
const lumOf = c => { const [r, g, b] = c.map(x => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4 }); return .2126 * r + .7152 * g + .0722 * b };
const contrastOf = (a, b) => { const x = lumOf(a), y = lumOf(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05) };

// One colour value from a skin (hex, rgb()/rgba(), or the Ableton skin's color-mix) as {c:[r,g,b], a}.
function parseCol(v) {
  v = String(v).trim();
  const mix = v.match(/^color-mix\(in srgb,\s*(#[0-9a-f]+)\s+([\d.]+)%,\s*transparent\)$/i);
  if (mix) { const p = parseCol(mix[1]); return { c: p.c, a: p.a * mix[2] / 100 } }
  const fn = v.match(/^rgba?\(([^)]*)\)$/i);
  if (fn) { const n = fn[1].split(',').map(Number); return { c: n.slice(0, 3), a: n.length > 3 ? n[3] : 1 } }
  const h = v.replace('#', '');
  const x = h.length < 6 ? [...h].map(c => c + c).join('') : h;
  return { c: hexRgb(x.slice(0, 6)), a: x.length > 6 ? parseInt(x.slice(6, 8), 16) / 255 : 1 };
}

// Make every colour editable: solid ones become #rrggbb, translucent ones rgba(); color-mix becomes rgba.
function normalize(v) {
  const o = { ...v };
  for (const k of SKIN_SOLID) if (o[k]) o[k] = rgbHex(parseCol(o[k]).c);
  for (const k of SKIN_GLASS) if (o[k]) { const p = parseCol(o[k]); o[k] = rgbaStr(p.c, p.a) }
  return o;
}

function derive({ bg, ink, accent, scheme }) {
  const dark = scheme === 'dark', B = parseCol(bg).c, I = parseCol(ink).c, A = parseCol(accent).c;
  const [h] = rgbHsl(A);
  // stems: hue steps round the accent (sage: +57 +119 +210 +240), richer and brighter on dark
  const spin = d => rgbHex(hslRgb((h + d) % 360, dark ? .7 : .45, dark ? .66 : .55));
  const [inst, bass, oth, drm] = [60, 120, 200, 240].map(spin);
  const dkText = [20, 21, 26];
  return {
    'color-scheme': dark ? 'dark' : 'light',
    bg: rgbHex(B), ink: rgbHex(I), mute: rgbHex(mixRgb(I, B, .45)),
    accent: rgbHex(A), 'on-accent': contrastOf(A, [255, 255, 255]) >= contrastOf(A, dkText) ? '#ffffff' : rgbHex(dkText),
    w1: rgbHex(A), w2: inst, w3: drm, vox: rgbHex(A), inst, drm, bass, oth,
    glass: rgbaStr([255, 255, 255], dark ? .06 : .46), glass2: rgbaStr([255, 255, 255], dark ? .05 : .40),
    edge: rgbaStr([255, 255, 255], dark ? .11 : .78), hi: rgbaStr([255, 255, 255], dark ? .08 : .92),
    line: rgbaStr(I, dark ? .10 : .09),
    shadow: dark ? rgbaStr(mixRgb(B, [0, 0, 0], .85), .45) : rgbaStr(I, .08),  // on dark, ink is light: darken bg instead
    wash: dark ? '.34' : '.42', radius: '14px',
  };
}

if (typeof module === 'object') module.exports = { derive, normalize, parseCol, contrastOf, hexRgb, SKIN_KEYS, SKIN_SOLID, SKIN_GLASS };

if (typeof module === 'object' && require.main === module) {
  const seeds = [{ bg: '#EDF2EF', ink: '#1D2622', accent: '#2E8B6E', scheme: 'light' }, { bg: '#0E1016', ink: '#ECEEF3', accent: '#8C7BFF', scheme: 'dark' }];
  const out = seeds.map(derive);
  if (process.argv.includes('--json')) console.log(JSON.stringify(out));
  else {
    const assert = require('assert'), ok = /^(#[0-9a-f]{6}|rgba\(\d{1,3},\d{1,3},\d{1,3},(0|1|0?\.\d{1,2}|1)\))$/;
    for (const v of out) {
      assert.deepStrictEqual(Object.keys(v).sort(), [...SKIN_KEYS].sort());
      for (const k of [...SKIN_SOLID, ...SKIN_GLASS]) assert(ok.test(v[k]), k + ' ' + v[k]);
      assert(v.vox === v.accent && v.w1 === v.accent && v.w2 === v.inst && v.w3 === v.drm);
      assert(contrastOf(parseCol(v['on-accent']).c, parseCol(v.accent).c) >= 3, 'on-accent contrast');
      assert(new Set([v.accent, v.inst, v.drm, v.bass, v.oth]).size === 5, 'stems are distinct');
      assert(/^(0?\.\d+)$/.test(v.wash) && /^\d+px$/.test(v.radius));
    }
    assert.strictEqual(out[0].mute, '#7b827e');  // sage's hand-picked one is #7E8B85
    assert.strictEqual(out[0].glass, 'rgba(255,255,255,0.46)');
    assert.strictEqual(derive({ ...seeds[1], accent: '#3b2fa0' })['on-accent'], '#ffffff');
    assert.strictEqual(derive({ bg: '#fff', ink: '#000', accent: '#ffee00', scheme: 'light' })['on-accent'], '#14151a');
    assert.deepStrictEqual(parseCol('color-mix(in srgb,#363636 72%,transparent)'), { c: [54, 54, 54], a: .72 });
    assert.strictEqual(normalize({ glass: 'color-mix(in srgb,#363636 72%,transparent)', bg: '#fff' }).glass, 'rgba(54,54,54,0.72)');
    assert.strictEqual(normalize({ bg: '#fff' }).bg, '#ffffff');
    console.log('skinmaker self-test ok');
  }
}
