"""The reach benchmark again on another market, to see whether the method holds outside the one it was tuned on.

  python -m bench.second jakarta      # needs ANTHROPIC_API_KEY, the market's reach.json (python -m townread.outreach) and
                                      # Savant's exhaustive reads in data/experiments/<market>/recall/

The answer key is built the same way as bench/gold.py: every review any method flags (Snap from 0.2 up, so the rule
that mixes the two models can be scored), plus 400 reviews nobody flagged, each read alone by two judges.
"""
import concurrent.futures as cf, glob, json, random, sys

from townread import DATA, market_dir
from townread.ask import key_numbers
from townread.audit import STRICT, SURE, TWICE, snap as ask_snap
from townread.outreach import CLAIM

from .reach import flags


def two_looks(first: dict, index: dict, path) -> set:
    """What the product counts: reviews Snap is sure of at first, and that pass its second, stricter look too. The second look is kept in `path`."""
    if not path.exists():
        ids, keys = sorted(i for i, p in first.items() if p >= SURE), key_numbers() or [None]
        with cf.ThreadPoolExecutor(40) as ex:
            looks = list(ex.map(lambda t: ask_snap(index[t[1]]["text"], [CLAIM], keys[t[0] % len(keys)], STRICT)[0][0], enumerate(ids)))
        path.write_text(json.dumps(dict(zip(ids, looks))))
    second = json.loads(path.read_text())
    return {i for i, p in second.items() if p >= TWICE}

if __name__ == "__main__":
    from .gold import JUDGES, SAMPLE, judge
    market = sys.argv[1]
    home = DATA / "experiments" / market
    index = json.loads((market_dir(market) / "index.json").read_text())
    snap = json.loads((market_dir(market) / "reach.json").read_text())
    reads = [flags(json.loads(open(f).read()), index) for f in sorted(glob.glob(str(home / "recall" / "*.json")))]
    gold_path = home / "gold.json"
    if gold_path.exists():
        gold = json.loads(gold_path.read_text())
    else:
        pool = set().union(*reads) | {i for i, p in snap.items() if p >= 0.2}
        random.seed(11)
        sample = set(random.sample(sorted(set(snap) - pool), SAMPLE))
        ids = sorted(pool | sample)
        votes = {}
        for model in JUDGES:
            with cf.ThreadPoolExecutor(16) as ex:
                votes[model] = dict(zip(ids, ex.map(lambda i: judge(model, index[i]["text"]), ids)))
        gold = {"pool": sorted(pool), "sample": sorted(sample), "votes": votes,
                "yes": [i for i in ids if all(votes[m][i] for m in JUDGES)], "disputed": [i for i in ids if len({votes[m][i] for m in JUDGES}) == 2]}
        gold_path.write_text(json.dumps(gold))
    yes, disputed = set(gold["yes"]), set(gold["disputed"])
    in_sample = len(set(gold["sample"]) & yes)
    print(f"{market}: {len(snap):,} reviews | answer key: {len(yes)} complaints both judges confirm, {len(disputed)} disputed and left out | "
          f"{in_sample} of the {len(gold['sample'])} unflagged reviews sampled were complaints")
    sure = {i for i, p in snap.items() if p >= 0.5}
    methods = {"Savant, one read": reads[0]} if reads else {}
    if len(reads) > 1:
        methods["Savant, two reads merged"] = reads[0] | reads[1]
    methods["Snap reads every review"] = sure
    methods["Snap reads every review, then each one it flags again, strictly"] = two_looks(snap, index, home / "reach_strict.json")
    if reads:
        both = set().union(*reads[:1])
        methods["Savant, one read, merged with Snap"] = both | sure
        methods["Snap's yes, or a Savant flag Snap gives at least 0.2"] = sure | {i for i in both if snap.get(i, 0) >= 0.2}
    print(f"\n{'Method':<66} {'flagged':>7} {'right':>6} {'precision':>9} {'found':>16}")
    out = {}
    for name, got in methods.items():
        got = got - disputed
        right = len(got & yes)
        out[name] = {"flagged": len(got), "right": right}
        print(f"{name:<66} {len(got):>7} {right:>6} {right / max(1, len(got)):>9.0%} {f'{right} of {len(yes)} ({right / max(1, len(yes)):.0%})':>16}")
    (home / "results.json").write_text(json.dumps({"key": len(yes), "disputed": len(disputed), "in_sample": in_sample, "methods": out}))
