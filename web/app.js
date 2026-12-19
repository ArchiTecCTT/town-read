// Town Read's page. Pick a market and ask a question, or open one already asked. Each question is a session: the steps the models
// and tools took, then the answer one finding at a time. The wall shows every review of the market with the open finding's reviews
// lit, and any dot or quote opens the full review.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const num = (n) => Number(n).toLocaleString("en-US");
const clock = (s) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.floor(Math.max(0, s) % 60)).padStart(2, "0")}`;
const took = (s) => (s < 90 ? `${s} s` : `${Math.round(s / 60)} min`);
const money = (c) => (c < 0.995 ? `${Math.round(c * 100)}¢` : `$${c.toFixed(2)}`);
const clip = (text, n) => (text.length > n ? `${text.slice(0, n).trimEnd()}…` : text);
const bare = (quote) => quote.replace(/^["“]|["”]$/g, "");
const secs = (s) => (s == null ? "" : s < 90 ? `${Math.round(s)} s` : clock(s));
// An answer's whole cost and time: the read, the count and the correction.
const summed = (a, end) => Object.entries(a.checks).reduce((n, [k, v]) => n + (k.endsWith(end) ? v || 0 : 0), 0);  // the read plus every check after it
const cost = (a) => a.cost_usd + summed(a, "_cost_usd");
const time = (a) => a.total_seconds || a.seconds + summed(a, "_seconds");

let markets = [];
let canAdd = false;
let market = null;       // the market on screen
let state = null;        // its questions: answered and still being answered
let view = "questions";  // what the left column lists: questions or businesses
let chosen = null;       // id of the question on screen; none is a new question, not asked yet
let business = null;     // id of the business on screen
let follow = null;       // id of a question just asked: open its answer when it lands
let sheet = null;        // what the main pane shows: a title, a few lines, and rows that each light part of the wall
let picked = 0;          // which row of the sheet is open
let live = null;         // the question being watched while it is answered: what has arrived so far
const runOpen = {};      // sheet key -> whether a finished run's steps are open
const facts = {};        // market -> {names: business id -> name, reviews_by_city}
const reviews = {};      // market -> review id -> review
const listed = {};       // market -> {findings, list of businesses, answers: how many answers it was worked out from}
const walls = {};        // market -> {cities: [{city, ids}]}: every review, in the order the wall draws them

async function get(url) { const r = await fetch(url); if (!r.ok) throw new Error((await r.json()).error || r.statusText); return r.json(); }
async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
}
const api = (path, extra = "") => `/api/${path}?market=${market.slug}${extra}`;
// The model sometimes refers to a business by its id (C012): show the name instead.
const named = (text) => text.replace(/\bC\d{3,4}\b/g, (id) => ((facts[market.slug] || {}).names || {})[id] || id);
const share = (n, of) => { const p = of ? (100 * n) / of : 0; return `${p >= 10 ? Math.round(p) : p.toFixed(1)}%`; };
const several = () => Object.keys(market.cities || {}).length > 1;
const stars = (r) => (r.kind === "site" ? "its own website" : `${Math.round(r.rating)}★`);
const source = (r, own) => [!own && r.clinic, !own && several() && r.city, stars(r), r.when].filter(Boolean).join(" · ");

async function known(ids) {
  const have = (reviews[market.slug] ||= {});
  const missing = [...new Set(ids)].filter((i) => i && !have[i]);
  if (missing.length) Object.assign(have, await get(api("reviews", `&ids=${missing.join(",")}`)));
  return have;
}

const wall = makeWall($("wall"), {
  hint: async (id) => { const r = (await known([id]))[id]; return r && [clip(r.text, 130), source(r)]; },
  open: async (id) => {
    const quote = sheet && sheet.rows[picked] && sheet.rows[picked].quotes.find((q) => q.e.review_id === id);
    const r = (await known([id]))[id];
    if (r) openReview(quote ? quote.e : { review_id: id }, r);
  },
  laid: () => drawCities(),
});

function drawMarkets() {
  const sel = $("market");
  const groups = new Map();
  for (const m of markets) { if (!groups.has(m.kind)) groups.set(m.kind, []); groups.get(m.kind).push(m); }
  sel.replaceChildren(...[...groups].map(([kind, list]) => {
    const g = el("optgroup"); g.label = kind;
    g.append(...list.map((m) => { const o = el("option", null, m.city); o.value = m.slug; return o; }));
    return g;
  }));
  sel.value = market.slug;
  $("add").hidden = !canAdd;
  $("facts").textContent = market.building ? "" : `${market.kind} · ${num(market.businesses)} businesses · ${num(market.reviews)} reviews · ${num(market.tokens)} tokens in one prompt`;
  $("question").placeholder = several() ? "Ask anything across these cities" : "Ask anything about this market";
  $("composer").hidden = !!market.building;  // nothing to ask until its reviews are in
}

function sideRow(current, title, meta, wrong, go, cls) {
  const li = el("li"), b = el("button", cls);
  b.type = "button";
  b.setAttribute("aria-current", String(current));
  b.append(el("span", "q", title));
  if (meta) b.append(el("span", "m" + (wrong ? " wrong" : ""), meta));
  b.onclick = go;
  li.append(b);
  return li;
}

function drawSide() {
  for (const b of $("views").children) b.setAttribute("aria-pressed", String(b.dataset.view === view));
  $("filter").hidden = view !== "businesses";
  const list = $("list");
  if (!state || market.building) return list.replaceChildren();
  if (view === "businesses") {
    const all = (listed[market.slug] || {}).list || [];
    const want = $("filter").value.trim().toLowerCase();
    return list.replaceChildren(...all.filter((b) => !want || b.name.toLowerCase().includes(want)).map((b) => sideRow(b.cid === business, b.name,
      [several() && b.city, b.rating && `${b.rating}★`].filter(Boolean).join(" · "), false, () => { business = b.cid; drawSide(); drawMain(); })));
  }
  const rows = [sideRow(!chosen, "New question", null, false, () => choose(null), "new")];
  rows.push(...state.asking.map((a) => sideRow(a.id === chosen, a.question, a.error ? "Could not finish" : "Being answered", !!a.error, () => choose(a.id))));
  const under = new Set(state.asking.map((a) => a.id));  // an answer is stored before its count is done: list it once
  rows.push(...state.answers.filter((a) => !under.has(a.id)).map((a) => sideRow(a.id === chosen, a.question, null, false, () => choose(a.id))));
  list.replaceChildren(...rows);
}

// ---- the main pane: one sheet at a time, changed in place while its key stays the same ----

const put = (node, text) => { if (node.textContent !== text) node.textContent = text; };
const line = (node, text) => { node.hidden = !text; put(node, text || ""); };
function again(node, cls) { node.classList.remove(cls); void node.offsetWidth; node.classList.add(cls); }  // restart an entrance

// One piece of evidence: a quote or the start of a review, opening the full review.
function quoteItem(li, q) {
  if (!li) {
    li = el("li"); const b = el("button"); b.type = "button";
    b.append(el("span", "t"), el("span", "en"), el("span", "s"));
    b.onclick = () => li.q.r && openReview(li.q.e, li.q.r);
    li.append(b);
  }
  const [t, en, s] = li.firstChild.children;
  li.q = q;
  li.firstChild.disabled = !q.r;
  put(t, `“${q.text}”`);
  en.hidden = !q.e.english; put(en, q.e.english ? `In English: “${q.e.english}”` : "");
  put(s, (q.lead ? `${q.lead} · ` : "") + (q.r ? source(q.r, q.own) : q.e.review_id || ""));
  return li;
}
function fill(list, items, make) {
  items.forEach((item, n) => { const have = list.children[n], li = make(have, item, n); if (!have) list.append(li); });
  while (list.children.length > items.length) list.lastChild.remove();
}

function rowItem(li, row, n, entering) {
  if (!li) {
    li = el("li"); const b = el("button"); b.type = "button";
    b.append(el("span", "h"), el("span", "c"), el("span", "d"));
    b.onclick = () => pick(n);
    li.append(el("p", "group"), b);
    if (entering) li.classList.add("in");
  }
  const [group, b] = li.children, [h, c, d] = b.children;
  line(group, row.group);
  b.setAttribute("aria-current", String(n === picked));
  put(h, row.title); put(c, row.count || "");
  const words = [row.detail, ...(row.notes || [])].filter(Boolean);
  d.hidden = n !== picked || !words.length;
  if (d.dataset.words !== words.join("\n")) { d.dataset.words = words.join("\n"); d.replaceChildren(...words.map((w, i) => el("span", i ? "n" : null, w))); }
  return li;
}

// ---- the run: what each model and tool did, in order, the way a coding agent shows its tool calls ----

const step = (tool, name, state, note, time, detail) => ({ tool, name, state, note, time, detail });
function stepItem(li, s) {
  if (!li) { li = el("li"); const r = el("div", "r"); r.append(el("span", "w"), el("span", "n"), el("span", "o"), el("span", "t")); li.append(r, el("p", "d")); }
  const [r, d] = li.children, [w, n, o, t] = r.children;
  li.dataset.state = s.state;
  put(w, s.tool); put(n, s.name); put(o, s.note || ""); put(t, s.time || "");
  const words = (s.detail || []).filter(Boolean);
  d.hidden = !words.length;
  if (d.dataset.words !== words.join("\n")) { d.dataset.words = words.join("\n"); d.replaceChildren(...words.map((x) => el("span", null, x))); }
  return li;
}
function drawRun() {
  const run = sheet.steps;
  $("run").hidden = !run;
  if (!run) return;
  const open = run.tally ? !!runOpen[sheet.key] : true;  // a run still going shows its steps; a finished one folds them into one line
  $("tally").hidden = !run.tally;
  if (run.tally) { put($("tally").firstChild, run.tally); put($("tally").lastChild, open ? "Hide steps" : "Show steps"); $("tally").setAttribute("aria-expanded", String(open)); }
  $("run").classList.toggle("open", open && !!run.tally);
  $("run").classList.toggle("shut", !open);  // folded, the rows stay in place under the fold, so opening and closing can glide
  $("steps").inert = !open;
  fill($("steps"), run.rows, stepItem);
}
$("tally").onclick = () => { runOpen[sheet.key] = !runOpen[sheet.key]; drawRun(); };

// What asking will do, shown before anything is asked.
function planSteps() {
  return { rows: [
    step("Savant", `Read all ${num(market.reviews)} reviews in one prompt`, "waiting", `${num(market.tokens)} tokens`),
    step("Savant", "Write the answer as findings, each with quotes and a test", "waiting"),
    step("Code", "Check every quote, word for word, in the review it cites", "waiting"),
    step("Snap", "Read every review against each finding's test, twice", "waiting"),
    step("Savant", "Rewrite the answer to agree with the counts", "waiting"),
  ] };
}

// A stored answer's steps, from what was kept with it.
function storedSteps(a) {
  const c = a.checks, u = a.usage || {}, cached = (u.prompt_tokens_details || {}).cached_tokens || 0, think = (u.completion_tokens_details || {}).reasoning_tokens;
  const quotes = a.points.reduce((n, p) => n + p.evidence.length, 0), removed = a.removed_points || [], first = a.first_token_seconds;
  const rows = [
    step("Savant", "Read every review in one prompt", "done", `${num(u.prompt_tokens)} tokens`, secs(first ?? a.seconds),
      [[cached ? `${num(cached)} tokens came from the cache` : "Nothing came from the cache", think && `${num(think)} tokens of thinking before the first word`, money(a.cost_usd)].filter(Boolean).join(" · ")]),
    step("Savant", "Write the answer", "done", `${num(a.points.length + removed.length)} findings`, first != null ? secs(a.seconds - first) : ""),
    step("Code", "Check every quote against the review it cites", "done", `${num(c.exact_quotes)} word for word`, "",
      [[c.moved && `${num(c.moved)} found in another review and pointed there`, c.dropped && `${num(c.dropped)} found nowhere and removed`].filter(Boolean).join(" · ")]),
    c.snap_tokens && step("Snap", "Count every review against each finding, twice", "done", `${num(c.support_counted)} counted`, secs((c.snap_seconds || 0) + (c.second_look_seconds || 0)),
      [`${num(market.reviews)} reviews read against each finding's test; each one that passed was read again on its own · ${money((c.snap_cost_usd || 0) + (c.second_look_cost_usd || 0))}`,
        ...a.points.map((p) => p.test && `${named(p.title)}: ${clip(named(p.test), 180)}`)]),
    c.revised && step("Savant", "Rewrite the answer to agree with the counts", "done", removed.length ? `${removed.length} removed` : "", secs(c.revise_seconds),
      [removed.length && `Fewer than three reviews behind: ${removed.map((p) => `“${p.title}” (${p.reviews})`).join(", ")}`]),
    c.translated && step("Savant", "Put the quotes that are not in English into English", "done", `${num(c.translated)} ${c.translated === 1 ? "quote" : "quotes"}`, secs(c.translate_seconds)),
  ].filter(Boolean);
  return { rows, tally: `${num(u.prompt_tokens)} tokens read · ${num(quotes)} quotes checked · ${c.snap_tokens ? `${num(market.reviews)} reviews counted twice · ` : ""}${took(time(a))} · ${money(cost(a))}` };
}

