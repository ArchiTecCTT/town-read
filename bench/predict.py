"""Does a business's report predict what its next reviewers will say?

For every business, its six newest reviews are hidden. The report (what it stands out for against businesses in its
city with the same star ratings) is worked out from the rest. Then the hidden reviews are opened: for each thing the
report said the business stands out for, how many of the hidden reviews say it, against how many would be expected
from their star ratings alone? No model is called: the counts already on disk are split in two.

  python -m bench.predict                 # every single-city market that has counted answers
"""
import glob, json, math, sys

from townread import DATA, market_dir
from townread.standing import MIN_REVIEWS, STANDS_OUT, expected, findings, star

HIDE = 6


def run(market: str) -> dict | None:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    index = {i: r for i, r in index.items() if r.get("kind") != "site"}
    answers = [json.loads(open(f).read()) for f in glob.glob(str(d / "answers" / "*.json"))]
    hidden = {i for i, r in index.items() if r.get("latest") and r["latest"] <= HIDE}
    seen = {i: r for i, r in index.items() if i not in hidden}
    out = {"said": {"hits": 0, "expected": 0.0, "pairs": 0, "reviews": 0}, "rest": {"hits": 0, "expected": 0.0, "pairs": 0, "reviews": 0}}
    for f in findings(answers, index):
        f_seen = f | {"passed": f["passed"] & set(seen)}
        rate: dict[tuple, list[int]] = {}
        for i, r in seen.items():
            if not f["city"] or r.get("city") == f["city"]:
                cell = rate.setdefault((r.get("city"), star(r)), [0, 0])
                cell[0] += i in f_seen["passed"]; cell[1] += 1
        mine: dict[str, list[str]] = {}
        for i in hidden:
            if not f["city"] or index[i].get("city") == f["city"]:
                mine.setdefault(index[i]["cid"], []).append(i)
        for cid, (said, exp, var) in expected(f_seen, seen).items():
            if cid not in mine or var <= 0:
                continue
            flagged = (said - exp) / math.sqrt(var) >= STANDS_OUT and said >= MIN_REVIEWS
            side = out["said" if flagged else "rest"]
            side["pairs"] += 1; side["reviews"] += len(mine[cid])
            side["hits"] += sum(1 for i in mine[cid] if i in f["passed"])
            side["expected"] += sum((lambda c: c[0] / c[1] if c[1] else 0.0)(rate.get((index[i].get("city"), star(index[i])), [0, 0])) for i in mine[cid])
    return out if out["said"]["pairs"] else None


if __name__ == "__main__":
    markets = sys.argv[1:] or sorted(p.name for p in (DATA / "markets").iterdir() if (p / "meta.json").exists() and len(json.loads((p / "meta.json").read_text())["cities"]) == 1
                                     and not json.loads((p / "meta.json").read_text()).get("sites"))
    total = {"said": {"hits": 0, "expected": 0.0, "pairs": 0, "reviews": 0}, "rest": {"hits": 0, "expected": 0.0, "pairs": 0, "reviews": 0}}
    for m in markets:
        r = run(m)
        if not r:
            continue
        for side in total:
            for k in total[side]:
                total[side][k] += r[side][k]
        s = r["said"]
        print(f"{m:<24} {s['pairs']:>4} things a report said | hidden reviews that say it: {s['hits']:>4}, expected {s['expected']:>6.1f} | {s['hits'] / max(s['expected'], 1e-9):.1f}x")
    for side, label in (("said", "what the reports said"), ("rest", "everything else (control)")):
        s = total[side]
        print(f"ALL, {label}: {s['pairs']:,} pairs, {s['reviews']:,} hidden reviews, {s['hits']:,} say it against {s['expected']:.1f} expected: {s['hits'] / max(s['expected'], 1e-9):.2f}x")
    (DATA / "experiments" / "predict.json").write_text(json.dumps(total))
