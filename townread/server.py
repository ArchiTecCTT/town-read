"""The demo's small web server: serves the page, stored answers and reviews, and runs new questions in the background.

  python -m townread.server [--port 4340] [--effort low]
"""
import argparse, json, mimetypes, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import DATA, ROOT
from .ask import answer_id, ask

WEB = ROOT / "web"
ASKING: dict[str, dict] = {}  # questions still being read: id -> {question, started, chars, error}
LOCK = threading.Lock()
EFFORT = "low"


def load(name):
    return json.loads((DATA / name).read_text())


def summary(a):
    return {k: a.get(k) for k in ("id", "question", "effort", "asked_at", "seconds", "cost_usd", "checks")} | {
        "tokens_read": (a.get("usage") or {}).get("prompt_tokens")}


def state():
    answers = [summary(json.loads(p.read_text())) for p in (DATA / "answers").glob("*.json")]
    answers.sort(key=lambda a: -a["asked_at"])
    index, meta = load("index.json"), load("meta.json")
    with LOCK:
        asking = [{"id": i, **{k: v for k, v in a.items() if k != "thread"}} for i, a in ASKING.items()]
    names = {v["cid"]: v["clinic"] for v in index.values()}
    return {**meta, "businesses": len(names), "names": names, "reviews": len(index),
            "tokens": max([a["tokens_read"] or 0 for a in answers], default=0), "answers": answers, "asking": asking, "now": time.time()}


def start(question):
    aid = answer_id(question, EFFORT)
    with LOCK:
        if aid in ASKING and not ASKING[aid].get("error"):
            return aid
        ASKING[aid] = {"question": question, "started": time.time(), "chars": 0, "error": None}

    def work():
        try:
            ask(question, EFFORT, on_progress=lambda n: ASKING[aid].__setitem__("chars", n))
            with LOCK:
                ASKING.pop(aid, None)
        except Exception as e:  # shown on the page next to the question
            ASKING[aid]["error"] = str(e)[:300]

    threading.Thread(target=work, daemon=True).start()
    return aid


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/api/state":
            return self.send(200, state())
        if u.path == "/api/answer":
            p = DATA / "answers" / f"{q.get('id', [''])[0]}.json"
            ok = p.resolve().parent == (DATA / "answers").resolve() and p.exists()
            return self.send(200, json.loads(p.read_text())) if ok else self.send(404, {"error": "no such answer"})
        if u.path == "/api/reviews":
            index = load("index.json")
            return self.send(200, {i: index[i] for i in q.get("ids", [""])[0].split(",") if i in index})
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
        self.send(200, {"id": start(question)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=4340); ap.add_argument("--effort", default="low")
    a = ap.parse_args(); EFFORT = a.effort
    print(f"Town Read on http://127.0.0.1:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
