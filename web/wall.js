// The wall: every review of a market as one dot, city by city, one business's reviews side by side.
// Lit dots are the reviews counted for the finding on screen; the brighter ones are the reviews it quotes.
function makeWall(box, { open, hint, laid }) {
  const canvas = box.querySelector("canvas"), ctx = canvas.getContext("2d"), tip = box.querySelector(".tip");
  const base = document.createElement("canvas"), bctx = base.getContext("2d");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const STONE = "214, 210, 202", ACCENT = "142, 163, 220";
  let cities = [], blocks = [], total = 0, pitch = 3, across = 3, rows = 1, size = 2, width = 0, height = 0;  // `across` is the step between columns
  const place = new Map();  // review id -> [block, place in its city, place in the whole market]
  let lit = new Set(), quoted = new Set(), checked = 1;
  const level = new Map();  // review id -> how lit it is drawn right now, 0 to 1
  let moves = new Map();    // review id -> {from, to, start, length}: dots on their way in or out
  let frame = 0, over = null, wanted = 0, asked = null, reading = 0;  // reading: when Savant began to read, while it still is

  // The largest dots that fit: one city spans the full width, several share it with even gaps between them.
  function layout() {
    width = box.clientWidth;
    total = cities.reduce((n, c) => n + c.ids.length, 0);
    if (!width || !total) return false;
    let found = null;
    for (let p = 9; p >= 2 && !found; p--) {
      if (cities.length === 1) {
        const cols = Math.floor(width / p), r = Math.ceil(total / cols);
        if (r * p <= 232) found = { p, r, gap: 0 };
        continue;
      }
      for (let r = Math.floor(368 / p); r >= Math.floor(120 / p) && !found; r--) {  // several cities may stand taller, to keep their dots large enough to see and to hit
        const used = cities.reduce((n, c) => n + Math.ceil(c.ids.length / r), 0) * p, gap = (width - used) / (cities.length - 1);
        if (gap >= 18 && (gap <= 72 || p === 2)) found = { p, r, gap };
      }
    }
    if (!found) found = { p: 2, r: 116, gap: 8 };
    pitch = found.p; rows = found.r; size = pitch >= 5 ? pitch - 2 : pitch - 1; height = rows * pitch;
    across = cities.length === 1 ? (width - size) / (Math.ceil(total / rows) - 1 || 1) : pitch;  // one city is stretched a hair to end at the right edge
    blocks = []; place.clear();
    let x = 0, seen = 0;
    cities.forEach((c, b) => {
      const w = Math.ceil(c.ids.length / rows) * across;
      blocks.push({ city: c.city, x: Math.round(x), w, n: c.ids.length });
      c.ids.forEach((id, i) => place.set(id, [b, i, seen + i]));
      seen += c.ids.length; x += w + found.gap;
    });
    const dpr = window.devicePixelRatio || 1;
    for (const c of [canvas, base]) { c.width = Math.round(width * dpr); c.height = Math.round(height * dpr); }
    canvas.style.height = `${height}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); bctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return true;
  }
  const xy = ([b, i]) => [blocks[b].x + Math.floor(i / rows) * across, (i % rows) * pitch];
  function dot(c, x, y, grow, round) {
    if (size >= 4 || round) { c.beginPath(); c.arc(x + size / 2, y + size / 2, size / 2 + grow, 0, 6.2832); c.fill(); }
    else c.fillRect(x - grow, y - grow, size + 2 * grow, size + 2 * grow);
  }
  // Every dot at rest. While a count is under way the reviews not looked at yet sit dimmer than the ones that were.
  function rest() {
    bctx.clearRect(0, 0, width, height);
    const reached = Math.round(checked * total);
    for (const [dim, from, to] of [[0.15, 0, reached], [0.06, reached, total]]) {
      bctx.fillStyle = `rgba(${STONE}, ${dim})`;
      for (const p of place.values()) if (p[2] >= from && p[2] < to) dot(bctx, ...xy(p), 0);
    }
  }
  function paint(now) {
    frame = 0;
    ctx.clearRect(0, 0, width, height);
    ctx.drawImage(base, 0, 0, width, height);
    if (reading && !still.matches) {  // while Savant reads, a soft band of light crosses the wall: the dots under it are drawn again, brightest mid-band
      const band = Math.max(160, width * 0.14), left = ((now - reading) % 3600) / 3600 * (width + band) - band, k = base.width / width;
      for (let n = 0; n < 8; n++) {
        const x = Math.max(0, left + n * band / 8), w = Math.min(width, left + (n + 1) * band / 8) - x;
        if (w <= 0) continue;
        ctx.globalAlpha = Math.sin(Math.PI * (n + 0.5) / 8);
        for (let twice = 0; twice < 2; twice++) ctx.drawImage(base, x * k, 0, w * k, base.height, x, 0, w, height);
      }
      ctx.globalAlpha = 1;
    }
    for (const [id, m] of moves) {
      const t = Math.min(1, Math.max(0, (now - m.start) / m.length)), v = m.from + (m.to - m.from) * t * (2 - t);
      if (t >= 1) { moves.delete(id); if (m.to) level.set(id, 1); else level.delete(id); } else level.set(id, v);
    }
    for (const bright of [false, true]) {
      for (const [id, v] of level) {
        if (quoted.has(id) !== bright || !place.has(id)) continue;
        ctx.fillStyle = `rgba(${bright ? STONE : ACCENT}, ${v})`;
        dot(ctx, ...xy(place.get(id)), bright ? Math.max(1.5, pitch / 5) : size < 4 ? 0.5 : 0, bright);
      }
    }
    if (over && place.has(over)) {
      const [x, y] = xy(place.get(over)), r = Math.max(size / 2 + 2.5, 4);
      ctx.strokeStyle = `rgba(${STONE}, 0.9)`; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(x + size / 2, y + size / 2, r, 0, 6.2832); ctx.stroke();
    }
    if (moves.size || reading && !still.matches) frame = requestAnimationFrame(paint);
  }
  const redraw = () => { if (!frame) frame = requestAnimationFrame(paint); };

  // Change what is lit. Dots that stay lit do not move; new ones come in left to right, and the ones no longer lit fade out.
  // `quick` brings new dots in at once, for reviews that pass while a count is being watched.
  function show(next, quick) {
    asked = next;
    if (box.clientWidth !== width || !place.size) { if (!layout()) return; rest(); laid(); }  // the wall was hidden, or the window changed size
    const was = checked;
    checked = next.checked == null ? 1 : next.checked;
    quoted = new Set(next.quoted || []);
    reading = next.reading ? reading || performance.now() : 0;
    const on = new Set([...(next.lit || []), ...quoted].filter((id) => place.has(id)));
    if (Math.round(was * total) !== Math.round(checked * total)) rest();
    const now = performance.now(), calm = still.matches;
    for (const id of on) {
      if (lit.has(id)) continue;
      if (calm) { level.set(id, 1); continue; }
      const wait = quick ? 0 : 60 + 340 * (xy(place.get(id))[0] / width);
      moves.set(id, { from: level.get(id) || 0, to: 1, start: now + wait, length: 260 });
    }
    for (const id of lit) {
      if (on.has(id)) continue;
      if (calm) level.delete(id); else moves.set(id, { from: level.get(id) || 1, to: 0, start: now, length: 160 });
    }
    lit = on;
    redraw();
  }

  // The dot under the pointer. Small dots are hard to hit, so a lit one within reach wins over a plain one right under it.
  function at(ev) {
    const edge = canvas.getBoundingClientRect(), mx = ev.clientX - edge.left, my = ev.clientY - edge.top;
    let best = null, near = 11;
    const reach = Math.ceil(11 / pitch);
    blocks.forEach((b, bi) => {
      if (mx < b.x - 11 || mx > b.x + b.w + 11) return;
      const col = Math.floor((mx - b.x) / across), row = Math.floor(my / pitch), ids = cities[bi].ids;
      for (let c = col - reach; c <= col + reach; c++) for (let r = row - reach; r <= row + reach; r++) {
        if (c < 0 || r < 0 || r >= rows) continue;
        const id = ids[c * rows + r];
        if (!id) continue;
        const d = Math.hypot(b.x + c * across + size / 2 - mx, r * pitch + size / 2 - my);
        const d2 = quoted.has(id) ? d - 6 : lit.has(id) ? d - 3 : d < pitch ? d + 3 : 99;
        if (d2 < near) { near = d2; best = id; }
      }
    });
    return best;
  }
  canvas.addEventListener("mousemove", (ev) => {
    const id = at(ev);
    if (id === over) return;
    over = id; redraw();
    canvas.style.cursor = id ? "pointer" : "";
    tip.hidden = true;
    if (!id) return;
    const mine = ++wanted;
    Promise.resolve(hint(id)).then((lines) => {
      if (mine !== wanted || over !== id || !lines) return;
      tip.replaceChildren(...lines.map((text, n) => { const p = document.createElement("p"); p.className = n ? "s" : "t"; p.textContent = text; return p; }));
      tip.hidden = false;
      const [x, y] = xy(place.get(id)), w = tip.offsetWidth;
      tip.style.left = `${Math.max(0, Math.min(width - w, x - w / 2))}px`;
      tip.style.top = `${y + pitch + 10}px`;
    });
  });
  canvas.addEventListener("mouseleave", () => { over = null; wanted++; tip.hidden = true; redraw(); });
  canvas.addEventListener("click", (ev) => { const id = at(ev); if (id) open(id); });
  new ResizeObserver(() => { if (box.clientWidth !== width && asked) show(asked, true); }).observe(box);

  return {
    // A market's reviews: [{city, ids}]. Whatever was lit is forgotten.
    set(next) {
      cities = next; lit = new Set(); quoted = new Set(); level.clear(); moves.clear(); place.clear(); over = null; checked = 1; asked = null; reading = 0; tip.hidden = true;
      width = 0;
    },
    show,
    has: (id) => place.has(id),
    blocks: () => blocks,
    spot: (id) => (place.has(id) ? xy(place.get(id)).map((v) => v + size / 2) : null),  // where a review's dot is, from the wall's top left
  };
}
