"""Ask one question through a running server and time what reaches the page: Savant's first take, the first finding written, the last, the first pass,
the count readable through /api/answer, and the final answer. Also the longest stretch in which /api/live brought nothing new.

  python -m bench.live sydney "What do pet owners say about after-hours care?" [--port 4361] [--out data/experiments/live-server/x.json]
"""
import argparse, json, pathlib, time, urllib.error, urllib.request

from townread import DATA, market_dir


def get(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def run(market, question, port=4361, poll=0.25):
    base = f"http://127.0.0.1:{port}"
    req = urllib.request.Request(base + "/api/ask", data=json.dumps({"market": market, "question": question}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req) as r:
        aid = json.loads(r.read())["id"]
    at, since, passes, last, gaps, stages = {}, 0, [], None, [], []
    mark = lambda k: at.setdefault(k, round(time.time() - t0, 2))
    changed_at = time.time()
    while True:
        code, live = get(base, f"/api/live?market={market}&id={aid}&since={since}")
        now = time.time()
        if code == 404:
            mark("final")
            break
        t0 = live.get("started", t0)  # the server's own clock of when Ask was pressed
        if live.get("error"):
            raise SystemExit(f"failed: {live['error']}")
        if not stages or stages[-1][0] != live["stage"]:
            stages.append((live["stage"], round(now - t0, 2)))
        if live.get("first"):
            mark("first_take")
        points = live["draft"]["points"]
        if live["stage"] == "writing":
            if points:
                mark("first_finding")
            if points and len(points) != at.get("_n"):
                at["_n"], at["last_finding_appeared"] = len(points), round(now - t0, 2)
        else:
            if live["stage"] != "reading":
                mark("writing_done")
        if live["passes"]:
            mark("first_pass")
            passes += live["passes"]
        since = live["next"]
        seen = (live["stage"], json.dumps(live["draft"]), live["checked"], len(passes))
        if seen != last:
            if live["stage"] != "reading" and last and last[0] != "reading":
                gaps.append(round(now - changed_at, 2))
            last, changed_at = seen, now
        if live["stage"] in ("counting", "correcting") and "count_readable" not in at:
            c, a = get(base, f"/api/answer?market={market}&id={aid}")
            if c == 200 and a.get("points") and all("counted" in p for p in a["points"]):
                mark("count_readable")
                at["_lit"] = {p["title"]: len(p["lit"]) for p in a["points"]}
        time.sleep(poll)
    a = json.loads((market_dir(market) / "answers" / f"{aid}.json").read_text())
    usage = a.get("usage") or {}
    reading_seconds = next((t for s, t in stages if s == "writing"), None)
    return {"market": market, "question": question, "id": aid, "seconds_from_ask": {k: v for k, v in at.items() if not k.startswith("_")},
            "stages": stages, "longest_silence_while_reading": reading_seconds,
            "longest_silence_after_first_word": max(gaps or [0]), "silences_over_2s_after_first_word": sorted(g for g in gaps if g > 2),
            "prompt_tokens": usage.get("prompt_tokens"), "cached_tokens": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            "first_token_seconds_inside_savant": a.get("first_token_seconds"), "read_seconds": a.get("seconds"),
            "points_written": len(a.get("removed_points", [])) + len(a["points"]),
            "passes_reported": len(passes), "passes_by_point": [sum(1 for n, _ in passes if n == k) for k in range(max([n for n, _ in passes] or [-1]) + 1)],
            "lit_when_count_readable": at.get("_lit"), "first_count_stored": a["checks"].get("support_counted"), "checks": a["checks"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("market"); ap.add_argument("question"); ap.add_argument("--port", type=int, default=4361)
    ap.add_argument("--out")
    a = ap.parse_args()
    out = run(a.market, a.question, a.port)
    path = pathlib.Path(a.out or DATA / "experiments" / "live-server" / f"{a.market}-{int(time.time())}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: out[k] for k in ("seconds_from_ask", "cached_tokens", "prompt_tokens", "passes_reported", "first_count_stored")}))
