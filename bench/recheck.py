"""Second opinion for the reach benchmark: where Savant's whole-market read and Snap's review-by-review pass disagree,
Savant re-reads just those reviews, a few at a time, and decides.

  python -m bench.recheck     # writes data/experiments/reach_recheck.json
"""
import concurrent.futures as cf, json

from townread import market_dir
from townread.ask import key_numbers, savant

from .reach import CLAIM, EXP, flags

_obj = lambda p: {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"reviews": {"type": "array", "items": _obj({"review_id": {"type": "string"}, "meets": {"type": "boolean"}})}})


def decide(batch, index, key):
    content = (f"Test: {CLAIM}\n\nFor each customer review below, decide whether the review itself meets the test. Reviews are in English, Tagalog or a mix.\n\n"
               + "\n".join(f"[{i}] {index[i]['text']}" for i in batch))
    out, *_ = savant(content, SCHEMA, effort="low", key=key)
    return {r["review_id"].strip("[]"): r["meets"] for r in out["reviews"] if r["review_id"].strip("[]") in batch}


if __name__ == "__main__":
    index = json.loads((market_dir("manila") / "index.json").read_text())
    reads = set().union(*(flags(json.loads((EXP / "recall" / f"{n}.json").read_text()), index) for n in ("end-1", "end-3", "first-1", "first-2", "end-max")))
    snap = {i for i, p in json.loads((EXP / "snap_sweep_manila.json").read_text()).items() if p >= 0.5}
    disputed = sorted(reads ^ snap)
    batches = [disputed[i:i + 10] for i in range(0, len(disputed), 10)]
    keys = key_numbers() or [None]
    verdicts = {}
    with cf.ThreadPoolExecutor(10) as ex:
        for v in ex.map(lambda t: decide(t[1], index, keys[t[0] % len(keys)]), enumerate(batches)):
            verdicts |= v
    (EXP / "reach_recheck.json").write_text(json.dumps(verdicts))
    print(f"{len(disputed)} reviews flagged by only one of the two | Savant, re-reading them alone, says yes to {sum(verdicts.values())} and no to {len(verdicts) - sum(verdicts.values())}"
          f" | no verdict returned for {len(disputed) - len(verdicts)}")
