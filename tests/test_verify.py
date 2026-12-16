"""The page's trust claim rests on one rule: a quote counts only if it is in the cited review word for word."""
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
    assert checks == {"evidence": 1, "real_reviews": 0, "exact_quotes": 0}


def test_curly_quotes_case_and_spacing_do_not_count_as_differences():
    review = "They  didn’t ANSWER the phone.\nWe waited 3 hours."
    assert quote_span("they didn't answer the phone", review) == (0, 29)
    assert quote_span("we waited 2 hours", review) is None
