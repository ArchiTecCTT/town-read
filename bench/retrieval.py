"""Would a search have found it? What a model with a smaller window would have been given.

A pipeline built on a small-context model cannot read a whole market. It searches for the reviews closest to the question and
reads only those. This script runs that search with a strong multilingual embedding model (OpenAI text-embedding-3-large) and
checks every stored answer of a market: of the reviews Savant quoted, of the reviews counted under its points, and of the
points themselves, how much lies inside what a window of 128K, 200K or 1M tokens could hold?

  uv run --with numpy python -m bench.retrieval sea world manila    # needs OPENAI_API_KEY; embeddings are kept in data/experiments/<market>/
"""
import concurrent.futures as cf, glob, json, os, sys, time, urllib.error, urllib.request

import numpy as np

from townread import DATA, market_dir
from townread.standing import MIN_REVIEWS

MODEL, DIMS = "text-embedding-3-large", 256
WINDOWS = {"128K": 128_000, "200K": 200_000, "1M": 1_000_000}


def embed(texts: list[str]) -> np.ndarray:
    body = json.dumps({"model": MODEL, "input": [t[:6000] or " " for t in texts], "dimensions": DIMS}).encode()
    req = urllib.request.Request("https://api.openai.com/v1/embeddings", data=body, method="POST",
                                 headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
    for attempt in range(30):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return np.array([d["embedding"] for d in json.loads(r.read())["data"]], dtype=np.float32)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == 29 or (isinstance(e, urllib.error.HTTPError) and e.code not in (429, 500, 502, 503)):
                raise
            time.sleep(20)  # the account allows a million tokens a minute: wait for the minute to turn


def vectors(market: str, ids: list[str], index: dict) -> np.ndarray:
    """One vector per review, in the order of `ids`, fetched once and kept."""
    home = DATA / "experiments" / market
    home.mkdir(parents=True, exist_ok=True)
    path = home / "embeddings.npy"
    if path.exists() and json.loads((home / "embeddings_ids.json").read_text()) == ids:
        return np.load(path)
    groups = [ids[n:n + 400] for n in range(0, len(ids), 400)]
    with cf.ThreadPoolExecutor(2) as ex:
        out = np.vstack(list(ex.map(lambda g: embed([index[i]["text"] for i in g]), groups)))
    np.save(path, out); (home / "embeddings_ids.json").write_text(json.dumps(ids))
    return out


def run(market: str) -> dict:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    ids = sorted(i for i in index if index[i].get("kind") != "site")
    answers = [json.loads(open(f).read()) for f in sorted(glob.glob(str(d / "answers" / "*.json")))]
    answers = [a for a in answers if a["points"] and all("support_strict" in p for p in a["points"])]
    vecs = vectors(market, ids, index)
    prompt_tokens = max(a["usage"]["prompt_tokens"] for a in answers)
    per_char = prompt_tokens / len((d / "corpus.txt").read_text())
    cost = np.array([len(index[i]["text"]) * per_char + 12 for i in ids])  # a review's share of the prompt, with its id and date
    asked = embed([a["question"] for a in answers])
    place = {i: n for n, i in enumerate(ids)}
    total = {w: {"quotes": [0, 0], "counted": [0, 0], "points": [0, 0], "reviews": 0} for w in WINDOWS}
    for a, q in zip(answers, asked):
        order = np.argsort(-(vecs @ q))
        spent = np.cumsum(cost[order])
        for w, budget in WINDOWS.items():
            inside = np.zeros(len(ids), dtype=bool)
            inside[order[:int(np.searchsorted(spent, budget))]] = True
            t = total[w]
            t["reviews"] += int(inside.sum())
            for p in a["points"]:
                quoted = [place[e["review_id"]] for e in p["evidence"] if e["review_id"] in place]
                counted = [place[i] for i in p["support_checked"]]
                t["quotes"][0] += int(inside[quoted].sum()); t["quotes"][1] += len(quoted)
                t["counted"][0] += int(inside[counted].sum()); t["counted"][1] += len(counted)
                if len(counted) >= MIN_REVIEWS:
                    t["points"][0] += int(inside[counted].sum()) >= MIN_REVIEWS; t["points"][1] += 1
    share = lambda pair: f"{pair[0]:,} of {pair[1]:,} ({pair[0] / max(1, pair[1]):.0%})"
    print(f"\n{market}: {len(ids):,} reviews, {prompt_tokens:,} tokens in the whole prompt, {len(answers)} answers")
    for w, t in total.items():
        print(f"  a {w} window holds about {t['reviews'] // len(answers):,} reviews ({t['reviews'] / len(answers) / len(ids):.0%} of the market) | of the quotes Savant used: {share(t['quotes'])}"
              f" | of the reviews counted under its points: {share(t['counted'])} | points left with at least {MIN_REVIEWS} of their reviews: {share(t['points'])}")
    return {"reviews": len(ids), "tokens": prompt_tokens, "answers": len(answers), "windows": total}


if __name__ == "__main__":
    out = {m: run(m) for m in sys.argv[1:]}
    (DATA / "experiments" / "retrieval.json").write_text(json.dumps(out))
