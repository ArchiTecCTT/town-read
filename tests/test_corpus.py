"""Rules the combined prompt has to keep however many cities and businesses go in."""
from hypothesis import given, strategies as st

from townread.corpus import CHARS_PER_TOKEN, build

review = st.fixed_dictionaries({"description": st.text(max_size=200), "rating": st.sampled_from(["1", "3", "5"]), "review_timestamp": st.integers(0, 2 * 10**15)})


@st.composite
def cities(draw):
    out, n = [], 0
    for c in range(draw(st.integers(1, 4))):
        places, revs = [], {}
        for _ in range(draw(st.integers(0, 6))):
            n += 1
            pid = f"p{n}"
            places.append({"place_id": pid, "title": f"Business {n}", "city": f"Area {c}", "rating": "4.5 stars", "number_of_reviews": "40"})
            revs[pid] = {f"r{i}": r for i, r in enumerate(draw(st.lists(review, max_size=5)))}
        out.append((f"City {c}", places, revs))
    return out


@given(cities(), st.one_of(st.none(), st.integers(0, 3000)))
def test_ids_are_unique_and_every_review_points_at_its_own_business(sources, budget):
    corpus, index = build(sources, budget)
    headers = [line.split(" | ")[0][3:] for line in corpus.splitlines() if line.startswith("## ")]
    assert len(headers) == len(set(headers))
    for rid, row in index.items():
        assert rid.startswith(row["cid"] + "-R") and row["cid"] in headers
        assert f"[{rid}] " in corpus and row["text"].strip()


@given(cities(), st.integers(0, 3000))
def test_a_budget_is_never_exceeded_and_cities_share_it_evenly(sources, budget):
    corpus, index = build(sources, budget)
    assert len(corpus) <= budget * CHARS_PER_TOKEN
    full = build(sources)[1]
    took = {city: len({v["cid"] for v in index.values() if v["city"] == city}) for city, _, _ in sources}
    had = {city: len({v["cid"] for v in full.values() if v["city"] == city}) for city, _, _ in sources}
    # No city gets more than one business ahead of a city that still had businesses left.
    for a in took:
        for b in took:
            if took[b] < had[b]:
                assert took[a] <= took[b] + 1


@given(cities())
def test_without_a_budget_nothing_with_text_is_left_out(sources):
    _, index = build(sources)
    texts = sum(1 for _, _, revs in sources for rs in revs.values() for r in rs.values() if r["description"].strip())
    assert len(index) == texts


from townread.audit import THRESHOLD, tally

probability = st.floats(0, 1)


@given(st.data())
def test_a_point_counts_exactly_the_reviews_that_pass_its_test(data):
    ids = [f"C{n:03d}-R01" for n in range(1, data.draw(st.integers(1, 12)) + 1)]
    index = {i: {"text": "x", "city": data.draw(st.sampled_from(["A", "B", "C"]))} for i in ids}
    k = data.draw(st.integers(1, 4))
    probs = [[data.draw(probability) for _ in range(k)] for _ in ids]
    answer = {"points": [{"support": data.draw(st.lists(st.sampled_from(ids + ["C999-R99"]), max_size=6))} for _ in range(k)]}
    totals = tally(answer, index, ids, probs)
    for n, point in enumerate(answer["points"]):
        passed = [i for i, p in zip(ids, probs) if p[n] >= THRESHOLD]
        c = point["counted"]
        assert point["support_checked"] == passed and c["reviews"] == len(passed) == sum(c["by_city"].values())
        assert c["listed_and_counted"] <= min(c["listed_by_savant"], c["reviews"])  # present because the point came with a support list
    assert totals["support_counted"] == sum(p["counted"]["reviews"] for p in answer["points"])
