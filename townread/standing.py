"""Where one business stands against its market, from the counts alone: no new model calls.

Every counted point of every answer is a finding with the set of reviews that pass its test. For one business and one
finding, compare how many of its reviews pass with how many would for a business in the same city whose reviewers gave
the same star ratings. Comparing like with like matters: the scrape reads each business's newest, lowest rated and most
relevant reviews, so a business with thousands of reviews shows a harsher sample than one with forty, and a plain share
would make every large business look worse.
"""
import math

STANDS_OUT = 2.6   # standard deviations from the expected count before a finding is shown for a business
MIN_REVIEWS = 3    # and at least this many reviews said it (or were expected to, when it is said less than expected)
SAME_FINDING = 0.5  # two findings whose passing reviews overlap this much (Jaccard) are one finding asked twice


def star(review: dict) -> int | None:
    """A review's star rating as a whole number, however the scrape wrote it."""
    try:
        return round(float(review.get("rating")))
    except (TypeError, ValueError):
        return None


def findings(answers: list[dict], index: dict) -> list[dict]:
    """Every counted point across a market's answers, without near-duplicates, largest first."""
    out = []
    for a in answers:
        for p in a.get("points", []):
            passed = set(p.get("support_checked") or []) & set(index)
            if "counted" not in p or p.get("business") or len(passed) < MIN_REVIEWS:  # a point about one business compares nothing
                continue
            stars = [n for n in (star(index[i]) for i in passed) if n]
            mean = sum(stars) / len(stars) if stars else 3
            said = (p.get("test") or "").strip().rstrip(".")
            label = "Reviewers say " + said[len("The reviewer says "):] if said.startswith("The reviewer says ") else p["title"]
            out.append({"title": label, "question": a["question"], "answer": a["id"], "city": p.get("city") or "", "passed": passed,
                        "tone": "complaint" if mean <= 2.5 else "praise" if mean >= 4 else "mixed"})
    out.sort(key=lambda f: (-len(f["passed"]), f["answer"], f["title"]))
    kept = []
    for f in out:
        if not any(len(f["passed"] & k["passed"]) / len(f["passed"] | k["passed"]) >= SAME_FINDING and f["city"] == k["city"] for k in kept):
            kept.append(f)
    return kept


def expected(finding: dict, index: dict) -> dict[str, tuple[int, float, float]]:
    """Per business the finding applies to: (reviews of its that pass, the number expected, the variance of that number).

    The expected number adds up, over the business's reviews, the share of its city's reviews with the same star rating
    that pass. So within a city the expected numbers always add up to the real ones.
    """
    seen: dict[tuple, list[int]] = {}
    for i, r in index.items():
        if finding["city"] and r.get("city") != finding["city"]:
            continue
        cell = seen.setdefault((r.get("city"), star(r)), [0, 0])
        cell[0] += i in finding["passed"]; cell[1] += 1
    out: dict[str, list] = {}
    for i, r in index.items():
        if finding["city"] and r.get("city") != finding["city"]:
            continue
        hit, total = seen[r.get("city"), star(r)]
        rate = hit / total
        row = out.setdefault(r["cid"], [0, 0.0, 0.0])
        row[0] += i in finding["passed"]; row[1] += rate; row[2] += rate * (1 - rate)
    return {cid: tuple(v) for cid, v in out.items()}


def standing(answers: list[dict], index: dict) -> dict:
    """{"findings": how many were compared, "by_business": {business id: [what it stands out for, strongest first]}}."""
    fs = findings(answers, index)
    by_business: dict[str, list] = {}
    for f in fs:
        for cid, (said, exp, var) in expected(f, index).items():
            if var <= 0:
                continue
            z = (said - exp) / math.sqrt(var)
            if (z >= STANDS_OUT and said >= MIN_REVIEWS) or (z <= -STANDS_OUT and exp >= MIN_REVIEWS):
                mine = sorted(i for i in f["passed"] if index[i]["cid"] == cid)
                by_business.setdefault(cid, []).append({"title": f["title"], "question": f["question"], "answer": f["answer"], "tone": f["tone"],
                                                        "more": z > 0, "said": said, "expected": round(exp, 1), "z": round(z, 1), "reviews": mine[:4]})
    for rows in by_business.values():
        rows.sort(key=lambda r: -abs(r["z"]))
    return {"findings": len(fs), "by_business": by_business}


def trend(passed, index: dict) -> dict | None:
    """Is a finding said more often lately? Compares the newer half with the older half of each business's latest reviews.

    Google hands over a business's 20 newest reviews, so that stretch is the only one read in full; older reviews in the
    prompt were picked for being low rated or relevant, and counting them by date would show a trend that is not there.
    Each business gives as many reviews to one half as to the other, so both halves hold the same mix of businesses.
    """
    passed, per = set(passed), {}
    for i, r in index.items():
        if r.get("latest"):
            per.setdefault(r["cid"], []).append((r["latest"], i in passed))
    newer, older = [0, 0], [0, 0]
    for rows in per.values():
        rows.sort()
        half = len(rows) // 2
        for side, part in ((newer, rows[:half]), (older, rows[len(rows) - half:])):
            side[0] += sum(hit for _, hit in part); side[1] += len(part)
    if not newer[1]:
        return None
    pooled = (newer[0] + older[0]) / (newer[1] + older[1])
    spread = math.sqrt(pooled * (1 - pooled) * (1 / newer[1] + 1 / older[1]))
    z = (newer[0] / newer[1] - older[0] / older[1]) / spread if spread else 0.0
    return {"newer": newer, "older": older, "z": round(z, 1), "clear": abs(z) >= STANDS_OUT}
