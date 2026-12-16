"""Who takes whose customers: every review that says a customer moved between two businesses of the market.

  python -m townread.moves manila [--key 1]

A reviewer rarely writes the other business's name in full. They write "we transferred to the doctor at the mall
branch", or the clinic's name in Thai when the listing is in English.

Each model does what it is good at. Snap reads every review and picks out the ones that tell of a move (it misses few).
Savant then reads only those reviews, under the heading of the business each is about, with every business of the market
listed, and says for each which business the customer left and which they went to. When the reviewer names a person or a
place instead of the business, Savant adds a second quote, from a review of the other business, that names the same one.

Savant reads twice and everything that passes the checks is kept, because two reads of the same text do not list the same
moves. It reads the picked reviews and not the whole market because the whole market adds nothing here: across nine cities
it gave 237 moves and the picked reviews alone 265 and 250, and with six cities in one prompt it gave 23 against 94 and 57
(BENCH.md, section 9).

Nothing is taken on trust. A move is kept only when:
- its quote is in the review it cites, word for word, and that review is about one of the two businesses;
- what the reviewer calls the other business is in the review, and points to that business in one of three ways: it is
  part of the business's name; or it is in the second quote, which must be word for word in a review of that business; or,
  when neither can be shown by matching text, Snap is given only those words and the business's name and agrees they are
  the same business (reviewers in Bangkok write clinic names in Thai, while the listings are in English);
- Snap, reading the review alone, agrees on which way the customer went.
"""
import argparse, collections, concurrent.futures as cf, json, re, time

from . import market_dir
from .ask import INTRO, cost_usd, key_numbers, savant
from .audit import STRICT, THRESHOLD, TWICE, snap, sweep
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
REVIEW = re.compile(r"\[(C\d+-R\d+)\]")
READS = 2  # two reads of the same text list different moves; what passes the checks from either is kept


def narrow(corpus: str, keep: set[str]) -> str:
    """The market's text with every heading kept and only the reviews in `keep`."""
    return "\n".join(l for l in corpus.split("\n") if not (m := REVIEW.match(l)) or m.group(1) in keep)


def own_words(names: dict[str, str]) -> dict[str, set[str]]:
    """For each business, the words of its name that few other names share, lower case, plus its initials ("hap" for Harbour Animal Practice)."""
    words = {cid: {w.lower() for w in WORD.findall(n)} for cid, n in names.items()}
    shared = collections.Counter(w for ws in words.values() for w in ws)
    common = {w for w, k in shared.items() if k >= max(3, 0.08 * len(names))}
    initials = lambda n: "".join(w[0] for w in re.findall(r"[^\W\d_]+", n)).lower()
    return {cid: (ws - common) | ({initials(names[cid])} if len(initials(names[cid])) >= 3 else set()) for cid, ws in words.items()}


def check(moves: list[dict], index: dict, names: dict[str, str]) -> tuple[list[dict], collections.Counter]:
    """Keep the moves whose quote and whose words for the other business are in the cited review. Returns (kept, why the others were
    dropped). Each kept move says how the other business is told: "name", "link", or None when matching text cannot show it. No model
    is called."""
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
            if at is not None and any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", norm(m["link_quote"])) for w in said if len(w) >= 4):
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


SAME = ("Decide whether the words a customer used refer to the business named. Answer yes only if they are that business's name, a short form or "
        "nickname of it, or the same name written in another language or script. A different business, or words too vague to tell, is a no.")


