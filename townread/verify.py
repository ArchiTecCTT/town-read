"""Check a model's quotes against the reviews it cites. Pure functions, no network."""
import re

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "…": "."})


def norm(s: str) -> str:
    """Fold case, whitespace and curly punctuation, so only real wording differences count."""
    return re.sub(r"\s+", " ", s.translate(_QUOTES)).strip().lower()


def clean_id(review_id: str) -> str:
    return review_id.strip().strip("[]")


def resolver(index: dict):
    """A function from an id as a model wrote it to the id the review really has. Savant sometimes pads the numbers
    differently (C035-R029 for C035-R29); the numbers decide, not the zeros. An id that matches nothing comes back cleaned."""
    def key(rid):
        m = re.fullmatch(r"C0*(\d+)-([RW])0*(\d+)", clean_id(rid), re.I)
        return (int(m[1]), m[2].upper(), int(m[3])) if m else None
    real = {key(i): i for i in index if key(i)}
    return lambda rid: rid if (rid := clean_id(rid)) in index else real.get(key(rid), rid)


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


MIN_QUOTE = 20  # shorter quotes are too easy to find by accident in some other review


def find_elsewhere(quote: str, index: dict, cited: str, folded: dict):
    """A review other than `cited` that holds `quote` word for word, preferring one of the same business. None if there is none."""
    q = norm(quote).strip(' ."')
    if len(q) < MIN_QUOTE:
        return None
    if not folded:
        folded.update((rid, norm(r["text"])) for rid, r in index.items())
    hits = [rid for rid, text in folded.items() if rid != cited and q in text]
    business = cited.split("-")[0]
    hits.sort(key=lambda rid: (rid.split("-")[0] != business, rid))
    return hits[0] if hits else None


def check_answer(answer: dict, index: dict) -> dict:
    """Check every piece of evidence and keep only what holds.

    A quote stays if it is in the cited review word for word. If it is not, but another review holds it word for
    word, the evidence is re-pointed there and keeps the id it was cited under in `cited_as`. Anything else moves
    to the point's `dropped` list, so nothing on show is unverified.
    """
    folded: dict = {}
    resolve = resolver(index)
    total = exact = moved = dropped = missing = 0
    for point in answer.get("points", []):
        kept, out = [], []
        for ev in point.get("evidence", []) + point.pop("dropped", []):
            rid = resolve(ev.get("cited_as") or ev["review_id"])
            review = index.get(rid)
            ev = {"review_id": rid, "quote": ev["quote"]}
            span = quote_span(ev["quote"], review["text"]) if review else None
            total += 1; missing += review is None
            if span is None:
                other = find_elsewhere(ev["quote"], index, rid, folded)
                if other is None:
                    dropped += 1
                    out.append(ev | {"reason": "no such review" if review is None else "not in the cited review, nor in any other"})
                    continue
                ev |= {"cited_as": rid, "review_id": other}
                span = quote_span(ev["quote"], index[other]["text"])
                moved += 1
            else:
                exact += 1
            kept.append(ev | {"exists": True, "exact": True, "span": list(span)})
        point["evidence"], point["dropped"] = kept, out
    return {"evidence": total, "exact_quotes": exact, "moved": moved, "dropped": dropped, "missing_reviews": missing,
            "real_reviews": total - missing}
