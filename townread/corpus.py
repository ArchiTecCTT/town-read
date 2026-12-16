"""Turn the scraped reviews into the one prompt Savant reads, and the index the page and the quote check use.

  python -m townread.corpus "Veterinary clinics" "Metro Manila"

Reviewers' names, profile links and photos are left out: only the business, the rating, the month and the text go in.
"""
import datetime, json, re, sys

from . import DATA


def build(places, reviews):
    lines, index = [], {}
    for i, p in enumerate(places, 1):
        cid = f"C{i:03d}"
        rs = [r for r in reviews.get(p["place_id"], {}).values() if (r.get("description") or "").strip()]
        rs.sort(key=lambda r: -int(r.get("review_timestamp") or 0))
        lines.append(f"\n## {cid} | {p['title']} | {p.get('city') or ''} | Google rating {p.get('rating')} from {p.get('number_of_reviews')} reviews | {len(rs)} reviews with text below")
        for j, r in enumerate(rs, 1):
            rid = f"{cid}-R{j:02d}"
            ts = int(r.get("review_timestamp") or 0)
            when = datetime.datetime.fromtimestamp(ts / 1e6, datetime.UTC).strftime("%Y-%m") if ts else "?"
            text = re.sub(r"\s+", " ", r["description"]).strip()
            index[rid] = {"clinic": p["title"], "cid": cid, "rating": r.get("rating"), "when": when, "text": text}
            lines.append(f"[{rid}] {r.get('rating')} stars, {when}: {text}")
    return "\n".join(lines), index


if __name__ == "__main__":
    corpus, index = build(json.loads((DATA / "raw/places.json").read_text()), json.loads((DATA / "raw/reviews.json").read_text()))
    (DATA / "corpus.txt").write_text(corpus)
    (DATA / "index.json").write_text(json.dumps(index, ensure_ascii=False))
    (DATA / "meta.json").write_text(json.dumps({"kind": sys.argv[1], "city": sys.argv[2]}))
    print(f"{len({v['cid'] for v in index.values()})} businesses, {len(index)} reviews with text, about {len(corpus) // 4:,} tokens")
