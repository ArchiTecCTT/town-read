"""Rules the website reader and the prompt builder must keep when a business's own website goes in next to its reviews."""
from hypothesis import given, strategies as st

from townread.audit import THRESHOLD, tally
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