// The steps of a question still being answered. The server says how many seconds after the question each stage began.
function liveSteps(q, d, passes, mine) {
  const order = ["reading", "writing", "counting", "correcting"], stage = d ? d.stage : "reading", now = (d ? d.now : state.now) - q.started;
  const reached = (s) => order.indexOf(stage) >= order.indexOf(s), at = (d && d.at) || {};
  const lasted = (from, to) => (at[to] != null ? secs(at[to] - (at[from] || 0)) : clock(Math.max(0, now - (at[from] || 0))));
  const full = d ? d.draft.points.filter((p) => p.title) : [], first = mine.first;
  const quotes = full.flatMap((p) => p.evidence || []), passed = passes.reduce((n, l) => n + (l ? l.length : 0), 0);
  const going = (s, next) => (!reached(s) ? "waiting" : reached(next) ? "done" : "running");
  return { rows: [
    step("Savant", `Read all ${num(market.reviews)} reviews in one prompt`, going("reading", "writing"), `${num(market.tokens)} tokens`, lasted("reading", "writing"),
      [!reached("writing") && "Savant thinks before it writes and sends nothing until its first word."]),
    (first || !reached("counting")) && step("Savant", "First take, from a second, short request", first ? "done" : "running", first ? `${first.points.length} points, each with a checked quote` : "", first ? secs(first.seconds) : clock(now)),
    step("Savant", "Write the answer", going("writing", "counting"), full.length ? `${full.length} ${full.length === 1 ? "finding" : "findings"}` : "", reached("writing") ? lasted("writing", "counting") : ""),
    step("Code", "Check every quote against the review it cites", reached("counting") ? "done" : "waiting", reached("counting") ? `${quotes.filter((e) => e.exact).length} of ${quotes.length} word for word` : ""),
    step("Snap", "Count every review against each finding, twice", going("counting", "correcting"),
      stage === "counting" ? `${num(d.checked)} of ${num(d.of)} reviews` : reached("correcting") ? `${num(passed)} counted` : "", reached("counting") ? lasted("counting", "correcting") : "",
      [stage === "counting" && `${num(passed)} passed both looks so far`]),
    step("Savant", "Rewrite the answer to agree with the counts", reached("correcting") ? "running" : "waiting", "", reached("correcting") ? clock(Math.max(0, now - (at.correcting || 0))) : ""),
  ].filter(Boolean) };
}

