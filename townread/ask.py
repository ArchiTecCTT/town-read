"""Ask SubQ Savant one question over a whole market in a single request.

  python -m townread.ask manila "Why do pet owners leave their vet?" [--effort low|high|max] [--key 1]
"""
import argparse, concurrent.futures as cf, hashlib, json, os, pathlib, re, time, urllib.error, urllib.request

from . import market_dir
from .corpus import put
from .verify import check_answer

MODEL = "subq-savant-1.4"
PRICE = {"input": 0.10, "cached": 0.01, "output": 0.50}  # USD per 1M tokens, SubQ list price
INTRO = ("Below are public Google reviews of businesses of one kind, grouped by city when there is more than one city. Each business has an id "
         "like C001 and each review an id like [C001-R07]. Reviews are mostly in English, some in other languages or a mix. Read every review "
         "before answering.\n")
RULES = ("\n\nAnswer the question below using only these reviews.\n"
         "- headline: the answer in one plain sentence.\n"
         "- points: up to 8, most important first. Each has a short title, one or two plain sentences of detail, 3 to 6 pieces of evidence, "
         "a test, a city and a business.\n"
         "- Make each point one theme that every review can be checked against, so that cities and businesses can be compared on it. Make a point "
         "about a single city or a single business only when the question asks for that or the thing is found there alone.\n"
         "- evidence: a review id and a quote copied from that review exactly, character for character, at most 200 characters. Never write a quote "
         "from memory or join two passages. Copy the review id from the start of the same line the quote is on.\n"
         "- test: one sentence, starting with 'The reviewer says', stating the single thing a review must say to count as support for the point, "
         "so that someone reading one review alone could answer yes or no. It must be specific to the point: a review that passes is evidence for "
         "this point in particular, not merely a good or a bad review. One condition only: never join two different things with 'and' or 'or'; if "
         "the point covers two, test for the main one. It must make sense without the other points and must not name a business or a city.\n"
         "- city: when the reviews cover several cities and the point is about one of them, that city's name exactly as in its heading. Otherwise "
         "an empty string.\n"
         "- business: when the point is about exactly one business, that business's id, like C012. Otherwise an empty string.\n"
         "- When a point is about particular businesses, name them in the detail by name, never by id alone.\n"
         "- When the reviews cover several cities and the cities differ on a point, say how, and draw the evidence from more than one city.\n\n"
         "Question: ")
# Only for the benchmark: also make Savant list every supporting review itself, to compare with the count. It makes a read about four times slower.
LIST_SUPPORT = ("- support: the id of every review that supports the point. List all of them, however many there are, not a sample. Go through the "
                "businesses one by one so that none is skipped.\n")
_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
def _arr(x): return {"type": "array", "items": x}
def schema(list_support: bool = False):
    point = {"title": _s, "detail": _s, "evidence": _arr(_obj({"review_id": _s, "quote": _s})), "test": _s, "city": _s, "business": _s}
    return _obj({"headline": _s, "points": _arr(_obj(point | ({"support": _arr(_s)} if list_support else {})))})


def key_numbers():
    """Which numbered keys (SUBQ_API_KEY_1, _2, ...) are set, so several questions can run side by side."""
    return [n for n in range(1, 10) if os.environ.get(f"SUBQ_API_KEY_{n}")]


SAVANT_KEYS: list = []  # the keys Savant may use here, when not all of them; Snap always spreads over every key


def savant_keys():
    return SAVANT_KEYS or key_numbers() or [None]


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


