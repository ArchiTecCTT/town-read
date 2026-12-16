// Town Read demo page: pick a market, see the questions asked of it and the answers with their quotes, look up
// any business to see where it stands against the others, and open the full review behind any quote.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const num = (n) => Number(n).toLocaleString("en-US");
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const took = (s) => (s < 90 ? `${s} s` : `${Math.round(s / 60)} min`);
const money = (c) => (c < 0.995 ? `${Math.round(c * 100)}¢` : `$${c.toFixed(2)}`);
// An answer's whole cost and time: the read, the count and the correction.
const cost = (a) => a.cost_usd + (a.checks.snap_cost_usd || 0) + (a.checks.revise_cost_usd || 0);
const time = (a) => a.seconds + (a.checks.snap_seconds || 0) + (a.checks.revise_seconds || 0);

let markets = [];
let canAdd = false;
let market = null;       // the market on screen
let state = null;        // its questions: answered and still being read
let view = "questions";  // what the left column lists: questions or businesses
let chosen = null;       // id of the question on screen
let business = null;     // id of the business on screen
let shown = null;        // what the main pane currently shows, so polling doesn't redraw it
let follow = null;       // id of a question just asked: open its answer when it lands
const facts = {};        // market -> {names: business id -> name, reviews_by_city}
const reviews = {};      // market -> review id -> review
const listed = {};       // market -> {findings, list of businesses, answers: how many answers it was worked out from}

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

// How many reviews back a point. Counted answers give a real count, with each city's share of its own reviews.
function countLine(p) {
  if (!p.counted) return [p.reviews_count ? `about ${num(p.reviews_count)} reviews, by its own count` : "being counted"];
  const per = (facts[market.slug] || {}).reviews_by_city || {};
  const cities = Object.keys(per);
  if (p.business) return [`${num(p.counted.reviews)} of its ${num(p.counted.of)} reviews (${share(p.counted.reviews, p.counted.of)})`];
  if (p.city) return [`${num(p.counted.reviews)} of ${num(p.counted.of)} reviews in ${p.city} (${share(p.counted.reviews, p.counted.of)})`];
  if (cities.length < 2) return [`${num(p.counted.reviews)} of ${num(market.reviews)} reviews (${share(p.counted.reviews, market.reviews)})`];
  return [`${num(p.counted.reviews)} reviews`, ...cities.map((c) => `${c} ${share(p.counted.by_city[c] || 0, per[c])}`)];
}
// A line of facts that only ever wraps between two facts, never inside one.
function factLine(parts) {
  const line = el("p", "count");
  parts.forEach((part, n) => { if (n) line.append(" · "); line.append(el("span", "nb", part)); });
  return line;
}
// Whether a point is said more or less lately, shown only when the difference is clear.
function trendLine(t) {
  if (!t || !t.clear) return null;
  return `${t.z > 0 ? "Said more lately" : "Said less lately"}: ${share(t.newer[0], t.newer[1])} of each business's newest reviews, ${share(t.older[0], t.older[1])} of the ones before`;
}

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
  $("question").disabled = !!market.building;
}

function sideRow(current, title, meta, wrong, go) {
  const li = el("li"), b = el("button");
  b.type = "button";
  b.setAttribute("aria-current", String(current));
  b.append(el("span", "q", title), el("span", "m" + (wrong ? " wrong" : ""), meta));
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
      [several() && b.city, b.rating && `${b.rating}★ from ${num(b.reviews_total)} reviews`, b.stands_out && `stands out on ${b.stands_out}`, b.moves && `${b.moves} customer ${b.moves === 1 ? "move" : "moves"}`].filter(Boolean).join(" · "),
      false, () => { business = b.cid; drawSide(); drawMain(); })));
  }
  const rows = state.asking.map((a) => sideRow(a.id === chosen, a.question,
    a.error ? `Could not finish: ${a.error}` : `Reading ${num(market.reviews)} reviews · ${clock(state.now - a.started)}`, !!a.error, () => choose(a.id)));
  rows.push(...state.answers.map((a) => sideRow(a.id === chosen, a.question,
    `${took(time(a))} · ${money(cost(a))} · ${a.checks.exact_quotes + a.checks.moved} quotes checked`, false, () => choose(a.id))));
  list.replaceChildren(...rows);
}

function swap(nodes) {
  const box = $("answer");
  box.classList.remove("swap");
  box.replaceChildren(...nodes);
  void box.offsetWidth; // restart the entrance
  box.classList.add("swap");
  $("scroll").scrollTop = 0;
}

// One row of evidence: a quote or the start of a review, opening the full review.
function quoteRow(e, r, text, own) {
  const li = el("li"), b = el("button"), src = el("span", "s");
  b.type = "button";
  src.append(r ? [!own && r.clinic, !own && several() && r.city, stars(r), r.when].filter(Boolean).join(" · ") : e.review_id);
  b.append(el("span", "t", `“${text}”`));
  if (e.english) b.append(el("span", "en", `In English: “${e.english}”`));
  b.append(src);
  b.disabled = !r;
  b.onclick = () => openReview(e, r);
  li.append(b);
  return li;
}

