"""Rules the website reader and the prompt builder must keep when a business's own website goes in next to its reviews."""
from hypothesis import given, strategies as st

from townread.audit import tally
from townread.corpus import PASSAGES, build, passages
from townread.sites import sentences

word = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=9)
sentence = st.lists(word, min_size=1, max_size=14).map(" ".join)


@given(st.lists(sentence, max_size=12), st.lists(word, min_size=1, max_size=6))
def test_only_sentences_are_kept_from_a_page(lines, hidden):
    """Menus, buttons and anything inside a script never reach the prompt; every sentence of eight words or more does."""
    secret = "zz" + "qq".join(hidden) + "zz"
    page = f"<html><head><title>{secret}</title></head><body><script>var a = '{secret} one two three four five six seven eight';</script>" + \
           "".join(f"<p>{line}</p>" for line in lines) + f"<style>.x{{content:'{secret}'}}</style></body></html>"
    kept = sentences(page)
    assert kept == [line for line in lines if len(line.split()) >= 8]
    assert all(secret not in s for s in kept)


@given(st.lists(sentence, max_size=60).map(". ".join))
def test_a_website_goes_in_as_a_few_passages_of_its_own_words(text):
    out = passages(text)
    assert len(out) <= PASSAGES and all(len(p) >= 40 for p in out)
    words = iter(text.split())
    assert all(w in words for p in out for w in p.split())  # nothing added, nothing reordered


@given(st.data())
def test_a_website_is_never_counted_as_a_customer(data):
    """Website passages get their own ids, sit under their business, and no count ever includes one."""
    places = [{"title": f"Biz {n}", "place_id": f"p{n}", "rating": "4.0 stars", "number_of_reviews": "30"} for n in range(data.draw(st.integers(1, 4)))]
    reviews = {p["place_id"]: {f"r{j}": {"description": f"review {j} of {p['title']}", "rating": "5", "review_timestamp": 1_700_000_000_000_000 + j}
                               for j in range(data.draw(st.integers(1, 3)))} for p in places}
    sites = {p["place_id"]: data.draw(st.lists(sentence, min_size=6, max_size=30).map(". ".join)) for p in places if data.draw(st.booleans())}
    corpus, index, businesses = build([("Town", places, reviews, sites)])
    site_ids = [i for i, v in index.items() if v.get("kind") == "site"]
    assert all("-W" in i and index[i]["cid"] in businesses and f"[{i}] From its own website: {index[i]['text']}" in corpus for i in site_ids)
    assert sum(b["read"] for b in businesses.values()) == len(index) - len(site_ids)
    ids = sorted(i for i in index if index[i].get("kind") != "site")
    answer = {"points": [{"city": "", "business": ""}]}
    tally(answer, index, ids, [[1.0] for _ in ids])
    assert answer["points"][0]["counted"]["reviews"] == len(ids) and not set(answer["points"][0]["support_checked"]) & set(site_ids)


@given(st.data())
def test_prospects_count_only_reviews_that_pass_and_rank_the_most_first(data):
    import json, pathlib, tempfile, townread, townread.outreach as o
    home = pathlib.Path(tempfile.mkdtemp())
    d = home / "markets" / "m"; d.mkdir(parents=True)
    n = data.draw(st.integers(1, 5))
    index = {f"C{c:03d}-R{r:02d}": {"cid": f"C{c:03d}", "text": "t", "when": f"2026-{data.draw(st.integers(1, 12)):02d}"}
             for c in range(1, n + 1) for r in range(1, data.draw(st.integers(1, 6)) + 1)}
    probs = {i: data.draw(st.sampled_from([0.0, 0.2, 0.5, 0.9])) for i in index}
    biz = {f"C{c:03d}": {"name": f"B{c}", "city": "X", "area": None, "phone": None, "website": None, "rating": 4.0, "reviews_total": 10 * c,
                         "read": sum(1 for v in index.values() if v["cid"] == f"C{c:03d}"), "place_id": f"p{c}"} for c in range(1, n + 1)}
    for name, value in (("index.json", index), ("businesses.json", biz), ("reach.json", probs), ("meta.json", {"kind": "Veterinary clinics"})):
        (d / name).write_text(json.dumps(value))
    old = townread.DATA
    townread.DATA = home
    try:
        rows = o.prospects("m")
    finally:
        townread.DATA = old
    assert [r["say_unreachable"] for r in rows] == sorted((r["say_unreachable"] for r in rows), reverse=True)
    for r in rows:
        cid = next(c for c, b in biz.items() if b["name"] == r["name"])
        mine = [i for i, p in probs.items() if index[i]["cid"] == cid and p >= o.THRESHOLD]
        assert r["say_unreachable"] == len(mine) and r["latest"] == max((index[i]["when"] for i in mine), default="")


word = st.text(alphabet="abcdefghij", min_size=2, max_size=6)
business_name = st.lists(word, min_size=1, max_size=4).map(lambda w: " ".join(x.capitalize() for x in w))


@given(st.lists(business_name, min_size=1, max_size=5, unique_by=str.lower), st.lists(st.text(alphabet="klmnop ", max_size=12), max_size=6), st.data())
def test_no_business_name_survives_in_a_public_copy(names, filler, data):
    """Whatever the payload, once names are hidden no business name is left in it as it is written, a distinctive name is gone
    however it is cased, and a doctor's name after a title is gone too."""
    import json
    from townread.server import cleaner, hide_names
    clean = cleaner({f"C{k:03d}": n for k, n in enumerate(names)})
    shouted = [n.upper() for n in names if len(n.split()) >= 3]
    parts = [data.draw(st.sampled_from(names + filler + shouted + ["Dr. Kalim Nopo said", "doc Mopa"])) for _ in range(data.draw(st.integers(0, 8)))]
    payload = {"name": names[0], "a": " | ".join(parts), "b": [{"clinic": p, "n": 3} for p in parts], "d": None}
    out = json.dumps(hide_names(payload, clean))
    assert not any(__import__("re").search(rf"(?<!\w){n}(?!\w)", out) for n in names)
    assert not any(n.lower() in out.lower() for n in names if len(n.split()) >= 3)
    assert "Kalim" not in out and "Mopa" not in out
    # a word of a name that fewer than three names share is gone wherever it stands with its capital, unless it is a place to keep
    shared = lambda w: sum(w.lower() in n.lower().split() for n in names)
    assert not any(__import__("re").search(rf"(?<!\w){w}(?!\w)", out) for n in names for w in n.split() if len(w) >= 4 and shared(w) < 3)
    kept = cleaner({"C001": "Mossy Vets Hanoi"}, frozenset({"hanoi"}))("Mossy Vets Hanoi is in Hanoi, Mossy said")
    assert "Hanoi" in kept and "Mossy" not in kept
    assert hide_names(payload, lambda t: t) == payload


def test_an_ordinary_word_in_a_business_name_stays_in_the_text():
    from townread.server import cleaner, ordinary_words
    reviews = "the emergency vet saved him. " * 25 + "Emergency care at Tamberly was fast. Tamberly is great. " * 3
    keep = ordinary_words(reviews)
    assert "emergency" in keep and "tamberly" not in keep
    clean = cleaner({"C001": "Tamberly Emergency Vet", "C002": "Fernhollow Animal Clinic"}, frozenset(keep))
    assert clean("Emergency access matters. I went to Tamberly.") == "Emergency access matters. I went to [business]."
