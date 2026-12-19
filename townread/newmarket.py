"""Build a market from one line, such as "dentists in Austin": plan the search, scrape, build the prompt.

Savant plans the search itself (which districts to search, which phrases people there type, which Google categories to
keep), Nimble does the scraping, and the market is then ready to be asked questions like any other.
"""
import json, re

from . import market_dir
from .ask import savant
from .corpus import write_market
from .scrape import find, reviews

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
def _arr(x): return {"type": "array", "items": x}
PLAN = _obj({"understood": {"type": "boolean"}, "kind": _s, "city": _s, "country": _s, "areas": _arr(_s), "phrases": _arr(_s), "match": _arr(_s), "questions": _arr(_s)})
ASK = ("Someone wants to read every Google review of one kind of business in one city. Their request: {request}\n\n"
       "Plan the Google Maps searches that will find those businesses.\n"
       "- understood: false if the request does not name both a kind of business and a place; then leave the rest empty.\n"
       "- kind: the kind of business in English, plural, with only the first word capitalised. For example: Dental clinics.\n"
       "- city: the city or area as it is usually written in English.\n"
       "- country: its two-letter ISO country code, upper case.\n"
       "- areas: 10 to 14 districts or neighbourhoods that together cover the city, each written so a Google Maps search finds it (add the city "
       "name when the district name alone is ambiguous).\n"
       "- phrases: 2 or 3 search phrases for this kind of business, in the languages people there search in.\n"
       "- match: 2 to 6 lower-case fragments, in English and in the local language, that appear in the Google Maps category of such a business "
       "(for vets: veterin, animal hospital). A business is kept only if its category contains one of them.\n"
       "- questions: 3 questions worth asking of all these reviews at once, that an owner of such a business would pay to have answered. "
       "The first is about why customers leave or do not return.")
TOP, MIN_REVIEWS = 150, 20


def plan(request: str, key=None) -> dict:
    out, *_ = savant(ASK.format(request=request), PLAN, effort="low", key=key)
    return out


def slug_for(p: dict) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", f"{p['kind']} {p['city']}".lower()).strip("-")[:36].strip("-") or "market"
    slug, n = base, 1
    while market_dir(slug).exists():
        n += 1
        slug = f"{base[:33]}-{n}"
    return slug


def create(request: str, step=lambda name, **about: None, key=None, slug=None) -> tuple[str, dict]:
    """Returns (market slug, the plan). `step` is told what is happening: the step's name, the tool doing it, and what it has to show so far.
    The same name again brings its detail up to date."""
    step("Plan the search", tool="Savant", detail=f"One request: “{request}”")
    p = plan(request, key)
    if not p["understood"] or not p["areas"] or not p["phrases"]:
        raise ValueError("Name a kind of business and a city, like: dentists in Austin.")
    country = p["country"].upper()[:2]
    p["kind"] = p["kind"][:1].upper() + p["kind"][1:].lower()
    areas, phrases, match = p["areas"][:14], p["phrases"][:3], [m.lower() for m in p["match"]]
    step("Plan the search", tool="Savant", detail=f"{p['kind']} in {p['city']}, {country}. Districts: {', '.join(areas)}. Search phrases: {', '.join(phrases)}. "
                                                  f"A business is kept when its Google category contains: {', '.join(match)}.")
    finding, searches = f"Find {p['kind'].lower()} in {p['city']}", len(areas) * len(phrases)
    step(finding, tool="Nimble", detail=f"{searches} Google Maps searches: every phrase in every district")
    found = find(phrases, areas, country, match)
    if len(found) < 15:  # the category fragments were off: trust the searches themselves
        found = find(phrases, areas, country, [])
    count = lambda x: int(re.sub(r"\D", "", str(x.get("number_of_reviews") or "")) or 0)
    by_size = sorted(found, key=lambda x: -count(x))
    keep = [x for x in by_size if count(x) >= MIN_REVIEWS][:TOP] or by_size[:TOP]
    if not keep:
        raise ValueError(f"Found no {p['kind'].lower()} in {p['city']} on Google Maps.")
    step(finding, tool="Nimble", detail=f"{searches} Google Maps searches found {len(found)} businesses. Kept the {len(keep)} with the most reviews.")
    collecting = f"Collect the reviews of {len(keep)} businesses"
    got = reviews(keep, lambda done, total: step(collecting, tool="Nimble", detail=f"{done} of {total} requests: each business's newest, lowest rated and most relevant reviews"))
    slug = slug or slug_for(p)
    raw = market_dir(slug) / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "places.json").write_text(json.dumps(keep, indent=1))
    (raw / "reviews.json").write_text(json.dumps(got))
    (raw / "plan.json").write_text(json.dumps({"request": request, **p}, ensure_ascii=False, indent=1))
    step("Build the prompt", tool="Code", detail="Every business and every review in one text, each with an id")
    write_market(slug, p["kind"], p["city"])
    meta = json.loads((market_dir(slug) / "meta.json").read_text())
    step("Build the prompt", tool="Code", detail=f"{meta['reviews']:,} reviews of {meta['businesses']:,} businesses in one text, about {meta['tokens_estimate']:,} tokens")
    return slug, p
