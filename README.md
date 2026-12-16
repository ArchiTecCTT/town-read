# Town Read

Every public review of every business of one kind in one city, read by [SubQ Savant](https://subq.ai) in a single prompt. Ask a question about the whole market and get an answer whose every quote can be opened and checked against the review it came from.

## How it works

A **market** is one prompt's worth of businesses: one city, or several cities read together.

1. **Scrape** (`townread/scrape.py`): find the businesses on Google Maps and pull their reviews through Nimble.
2. **Build the prompt** (`townread/corpus.py`): one text with every business and review, each with an id. Reviewers' names are left out. A market built from several others shares a token budget evenly between the cities.
3. **Read** (`townread/ask.py`): one Savant request holds the whole text plus the question. The answer comes back as points, each with quotes and a one-sentence test of what a review must say to support it.
4. **Check the quotes** (`townread/verify.py`): every quote is looked up in the review it cites. If it is not there but another review holds it word for word, it is re-pointed there; otherwise it is dropped. Nothing unverified is shown.
5. **Count** (`townread/audit.py`): SubQ Snap, a small yes/no model, reads every review of the market against every point's test. The number next to a point is that count, with each city's share.
6. **Correct** (`townread/audit.py`): Savant gets its draft back with the counts and rewrites the answer to agree with them. Points fewer than three reviews support are removed.
7. **Show** (`townread/server.py`, `web/`): a page with a switch between markets, the questions asked of each, the answers, and the full review behind any quote.

Why two models: one long read finds what matters across a whole market but skips individual reviews (about 7 in 10 found), while the small model reading every review finds 95 in 100 and cannot tell you what to look for. [BENCH.md](BENCH.md) has the numbers.

## Run it

```bash
export NIMBLE_API_KEY=... SUBQ_API_KEY=...     # or SUBQ_API_KEY_1, _2, ... to run several questions side by side
python -m townread.scrape manila "veterinary clinic,animal hospital" --areas "Makati,Quezon City,Taguig" --country PH --match "veterin,animal hospital" --top 200
python -m townread.corpus manila --kind "Veterinary clinics" --city "Metro Manila"
python -m townread.corpus world --kind "Veterinary clinics" --city "Five cities" --from manila,singapore,dubai,london,sydney --budget 3200000
python -m townread.ask world "How do the reasons pet owners leave their vet differ between these cities?"   # read, check, count, correct
python -m townread.audit                       # count and correct any stored answer that has not been through it
python -m townread.server --port 4340          # then open http://127.0.0.1:4340
uv run --with hypothesis --with pytest pytest  # the rules the quote check and the prompt builder keep
```

Python 3.11 or newer, standard library only. `data/` is not in git: it holds third-party review text.

## Results so far (2026-12-16)

Veterinary clinics, scraped with 2,853 Nimble calls (about $8.50 at list price). Savant ran at high effort; its list price for all 26 answers was $3.48.

| Market | Businesses | Reviews | Tokens in the prompt | Answers | Time each | Cost each | Quotes word for word |
|---|---|---|---|---|---|---|---|
| Five cities together | 511 | 20,909 | 2,902,753 | 6 | 4 to 9 min | $0.30 | 173 of 190 |
| Dubai and the UAE | 200 | 8,271 | 1,005,346 | 3 | 3 to 7 min | $0.11 | 107 of 117 |
| London | 200 | 8,172 | 1,055,970 | 3 | 3 to 9 min | $0.11 | 114 of 117 |
| Metro Manila | 200 | 5,702 | 638,219 | 8 | 1 to 7 min | $0.07 | 281 of 289 |
| Singapore | 120 | 4,616 | 756,933 | 3 | 2 to 6 min | $0.08 | 103 of 105 |
| Sydney | 155 | 5,910 | 696,792 | 3 | 1 to 4 min | $0.07 | 79 of 94 |

Across all 912 quotes, 857 (94%) are in the cited review word for word. Of the 55 that are not, 14 cite a review id that does not exist, and most of the rest are real words from a different review than the one cited. The page marks every one of them.

## Limits

- **Counts are a floor.** In a check against an independent judge on the Manila market, Savant's flags were right 118 times in 129, but it found only 47 of 64 complaints that a keyword search also finds.
- **Citations slip more as the prompt grows.** Manila (638K tokens) had no made-up review ids; the larger markets had 14.
- **The reviews are a sample.** Nimble returns at most 20 reviews per call; three sort orders give about 40 per business, weighted toward recent and low-rated ones.
- **Answers take minutes**, so this is for reports and research, not live chat.
