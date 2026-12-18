"""Count what an answer claims. Savant reads the whole market and proposes the points, each with a one-sentence test.
SubQ Snap, a small yes/no model, then reads every review on its own against every test. The number shown for a point
is the number of reviews that pass, so it is a count, not the reader's estimate.
"""
import argparse, concurrent.futures as cf, json, random, re, threading, time, urllib.error, urllib.request

from .ask import api_key, cost_usd, key_numbers, savant
from .verify import resolver

SNAP = "subq-snap-1.3"
SNAP_PRICE = 0.04  # USD per 1M input tokens; output is not billed
THRESHOLD = 0.5  # Snap thinks it more likely than not: the cut-off for finding every review that might say something
SURE = 0.8       # what the first look must give for a review to go on to the second
TWICE = 0.7      # what the second, stricter look must give for the review to be counted. bench/doublecheck.py, 536 judged reviews from three
                 # markets: 91% of the reviews that pass the first look hold, 97% of those that pass both, and 90% of the true ones are kept
BUSY = 30 * 60   # seconds an answer stays its asker's to count before a counter running beside it may take it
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
STRICT = ("Decide whether this customer review states the following. Answer yes only if the review says it in so many words, or describes it "
          "happening to the reviewer. Answer no if the review merely fits the theme, if you would have to infer it, or if it says the opposite.\nStatement: ")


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


def reviews_of(index: dict) -> list[str]:
    """The ids of a market's customer reviews: a business's own website is not a customer."""
    return sorted(i for i in index if index[i].get("kind") != "site")


def scope(answer: dict, index: dict, ids: list[str] | None = None):
    """Settle what each point is counted among: a point about one business among that business's reviews only, one about one city
    among that city's. Writes the settled `business` and `city` into the points (doing it twice changes nothing) and returns
    (reviews per city, reviews per business, [per point: whether a review is inside it])."""
    per_city: dict[str, int] = {}
    per_business: dict[str, int] = {}
    for i in reviews_of(index) if ids is None else ids:
        per_city[index[i].get("city") or ""] = per_city.get(index[i].get("city") or "", 0) + 1
        per_business[index[i].get("cid")] = per_business.get(index[i].get("cid"), 0) + 1
    inside = []
    for point in answer.get("points", []):
        business = (re.search(r"C\d{3,4}", point.get("business") or "") or [""])[0]
        business = point["business"] = business if business in per_business else ""
        city = point["city"] = point.get("city") if not business and point.get("city") in per_city and len(per_city) > 1 else ""
        inside.append(lambda i, b=business, c=city: index[i].get("cid") == b if b else (not c or index[i].get("city") == c))
    return per_city, per_business, inside


def tally(answer: dict, index: dict, ids: list[str], probs: list[list[float]]) -> dict:
    """Write the counts into the answer: per point, the reviews that pass its test, in total and by city.
    A point about one business is counted among that business's reviews only, and a point about one city among that city's."""
    points = answer.get("points", [])
    per_city, per_business, inside = scope(answer, index, ids)
    listed_total = counted_total = 0
    resolve = resolver(index)
    for n, point in enumerate(points):
        business, city = point["business"], point["city"]
        hits = [(i, p[n]) for i, p in zip(ids, probs) if p[n] >= SURE and inside[n](i)]
        passed = [i for i, _ in hits]
        asked = "support" in point
        listed = {resolve(i) for i in point.pop("support", [])} & set(index)
        by_city: dict[str, int] = {}
        for i in passed:
            by_city[index[i].get("city") or ""] = by_city.get(index[i].get("city") or "", 0) + 1
        point["counted"] = {"reviews": len(passed), "of": per_business[business] if business else per_city[city] if city else len(ids), "by_city": by_city} | (
            {"listed_by_savant": len(listed), "listed_and_counted": len(listed & set(passed)), "listed_ids": sorted(listed)} if asked else {})
        point["support_checked"] = passed
        point["support_scores"] = [round(p, 2) for _, p in hits]  # Snap's probability for each counted review, in the same order
        listed_total += len(listed); counted_total += len(passed)
    return {"support_listed": listed_total, "support_counted": counted_total}


