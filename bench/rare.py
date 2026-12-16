"""What a sample cannot see: things only a handful of reviewers say, at several different businesses.

A common theme shows in any sample of a market. A thing said by 5 reviews in 30,000 does not: a 200K-token window holds about
1 review in 27, so it will rarely hold two of the five, and no search can be aimed at something nobody has named yet. Here the
same questions about rare things are put to Savant with the whole market, and with windows of 200K and 1M tokens filled at random
or by a search for the question. Every answer goes through the product's own checks: quotes looked up word for word, and every
finding counted by Snap over the whole market, twice.

A finding is rare and repeated when Snap counts it in at least 3 reviews, at 3 or more different businesses, and in no more than
1 review in 1,000 of the market.

  uv run --with numpy python -m bench.rare sea
"""
import concurrent.futures as cf, glob, json, random, sys, threading

import numpy as np

from townread import DATA, market_dir
from townread.ask import key_numbers, prompt, savant, schema
from townread.audit import MIN_REVIEWS, count_support
from townread.verify import check_answer

from .rank import slice_of
from .retrieval import embed, vectors

QUESTIONS = {
    "rare": "What do only a handful of reviewers in this whole market say, each at a different business, that almost nobody else mentions? Leave out "
            "anything common: fewer than 1 review in 1,000 should say each thing, and reviews of at least three different businesses should say it.",
    "serious": "What rare but serious incidents are reported at three or more different businesses? Leave out anything common: fewer than 1 review "
               "in 1,000 should report each kind of incident.",
    "odd": "What unusual things, good or bad, turn up in a few reviews of different businesses and nowhere else? Leave out anything common: fewer "
           "than 1 review in 1,000 should say each.",
}
ARMS = ["whole market", "whole market, again", "1M at random", "1M by search", "200K at random", "200K by search"]
SIZE = {"1M": 1_000_000, "200K": 200_000}


def rare(points: list[dict], index: dict, most: int) -> list[dict]:
    """The findings Snap counted in 3 or more reviews, at 3 or more businesses, and in no more than `most` reviews."""
    return [p for p in points if p.get("counted") and MIN_REVIEWS <= p["counted"]["reviews"] <= most
            and len({index[i]["cid"] for i in p["support_checked"]}) >= 3]


if __name__ == "__main__":
    market = sys.argv[1]
    d, home = market_dir(market), DATA / "experiments" / market / "rare"
    home.mkdir(parents=True, exist_ok=True)
    index = {i: r for i, r in json.loads((d / "index.json").read_text()).items() if r.get("kind") != "site"}
    ids, corpus, most = sorted(index), (d / "corpus.txt").read_text(), len(index) // 1000
    tokens = max(json.loads(open(f).read())["usage"]["prompt_tokens"] for f in glob.glob(str(d / "answers" / "*.json")))
    cost = np.array([len(index[i]["text"]) * tokens / len(corpus) + 12 for i in ids])
    vecs, qs, keys = vectors(market, ids, index), dict(zip(QUESTIONS, embed(list(QUESTIONS.values())))), key_numbers() or [None]
    whole_keys = [k for k in keys if k != 1] or keys  # one whole read at a time on a key: two would pass its limit on tokens in flight
    busy, counting = {k: threading.Lock() for k in keys}, threading.Lock()

    def window(arm: str, q: str) -> str:
        if arm.startswith("whole"):
            return corpus
        size, how = arm.split(" ", 1)
        order = np.argsort(-(vecs @ qs[q])) if how == "by search" else np.array(random.Random(f"{q} {size}").sample(range(len(ids)), len(ids)))
        return slice_of(corpus, {ids[k] for k in order[:int(np.searchsorted(np.cumsum(cost[order]), SIZE[size]))]})

    def run(job):
        n, (q, arm) = job
        path = home / f"{arm.replace(' ', '-').replace(',', '')}-{q}.json"
        if path.exists():
            return json.loads(path.read_text())
        key = whole_keys[n % len(whole_keys)] if arm.startswith("whole") else keys[n % len(keys)]
        with busy[key] if arm.startswith("whole") else threading.Lock():
            out, usage, seconds, _ = savant(prompt(window(arm, q), QUESTIONS[q]), schema(), "high", key, cache_key=f"townread-{market}" if arm.startswith("whole") else None)
        out |= {"question": QUESTIONS[q], "arm": arm, "usage": usage, "seconds": seconds, "checks": check_answer(out, index)}
        with counting:  # Snap's limit is per minute, so one count at a time
            if out["points"]:
                out["checks"] |= count_support(out, index)
        path.write_text(json.dumps(out, ensure_ascii=False))
        print(f"done {arm} | {q} | {seconds} s", flush=True)
        return out

    jobs = [(q, arm) for arm in ARMS for q in QUESTIONS]
    with cf.ThreadPoolExecutor(len(jobs)) as ex:
        reads = list(ex.map(run, enumerate(jobs)))

    print(f"\n{market}: {len(ids):,} reviews. Rare and repeated: counted in 3 to {most} reviews, at 3 or more businesses.\n")
    print(f"{'What Savant was shown':<22}{'tokens':>11} | findings | stand (3 or more reviews) | rare and repeated | quotes exact | sizes of the findings that stand")
    table = {}
    for arm in ARMS:
        mine = [r for (_, a), r in zip(jobs, reads) if a == arm]
        pts = [p for r in mine for p in r["points"]]
        stand = [p for p in pts if p.get("counted") and p["counted"]["reviews"] >= MIN_REVIEWS]
        found = [p for r in mine for p in rare(r["points"], index, most)]
        table[arm] = {"tokens": max(r["usage"]["prompt_tokens"] for r in mine), "findings": len(pts), "stand": len(stand), "rare": len(found),
                      "exact": sum(r["checks"].get("exact_quotes", 0) for r in mine), "quotes": sum(len(p["evidence"]) for p in pts) + sum(r["checks"].get("dropped", 0) for r in mine),
                      "sizes": sorted(p["counted"]["reviews"] for p in stand), "rare_titles": [(p["title"], p["counted"]["reviews"]) for p in found],
                      "seconds": [r["seconds"] for r in mine]}
        t = table[arm]
        print(f"{arm:<22}{t['tokens']:>11,} | {t['findings']:>8} | {t['stand']:>25} | {t['rare']:>17} | {t['exact']:>3} of {t['quotes']:<5} | {t['sizes']}")
    for arm in ARMS:
        for title, n in table[arm]["rare_titles"]:
            print(f"   {arm:<22} {n:>3} reviews  {title}")
    (DATA / "experiments" / market / "rare.json").write_text(json.dumps(table, ensure_ascii=False))
