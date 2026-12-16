"""Spot-check the counts shown next to each point of an answer.

For every point, two judges (Claude Sonnet 5.5 and Claude Opus 5.5) read a random sample of the reviews Snap counted
and a random sample of the ones it did not, against the point's own test. A review is settled when both judges agree;
the rest are left out.

  python -m bench.counts manila <answer id> [<answer id> ...]     # needs ANTHROPIC_API_KEY; writes data/experiments/counts_check_<market>.json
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
    score = {(p["title"], i): s for p in a["points"] for i, s in zip(p["support_checked"], p.get("support_scores") or [])}
    detail = [{"point": r[0], "side": r[2], "review": r[3], "votes": v, "snap": score.get((r[0], r[3]))} for r, v in zip(rows, votes)]
    for p in a["points"]:
        cell = {}
        for side in ("counted", "not counted"):
            v = [v for r, v in zip(rows, votes) if r[0] == p["title"] and r[2] == side and len(set(v)) == 1]
            cell[side] = {"settled": len(v), "yes": sum(x[0] for x in v)}
        c, n, shown = cell["counted"], cell["not counted"], len(p["support_checked"])
        # What the sample implies the true number is: the counted ones that hold, plus the uncounted ones that should have been.
        implied = shown * c["yes"] / max(1, c["settled"]) + (len(index) - shown) * n["yes"] / max(1, n["settled"])
        out.append({"point": p["title"], "shown": shown, "counted_right": c, "missed_in_uncounted": n, "implied_true_count": round(implied)})
    return {"market": market, "answer": answer_id, "question": a["question"], "points": out, "reviews": detail}


if __name__ == "__main__":
    market, index = sys.argv[1], json.loads((market_dir(sys.argv[1]) / "index.json").read_text())
    results = [check(market, i, index) for i in sys.argv[2:]]
    (DATA / f"experiments/counts_check_{market}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1))
    for r in results:
        print(r["question"])
        for p in r["points"]:
            c, n = p["counted_right"], p["missed_in_uncounted"]
            print(f"  {p['point'][:52]:<52} shown {p['shown']:>5} | counted and right {c['yes']:>2} of {c['settled']:>2} | "
                  f"not counted but should be {n['yes']:>2} of {n['settled']:>2} | sample implies about {p['implied_true_count']}")
    settled = [d for r in results for d in r["reviews"] if d["side"] == "counted" and len(set(d["votes"])) == 1 and d["snap"] is not None]
    for t in (0.5, 0.6, 0.7, 0.8, 0.9):  # would a stricter cut-off on Snap's own probability make the counts more right?
        kept = [d for d in settled if d["snap"] >= t]
        print(f"Snap at least {t}: keeps {len(kept)} of {len(settled)} sampled counted reviews, {sum(d['votes'][0] for d in kept)} right ({sum(d['votes'][0] for d in kept) / max(1, len(kept)):.0%})")
