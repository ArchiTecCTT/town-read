"""Turn scraped reviews into the one prompt Savant reads, and the index the page and the quote check use.

  python -m townread.corpus manila --kind "Veterinary clinics" --city "Metro Manila"
  python -m townread.corpus world --kind "Veterinary clinics" --city "Five cities" --from manila,singapore,dubai,london,sydney --budget 3200000
  python -m townread.corpus singapore-sites --kind "Veterinary clinics" --city "Singapore, with websites" --from singapore --sites

A market built --from others reads their businesses together in one prompt. Reviewers' names, profile links and
photos are left out: only the business, the rating, the month and the text go in. With --sites, passages from each
business's own website (fetched by townread.sites) go in next to its reviews.
"""
import argparse, datetime, json, os, re

from . import market_dir

CHARS_PER_TOKEN = 4  # measured on the first market: 2,585,860 characters were 638,000 tokens
SITE_NOTE = ("Some businesses below also have passages from their own website, with ids like [C001-W01]. Those are the business speaking about "
             "itself, not customers.\n")
PASSAGE, PASSAGES = 500, 14  # a website goes in as at most this many passages of about this many characters


def number(text, kind=float):
    m = re.search(r"\d+(?:[.,]\d+)?", str(text or "").replace(",", "") if kind is int else str(text or ""))
    return kind(m[0].replace(",", ".")) if m else None


def passages(text: str) -> list[str]:
    """A website's text cut at sentence ends into passages short enough to quote from and to cite."""
    out, cur = [], ""
    for piece in re.split(r"(?<=[.!?])\s+|\s*\n\s*", re.sub(r"[ \t]+", " ", text or "").strip()):
        if len(cur) + len(piece) > PASSAGE and cur:
            out.append(cur); cur = ""
        cur = (cur + " " + piece).strip()
    return [p for p in out + [cur] if len(p) >= 40][:PASSAGES]


def business_block(place, reviews, city, site=None):
    """One business as (header without its id, [review and website rows without ids], what is known about the business)."""
    rs = [r for r in reviews.values() if (r.get("description") or "").strip()]
    rs.sort(key=lambda r: -int(r.get("review_timestamp") or 0))
    where = ", ".join(dict.fromkeys(x for x in (place.get("city"), city) if x))
    head = f"{place['title']} | {where} | Google rating {place.get('rating')} from {place.get('number_of_reviews')} reviews | {len(rs)} reviews with text below"
    rows, latest = [], 0
    for r in rs:
        ts = int(r.get("review_timestamp") or 0)
        when = datetime.datetime.fromtimestamp(ts / 1e6, datetime.UTC).strftime("%Y-%m") if ts else "?"
        row = {"clinic": place["title"], "city": city, "rating": r.get("rating"), "when": when, "text": re.sub(r"\s+", " ", r["description"]).strip()}
        if r.get("sort") == "newest":  # Google's newest reviews of this business, 1 being the latest: the one stretch of time read in full
            latest += 1
            row["latest"] = latest
        rows.append(row)
    sites = [{"clinic": place["title"], "city": city, "kind": "site", "rating": None, "when": "", "text": t} for t in passages(site)]
    facts = {"name": place["title"], "city": city, "area": place.get("city"), "address": place.get("address"), "phone": place.get("phone_number"),
             "website": place.get("website"), "rating": number(place.get("rating")), "reviews_total": number(place.get("number_of_reviews"), int),
             "read": len(rows), "place_id": place.get("place_id")}
    return head, rows + sites, facts


def size(head, rows, _facts=None):
    return len(head) + 12 + sum(len(r["text"]) + 40 for r in rows)


