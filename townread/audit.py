"""Count what an answer claims. Savant reads the whole market and proposes the points, each with a one-sentence test.
SubQ Snap, a small yes/no model, then reads every review on its own against every test. The number shown for a point
is the number of reviews that pass, so it is a count, not the reader's estimate.
"""
import argparse, concurrent.futures as cf, json, random, re, threading, time, urllib.error, urllib.request

from .ask import api_key, cost_usd, key_numbers, savant

SNAP = "subq-snap-1.3"
SNAP_PRICE = 0.04  # USD per 1M input tokens; output is not billed
THRESHOLD = 0.5  # Snap thinks it more likely than not: the cut-off for finding every review that might say something
SURE = 0.8       # the cut-off for counting. bench/counts.py: 86% of reviews counted at 0.5 hold, 93% at 0.8, and the totals come out closer to the judges'
PER_MINUTE = 1000  # Snap allows 1,200 requests a minute per key; stay under it
_pace, _next = threading.Lock(), {}


def wait_turn(key):
    """Space this process's Snap calls on one key evenly, so a sweep never bursts past the per-minute limit."""
    with _pace:
        at = max(_next.get(key, 0.0), time.monotonic())
        _next[key] = at + 60 / PER_MINUTE
    time.sleep(max(0.0, at - time.monotonic()))
ASK = ("Does this customer review meet the test? Answer yes only if the review itself says so; a review that is merely about the same "
       "business or topic does not count.\nTest: ")


def snap(review: str, tests: list[str], key: int | None = None, ask: str = ASK) -> tuple[list[float], int]:
    """For one review, Snap's probability that it meets each test, and the tokens it read."""
    body = {"model": SNAP, "state": {"review": review},
            "questions": {f"t{n}": {"type": "noul", "instructions": ask + t} for n, t in enumerate(tests)}}
    req = urllib.request.Request("https://api.subq.ai/v1/systemone", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + api_key(key), "Content-Type": "application/json"})
    for attempt in range(40):
        wait_turn(key)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
                return [d["answers"][f"t{n}"]["noul"] for n in range(len(tests))], (d.get("usage") or {}).get("input_tokens", 0)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 529) or attempt == 39:
                raise RuntimeError(f"Snap answered {e.code}: {e.read().decode()[:200]}") from None
            # Over the limit (another process may share the key): nothing was charged, so wait and send again.
            time.sleep(random.uniform(5, 20) if e.code == 429 else min(30, 2 ** attempt))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 39:
                raise
            time.sleep(min(30, 2 ** attempt))


def snap_many(reviews: list[str], tests: list[str], key: int | None = None) -> tuple[list[list[float]], int]:
    """Several reviews in one Snap call: one question per review and test. Returns ([per review: probability per test], tokens read)."""
    body = {"model": SNAP, "state": {f"review_{i + 1}": r for i, r in enumerate(reviews)},
            "questions": {f"r{i}t{n}": {"type": "noul", "instructions": f"Look only at review_{i + 1}. " + ASK + t} for i in range(len(reviews)) for n, t in enumerate(tests)}}
    req = urllib.request.Request("https://api.subq.ai/v1/systemone", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + api_key(key), "Content-Type": "application/json"})
    for attempt in range(40):
        wait_turn(key)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read())
                return [[d["answers"][f"r{i}t{n}"]["noul"] for n in range(len(tests))] for i in range(len(reviews))], (d.get("usage") or {}).get("input_tokens", 0)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 529) or attempt == 39:
                raise RuntimeError(f"Snap answered {e.code}: {e.read().decode()[:200]}") from None
            time.sleep(random.uniform(5, 20) if e.code == 429 else min(30, 2 ** attempt))
        except (urllib.error.URLError, TimeoutError):
            if attempt == 39:
                raise
            time.sleep(min(30, 2 ** attempt))


BATCH = 4  # reviews per Snap call. bench/batch.py: as accurate as one a call (90% against 93% precise, 140 against 139 of 147 found), a quarter of the calls


def sweep(texts: list[str], tests: list[str], workers: int = 60) -> tuple[list[list[float]], int]:
    """Every review against every test. Returns ([per review: probability per test], tokens read)."""
    keys = key_numbers() or [None]
    groups = [texts[n:n + BATCH] for n in range(0, len(texts), BATCH)]
    with cf.ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda g: snap_many(g[1], tests, keys[g[0] % len(keys)]), enumerate(groups)))
    return [p for rows, _ in out for p in rows], sum(n for _, n in out)


def judge_many(pairs, workers=40):
    """pairs: [(test, review text)], one test each. Returns ([probability], tokens read)."""
    keys = key_numbers() or [None]
    with cf.ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda t: snap(t[1][1], [t[1][0]], keys[t[0] % len(keys)]), enumerate(pairs)))
    return [p[0] for p, _ in out], sum(n for _, n in out)


