"""Is a count fair across languages? A city's share is only comparable with another's if Snap catches the same part of
what is said in each.

For a few findings counted over a market of several cities, and for every city: two judges (Claude Sonnet 5.5 and
Claude Opus 5.5) read a sample of the reviews Snap counted there, and the uncounted reviews of that city that a search
finds closest to the finding, which is where a missed review would be. If Snap were blind in one language, that city
would show many near misses that the judges say should count.

  uv run --with numpy python -m bench.fair sea 0 1 7 14     # statement numbers from bench/rank.py; needs ANTHROPIC_API_KEY and OPENAI_API_KEY
"""
import concurrent.futures as cf, json, random, sys

import numpy as np

from townread import DATA, market_dir

from .gold import JUDGES, judge
from .rank import statements
from .retrieval import embed, vectors

COUNTED, NEAR = 15, 25

if __name__ == "__main__":
    market, picks = sys.argv[1], [int(n) for n in sys.argv[2:]]
    index = {i: r for i, r in json.loads((market_dir(market) / "index.json").read_text()).items() if r.get("kind") != "site"}
    ids = sorted(index)
    asked = [statements(market, index)[n] for n in picks]
    vecs, qs = vectors(market, ids, index), embed([s["says"] for s in asked])
    cities, rng, rows = sorted({r["city"] for r in index.values()}), random.Random(5), []
    for s, q in zip(asked, qs):
        passed, near = set(s["passed"]), np.argsort(-(vecs @ q))
        for c in cities:
            mine = sorted(i for i in passed if index[i]["city"] == c)
            rows += [(s["says"], c, "counted", i) for i in rng.sample(mine, min(COUNTED, len(mine)))]
            rows += [(s["says"], c, "near miss", i) for i in [ids[k] for k in near if ids[k] not in passed and index[ids[k]]["city"] == c][:NEAR]]
    with cf.ThreadPoolExecutor(16) as ex:
        votes = list(ex.map(lambda r: [judge(m, index[r[3]]["text"], r[0]) for m in JUDGES], rows))
    out = {}
    for s in asked:
        print(f"\n{s['says']}")
        print(f"  {'city':<18}{'share shown':>12}{'counted and right':>20}{'near misses that should count':>32}")
        for c in cities:
            cell = {}
            for side in ("counted", "near miss"):
                v = [v for r, v in zip(rows, votes) if r[:3] == (s["says"], c, side) and len(set(v)) == 1]
                cell[side] = [sum(x[0] for x in v), len(v)]
            out.setdefault(s["says"], {})[c] = cell | {"rate": s["rate"][c]}
            print(f"  {c:<18}{s['rate'][c]:>12.1%}{f'{cell['counted'][0]} of {cell['counted'][1]}':>20}{f'{cell['near miss'][0]} of {cell['near miss'][1]}':>32}")
    print("\nAll findings together:")
    for c in cities:
        a = [sum(out[s][c][side][k] for s in out) for side in ("counted", "near miss") for k in (0, 1)]
        print(f"  {c:<18} counted and right {a[0]} of {a[1]} ({a[0] / max(1, a[1]):.0%}) | near misses that should count {a[2]} of {a[3]} ({a[2] / max(1, a[3]):.0%})")
    (DATA / "experiments" / market / "fair.json").write_text(json.dumps(out))
