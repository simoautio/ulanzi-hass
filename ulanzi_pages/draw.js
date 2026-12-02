// The clock's drawing, mirrored from firmware/pages.h so the previews match the real display.
// Change both together. Uses these globals from index.html: font, icon(id), cfg.indicators.
const W = 32, H = 8, ICON_W = 9, CELL = 8;
const TEXT_Y = 1;      // text_y in ulanzi.yaml
let SCROLL_MS = 59;    // from the clock's "Scroll speed" once the settings are read

// ---------- the clock's drawing, mirrored from firmware/pages.h (draw_page) ----------
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.substr(i, 2), 16));
function hue(h) {
  h = ((h % 360) + 360) % 360;
  const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (1 - Math.max(0, Math.min(k, 4 - k, 1)))); };
  return [f(5), f(3), f(1)];
}
const chars = s => [...s];
const adv = ch => (font[ch] || font["?"] || { a: 4 }).a;
const textWidth = s => chars(s).reduce((w, ch) => w + adv(ch), 0);
function put(buf, x, y, c) { if (x >= 0 && x < W && y >= 0 && y < H) buf[y * W + x] = c; }
function rect(buf, x, y, w, h, c) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) put(buf, x + i, y + j, c); }
function glyph(buf, x, y, ch, c) {
  const g = font[ch];
  if (g) g.rows.forEach((row, j) => { for (let i = 0; i < row.length; i++) if (row[i] === "1") put(buf, x + g.x + i, y + g.y + j, c); });
  return adv(ch);
}
// "Normal [#ff0000]red[#] normal" -> coloured runs, as parse_text in pages.h
function parseText(raw) {
  const segs = []; let plain = "", last = 0, color = null;
  for (const m of raw.matchAll(/\[#([0-9a-fA-F]{6})?\]/g)) {
    if (m.index > last) segs.push({ text: raw.slice(last, m.index), color });
    plain += raw.slice(last, m.index);
    color = m[1] ? rgb("#" + m[1]) : null;
    last = m.index + m[0].length;
  }
  if (last < raw.length) segs.push({ text: raw.slice(last), color });
  return { segs, plain: plain + raw.slice(last) };
}
function printText(buf, x, y, p, segs, width, elapsed) {
  if (p.effect === "blink" && Math.floor(elapsed / 500) % 2) return;
  let level = 1;
  if (p.effect === "fade") { const phase = (elapsed % 2000) / 1000; level = 0.15 + 0.85 * (phase < 1 ? 1 - phase : phase - 1); }
  const start = x; let n = 0;
  for (const seg of segs) for (const ch of chars(seg.text)) {
    let c = p.color;
    if (p.effect === "rainbow") c = hue(elapsed / 8 + n * 30);
    else if (seg.color) c = seg.color;
    else if (p.color2 && width > 1) { const t = (x - start) / (width - 1); c = p.color.map((v, i) => v + (p.color2[i] - v) * t); }
    x += glyph(buf, x, y, ch, c.map(v => Math.round(v * level)));
    n++;
  }
}
function line(buf, x0, y0, x1, y1, c) {
  const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  for (let err = dx + dy, guard = 0; guard < 200; guard++) {
    put(buf, x0, y0, c);
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}
function circle(buf, cx, cy, r, c, fill) {
  for (let y = -r; y <= r; y++) for (let x = -r; x <= r; x++) {
    const d = x * x + y * y;
    if (d <= r * r + r * 0.8 && (fill || d >= (r - 1) * (r - 1) + (r - 1) * 0.8)) put(buf, cx + x, cy + y, c);
  }
}
// Drawing commands, as parse_draw / run_draw in pages.h
function runDraw(buf, spec) {
  for (const part of (spec || "").split(";")) {
    const f = part.split(",");
    if (f.length < 4 || f[0].length !== 1) continue;
    const c = /^#[0-9a-fA-F]{6}$/.test(f.at(-1)) ? rgb(f.at(-1)) : [255, 255, 255], a = f.slice(1, -1).map(v => parseInt(v) || 0);
    if (f[0] === "p") put(buf, a[0], a[1], c);
    else if (f[0] === "l") line(buf, a[0], a[1], a[2], a[3], c);
    else if (f[0] === "f") rect(buf, a[0], a[1], a[2], a[3], c);
    else if (f[0] === "r") { rect(buf, a[0], a[1], a[2], 1, c); rect(buf, a[0], a[1] + a[3] - 1, a[2], 1, c); rect(buf, a[0], a[1], 1, a[3], c); rect(buf, a[0] + a[2] - 1, a[1], 1, a[3], c); }
    else if (f[0] === "c" || f[0] === "d") circle(buf, a[0], a[1], a[2], c, f[0] === "d");
    else if (f[0] === "t") { let x = a[0]; for (const ch of chars(f[3])) x += glyph(buf, x, a[1], ch, c); }
    else if (f[0] === "b" && f.length === 6) {  // picture; black is see-through
      const hex = f[5];
      for (let i = 0; i < a[2] * a[3] && i * 6 + 6 <= hex.length; i++) {
        const px = [0, 2, 4].map(k => parseInt(hex.substr(i * 6 + k, 2), 16));
        if (px[0] | px[1] | px[2]) put(buf, a[0] + i % a[2], a[1] + Math.floor(i / a[2]), px);
      }
    }
  }
}
// Overlays, as draw_overlay in pages.h. Each preview keeps its own drops in `store`.
function drawOverlay(buf, name, t, store) {
  if (!name) return;
  if (!store.drops) store.drops = Array.from({ length: 16 }, () => ({ x: Math.random() * W, y: Math.random() * H, v: Math.random() }));
  const dt = Math.min(0.2, (t - (store.last ?? t)) / 1000); store.last = t;
  if (name === "frost") {
    store.drops.slice(0, 10).forEach((d, i) => {
      d.v += dt * (0.3 + (i % 4) * 0.12);
      if (d.v >= 1) Object.assign(d, { x: Math.random() * W, y: Math.random() * H, v: 0 });
      const b = Math.sin(d.v * Math.PI) * 0.8;
      put(buf, Math.floor(d.x), Math.floor(d.y), [150, 220, 255].map(v => Math.round(v * b)));
    });
    return;
  }
  let count = 8, lo = 2.5, hi = 5, slant = 0, c = [170, 170, 180];
  if (name === "rain") { count = 10; lo = 14; hi = 22; c = [40, 90, 230]; }
  else if (name === "drizzle") { count = 5; lo = 7; hi = 11; c = [40, 90, 200]; }
  else if (name === "storm" || name === "thunder") { count = 16; lo = 20; hi = 30; slant = 0.5; c = [40, 90, 230]; }
  if (name === "thunder") {
    if (!store.flash || t > store.flash + 400) store.flash = t + 2500 + Math.random() * 5000;
    const since = t - store.flash;
    if (since >= 0 && (since < 60 || (since > 140 && since < 220))) buf.fill([90, 90, 120]);
  }
  store.drops.slice(0, count).forEach((d, i) => {
    const speed = lo + (hi - lo) * d.v;
    d.y += speed * dt;
    d.x += name === "snow" ? Math.sin(t / 700 + i) * dt * 1.5 : -speed * slant * dt;
    if (d.y >= H) Object.assign(d, { x: Math.random() * (W + (slant ? H : 0)), y: 0, v: Math.random() });
    put(buf, Math.floor(d.x), Math.floor(d.y), c);
  });
}
// Animated backgrounds, the same formulas as fx_color in pages.h
function hash(i) {
  i = ((i ^ 61) ^ (i >>> 16)) >>> 0;
  i = Math.imul(i, 9) >>> 0;
  i = (i ^ (i >>> 4)) >>> 0;
  i = Math.imul(i, 0x27d4eb2d) >>> 0;
  return (i ^ (i >>> 15)) >>> 0;
}
const level = (c, f) => c.map(v => Math.round(v * f));
function fxColor(name, x, y, ms) {
  const T = (ms % 3600000) / 1000;
  if (name === "plasma") return level(hue((Math.sin(x * 0.35 + T) + Math.sin(y * 0.6 + T * 1.3) + Math.sin((x + y) * 0.25 + T * 0.7)) * 60 + T * 40), 0.45);
  if (name === "waves") return level(hue(x * 10 + T * 60), 0.4);
  if (name === "checker") return ((x >> 1) + (y >> 1) + Math.floor(T * 2)) & 1 ? level(hue(T * 30), 0.4) : level(hue(T * 30 + 180), 0.25);
  if (name === "matrix") {
    const h = hash(x * 7919 + 1), speed = 6 + (h & 7), len = H + 6 + ((h >>> 4) & 7);
    const d = ((T * speed + ((h >>> 8) & 15)) % len) - y;
    if (d < 0 || d >= 6) return null;
    return d < 1 ? [150, 255, 150] : [0, Math.round(200 * (6 - d) / 6), 0];
  }
  if (name === "stars") {
    const h = hash(y * W + x);
    if (h & 7) return null;
    const v = Math.sin(2 * Math.PI * (T / (2 + ((h >>> 3) & 3)) + ((h >>> 8) & 255) / 255));
    return v > 0 ? level([255, 255, 255], v * v * 0.8) : null;
  }
  if (name === "ripple") {
    const d = Math.hypot(x - 15.5, (y - 3.5) * 2);
    return level(hue(T * 20 + d * 8), (Math.sin(d * 0.8 - T * 4) + 1) / 2 * 0.45);
  }
  if (name === "radar") {
    let diff = (T * 2 - Math.atan2((y - 3.5) * 2, x - 15.5)) % (2 * Math.PI);
    if (diff < 0) diff += 2 * Math.PI;
    const b = 1 - diff / 2.5;
    return b > 0 ? [0, Math.round(255 * b * 0.6), Math.round(40 * b)] : null;
  }
  return null;
}
// Where long text is at a moment; the same as scroll_pos in pages.h. `cycle` is one full run in ms.
const HOLD_MS = 1000, LOOP_GAP = 8;
function scrollPos(p, w, x0, avail, elapsed, pushing) {
  if (p.scroll === "loop") {
    const period = w + LOOP_GAP, offset = elapsed > HOLD_MS ? Math.floor((elapsed - HOLD_MS) / SCROLL_MS) : 0;
    return x0 - offset % period;
  }
  if (p.scroll === "bounce") {
    const range = w - avail, leg = HOLD_MS + range * SCROLL_MS, at = elapsed % (2 * leg), back = at >= leg, m = back ? at - leg : at;
    const moved = m > HOLD_MS ? Math.min(range, Math.floor((m - HOLD_MS) / SCROLL_MS)) : 0;
    return x0 - (back ? range - moved : moved);
  }
  const cycle = HOLD_MS + (pushing ? w + x0 : w) * SCROLL_MS + 400, at = elapsed % cycle;  // the preview starts over
  return x0 - (at > HOLD_MS ? Math.floor((at - HOLD_MS) / SCROLL_MS) : 0);
}
// p: {text, icon, color, color2, background, fx, bar, graph, line, effect, overlay, push, draw, scroll, align}
function drawPage(buf, p, elapsed, store = {}) {
  if (p.fx) for (let i = 0; i < W * H; i++) buf[i] = fxColor(p.fx, i % W, Math.floor(i / W), elapsed);
  else if (p.background) buf.fill(p.background);
  drawOverlay(buf, p.overlay, elapsed, store);
  runDraw(buf, p.draw);
  const ic = icon(p.icon), x0 = ic ? ICON_W : 0, avail = W - x0, { segs, plain } = parseText(p.text);
  let iconX = 0;
  if (p.graph) {
    const n = p.graph.length, skip = Math.max(0, n - avail);
    for (let i = skip; i < n; i++) {
      const h = +p.graph[i];
      if (h > 0) p.line ? put(buf, W - (n - i), H - h, p.color) : rect(buf, W - (n - i), H - h, 1, h, p.color);
    }
  } else if (plain) {
    const w = textWidth(plain), y = p.bar >= 0 ? TEXT_Y - 1 : TEXT_Y;
    if (w <= avail) printText(buf, p.align === "l" ? x0 : p.align === "r" ? W - w : x0 + ((avail - w + 1) >> 1), y, p, segs, w, elapsed);
    else {
      const pushing = !!(p.push && ic && !p.scroll), x = scrollPos(p, w, x0, avail, elapsed, pushing);
      printText(buf, x, y, p, segs, w, elapsed);
      if (p.scroll === "loop") printText(buf, x + w + LOOP_GAP, y, p, segs, w, elapsed);
      if (pushing) iconX = x - ICON_W;
    }
  }
  if (p.bar >= 0) {
    rect(buf, x0, H - 1, avail, 1, [40, 40, 40]);
    rect(buf, x0, H - 1, Math.round(avail * p.bar / 100), 1, p.color);
  }
  if (ic && iconX > -ICON_W) {
    const f = ic.frames[ic.ms ? Math.floor(elapsed / ic.ms) % ic.frames.length : 0];
    rect(buf, iconX, 0, ICON_W, H, p.fx ? null : (p.background || null));
    f.forEach((c, i) => put(buf, iconX + i % 8, i >> 3, c));
  }
}
const DOTS = [[[31, 0], [30, 0], [31, 1]], [[31, 3], [31, 4]], [[31, 7], [30, 7], [31, 6]]];
function drawIndicators(buf, t) {
  cfg.indicators.forEach((ind, i) => {
    const f = ind.fade ? Math.abs((t % 2000) / 1000 - 1) : 1;
    if (ind.on && !(ind.blink && Math.floor(t / 500) % 2)) DOTS[i].forEach(([x, y]) => put(buf, x, y, rgb(ind.color).map(v => Math.round(v * f))));
  });
}
function show(canvas, buf) {
  const g = canvas.getContext("2d");
  g.fillStyle = "#000"; g.fillRect(0, 0, canvas.width, canvas.height);
  for (let i = 0; i < W * H; i++) {
    const c = buf[i];
    g.fillStyle = c ? `rgb(${c})` : "#17181c";
    g.fillRect((i % W) * CELL, Math.floor(i / W) * CELL, CELL - 1, CELL - 1);
  }
}
