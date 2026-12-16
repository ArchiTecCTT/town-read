// Town Read demo page: pick a market, see the questions asked of it, the chosen answer with its quotes,
// and the full review behind any quote.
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
let market = null;   // the market on screen
let state = null;    // its questions: answered and still being read
let chosen = null;   // id of the question on screen
let shown = null;    // what the answer pane currently shows, so polling doesn't redraw it
let follow = null;   // id of a question just asked: open its answer when it lands
const facts = {};    // market -> {names: business id -> name, reviews_by_city}
const reviews = {};  // market -> review id -> review

async function get(url) { const r = await fetch(url); if (!r.ok) throw new Error((await r.json()).error || r.statusText); return r.json(); }
const api = (path, extra = "") => `/api/${path}?market=${market.slug}${extra}`;
// The model sometimes refers to a business by its id (C012): show the name instead.
const named = (text) => text.replace(/\bC\d{3,4}\b/g, (id) => ((facts[market.slug] || {}).names || {})[id] || id);
const share = (n, of) => { const p = (100 * n) / of; return `${p >= 10 ? Math.round(p) : p.toFixed(1)}%`; };
// How many reviews back a point. Counted answers give a real count, with each city's share of its own reviews.
function countLine(p) {
  if (!p.counted) return p.support_checked ? `${num(p.support_checked.length)} reviews, each checked` : `about ${num(p.reviews_count)} reviews, by its own count`;
  const per = (facts[market.slug] || {}).reviews_by_city || {};
  const cities = Object.keys(per);
  if (cities.length < 2) return `${num(p.counted.reviews)} of ${num(market.reviews)} reviews (${share(p.counted.reviews, market.reviews)})`;
  return `${num(p.counted.reviews)} reviews · ` + cities.map((c) => `${c} ${share(p.counted.by_city[c] || 0, per[c])}`).join(" · ");
}
const several = () => Object.keys(market.cities || {}).length > 1;

function drawMarkets() {
  const box = $("markets");
  box.replaceChildren(...markets.map((m) => {
    const b = el("button", null, m.city);
    b.type = "button";
    b.setAttribute("aria-pressed", String(m.slug === market.slug));
    b.onclick = () => pick(m.slug);
    return b;
  }));
  $("facts").textContent = `${market.kind} · ${num(market.businesses)} businesses · ${num(market.reviews)} reviews · ${num(market.tokens)} tokens in one prompt`;
  $("question").placeholder = several() ? "Ask anything across these cities" : "Ask anything about this market";
}

function drawList() {
  const list = $("list");
  list.replaceChildren();
  const row = (id, question, meta, wrong) => {
    const li = el("li"), b = el("button");
    b.type = "button";
    b.setAttribute("aria-current", String(id === chosen));
    b.append(el("span", "q", question), el("span", "m" + (wrong ? " wrong" : ""), meta));
    b.onclick = () => choose(id);
    li.append(b); list.append(li);
  };
  for (const a of state.asking) {
    row(a.id, a.question, a.error ? `Could not finish: ${a.error}` : `Reading ${num(market.reviews)} reviews · ${clock(state.now - a.started)}`, !!a.error);
  }
  for (const a of state.answers) row(a.id, a.question, `${took(time(a))} · ${money(cost(a))} · ${a.checks.exact_quotes + a.checks.moved} quotes checked`);
}

