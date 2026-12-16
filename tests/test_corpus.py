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
    corpus, index, _ = build(sources, budget)
    headers = [line.split(" | ")[0][3:] for line in corpus.splitlines() if line.startswith("## ")]
    assert len(headers) == len(set(headers))
    for rid, row in index.items():
        assert rid.startswith(row["cid"] + "-R") and row["cid"] in headers
        assert f"[{rid}] " in corpus and row["text"].strip()


@given(cities(), st.integers(0, 3000))
def test_a_budget_is_never_exceeded_and_cities_share_it_evenly(sources, budget):
    corpus, index, _ = build(sources, budget)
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
    _, index, _ = build(sources)
    texts = sum(1 for _, _, revs in sources for rs in revs.values() for r in rs.values() if r["description"].strip())
    assert len(index) == texts


from townread.audit import SURE, tally

probability = st.floats(0, 1)


@given(st.data())
def test_a_point_counts_exactly_the_reviews_that_pass_its_test(data):
    ids = [f"C{n:03d}-R01" for n in range(1, data.draw(st.integers(1, 12)) + 1)]
    index = {i: {"text": "x", "cid": i[:4], "city": data.draw(st.sampled_from(["A", "B", "C"]))} for i in ids}
    cities = {r["city"] for r in index.values()}
    k = data.draw(st.integers(1, 4))
    probs = [[data.draw(probability) for _ in range(k)] for _ in ids]
    answer = {"points": [{"support": data.draw(st.lists(st.sampled_from(ids + ["C999-R99"]), max_size=6)),
                          "city": data.draw(st.sampled_from(["", "A", "B", "Nowhere"])),
                          "business": data.draw(st.sampled_from(["", "", "C001", "[C002]", "C999", "the big one"]))} for _ in range(k)]}
    asked_city = [p["city"] for p in answer["points"]]
    asked_business = [p["business"].strip("[]") for p in answer["points"]]
    totals = tally(answer, index, ids, probs)
    for n, point in enumerate(answer["points"]):
        # A point about one city counts within that city; a city the market does not have, or a single-city market, means everywhere.
        # A point about one business counts within that business, whatever city it names.
        one = asked_business[n] if any(i.startswith(asked_business[n] + "-") for i in ids) and asked_business[n] else ""
        scope = asked_city[n] if not one and asked_city[n] in cities and len(cities) > 1 else ""
        inside = [i for i in ids if (index[i]["cid"] == one if one else not scope or index[i]["city"] == scope)]
        assert point["business"] == one
        passed = [i for i, p in zip(ids, probs) if p[n] >= SURE and i in inside]
        c = point["counted"]
        assert point["city"] == scope and c["of"] == len(inside)
        assert point["support_checked"] == passed and c["reviews"] == len(passed) == sum(c["by_city"].values()) == len(point["support_scores"])
        assert all(s >= SURE for s in point["support_scores"])
        assert c["listed_and_counted"] <= min(c["listed_by_savant"], c["reviews"])  # present because the point came with a support list
    assert totals["support_counted"] == sum(p["counted"]["reviews"] for p in answer["points"])


@given(st.data())
def test_a_business_is_compared_with_others_like_it(data):
    """Within a city the expected counts add up to the real ones, and a business is only said to stand out when it does."""
    from townread.standing import MIN_REVIEWS, STANDS_OUT, expected, standing
    index = {}
    for c in range(1, data.draw(st.integers(1, 6)) + 1):
        city = data.draw(st.sampled_from(["A", "B"]))
        for r in range(1, data.draw(st.integers(1, 15)) + 1):
            index[f"C{c:03d}-R{r:02d}"] = {"cid": f"C{c:03d}", "city": city, "rating": data.draw(st.sampled_from([1, 2, 3, 4, 5, "1", "4.0", None]))}
    ids = sorted(index)
    passed = data.draw(st.lists(st.sampled_from(ids), unique=True))
    scope = data.draw(st.sampled_from(["", "A", "B"]))
    finding = {"city": scope, "passed": set(passed)}
    rows = expected(finding, index)
    for city in {"A", "B"} if not scope else {scope}:
        inside = [cid for cid in rows if any(v["cid"] == cid and v["city"] == city for v in index.values())]
        real = sum(1 for i in passed if index[i]["city"] == city)
        assert abs(sum(rows[cid][1] for cid in inside) - real) < 1e-6 and sum(rows[cid][0] for cid in inside) == real
    assert all(index[i]["city"] == scope for i in ids if scope and index[i]["cid"] in rows)
    answer = {"id": "a", "question": "q", "points": [{"title": "t", "city": scope, "counted": {}, "support_checked": passed}]}
    for cid, out in standing([answer], index)["by_business"].items():
        for row in out:
            assert abs(row["z"]) >= STANDS_OUT - 0.05 and (row["said"] >= MIN_REVIEWS if row["more"] else row["expected"] >= MIN_REVIEWS - 0.05)
            assert row["said"] == sum(1 for i in passed if index[i]["cid"] == cid) and set(row["reviews"]) <= set(passed)


