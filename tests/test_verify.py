"""The page's trust claim rests on one rule: a quote counts only if it is in the cited review word for word."""
import json

from hypothesis import given, strategies as st

from townread.verify import check_answer, norm, quote_span

text = st.text(alphabet=st.characters(codec="utf-8", exclude_categories=("Cs", "Cc")), min_size=1, max_size=300)


@given(text, st.data())
def test_any_passage_of_a_review_is_found_where_it_is(review, data):
    start = data.draw(st.integers(0, len(review) - 1))
    end = data.draw(st.integers(start + 1, len(review)))
    passage = review[start:end]
    if not norm(passage).strip(' ."'):
        return
    span = quote_span(passage, review)
    assert span is not None
    # The highlighted stretch reads the same as the quote, apart from case, spacing and curly punctuation.
    assert norm(passage).strip(' ."') in norm(review[span[0]:span[1]])


@given(text, text)
def test_a_quote_is_accepted_only_if_the_review_contains_it(quote, review):
    q = norm(quote).strip(' ."')
    if quote_span(quote, review) is not None:
        assert q and q in norm(review)
    elif q:
        assert q not in norm(review)


@given(text)
def test_evidence_from_a_review_that_does_not_exist_never_passes(quote):
    answer = {"points": [{"evidence": [{"review_id": "[C999-R99]", "quote": quote}]}]}
    checks = check_answer(answer, {"C001-R01": {"text": quote}})
    assert checks["evidence"] == 1 and checks["real_reviews"] == 0 and checks["exact_quotes"] == 0


def test_curly_quotes_case_and_spacing_do_not_count_as_differences():
    review = "They  didn’t ANSWER the phone.\nWe waited 3 hours."
    assert quote_span("they didn't answer the phone", review) == (0, 29)
    assert quote_span("we waited 2 hours", review) is None


reviews = st.dictionaries(st.from_regex(r"C00[1-3]-R0[1-9]", fullmatch=True), text.map(lambda t: {"text": t}), min_size=1, max_size=6)
evidence = st.lists(st.fixed_dictionaries({"review_id": st.from_regex(r"\[?C00[1-4]-R0[1-9]\]?", fullmatch=True), "quote": text}), max_size=6)


@given(reviews, evidence, st.data())
def test_whatever_the_model_cites_only_verified_quotes_stay_on_show(index, made_up, data):
    # Mix invented evidence with real passages cited under the right id and under a wrong one.
    real = []
    for rid in data.draw(st.lists(st.sampled_from(sorted(index)), max_size=4)):
        cite_as = data.draw(st.sampled_from(sorted(index)))
        real.append({"review_id": cite_as, "quote": index[rid]["text"]})
    answer = {"points": [{"evidence": made_up + real}]}
    checks = check_answer(answer, index)
    point = answer["points"][0]
    for ev in point["evidence"]:
        start, end = ev["span"]
        assert norm(ev["quote"]).strip(' ."') in norm(index[ev["review_id"]]["text"][start:end])
    assert checks["evidence"] == len(made_up) + len(real) == len(point["evidence"]) + len(point["dropped"])
    assert checks["exact_quotes"] + checks["moved"] == len(point["evidence"]) and checks["dropped"] == len(point["dropped"])
    # Checking again changes nothing: evidence that was re-pointed stays where it was put.
    before = json.dumps(answer, sort_keys=True)
    assert check_answer(answer, index) == checks and json.dumps(answer, sort_keys=True) == before


@given(st.sets(st.tuples(st.integers(1, 1200), st.sampled_from("RW"), st.integers(1, 99)), min_size=1, max_size=30), st.data())
def test_an_id_with_other_zeros_is_the_same_review(keys, data):
    """However Savant pads the numbers of an id, it resolves to the review that has those numbers, and to nothing else."""
    from townread.verify import resolver
    index = {f"C{c:03d}-{k}{n:02d}": {} for c, k, n in keys}
    resolve = resolver(index)
    c, k, n = data.draw(st.sampled_from(sorted(keys)))
    written = f"C{'0' * data.draw(st.integers(0, 2))}{c}-{k}{'0' * data.draw(st.integers(0, 3))}{n}"
    assert resolve(data.draw(st.sampled_from([written, f"[{written}]", f" {written} ", written.lower()]))) == f"C{c:03d}-{k}{n:02d}"
    other = (data.draw(st.integers(1, 1200)), k, data.draw(st.integers(1, 99)))
    assert (resolve(f"C{other[0]}-{k}{other[2]:04d}") in index) == (other in keys)
    assert resolve("not an id") == "not an id"


@given(st.lists(st.sampled_from(["", '{"points": [{"ti', 'data: not json at all']), max_size=4))
def test_an_answer_cut_short_is_asked_again(broken):
    """A stream that ends with nothing, or with part of an answer, is never taken as the answer: Savant is asked again,
    and after three such streams in a row the request fails in words."""
    import io, pytest, urllib.request
    from townread import ask
    good = '{"points": []}'
    streams = [b"".join(f"data: {__import__('json').dumps({'choices': [{'delta': {'content': piece}}]})}\n".encode() for piece in ([body[:5], body[5:]] if body else []))
               + b"data: [DONE]\n" for body in broken + [good]]
    real, real_key, sent = urllib.request.urlopen, ask.api_key, []
    urllib.request.urlopen = lambda req, timeout=None: (sent.append(1), io.BytesIO(streams[len(sent) - 1]))[1]
    ask.api_key = lambda key=None: "none"
    try:
        if len(broken) >= 3:
            with pytest.raises(RuntimeError, match="three times"):
                ask.savant("text", {})
            assert len(sent) == 3
        else:
            assert ask.savant("text", {})[0] == {"points": []} and len(sent) == len(broken) + 1
    finally:
        urllib.request.urlopen, ask.api_key = real, real_key
