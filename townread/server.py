"""The demo's small web server: serves the page, stored answers and reviews, and runs new questions in the background.

  python -m townread.server [--port 4340] [--effort low]
"""
import argparse, collections, itertools, json, mimetypes, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import DATA, ROOT, market_dir
from .ask import answer_id, ask, key_numbers
from .standing import standing, trend
from .verify import quote_span

WEB = ROOT / "web"
ASKING: dict[tuple, dict] = {}  # questions still being read: (market, id) -> {question, started, chars, error}
LOCK = threading.Lock()
EFFORT = "low"
KEYS = itertools.cycle(key_numbers() or [None])  # spread questions over the keys, so two big reads don't share one limit
_index: dict[str, tuple] = {}
_standing: dict[str, tuple] = {}
BUILDING: dict[str, dict] = {}  # markets being scraped and built: slug -> {request, step, started, error}
NEW_MARKETS = False  # building a market spends scraping credit, so it is off unless the server is started with --new-markets
ANONYMOUS = False    # for a public copy: businesses are shown as "Business 014", never by name
_names: dict[str, tuple] = {}


DOCTOR = re.compile(r"\b((?i:dr|dra|drh|doc|dok|doctor|dokter|doktor)\.?)[ \t]+[A-Z][\w'’-]+(?:[ \t]+[A-Z][\w'’-]+)?")


def cleaner(names: dict[str, str], keep: frozenset = frozenset()):
    """A function that takes business and doctor names out of a text. `names` is id -> business name.
    A distinctive full name (three words or more) is replaced however it is cased, and a short one only as it is written, so that
    a clinic called "The Vet" does not turn every "the vet" in a review into a label. Reviewers rarely write the full name, so each
    capitalised word of a name that few other names share ("Tamberly", "Quillby") goes too, wherever it is written with its capital.
    `keep` holds lower-case words that must stay, such as the names of the cities."""
    label = {n: f"Business {cid[1:]}" for cid, n in names.items() if n.strip()}
    loose = {n.lower(): v for n, v in label.items() if len(n.split()) >= 3}
    tight = {n: v for n, v in label.items() if n.lower() not in loose}
    words = lambda n: re.findall(r"[^\W\d_]{4,}|\b[A-Z]{3}\b", re.split(r"\s[-–|@]|\(", n)[0])  # the name proper, before a branch or a tagline
    shared = collections.Counter(w.lower() for n in label for w in set(words(n)))
    common = {w for w, k in shared.items() if k >= max(3, 0.08 * len(label))} | set(keep) | {"business"}
    own = {w for n in label for w in words(n) if w[0].isupper() and w.lower() not in common}
    joined = lambda group: "|".join(re.escape(w) for w in sorted(group, key=len, reverse=True)) or r"(?!)"
    any_case, as_written = re.compile(joined(loose), re.I), re.compile(rf"(?<!\w)(?:{joined(tight)})(?!\w)")
    part, run = re.compile(rf"(?<!\w)(?:{joined(own)})(?!\w)"), re.compile(r"\[business\](?:[ \t]+\[business\])+")

    def clean(text: str) -> str:
        text = any_case.sub(lambda m: loose[m[0].lower()], text)
        text = as_written.sub(lambda m: tight[m[0]], text)
        text = run.sub("[business]", part.sub("[business]", text))
        return DOCTOR.sub(lambda m: m[1] + " [name]", text)
    return clean


def ordinary_words(text: str) -> set[str]:
    """Words reviewers write in lower case often, and far more often than with a capital: "emergency", "care", "family". A business
    name may hold one, but taking it out of every sentence would hide nothing and garble the text."""
    low = collections.Counter(re.findall(r"(?<!\w)[a-z]{4,}(?!\w)", text))
    capital = collections.Counter(w.lower() for w in re.findall(r"(?<!\w)[A-Z][a-z]{3,}(?!\w)", text))
    return {w for w, k in low.items() if k >= 20 and k >= 3 * capital[w]}


def nameless(market):
    """The cleaner for one market, rebuilt when its business list changes."""
    stamp = (market_dir(market) / "businesses.json").stat().st_mtime
    if _names.get(market, (None,))[0] != stamp:
        places = " ".join(f"{b['city']} {b.get('area') or ''}" for b in businesses_of(market).values())
        keep = set(re.findall(r"[^\W\d_]+", places.lower())) | ordinary_words(" ".join(r["text"] for r in index_of(market).values()))
        _names[market] = (stamp, cleaner({cid: b["name"] for cid, b in businesses_of(market).items()}, frozenset(keep)))
    return _names[market][1]


def hide_names(value, clean):
    """The same payload with every string cleaned."""
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [hide_names(v, clean) for v in value]
    if isinstance(value, dict):
        return {k: hide_names(v, clean) for k, v in value.items()}
    return value


