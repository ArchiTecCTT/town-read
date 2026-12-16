"""Build the answer key for the reach benchmark.

Every review that any method flagged goes into one pool, with a random sample of reviews nobody flagged. Two judges
(Claude Sonnet 5.5 and Claude Opus 5.5) each read every pooled review on its own and answer yes or no. A review is
a true complaint only when both say yes; where they disagree it is left out of the scoring.

  python -m bench.gold        # needs ANTHROPIC_API_KEY; writes data/experiments/reach_gold.json
"""
import concurrent.futures as cf, json, os, random, re, urllib.request

from townread import DATA, market_dir

from .reach import CLAIM, methods

JUDGES = ["claude-sonnet-5-5", "claude-opus-5-5"]
SAMPLE = 400


def judge(model, text, claim=CLAIM):
    # Room to think: Opus reasons before it answers, and a tight limit would cut it off before the word.
    body = {"model": model, "max_tokens": 2000, "messages": [{"role": "user", "content":
            f"Claim: {claim}\n\nDoes the customer review below meet this claim? End your reply with a last line in exactly this form: ANSWER: YES or ANSWER: NO\n\nReview: {text}"}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(), method="POST",
                                 headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
                said = re.findall(r"ANSWER:\W*(YES|NO)\b", "".join(b.get("text", "") for b in d["content"]).upper())
                if d["stop_reason"] != "end_turn" or not said:
                    raise ValueError(f"{model} gave no clear answer")
                return said[-1] == "YES"
        except Exception:
            if attempt == 4:
                raise


if __name__ == "__main__":
    index = json.loads((market_dir("manila") / "index.json").read_text())
    pool = set().union(*methods(index).values())
    random.seed(11)
    sample = set(random.sample(sorted(set(index) - pool), SAMPLE))
    ids = sorted(pool | sample)
    votes = {}
    for model in JUDGES:
        with cf.ThreadPoolExecutor(16) as ex:
            votes[model] = dict(zip(ids, ex.map(lambda i: judge(model, index[i]["text"]), ids)))
    both = [i for i in ids if all(votes[m][i] for m in JUDGES)]
    split = [i for i in ids if len({votes[m][i] for m in JUDGES}) == 2]
    (DATA / "experiments/reach_gold.json").write_text(json.dumps({"pool": sorted(pool), "sample": sorted(sample), "yes": both, "disputed": split, "votes": votes}))
    print(f"pool {len(pool)} + random sample {len(sample)} | both judges yes {len(both)} | judges disagree {len(split)} | "
          f"yes inside the random sample {len(set(both) & sample)} of {len(sample)}")