@given(st.data())
def test_a_trend_compares_the_same_businesses_with_themselves(data):
    """Each business gives as many reviews to the newer half as to the older half, and only its newest reviews count."""
    from townread.standing import trend
    index, halves = {}, 0
    for c in range(1, data.draw(st.integers(1, 5)) + 1):
        latest = data.draw(st.integers(0, 9))
        halves += latest // 2
        for r in range(1, latest + data.draw(st.integers(0, 4)) + 1):
            index[f"C{c:03d}-R{r:02d}"] = {"cid": f"C{c:03d}"} | ({"latest": r} if r <= latest else {})
    passed = data.draw(st.lists(st.sampled_from(sorted(index)), unique=True)) if index else []
    t = trend(passed, index)
    if not halves:
        assert t is None
        return
    assert t["newer"][1] == t["older"][1] == halves
    assert t["newer"][0] + t["older"][0] <= sum(1 for i in passed if index[i].get("latest"))
    assert (t["z"] > 0) == (t["newer"][0] > t["older"][0]) or t["z"] == 0


@given(st.data())
def test_a_review_counts_only_if_it_passes_both_looks(data):
    """After the second look a point counts exactly the reviews that passed the first look and the stricter one, the totals agree with the
    lists, and looking again changes nothing."""
    from townread import audit
    ids = [f"C{n:03d}-R01" for n in range(1, data.draw(st.integers(1, 12)) + 1)]
    index = {i: {"cid": i[:4], "city": data.draw(st.sampled_from(["A", "B"])), "text": i} for i in ids}
    grades = st.sampled_from([0.1, 0.5, 0.69, 0.7, 0.79, 0.8, 0.95, 1.0])
    points = []
    for n in range(data.draw(st.integers(1, 3))):
        mine = data.draw(st.lists(st.sampled_from(ids), unique=True))
        points.append({"title": "new", "detail": "new", "test": f"test {n}", "draft": {"title": "old", "detail": "old"},
                       "counted": {"reviews": len(mine), "of": len(ids), "by_city": {}}, "support_checked": list(mine), "support_scores": [data.draw(grades) for _ in mine]})
    second = {(i, p["test"]): data.draw(grades) for p in points for i in p["support_checked"]}
    first = [dict(zip(p["support_checked"], p["support_scores"])) for p in points]
    answer = {"headline": "h", "draft_headline": "d", "checks": {"revised": True}, "points": points}
    real, calls = audit.snap, []
    audit.snap = lambda review, tests, key=None, ask=None: (calls.append(ask) or [second[(review, t)] for t in tests], 1)
    try:
        out = audit.second_look(answer, index)
        asked = len(calls)
        again = audit.second_look(answer, index)
    finally:
        audit.snap = real
    assert all(a == audit.STRICT for a in calls) and len(calls) == asked  # the stricter instruction, and no call the second time
    for p, f in zip(answer["points"], first):
        want = [i for i, s in f.items() if s >= SURE and second[(i, p["test"])] >= audit.TWICE]
        assert p["support_checked"] == want and p["counted"]["reviews"] == len(want) == len(p["support_scores"]) == len(p["support_strict"])
        assert sum(p["counted"]["by_city"].values()) == len(want) and p["counted"]["first_look"] == len(f)
    assert out["support_counted"] == again["support_counted"] == sum(len(p["support_checked"]) for p in answer["points"])
    audit.undo_correction(answer)
    assert all(p["title"] == "old" and "draft" not in p for p in answer["points"]) and answer["headline"] == "d" and "revised" not in answer["checks"]