def index_of(market):
    """A market's reviews, read once and again only when the file changes."""
    p = market_dir(market) / "index.json"
    stamp = p.stat().st_mtime
    if _index.get(market, (None,))[0] != stamp:
        _index[market] = (stamp, json.loads(p.read_text()))
    return _index[market][1]


def businesses_of(market):
    return json.loads((market_dir(market) / "businesses.json").read_text())


def standing_of(market):
    """Where each business stands on every counted finding, worked out again only when the market's answers change."""
    files = sorted((market_dir(market) / "answers").glob("*.json"))
    stamp = tuple((f.name, f.stat().st_mtime) for f in files)
    if _standing.get(market, (None,))[0] != stamp:
        _standing[market] = (stamp, standing([json.loads(f.read_text()) for f in files], index_of(market)))
    return _standing[market][1]


def moves_of(market):
    """The customer moves found in a market, or none if it has not been read for them."""
    p = market_dir(market) / "moves.json"
    return json.loads(p.read_text())["moves"] if p.exists() else []


def business(market, cid):
    facts, index, st = businesses_of(market)[cid], index_of(market), standing_of(market)
    peers = sum(1 for b in businesses_of(market).values() if b["city"] == facts["city"])
    briefs = market_dir(market) / "briefs.json"
    brief = json.loads(briefs.read_text())["briefs"].get(cid) if briefs.exists() else None
    moves = [m for m in moves_of(market) if cid in (m["from"], m["to"])]
    return {"cid": cid, **{k: facts[k] for k in ("name", "city", "area", "rating", "reviews_total", "read")},
            "findings": st["findings"], "peers": peers, "rows": st["by_business"].get(cid, []), "brief": brief, "moves": moves}


def answers_of(market):
    out = []
    for p in (market_dir(market) / "answers").glob("*.json"):
        a = json.loads(p.read_text())
        out.append({k: a.get(k) for k in ("id", "question", "effort", "asked_at", "seconds", "cost_usd", "checks")} | {"tokens_read": (a.get("usage") or {}).get("prompt_tokens")})
    return sorted(out, key=lambda a: -a["asked_at"])


def markets():
    """Every market with its prompt built and at least one question answered or under way."""
    out = []
    for d in sorted((DATA / "markets").iterdir()):
        if all((d / f).exists() for f in ("corpus.txt", "index.json", "meta.json")):
            meta = json.loads((d / "meta.json").read_text())
            if ANONYMOUS and meta.get("sites"):
                continue  # a business's own website names it in every line
            read = [a["tokens_read"] for a in answers_of(d.name) if a["tokens_read"]]
            with LOCK:
                asking = any(m == d.name for m, _ in ASKING)
            if not read and not asking:
                continue  # nothing to show yet: it appears once its first question is answered
            out.append({"slug": d.name, **meta, "tokens": max(read) if read else meta.get("tokens_estimate"), "answers": len(read)})
    out.sort(key=lambda m: (m["kind"], -m["businesses"]))
    with LOCK:
        out += [{"slug": slug, "kind": "Being built", "city": b["request"], "building": b["step"], "error": b["error"], "started": b["started"]}
                for slug, b in BUILDING.items()]
    return {"markets": out, "can_add": NEW_MARKETS and not ANONYMOUS, "now": time.time()}


