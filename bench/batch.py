"""Does Snap stay as accurate when it reads several reviews in one call? Fewer calls would make a count several times faster.

  python -m bench.batch 4 8 16     # needs SUBQ_API_KEY; scores each batch size against the reach answer key
"""
import concurrent.futures as cf, json, sys, time

from townread import market_dir
from townread.ask import key_numbers
from townread.audit import SNAP_PRICE, THRESHOLD, snap_many

from .reach import CLAIM, EXP

if __name__ == "__main__":
    index = json.loads((market_dir("manila") / "index.json").read_text())
    gold = json.loads((EXP / "reach_gold.json").read_text()); yes, disputed = set(gold["yes"]), set(gold["disputed"])
    single = json.loads((EXP / "snap_sweep_manila.json").read_text())
    ids, keys, out = sorted(index), key_numbers() or [None], {}
    one = {i for i in ids if single[i] >= THRESHOLD} - disputed
    print(f"one review a call: flagged {len(one)}, right {len(one & yes)}, precision {len(one & yes) / len(one):.0%}, found {len(one & yes)} of {len(yes)}")
    for size in map(int, sys.argv[1:]):
        groups = [ids[n:n + size] for n in range(0, len(ids), size)]
        started = time.time()
        with cf.ThreadPoolExecutor(40) as ex:
            got = list(ex.map(lambda g: snap_many([index[i]["text"] for i in g[1]], [CLAIM], keys[g[0] % len(keys)]), enumerate(groups)))
        probs = {i: p[0] for g, (rows, _) in zip(groups, got) for i, p in zip(g, rows)}
        tokens = sum(t for _, t in got)
        flagged = {i for i in ids if probs[i] >= THRESHOLD} - disputed
        out[size] = probs
        print(f"{size} reviews a call: flagged {len(flagged)}, right {len(flagged & yes)}, precision {len(flagged & yes) / max(1, len(flagged)):.0%}, "
              f"found {len(flagged & yes)} of {len(yes)} | {len(groups)} calls, {round(time.time() - started)} s, {tokens:,} tokens, ${tokens * SNAP_PRICE / 1e6:.3f}")
    (EXP / "snap_batch.json").write_text(json.dumps(out))
