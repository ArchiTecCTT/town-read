"""One request, a brief for every business: the whole market goes in once, and a short report for each business comes out.

  python -m townread.briefs singapore [--key 1]

Savant gets every review of the market plus, for each business, what the counts say it stands out for (townread.standing).
It writes two or three sentences per business and backs each brief with one quote from that business's own reviews.
The quotes go through the same word-for-word check as any answer; a brief whose quote cannot be found is kept without it.
"""
import argparse, glob, json, time

from . import market_dir
from .ask import INTRO, cost_usd, savant
from .corpus import put
from .standing import standing
from .verify import check_answer

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"briefs": {"type": "array", "items": _obj({"business": _s, "brief": _s, "review_id": _s, "quote": _s, "english": _s})}})
RULES = ("\n\nBelow is a table made by counting, review by review, how often each thing is said about each business, compared with other "
         "businesses in the same city whose reviewers gave the same star ratings. 'more' means said more often than expected, 'less' means "
         "less often.\n\nWrite a brief for every business in the table, in the order of the table, for its owner to read.\n"
         "- business: its id, like C012.\n"
         "- brief: two or three plain sentences in English. Say what sets the business apart, starting with what matters most to its "
         "customers, and end with the one thing to fix or protect first. Use only the table and that business's own reviews. Do not state the "
         "numbers; say 'far more often' or 'about twice as often'. Do not mention other businesses by name.\n"
         "- review_id and quote: one quote from one of that business's own reviews that shows the most important point, copied exactly, "
         "character for character, at most 200 characters, with the id of the review it is in.\n"
         "- english: if the quote is not in English, a faithful English translation of it. Otherwise an empty string.\n\nTable:\n")


def table(market: str) -> tuple[str, dict]:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    answers = [json.loads(open(f).read()) for f in sorted(glob.glob(str(d / "answers" / "*.json")))]
    rows = standing(answers, index)["by_business"]
    names = {v["cid"]: v["clinic"] for v in index.values()}
    lines = []
    for cid in sorted(rows):
        lines.append(f"{cid} {names[cid]}")
        lines += [f"  {'more' if r['more'] else 'less'} | {r['tone']} | {r['said']} reviews against {r['expected']} expected | {r['title']}" for r in rows[cid][:8]]
    return "\n".join(lines), rows


def write(market: str, key: int | None = None, effort: str = "high") -> dict:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    text, rows = table(market)
    started = time.time()
    out, usage, seconds, _ = savant(INTRO + (d / "corpus.txt").read_text() + RULES + text, SCHEMA, effort, key, cache_key=f"townread-{market}")
    # the same check as any answer: each brief is a point with one piece of evidence, which must be in that business's own reviews
    shaped = {"points": [{"evidence": [{"review_id": b["review_id"], "quote": b["quote"]}], "cid": b["business"].strip("[]")} for b in out["briefs"]]}
    check_answer(shaped, index)
    briefs = {}
    for b, p in zip(out["briefs"], shaped["points"]):
        cid = p["cid"]
        if cid not in rows or cid in briefs:
            continue
        own = [e for e in p["evidence"] if index[e["review_id"]]["cid"] == cid]
        if own and b.get("english", "").strip():
            own[0]["english"] = b["english"].strip()
        briefs[cid] = {"brief": b["brief"], "evidence": own[:1]}
    stats = {"asked": len(rows), "written": len(briefs), "with_a_checked_quote": sum(1 for b in briefs.values() if b["evidence"]), "seconds": seconds,
             "cost_usd": cost_usd(usage), "usage": usage, "made_at": int(started)}
    put(d / "briefs.json", json.dumps({"stats": stats, "briefs": briefs}, ensure_ascii=False))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("market"); ap.add_argument("--key", type=int); ap.add_argument("--effort", default="high")
    a = ap.parse_args()
    s = write(a.market, a.key, a.effort)
    print(f"{a.market}: {s['written']} of {s['asked']} briefs written, {s['with_a_checked_quote']} with a quote found word for word in the business's own reviews, "
          f"{s['seconds']} s, ${s['cost_usd']}, {s['usage'].get('prompt_tokens'):,} tokens in, {s['usage'].get('completion_tokens'):,} out")
