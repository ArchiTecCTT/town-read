"""Ask SubQ Savant one question over the whole corpus in a single request.

  python -m townread.ask manila "Why do pet owners leave their vet?" [--effort low|high|max] [--key 1]
"""
import argparse, hashlib, json, os, re, time, urllib.error, urllib.request

from . import market_dir
from .verify import check_answer

MODEL = "subq-savant-1.4"
PRICE = {"input": 0.10, "cached": 0.01, "output": 0.50}  # USD per 1M tokens, SubQ list price
INTRO = ("Below are public Google reviews of businesses of one kind, grouped by city when there is more than one city. Each business has an id "
         "like C001 and each review an id like [C001-R07]. Reviews are mostly in English, some in other languages or a mix. Read every review "
         "before answering.\n")
RULES = ("\n\nAnswer the question below using only these reviews.\n"
         "- headline: the answer in one plain sentence.\n"
         "- points: up to 8, most important first. Each has a short title, one or two plain sentences of detail, reviews_count (how many reviews "
         "support it; count them), and 3 to 6 pieces of evidence.\n"
         "- evidence: a review id and a quote copied from that review exactly, character for character, at most 200 characters. Never write a quote "
         "from memory or join two passages.\n"
         "- When a point is about particular businesses, name them in the detail by name, never by id alone.\n"
         "- When the reviews cover several cities and the cities differ on a point, say how, and draw the evidence from more than one city.\n\n"
         "Question: ")
_s, _i = {"type": "string"}, {"type": "integer"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"headline": _s, "points": {"type": "array", "items": _obj({
    "title": _s, "detail": _s, "reviews_count": _i,
    "evidence": {"type": "array", "items": _obj({"review_id": _s, "quote": _s})}})}})


def key_numbers():
    """Which numbered keys (SUBQ_API_KEY_1, _2, ...) are set, so several questions can run side by side."""
    return [n for n in range(1, 10) if os.environ.get(f"SUBQ_API_KEY_{n}")]


def api_key(n=None):
    for name in ([f"SUBQ_API_KEY_{n}"] if n else []) + ["SUBQ_API_KEY", "SUBQ_API_KEY_1"]:
        if os.environ.get(name):
            return os.environ[name]
    raise SystemExit("no SUBQ_API_KEY in the environment")


def answer_id(question: str, effort: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", question.lower()).strip("-")[:48]
    return f"{slug}-{hashlib.sha1((question + effort).encode()).hexdigest()[:6]}"


def cost_usd(usage: dict) -> float:
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    fresh = usage.get("prompt_tokens", 0) - cached
    return round((fresh * PRICE["input"] + cached * PRICE["cached"] + usage.get("completion_tokens", 0) * PRICE["output"]) / 1e6, 4)


def ask(market: str, question: str, effort: str = "high", key: int | None = None, on_progress=None) -> dict:
    home = market_dir(market)
    corpus = (home / "corpus.txt").read_text()
    index = json.loads((home / "index.json").read_text())
    body = {"model": MODEL, "reasoning_effort": effort, "stream": True, "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": INTRO + corpus + RULES + question}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": SCHEMA}}}
    req = urllib.request.Request("https://api.subq.ai/v1/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + api_key(key), "Content-Type": "application/json"})
    started, first, parts, usage = time.time(), None, [], {}
    for attempt in range(12):
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                for line in r:
                    line = line.decode().strip()
                    if not line.startswith("data:") or line == "data: [DONE]":
                        continue
                    ev = json.loads(line[5:])
                    usage = ev.get("usage") or usage
                    for c in ev.get("choices") or []:
                        piece = (c.get("delta") or {}).get("content")
                        if piece:
                            first = first or time.time() - started
                            parts.append(piece)
                            if on_progress:
                                on_progress(sum(map(len, parts)))
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:300]
            if e.code == 429 and attempt < 11:  # over the per-minute token limit: nothing was charged, wait and send again
                time.sleep(45)
                continue
            raise RuntimeError(f"Savant answered {e.code}: {detail}") from None
    answer = json.loads("".join(parts))
    checks = check_answer(answer, index)
    out = {"id": answer_id(question, effort), "question": question, "effort": effort, "asked_at": int(started),
           "seconds": round(time.time() - started), "first_token_seconds": first and round(first), "usage": usage,
           "cost_usd": cost_usd(usage), "checks": checks, **answer}
    (home / "answers").mkdir(exist_ok=True)
    (home / "answers" / f"{out['id']}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("question"); ap.add_argument("--effort", default="high"); ap.add_argument("--key", type=int)
    a = ap.parse_args()
    o = ask(a.market, a.question, a.effort, a.key)
    print(f"{a.market} {o['id']}: {o['seconds']} s, ${o['cost_usd']}, {o['usage'].get('prompt_tokens')} tokens read, "
          f"{o['checks']['exact_quotes']}/{o['checks']['evidence']} quotes word for word, {len(o['points'])} points")
