"""What the page is shown while a question is answered: a draft that only ever shows what the finished answer says, a wall that holds every
review once in a fixed order, and passes that add up to the count that is stored."""
import json, time

from hypothesis import given, settings, strategies as st

from townread.ask import draft, stages

text = st.text(alphabet=st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=16)
evidence = st.fixed_dictionaries({"review_id": st.from_regex(r"C00[1-3]-R0[1-9]", fullmatch=True), "quote": text})
point = st.fixed_dictionaries({"title": text, "detail": text, "evidence": st.lists(evidence, max_size=3), "test": text, "city": text, "business": text})
answer = st.fixed_dictionaries({"headline": text, "points": st.lists(point, max_size=3)})
written = st.tuples(answer, st.booleans(), st.sampled_from([None, 1])).map(lambda t: (t[0], json.dumps(t[0], ensure_ascii=t[1], indent=t[2])))


def within(shown: dict, final: dict, whole: bool) -> bool:
    """Everything in `shown` is in `final`: each string a beginning of the same string (the whole of it when `whole`), and the points and each
    point's quotes a beginning of the final lists."""
    part = lambda a, b: b == a or not whole and b.startswith(a) or a == ""
    if not part(shown["headline"], final["headline"]) or len(shown["points"]) > len(final["points"]):
        return False
    for p, f in zip(shown["points"], final["points"]):
        if not all(part(p[k], f[k]) for k in ("title", "detail", "city", "business")) or p["evidence"] != f["evidence"][:len(p["evidence"])]:
            return False
    return True


@settings(max_examples=150, deadline=None)
@given(written, st.booleans())
def test_a_draft_cut_at_any_character_shows_only_what_the_finished_answer_says(sent, whole):
    finished, body = sent
    final = draft(body, whole)
    # Read whole, the draft is the answer itself, as the page shows it.
    assert final == {"headline": finished["headline"], "points": [{k: p[k] for k in ("title", "detail", "city", "business")} | {"evidence": p["evidence"]}
                                                                  for p in finished["points"]]}
    before = {"headline": "", "points": []}
    for cut in range(len(body) + 1):
        shown = draft(body[:cut], whole)
        assert within(shown, final, whole)
        assert within(before, shown, False)  # and it only ever grows
        before = shown


@given(st.data())
def test_the_wall_holds_every_review_once_in_a_fixed_order(data):
    import pathlib, random, tempfile, townread
    from townread import server
    cities = data.draw(st.lists(st.sampled_from(["Hanoi", "Perth", "Cebu", "Oslo"]), min_size=1, max_size=4, unique=True))
    index, n = {}, 0
    for city in data.draw(st.permutations(cities)):  # businesses are numbered in an order other than the market's list of cities
        for _ in range(data.draw(st.integers(0, 3))):
            n += 1
            for r in range(1, data.draw(st.integers(1, 12)) + 1):
                index[f"C{n:03d}-R{r:02d}"] = {"cid": f"C{n:03d}", "city": city, "text": "x"}
            if data.draw(st.booleans()):
                index[f"C{n:03d}-W01"] = {"cid": f"C{n:03d}", "city": city, "text": "site", "kind": "site"}
    home = pathlib.Path(tempfile.mkdtemp())
    folder = home / "markets" / "m"
    folder.mkdir(parents=True)
    (folder / "meta.json").write_text(json.dumps({"cities": {c: 1 for c in cities}}))
    old = townread.DATA
    townread.DATA = home
    try:
        walls = []
        for seed in range(2):  # the same reviews written in another order, and read afresh
            rows = list(index.items())
            random.Random(seed).shuffle(rows)
            (folder / "index.json").write_text(json.dumps(dict(rows)))
            server._wall.clear(); server._index.clear()
            walls.append(server.wall("m"))
            assert server.wall("m") == walls[-1]
    finally:
        townread.DATA = old
    wall = walls[0]
    assert walls[0] == walls[1]
    ids = [i for c in wall["cities"] for i in c["ids"]]
    reviews = [i for i, v in index.items() if v.get("kind") != "site"]
    assert sorted(ids) == sorted(reviews) and len(ids) == len(set(ids))
    assert [c["city"] for c in wall["cities"]] == [c for c in cities if any(index[i]["city"] == c for i in reviews)]
    for c in wall["cities"]:
        assert all(index[i]["city"] == c["city"] for i in c["ids"])
        runs = [cid for k, cid in enumerate(i[:4] for i in c["ids"]) if k == 0 or c["ids"][k - 1][:4] != cid]
        assert len(runs) == len(set(runs))  # one business's reviews side by side


