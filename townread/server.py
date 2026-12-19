"""The demo's small web server: serves the page, stored answers and reviews, and runs new questions in the background.

  python -m townread.server [--port 4340] [--effort low]
"""
import argparse, collections, concurrent.futures as cf, json, mimetypes, re, threading, time, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import DATA, ROOT, market_dir
from .ask import SAVANT_KEYS, answer_id, ask, draft, prompt, savant, savant_keys, schema
from .audit import reviews_of
from .english import english
from .first import first_take
from .standing import standing, trend
from .verify import quote_span

WEB = ROOT / "web"
ASKING: dict[tuple, dict] = {}  # questions still being answered: (market, id) -> {question, started, error, live}; `live` is kept up to date by ask()
LOCK = threading.Lock()
EFFORT = "low"
_index: dict[str, tuple] = {}
_standing: dict[str, tuple] = {}
BUILDING: dict[str, dict] = {}  # markets being scraped and built: slug -> {request, step, started, error, log: what each step did}
NEW_MARKETS = False  # building a market spends scraping credit, so it is off unless the server is started with --new-markets
ANONYMOUS = False    # for a public copy: businesses are shown as "Business 014", never by name
_names: dict[str, tuple] = {}
_wall: dict[str, tuple] = {}
_translating: dict[tuple, cf.Future] = {}
TRANSLATOR = cf.ThreadPoolExecutor(8)
WARM = False  # with --warm, a market the page is looking at has its prompt read ahead, so its next question starts from the cache
FRESH = 25 * 60  # seconds a key keeps a prompt cached after reading it, with room to spare (it was still there after 30 minutes idle)
_read_at: dict[str, float] = {}  # market -> when its keys last read its prompt
MAX_ASKING, MAX_BUILDING, MAX_BODY = 4, 1, 4096  # questions and markets under way at once (each spends credit), and the bytes of a request
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}  # the page's own files, whatever this machine's table of types says
HOSTS = {"127.0.0.1", "localhost", "[::1]"}  # the names this server answers to; --host adds one, for a copy behind a proxy


def warm(market):
    """Have the market's two keys read its prompt now, unless they did so recently, so that the next question finds it cached on both.
    The read asks for no answer; on each key it costs one uncached read of the prompt and a little thinking."""
    with LOCK:
        if not WARM or time.time() - _read_at.get(market, 0) < FRESH:
            return
        _read_at[market] = time.time()
    corpus = (market_dir(market) / "corpus.txt").read_text()
    def work(key):
        try:
            savant(prompt(corpus, "None yet: this request only reads the reviews. Give an empty headline and no points."), schema(), "low",
                   key, cache_key=f"townread-{market}")
        except RuntimeError:  # the question itself will read the prompt then
            pass
    for key in set(keys_for(market)):
        threading.Thread(target=work, args=(key,), daemon=True).start()


def keys_for(market: str):
    """The two Savant keys a market's reads go to, always the same two: the first for its answers, the second for first takes.
    Each key keeps its own cache, so a market's second question finds its prompt already read; and each has its own limit of
    tokens a minute, which two reads of a large market at once would not fit under."""
    keys = savant_keys()
    n = zlib.crc32(market.encode()) % len(keys)
    return keys[n], keys[(n + 1) % len(keys)]


def key_for(market: str):
    return keys_for(market)[0]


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


def unlisted(body):
    """The same payload without what singles out a listing: a business's district, and its rating and number of reviews, which
    together with its city match one place on Google Maps. A review's own stars stay."""
    for b in ([body] + (body.get("list") or []) if isinstance(body, dict) else []):
        if isinstance(b, dict) and "area" in b:
            b["area"] = None
        if isinstance(b, dict) and "reviews_total" in b:
            b["rating"] = b["reviews_total"] = None
    return body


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
        out += [{"slug": slug, "kind": "Being built", "city": b["request"], "building": b["step"], "error": b["error"], "started": b["started"],
                 "log": [dict(s) for s in b["log"]]} for slug, b in BUILDING.items()]
    return {"markets": out, "can_add": NEW_MARKETS and not ANONYMOUS, "now": time.time()}


