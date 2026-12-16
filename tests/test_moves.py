"""A customer move is shown only when every part of it can be found in the reviews, whatever the model wrote."""
from hypothesis import given, strategies as st

from townread.moves import REVIEW, check, narrow, own_words
from townread.verify import norm, quote_span

NAMES = {"C001": "Paws and Quills Veterinary Clinic", "C002": "Northgate Animal Hospital", "C003": "Harbour Animal Practice", "C004": "Merry Tails Veterinary Clinic"}
word = st.sampled_from(["we", "moved", "to", "northgate", "Dr", "Santos", "saved", "him", "quills", "HAP", "clinic", "after", "left", "the", "vet"])
review_text = st.lists(word, min_size=3, max_size=25).map(" ".join)
reviews = st.dictionaries(st.tuples(st.sampled_from(sorted(NAMES)), st.integers(1, 4)), review_text, min_size=2, max_size=10).map(
    lambda d: {f"{c}-R{n:02d}": {"cid": c, "clinic": NAMES[c], "text": t} for (c, n), t in d.items()})
cid = st.sampled_from(sorted(NAMES) + ["C009"])


@given(reviews, st.data())
def test_whatever_the_model_lists_a_move_is_kept_only_if_the_reviews_back_every_part_of_it(index, data):
    ids = st.sampled_from(sorted(index) + ["C001-R99"])
    moves = data.draw(st.lists(st.fixed_dictionaries({"review_id": ids, "quote": review_text, "from_business": cid, "to_business": cid, "called": review_text,
                                                      "link_review_id": ids, "link_quote": review_text, "why": st.just("better care")}), max_size=8))
    for i in data.draw(st.lists(st.sampled_from(sorted(index)), max_size=4)):  # and some moves built from what the reviews really say
        words = index[i]["text"].split()
        other = data.draw(st.sampled_from(sorted(set(NAMES) - {index[i]["cid"]})))
        moves.append({"review_id": i, "quote": " ".join(words[:3]), "from_business": index[i]["cid"], "to_business": other, "called": data.draw(st.sampled_from(words)),
                      "link_review_id": data.draw(ids), "link_quote": data.draw(review_text), "why": "better care"})
    kept, dropped = check(moves, index, NAMES)
    own = own_words(NAMES)
    assert len(kept) + sum(dropped.values()) <= len(moves)
    for m in kept:
        review = index[m["review_id"]]
        assert {m["from"], m["to"]} <= set(NAMES) and m["from"] != m["to"] and review["cid"] in (m["from"], m["to"])
        assert quote_span(m["quote"], review["text"]) == tuple(m["span"])
        assert norm(m["called"]) in norm(review["text"])
        other = m["to"] if review["cid"] == m["from"] else m["from"]
        if m["via"] == "name":
            assert set(norm(m["called"]).split()) & own[other]
        elif m["via"] is None:  # matching text cannot show who the other business is: left for Snap to agree or not
            assert not set(norm(m["called"]).split()) & own[other]
        else:
            there = index[m["link"]["review_id"]]
            assert there["cid"] == other and quote_span(m["link"]["quote"], there["text"]) is not None
            assert set(norm(m["called"]).split()) & set(norm(m["link"]["quote"]).split())
    assert len({(m["review_id"], m["from"], m["to"]) for m in kept}) == len(kept)


def test_a_word_most_names_share_does_not_tell_a_business_apart():
    own = own_words({f"C{n:03d}": f"{w} Veterinary Clinic" for n, w in enumerate(["Paws", "Claws", "Tails", "Whiskers", "Northgate"], 1)} | {"C006": "Harbour Animal Practice"})
    assert "paws" in own["C001"] and not {"veterinary", "clinic"} & own["C001"] and "hap" in own["C006"]


def test_a_name_in_another_script_is_kept_for_a_second_opinion_not_told_by_matching():
    index = {"C001-R01": {"cid": "C001", "clinic": "Lotus Pond Pet Hospital", "text": "หมอดูแลดีมาก"},
             "C002-R01": {"cid": "C002", "clinic": "Riverbend Pet Clinic", "text": "รักษาไม่หาย เลยย้ายไปดอกบัว ดีขึ้นมาก"}}
    move = {"review_id": "C002-R01", "quote": "เลยย้ายไปดอกบัว", "from_business": "C002", "to_business": "C001", "called": "ดอกบัว", "link_review_id": "", "link_quote": "", "why": "no recovery"}
    kept, dropped = check([move], index, {"C001": "Lotus Pond Pet Hospital", "C002": "Riverbend Pet Clinic"})
    assert [m["via"] for m in kept] == [None] and not dropped
    assert check([move | {"called": "ดอกบัว สาขาอื่น"}], index, {"C001": "Lotus Pond Pet Hospital", "C002": "Riverbend Pet Clinic"})[0] == []  # words that are not in the review


@given(st.lists(st.tuples(st.integers(1, 6), st.integers(1, 9), st.text("ab \n", max_size=12)), max_size=30, unique_by=lambda t: t[:2]), st.data())
def test_narrow_keeps_every_heading_and_only_the_picked_reviews(reviews, data):
    """The text Savant reads for moves loses no business and holds no review that was not picked."""
    lines = [f"## C{c:03d} | A business" for c in range(1, 7)] + [f"[C{c:03d}-R{r:02d}] 5 stars: {t.replace(chr(10), ' ')}" for c, r, t in reviews]
    ids = [f"C{c:03d}-R{r:02d}" for c, r, _ in reviews]
    keep = set(data.draw(st.lists(st.sampled_from(ids), unique=True))) if ids else set()
    out = narrow("\n".join(lines), keep).split("\n")
    assert [l for l in out if l.startswith("## ")] == lines[:6]
    assert {REVIEW.match(l).group(1) for l in out if REVIEW.match(l)} == keep