@settings(max_examples=60, deadline=None)
@given(st.data())
def test_the_passes_reported_during_a_count_add_up_to_the_count_stored(data):
    import time
    from townread import audit, server
    ids = [f"C{n:03d}-R01" for n in range(1, data.draw(st.integers(1, 30)) + 1)]
    index = {i: {"cid": i[:4], "city": data.draw(st.sampled_from(["A", "B"])), "text": i} for i in ids}
    k = data.draw(st.integers(1, 4))
    points = [{"title": f"p{n}", "detail": "d", "test": f"test {n}", "evidence": [{"review_id": data.draw(st.sampled_from(ids)), "quote": "q"}],
               "city": data.draw(st.sampled_from(["", "A", "Nowhere"])), "business": data.draw(st.sampled_from(["", "C001", "C999"]))} for n in range(k)]
    grades = st.sampled_from([0.1, 0.5, 0.69, 0.7, 0.79, 0.8, 0.95, 1.0])
    first = {(i, f"test {n}"): data.draw(grades) for i in ids for n in range(k)}
    second = {(i, f"test {n}"): data.draw(grades) for i in ids for n in range(k)}
    answer = {"question": "q", "headline": "h", "points": points}
    job = {"question": "q", "started": time.time(), "error": None, "live": {"stage": "counting", "passes": [], "draft": {"headline": "h", "points": []}}}
    server.ASKING["m", "a"] = job
    seen, since = [], 0

    def poll(_):  # the page asking for what is new, while the count runs
        nonlocal since
        now = server.live("m", "a", since)
        seen.extend(now["passes"]); since = now["next"]

    real = audit.snap_many, audit.snap
    audit.snap_many = lambda reviews, tests, key=None: ([[first[r, t] for t in tests] for r in reviews], 1)
    audit.snap = lambda review, tests, key=None, ask=None: ([second[review, t] for t in tests], 1)
    try:
        checks = audit.count_support(answer, index, on_pass=lambda n, i: job["live"]["passes"].append([n, i]), on_checked=poll, workers=4)
        poll(None)
    finally:
        audit.snap_many, audit.snap = real
        server.ASKING.pop(("m", "a"))
    assert len(seen) == len({tuple(p) for p in seen}) == checks["support_counted"] == sum(p["counted"]["reviews"] for p in answer["points"])
    for n, p in enumerate(answer["points"]):
        assert sorted(i for m, i in seen if m == n) == sorted(p["support_checked"])


@given(st.lists(st.sampled_from(["Bác sĩ rất nhiệt tình", "Very kind staff and the vet was great with my dog", "Pelayanan ramah"]), min_size=1, max_size=6))
def test_a_review_is_put_into_english_once_and_kept_across_a_restart(opened):
    import pathlib, tempfile, townread
    from townread import english as e
    home = pathlib.Path(tempfile.mkdtemp())
    (home / "markets" / "m").mkdir(parents=True)
    old, real, asked = townread.DATA, e.savant, []
    townread.DATA = home
    e.savant = lambda content, *a, **k: (asked.append(content), ({"reviews": [{"number": 1, "already_english": False, "english": "in English"}]}, {}, 1, 1))[1]
    try:
        first = {t: e.english("m", t[:8], t) for t in opened}
        e._kept.clear()  # the server starts again
        again = {t: e.english("m", t[:8], t) for t in opened}
    finally:
        townread.DATA, e.savant = old, real
    assert first == again and len(asked) == len({t for t in opened if not e.looks_english(t)})
    assert all((v is None) == e.looks_english(t) for t, v in first.items())


reviews = st.dictionaries(st.from_regex(r"C00[1-3]-R0[1-9]", fullmatch=True), st.text(alphabet="abcdefghij klmnop", min_size=30, max_size=80), min_size=1, max_size=6)


@settings(max_examples=150, deadline=None)
@given(reviews, st.lists(st.tuples(st.booleans(), st.integers(0, 5), st.integers(0, 40)), max_size=6), text)
def test_a_first_take_shows_at_most_three_points_and_only_quotes_found_in_a_review(reviews, picks, headline):
    from townread.first import checked
    index = {rid: {"cid": rid[:4], "text": body} for rid, body in reviews.items()}
    ids = sorted(index)
    points = []
    for real, which, at in picks:  # a quote cut from a real review, or one no review holds (no review here has a digit in it)
        rid = ids[which % len(ids)]
        cut = index[rid]["text"][at % 8:][:25]
        points.append({"title": "t", "review_id": f"[{rid}]" if at % 2 else rid, "quote": cut if real else f"{cut} 1234567890 not said"})
    take = checked({"headline": headline, "points": points}, index)
    assert take["headline"] == headline and len(take["points"]) <= 3
    for p in take["points"]:
        assert len(p["evidence"]) == 1
        e = p["evidence"][0]
        assert e["quote"] in index[e["review_id"]]["text"] or e["quote"].strip() in index[e["review_id"]]["text"]
    assert len(take["points"]) <= sum(1 for real, _, _ in picks[:3] if real)


@given(st.lists(st.sampled_from(["reading", "writing", "counting", "correcting"]), max_size=40))
def test_each_stage_of_an_answer_is_timed_once_from_when_it_began(told):
    # "writing" is told again with every piece of text that arrives: its time must stay the first one.
    live = {}
    stage = stages(live, time.time())
    seen = []
    for name in told:
        before = dict(live["at"])
        stage(name)
        assert live["stage"] == name and all(live["at"][k] == v for k, v in before.items())
        seen += [name] if name not in seen else []
    assert list(live["at"]) == seen
    times = list(live["at"].values())
    assert all(a <= b for a, b in zip(times, times[1:])) and all(t >= 0 for t in times)
