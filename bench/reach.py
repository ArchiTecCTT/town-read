"""Benchmark: how completely and how correctly does each method find one kind of complaint in a whole market?

The task: in 5,702 reviews of 200 Metro Manila vet clinics, find every review where the customer could not reach
the clinic from outside. Each method's flags are scored against the answer key from bench/gold.py.

  python -m bench.reach       # prints the table; needs the runs in data/experiments/
"""
import json, re

from townread import DATA, market_dir

CLAIM = ("The reviewer could not reach the clinic or get an answer from it from outside: calls not answered, the phone always busy or unattended, no reply to "
         "texts, Viber, Messenger or other messages, unable to book or confirm an appointment by phone or message, hung up on, or a promised call back that "
         "never came. Waiting inside the clinic, rude staff in person, prices and medical outcomes do not count.")
KEYWORDS = re.compile(r"(no one (answer|pick|respond|repl)|nobody (answer|pick|respond|repl)|(not|never|n't|don.t|doesn.t|didn.t|won.t) (even )?(answer|pick(ing)? up|respond|reply|replied|return(ed)? (my|our) call|call(ed)? (me |us )?back)|unanswered|no (reply|response|answer)|can.?t (be )?(reach|contact|get through|book)|cannot (be )?(reach|contact|book)|unreachable|hard to (reach|contact|book)|(phone|line|number|landline).{0,40}(busy|ringing|not working|unattended|off|dead)|hung up|hang up|binabaan|walang (sumasagot|sagot|reply)|hindi (sumasagot|sinasagot|nagrereply|ma-?contact|makontak)|di (sumasagot|sinasagot|nagrereply)|seen ?zone|left on (read|seen)|inbox.{0,30}(no|not)|messenger.{0,60}(no|not|never))", re.I)
EXP = DATA / "experiments"


def flags(run: dict, index: dict) -> set:
    """Every real review one Savant answer names, as evidence or as support."""
    out = set()
    for p in run["points"]:
        out |= {e.get("cited_as") or e["review_id"] for e in p.get("evidence", [])} | {i.strip().strip("[]") for i in p.get("support", [])}
    return out & set(index)


def methods(index: dict) -> dict:
    """name -> set of review ids the method flags."""
    run = lambda name: flags(json.loads((EXP / "recall" / f"{name}.json").read_text()), index)
    snap = json.loads((EXP / "snap_sweep_manila.json").read_text())
    sweep = {i for i, p in snap.items() if p >= 0.5}
    m = {"Keyword search": {i for i, r in index.items() if KEYWORDS.search(r["text"])},
         "Savant, one read": run("end-1"),
         "Savant, one read, question stated first": run("first-1"),
         "Savant, one read, maximum effort": run("end-max"),
         "Savant, two reads merged": run("end-1") | run("end-3"),
         "Savant, four reads merged": run("end-1") | run("end-3") | run("first-1") | run("first-2"),
         "Snap reads every review": sweep}
    m["Savant, one read, then Snap checks each flag"] = m["Savant, one read"] & sweep
    m["Savant, four reads merged, then Snap checks each flag"] = m["Savant, four reads merged"] & sweep
    m["Savant, one read, merged with Snap reading every review"] = m["Savant, one read"] | sweep
    recheck = EXP / "reach_recheck.json"
    if recheck.exists():  # where the two disagree, Savant re-reads those reviews alone and decides (bench/recheck.py)
        verdict = json.loads(recheck.read_text())
        both, either = m["Savant, one read"] & sweep, m["Savant, one read"] | sweep
        m["The loop: Savant reads, Snap reads every review, Savant settles disagreements"] = both | {i for i in either - both if verdict.get(i)}
    return m


if __name__ == "__main__":
    index = json.loads((market_dir("manila") / "index.json").read_text())
    gold = json.loads((EXP / "reach_gold.json").read_text())
    yes, disputed = set(gold["yes"]), set(gold["disputed"])
    print(f"{len(index)} reviews | answer key: {len(yes)} complaints both judges confirm, {len(disputed)} disputed and left out\n")
    print(f"{'Method':78} {'flagged':>7} {'right':>6} {'wrong':>6} {'precision':>9} {'found':>12}")
    rows = []
    for name, got in methods(index).items():
        got = got - disputed
        right = len(got & yes)
        rows.append({"method": name, "flagged": len(got), "right": right, "wrong": len(got) - right,
                     "precision": right / len(got) if got else 0, "recall": right / len(yes)})
        print(f"{name:78} {len(got):>7} {right:>6} {len(got) - right:>6} {rows[-1]['precision']:>9.0%} {right:>5} of {len(yes)} ({rows[-1]['recall']:.0%})")
    (EXP / "reach_results.json").write_text(json.dumps(rows, indent=1))
