"""Count what an answer claims. Savant reads the whole market and proposes the points, each with a one-sentence test.
SubQ Snap, a small yes/no model, then reads every review on its own against every test. The number shown for a point
is the number of reviews that pass, so it is a count, not the reader's estimate.
"""
import concurrent.futures as cf, json, time, urllib.error, urllib.request

from .ask import api_key, cost_usd, key_numbers, savant

SNAP = "subq-snap-1.3"
SNAP_PRICE = 0.04  # USD per 1M input tokens; output is not billed
THRESHOLD = 0.5
ASK = ("Does this customer review meet the test? Answer yes only if the review itself says so; a review that is merely about the same "
       "business or topic does not count.\nTest: ")


def snap(review: str, tests: list[str], key: int | None = None) -> tuple[list[float], int]:
    """For one review, Snap's probability that it meets each test, and the tokens it read."""
    body = {"model": SNAP, "state": {"review": review},
            "questions": {f"t{n}": {"type": "noul", "instructions": ASK + t} for n, t in enumerate(tests)}}
    req = urllib.request.Request("https://api.subq.ai/v1/systemone", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + api_key(key), "Content-Type": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
                return [d["answers"][f"t{n}"]["noul"] for n in range(len(tests))], (d.get("usage") or {}).get("input_tokens", 0)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 529) or attempt == 5:
                raise RuntimeError(f"Snap answered {e.code}: {e.read().decode()[:200]}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == 5:
                raise
        time.sleep(2 ** attempt)


def sweep(texts: list[str], tests: list[str], workers: int = 40) -> tuple[list[list[float]], int]:
    """Every review against every test. Returns ([per review: probability per test], tokens read)."""
    keys = key_numbers() or [None]
    with cf.ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda t: snap(t[1], tests, keys[t[0] % len(keys)]), enumerate(texts)))
    return [p for p, _ in out], sum(n for _, n in out)


def judge_many(pairs, workers=40):
    """pairs: [(test, review text)], one test each. Returns ([probability], tokens read)."""
    keys = key_numbers() or [None]
    with cf.ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda t: snap(t[1][1], [t[1][0]], keys[t[0] % len(keys)]), enumerate(pairs)))
    return [p[0] for p, _ in out], sum(n for _, n in out)


def tally(answer: dict, index: dict, ids: list[str], probs: list[list[float]]) -> dict:
    """Write the counts into the answer: per point, the reviews that pass its test, in total and by city."""
    points = answer.get("points", [])
    listed_total = counted_total = 0
    for n, point in enumerate(points):
        passed = [i for i, p in zip(ids, probs) if p[n] >= THRESHOLD]
        asked = "support" in point
        listed = {i.strip().strip("[]") for i in point.pop("support", [])} & set(index)
        by_city: dict[str, int] = {}
        for i in passed:
            by_city[index[i].get("city") or ""] = by_city.get(index[i].get("city") or "", 0) + 1
        point["counted"] = {"reviews": len(passed), "by_city": by_city} | ({"listed_by_savant": len(listed), "listed_and_counted": len(listed & set(passed)), "listed_ids": sorted(listed)} if asked else {})
        point["support_checked"] = passed
        listed_total += len(listed); counted_total += len(passed)
    return {"support_listed": listed_total, "support_counted": counted_total}


def count_support(answer: dict, index: dict) -> dict:
    """Have Snap read every review of the market against every point's test, and write the counts into the answer."""
    tests = [p.get("test") or f"{p['title']}. {p['detail']}" for p in answer.get("points", [])]
    if not tests:
        return {}
    ids = sorted(index)
    started = time.time()
    probs, tokens = sweep([index[i]["text"] for i in ids], tests)
    return tally(answer, index, ids, probs) | {"snap_tokens": tokens, "snap_cost_usd": round(tokens * SNAP_PRICE / 1e6, 4), "snap_seconds": round(time.time() - started)}


_s, _i = {"type": "string"}, {"type": "integer"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
REVISION = _obj({"headline": _s, "points": {"type": "array", "items": _obj({"number": _i, "title": _s, "detail": _s})}})
MIN_REVIEWS = 3  # a point backed by fewer counted reviews than this is removed


def audit_report(question: str, answer: dict, index: dict, city_totals: dict) -> str:
    """What the reader gets back after the count: its draft, the real numbers, and the reviews it got wrong or missed."""
    lines = [f"Question: {question}", f"Your draft headline: {answer['headline']}", ""]
    for n, p in enumerate(answer["points"], 1):
        c = p["counted"]
        per_city = ", ".join(f"{city} {c['by_city'].get(city, 0)} of {total}" for city, total in city_totals.items())
        own = f" You listed {c['listed_by_savant']}, of which {c['listed_and_counted']} pass." if "listed_by_savant" in c else ""
        lines += [f"Point {n}: {p['title']}", f"  Your detail: {p['detail']}", f"  Its test: {p['test']}",
                  f"  Reviews that pass the test, counted one by one: {c['reviews']} ({per_city}).{own}"]
        quoted = {e["review_id"] for e in p["evidence"]}
        missed = [i for i in p["support_checked"] if i not in quoted][:6]
        if missed:
            lines.append("  Some reviews that pass the test:")
            lines += [f"    [{i}] ({index[i].get('city')}) {index[i]['text'][:300]}" for i in missed]
        if p.get("dropped"):
            lines.append(f"  Quotes of yours that could not be found in any review and were removed: {len(p['dropped'])}")
        lines.append("")
    return "\n".join(lines)


def revise(question: str, answer: dict, index: dict, key: int | None = None) -> dict:
    """Hand the count back to Savant and have it rewrite the answer to match. Evidence, tests and counts stay as they are;
    only the wording and the order change, and points too thin to stand are removed."""
    city_totals: dict[str, int] = {}
    for r in index.values():
        city_totals[r.get("city") or ""] = city_totals.get(r.get("city") or "", 0) + 1
    content = ("You answered a question from a large set of customer reviews. Each point of your answer came with a test, and every review has now been "
               "checked against every test one by one. Below is your draft with the real counts.\n\n" + audit_report(question, answer, index, city_totals) +
               "\nRewrite the answer so that it agrees with the counts.\n"
               f"- Keep only points whose test at least {MIN_REVIEWS} reviews pass, and put the points with the most reviews first.\n"
               "- For each point you keep, give its number from the draft, a title and a detail of one or two plain sentences. Say nothing the counts "
               "contradict: if you compare cities or businesses, the comparison must match the counts and the share of each city's reviews.\n"
               "- Do not state exact counts in the text; they are shown next to it.\n"
               "- headline: the answer to the question in one plain sentence, true to the counts.")
    new, usage, seconds, _ = savant(content, REVISION, effort="low", key=key)
    points = answer["points"]
    kept, seen = [], set()
    for row in new["points"]:
        n = row["number"] - 1
        if 0 <= n < len(points) and n not in seen and points[n]["counted"]["reviews"] >= MIN_REVIEWS:
            seen.add(n)
            kept.append(points[n] | {"title": row["title"], "detail": row["detail"], "draft": {"title": points[n]["title"], "detail": points[n]["detail"]}})
    if not kept:  # nothing usable came back: keep the draft rather than show an empty answer
        return {"revised": False}
    removed = [{"title": p["title"], "reviews": p["counted"]["reviews"]} for n, p in enumerate(points) if n not in seen]
    answer.update({"draft_headline": answer["headline"], "headline": new["headline"], "points": kept, "removed_points": removed})
    return {"revised": True, "points_removed": len(removed), "revise_seconds": seconds, "revise_cost_usd": cost_usd(usage)}