async function known(ids) {
  const have = (reviews[market.slug] ||= {});
  const missing = [...new Set(ids)].filter((i) => !have[i]);
  if (missing.length) Object.assign(have, await get(api("reviews", `&ids=${missing.join(",")}`)));
  return have;
}

function drawMain() {
  if (market.building) return drawBuilding();
  if (!state) return;
  return view === "businesses" ? drawBusiness() : drawAnswer();
}

function drawBuilding() {
  const line = market.error ? `This market could not be built: ${market.error}` : `${market.building}. ${clock(Math.max(0, market.now - market.started))}`;
  if (shown === `build:${market.slug}`) { const w = document.querySelector(".waiting"); if (w) w.textContent = line; }
  else { shown = `build:${market.slug}`; swap([el("h1", null, market.city), el("p", "waiting", line)]); }
  if (market.error && !document.querySelector(".answer .plain")) {
    const b = el("button", "plain", "Remove it");
    b.type = "button";
    b.onclick = async () => { await post("/api/market", { dismiss: market.slug }); market = null; loadMarkets(); };
    $("answer").append(b);
  }
}

async function drawAnswer() {
  const slug = market.slug;
  const waiting = state.asking.find((a) => a.id === chosen);
  if (waiting) {
    const line = waiting.error ? `Savant could not finish this one: ${waiting.error}` : `Savant is reading all ${num(market.reviews)} reviews. ${clock(state.now - waiting.started)}`;
    if (shown === `wait:${slug}:${chosen}`) { const w = document.querySelector(".waiting"); if (w) w.textContent = line; return; }
    shown = `wait:${slug}:${chosen}`;
    return swap([el("h1", null, waiting.question), el("p", "waiting", line)]);
  }
  if (!chosen) {
    if (shown !== `none:${slug}`) { shown = `none:${slug}`; swap([el("p", "waiting", "No questions have been asked of this market yet.")]); }
    return;
  }
  if (shown === `${slug}:${chosen}`) return;
  const id = chosen;
  const a = await get(api("answer", `&id=${encodeURIComponent(id)}`));
  const have = await known(a.points.flatMap((p) => p.evidence.map((e) => e.review_id)));
  if (id !== chosen || slug !== market.slug || view !== "questions") return; // the user moved on while this loaded
  shown = `${slug}:${id}`;

  const meta = el("p", "meta");
  const c = a.checks;
  meta.append([`Read ${num(a.usage.prompt_tokens)} tokens in ${took(time(a))}`, money(cost(a)), `${c.exact_quotes + c.moved} quotes checked word for word`,
    c.moved && `${c.moved} re-pointed to the review that holds the words`, c.dropped && `${c.dropped} dropped as unverified`,
    c.snap_tokens && `every review counted against each point`].filter(Boolean).join(" · "));

  const points = el("div", "points");
  for (const p of a.points) {
    const art = el("article", "point"), left = el("div"), quotes = el("ul", "quotes");
    left.append(el("h2", null, named(p.title)), factLine(countLine(p)));
    const trend = trendLine(p.trend);
    if (trend) left.append(el("p", "count", trend));
    left.append(el("p", "detail", named(p.detail)));
    quotes.append(...p.evidence.map((e) => quoteRow(e, have[e.review_id], e.quote.replace(/^["“]|["”]$/g, ""))));
    art.append(left, quotes); points.append(art);
  }
  swap([el("h1", null, a.question), meta, el("p", "headline", named(a.headline)), points]);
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
  if (!business) {
    if (shown !== `nobiz:${slug}`) { shown = `nobiz:${slug}`; swap([el("p", "waiting", "Pick a business to see where it stands against the others.")]); }
    return;
  }
  const key = `biz:${slug}:${business}:${state.answers.length}`;
  if (shown === key) return;
  const cid = business;
  const b = await get(api("business", `&cid=${cid}`));
  const cited = b.brief ? b.brief.evidence : [];
  const have = await known([...b.rows.flatMap((r) => r.reviews), ...cited.map((e) => e.review_id), ...b.moves.map((m) => m.review_id)]);
  if (cid !== business || slug !== market.slug || view !== "businesses") return;
  shown = key;
  const meta = el("p", "meta", [several() ? b.city : b.area, b.rating && `Google rating ${b.rating} from ${num(b.reviews_total)} reviews`, `${num(b.read)} read here`,
    `compared with ${num(b.peers - 1)} other businesses${several() ? ` in ${b.city}` : ""} on ${num(b.findings)} findings`].filter(Boolean).join(" · "));
  const nodes = [el("h1", null, b.name), meta];
  if (b.brief) {
    nodes.push(el("p", "headline", b.brief.brief));
    const quotes = el("ul", "quotes lead");
    quotes.append(...cited.map((e) => quoteRow(e, have[e.review_id], e.quote.replace(/^["“]|["”]$/g, ""), true)));
    if (cited.length) nodes.push(quotes);
  }
  if (!b.rows.length && !b.moves.length) nodes.push(el("p", "waiting", "Nothing sets this business apart from the others on the findings compared so far."));
  for (const [title, mine] of GROUPS) {
    const rows = b.rows.filter(mine);
    if (!rows.length) continue;
    const points = el("div", "points");
    for (const r of rows) {
      const art = el("article", "point"), left = el("div"), quotes = el("ul", "quotes");
      left.append(el("h2", null, r.title), el("p", "count", `${num(r.said)} of its ${num(b.read)} reviews · ${r.expected < 1 ? "fewer than 1" : `about ${num(Math.round(r.expected))}`} expected from a business with its ratings`),
        el("p", "detail", `From the question: ${r.question}`));
      quotes.append(...r.reviews.map((i) => quoteRow({ review_id: i }, have[i], have[i] ? (have[i].text.length > 220 ? `${have[i].text.slice(0, 220).trimEnd()}…` : have[i].text) : i, true)));
      art.append(left, quotes); points.append(art);
    }
    nodes.push(el("h3", "group", title), points);
  }
  // Customers who say which other business they came from or went to: Snap finds the reviews, Savant works out who the other business is.
  const ways = [["Came here from another business", b.moves.filter((m) => m.to === cid), "from"], ["Left for another business", b.moves.filter((m) => m.from === cid), "to"]];
  if (b.moves.length) {
    const points = el("div", "points");
    for (const [title, moves, other] of ways) {
      if (!moves.length) continue;
      const art = el("article", "point"), left = el("div"), quotes = el("ul", "quotes");
      left.append(el("h2", null, title), el("p", "count", `${num(moves.length)} ${moves.length === 1 ? "review names" : "reviews name"} the other business`),
        el("p", "detail", [...new Set(moves.map((m) => named(m[other])))].join(" · ")));
      for (const m of moves) {
        const row = quoteRow(m, have[m.review_id], m.quote.replace(/^["“]|["”]$/g, ""), true);
        row.querySelector(".s").prepend(`${other === "from" ? "Came from" : "Went to"} ${named(m[other])} · ${m.why} · `);
        quotes.append(row);
      }
      art.append(left, quotes); points.append(art);
    }
    nodes.push(el("h3", "group", "Customers who moved"), points);
  }
  swap(nodes);
}