// A market being built: the steps the server logged, then the ones still to come.
const BUILD = [["Savant", "Plan the search"], ["Nimble", "Find the businesses on Google Maps"], ["Nimble", "Collect their reviews"],
  ["Code", "Build the prompt"], ["Savant", "Ask the first questions"]];
function buildSteps(m) {
  const log = m.log || [];
  const rows = log.map((s, n) => step(s.tool, s.name, m.error && n === log.length - 1 ? "failed" : s.ended ? "done" : "running", "",
    s.ended ? secs(s.ended - s.started) : m.error ? "" : clock(m.now - s.started), [s.detail]));
  return { rows: m.error ? rows : rows.concat(BUILD.slice(log.length).map(([tool, name]) => step(tool, name, "waiting"))) };
}

function drawCities() {
  if (!sheet || !sheet.wall) return;
  const row = sheet.rows[picked], blocks = wall.blocks();
  $("cities").replaceChildren(...blocks.map((b) => {
    const s = el("span");
    s.style.left = `${b.x}px`;
    if (blocks.length > 1) { s.style.width = `${b.w}px`; s.append(el("b", null, b.city)); if (row && row.shares && row.shares[b.city]) s.append(row.shares[b.city]); }
    else s.append((row && row.whole) || `${num(b.n)} reviews`);
    return s;
  }));
}
function drawWall(quick) {
  if (!sheet.wall) return;
  const row = sheet.rows[picked];
  wall.show({ lit: row ? row.lit : [], quoted: row ? row.quotes.map((q) => q.e.review_id) : [], checked: sheet.checked, reading: sheet.reading }, quick);
  drawCities();
}
function drawOpen() {
  const entering = $("findings").children.length > 0;
  fill($("findings"), sheet.rows, (li, row, n) => rowItem(li, row, n, entering));
  fill($("quotes"), sheet.rows[picked] ? sheet.rows[picked].quotes : [], quoteItem);
}

