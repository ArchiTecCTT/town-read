"""Does it need the whole market? Ranking cities on a finding, from all of the market or from a slice of it.

Snap has counted, review by review, how often each finding is said in each city, so the true order of the cities is known.
Savant is asked to put the cities in order for each of a set of findings, without the counts, from
- the whole market in one prompt,
- a slice of 200K or 1M tokens made of the reviews a search finds closest to the findings (what a retrieval pipeline feeds a
  smaller model),
- a random slice of the same sizes.
Each ordering is scored by the share of city pairs it puts the right way round, counting only pairs whose true rates differ by
half again or more. A coin toss scores 50%.

  uv run --with numpy python -m bench.rank sea        # needs SUBQ_API_KEY and OPENAI_API_KEY, and bench/retrieval.py's embeddings
"""
import concurrent.futures as cf, glob, itertools, json, random, sys

import numpy as np

from townread import DATA, market_dir
from townread.ask import INTRO, key_numbers, savant
from townread.standing import findings

from .retrieval import embed, vectors

CLEAR = 1.5     # two cities are compared only where one's rate is at least this many times the other's
STATEMENTS = 16

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
SCHEMA = _obj({"rankings": {"type": "array", "items": _obj({"number": {"type": "integer"}, "cities": {"type": "array", "items": _s}})}})


def statements(market: str, index: dict) -> list[dict]:
    """Findings counted across every city whose rates differ clearly between cities, largest first, each with its true rate per city."""
    d = market_dir(market)
    answers = [json.loads(open(f).read()) for f in sorted(glob.glob(str(d / "answers" / "*.json")))]
    answers = [a for a in answers if a["points"] and all("support_strict" in p for p in a["points"])]
    per_city: dict[str, int] = {}
    for r in index.values():
        per_city[r["city"]] = per_city.get(r["city"], 0) + 1
    out = []
    for f in findings(answers, index):
        if f["city"] or len(f["passed"]) < 150 or not f["title"].startswith("Reviewers say "):
            continue
        hits = {c: 0 for c in per_city}
        for i in f["passed"]:
            hits[index[i]["city"]] += 1
        rate = {c: hits[c] / per_city[c] for c in per_city}
        if max(rate.values()) >= 2 * max(min(rate.values()), 1e-9):
            out.append({"says": "The reviewer says " + f["title"][len("Reviewers say "):], "rate": rate, "reviews": len(f["passed"]), "passed": sorted(f["passed"])})
    return out[:STATEMENTS]


def slice_of(corpus: str, keep: set) -> str:
    """The prompt with only the reviews in `keep`, and only the businesses and cities that still have one."""
    out, city, business = [], None, None
    for line in corpus.split("\n"):
        if line.startswith("# "):
            city = line
        elif line.startswith("## "):
            business = line
        elif line.startswith("[C") and line[1:line.index("]")] in keep:
            if city:
                out += ["", city, ""]; city = None
            if business:
                out += ["", business]; business = None
            out.append(line)
    return "\n".join(out).strip() + "\n"


def score(ranking: list[str], rate: dict) -> tuple[int, int]:
    """(pairs in the right order, pairs compared) for one ordering, most said first."""
    place = {c: n for n, c in enumerate(ranking)}
    right = pairs = 0
    for a, b in itertools.combinations(rate, 2):
        hi, lo = (a, b) if rate[a] >= rate[b] else (b, a)
        if rate[hi] >= CLEAR * rate[lo] and hi in place and lo in place:
            pairs += 1; right += place[hi] < place[lo]
    return right, pairs


if __name__ == "__main__":
    market = sys.argv[1]
    d, home = market_dir(market), DATA / "experiments" / market
    index = {i: r for i, r in json.loads((d / "index.json").read_text()).items() if r.get("kind") != "site"}
    ids, corpus = sorted(index), (d / "corpus.txt").read_text()
    asked = statements(market, index)
    cities = sorted(asked[0]["rate"])
    tokens = max(json.loads(open(f).read())["usage"]["prompt_tokens"] for f in glob.glob(str(d / "answers" / "*.json")))
    cost = np.array([len(index[i]["text"]) * tokens / len(corpus) + 12 for i in ids])
    vecs, qs = vectors(market, ids, index), embed([s["says"] for s in asked])
    order = [list(np.argsort(-(vecs @ q))) for q in qs]

    def searched(budget: int) -> set:  # each finding in turn adds its next closest review until the window is full
        keep, spent, turn = set(), 0.0, [0] * len(asked)
        while spent < budget:
            for n in range(len(asked)):
                while order[n][turn[n]] in keep:
                    turn[n] += 1
                keep.add(order[n][turn[n]]); spent += cost[order[n][turn[n]]]
        return {ids[k] for k in keep}

    def sampled(budget: int, seed: int) -> set:
        rng, keep, spent = random.Random(seed), set(), 0.0
        for k in rng.sample(range(len(ids)), len(ids)):
            if spent >= budget:
                break
            keep.add(ids[k]); spent += cost[k]
        return keep

    question = ("\n\nFor each numbered statement below, put the cities in order: first the city where the largest share of the reviewers say it, last "
                "the city where the smallest share do. Judge by share of that city's reviews, not by number. Give every city exactly once per "
                f"statement, spelled as here: {', '.join(cities)}.\n\n" + "\n".join(f"{n}. {s['says']}" for n, s in enumerate(asked, 1)))
    variants = {"the whole market": corpus, "the whole market, again": corpus,
                "1M tokens found by search": slice_of(corpus, searched(1_000_000)), "1M tokens at random": slice_of(corpus, sampled(1_000_000, 1)),
                "200K tokens found by search": slice_of(corpus, searched(200_000)), "200K tokens at random": slice_of(corpus, sampled(200_000, 2)),
                "200K tokens at random, again": slice_of(corpus, sampled(200_000, 3))}
    keys = key_numbers() or [None]

    def run(job):
        n, (name, text) = job
        out, usage, seconds, _ = savant(INTRO + text + question, SCHEMA, "high", keys[n % len(keys)], cache_key=f"townread-{market}" if text is corpus else None)
        return name, out["rankings"], usage.get("prompt_tokens"), seconds

    with cf.ThreadPoolExecutor(len(variants)) as ex:
        results = list(ex.map(run, enumerate(variants.items())))
    print(f"{market}: {len(asked)} findings, {len(cities)} cities, true rates from Snap's counts over {len(ids):,} reviews\n")
    print(f"{'What Savant was shown':<32}{'tokens':>11}{'pairs right':>16}{'top city right':>16}{'time':>8}")
    saved = {"statements": asked, "results": {}}
    for name, rankings, read, seconds in results:
        right = pairs = top = 0
        for row in rankings:
            if 1 <= row["number"] <= len(asked):
                rate = asked[row["number"] - 1]["rate"]
                r, p = score(row["cities"], rate)
                right += r; pairs += p
                top += bool(row["cities"]) and row["cities"][0] == max(rate, key=rate.get)
        saved["results"][name] = {"tokens": read, "right": right, "pairs": pairs, "top": top, "seconds": seconds, "rankings": rankings}
        print(f"{name:<32}{read:>11,}{f'{right} of {pairs} ({right / max(1, pairs):.0%})':>16}{f'{top} of {len(asked)}':>16}{seconds:>7}s")
    (home / "rank.json").write_text(json.dumps(saved))
