"""The demo's small web server: serves the page, stored answers and reviews, and runs new questions in the background.

  python -m townread.server [--port 4340] [--effort low]
"""
import argparse, itertools, json, mimetypes, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import DATA, ROOT, market_dir
from .ask import answer_id, ask, key_numbers

WEB = ROOT / "web"
ASKING: dict[tuple, dict] = {}  # questions still being read: (market, id) -> {question, started, chars, error}
LOCK = threading.Lock()
EFFORT = "low"
KEYS = itertools.cycle(key_numbers() or [None])  # spread questions over the keys, so two big reads don't share one limit
_index: dict[str, tuple] = {}


def index_of(market):
    """A market's reviews, read once and again only when the file changes."""
    p = market_dir(market) / "index.json"
    stamp = p.stat().st_mtime
    if _index.get(market, (None,))[0] != stamp:
        _index[market] = (stamp, json.loads(p.read_text()))
    return _index[market][1]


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
            read = [a["tokens_read"] for a in answers_of(d.name) if a["tokens_read"]]
            with LOCK:
                asking = any(m == d.name for m, _ in ASKING)
            if not read and not asking:
                continue  # nothing to show yet: it appears once its first question is answered
            out.append({"slug": d.name, **meta, "tokens": max(read) if read else meta.get("tokens_estimate"), "answers": len(read)})
    return sorted(out, key=lambda m: -m["businesses"])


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

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/markets":
                return self.send(200, markets())
            if u.path == "/api/facts":  # what the page needs once per market: business names, and reviews per city for rates
                index, per_city = index_of(q["market"]), {}
                for v in index.values():
                    per_city[v.get("city") or ""] = per_city.get(v.get("city") or "", 0) + 1
                return self.send(200, {"names": {v["cid"]: v["clinic"] for v in index.values()}, "reviews_by_city": per_city})
            if u.path == "/api/state":
                return self.send(200, state(q["market"]))
            if u.path == "/api/answer":
                folder = market_dir(q["market"]) / "answers"
                p = folder / f"{q.get('id', '')}.json"
                ok = p.resolve().parent == folder.resolve() and p.exists()
                return self.send(200, json.loads(p.read_text())) if ok else self.send(404, {"error": "no such answer"})
            if u.path == "/api/reviews":
                index = index_of(q["market"])
                return self.send(200, {i: index[i] for i in q.get("ids", "").split(",") if i in index})
        except (KeyError, ValueError, FileNotFoundError):
            return self.send(404, {"error": "no such market"})
        f = (WEB / (u.path.lstrip("/") or "index.html")).resolve()
        if WEB.resolve() in f.parents and f.is_file():
            return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/ask":
            return self.send(404, {"error": "not found"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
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
    a = ap.parse_args(); EFFORT = a.effort
    print(f"Town Read on http://127.0.0.1:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