function pick(n) {
  if (n === picked) return;
  picked = n;
  drawOpen(); drawWall(false);
  again($("quotes"), "turn");
}

// Show a sheet. A new key swaps the whole pane; the same key changes only what differs, so an answer can grow while it is watched.
function draw(next) {
  const fresh = !sheet || sheet.key !== next.key;
  if (fresh) picked = 0;
  else {  // keep the same finding open when the order changes
    const open = sheet.rows[picked], same = open ? next.rows.findIndex((r) => r.id === open.id) : -1;
    picked = same >= 0 ? same : Math.max(0, Math.min(picked, next.rows.length - 1));
  }
  sheet = next;
  if (fresh) $("findings").replaceChildren();
  put($("title"), next.title);
  line($("sub"), next.sub);
  $("run").classList.toggle("still", fresh);  // another sheet's steps are simply there, open or folded; only a change on the same sheet glides
  drawRun();
  if (fresh) { void $("fold").offsetHeight; $("run").classList.remove("still"); }
  line($("headline"), next.headline);
  fill($("lead"), next.lead || [], quoteItem); $("lead").hidden = !(next.lead || []).length;
  $("wall").hidden = !next.wall;
  $("read").hidden = !next.rows.length;
  line($("waiting"), next.rows.length ? null : next.empty);
  $("act").hidden = !next.act; if (next.act) { put($("act"), next.act[0]); $("act").onclick = next.act[1]; }
  drawOpen(); drawWall(!fresh);
  if (fresh) { again($("answer"), "swap"); $("scroll").scrollTop = 0; }
}

