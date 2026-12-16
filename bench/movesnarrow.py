"""Does finding who takes whose customers need the whole market in the prompt, or only the reviews Snap picked?

  python -m bench.movesnarrow bangkok [--key 2] [--runs 2]

Savant gets the same instructions and the same list of reviews Snap picked as likely to tell of a move. In one read the text is
the whole market. In the others it holds only the picked reviews under their businesses' headings (every business's name, city
and rating is still there). Every list goes through the same checks. If the whole market mattered, the whole read would keep
more moves, and above all more of the ones where the reviewer names a person or a place instead of the business.

It does not: across nine cities the whole market gave 237 moves and the picked reviews alone 265 and 250, and with six cities in
one prompt 23 against 94 and 57. So the product reads the picked reviews (`townread/moves.py`).
"""
import argparse, json

from townread import market_dir
from townread.ask import INTRO, cost_usd, savant
from townread.audit import THRESHOLD
from townread.corpus import put
from townread.moves import RULES, SCHEMA, candidates, narrow, settle


def run(market: str, key: int | None, runs: int):
    d, out = market_dir(market), market_dir(market).parent.parent / "experiments" / market
    out.mkdir(parents=True, exist_ok=True)
    index = json.loads((d / "index.json").read_text())
    names = {r["cid"]: r["clinic"] for r in index.values()}
    likely = sorted(i for i, p in candidates(market, index).items() if p >= THRESHOLD)
    same, corpus, rows = lambda m: (m["review_id"], m["from"], m["to"]), (d / "corpus.txt").read_text(), []

    def read(path, name, text):
        if not path.exists():
            got, usage, seconds, _ = savant(text, SCHEMA, "high", key)
            kept, dropped = settle(got["moves"], index, names)
            put(path, json.dumps({"read": name, "tokens": usage["prompt_tokens"], "listed": len(got["moves"]), "moves": kept, "seconds": seconds,
                                  "cost_usd": cost_usd(usage), "dropped": {k: v for k, v in dropped.items() if v}}, ensure_ascii=False))
        r = json.loads(path.read_text())
        return r if "read" in r else {"read": name, "tokens": r["stats"]["usage"]["prompt_tokens"], "listed": r["stats"]["listed"], "moves": r["moves"],
                                      "seconds": r["stats"]["seconds"]}  # a whole read kept from before the product read only the picked reviews

    rows.append(read(out / "moves-whole.json", "whole market", INTRO + corpus + RULES + ", ".join(likely)))
    text = INTRO + narrow(corpus, set(likely)) + RULES + ", ".join(likely)
    for n in range(runs):
        rows.append(read(out / f"moves-narrow-{n + 1}.json", f"picked reviews only, read {n + 1}", text))
    base = {same(m) for m in rows[0]["moves"]}
    print(f"{market}: {len(index):,} reviews, Snap picked {len(likely):,}")
    for r in rows:
        via, mine = [sum(m["via"] == v for m in r["moves"]) for v in ("name", "link", "snap")], {same(m) for m in r["moves"]}
        print(f"  {r['read']:<32} {r['tokens']:>9,} tokens {r['seconds']:>5} s | listed {r['listed']:>3} | kept {len(r['moves']):>3} "
              f"(name {via[0]}, second quote {via[1]}, Snap {via[2]}) | also in the whole read {len(mine & base):>3} | not in it {len(mine - base):>3}")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("market"); ap.add_argument("--key", type=int); ap.add_argument("--runs", type=int, default=1)
    a = ap.parse_args()
    run(a.market, a.key, a.runs)
