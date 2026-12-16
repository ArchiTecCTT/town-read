"""Would a second, stricter look by Snap at the reviews it counted make the counts more right?

Uses the reviews two judges already settled in bench/counts.py. Each is put to Snap again, alone, with the same
question and with a stricter one, and every rule for combining the looks is scored against the judges.

  python -m bench.doublecheck london jakarta   # needs SUBQ_API_KEY and data/experiments/counts_check_<market>.json for each market named
"""
import concurrent.futures as cf, json, sys

from townread import DATA, market_dir
from townread.ask import key_numbers
from townread.audit import STRICT, snap

if __name__ == "__main__":
    runs = [r for m in sys.argv[1:] for r in json.loads((DATA / f"experiments/counts_check_{m}.json").read_text())]
    rows = []
    for r in runs:
        index = json.loads((market_dir(r["market"]) / "index.json").read_text())
        a = json.loads((market_dir(r["market"]) / "answers" / f"{r['answer']}.json").read_text())
        test = {p["title"]: p["test"] for p in a["points"]} | {p["draft"]["title"]: p["test"] for p in a["points"] if p.get("draft")}
        rows += [d | {"market": r["market"], "text": index[d["review"]]["text"], "test": test[d["point"]]} for d in r["reviews"] if len(set(d["votes"])) == 1 and d["point"] in test]
    keys = key_numbers() or [None]
    with cf.ThreadPoolExecutor(30) as ex:
        again = list(ex.map(lambda t: snap(t[1]["text"], [t[1]["test"]], keys[t[0] % len(keys)])[0][0], enumerate(rows)))
        strict = list(ex.map(lambda t: snap(t[1]["text"], [t[1]["test"]], keys[t[0] % len(keys)], STRICT)[0][0], enumerate(rows)))
    for d, a2, s2 in zip(rows, again, strict):
        d["again"], d["strict"] = a2, s2
    counted = [d for d in rows if d["side"] == "counted"]
    other = [d for d in rows if d["side"] != "counted"]
    true = sum(d["votes"][0] for d in counted)
    print(f"{len(counted)} counted reviews the judges settled, {true} right ({true / len(counted):.0%}); {len(other)} uncounted, {sum(d['votes'][0] for d in other)} of them should count")
    rules = {"as counted now": lambda d: True,
             "first look at least 0.9": lambda d: d["snap"] >= 0.9,
             "second look alone at least 0.8": lambda d: d["again"] >= 0.8,
             "strict look agrees": lambda d: d["strict"] >= 0.5,
             "strict look at least 0.7": lambda d: d["strict"] >= 0.7,
             "strict look at least 0.8": lambda d: d["strict"] >= 0.8,
             "strict look at least 0.9": lambda d: d["strict"] >= 0.9,
             "average of first and strict at least 0.8": lambda d: (d["snap"] + d["strict"]) / 2 >= 0.8,
             "average of first and strict at least 0.9": lambda d: (d["snap"] + d["strict"]) / 2 >= 0.9,
             "average of all three at least 0.8": lambda d: (d["snap"] + d["again"] + d["strict"]) / 3 >= 0.8,
             "average of all three at least 0.9": lambda d: (d["snap"] + d["again"] + d["strict"]) / 3 >= 0.9}
    for name, keep in rules.items():
        k = [d for d in counted if keep(d)]
        right = sum(d["votes"][0] for d in k)
        print(f"  {name:<44} keeps {len(k):>3}, right {right:>3} ({right / max(1, len(k)):.0%}), true ones kept {right / true:.0%}")
    print("uncounted reviews a strict look would add:", sum(1 for d in other if d["strict"] >= 0.5), "of which right", sum(d["votes"][0] for d in other if d["strict"] >= 0.5))
    for m in sys.argv[1:]:  # the same rules market by market, to see whether one holds everywhere
        mine = [d for d in counted if d["market"] == m]
        line = [f"{name}: {sum(d['votes'][0] for d in mine if keep(d))} of {sum(1 for d in mine if keep(d))}" for name, keep in rules.items() if name in ("as counted now", "strict look at least 0.7", "strict look at least 0.9", "average of all three at least 0.9")]
        print(f"  {m}: " + " | ".join(line))
    (DATA / f"experiments/doublecheck_{'_'.join(sys.argv[1:])}.json").write_text(json.dumps([{k: v for k, v in d.items() if k != "text"} for d in rows]))
