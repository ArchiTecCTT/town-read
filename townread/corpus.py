"""Turn scraped reviews into the one prompt Savant reads, and the index the page and the quote check use.

  python -m townread.corpus manila --kind "Veterinary clinics" --city "Metro Manila"
  python -m townread.corpus world --kind "Veterinary clinics" --city "Five cities" --from manila,singapore,dubai,london,sydney --budget 3200000

A market built --from others reads their businesses together in one prompt. Reviewers' names, profile links and
photos are left out: only the business, the rating, the month and the text go in.
"""
import argparse, datetime, json, re

from . import market_dir

CHARS_PER_TOKEN = 4  # measured on the first market: 2,585,860 characters were 638,000 tokens


def business_block(place, reviews, city):
    """One business as (header without its id, [review lines without ids], [index rows])."""
    rs = [r for r in reviews.values() if (r.get("description") or "").strip()]
    rs.sort(key=lambda r: -int(r.get("review_timestamp") or 0))
    where = ", ".join(dict.fromkeys(x for x in (place.get("city"), city) if x))
    head = f"{place['title']} | {where} | Google rating {place.get('rating')} from {place.get('number_of_reviews')} reviews | {len(rs)} reviews with text below"
    rows = []
    for r in rs:
        ts = int(r.get("review_timestamp") or 0)
        when = datetime.datetime.fromtimestamp(ts / 1e6, datetime.UTC).strftime("%Y-%m") if ts else "?"
        rows.append({"clinic": place["title"], "city": city, "rating": r.get("rating"), "when": when, "text": re.sub(r"\s+", " ", r["description"]).strip()})
    return head, rows


def size(head, rows):
    return len(head) + 12 + sum(len(r["text"]) + 40 for r in rows)


def build(sources, budget_tokens=None):
    """sources: [(city, places, reviews by place id)], places best first. Returns (corpus text, index).

    With a budget, businesses are taken from each city in turn, best first, until the next one would not fit, so
    every city gets a fair share. The text is then written city by city.
    """
    blocks = [[business_block(p, reviews.get(p["place_id"], {}), city) for p in places] for city, places, reviews in sources]
    blocks = [[b for b in bs if b[1]] for bs in blocks]
    taken = [0] * len(blocks)
    if budget_tokens is None:
        taken = [len(bs) for bs in blocks]
    else:
        left, open_ = budget_tokens * CHARS_PER_TOKEN, [bool(bs) for bs in blocks]
        while any(open_):
            for i, bs in enumerate(blocks):
                if not open_[i]:
                    continue
                cost = size(*bs[taken[i]])
                if cost > left:
                    open_ = [False] * len(blocks)  # stop everywhere: no city gets ahead of the others
                    break
                left -= cost; taken[i] += 1
                open_[i] = taken[i] < len(bs)
    total = sum(taken)
    width = 3 if total <= 999 else 4
    lines, index, n = [], {}, 0
    for (city, _, _), bs, k in zip(sources, blocks, taken):
        if len(sources) > 1 and k:
            lines.append(f"\n# {city}")
        for head, rows in bs[:k]:
            n += 1
            cid = f"C{n:0{width}d}"
            lines.append(f"\n## {cid} | {head}")
            for j, row in enumerate(rows, 1):
                rid = f"{cid}-R{j:02d}"
                index[rid] = {"cid": cid, **row}
                lines.append(f"[{rid}] {row['rating']} stars, {row['when']}: {row['text']}")
    return "\n".join(lines), index


def load_raw(slug):
    d = market_dir(slug)
    return json.loads((d / "raw/places.json").read_text()), json.loads((d / "raw/reviews.json").read_text())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("--kind", required=True); ap.add_argument("--city", required=True)
    ap.add_argument("--from", dest="sources", help="build from these markets' scrapes, comma separated"); ap.add_argument("--budget", type=int)
    a = ap.parse_args()
    if a.sources:
        sources = []
        for slug in a.sources.split(","):
            meta = json.loads((market_dir(slug) / "meta.json").read_text())
            sources.append((meta["city"], *load_raw(slug)))
    else:
        sources = [(a.city, *load_raw(a.market))]
    corpus, index = build(sources, a.budget)
    d = market_dir(a.market); d.mkdir(parents=True, exist_ok=True); (d / "answers").mkdir(exist_ok=True)
    (d / "corpus.txt").write_text(corpus)
    (d / "index.json").write_text(json.dumps(index, ensure_ascii=False))
    cities = {}
    for v in index.values():
        cities.setdefault(v["city"], set()).add(v["cid"])
    (d / "meta.json").write_text(json.dumps({"kind": a.kind, "city": a.city, "businesses": sum(map(len, cities.values())), "reviews": len(index),
                                             "tokens_estimate": len(corpus) // CHARS_PER_TOKEN, "cities": {c: len(s) for c, s in cities.items()}}))
    print(f"{a.market}: {sum(map(len, cities.values()))} businesses, {len(index)} reviews with text, about {len(corpus) // CHARS_PER_TOKEN:,} tokens", {c: len(s) for c, s in cities.items()})
