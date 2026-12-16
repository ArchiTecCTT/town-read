// Town Read demo page: a list of questions, the chosen answer with its quotes, and the full review behind any quote.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
const num = (n) => Number(n).toLocaleString("en-US");
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const took = (s) => (s < 90 ? `${s} s` : `${Math.round(s / 60)} min`);
const money = (c) => (c < 0.995 ? `${Math.round(c * 100)}¢` : `$${c.toFixed(2)}`);

let state = null;
let chosen = null;   // id of the question on screen
let shown = null;    // what the answer pane currently shows, so polling doesn't redraw it
let follow = null;   // id of a question just asked: open its answer when it lands
const reviews = {};
// The model sometimes refers to a business by its id (C012): show the name instead.
const named = (text) => text.replace(/\bC\d{3}\b/g, (id) => (state.names && state.names[id]) || id);

async function get(url) { const r = await fetch(url); if (!r.ok) throw new Error((await r.json()).error || r.statusText); return r.json(); }

function quoteLine(checks) {
  const c = checks || {};
  return { text: `${c.exact_quotes} of ${c.evidence} quotes found word for word`, wrong: c.exact_quotes !== c.evidence };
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
    row(a.id, a.question, a.error ? `Could not finish: ${a.error}` : `Reading ${num(state.reviews)} reviews · ${clock(state.now - a.started)}`, !!a.error);
  }
  for (const a of state.answers) row(a.id, a.question, `${took(a.seconds)} · ${money(a.cost_usd)} · ${a.checks.exact_quotes}/${a.checks.evidence} quotes`);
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
  const waiting = state.asking.find((a) => a.id === chosen);
  if (waiting) {
    const line = waiting.error ? `Savant could not finish this one: ${waiting.error}` : `Savant is reading all ${num(state.reviews)} reviews. ${clock(state.now - waiting.started)}`;
    if (shown === "wait:" + chosen) { const w = document.querySelector(".waiting"); if (w) w.textContent = line; return; }
    shown = "wait:" + chosen;
    return swap([el("h1", null, waiting.question), el("p", "waiting", line)]);
  }
  if (shown === chosen || !chosen) return;
  const id = chosen;
  const a = await get(`/api/answer?id=${encodeURIComponent(id)}`);
  const ids = [...new Set(a.points.flatMap((p) => p.evidence.map((e) => e.review_id)))].filter((i) => !reviews[i]);
  if (ids.length) Object.assign(reviews, await get(`/api/reviews?ids=${ids.join(",")}`));
  if (id !== chosen) return; // the user moved on while this loaded
  shown = id;

  const meta = el("p", "meta");
  const q = quoteLine(a.checks);
  meta.append(`Read ${num(a.usage.prompt_tokens)} tokens in ${took(a.seconds)} · ${money(a.cost_usd)} · `, el("span", q.wrong ? "wrong" : null, q.text));

  const points = el("div", "points");
  for (const p of a.points) {
    const art = el("article", "point"), left = el("div"), quotes = el("ul", "quotes");
    left.append(el("h2", null, named(p.title)), el("p", "count", `about ${num(p.reviews_count)} reviews, by its own count`), el("p", "detail", named(p.detail)));
    for (const e of p.evidence) {
      const r = reviews[e.review_id];
      const li = el("li"), b = el("button"), src = el("span", "s");
      b.type = "button";
      src.append(r ? `${r.clinic} · ${Math.round(r.rating)}★ · ${r.when}` : e.review_id);
      if (!e.exists) src.append(" · ", el("span", "wrong", "This review does not exist"));
      else if (!e.exact) src.append(" · ", el("span", "wrong", "Not word for word in this review"));
      b.append(el("span", "t", `“${e.quote.replace(/^["“]|["”]$/g, "")}”`), src);
      b.disabled = !r;
      b.onclick = () => openReview(e);
      li.append(b); quotes.append(li);
    }
    art.append(left, quotes); points.append(art);
  }
  swap([el("h1", null, a.question), meta, el("p", "headline", named(a.headline)), points]);
}

function openReview(e) {
  const r = reviews[e.review_id];
  $("review-title").textContent = r.clinic;
  $("review-meta").textContent = `${Math.round(r.rating)}★ · ${r.when} · ${e.review_id}`;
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

async function refresh() {
  try { state = await get("/api/state"); } catch { return; }
  $("facts").textContent = `${state.kind} · ${state.city} · ${num(state.businesses)} businesses · ${num(state.reviews)} reviews` + (state.tokens ? ` · ${num(state.tokens)} tokens in one prompt` : "");
  if (follow && state.answers.some((a) => a.id === follow)) { chosen = follow; follow = null; }
  const known = (id) => state.answers.some((a) => a.id === id) || state.asking.some((a) => a.id === id);
  if (!chosen || !known(chosen)) chosen = (state.answers[0] || state.asking[0] || {}).id || null;
  drawList();
  drawAnswer();
}

$("composer").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = $("question"), problem = $("problem");
  const question = input.value.trim();
  if (!question) return;
  problem.hidden = true;
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error);
    input.value = ""; chosen = j.id; follow = j.id; shown = null;
    refresh();
  } catch (e) { problem.textContent = e.message || "Could not send the question."; problem.hidden = false; }
});

refresh();
setInterval(refresh, 1000 * 2);
