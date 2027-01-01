'use strict';

// Plain product links only. QR Model 2, version 5-L, single ASCII byte segment.
// No remote QR service, link resolution, cookies, navigation or storage.
function drawProductQR(canvas, url) {
  const size = 37, quiet = 4, scale = 6;
  if (!canvas || typeof canvas.getContext !== 'function') return false;
  canvas.width = canvas.height = (size + quiet * 2) * scale;
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const allowed = [
    /^https:\/\/item\.taobao\.com\/item\.htm\?id=\d{5,20}(?:&skuId=\d{1,20})?$/,
    /^https:\/\/detail\.tmall\.com\/item\.htm\?id=\d{5,20}(?:&skuId=\d{1,20})?$/,
    /^https:\/\/mobile\.yangkeduo\.com\/goods\.html\?goods_id=\d{5,20}(?:&sku_id=\d{1,20})?$/,
    /^https:\/\/www\.goofish\.com\/item\?id=\d{5,20}$/
  ];
  if (typeof url !== 'string' || url.length > 106 || !allowed.some(pattern => pattern.test(url))) return false;

  // Byte-mode marker (4 bits), length (8), payload, terminator (4), pad bytes.
  const bits = [];
  function append(value, width) {
    for (let shift = width - 1; shift >= 0; shift--) bits.push((value >>> shift) & 1);
  }
  append(4, 4);
  append(url.length, 8);
  for (const ch of url) append(ch.charCodeAt(0), 8);
  append(0, 4);
  for (let pad = 0; bits.length < 108 * 8; pad++) append(pad % 2 ? 0x11 : 0xec, 8);

  // One block of 108 data and 26 error-correction codewords.
  function multiply(a, b) {
    let v = 0;
    for (; b; b >>>= 1) {
      if (b & 1) v ^= a;
      a = (a << 1) ^ ((a & 128) ? 0x11d : 0);
    }
    return v;
  }
  const generator = [1];
  for (let i = 0, root = 1; i < 26; i++, root = multiply(root, 2)) {
    generator.push(0);
    for (let j = generator.length - 1; j > 0; j--) generator[j] ^= multiply(generator[j - 1], root);
  }
  const parity = Array(26).fill(0);
  for (let i = 0; i < bits.length; i += 8) {
    let byte = 0;
    for (let j = 0; j < 8; j++) byte = (byte << 1) | bits[i + j];
    const lead = byte ^ parity.shift();
    parity.push(0);
    for (let j = 0; j < 26; j++) parity[j] ^= multiply(generator[j + 1], lead);
  }
  for (const byte of parity) append(byte, 8);
  append(0, 7); // Version 5 remainder.

  const base = Array.from({length: size}, () => Array(size).fill(-1));
  for (let i = 0; i < size; i++) base[6][i] = base[i][6] = 1 - (i & 1);
  for (const [cx, cy] of [[3, 3], [3, 33], [33, 3], [30, 30]]) {
    const alignment = cx === 30;
    const radius = alignment ? 2 : 4;
    for (let y = Math.max(0, cy - radius); y <= Math.min(size - 1, cy + radius); y++) {
      for (let x = Math.max(0, cx - radius); x <= Math.min(size - 1, cx + radius); x++) {
        const d = Math.max(Math.abs(x - cx), Math.abs(y - cy));
        base[y][x] = Number(alignment ? d !== 1 : d <= 1 || d === 3);
      }
    }
  }
  const formatA = [[8,0],[8,1],[8,2],[8,3],[8,4],[8,5],[8,7],[8,8],[7,8],[5,8],[4,8],[3,8],[2,8],[1,8],[0,8]];
  const formatB = Array.from({length: 15}, (_, i) => i < 8 ? [size - 1 - i, 8] : [8, size - 15 + i]);
  for (const [x,y] of [...formatA, ...formatB]) base[y][x] = 0;
  base[size - 8][8] = 1;
  const cells = [];
  let up = true;
  for (let right = size - 1; right > 0; right -= 2) {
    if (right === 6) right--; // Skip timing column.
    for (let row = 0; row < size; row++) {
      const y = up ? size - row - 1 : row;
      for (const x of [right, right - 1]) if (base[y][x] < 0) cells.push([x, y]);
    }
    up = !up;
  }
  if (cells.length !== bits.length) return false;

  // Score each QR mask for runs, solid squares, finder-like patterns and balance.
  function penalty(grid) {
    let score = 0, dark = 0;
    for (let i = 0; i < size; i++) {
      for (let j = 0; j < size; j++) {
        const c = grid[i][j];
        dark += c;
        if (i && j && c === grid[i-1][j] && c === grid[i][j-1] && c === grid[i-1][j-1]) score += 3;
      }
      for (const line of [grid[i], grid.map(row => row[i])]) {
        let run = 0, last = -1, windowBits = 0;
        for (const c of line) {
          run = c === last ? run + 1 : 1;
          last = c;
          if (run >= 5) score += run === 5 ? 3 : 1;
          windowBits = ((windowBits << 1) | c) & 2047;
          if (windowBits === 0b00001011101 || windowBits === 0b10111010000) score += 40;
        }
      }
    }
    return score + Math.floor(Math.abs(20 * dark / (size * size) - 10)) * 10;
  }
  const masks = [
    (x,y) => (x + y) % 2,
    (x,y) => y % 2,
    (x,y) => x % 3,
    (x,y) => (x + y) % 3,
    (x,y) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2,
    (x,y) => x*y % 2 + x*y % 3,
    (x,y) => (x*y % 2 + x*y % 3) % 2,
    (x,y) => ((x+y) % 2 + x*y % 3) % 2
  ];
  let best, lowest = Infinity;
  for (const [index, mask] of masks.entries()) {
    const grid = base.map(row => row.slice());
    const flags = 8 | index; // L, then mask index.
    let remainder = flags << 10;
    for (let bit = 14; bit >= 10; bit--) {
      if (remainder & (1 << bit)) remainder ^= 0x537 << (bit - 10);
    }
    const format = ((flags << 10) | remainder) ^ 0x5412;
    for (const band of [formatA, formatB]) {
      band.forEach(([x, y], i) => { grid[y][x] = (format >>> i) & 1; });
    }
    cells.forEach(([x,y], i) => { grid[y][x] = bits[i] ^ Number(mask(x,y) === 0); });
    const score = penalty(grid);
    if (score < lowest) { best = grid; lowest = score; }
  }
  ctx.fillStyle = '#000';
  best.forEach((row, y) => row.forEach((dark, x) => {
    if (dark) ctx.fillRect((quiet + x) * scale, (quiet + y) * scale, scale, scale);
  }));
  return true;
}
