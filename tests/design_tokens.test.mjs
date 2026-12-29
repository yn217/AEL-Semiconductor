import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const css = readFileSync(new URL('../viewer/styles/style.css', import.meta.url), 'utf8');
const declarations = block => Object.fromEntries([...block.matchAll(/(--[\w-]+)\s*:\s*([^;{}]+)(?=;|$)/g)].map(([, key, value]) => [key, value.trim()]));
const root = declarations(css.match(/:root\s*\{([^}]+)\}/)[1]);
const light = declarations(css.match(/\.light\s*\{([^}]+)\}/)[1]);
function resolve(tokens, name, seen = new Set()) {
  assert.ok(!seen.has(name), `Token cycle at ${name}`);
  seen.add(name);
  const value = tokens[name];
  assert.ok(value, `Missing ${name}`);
  const ref = value.match(/^var\((--[\w-]+)\)$/);
  return ref ? resolve(tokens, ref[1], seen) : value;
}
function luminance(hex) {
  assert.match(hex, /^#[\da-f]{6}$/i);
  const rgb = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
}
for (const [theme, tokens] of [['dark', root], ['light', {...root, ...light}]]) {
  test(`${theme} semantic text and status contrast`, () => {
    const pairs = ['--text-primary', '--text-secondary', '--status-pass', '--status-warning', '--status-fail', '--status-unknown', '--status-ai']
      .flatMap(fg => ['--surface-canvas', '--surface-panel', '--surface-subtle'].map(bg => [fg, bg]));
    pairs.push(['--selection-fg', '--selection-bg']);
    for (const [fg, bg] of pairs) {
      const a = luminance(resolve(tokens, fg)), b = luminance(resolve(tokens, bg));
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      assert.ok(ratio >= 4.5, `${fg} on ${bg}: ${ratio.toFixed(2)}:1`);
    }
  });
}