def settle(listed: list[dict], index: dict, names: dict[str, str]) -> tuple[list[dict], collections.Counter]:
    """The moves of a list that pass every check: the text checks, then Snap's two looks. Returns (kept, why the others were dropped)."""
    kept, dropped = check(listed, index, names)
    keys, here = key_numbers() or [None], lambda m: index[m["review_id"]]["cid"]

    def second(t):  # Snap, twice: do the reviewer's words name that business (only when matching text could not show it), and which way did the customer go?
        n, m = t
        name = 1.0 if m["via"] else snap(f'Words the customer used: "{m["called"]}"\nBusiness: {names[m["from"] if here(m) == m["to"] else m["to"]]}', [""], keys[n % len(keys)], SAME)[0][0]
        way = snap(index[m["review_id"]]["text"], [CAME if here(m) == m["to"] else LEFT], keys[n % len(keys)], STRICT)[0][0] if name >= THRESHOLD else 0.0
        return name, way

    with cf.ThreadPoolExecutor(40) as ex:
        looks = list(ex.map(second, enumerate(kept)))
    agreed = [m | {"via": m["via"] or "snap", "direction": round(way, 2)} for m, (name, way) in zip(kept, looks) if name >= THRESHOLD and way >= TWICE]
    dropped["Snap did not agree that the reviewer's words name that business"] = sum(name < THRESHOLD for name, _ in looks)
    dropped["Snap did not agree on which way the customer went"] = sum(name >= THRESHOLD and way < TWICE for name, way in looks)
    return agreed, dropped


def write(market: str, key: int | None = None, effort: str = "high", again: bool = False) -> dict:
    """Read the market for moves and check them. `again` checks the list Savant wrote last time instead of asking for a new one."""
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    names = {r["cid"]: r["clinic"] for r in index.values()}
    started = time.time()
    likely = sorted(i for i, p in candidates(market, index).items() if p >= THRESHOLD)
    if again:
        listed, before = json.loads((d / "moves-listed.json").read_text()), json.loads((d / "moves.json").read_text())["stats"]
        usage, seconds = before["usage"], before["seconds"]
    else:
        text = INTRO + narrow((d / "corpus.txt").read_text(), set(likely)) + RULES + ", ".join(likely)
        with cf.ThreadPoolExecutor(READS) as ex:
            reads = list(ex.map(lambda _: savant(text, SCHEMA, effort, key), range(READS)))
        listed = [m for out, *_ in reads for m in out["moves"]]
        usage = {k: sum(u.get(k, 0) for _, u, *_ in reads) for k in ("prompt_tokens", "completion_tokens")}
        seconds = max(s for _, _, s, _ in reads)
        put(d / "moves-listed.json", json.dumps(listed, ensure_ascii=False))  # what Savant wrote, so the checks can be run again without another read
    agreed, dropped = settle(listed, index, names)
    stats = {"reviews": sum(1 for r in index.values() if r.get("kind") != "site"), "likely": len(likely), "reads": READS, "listed": len(listed), "kept": len(agreed),
             **{f"by_{via}": sum(m["via"] == via for m in agreed) for via in ("name", "link", "snap")},
             "from_likely": sum(m["review_id"] in set(likely) for m in agreed), "dropped": {k: v for k, v in dropped.items() if v}, "seconds": seconds,
             "cost_usd": cost_usd(usage), "usage": usage, "made_at": int(started)}
    put(d / "moves.json", json.dumps({"stats": stats, "moves": agreed}, ensure_ascii=False))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("market"); ap.add_argument("--key", type=int); ap.add_argument("--effort", default="high")
    ap.add_argument("--again", action="store_true", help="check the list Savant wrote last time again, without a new read")
    a = ap.parse_args()
    s = write(a.market, a.key, a.effort, a.again)
    print(f"{a.market}: Snap picked {s['likely']:,} of {s['reviews']:,} reviews | Savant listed {s['listed']} moves over {s['reads']} reads | {s['kept']} passed every check "
          f"({s['by_name']} told by the name, {s['by_link']} by a second quote from the other business, {s['by_snap']} by Snap agreeing on the name) | "
          f"{s['seconds']} s, ${s['cost_usd']}, "
          f"{s['usage'].get('prompt_tokens'):,} tokens in, {s['usage'].get('completion_tokens'):,} out\n  dropped: {s['dropped']}")
