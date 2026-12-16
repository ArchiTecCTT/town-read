# Town Read

Every public review of every business of one kind in one city, read by [SubQ Savant](https://subq.ai) in a single prompt. Ask a question about the whole market and get an answer whose every quote can be opened and checked against the review it came from.

## How it works

1. **Scrape** (`townread/scrape.py`): find the businesses on Google Maps and pull their reviews through Nimble.
2. **Build the prompt** (`townread/corpus.py`): one text with every business and review, each with an id. Reviewers' names are left out.
3. **Ask** (`townread/ask.py`): one Savant request holds the whole text plus the question. The answer comes back as points, each with review ids and quotes.
4. **Check** (`townread/verify.py`): every quote is looked up in the review it cites. A quote counts only if it is there word for word.
5. **Show** (`townread/server.py`, `web/`): a page with the questions, the answers, and the full review behind any quote.

## Run it

```bash
export NIMBLE_API_KEY=... SUBQ_API_KEY=...
python -m townread.scrape "veterinary clinic,animal hospital" --areas "Makati,Quezon City,Taguig" --match "veterin,animal hospital" --top 200
python -m townread.corpus "Veterinary clinics" "Metro Manila"
python -m townread.ask "Why do pet owners leave their vet in this city?"
python -m townread.server --port 4340          # then open http://127.0.0.1:4340
uv run --with hypothesis --with pytest pytest  # the quote check's rules
```

Python 3.11 or newer, standard library only. `data/` is not in git: it holds third-party review text.

## First run (2026-12-16)

200 veterinary clinics in Metro Manila, 5,702 reviews with text, 638,000 tokens in one prompt.

| Question | Time | Cost | Quotes word for word |
|---|---|---|---|
| What clinics charge | 51 s | $0.07 | 34 of 35 |
| Why owners leave | 161 s | $0.07 | 35 of 35 |
| Why owners stay | 195 s | $0.07 | 39 of 40 |
| What the best-loved clinics do differently | 207 s | $0.07 | 41 of 46 |
| Which clinics are hardest to reach | 229 s | $0.07 | 23 of 24 |

The scrape was 644 Nimble calls, about $1.90 at list price.

## Limits

- **Counts are a floor.** In a check against an independent judge, Savant's flags were right 118 times in 129, but it found only 47 of 64 complaints that a keyword search also finds.
- **The reviews are a sample.** Nimble returns at most 20 reviews per call; three sort orders give about 39 per business, weighted toward recent and low-rated ones.
- **Answers take minutes**, so this is for reports and research, not live chat.
