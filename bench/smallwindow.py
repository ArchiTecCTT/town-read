"""The same question from the whole market and from a search window: what does the answer lose?

For questions already answered from the whole market, a search picks the reviews closest to the question until a window of
200K or 1M tokens is full, and Savant answers from that window alone, with the same instructions. Both answers then go
through the same checks: every quote looked up word for word, and every finding counted by Snap over the whole market, so
the numbers are comparable. A finding stands when three or more reviews pass its test, as on the page.

Two findings are the same finding when half of the reviews counted under the smaller one are also counted under the other.

  uv run --with numpy python -m bench.smallwindow sea b4f8cf 02257c ...   # the last six characters of stored answers' ids
"""
import concurrent.futures as cf, glob, json, sys

import numpy as np

from townread import DATA, market_dir
from townread.ask import key_numbers, prompt, savant, schema
from townread.audit import MIN_REVIEWS, count_support
from townread.verify import check_answer

from .rank import slice_of
from .retrieval import embed, vectors

WINDOWS = {"200K": 200_000, "1M": 1_000_000}
SAME = 0.5


def facts(points: list[dict], index: dict) -> dict:
    good = [p for p in points if p.get("counted") and p["counted"]["reviews"] >= MIN_REVIEWS]
    quotes = [e for p in good for e in p["evidence"]]
    return {"findings": len(good), "reviews": len({i for p in good for i in p["support_checked"]}), "quotes": len(quotes),
            "businesses": len({index[e["review_id"]]["cid"] for e in quotes}), "cities": len({index[e["review_id"]]["city"] for e in quotes}),
            "sets": [set(p["support_checked"]) for p in good], "titles": [p["title"] for p in good]}


def alone(mine: dict, theirs: dict) -> list[tuple[str, int]]:
    """The findings of `mine` that `theirs` has no counterpart for, with the number of reviews behind each."""
    return [(t, len(s)) for t, s in zip(mine["titles"], mine["sets"]) if not any(len(s & o) / min(len(s), len(o)) >= SAME for o in theirs["sets"])]


if __name__ == "__main__":
    market, picks = sys.argv[1], sys.argv[2:]
    d, home = market_dir(market), DATA / "experiments" / market / "window"
    home.mkdir(parents=True, exist_ok=True)
    index = {i: r for i, r in json.loads((d / "index.json").read_text()).items() if r.get("kind") != "site"}
    ids, corpus = sorted(index), (d / "corpus.txt").read_text()
    stored = {a["id"][-6:]: a for a in (json.loads(open(f).read()) for f in glob.glob(str(d / "answers" / "*.json")))}
    asked = [stored[p] for p in picks]
    tokens = max(a["usage"]["prompt_tokens"] for a in stored.values())
    cost = np.array([len(index[i]["text"]) * tokens / len(corpus) + 12 for i in ids])
    vecs, qs, keys = vectors(market, ids, index), embed([a["question"] for a in asked]), key_numbers() or [None]
    jobs = [(a, q, w) for a, q in zip(asked, qs) for w in WINDOWS]

    def read(job):
        n, (a, q, w) = job
        path = home / f"{w}-{a['id'][-6:]}.json"
        if path.exists():
            return json.loads(path.read_text())
        order = np.argsort(-(vecs @ q))
        keep = {ids[k] for k in order[:int(np.searchsorted(np.cumsum(cost[order]), WINDOWS[w]))]}
        out, usage, seconds, _ = savant(prompt(slice_of(corpus, keep), a["question"]), schema(), "high", keys[n % len(keys)])
        out |= {"question": a["question"], "usage": usage, "seconds": seconds, "window_reviews": len(keep), "checks": check_answer(out, index)}
        path.write_text(json.dumps(out, ensure_ascii=False))
        return out

    with cf.ThreadPoolExecutor(8) as ex:
        reads = list(ex.map(read, enumerate(jobs)))
    for (a, _, w), r in zip(jobs, reads):  # one count at a time: Snap's limit is per minute
        if r["points"] and not all("support_strict" in p for p in r["points"]):
            r["checks"] |= count_support(r, index)
            (home / f"{w}-{a['id'][-6:]}.json").write_text(json.dumps(r, ensure_ascii=False))
        print(f"counted {w} {a['id'][-6:]}", flush=True)

    rows, total = [], {}
    print(f"\n{market}: {len(ids):,} reviews, {tokens:,} tokens in the whole prompt\n")
    for a in asked:
        whole = facts(a["points"], index)
        line = {"whole market": whole | {"tokens": a["usage"]["prompt_tokens"], "seconds": a["seconds"]}}
        for (b, _, w), r in zip(jobs, reads):
            if b is a:
                f = facts(r["points"], index)
                line[w] = f | {"tokens": r["usage"]["prompt_tokens"], "seconds": r["seconds"], "only_whole": alone(whole, f), "only_window": alone(f, whole)}
        print(a["question"][:110])
        for name, f in line.items():
            extra = f" | findings only the whole read has: {len(f['only_whole'])} | only this window has: {len(f['only_window'])}" if name != "whole market" else ""
            print(f"  {name:<13}{f['tokens']:>10,} tokens {f['seconds']:>5} s | {f['findings']} findings stand | {f['reviews']:>6,} reviews under them | {f['quotes']:>2} quotes from "
                  f"{f['businesses']:>2} businesses in {f['cities']} cities{extra}")
            t = total.setdefault(name, {k: 0 for k in ("findings", "reviews", "quotes", "businesses", "cities", "only_whole", "only_window")})
            for k in t:
                t[k] += len(f[k]) if isinstance(f.get(k), list) else f.get(k, 0)
        for w in WINDOWS:
            for title, n in line[w]["only_whole"]:
                print(f"      only in the whole read (not in {w}): {title} ({n:,} reviews)")
        rows.append({"question": a["question"]} | {name: {k: v for k, v in f.items() if k != "sets"} for name, f in line.items()})
    print("\nAll questions together:")
    for name, t in total.items():
        print(f"  {name:<13} {t['findings']} findings stand | {t['reviews']:,} reviews under them | {t['quotes']} quotes | businesses quoted {t['businesses']} | "
              f"cities quoted per answer {t['cities'] / len(asked):.1f}" + (f" | findings only the whole read has: {t['only_whole']} | only this window has: {t['only_window']}" if name != "whole market" else ""))
    (DATA / "experiments" / market / "smallwindow.json").write_text(json.dumps({"rows": rows, "total": total}, ensure_ascii=False))