@given(st.lists(st.text(min_size=1, max_size=30), min_size=1, max_size=8), st.data())
def test_a_translation_never_changes_the_evidence(quotes, data):
    """Whatever Savant sends back as translations, the quotes that were checked stay as they are, and nothing is attached to a quote it was not given for."""
    from townread import audit
    answer = {"points": [{"evidence": [{"review_id": f"C001-R{n:02d}", "quote": q} for n, q in enumerate(quotes)]}]}
    rows = data.draw(st.lists(st.fixed_dictionaries({"number": st.integers(-2, len(quotes) + 3), "english": st.text(max_size=20)}), max_size=10))
    real = audit.savant
    audit.savant = lambda *a, **k: ({"quotes": rows}, {}, 1, 1)
    try:
        out = audit.translate(answer)
    finally:
        audit.savant = real
    evidence = answer["points"][0]["evidence"]
    assert [e["quote"] for e in evidence] == quotes and [e["review_id"] for e in evidence] == [f"C001-R{n:02d}" for n in range(len(quotes))]
    given_for = {r["number"] - 1 for r in rows if r["english"].strip()}
    assert all(n in given_for and e["english"].strip() for n, e in enumerate(evidence) if "english" in e)
    assert out["translated"] <= len(quotes) or len(rows) > len(quotes)


@given(st.integers(0, 4 * 3600))
def test_a_counter_leaves_an_answer_its_asker_is_still_counting(age):
    """Two processes never count the same answer at once: one being counted by whoever asked is skipped until its mark is old."""
    import json, pathlib, tempfile, time, townread
    from townread import audit
    home = pathlib.Path(tempfile.mkdtemp())
    (home / "markets" / "m" / "answers").mkdir(parents=True)
    (home / "markets" / "m" / "index.json").write_text(json.dumps({"C001-R01": {"cid": "C001", "city": "A", "text": "x"}}))
    answer = {"question": "q", "checks": {}, "auditing": int(time.time()) - age, "points": [{"title": "t", "detail": "d", "test": "The reviewer says x", "evidence": []}]}
    (home / "markets" / "m" / "answers" / "a.json").write_text(json.dumps(answer))
    old, real, started = townread.DATA, audit.count_support, []
    townread.DATA, audit.count_support = home, lambda a, index: (started.append(1), 1 / 0)[1]
    try:
        audit.audit_stored("m", "a")
    except ZeroDivisionError:
        pass
    finally:
        townread.DATA, audit.count_support = old, real
    assert bool(started) == (age >= audit.BUSY)


@given(st.integers(0, 2000), st.integers(1, 300))
def test_briefs_are_asked_for_in_even_shares_that_cover_every_business_once(n, most):
    from townread.briefs import shares
    cids = [f"C{k:04d}" for k in range(n)]
    parts = shares(cids, most)
    assert [c for part in parts for c in part] == cids
    assert all(0 < len(part) <= most for part in parts)
    assert not parts or max(map(len, parts)) - min(map(len, parts)) <= len(parts)  # even, so no answer is much longer than another


@given(st.lists(st.dictionaries(st.integers(0, 11), st.booleans(), max_size=12), min_size=4, max_size=4))
def test_briefs_are_asked_for_again_only_where_a_checked_quote_is_missing_and_nothing_backed_is_lost(rounds):
    from townread.briefs import ENOUGH, TRIES, gather, quoted
    share = [f"C{k:03d}" for k in range(12)]
    asked, answers = [], iter(rounds)

    def ask(wanted):
        asked.append(wanted)
        return {f"C{k:03d}": {"brief": f"round {len(asked)}", "evidence": [{"quote": "q"}] if backed else []} for k, backed in next(answers).items()}

    # some runs start from briefs kept earlier, and some of those have no checked quote yet
    kept = {c: {"brief": "kept", "evidence": [{"quote": "q"}] if n % 2 == 0 else []} for n, c in enumerate(share[:len(rounds[0]) % 5])}
    briefs, used = gather(share, ask, kept)
    backed = {c for c, b in kept.items() if b["evidence"]}
    assert used == len(asked) <= TRIES and all(briefs[c]["brief"] == "kept" for c in backed)
    for wanted, answer in zip(asked, rounds):
        assert not set(wanted) & backed                                            # a backed brief is never asked for again
        backed |= {f"C{k:03d}" for k, ok in answer.items() if ok and f"C{k:03d}" in wanted}
    assert {c for c, b in briefs.items() if b["evidence"]} == backed               # and never lost
    assert set(briefs) == set(kept) | {f"C{k:03d}" for wanted, answer in zip(asked, rounds) for k in answer if f"C{k:03d}" in wanted}  # no brief is dropped
    assert used == TRIES or quoted(briefs) >= ENOUGH * len(share)                  # it stops early only when enough are backed