function drawMain() {
  if (market.building) return drawBuilding();
  if (!state) return;
  return view === "businesses" ? drawBusiness() : drawAnswer();
}

function drawBuilding() {
  draw({ key: `build:${market.slug}`, title: market.city, rows: [], steps: buildSteps(market),
    empty: market.error ? `This market could not be built: ${market.error}` : null,
    act: market.error && ["Remove it", async () => { await post("/api/market", { dismiss: market.slug }); market = null; loadMarkets(); }] });
}

// What a count says about a point, and each city's share of its own reviews.
function counted(p) {
  if (!p.counted) return { count: "", whole: "", notes: p.lit ? [] : ["Not counted yet."] };
  const c = p.counted, per = (facts[market.slug] || {}).reviews_by_city || {}, cities = Object.keys(per);
  const whole = p.business ? `${num(c.reviews)} of its ${num(c.of)} reviews say this · ${share(c.reviews, c.of)}`
    : p.city ? `${num(c.reviews)} of ${num(c.of)} reviews in ${p.city} say this · ${share(c.reviews, c.of)}`
    : `${num(c.reviews)} of ${num(market.reviews)} reviews say this · ${share(c.reviews, market.reviews)}`;
  const shares = p.business ? {} : p.city ? { [p.city]: share(c.reviews, c.of) } : Object.fromEntries(cities.map((city) => [city, share(c.by_city[city] || 0, per[city])]));
  const t = p.trend;
  return { count: `${num(c.reviews)} ${c.reviews === 1 ? "review" : "reviews"}`, whole, shares, notes: [cities.length > 1 || p.business ? whole : null,
    t && t.clear ? `${t.z > 0 ? "Said more lately" : "Said less lately"}: ${share(t.newer[0], t.newer[1])} of each business's newest reviews, ${share(t.older[0], t.older[1])} of the ones before.` : null] };
}
const quotesOf = (evidence, have, own) => evidence.filter((e) => e.quote).map((e) => ({ e, r: have[e.review_id], text: bare(e.quote), own }));

