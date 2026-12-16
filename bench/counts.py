"""Spot-check the counts shown next to each point of an answer.

For every point, two judges (Claude Sonnet 5.5 and Claude Opus 5.5) read a random sample of the reviews Snap counted
and a random sample of the ones it did not, against the point's own test. A review is settled when both judges agree;
the rest are left out.

  python -m bench.counts manila <answer id> [<answer id> ...]     # needs ANTHROPIC_API_KEY; writes data/experiments/counts_check.json
"""
import concurrent.futures as cf, json, random, sys

from townread import DATA, market_dir

from .gold import JUDGES, judge

PER_SIDE = 20


def check(market, answer_id, index):
    a = json.loads((market_dir(market) / "answers" / f"{answer_id}.json").read_text())
    rng, rows = random.Random(7), []
    for p in a["points"]:
        counted = set(p["support_checked"])
        for side, pool in (("counted", sorted(counted)), ("not counted", sorted(set(index) - counted))):
            rows += [(p["title"], p["test"], side, i) for i in rng.sample(pool, min(PER_SIDE, len(pool)))]
    with cf.ThreadPoolExecutor(16) as ex:
        votes = list(ex.map(lambda r: [judge(m, index[r[3]]["text"], r[1]) for m in JUDGES], rows))
    out = []
    for p in a["points"]:
        cell = {}
        for side in ("counted", "not counted"):
            v = [v for r, v in zip(rows, votes) if r[0] == p["title"] and r[2] == side and len(set(v)) == 1]
            cell[side] = {"settled": len(v), "yes": sum(x[0] for x in v)}
        c, n, shown = cell["counted"], cell["not counted"], len(p["support_checked"])
        # What the sample implies the true number is: the counted ones that hold, plus the uncounted ones that should have been.
        implied = shown * c["yes"] / max(1, c["settled"]) + (len(index) - shown) * n["yes"] / max(1, n["settled"])
        out.append({"point": p["title"], "shown": shown, "counted_right": c, "missed_in_uncounted": n, "implied_true_count": round(implied)})
    return {"market": market, "answer": answer_id, "question": a["question"], "points": out}


if __name__ == "__main__":
    market, index = sys.argv[1], json.loads((market_dir(sys.argv[1]) / "index.json").read_text())
    results = [check(market, i, index) for i in sys.argv[2:]]
    (DATA / "experiments/counts_check.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))
    for r in results:
        print(r["question"])
        for p in r["points"]:
            c, n = p["counted_right"], p["missed_in_uncounted"]
            print(f"  {p['point'][:52]:<52} shown {p['shown']:>5} | counted and right {c['yes']:>2} of {c['settled']:>2} | "
                  f"not counted but should be {n['yes']:>2} of {n['settled']:>2} | sample implies about {p['implied_true_count']}")
