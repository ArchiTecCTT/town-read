"""What is missing? The one question a search cannot help with, from the whole market and from slices of it.

Savant is asked for things that reviewers in one city almost never mention while the other cities bring them up. A claim
like that cannot be looked up: no search returns the reviews that do not say something. Each claim is then put to Snap,
which counts the thing in every review of every city. A claim holds when the thing is said at all (30 reviews or more),
the named city has the lowest rate of all, and that rate is at most a third of the middle rate of the other cities.

  uv run --with numpy python -m bench.absence sea      # needs SUBQ_API_KEY and OPENAI_API_KEY, and bench/retrieval.py's embeddings
"""
import concurrent.futures as cf, glob, json, random, statistics, sys

import numpy as np

from townread import DATA, market_dir
from townread.ask import INTRO, key_numbers, savant
from townread.audit import count_support

from .rank import slice_of
from .retrieval import embed, vectors

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"claims": {"type": "array", "items": _obj({"thing": _s, "test": _s, "city": _s})}})
ASK = ("\n\nName up to eight things that reviewers in one city almost never mention while reviewers in the other cities bring them up often. "
       "Give only things you are confident about. For each:\n- thing: a few words.\n- test: one sentence, starting with 'The reviewer says', "
       "stating the thing so that any single review can be checked against it. It must not name a city.\n- city: the city where it is "
       "missing, spelled exactly as its heading.")


def holds(by_city: dict, per_city: dict, city: str) -> bool:
    rate = {c: by_city.get(c, 0) / n for c, n in per_city.items()}
    others = [r for c, r in rate.items() if c != city]
    return city in rate and sum(by_city.values()) >= 30 and rate[city] <= min(others) and rate[city] <= statistics.median(others) / 3


if __name__ == "__main__":
    market = sys.argv[1]
    d, home = market_dir(market), DATA / "experiments" / market
    index = {i: r for i, r in json.loads((d / "index.json").read_text()).items() if r.get("kind") != "site"}
    ids, corpus = sorted(index), (d / "corpus.txt").read_text()
    per_city: dict[str, int] = {}
    for r in index.values():
        per_city[r["city"]] = per_city.get(r["city"], 0) + 1
    tokens = max(json.loads(open(f).read())["usage"]["prompt_tokens"] for f in glob.glob(str(d / "answers" / "*.json")))
    cost = np.array([len(index[i]["text"]) * tokens / len(corpus) + 12 for i in ids])
    near = np.argsort(-(vectors(market, ids, index) @ embed([ASK])[0]))

    def window(order, budget: int) -> str:
        keep = {ids[k] for k in order[:int(np.searchsorted(np.cumsum(cost[order]), budget))]}
        return slice_of(corpus, keep)

    shuffled = lambda seed: np.array(random.Random(seed).sample(range(len(ids)), len(ids)))
    variants = {"the whole market": corpus, "the whole market, again": corpus,
                "1M tokens at random": window(shuffled(1), 1_000_000), "1M tokens found by search": window(near, 1_000_000),
                "200K tokens at random": window(shuffled(2), 200_000), "200K tokens at random, again": window(shuffled(3), 200_000),
                "200K tokens found by search": window(near, 200_000)}
    keys = key_numbers() or [None]

    def run(job):
        n, (name, text) = job
        out, usage, seconds, _ = savant(INTRO + text + ASK, SCHEMA, "high", keys[n % len(keys)], cache_key=f"townread-{market}" if text is corpus else None)
        return name, out["claims"], usage.get("prompt_tokens")

    with cf.ThreadPoolExecutor(len(variants)) as ex:
        results = list(ex.map(run, enumerate(variants.items())))
    saved = {}
    print(f"{market}: {len(ids):,} reviews in {len(per_city)} cities\n")
    for name, claims, read in results:  # one count at a time: Snap's limit is per minute
        claims = [c for c in claims if c["city"] in per_city and c["test"].strip()]
        answer = {"points": [{"title": c["thing"], "detail": "", "test": c["test"], "evidence": [], "city": "", "business": ""} for c in claims]}
        if claims:
            count_support(answer, index)
        rows = [{"thing": c["thing"], "test": c["test"], "city": c["city"], "by_city": p["counted"]["by_city"], "holds": holds(p["counted"]["by_city"], per_city, c["city"])}
                for c, p in zip(claims, answer["points"])]
        saved[name] = {"tokens": read, "claims": rows}
        print(f"{name:<30}{read:>11,} tokens | {sum(r['holds'] for r in rows)} of {len(rows)} claims hold", flush=True)
        for r in rows:
            rate = " ".join(f"{c[:3]} {r['by_city'].get(c, 0) / n:.2%}" for c, n in sorted(per_city.items(), key=lambda x: -r["by_city"].get(x[0], 0) / x[1]))
            print(f"    {'holds' if r['holds'] else 'no   '} | missing in {r['city']:<17} | {r['thing'][:42]:<42} | {rate}", flush=True)
        (home / "absence.json").write_text(json.dumps(saved))