def build(request):
    """Start building a market from one line of text. Returns its slug straight away; the work goes on in the background."""
    from .newmarket import create
    base = re.sub(r"[^a-z0-9]+", "-", request.lower()).strip("-")[:34].strip("-") or "market"
    with LOCK:
        slug, n = base, 1
        while slug in BUILDING or market_dir(slug).exists():
            n += 1
            slug = f"{base}-{n}"
        job = BUILDING[slug] = {"request": request, "step": "Planning the search", "started": time.time(), "error": None}

    def work():
        try:
            _, plan = create(request, lambda text: job.__setitem__("step", text), key=next(KEYS), slug=slug)
            for q in plan["questions"][:2]:
                start(slug, " ".join(q.split())[:400])
            with LOCK:
                BUILDING.pop(slug, None)
        except Exception as e:  # shown on the page in place of the market
            job["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    return slug


def state(market):
    with LOCK:
        asking = [{"id": i, **a} for (m, i), a in ASKING.items() if m == market]
    return {"answers": answers_of(market), "asking": asking, "now": time.time()}


def start(market, question):
    aid = answer_id(question, EFFORT)
    with LOCK:
        if (market, aid) in ASKING and not ASKING[market, aid].get("error"):
            return aid
        job = ASKING[market, aid] = {"question": question, "started": time.time(), "chars": 0, "error": None}

    def work():
        try:
            ask(market, question, EFFORT, key=next(KEYS), on_progress=lambda n: job.__setitem__("chars", n))
            with LOCK:
                ASKING.pop((market, aid), None)
        except Exception as e:  # shown on the page next to the question
            job["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    return aid


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

    def market_send(self, market, body):
        """Send something about one market, with business names hidden when the server runs for the public."""
        if ANONYMOUS:
            clean = nameless(market)
            body = hide_names(body, clean)
            shown = isinstance(body, dict) and [e for point in body.get("points", []) for e in point.get("evidence", [])] + body.get("moves", [])
            for e in shown or []:  # the quote moved inside its review when names changed length: find it again
                if e.get("span") and e["review_id"] in index_of(market):
                    e["span"] = quote_span(e["quote"], clean(index_of(market)[e["review_id"]]["text"]))
            if isinstance(body, dict) and "area" in body:
                body["area"] = None
        return self.send(200, body)

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/markets":
                return self.send(200, markets())
            if u.path == "/api/facts":  # what the page needs once per market: business names, and reviews per city for rates
                index, per_city = index_of(q["market"]), {}
                for v in index.values():
                    per_city[v.get("city") or ""] = per_city.get(v.get("city") or "", 0) + 1
                    if v.get("kind") == "site":
                        per_city[v.get("city") or ""] -= 1  # a website passage is not a review
                return self.market_send(q["market"], {"names": {v["cid"]: v["clinic"] for v in index.values()}, "reviews_by_city": per_city})
            if u.path == "/api/state":
                return self.market_send(q["market"], state(q["market"])) if (market_dir(q["market"]) / "businesses.json").exists() else self.send(200, state(q["market"]))
            if u.path == "/api/answer":
                folder = market_dir(q["market"]) / "answers"
                p = folder / f"{q.get('id', '')}.json"
                if p.resolve().parent != folder.resolve() or not p.exists():
                    return self.send(404, {"error": "no such answer"})
                a, index = json.loads(p.read_text()), index_of(q["market"])
                for point in a["points"]:  # the ids and scores behind a count stay on the server; the page gets the trend they imply
                    passed, _ = point.pop("support_checked", None), point.pop("support_scores", None)
                    if passed is not None and not point.get("business"):
                        point["trend"] = trend(passed, index)
                return self.market_send(q["market"], a)
            if u.path == "/api/businesses":
                st, moved = standing_of(q["market"]), collections.Counter(c for m in moves_of(q["market"]) for c in (m["from"], m["to"]))
                return self.market_send(q["market"], {"findings": st["findings"], "list": [
                    {"cid": cid, **{k: b[k] for k in ("name", "city", "rating", "reviews_total", "read")}, "stands_out": len(st["by_business"].get(cid, [])), "moves": moved[cid]}
                    for cid, b in businesses_of(q["market"]).items()]})
            if u.path == "/api/business":
                return self.market_send(q["market"], business(q["market"], q["cid"]))
            if u.path == "/api/reviews":
                index = index_of(q["market"])
                return self.market_send(q["market"], {i: index[i] for i in q.get("ids", "").split(",") if i in index})
        except (KeyError, ValueError, FileNotFoundError):
            return self.send(404, {"error": "no such market"})
        f = (WEB / (u.path.lstrip("/") or "index.html")).resolve()
        if WEB.resolve() in f.parents and f.is_file():
            return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/ask", "/api/market"):
            return self.send(404, {"error": "not found"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if path == "/api/market":
            request = " ".join(str(body.get("request", "")).split())[:120]
            if not NEW_MARKETS:
                return self.send(403, {"error": "New markets are switched off here."})
            if body.get("dismiss"):  # clear a market that failed to build
                with LOCK:
                    if (BUILDING.get(body["dismiss"]) or {}).get("error"):
                        BUILDING.pop(body["dismiss"])
                return self.send(200, {})
            if len(request) < 6:
                return self.send(400, {"error": "Name a kind of business and a city, like: dentists in Austin."})
            return self.send(200, {"slug": build(request)})
        question = " ".join(str(body.get("question", "")).split())[:400]
        if len(question) < 8:
            return self.send(400, {"error": "Ask a full question."})
        try:
            index_of(str(body.get("market", "")))
        except (ValueError, FileNotFoundError):
            return self.send(404, {"error": "no such market"})
        self.send(200, {"id": start(body["market"], question)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=4340); ap.add_argument("--effort", default="low")
    ap.add_argument("--new-markets", action="store_true", help="let the page build new markets, which spends scraping credit")
    ap.add_argument("--anonymous", action="store_true", help="show businesses as numbers, never by name, for a public copy")
    a = ap.parse_args(); EFFORT = a.effort; NEW_MARKETS = a.new_markets; ANONYMOUS = a.anonymous
    print(f"Town Read on http://127.0.0.1:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