function answerSheet(a, have) {
  return { key: `${market.slug}:${a.id}`, stored: JSON.stringify(a.checks), title: a.question, headline: named(a.headline), wall: true, steps: storedSteps(a),
    empty: "Savant found nothing in these reviews that answers this.",
    rows: a.points.map((p) => ({ id: p.test || p.title, title: named(p.title), detail: named(p.detail), lit: p.lit || [], quotes: quotesOf(p.evidence, have), ...counted(p) })) };
}

// A question still being answered. First Savant's short first take, then the full answer as it is written, then the reviews
// that pass each finding's test as Snap gets to them.
function liveSheet(q, d, mine, have) {
  const stage = d ? d.stage : "reading", passes = mine.passes;
  const full = d ? d.draft.points.filter((p) => p.title) : [], first = !full.length && d && d.first;
  const counting = stage === "counting" || stage === "correcting";
  const headline = first ? first.headline : d && d.draft.headline;
  return { key: `${market.slug}:${q.id}`, title: q.question, steps: liveSteps(q, d, passes, mine), headline: headline ? named(headline) : null, wall: true, reading: stage === "reading",
    checked: stage === "counting" ? d.checked / Math.max(1, d.of) : 1,
    rows: (first ? first.points : full).map((p, n) => ({ id: p.test || p.title, title: named(p.title), detail: named(p.detail || ""), group: first && !n ? "First take, while the full answer is read" : null,
      count: counting ? `${num((passes[n] || []).length)} reviews` : "", lit: first ? [] : passes[n] || [], quotes: quotesOf(p.evidence || [], have) })) };
}

async function watch(q) {
  const slug = market.slug, key = `${slug}:${q.id}`;
  if (!live || live.key !== key) live = { key, since: 0, passes: [], data: null, busy: false, first: null };
  const mine = live;
  if (q.error) return draw({ key, title: q.question, rows: [], wall: true, empty: `Savant could not finish this one: ${q.error}` });
  if (mine.busy) return;
  mine.busy = true;
  try {
    const d = await get(api("live", `&id=${encodeURIComponent(q.id)}&since=${mine.since}`));
    mine.since = d.next; mine.data = d;
    if (d.first) mine.first = d.first;
    for (const [n, id] of d.passes) (mine.passes[n] ||= []).push(id);
  } catch { /* the answer has just been stored, or the server cannot say how far it is: the last thing shown stands */ }
  const shown = mine.data ? [...mine.data.draft.points, ...((mine.data.first || {}).points || [])] : [];
  const have = await known(shown.flatMap((p) => (p.evidence || []).map((e) => e.review_id))).catch(() => ({}));
  mine.busy = false;
  if (mine !== live || chosen !== q.id || view !== "questions" || slug !== market.slug) return;
  draw(liveSheet(q, mine.data, mine, have));
}

async function drawAnswer() {
  const slug = market.slug, id = chosen;
  const waiting = state.asking.find((a) => a.id === id);
  if (waiting) return watch(waiting);
  if (!id) return draw({ key: `new:${slug}`, title: "New question", rows: [], wall: true, steps: planSteps() });
  const row = state.answers.find((a) => a.id === id);
  if (sheet && sheet.key === `${slug}:${id}` && sheet.stored === JSON.stringify(row.checks)) return;
  const a = await get(api("answer", `&id=${encodeURIComponent(id)}`));
  const have = await known(a.points.flatMap((p) => p.evidence.map((e) => e.review_id)));
  if (id !== chosen || slug !== market.slug || view !== "questions") return; // the user moved on while this loaded
  live = null;
  draw(answerSheet(a, have));
}

