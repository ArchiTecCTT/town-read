"""Whole reviews in English, for a reader who opens a review written in another language. Each review is put into English once and kept
in the market's english.json; a review already in English is kept as null.

  python -m townread.english saigon [--keys 4,5]    # put every review of a market that is not in English into English ahead of time
"""
import argparse, concurrent.futures as cf, json, re, threading, time

from . import market_dir
from .ask import savant, savant_keys
from .corpus import put

_s = {"type": "string"}
def _obj(p): return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
ONE = {"already_english": {"type": "boolean"}, "english": _s}
SCHEMA = _obj({"reviews": {"type": "array", "items": _obj({"number": {"type": "integer"}} | ONE)}})
ASK = ("Put each numbered customer review below into English: the whole review, faithfully, plain words, nothing added, nothing left out, the "
       "reviewer's tone kept. Give every number once. When a review is already written entirely in English, say so and give it back unchanged.\n\n")
BATCH = 30  # reviews per request when a whole market is done ahead of time
_COMMON = set("the and a to was is of my i we they very for with it in not but you are this that were have had them our me so be at all on if "
              "your just can t re s no".split())
_lock, _kept = threading.Lock(), {}


def looks_english(text: str) -> bool:
    """True when a review is plainly English already, so no model is asked: Latin letters only, and English's commonest words making up a
    good share of it. Anything else (Vietnamese, Thai, Indonesian, Tagalog, a mix, or too short to tell) goes to Savant, which may still say it is English."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) < 4 or sum(not w.isascii() for w in words) > len(words) // 20:
        return False
    return sum(w in _COMMON for w in words) >= 0.2 * len(words)


def translate(texts: list[str], key=None) -> list:
    """Each text in English, or None for one already in English, in one Savant request. A text Savant leaves out comes back as False."""
    out, *_ = savant(ASK + "\n\n".join(f"Review {n}:\n{t}" for n, t in enumerate(texts, 1)), SCHEMA, effort="low", key=key)
    got = [False] * len(texts)
    for row in out["reviews"]:
        n = row["number"] - 1
        if 0 <= n < len(texts) and got[n] is False:
            got[n] = None if row["already_english"] or not row["english"].strip() else row["english"].strip()
    return got


def kept(market: str) -> dict:
    """review id -> English (None when it is English already), as stored; read again when another process has added to it."""
    path = market_dir(market) / "english.json"
    stamp = path.stat().st_mtime if path.exists() else None
    with _lock:
        if _kept.get(market, (0,))[0] != stamp:
            _kept[market] = (stamp, json.loads(path.read_text()) if stamp else {})
        return _kept[market][1]


def keep(market: str, found: dict) -> None:
    """Add to the stored English, merging with whatever another process wrote meanwhile."""
    path = market_dir(market) / "english.json"
    with _lock:
        now = (json.loads(path.read_text()) if path.exists() else {}) | found
        put(path, json.dumps(now, ensure_ascii=False))
        _kept[market] = (path.stat().st_mtime, now)


def english(market: str, rid: str, text: str, key=None):
    """One review in English, from the store when it is there."""
    have = kept(market)
    if rid in have:
        return have[rid]
    got = None if looks_english(text) else translate([text], key)[0]
    if got is False:
        raise RuntimeError("Savant gave no English for the review")
    keep(market, {rid: got})
    return got


def ahead(market: str, keys: list, per_key: int = 8) -> dict:
    """Every review of a market that is not in English put into English ahead of time, so a reader never waits for one."""
    index, have = json.loads((market_dir(market) / "index.json").read_text()), kept(market)
    todo = [i for i, v in index.items() if v.get("kind") != "site" and i not in have and not looks_english(v["text"])]
    keep(market, {i: None for i, v in index.items() if v.get("kind") != "site" and i not in have and looks_english(v["text"])})
    groups, started, done = [todo[n:n + BATCH] for n in range(0, len(todo), BATCH)], time.time(), [0]

    def one(k, ids):
        got = translate([index[i]["text"] for i in ids], keys[k % len(keys)])
        keep(market, {i: g for i, g in zip(ids, got) if g is not False})
        done[0] += sum(g is not False for g in got)
        print(f"{market}: {done[0]} of {len(todo)} in English, {round(time.time() - started)} s", flush=True)

    with cf.ThreadPoolExecutor(per_key * len(keys)) as ex:
        for f in [ex.submit(one, k, g) for k, g in enumerate(groups)]:
            try:
                f.result()
            except RuntimeError as e:  # that group is left for the reader to ask for
                print(e, flush=True)
    return {"asked": len(todo), "in_english": done[0], "seconds": round(time.time() - started)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("markets", nargs="+"); ap.add_argument("--keys", help="Savant keys to use, like 4,5")
    ap.add_argument("--per-key", type=int, default=8, help="requests at once on each key")
    a = ap.parse_args()
    for m in a.markets:
        print(ahead(m, [int(k) for k in a.keys.split(",")] if a.keys else savant_keys(), a.per_key))