function openReview(e, r) {
  $("review-title").textContent = r.clinic;
  $("review-meta").textContent = [several() && r.city, stars(r), r.when, e.review_id, e.cited_as && `cited as ${e.cited_as}`].filter(Boolean).join(" · ");
  const body = $("review-text");
  body.replaceChildren();
  $("review-english").textContent = e.english ? `The quote in English, by Savant: “${e.english}”` : "";
  $("review-english").hidden = !e.english;
  if (e.span) {
    const mark = el("mark", null, r.text.slice(e.span[0], e.span[1]));
    body.append(r.text.slice(0, e.span[0]), mark, r.text.slice(e.span[1]));
    $("review").showModal();
    mark.scrollIntoView({ block: "center" });
  } else {
    body.textContent = r.text;
    $("review").showModal();
  }
}
for (const id of ["review", "new"]) {
  $(`${id}-close`).onclick = () => $(id).close();
  $(id).addEventListener("click", (ev) => { if (ev.target === $(id)) $(id).close(); });
}

function choose(id) { chosen = id; follow = null; drawSide(); drawMain(); }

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

async function pick(slug) {
  market = markets.find((m) => m.slug === slug) || markets[0];
  history.replaceState(null, "", `#${market.slug}`);
  state = null; chosen = null; follow = null; business = null; shown = null;
  $("filter").value = "";
  drawMarkets(); drawSide();
  if (market.building) return drawMain();
  if (!facts[market.slug]) facts[market.slug] = await get(api("facts"));
  await refresh();
}
$("market").onchange = () => pick($("market").value);
// a link to another market opened in this tab, or the address edited by hand
addEventListener("hashchange", () => {
  const slug = location.hash.slice(1);
  if (market && slug !== market.slug && markets.some((m) => m.slug === slug)) pick(slug);
});

async function refresh() {
  if (!market) return;
  if (market.building) return loadMarkets();
  const slug = market.slug;
  let next;
  try { next = await get(api("state")); } catch { return; }
  if (slug !== market.slug) return; // switched market while this loaded
  state = next;
  if (follow && state.answers.some((a) => a.id === follow)) { chosen = follow; follow = null; }
  const have = (id) => state.answers.some((a) => a.id === id) || state.asking.some((a) => a.id === id);
  if (!chosen || !have(chosen)) chosen = (state.answers[0] || state.asking[0] || {}).id || null;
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
    return pick((markets.find((m) => m.slug === wanted) || biggest || markets[0]).slug);
  }
  const was = market;
  market = markets.find((m) => m.slug === was.slug);
  if (!market || (was.building && !market.building)) return pick((market || markets[0]).slug); // built, or removed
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
    input.value = ""; chosen = j.id; follow = j.id; shown = null; view = "questions";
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
    pick(j.slug);
  } catch (e) { problem.textContent = e.message || "Could not start building."; problem.hidden = false; }
});

loadMarkets();
setInterval(refresh, 2000);
setInterval(loadMarkets, 15000);