// Where one business stands against the others, in the words of the findings it stands out on.
const GROUPS = [
  ["Praised for more than similar businesses", (r) => r.more && r.tone === "praise"],
  ["Complained about more than similar businesses", (r) => r.more && r.tone === "complaint"],
  ["Mentioned more than at similar businesses", (r) => r.more && r.tone === "mixed"],
  ["Said less here than at similar businesses", (r) => !r.more],
];
async function drawBusiness() {
  const slug = market.slug;
  if (!business) return draw({ key: `nobiz:${slug}`, title: market.city, rows: [], empty: "Pick a business to see where it stands against the others." });
  const key = `biz:${slug}:${business}:${state.answers.length}`;
  if (sheet && sheet.key === key) return;
  const cid = business;
  const b = await get(api("business", `&cid=${cid}`));
  const cited = b.brief ? b.brief.evidence : [];
  const have = await known([...b.rows.flatMap((r) => r.reviews), ...cited.map((e) => e.review_id), ...b.moves.map((m) => m.review_id)]);
  if (cid !== business || slug !== market.slug || view !== "businesses") return;
  const rows = [];
  for (const [group, mine] of GROUPS) {
    b.rows.filter(mine).forEach((r, n) => rows.push({ id: r.title, group: n ? null : group, title: r.title, count: `${num(r.said)} of ${num(b.read)}`, lit: r.reviews,
      detail: `${num(r.said)} of its ${num(b.read)} reviews say this. ${r.expected < 1 ? "Fewer than 1" : `About ${num(Math.round(r.expected))}`} would be expected from a business with its ratings.`,
      notes: [`From the question: ${r.question}`], quotes: r.reviews.slice(0, 8).map((i) => ({ e: { review_id: i }, r: have[i], text: have[i] ? clip(have[i].text, 220) : i, own: true })) }));
  }
  // Customers who say which other business they came from or went to: Snap finds the reviews, Savant works out who the other business is.
  const ways = [["Came here from another business", b.moves.filter((m) => m.to === cid), "from", "Came from"], ["Left for another business", b.moves.filter((m) => m.from === cid), "to", "Went to"]];
  ways.filter(([, moves]) => moves.length).forEach(([title, moves, other, verb], n) => rows.push({ id: title, group: n ? null : "Customers who moved", title, count: num(moves.length),
    lit: moves.map((m) => m.review_id), detail: [...new Set(moves.map((m) => named(m[other])))].join(" · "),
    quotes: moves.map((m) => ({ e: m, r: have[m.review_id], text: bare(m.quote), own: true, lead: `${verb} ${named(m[other])} · ${m.why}` })) }));
  draw({ key, title: b.name, rows,
    sub: [several() ? b.city : b.area, b.rating && `${b.rating}★ from ${num(b.reviews_total)} reviews`, `${num(b.read)} read here`].filter(Boolean).join(" · "),
    headline: b.brief ? b.brief.brief : null, lead: quotesOf(cited, have, true),
    empty: "Nothing sets this business apart from the others on the findings compared so far." });
}

// ---- windows over the page ----

async function openReview(e, r) {
  $("review-title").textContent = r.clinic;
  $("review-meta").textContent = [several() && r.city, stars(r), r.when].filter(Boolean).join(" · ");
  const body = $("review-text"), english = $("review-english");
  body.replaceChildren();
  english.dataset.id = e.review_id;
  line(english, e.english ? `The quote in English, by Savant: “${e.english}”` : null);
  if (e.span) {
    const mark = el("mark", null, r.text.slice(e.span[0], e.span[1]));
    body.append(r.text.slice(0, e.span[0]), mark, r.text.slice(e.span[1]));
    $("review").showModal();
    mark.scrollIntoView({ block: "center" });
  } else {
    body.textContent = r.text;
    $("review").showModal();
  }
  if (e.english || r.kind === "site") return;
  try {  // a review in another language: Savant puts all of it into English
    const got = await get(api("english", `&id=${encodeURIComponent(e.review_id)}`));
    if (got.english && english.dataset.id === e.review_id && $("review").open) line(english, `In English, by Savant: ${got.english}`);
  } catch { /* the original stands on its own */ }
}

for (const id of ["review", "new"]) {
  $(`${id}-close`).onclick = () => $(id).close();
  $(id).addEventListener("click", (ev) => { if (ev.target === $(id)) $(id).close(); });
}

// ---- moving around ----

function choose(id) { chosen = id; follow = null; drawSide(); drawMain(); if (!id) $("question").focus(); }

