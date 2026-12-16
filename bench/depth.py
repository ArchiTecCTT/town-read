"""Does Savant use the whole window, or mostly its ends?

The prompt of a market is cut into ten stretches of equal length. For each stretch this prints
- how many of the quotes Savant cited sit there, and how many of those were in the cited review word for word as cited,
- for the reach benchmark, how many of the answer key's complaints sit there and how many one read found,
- for the briefs, how many of the businesses there got a brief with a quote that checks out.
No model is called: it reads what is already on disk.

  python -m bench.depth sea world manila
"""
import glob, json, re, sys

from townread import DATA, market_dir
from townread.verify import resolver

from .reach import flags

TENTHS = 10


def depths(market: str) -> tuple[dict, dict]:
    """review id -> which tenth of the prompt it sits in (0 is the start), and business id -> the same for its first review."""
    d = market_dir(market)
    corpus, index = (d / "corpus.txt").read_text(), json.loads((d / "index.json").read_text())
    at = {m[1]: min(TENTHS - 1, m.start() * TENTHS // len(corpus)) for m in re.finditer(r"^\[(C\d+-[RW]\d+)\]", corpus, re.M) if m[1] in index}
    first: dict[str, int] = {}
    for i in sorted(index):
        first.setdefault(index[i]["cid"], at[i])
    return at, first


def row(label: str, cells: list) -> str:
    return f"  {label:<44}" + "".join(f"{c:>9}" for c in cells)


def report(market: str) -> dict:
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    at, first = depths(market)
    resolve = resolver(index)
    cited, exact = [0] * TENTHS, [0] * TENTHS
    for f in glob.glob(str(d / "answers" / "*.json")):
        for p in json.loads(open(f).read())["points"]:
            for e in p.get("evidence", []) + p.get("dropped", []):
                where = resolve(e.get("cited_as") or e["review_id"])
                if where in at:  # a made-up id sits nowhere
                    cited[at[where]] += 1
                    exact[at[where]] += bool(e.get("exact")) and "cited_as" not in e
    meta = json.loads((d / "meta.json").read_text())
    print(f"\n{market}: {meta['businesses']} businesses, {len(index):,} reviews and passages; each column is a tenth of the prompt, from its start to its end")
    print(row("", [f"{n + 1}" for n in range(TENTHS)]))
    print(row("reviews in this stretch", [sum(1 for v in at.values() if v == n) for n in range(TENTHS)]))
    print(row("quotes Savant cited from it", cited))
    print(row("of those, word for word as cited", [f"{e / c:.0%}" if c else "-" for e, c in zip(exact, cited)]))
    out = {"cited": cited, "exact": exact}
    home = DATA / "experiments" / market
    gold, reads = home / "gold.json", sorted(glob.glob(str(home / "recall" / "*.json")))
    if market == "manila":
        gold, reads = DATA / "experiments" / "reach_gold.json", [str(DATA / "experiments" / "recall" / "end-1.json")]
    if gold.exists() and reads:
        yes = set(json.loads(gold.read_text())["yes"])
        found = flags(json.loads(open(reads[0]).read()), index) & yes
        have, got = [sum(1 for i in yes if at[i] == n) for n in range(TENTHS)], [sum(1 for i in found if at[i] == n) for n in range(TENTHS)]
        print(row("complaints in the answer key", have))
        print(row("of those, found by one read", [f"{g / h:.0%}" if h else "-" for g, h in zip(got, have)]))
        out |= {"key": have, "found": got}
    if (d / "briefs.json").exists():
        briefs = json.loads((d / "briefs.json").read_text())["briefs"]
        wrote = [sum(1 for c, b in briefs.items() if first.get(c) == n and b["evidence"]) for n in range(TENTHS)]
        print(row("businesses given a brief with a checked quote", wrote))
        out["briefs"] = wrote
    return out


if __name__ == "__main__":
    (DATA / "experiments" / "depth.json").write_text(json.dumps({m: report(m) for m in sys.argv[1:]}))
