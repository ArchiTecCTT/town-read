"""Savant's first take on a question: one sentence and three things, each with one quote, from the same whole-market prompt.

It comes back in well under a minute when the market's prompt is cached, and is shown while the full answer is read, counted and
corrected. It is never stored as the answer and carries no counts: its quotes are checked like any other, and a point whose quote
does not hold is left out.

  python -m townread.first manila "What do reviewers say about prices and bills?" [--key 1]
"""
import argparse, json

from . import market_dir
from .ask import INTRO, _arr, _obj, _s, savant
from .verify import check_answer

RULES = ("\n\nGive a first, brief answer to the question below using only these reviews. Do not survey everything: answer from what stands out.\n"
         "- headline: the answer in one plain sentence.\n"
         "- points: the three main things, each a short title and one quote copied exactly, character for character, from one review, "
         "with that review's id.\n\nQuestion: ")
SCHEMA = _obj({"headline": _s, "points": _arr(_obj({"title": _s, "review_id": _s, "quote": _s}))})


def checked(raw: dict, index: dict) -> dict:
    """The take as the page shows it: at most three points, each with its one quote found word for word in a review."""
    take = {"headline": raw["headline"], "points": [{"title": p["title"], "evidence": [{"review_id": p["review_id"], "quote": p["quote"]}]}
                                                     for p in raw["points"][:3]]}
    check_answer(take, index)
    take["points"] = [{"title": p["title"], "evidence": p["evidence"]} for p in take["points"] if p["evidence"]]
    return take


def first_take(market: str, question: str, key: int | None = None, corpus: str | None = None, index: dict | None = None) -> dict:
    home = market_dir(market)
    raw, usage, seconds, _ = savant(INTRO + (corpus or (home / "corpus.txt").read_text()) + RULES + question, SCHEMA, "low", key, cache_key=f"townread-{market}")
    return checked(raw, index or json.loads((home / "index.json").read_text())) | {"seconds": seconds, "usage": usage}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("question"); ap.add_argument("--key", type=int)
    a = ap.parse_args()
    print(json.dumps(first_take(a.market, a.question, a.key), ensure_ascii=False, indent=1))