def logger(job):
    """The function a build reports its steps to. It keeps the job's log: a new step ends the one before it, and the same step again
    brings its detail up to date."""
    def note(name, tool="Code", detail=""):
        now, log = time.time(), job["log"]
        if log and log[-1]["name"] == name:
            log[-1]["detail"] = detail
        else:
            if log:
                log[-1]["ended"] = now
            log.append({"name": name, "tool": tool, "detail": detail, "started": now, "ended": None})
        job["step"] = name
    return note


def build(request):
    """Start building a market from one line of text. Returns its slug straight away; the work goes on in the background.
    None when a market is being built already: each build spends scraping credit."""
    from .newmarket import create
    base = re.sub(r"[^a-z0-9]+", "-", request.lower()).strip("-")[:34].strip("-") or "market"
    with LOCK:
        if sum(1 for b in BUILDING.values() if not b["error"]) >= MAX_BUILDING:
            return None
        slug, n = base, 1
        while slug in BUILDING or market_dir(slug).exists():
            n += 1
            slug = f"{base}-{n}"
        job = BUILDING[slug] = {"request": request, "step": "Plan the search", "started": time.time(), "error": None, "log": []}

    note = logger(job)

    def work():
        try:
            _, plan = create(request, note, key=key_for(slug), slug=slug)
            first = [" ".join(q.split())[:400] for q in plan["questions"][:2]]
            note("Ask the first questions", "Savant", " · ".join(first))
            for q in first:
                start(slug, q)
            with LOCK:
                BUILDING.pop(slug, None)
        except Exception as e:  # shown on the page in place of the market
            job["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    return slug


def state(market):
    with LOCK:
        jobs = [(i, a) for (m, i), a in ASKING.items() if m == market]
    asking = [{"id": i, "question": a["question"], "started": a["started"], "chars": len(a["live"].get("text") or ""), "error": a["error"],
               "stage": a["live"].get("stage", "reading")} for i, a in jobs]
    return {"answers": answers_of(market), "asking": asking, "now": time.time()}


def live(market, aid, since=0):
    """What a question being answered has so far: Savant's draft as it is written, then the checked draft and the reviews passing its tests.
    None when the question is not being answered here."""
    with LOCK:
        job = ASKING.get((market, aid))
    if job is None:
        return None
    lv = job["live"]
    stage = lv.get("stage", "reading")
    shown = lv.get("draft") if stage in ("counting", "correcting") else draft(lv.get("text") or "", whole_strings=ANONYMOUS)
    passes = list(lv.get("passes") or [])
    since = max(0, min(since, len(passes)))
    first = lv.get("first") if stage in ("reading", "writing") else None  # Savant's first take stands in until the full answer is checked
    return {"stage": stage, "started": job["started"], "now": time.time(), "draft": shown or {"headline": "", "points": []},
            "checked": lv.get("checked", 0), "of": lv.get("of", 0), "passes": passes[since:], "next": len(passes), "at": dict(lv.get("at") or {})} | (
        {"error": job["error"]} if job["error"] else {}) | ({"first": first} if first else {})


def wall(market):
    """Every customer review of a market once: cities in the market's own order, each business's reviews together, the same order every time."""
    p = market_dir(market) / "index.json"
    stamp = p.stat().st_mtime
    if _wall.get(market, (None,))[0] != stamp:
        index = index_of(market)
        meta = market_dir(market) / "meta.json"
        cities = list((json.loads(meta.read_text()).get("cities") or {}) if meta.exists() else {})
        number = lambda i: tuple(int(n) for n in re.findall(r"\d+", i))
        by_city: dict[str, list] = {}
        for i in sorted(reviews_of(index), key=number):
            by_city.setdefault(index[i].get("city") or "", []).append(i)
        order = [c for c in cities if c in by_city] + [c for c in by_city if c not in cities]
        _wall[market] = (stamp, {"cities": [{"city": c, "ids": by_city[c]} for c in order]})
    return _wall[market][1]


def english_of(market, rid):
    """A review in English, asked of Savant once and kept, so the second time it is answered at once, after a restart too.
    Two readers opening the same review at once share one request."""
    text = index_of(market)[rid]["text"]
    with LOCK:
        job = _translating.get((market, rid))
        if job is None:
            keys = savant_keys()
            job = _translating[market, rid] = TRANSLATOR.submit(english, market, rid, text, keys[zlib.crc32(rid.encode()) % len(keys)])
    try:
        return job.result()
    finally:
        with LOCK:
            if _translating.get((market, rid)) is job:
                _translating.pop((market, rid))


def start(market, question, limit=False):
    """Start answering a question and return its id. With `limit`, None when enough questions are being answered already."""
    aid = answer_id(question, EFFORT)
    with LOCK:
        if (market, aid) in ASKING and not ASKING[market, aid].get("error"):
            return aid
        if limit and sum(1 for a in ASKING.values() if not a["error"]) >= MAX_ASKING:
            return None
        job = ASKING[market, aid] = {"question": question, "started": time.time(), "error": None, "live": {"stage": "reading"}}
        _read_at[market] = time.time()

    def take():  # a short first answer, to show while the full one is read, counted and corrected; soonest when the prompt is cached on its key
        try:
            job["live"]["first"] = first_take(market, question, keys_for(market)[1], index=index_of(market))
        except Exception:  # the full answer is on its way whatever happens here
            pass

    def work():
        try:
            ask(market, question, EFFORT, key=key_for(market), live=job["live"])
            with LOCK:
                ASKING.pop((market, aid), None)
        except Exception as e:  # shown on the page next to the question
            job["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    threading.Thread(target=take, daemon=True).start()
    return aid


class Handler(BaseHTTPRequestHandler):
    timeout = 60  # a client that stops sending is dropped, not waited for for ever

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")  # a reply is what its type says, never guessed at by the browser
        self.send_header("X-Frame-Options", "DENY")  # never shown inside another site's page, where a click could be steered
        self.end_headers(); self.wfile.write(data)

    def market_send(self, market, body):
        """Send something about one market, with business names hidden when the server runs for the public."""
        if ANONYMOUS:
            clean = nameless(market)
            body = hide_names(body, clean)
            points = isinstance(body, dict) and body.get("points", []) + [p for part in ("draft", "first") for p in (body.get(part) or {}).get("points") or []]
            shown = isinstance(body, dict) and [e for point in points for e in point.get("evidence", [])] + body.get("moves", [])
            for e in shown or []:  # the quote moved inside its review when names changed length: find it again
                if e.get("span") and e["review_id"] in index_of(market):
                    e["span"] = quote_span(e["quote"], clean(index_of(market)[e["review_id"]]["text"]))
            body = unlisted(body)
        return self.send(200, body)

    def own_page(self, api):
        """True when a request comes from this server's own page. The Host must be a name we answer to, or another site's script
        could read everything by pointing its own domain at 127.0.0.1 (DNS rebinding). And a browser must not be sending an API
        call for another site: such calls spend the keys' credit."""
        if re.sub(r":\d+$", "", (self.headers.get("Host") or "").lower()) not in HOSTS:
            return False
        if not api:
            return True
        origin = self.headers.get("Origin")  # "null" (a sandboxed frame, a file) has no hostname and is refused
        return (origin is None or urlparse(origin).hostname in {h.strip("[]") for h in HOSTS}) and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.own_page(u.path.startswith("/api/")):
            return self.send(403, {"error": "not from this page"})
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
                if (market_dir(q["market"]) / "corpus.txt").exists():
                    warm(q["market"])
                return self.market_send(q["market"], state(q["market"])) if (market_dir(q["market"]) / "businesses.json").exists() else self.send(200, state(q["market"]))
            if u.path == "/api/answer":
                folder = market_dir(q["market"]) / "answers"
                p = folder / f"{q.get('id', '')}.json"
                if p.resolve().parent != folder.resolve() or not p.exists():
                    return self.send(404, {"error": "no such answer"})
                a, index = json.loads(p.read_text()), index_of(q["market"])
                for point in a["points"]:  # the scores behind a count stay on the server; the page gets the reviews counted and the trend they imply
                    passed, _, _ = point.pop("support_checked", None), point.pop("support_scores", None), point.pop("support_strict", None)
                    if passed is not None and "counted" in point:
                        point["lit"] = passed
                    if passed is not None and not point.get("business"):
                        point["trend"] = trend(passed, index)
                return self.market_send(q["market"], a)
            if u.path == "/api/businesses":
                st, moved = standing_of(q["market"]), collections.Counter(c for m in moves_of(q["market"]) for c in (m["from"], m["to"]))
                return self.market_send(q["market"], {"findings": st["findings"], "list": [
                    {"cid": cid, **{k: b[k] for k in ("name", "city", "rating", "reviews_total", "read")}, "stands_out": len(st["by_business"].get(cid, [])), "moves": moved[cid]}
                    for cid, b in businesses_of(q["market"]).items()]})
            if u.path == "/api/wall":
                warm(q["market"])
                return self.market_send(q["market"], wall(q["market"]))
            if u.path == "/api/live":
                now = live(q["market"], q.get("id", ""), int(q.get("since") or 0))
                if now is None:
                    folder = market_dir(q["market"]) / "answers"
                    done = (folder / f"{q.get('id', '')}.json").resolve().parent == folder.resolve() and (folder / f"{q.get('id', '')}.json").exists()
                    return self.send(404, {"error": "done" if done else "no such question"})
                return self.market_send(q["market"], now)
            if u.path == "/api/english":
                try:
                    return self.market_send(q["market"], {"english": english_of(q["market"], q["id"])})
                except RuntimeError as e:  # Savant failed; asking again may work
                    return self.send(502, {"error": str(e)[:300]})
            if u.path == "/api/business":
                return self.market_send(q["market"], business(q["market"], q["cid"]))
            if u.path == "/api/reviews":
                index = index_of(q["market"])
                return self.market_send(q["market"], {i: index[i] for i in q.get("ids", "").split(",") if i in index})
        except (KeyError, ValueError, FileNotFoundError):
            return self.send(404, {"error": "no such market"})
        f = (WEB / (u.path.lstrip("/") or "index.html")).resolve()
        if WEB.resolve() in f.parents and f.is_file():
            return self.send(200, f.read_bytes(), TYPES.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/ask", "/api/market"):
            return self.send(404, {"error": "not found"})
        if not self.own_page(True) or (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self.send(403, {"error": "not from this page"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size) or b"{}") if 0 <= size <= MAX_BODY else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.send(400, {"error": "not a request"})
        if path == "/api/market":
            request = " ".join(str(body.get("request", "")).split())[:120]
            if not NEW_MARKETS or ANONYMOUS:  # a public copy never builds one, with or without its button
                return self.send(403, {"error": "New markets are switched off here."})
            if body.get("dismiss"):  # clear a market that failed to build
                with LOCK:
                    if (BUILDING.get(str(body["dismiss"])) or {}).get("error"):
                        BUILDING.pop(str(body["dismiss"]))
                return self.send(200, {})
            if len(request) < 6:
                return self.send(400, {"error": "Name a kind of business and a city, like: dentists in Austin."})
            slug = build(request)
            return self.send(200, {"slug": slug}) if slug else self.send(429, {"error": "A market is being built already. Try again when it is done."})
        question = " ".join(str(body.get("question", "")).split())[:400]
        if len(question) < 8:
            return self.send(400, {"error": "Ask a full question."})
        try:
            index_of(str(body.get("market", "")))
        except (ValueError, FileNotFoundError):
            return self.send(404, {"error": "no such market"})
        aid = start(str(body["market"]), question, limit=True)
        self.send(200, {"id": aid}) if aid else self.send(429, {"error": "Several questions are being answered already. Try again when one is done."})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=4340); ap.add_argument("--effort", default="low")
    ap.add_argument("--new-markets", action="store_true", help="let the page build new markets, which spends scraping credit")
    ap.add_argument("--anonymous", action="store_true", help="show businesses as numbers, never by name, for a public copy")
    ap.add_argument("--warm", action="store_true", help="read a market's prompt ahead while the page looks at it, so questions start from the cache")
    ap.add_argument("--host", action="append", default=[], help="another name this server is reached by, such as the public name of a copy behind a proxy")
    ap.add_argument("--savant-keys", help="the numbered keys Savant may use, like 3,4,5 (default: every key set); Snap uses every key")
    a = ap.parse_args(); EFFORT = a.effort; NEW_MARKETS = a.new_markets; ANONYMOUS = a.anonymous; WARM = a.warm
    HOSTS.update(h.lower() for h in a.host)
    SAVANT_KEYS[:] = [int(k) for k in (a.savant_keys or "").split(",") if k.strip()]
    print(f"Town Read on http://127.0.0.1:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