def savant(content: str, schema: dict, effort: str = "high", key: int | None = None, cache_key: str | None = None, on_progress=None):
    """One streamed Savant request that must answer in `schema`. Returns (answer, usage, seconds, seconds to first token).
    `on_progress` gets the text written so far each time more arrives."""
    body = {"model": MODEL, "reasoning_effort": effort, "stream": True, "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
    if cache_key:
        body["prompt_cache_key"] = cache_key
    req = urllib.request.Request("https://api.subq.ai/v1/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + api_key(key), "Content-Type": "application/json"})
    started, first, usage, unusable = time.time(), None, {}, 0
    for attempt in range(60):
        parts = []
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
                                on_progress("".join(parts))
            return json.loads("".join(parts)), usage, round(time.time() - started), first and round(first)
        except json.JSONDecodeError:
            unusable += 1  # the stream ended with nothing, or part of an answer: ask again, twice at most
            if unusable == 3:
                raise RuntimeError("Savant ended its answer early three times in a row") from None
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:300]
            if e.code == 429 and attempt < 59:  # the key is busy (per-minute or concurrent tokens): nothing was charged, wait and send again
                time.sleep(30)
                continue
            raise RuntimeError(f"Savant answered {e.code}: {detail}") from None


def prompt(corpus: str, question: str, question_first: bool = False, list_support: bool = False) -> str:
    """The whole market, then the rules and the question. `question_first` also states the question before the reviews."""
    lead = f"You will be asked this once you have read the reviews: {question}\n\n" if question_first else ""
    rules = RULES.replace("- test:", LIST_SUPPORT + "- test:") if list_support else RULES
    return INTRO + lead + corpus + rules + question


def stages(live: dict, started: float):
    """The function that moves a watcher's view to a stage. It notes, once per stage, how many seconds after the question it began."""
    live["at"] = {}
    def stage(name, **more):
        live["at"].setdefault(name, round(time.time() - started, 1))
        live.update(stage=name, **more)
    return stage


def ask(market: str, question: str, effort: str = "high", key: int | None = None, live: dict | None = None,
        question_first: bool = False, out_dir: pathlib.Path | None = None, name: str | None = None, audit: bool = True,
        list_support: bool = False) -> dict:
    """Ask, then check: quotes against the reviews they cite, and each point's test against every review, with Snap.
    `live`, when given, is kept up to date for a watcher: the stage, the text written so far, the checked draft, and the count as it runs."""
    from .audit import count_support, revise, scope, translate
    home = market_dir(market)
    index = json.loads((home / "index.json").read_text())
    live = {} if live is None else live
    live.update(text="", draft=None, checked=0, of=0, passes=[])
    started = time.time()
    stage = stages(live, started)
    stage("reading")
    answer, usage, seconds, first = savant(prompt((home / "corpus.txt").read_text(), question, question_first, list_support), schema(list_support), effort, key,
                                           cache_key=None if question_first else f"townread-{market}",
                                           on_progress=lambda text: stage("writing", text=text))
    checks = check_answer(answer, index)
    scope(answer, index)
    out = {"id": name or answer_id(question, effort), "question": question, "effort": effort, "asked_at": int(started), "seconds": seconds,
           "first_token_seconds": first, "usage": usage, "cost_usd": cost_usd(usage), "checks": checks, **answer}
    if audit:
        out["auditing"] = int(time.time())  # so that a counter running beside this one leaves the answer to us
    folder = out_dir or home / "answers"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{out['id']}.json"
    put(path, json.dumps(out, ensure_ascii=False, indent=1))  # the read is saved before the count, so a failed count never loses it
    if not audit:
        return out
    live["draft"] = {"headline": out["headline"], "points": [{k: p[k] for k in ("title", "detail", "city", "business")} | {"evidence": [dict(e) for e in p["evidence"]]}
                                                          for p in out["points"]]}
    stage("counting", of=sum(1 for v in index.values() if v.get("kind") != "site"))
    keys = savant_keys()
    other = keys[(keys.index(key) + 1) % len(keys)] if key in keys else key
    quotes = json.loads(json.dumps(out["points"]))  # the quotes are put into English beside the count, on a copy, and joined afterwards
    english = cf.ThreadPoolExecutor(1).submit(translate, {"points": quotes}, other)
    out["checks"] |= count_support(out, index, on_pass=lambda n, i: live["passes"].append([n, i]), on_checked=lambda k: live.update(checked=k))
    put(path, json.dumps(out, ensure_ascii=False, indent=1))  # the true counts are readable from here on
    stage("correcting")
    out["checks"] |= revise(question, out, index, key)
    put(path, json.dumps(out, ensure_ascii=False, indent=1))
    try:
        out["checks"] |= english.result()
        put_english({(e["review_id"], e["quote"]): e["english"] for p in quotes for e in p["evidence"] if "english" in e}, out)
    except Exception as e:  # the answer stands without the English
        out["checks"]["translate_error"] = str(e)[:200]
    del out["auditing"]
    out["total_seconds"] = round(time.time() - started)  # from the question to the checked answer, the checks that ran side by side counted once
    put(path, json.dumps(out, ensure_ascii=False, indent=1))
    return out


def put_english(english: dict, answer: dict) -> None:
    """Attach the English found for (review id, quote) to the same quotes in the answer, wherever the correction has put them."""
    for p in answer["points"]:
        for e in p["evidence"]:
            if (e["review_id"], e["quote"]) in english:
                e["english"] = english[e["review_id"], e["quote"]]


_MISSING = object()
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
_LITERAL = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")


def _string(s, i, whole):
    """A JSON string starting at s[i] == '"'. Returns (text, end, closed); unclosed, the text stops before any escape not yet complete."""
    out, i = [], i + 1
    while i < len(s):
        ch = s[i]
        if ch == '"':
            return "".join(out), i + 1, True
        if ch != "\\":
            out.append(ch); i += 1
            continue
        if i + 1 >= len(s):
            break
        if s[i + 1] != "u":
            out.append(_ESCAPES.get(s[i + 1], s[i + 1])); i += 2
            continue
        if len(s) < i + 6:
            break
        code, i2 = int(s[i + 2:i + 6], 16), i + 6
        if 0xD800 <= code < 0xDC00:  # half of a pair: wait for the other half
            if len(s) < i + 12:
                break
            code, i2 = 0x10000 + ((code - 0xD800) << 10) + (int(s[i + 8:i + 12], 16) - 0xDC00), i + 12
        out.append(chr(code)); i = i2
    return ("".join(out) if not whole else _MISSING), i, False


def _value(s, i, whole):
    """The JSON value at s[i], as far as it has been written. Returns (value or _MISSING, end, finished)."""
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    if i >= len(s):
        return _MISSING, i, False
    if s[i] == '"':
        return _string(s, i, whole)
    if s[i] in "{[":
        obj, close, i = s[i] == "{", "}" if s[i] == "{" else "]", i + 1
        out = {} if obj else []
        while True:
            while i < len(s) and s[i] in " \t\r\n,":
                i += 1
            if i >= len(s):
                return out, i, False
            if s[i] == close:
                return out, i + 1, True
            if obj:
                if s[i] != '"':
                    return out, i, False
                k, i, done = _string(s, i, True)
                while i < len(s) and s[i] in " \t\r\n":
                    i += 1
                if not done or i >= len(s) or s[i] != ":":
                    return out, i, False
                v, i, done = _value(s, i + 1, whole)
                if v is not _MISSING:
                    out[k] = v
            else:
                v, i, done = _value(s, i, whole)
                if v is not _MISSING:
                    out.append(v)
            if not done:
                return out, i, False
    m = _LITERAL.match(s, i)
    if not m or m.end() == len(s):  # a number may not be finished yet
        return _MISSING, i, False
    return json.loads(m[0]), m.end(), True


def draft(text: str, whole_strings: bool = False) -> dict:
    """What Savant has written so far of an answer, from the start of its JSON. Every string is a beginning of the string it will be (or, with
    `whole_strings`, only strings it has finished), a point appears once its title has begun, and a quote once both it and its review id are finished."""
    part, done = _value(text, 0, whole_strings)[0], _value(text, 0, True)[0]
    text_of = lambda d, k: d.get(k) if isinstance(d, dict) and isinstance(d.get(k), str) else ""
    points = []
    for n, p in enumerate((part.get("points") if isinstance(part, dict) else None) or []):
        finished = ((done.get("points") or [])[n:n + 1] or [{}])[0] if isinstance(done, dict) else {}
        if not isinstance(p, dict) or not isinstance(finished, dict) or not (p.get("title") or "title" in finished):
            break
        evidence = [{"review_id": e["review_id"], "quote": e["quote"]} for e in (finished.get("evidence") or [])
                    if isinstance(e, dict) and isinstance(e.get("review_id"), str) and isinstance(e.get("quote"), str)]
        points.append({k: text_of(p, k) for k in ("title", "detail", "city", "business")} | {"evidence": evidence})
    return {"headline": text_of(part, "headline"), "points": points}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("question"); ap.add_argument("--effort", default="high"); ap.add_argument("--key", type=int)
    ap.add_argument("--question-first", action="store_true"); ap.add_argument("--out"); ap.add_argument("--name")
    ap.add_argument("--list-support", action="store_true", help="benchmark only"); ap.add_argument("--no-audit", action="store_true")
    a = ap.parse_args()
    o = ask(a.market, a.question, a.effort, a.key, question_first=a.question_first, out_dir=a.out and pathlib.Path(a.out), name=a.name,
            audit=not a.no_audit, list_support=a.list_support)
    cached = (o["usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    c = o["checks"]
    print(f"{a.market} {o['id']}: {o['seconds']} s, ${o['cost_usd']}, {o['usage'].get('prompt_tokens')} tokens read ({cached} cached), {len(o['points'])} points kept, "
          f"quotes {c['exact_quotes']} right + {c['moved']} re-pointed + {c['dropped']} dropped | Snap counted {c.get('support_counted')} passes in "
          f"{c.get('snap_seconds')} s for ${c.get('snap_cost_usd')} | revised {c.get('revised')}, {c.get('points_removed')} points removed, ${c.get('revise_cost_usd')}")