function swap(nodes) {
  const box = $("answer");
  box.classList.remove("swap");
  box.replaceChildren(...nodes);
  void box.offsetWidth; // restart the entrance
  box.classList.add("swap");
  $("scroll").scrollTop = 0;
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
  const known = (reviews[slug] ||= {});
  const ids = [...new Set(a.points.flatMap((p) => p.evidence.map((e) => e.review_id)))].filter((i) => !known[i]);
  if (ids.length) Object.assign(known, await get(api("reviews", `&ids=${ids.join(",")}`)));
  if (id !== chosen || slug !== market.slug) return; // the user moved on while this loaded
  shown = `${slug}:${id}`;

  const meta = el("p", "meta");
  const c = a.checks;
  meta.append([`Read ${num(a.usage.prompt_tokens)} tokens in ${took(time(a))}`, money(cost(a)), `${c.exact_quotes + c.moved} quotes checked word for word`,
    c.moved && `${c.moved} re-pointed to the review that holds the words`, c.dropped && `${c.dropped} dropped as unverified`,
    c.snap_tokens && `every review counted against each point`].filter(Boolean).join(" · "));

  const points = el("div", "points");
  for (const p of a.points) {
    const art = el("article", "point"), left = el("div"), quotes = el("ul", "quotes");
    left.append(el("h2", null, named(p.title)), el("p", "count", countLine(p)), el("p", "detail", named(p.detail)));
    for (const e of p.evidence) {
      const r = known[e.review_id];
      const li = el("li"), b = el("button"), src = el("span", "s");
      b.type = "button";
      src.append(r ? [r.clinic, several() && r.city, `${Math.round(r.rating)}★`, r.when].filter(Boolean).join(" · ") : e.review_id);
      b.append(el("span", "t", `“${e.quote.replace(/^["“]|["”]$/g, "")}”`), src);
      b.disabled = !r;
      b.onclick = () => openReview(e, r);
      li.append(b); quotes.append(li);
    }
    art.append(left, quotes); points.append(art);
  }
  swap([el("h1", null, a.question), meta, el("p", "headline", named(a.headline)), points]);
}

function openReview(e, r) {
  $("review-title").textContent = r.clinic;
  $("review-meta").textContent = [several() && r.city, `${Math.round(r.rating)}★`, r.when, e.review_id, e.cited_as && `cited as ${e.cited_as}`].filter(Boolean).join(" · ");
  const body = $("review-text");
  body.replaceChildren();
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
$("review-close").onclick = () => $("review").close();
$("review").addEventListener("click", (ev) => { if (ev.target === $("review")) $("review").close(); });

function choose(id) { chosen = id; follow = null; drawList(); drawAnswer(); }

async function pick(slug) {
  market = markets.find((m) => m.slug === slug) || markets[0];
  history.replaceState(null, "", `#${market.slug}`);
  state = null; chosen = null; follow = null;
  drawMarkets();
  if (!facts[market.slug]) facts[market.slug] = await get(api("facts"));
  await refresh();
}

async function refresh() {
  if (!market) return;
  const slug = market.slug;
  let next;
  try { next = await get(api("state")); } catch { return; }
  if (slug !== market.slug) return; // switched market while this loaded
  state = next;
  if (follow && state.answers.some((a) => a.id === follow)) { chosen = follow; follow = null; }
  const known = (id) => state.answers.some((a) => a.id === id) || state.asking.some((a) => a.id === id);
  if (!chosen || !known(chosen)) chosen = (state.answers[0] || state.asking[0] || {}).id || null;
  drawList();
  drawAnswer();
}

async function loadMarkets() {
  try { markets = await get("/api/markets"); } catch { return; }
  if (!markets.length) return;
  if (!market) {
    const wanted = location.hash.slice(1);
    return pick((markets.find((m) => m.slug === wanted) || markets.find((m) => m.answers) || markets[0]).slug);
  }
  market = markets.find((m) => m.slug === market.slug) || market;
  drawMarkets();
}

$("composer").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("question"), problem = $("problem");
  const question = input.value.trim();
  if (!question || !market) return;
  problem.hidden = true;
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ market: market.slug, question }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error);
    input.value = ""; chosen = j.id; follow = j.id; shown = null;
    refresh();
  } catch (e) { problem.textContent = e.message || "Could not send the question."; problem.hidden = false; }
});

loadMarkets();
setInterval(refresh, 2000);
setInterval(loadMarkets, 15000);
