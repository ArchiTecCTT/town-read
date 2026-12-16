# Benchmark: finding every complaint of one kind in a whole market

Run 2026-12-16. Scripts: `bench/reach.py` (the table), `bench/gold.py` (the answer key), `bench/recheck.py` (the second opinion).

**Bottom line:** one long read by Savant finds about 7 in 10 complaints. Having Snap, SubQ's small yes/no model, read every review on its own finds 95 in 100 for 7 cents, and the two together find 98 in 100. So Town Read uses each for what it is good at: Savant reads the whole market and decides what the findings are, and Snap counts them review by review.

## The task

In 5,702 Google reviews of 200 Metro Manila veterinary clinics (638,000 tokens), find every review where the customer could not reach the clinic from outside: unanswered calls, no reply to messages, unable to book by phone or message, a call back that never came. Reviews are in English, Tagalog or a mix.

## The answer key

- **Pool:** every review any method flagged (277), plus a random sample of 400 reviews nobody flagged.
- **Judges:** Claude Sonnet 5.5 and Claude Opus 5.5 each read every pooled review alone and answered yes or no.
- **A true complaint** is one both judges confirm: 147. The 26 reviews they disagree on are left out of the scoring.
- **Outside the pool:** 1 of the 400 sampled reviews was a complaint. That suggests roughly 14 more complaints that no method found, so every "found" figure below is a little generous.

## Results

| Method | Flagged | Right | Wrong | Precision | Found (of 147) | Time | Cost |
|---|---|---|---|---|---|---|---|
| Keyword search (40 phrases, English and Tagalog) | 85 | 58 | 27 | 68% | 39% | instant | none |
| Savant, one read | 149 | 106 | 43 | 71% | 72% | 18 min | $0.09 |
| Savant, one read, question stated before the reviews too | 147 | 100 | 47 | 68% | 68% | 22 min | $0.09 |
| Savant, one read, maximum effort | 113 | 88 | 25 | 78% | 60% | 23 min | $0.10 |
| Savant, two reads merged | 161 | 115 | 46 | 71% | 78% | 18 min | $0.18 |
| Savant, four reads merged | 209 | 130 | 79 | 62% | 88% | 22 min | $0.36 |
| Snap reads every review | 149 | 139 | 10 | 93% | 95% | 67 s | $0.07 |
| Savant, one read, then Snap checks each flag | 105 | 101 | 4 | 96% | 69% | 18 min | $0.09 |
| Savant, one read, merged with Snap reading every review | 193 | 144 | 49 | 75% | 98% | 19 min | $0.16 |
| Snap's yes, or a Savant flag Snap gives at least 0.2 | 160 | 143 | 17 | 89% | 97% | 19 min | $0.16 |
| Savant settles the reviews the two disagree on | 125 | 118 | 7 | 94% | 80% | 20 min | $0.17 |

Times are wall-clock with runs in parallel. Savant's reads were slow here because it was asked to list every supporting review itself; an ordinary answer takes 1 to 9 minutes.

## What this shows

- **A single long read skips things.** Savant alone found 72%. Reading again helps (78% with two reads, 88% with four) but every extra read also adds wrong flags.
- **Stating the question first and maximum effort did not help.** Both found fewer complaints than the plain read and took longer.
- **Snap reading every review is the best single method**: 95% found at 93% precision, in about a minute, for 7 cents.
- **The two miss different reviews.** Merged, they miss 3 of 147.
- **Savant is a poor referee for single reviews.** Asked to settle the 115 reviews the two disagreed on, it rejected most of the true ones.
- **The 0.2 rule was chosen on this same data**, so it needs checking on another market before it is trusted.

## What changed in the product because of this

- Every point of an answer now carries a one-sentence test written by Savant. Snap reads every review of the market against every test, and the number shown is that count.
- Savant then gets its draft back with the counts and rewrites the answer to agree with them.
- A quote that is not in the review it cites is re-pointed to the review that holds the words, or dropped. Across the first 26 answers that took verified quotes from 857 of 912 to 893 of 912, with the other 19 removed from view.
- Requests carry a cache key. A second question over the same market on the same key read 638,848 of 639,036 tokens from cache and cost $0.026.

## How right are the counts on broad findings?

`bench/counts.py`, two Manila answers, 16 points. For each point the same two judges read 20 reviews Snap counted and 20 it did not, against the point's own test.

| | Settled by both judges | Judges say it holds |
|---|---|---|
| Reviews Snap counted | 279 | 225 (81%) |
| Reviews Snap did not count | 318 | 4 (1.3%) |

- **About 8 in 10 counted reviews hold**, so the page shows the counts as "about".
- **It depends on the test.** Concrete tests score 95 to 100% ("a pet died in the clinic's care" 18 of 18, "fair pricing with no upselling" 19 of 19). Tests that join two ideas or ask for a judgment score half ("rude staff, rough handling" 5 of 11, "no breed discrimination" 6 of 15).
- **Snap rarely skips a review that should count**, but on a common finding 1.3% of 5,000 uncounted reviews is still a few dozen.

## Limits

- **One question, one market, one run per method.** Savant runs at a fixed temperature of 1, so its numbers will move between runs.
- **The count check is a sample**: 20 reviews a side per point, two answers, one market.
- **Pooled answer key.** A complaint no method flagged is only caught by the 400-review sample.

## Reproduce

```bash
Q="Which reviews say the reviewer could not reach the clinic ... (the full question is in bench/reach.py as CLAIM)"
python -m townread.ask manila "$Q" --list-support --no-audit --out data/experiments/recall --name end-1   # and end-3, first-1 (--question-first), end-max (--effort max)
python -m bench.recheck && python -m bench.gold && python -m bench.reach
```
