"""Who takes whose customers: every review that says a customer moved between two businesses of the market.

  python -m townread.moves manila [--key 1]

A reviewer rarely writes the other business's name in full. They write "we transferred to Dr Santos" or "the clinic in
Kapitolyo saved him". Which business that is can only be told from the other businesses' own reviews, so the whole market
has to be in front of the reader at once.

Each model does what it is good at. Snap reads every review and picks out the ones that tell of a move (it misses few).
Savant reads the whole market once, with that list, and says for each which business the customer left and which they
went to. When the reviewer names a person or a place instead of the business, Savant adds a second quote, from a review
of the other business, that names the same one.

Nothing is taken on trust. A move is kept only when:
- its quote is in the review it cites, word for word, and that review is about one of the two businesses;
- what the reviewer calls the other business is in the review, and is part of that business's name, or is in the second
  quote, which must be word for word in a review of that business;
- Snap, reading the review alone, agrees on which way the customer went.
"""
import argparse, collections, concurrent.futures as cf, json, re, time

from . import market_dir
from .ask import INTRO, cost_usd, key_numbers, savant
from .audit import SNAP_PRICE, STRICT, THRESHOLD, TWICE, snap, sweep
from .corpus import put
from .verify import norm, quote_span, resolver

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"moves": {"type": "array", "items": _obj({"review_id": _s, "quote": _s, "from_business": _s, "to_business": _s, "called": _s,
                                                          "link_review_id": _s, "link_quote": _s, "why": _s})}})
MOVED = ("The reviewer says they took their custom from one business to another business of the same kind: they left one for the other, were "
         "referred or sent on, or went elsewhere for a second opinion.")
CAME = "The reviewer says they came to the business under review after first using, or being turned away by, a different business of the same kind."
LEFT = "The reviewer says they went to a different business of the same kind after the business under review, or will go to a different one from now on."
RULES = ("\n\nFind every review in which the reviewer says they took their custom from one business to another, where both businesses are in the "
         "text above: they left one for the other, were referred or sent on, or went elsewhere for a second opinion. Leave out a review when "
         "you cannot tell with confidence which business the other one is.\nFor each:\n"
         "- review_id: the review that says it.\n"
         "- quote: the words in that review that say the customer moved, copied exactly, character for character, at most 200 characters.\n"
         "- from_business and to_business: the ids, like C012, of the business the customer left and the one they went to. One of the two is "
         "the business the review is about.\n"
         "- called: what the reviewer calls the other business, copied exactly from the review: its name as they wrote it, or the person or "
         "the place they name.\n"
         "- link_review_id and link_quote: when the reviewer does not write the other business's name but names a person or a place, give one "
         "review of the other business that names the same person or place, and the words in it that do, copied exactly. Otherwise two empty "
         "strings.\n"
         "- why: why they moved, in a few plain words of English.\n\n"
         "These reviews were picked out as likely to tell of such a move. Check each one, and add any other you find:\n")
WORD = re.compile(r"[^\W\d_]{3,}")


def own_words(names: dict[str, str]) -> dict[str, set[str]]:
    """For each business, the words of its name that few other names share, lower case, plus its initials ("hap" for Harbour Animal Practice)."""
    words = {cid: {w.lower() for w in WORD.findall(n)} for cid, n in names.items()}
    shared = collections.Counter(w for ws in words.values() for w in ws)
    common = {w for w, k in shared.items() if k >= max(3, 0.08 * len(names))}
    initials = lambda n: "".join(w[0] for w in re.findall(r"[^\W\d_]+", n)).lower()
    return {cid: (ws - common) | ({initials(names[cid])} if len(initials(names[cid])) >= 3 else set()) for cid, ws in words.items()}