def count_support(answer: dict, index: dict, on_pass=None, on_checked=None, workers: int = 60) -> dict:
    """Have Snap read every review of the market against every point's test, twice, and write the counts into the answer.
    A review that passes the first look is read again at once, alone, under the stricter instruction, so each pass is known as soon as it
    is sure: `on_pass(point number, review id)` is called for exactly the passes the stored count holds, and `on_checked(reviews read)` as
    the first look goes. The quoted reviews are read first, because they are the likeliest to pass."""
    points = answer.get("points", [])
    tests = [p.get("test") or f"{p['title']}. {p['detail']}" for p in points]
    if not tests:
        return {}
    ids = reviews_of(index)
    _, _, inside = scope(answer, index, ids)
    quoted = {e["review_id"] for p in points for e in p.get("evidence", [])}
    order = sorted(ids, key=lambda i: i not in quoted)
    groups = [order[n:n + BATCH] for n in range(0, len(order), BATCH)]
    keys, started, lock = key_numbers() or [None], time.time(), threading.Lock()
    probs, strict, tokens, seen = {}, {}, [0, 0], [0]

    def look_again(i, ns, key):
        ps, used = snap(index[i]["text"], [tests[n] for n in ns], key, STRICT)
        with lock:
            tokens[1] += used
            strict.update({(i, n): p for n, p in zip(ns, ps)})
        for n, p in zip(ns, ps):
            if p >= TWICE and on_pass:
                on_pass(n, i)

    with cf.ThreadPoolExecutor(workers) as first, cf.ThreadPoolExecutor(max(1, workers // 2)) as second:
        reads = {first.submit(snap_many, [index[i]["text"] for i in g], tests, keys[k % len(keys)]): g for k, g in enumerate(groups)}
        later = []
        for done in cf.as_completed(reads):
            rows, used = done.result()
            tokens[0] += used
            for i, row in zip(reads[done], rows):
                probs[i] = row
                ns = [n for n, p in enumerate(row) if p >= SURE and inside[n](i)]
                if ns:
                    later.append(second.submit(look_again, i, ns, keys[len(later) % len(keys)]))
            seen[0] += len(reads[done])
            if on_checked:
                on_checked(seen[0])
        first_seconds = round(time.time() - started)
        for f in later:
            f.result()
    counted = tally(answer, index, ids, [probs[i] for i in ids]) | keep_twice(answer, index, strict)
    return counted | {"snap_tokens": tokens[0], "snap_cost_usd": round(tokens[0] * SNAP_PRICE / 1e6, 4), "snap_seconds": first_seconds,
                      "second_look_reviews": len(later), "second_look_seconds": round(time.time() - started) - first_seconds,
                      "second_look_cost_usd": round(tokens[1] * SNAP_PRICE / 1e6, 4)}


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
    answer.update({"draft_headline": answer["headline"], "headline": new["headline"], "points": kept,
                   "removed_points": answer.get("removed_points", []) + removed})
    return {"revised": True, "points_removed": len(removed), "revise_seconds": seconds, "revise_cost_usd": cost_usd(usage)}


TRANSLATION = _obj({"quotes": {"type": "array", "items": _obj({"number": _i, "english": _s})}})


def translate(answer: dict, key: int | None = None) -> dict:
    """Have Savant put the quotes that are not in English into English, so that anyone can follow the evidence.
    The quote stays as the reviewer wrote it, and that is what was checked; the English is shown beside it as Savant's."""
    quotes = [e for p in answer["points"] for e in p["evidence"]]
    if not quotes:
        return {"translated": 0}
    content = ("Below are numbered quotes from customer reviews. For every quote that is not written entirely in English, give its number and a "
               "faithful English translation of the whole quote: plain words, nothing added, nothing left out, the reviewer's tone kept. Leave out "
               "the quotes that are already entirely in English.\n\n" + "\n".join(f"{n}. {e['quote']}" for n, e in enumerate(quotes, 1)))
    new, usage, seconds, _ = savant(content, TRANSLATION, effort="low", key=key)
    done = 0
    for row in new["quotes"]:
        n, english = row["number"] - 1, row["english"].strip()
        if 0 <= n < len(quotes) and english and english.lower() != quotes[n]["quote"].strip().lower():
            quotes[n]["english"] = english
            done += 1
    return {"translated": done, "translate_seconds": seconds}


def second_look(answer: dict, index: dict) -> dict:
    """Read every counted review once more, alone, under the stricter instruction, and count only the reviews that pass both times.
    Each point keeps `support_strict`, the second look's probability for every review it still counts. Points that have it are left alone."""
    points = [(n, p) for n, p in enumerate(answer["points"]) if "support_checked" in p and "support_strict" not in p]
    by_review: dict[str, list[int]] = {}
    for n, p in points:
        for i, s in zip(p["support_checked"], p["support_scores"]):
            if s >= SURE:
                by_review.setdefault(i, []).append(n)
    items, keys, started = sorted(by_review.items()), key_numbers() or [None], time.time()
    test = lambda n: answer["points"][n].get("test") or f"{answer['points'][n]['title']}. {answer['points'][n]['detail']}"
    with cf.ThreadPoolExecutor(60) as ex:
        out = list(ex.map(lambda t: snap(index[t[1][0]]["text"], [test(n) for n in t[1][1]], keys[t[0] % len(keys)], STRICT), enumerate(items)))
    strict = {(i, n): p for (i, ns), (ps, _) in zip(items, out) for n, p in zip(ns, ps)}
    tokens = sum(n for _, n in out)
    return keep_twice(answer, index, strict, [n for n, _ in points]) | {
        "second_look_reviews": len(items), "second_look_seconds": round(time.time() - started), "second_look_cost_usd": round(tokens * SNAP_PRICE / 1e6, 4)}


def keep_twice(answer: dict, index: dict, strict: dict, which: list[int] | None = None) -> dict:
    """Keep, in each point (or the points numbered in `which`), only the counted reviews whose second look, `strict[(review id, point number)]`, passes."""
    for n, p in enumerate(answer["points"]):
        if which is not None and n not in which or "support_checked" not in p:
            continue
        keep = [(i, s, strict[(i, n)]) for i, s in zip(p["support_checked"], p["support_scores"]) if strict.get((i, n), 0) >= TWICE]
        by_city: dict[str, int] = {}
        for i, _, _ in keep:
            by_city[index[i].get("city") or ""] = by_city.get(index[i].get("city") or "", 0) + 1
        p["counted"] |= {"reviews": len(keep), "by_city": by_city, "first_look": len(p["support_checked"])}
        p["support_checked"], p["support_scores"], p["support_strict"] = [i for i, _, _ in keep], [s for _, s, _ in keep], [round(t, 2) for _, _, t in keep]
    return {"support_counted": sum(p["counted"]["reviews"] for p in answer["points"] if "counted" in p)}


def undo_correction(answer: dict) -> None:
    """Put an answer back to Savant's draft wording, because its counts changed and the correction has to be written again."""
    for point in answer["points"]:
        if "draft" in point:
            point.update(point.pop("draft"))
    answer["headline"] = answer.pop("draft_headline", answer["headline"])
    answer["checks"].pop("revised", None)


def audit_stored(market: str, answer_id: str, key: int | None = None, later=None) -> dict | None:
    """Count and correct an answer already on disk. Returns its checks, or None if it has nothing to count or is done.
    With `later` (a thread pool), the correction runs there, so the next count does not wait for Savant."""
    from . import market_dir
    from .corpus import put
    path = market_dir(market) / "answers" / f"{answer_id}.json"
    a = json.loads(path.read_text())
    if not a["points"] or not all(p.get("test") for p in a["points"]):
        return None
    if time.time() - a.get("auditing", 0) < BUSY:  # whoever asked is counting it now; if they died, it is ours once the mark is old
        return None
    index = json.loads((market_dir(market) / "index.json").read_text())
    counted = all("counted" in p for p in a["points"])
    if counted and not all("support_strict" in p for p in a["points"]):  # counted before the second look existed
        a["checks"] |= second_look(a, index)
        undo_correction(a)
        put(path, json.dumps(a, ensure_ascii=False, indent=1))
    if counted and "revised" in a["checks"] and "translated" in a["checks"]:
        return None
    if not counted:  # counted but not corrected means the correction was cut short: only what is missing is done again
        a["checks"] |= count_support(a, index)
        put(path, json.dumps(a, ensure_ascii=False, indent=1))

    def correct():
        if "revised" not in a["checks"]:
            a["checks"] |= revise(a["question"], a, index, key)
        if "translated" not in a["checks"]:
            a["checks"] |= translate(a, key)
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
                        print(f"{slug} {f.stem}: {c.get('support_counted')} reviews counted, first look {c.get('snap_seconds')} s, second look {c.get('second_look_seconds')} s", flush=True)
            if time.time() >= until and not did:
                break
            if not did:
                time.sleep(20)
