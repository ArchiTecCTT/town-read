"""Find businesses of one kind across a city on Google Maps and pull their reviews, through Nimble.

  python -m townread.scrape manila "veterinary clinic,animal hospital" --areas "Makati,Quezon City,Taguig" --country PH --match "veterin,animal hospital" --top 200

Nimble returns at most 20 reviews per call, so each business is asked for three sort orders (newest, lowest rated,
most relevant) and the results are merged. Raw responses stay in the market's raw folder, which git ignores: they hold reviewers' names.
"""
import argparse, concurrent.futures as cf, json, os, time, urllib.request

from . import market_dir

SORTS = ("newest", "lowest_rating", "relevant")
LIST_PRICE_PER_CALL = 0.003  # USD, Nimble template run
calls = []


def nimble(template, params, tries=3):
    body = json.dumps({"template": template, "params": params}).encode()
    for i in range(tries):
        t = time.time()
        req = urllib.request.Request("https://api.nimbleway.com/v2/extract/templates/run", data=body, method="POST",
                                     headers={"Authorization": "Bearer " + os.environ["NIMBLE_API_KEY"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                calls.append(True)
                return json.loads(r.read())
        except Exception:
            calls.append(False)
            time.sleep(2 + 3 * i)
    return {}


def entities(r):
    p = (r.get("data") or {}).get("parsing") or {}
    e = p.get("entities", p) if isinstance(p, dict) else p
    return e if isinstance(e, list) else [x for v in e.values() if isinstance(v, list) for x in v]


def find(kinds, areas, country, match):
    """Every matching business the searches return, once each, by Google place id. With no `match`, everything found is kept."""
    places = {}
    queries = [f"{k} {a}" for a in areas for k in kinds]
    with cf.ThreadPoolExecutor(8) as ex:
        for rows in ex.map(lambda q: entities(nimble("google_maps_search", {"query": q, "country": country})), queries):
            for x in rows:
                cats = " ".join(x.get("business_category") or []).lower() if isinstance(x.get("business_category"), list) else str(x.get("business_category")).lower()
                if x.get("place_id") and (not match or any(m in cats for m in match)) and (x.get("country") or country) == country:
                    info = x.get("place_information")
                    places.setdefault(x["place_id"], {k: x.get(k) for k in ("title", "address", "city", "phone_number", "rating", "number_of_reviews", "place_id")}
                                      | {"website": info.get("website_url") if isinstance(info, dict) else None})
    return list(places.values())


def reviews(places, on_progress=None):
    got, done = {}, 0
    jobs = [(p["place_id"], s) for p in places for s in SORTS]
    def one(job):
        pid, sort = job
        return pid, sort, entities(nimble("google_maps_reviews", {"place_id": pid, "sort": sort, "num_results": 20}))
    with cf.ThreadPoolExecutor(10) as ex:
        for pid, sort, rows in ex.map(one, jobs):
            done += 1
            if on_progress:
                on_progress(done, len(jobs))
            for r in rows:
                if r.get("review_id"):
                    got.setdefault(pid, {}).setdefault(r["review_id"], {**r, "sort": sort})
    return got


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("market"); ap.add_argument("kinds"); ap.add_argument("--areas", required=True); ap.add_argument("--country", default="PH")
    ap.add_argument("--match", required=True, help="keep a business if its Google category contains one of these")
    ap.add_argument("--top", type=int, default=200); ap.add_argument("--min-reviews", type=int, default=20)
    a = ap.parse_args()
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    found = find(split(a.kinds), split(a.areas), a.country, [m.lower() for m in split(a.match)])
    keep = sorted((p for p in found if int(p.get("number_of_reviews") or 0) >= a.min_reviews), key=lambda p: -int(p["number_of_reviews"]))[:a.top]
    RAW = market_dir(a.market) / "raw"
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "places.json").write_text(json.dumps(keep, indent=1))
    got = reviews(keep)
    (RAW / "reviews.json").write_text(json.dumps(got))
    n = sum(len(v) for v in got.values())
    print(f"{a.market}: {len(found)} businesses found, {len(keep)} kept, {n} reviews, {sum(calls)} calls ok, {len(calls) - sum(calls)} failed, "
          f"about ${sum(calls) * LIST_PRICE_PER_CALL:.2f} at list price")
