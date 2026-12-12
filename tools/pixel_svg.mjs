#!/usr/bin/env node
// Turn small ASCII pixel maps into crisp SVGs (one <rect> run per row and colour)
// for the pixel-art UI. Each character is one pixel; '.' is transparent.
//   node tools/pixel_svg.mjs   -> writes assets/pixel/*.svg
import {writeFileSync} from 'node:fs';

const C = {
  k: '#05071c', // void / outline
  n: '#0b1250', // deep navy
  b: '#16248f', // BBS blue
  m: '#2236b8', // board mask
  t: '#1c2a8c', // trace under mask
  l: '#3a50b8', // via ring
  p: '#ece6cf', // paper
  g: '#e3ab36', // gold
  h: '#fbdf8e', // gold highlight
  d: '#9a6812', // gold shade
  c: '#1d1d22', // chip
  e: '#3b3b44', // chip edge
  s: '#8b8e96', // etch grey
  q: '#24242a', // matte grain on the chip
};

function svg(rows) {
  const h = rows.length, w = rows[0].length;
  let rects = '';
  rows.forEach((row, y) => {
    if (row.length !== w) throw new Error(`row ${y} is ${row.length} wide, expected ${w}`);
    for (let x = 0; x < w;) {
      const ch = row[x];
      let end = x + 1;
      while (end < w && row[end] === ch) end++;
      if (ch !== '.') rects += `<rect x="${x}" y="${y}" width="${end - x}" height="1" fill="${C[ch]}"/>`;
      x = end;
    }
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" shape-rendering="crispEdges">${rects}</svg>\n`;
}
const out = (name, rows) => writeFileSync(new URL(`../assets/pixel/${name}.svg`, import.meta.url), svg(rows));

// Castellated edge pad, tiled down the left edge (mirrored for the right).
out('pad', [
  '.........',
  '.........',
  'kkhhhhhh.',
  'kkkghggd.',
  'kkkkgggd.',
  'kkkkkggd.',
  'kkkkkggd.',
  'kkkkkggd.',
  'kkkkgggd.',
  'kkkdgggd.',
  'kkdddddd.',
  '.........',
  '.........',
]);

// Board traces under the solder mask: right angles and 45-degree stairs, vias as rings.
const W = 64, H = 64;
const grid = Array.from({length: H}, () => Array(W).fill('.'));
const put = (x, y, ch = 't') => { if (x >= 0 && y >= 0 && x < W && y < H) grid[y][x] = ch; };
const hline = (x0, x1, y) => { for (let x = x0; x <= x1; x++) put(x, y); };
const vline = (x, y0, y1) => { for (let y = y0; y <= y1; y++) put(x, y); };
const diag = (x, y, n, dx, dy) => { for (let i = 0; i < n; i++) put(x + i * dx, y + i * dy); };
const via = (x, y) => { for (const [a, b] of [[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[-1,1],[0,1],[1,1]]) put(x + a, y + b, 'l'); put(x, y, 'n'); };
hline(0, 18, 12); diag(19, 13, 6, 1, 1); hline(25, 63, 18);
vline(40, 0, 6); diag(41, 7, 5, 1, 1); vline(46, 12, 17);
hline(0, 8, 44); diag(9, 43, 8, 1, -1); hline(17, 30, 36); diag(31, 37, 6, 1, 1); hline(37, 63, 42);
vline(52, 19, 30); diag(51, 31, 4, -1, 1); vline(48, 35, 41);
vline(22, 45, 63); hline(0, 4, 56);
via(18, 12); via(30, 36); via(52, 30); via(22, 45); via(46, 11);
out('traces', grid.map(r => r.join('')));

// Matte grain for the chip: scattered single pixels a shade lighter, no pattern to the eye.
out('grain', [
  'q.......',
  '.....q..',
  '..q.....',
  '.......q',
  '....q...',
  '.q......',
  '......q.',
  '...q....',
]);

// 9x9 window icons.
out('icon-chip', [
  '.d.d.d.d.',
  'kkkkkkkkk',
  'kceeeeeck',
  'kcpccccck',
  'kcccccccc',
  'kcccccccc',
  'kcccccccc',
  'kkkkkkkkk',
  '.d.d.d.d.',
].map(r => r.replace(/c$/, 'k')));
out('icon-room', [
  'kkkkkkkkk',
  'kpppppppk',
  'kkkkkkkkk',
  'kpkpkpkpk',
  'kpkpkpkpk',
  'kkkkkkkkk',
  'kpk.kpkpk',
  'kpk.kpkpk',
  'kkkkkkkkk',
]);
out('icon-dryer', [
  'kkkkkkkkk',
  'kpppppppk',
  'kpkkpppgk',
  'kkkkkkkkk',
  'kppkkkppk',
  'kpkbbbkpk',
  'kpkbbbkpk',
  'kppkkkppk',
  'kkkkkkkkk',
]);
out('icon-help', [
  '..kkkkk..',
  '.kkpppkk.',
  '.kp.kpk..',
  '....kpk..',
  '...kpk...',
  '...kpk...',
  '.........',
  '...kpk...',
  '...kkk...',
]);
out('icon-mode', [
  'kkkkkkkkk',
  'kpppppppk',
  'kpkkpkkpk',
  'kpppppppk',
  'kkkkkkkkk',
  '..kkpkk..',
  '...kpk...',
  '..kkkkk..',
  '.........',
]);
console.log('wrote assets/pixel/*.svg');