async function loadBusinesses() {
  const slug = market.slug, answers = state.answers.length;
  if ((listed[slug] || {}).answers === answers) return;
  const got = await get(api("businesses"));
  listed[slug] = { ...got, answers };
  if (slug === market.slug && view === "businesses") drawSide();
}

async function show(next) {
  view = next;
  drawSide();
  if (view === "businesses" && state && !market.building) await loadBusinesses();
  drawMain();
}
for (const b of $("views").children) b.onclick = () => show(b.dataset.view);
$("filter").addEventListener("input", drawSide);

async function pickMarket(slug) {
  market = markets.find((m) => m.slug === slug) || markets[0];
  history.replaceState(null, "", `#${market.slug}`);
  state = null; chosen = null; follow = null; business = null; live = null;
  $("filter").value = "";
  drawMarkets(); drawSide();
  if (market.building) return drawMain();
  const mine = market.slug;
  if (!facts[mine]) facts[mine] = await get(api("facts"));
  walls[mine] ||= await get(api("wall"));
  if (mine !== market.slug) return; // switched again while this loaded
  sheet = null;
  wall.set(walls[mine].cities);
  await refresh();
  if (!chosen && view === "questions" && document.activeElement === document.body) $("question").focus();
}
$("market").onchange = () => pickMarket($("market").value);
// a link to another market opened in this tab, or the address edited by hand
addEventListener("hashchange", () => {
  const slug = location.hash.slice(1);
  if (market && slug !== market.slug && markets.some((m) => m.slug === slug)) pickMarket(slug);
});

async function refresh() {
  if (!market) return;
  if (market.building) return loadMarkets();
  const slug = market.slug;
  if (!walls[slug]) return; // still being opened
  let next;
  try { next = await get(api("state")); } catch { return; }
  if (slug !== market.slug) return; // switched market while this loaded
  state = next;
  if (follow && state.answers.some((a) => a.id === follow)) { chosen = follow; follow = null; }
  const have = (id) => state.answers.some((a) => a.id === id) || state.asking.some((a) => a.id === id);
  if (chosen && !have(chosen)) chosen = null;  // gone: back to a new question
  if (view === "businesses") await loadBusinesses(); else drawSide();
  drawMain();
}

async function loadMarkets() {
  let got;
  try { got = await get("/api/markets"); } catch { return; }
  markets = got.markets.map((m) => ({ ...m, now: got.now }));
  canAdd = got.can_add;
  if (!markets.length) return;
  if (!market) {
    const wanted = location.hash.slice(1);
    const biggest = markets.filter((m) => m.answers).sort((a, b) => b.tokens - a.tokens)[0];
    return pickMarket((markets.find((m) => m.slug === wanted) || biggest || markets[0]).slug);
  }
  const was = market;
  market = markets.find((m) => m.slug === was.slug);
  if (!market || (was.building && !market.building)) return pickMarket((market || markets[0]).slug); // built, or removed
  drawMarkets();
  if (market.building) drawMain();
}

$("composer").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("question"), problem = $("problem");
  const question = input.value.trim();
  if (!question || !market || market.building) return;
  problem.hidden = true;
  try {
    const j = await post("/api/ask", { market: market.slug, question });
    input.value = ""; chosen = j.id; follow = j.id; view = "questions";
    refresh();
  } catch (e) { problem.textContent = e.message || "Could not send the question."; problem.hidden = false; }
});

$("add").onclick = () => { $("new-problem").hidden = true; $("new").showModal(); $("new-request").focus(); };
$("new-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const problem = $("new-problem");
  problem.hidden = true;
  try {
    const j = await post("/api/market", { request: $("new-request").value.trim() });
    $("new-request").value = "";
    $("new").close();
    await loadMarkets();
    pickMarket(j.slug);
  } catch (e) { problem.textContent = e.message || "Could not start building."; problem.hidden = false; }
});

loadMarkets();
setInterval(refresh, 2000);
// A question being answered is followed more closely than the rest of the page.
setInterval(() => { const q = state && view === "questions" && state.asking.find((a) => a.id === chosen); if (q && !q.error) watch(q); }, 700);
setInterval(loadMarkets, 15000);