def build(sources, budget_tokens=None):
    """sources: [(city, places, reviews by place id[, website text by place id])], places best first.
    Returns (corpus text, index, businesses by id).

    With a budget, businesses are taken from each city in turn, best first, until the next one would not fit, so
    every city gets a fair share. The text is then written city by city.
    """
    blocks = [[business_block(p, src[2].get(p["place_id"], {}), src[0], (src[3] if len(src) > 3 else {}).get(p["place_id"])) for p in src[1]] for src in sources]
    blocks = [[b for b in bs if any(r.get("kind") != "site" for r in b[1])] for bs in blocks]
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
    lines, index, businesses, n = [], {}, {}, 0
    if any(r.get("kind") == "site" for bs, k in zip(blocks, taken) for b in bs[:k] for r in b[1]):
        lines.append(SITE_NOTE)
    for src, bs, k in zip(sources, blocks, taken):
        if len(sources) > 1 and k:
            lines.append(f"\n# {src[0]}")
        for head, rows, facts in bs[:k]:
            n += 1
            cid = f"C{n:0{width}d}"
            businesses[cid] = facts
            lines.append(f"\n## {cid} | {head}")
            j = w = 0
            for row in rows:
                if row.get("kind") == "site":
                    w += 1
                    rid = f"{cid}-W{w:02d}"
                    lines.append(f"[{rid}] From its own website: {row['text']}")
                else:
                    j += 1
                    rid = f"{cid}-R{j:02d}"
                    lines.append(f"[{rid}] {row['rating']} stars, {row['when']}: {row['text']}")
                index[rid] = {"cid": cid, **row}
    return "\n".join(lines), index, businesses


def load_raw(slug, sites=False):
    d = market_dir(slug)
    out = [json.loads((d / "raw/places.json").read_text()), json.loads((d / "raw/reviews.json").read_text())]
    if sites and (d / "raw/sites.json").exists():
        out.append(json.loads((d / "raw/sites.json").read_text()))
    return out


def put(path, text):
    """Replace a file in one step, so nothing ever reads half of it."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def write_market(slug, kind, city, sources=None, budget=None, sites=False, keep_corpus=False):
    """Build a market's prompt, index and business list from its own scrape, or from other markets' scrapes read together."""
    if sources:
        srcs = [(json.loads((market_dir(s) / "meta.json").read_text())["city"] if len(sources) > 1 else city, *load_raw(s, sites)) for s in sources]
    else:
        srcs = [(city, *load_raw(slug, sites))]
    corpus, index, businesses = build(srcs, budget)
    d = market_dir(slug); d.mkdir(parents=True, exist_ok=True); (d / "answers").mkdir(exist_ok=True)
    if keep_corpus:  # refreshing the index of a market already read: the prompt must not change under its answers
        if (d / "corpus.txt").read_text() != corpus:
            raise SystemExit(f"{slug}: the prompt would change, so nothing was written")
    else:
        put(d / "corpus.txt", corpus)
    put(d / "index.json", json.dumps(index, ensure_ascii=False))
    put(d / "businesses.json", json.dumps(businesses, ensure_ascii=False))
    cities = {}
    for v in index.values():
        cities.setdefault(v["city"], set()).add(v["cid"])
    meta = {"kind": kind, "city": city, "businesses": len(businesses), "reviews": sum(1 for v in index.values() if v.get("kind") != "site"),
            "tokens_estimate": len(corpus) // CHARS_PER_TOKEN, "cities": {c: len(s) for c, s in cities.items()},
            "sources": sources, "budget": budget, "sites": sites}
    put(d / "meta.json", json.dumps(meta, ensure_ascii=False))
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("--kind", required=True); ap.add_argument("--city", required=True)
    ap.add_argument("--from", dest="sources", help="build from these markets' scrapes, comma separated"); ap.add_argument("--budget", type=int)
    ap.add_argument("--sites", action="store_true", help="add passages from each business's own website")
    ap.add_argument("--keep-corpus", action="store_true", help="refresh the index and business list only, and fail if the prompt would change")
    a = ap.parse_args()
    m = write_market(a.market, a.kind, a.city, a.sources and a.sources.split(","), a.budget, a.sites, a.keep_corpus)
    print(f"{a.market}: {m['businesses']} businesses, {m['reviews']} reviews with text, about {m['tokens_estimate']:,} tokens", m["cities"])
