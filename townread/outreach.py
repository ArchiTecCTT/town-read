"""Who to call first: the businesses whose own reviewers say they could not be reached.

  python -m townread.outreach manila singapore     # writes data/outreach/<market>.csv, best prospects first

Snap reads every review of the market against one claim, the one measured in BENCH.md (93% of its flags right, 95% of
the complaints found). Each business then gets its count, its latest such review and two examples, next to its phone
number and website. The files hold review text and stay out of git with the rest of data/.
"""
import csv, json, re, sys

from . import DATA, market_dir
from .audit import SNAP_PRICE, THRESHOLD, sweep
from .corpus import put

CLAIM = ("The reviewer could not reach the clinic or get an answer from it from outside: calls not answered, the phone always busy or unattended, no reply to "
         "texts, Viber, Messenger or other messages, unable to book or confirm an appointment by phone or message, hung up on, or a promised call back that "
         "never came. Waiting inside the clinic, rude staff in person, prices and medical outcomes do not count.")


def reach(market: str) -> dict:
    """Review id -> Snap's probability that the reviewer could not reach the business. Worked out once per market."""
    d = market_dir(market)
    index = json.loads((d / "index.json").read_text())
    ids = sorted(i for i in index if index[i].get("kind") != "site")
    path = d / "reach.json"
    if path.exists():
        got = json.loads(path.read_text())
        if set(got) == set(ids):
            return got
    vets = "veterin" in json.loads((d / "meta.json").read_text())["kind"].lower()
    probs, tokens = sweep([index[i]["text"] for i in ids], [CLAIM if vets else CLAIM.replace("the clinic", "the business")])
    got = {i: round(p[0], 3) for i, p in zip(ids, probs)}
    put(path, json.dumps(got))
    print(f"{market}: Snap read {len(ids):,} reviews for ${tokens * SNAP_PRICE / 1e6:.2f}")
    return got


def prospects(market: str) -> list[dict]:
    """One row per business, the ones with the most unreachable complaints first."""
    d = market_dir(market)
    index, businesses, probs = json.loads((d / "index.json").read_text()), json.loads((d / "businesses.json").read_text()), reach(market)
    hits: dict[str, list] = {}
    for i, p in probs.items():
        if p >= THRESHOLD:
            hits.setdefault(index[i]["cid"], []).append(i)
    rows = []
    for cid, b in businesses.items():
        mine = sorted(hits.get(cid, []), key=lambda i: index[i]["when"], reverse=True)
        rows.append({"name": b["name"], "city": b["city"], "area": b["area"], "phone": b["phone"], "website": b["website"], "google_rating": b["rating"],
                     "google_reviews": b["reviews_total"], "reviews_read": b["read"], "say_unreachable": len(mine),
                     "latest": index[mine[0]]["when"] if mine else "", "example_1": index[mine[0]]["text"][:400] if mine else "",
                     "example_2": index[mine[1]]["text"][:400] if len(mine) > 1 else "",
                     "maps": f"https://www.google.com/maps/place/?q=place_id:{b['place_id']}"})
    return sorted(rows, key=lambda r: (-r["say_unreachable"], -(r["google_reviews"] or 0)))


def plain(v):
    """A cell that a spreadsheet opens as text. A name or a review that starts like a formula ("=HYPERLINK(...)") gets a leading
    apostrophe; a phone number such as +63 917 555 0100 stays as it is."""
    formula = isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"[+-][\d ().-]+", v)
    return "'" + v if formula else v


if __name__ == "__main__":
    out = DATA / "outreach"
    out.mkdir(parents=True, exist_ok=True)
    for market in sys.argv[1:]:
        rows = prospects(market)
        with open(out / f"{market}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows({k: plain(v) for k, v in r.items()} for r in rows)
        some = [r for r in rows if r["say_unreachable"] >= 3]
        print(f"{market}: {len(rows)} businesses, {sum(1 for r in rows if r['say_unreachable'])} with at least one unreachable complaint, {len(some)} with three or more")