def tally(answer: dict, index: dict, ids: list[str], probs: list[list[float]]) -> dict:
    """Write the counts into the answer: per point, the reviews that pass its test, in total and by city.
    A point about one business is counted among that business's reviews only, and a point about one city among that city's."""
    points = answer.get("points", [])
    per_city: dict[str, int] = {}
    per_business: dict[str, int] = {}
    for i in ids:
        per_city[index[i].get("city") or ""] = per_city.get(index[i].get("city") or "", 0) + 1
        per_business[index[i].get("cid")] = per_business.get(index[i].get("cid"), 0) + 1
    listed_total = counted_total = 0
    for n, point in enumerate(points):
        business = (re.search(r"C\d{3,4}", point.get("business") or "") or [""])[0]
        business = point["business"] = business if business in per_business else ""
        city = point.get("city") if not business and point.get("city") in per_city and len(per_city) > 1 else ""
        point["city"] = city
        inside = lambda i: index[i].get("cid") == business if business else (not city or index[i].get("city") == city)
        hits = [(i, p[n]) for i, p in zip(ids, probs) if p[n] >= SURE and inside(i)]
        passed = [i for i, _ in hits]
        asked = "support" in point
        listed = {i.strip().strip("[]") for i in point.pop("support", [])} & set(index)
        by_city: dict[str, int] = {}
        for i in passed:
            by_city[index[i].get("city") or ""] = by_city.get(index[i].get("city") or "", 0) + 1
        point["counted"] = {"reviews": len(passed), "of": per_business[business] if business else per_city[city] if city else len(ids), "by_city": by_city} | (
            {"listed_by_savant": len(listed), "listed_and_counted": len(listed & set(passed)), "listed_ids": sorted(listed)} if asked else {})
        point["support_checked"] = passed
        point["support_scores"] = [round(p, 2) for _, p in hits]  # Snap's probability for each counted review, in the same order
        listed_total += len(listed); counted_total += len(passed)
    return {"support_listed": listed_total, "support_counted": counted_total}


def count_support(answer: dict, index: dict) -> dict:
    """Have Snap read every review of the market against every point's test, and write the counts into the answer."""
    tests = [p.get("test") or f"{p['title']}. {p['detail']}" for p in answer.get("points", [])]
    if not tests:
        return {}
    ids = sorted(i for i in index if index[i].get("kind") != "site")  # reviews only: a business's own website is not a customer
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
        per_city = (f"counted among that business's {c['of']} reviews only, because the point is about one business" if p.get("business") else
                    f"counted among {p['city']}'s {c['of']} reviews only, because the point is about that city" if p.get("city") else
                    ", ".join(f"{city} {c['by_city'].get(city, 0)} of {total}" for city, total in city_totals.items()))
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


def recount(answer: dict, index: dict) -> bool:
    """Apply the current cut-off to an answer counted at a lower one, from the probabilities kept with it. True if anything changed."""
    changed = False
    for point in answer["points"]:
        scores = point.get("support_scores")
        if not scores or min(scores) >= SURE:
            continue
        hits = [(i, s) for i, s in zip(point["support_checked"], scores) if s >= SURE]
        by_city: dict[str, int] = {}
        for i, _ in hits:
            by_city[index[i].get("city") or ""] = by_city.get(index[i].get("city") or "", 0) + 1
        point["counted"] |= {"reviews": len(hits), "by_city": by_city}
        point["support_checked"], point["support_scores"] = [i for i, _ in hits], [s for _, s in hits]
        if "draft" in point:  # the correction was written for the old counts: go back to the draft and correct again
            point.update(point.pop("draft"))
        changed = True
    if changed:
        answer["checks"]["support_counted"] = sum(p["counted"]["reviews"] for p in answer["points"])
        answer["checks"].pop("revised", None)
        answer["headline"] = answer.pop("draft_headline", answer["headline"])
    return changed


def audit_stored(market: str, answer_id: str, key: int | None = None, later=None) -> dict | None:
    """Count and correct an answer already on disk. Returns its checks, or None if it has nothing to count or is done.
    With `later` (a thread pool), the correction runs there, so the next count does not wait for Savant."""
    from . import market_dir
    from .corpus import put
    path = market_dir(market) / "answers" / f"{answer_id}.json"
    a = json.loads(path.read_text())
    if not a["points"] or not all(p.get("test") for p in a["points"]):
        return None
    index = json.loads((market_dir(market) / "index.json").read_text())
    counted = all("counted" in p for p in a["points"])
    if counted and recount(a, index):
        put(path, json.dumps(a, ensure_ascii=False, indent=1))
    if counted and "revised" in a["checks"]:
        return None
    if not counted:  # counted but not corrected means the correction was cut short: only that is done again
        a["checks"] |= count_support(a, index)
        put(path, json.dumps(a, ensure_ascii=False, indent=1))

    def correct():
        a["checks"] |= revise(a["question"], a, index, key)
        put(path, json.dumps(a, ensure_ascii=False, indent=1))
    later.submit(correct) if later else correct()
    return a["checks"]


if __name__ == "__main__":
    from . import DATA
    ap = argparse.ArgumentParser(description="Count and correct stored answers that have not been through it yet.")
    ap.add_argument("markets", nargs="*", help="default: every market, largest first"); ap.add_argument("--watch", type=int, default=0, help="keep looking for new answers for this many minutes")
    a = ap.parse_args()
    until, keys, n, sent = time.time() + a.watch * 60, key_numbers() or [None], 0, set()
    with cf.ThreadPoolExecutor(8) as later:
        while True:
            slugs = a.markets or sorted((d.name for d in (DATA / "markets").iterdir() if (d / "answers").is_dir() and (d / "index.json").exists()),
                                        key=lambda s: -(DATA / "markets" / s / "index.json").stat().st_size)
            did = 0
            for slug in slugs:
                for f in sorted((DATA / "markets" / slug / "answers").glob("*.json")):
                    if f in sent:  # its correction is on its way: one is enough
                        continue
                    n += 1
                    c = audit_stored(slug, f.stem, keys[n % len(keys)], later)
                    if c:
                        did += 1; sent.add(f)
                        print(f"{slug} {f.stem}: {c.get('support_counted')} reviews counted, Snap {c.get('snap_seconds')} s ${c.get('snap_cost_usd')}", flush=True)
            if time.time() >= until and not did:
                break
            if not did:
                time.sleep(20)
