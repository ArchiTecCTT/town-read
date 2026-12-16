"""Check a model's quotes against the reviews it cites. Pure functions, no network."""
import re

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "…": "."})


def norm(s: str) -> str:
    """Fold case, whitespace and curly punctuation, so only real wording differences count."""
    return re.sub(r"\s+", " ", s.translate(_QUOTES)).strip().lower()


def clean_id(review_id: str) -> str:
    return review_id.strip().strip("[]")


def quote_span(quote: str, text: str):
    """Where `quote` sits in `text` (start, end in the original text), or None if it is not there word for word."""
    q = norm(quote).strip(' ."')
    if not q:
        return None
    # Map each character of the normalised text back to its place in the original.
    folded, back = [], []
    prev_space = True
    for i, ch in enumerate(text.translate(_QUOTES)):
        if ch.isspace():
            if not prev_space:
                folded.append(" "); back.append(i)
            prev_space = True
        else:
            low = ch.lower()
            for c in low:
                folded.append(c); back.append(i)
            prev_space = False
    hay = "".join(folded)
    at = hay.find(q)
    if at < 0:
        return None
    return back[at], back[at + len(q) - 1] + 1


def check_answer(answer: dict, index: dict) -> dict:
    """Mark every piece of evidence: does the review exist, and is the quote in it word for word."""
    total = real = exact = 0
    for point in answer.get("points", []):
        for ev in point.get("evidence", []):
            rid = clean_id(ev["review_id"])
            ev["review_id"] = rid
            review = index.get(rid)
            ev["exists"] = review is not None
            span = quote_span(ev["quote"], review["text"]) if review else None
            ev["exact"] = span is not None
            ev["span"] = list(span) if span else None
            total += 1; real += ev["exists"]; exact += ev["exact"]
    return {"evidence": total, "real_reviews": real, "exact_quotes": exact}