def check(moves: list[dict], index: dict, names: dict[str, str]) -> tuple[list[dict], collections.Counter]:
    """Keep the moves whose every part can be found in the reviews. Returns (kept, why the others were dropped). No model is called."""
    resolve, own, kept, dropped, seen = resolver(index), own_words(names), [], collections.Counter(), set()
    for m in moves:
        rid, a, b = resolve(m["review_id"]), m["from_business"].strip("[] "), m["to_business"].strip("[] ")
        review = index.get(rid)
        if not review or review.get("kind") == "site" or a == b or a not in names or b not in names or review["cid"] not in (a, b):
            dropped["the review is not about either business, or a business does not exist"] += 1
            continue
        other, span, called = (b if review["cid"] == a else a), quote_span(m["quote"], review["text"]), norm(m["called"]).strip(' ."')
        if span is None:
            dropped["the quote is not in the review"] += 1
            continue
        if not called or called not in norm(review["text"]):
            dropped["what the other business is called is not in the review"] += 1
            continue
        said = {w.lower() for w in WORD.findall(called)}
        link, via = None, "name" if said & own[other] else None
        if not via:
            lid = resolve(m["link_review_id"])
            there = index.get(lid)
            at = quote_span(m["link_quote"], there["text"]) if there and there["cid"] == other and there.get("kind") != "site" else None
            if at is None or not any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", norm(m["link_quote"])) for w in said if len(w) >= 4):
                dropped["the other business could not be told from its name or from a second quote"] += 1
                continue
            link, via = {"review_id": lid, "quote": m["link_quote"], "span": list(at)}, "link"
        if (rid, a, b) in seen:
            continue
        seen.add((rid, a, b))
        kept.append({"review_id": rid, "quote": m["quote"], "span": list(span), "from": a, "to": b, "called": m["called"].strip(), "via": via,
                     "link": link, "why": m["why"].strip()})
    return kept, dropped


def candidates(market: str, index: dict) -> dict[str, float]:
    """Review id -> Snap's probability that it tells of a move, for every review of the market. Worked out once."""
    ids, path = sorted(i for i in index if index[i].get("kind") != "site"), market_dir(market) / "moved.json"
    if path.exists() and set(got := json.loads(path.read_text())) == set(ids):
        return got
    probs, _ = sweep([index[i]["text"] for i in ids], [MOVED])
    got = {i: round(p[0], 3) for i, p in zip(ids, probs)}
    put(path, json.dumps(got))
    return got


def write(market: str, key: int | None = None, effort: str = "high") -> dict:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    names = {r["cid"]: r["clinic"] for r in index.values()}
    started = time.time()
    likely = sorted(i for i, p in candidates(market, index).items() if p >= THRESHOLD)
    out, usage, seconds, _ = savant(INTRO + (d / "corpus.txt").read_text() + RULES + ", ".join(likely), SCHEMA, effort, key, cache_key=f"townread-{market}")
    kept, dropped = check(out["moves"], index, names)
    keys = key_numbers() or [None]
    with cf.ThreadPoolExecutor(40) as ex:  # which way did the customer go? Snap reads the review alone
        way = list(ex.map(lambda t: snap(index[t[1]["review_id"]]["text"], [CAME if index[t[1]["review_id"]]["cid"] == t[1]["to"] else LEFT],
                                         keys[t[0] % len(keys)], STRICT), enumerate(kept)))
    agreed = [m | {"direction": round(p[0], 2)} for m, (p, _) in zip(kept, way) if p[0] >= TWICE]
    dropped["Snap did not agree on which way the customer went"] = len(kept) - len(agreed)
    stats = {"reviews": sum(1 for r in index.values() if r.get("kind") != "site"), "likely": len(likely), "listed": len(out["moves"]), "kept": len(agreed),
             "by_name": sum(m["via"] == "name" for m in agreed), "by_link": sum(m["via"] == "link" for m in agreed),
             "from_likely": sum(m["review_id"] in set(likely) for m in agreed), "dropped": dict(dropped), "seconds": seconds,
             "cost_usd": round(cost_usd(usage) + sum(n for _, n in way) * SNAP_PRICE / 1e6, 4), "usage": usage, "made_at": int(started)}
    put(d / "moves.json", json.dumps({"stats": stats, "moves": agreed}, ensure_ascii=False))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("market"); ap.add_argument("--key", type=int); ap.add_argument("--effort", default="high")
    a = ap.parse_args()
    s = write(a.market, a.key, a.effort)
    print(f"{a.market}: Snap picked {s['likely']:,} of {s['reviews']:,} reviews | Savant listed {s['listed']} moves | {s['kept']} passed every check "
          f"({s['by_name']} told by the name, {s['by_link']} by a second quote from the other business) | {s['seconds']} s, ${s['cost_usd']}, "
          f"{s['usage'].get('prompt_tokens'):,} tokens in, {s['usage'].get('completion_tokens'):,} out\n  dropped: {s['dropped']}")
