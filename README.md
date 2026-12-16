# Town Read

Every public review of every business of one kind in a city, read by [SubQ Savant](https://subq.ai) in one prompt. The largest market here is 829 veterinary clinics in six Southeast Asian cities: 32,454 reviews in five languages, 3.71 million tokens, one request.

You ask a question about the whole market. Savant answers, and nothing it says is taken on trust:

- **Every quote is checked.** It is looked up, word for word, in the review it cites. A quote that is not there is moved to the review that holds it, or dropped.
- **Every finding is counted.** [SubQ Snap](https://subq.ai) reads every review of the market against each finding, twice. The number beside a finding is that count. Two other models checked 1,169 counted reviews and agreed with 95% of them.
- **Savant corrects itself.** It gets its draft back with the counts, drops any finding that fewer than three reviews support, and rewrites the rest to agree with the numbers.

![A question about 829 clinics in six cities, answered in findings with a count, each city's share and checked quotes](docs/answer.png)

The page above runs with `--anonymous`, which replaces business and doctor names. Why two models: one long read sees the whole market, but it skips reviews.

![Share of complaints found against share of flags that are right, for Savant and Snap in three cities](docs/reach.svg)

Built for the SubQ ContextMax contest, December 2026. The measurements behind every claim on this page are in [BENCH.md](BENCH.md).

## What it does

| | What you get | What was measured |
|---|---|---|
| **Ask a whole market** | An answer in findings. Each has a count, each city's share, and quotes that open the full review. Quotes in Thai, Vietnamese, Indonesian or Tagalog come with Savant's English beside them. | 111 answers across 16 markets, 743 findings counted. 290 of the 705 market-wide findings are said by fewer than 1 review in 100, and 73 by fewer than 3 in 1,000: the rarest is 3 reviews in 20,909. 676 quotes translated. |
| **A report for every business** | Where it stands against businesses in its city whose reviewers gave the same stars: what it is praised or blamed for more than they are. No model call; it falls out of the counts. | 1,082 of 2,113 businesses in the twelve city markets stand out on something. Their six newest reviews, hidden while the report was made, say what the report said 1.78 times as often as their star ratings predict. |
| **A brief for every business** | Savant reads the market again and writes two or three sentences for each business, with one quote from that business's own reviews. | 1,066 of 1,078 briefs in the twelve single-city markets carry a quote found word for word in that business's own reviews. In the six-city market, 478 of 543. |
| **Who takes whose customers** | Reviews that say a customer moved from one business to another, with both businesses identified, even when the reviewer writes the name in another script, uses a short form, or names a person or place that another review ties to that business. | 305 moves in the twelve city markets and 108 in the six-city market, each with a checked quote. Of the 305, 252 name the other business outright, 48 use a short form or another script that Snap confirmed, and 5 are told by a second quote from the other business's own reviews. |
| **Any town from one line** | Type "Beauty salons in Sharjah". Savant plans the search, [Nimble](https://nimbleway.com) collects the businesses and reviews, the prompt is built, and the first two questions are asked and counted. | Three markets built this way: beauty salons in Dubai, Abu Dhabi and Sharjah, 150 businesses each. |
| **Websites against reviews** | Each business's own website goes into the prompt beside its reviews. Savant finds where a site promises something the reviews contradict, or confirm, and quotes both. | 8 answers on two markets (Singapore, 120 sites; Sydney, 155). 34 findings quote the website and the reviews side by side, each counted among that business's own reviews. |
| **What is changing** | Whether a finding is said more or less in each business's newest reviews than in the ones just before. | 8 of 743 counted findings show a clear change. Most things reviewers say are said at a steady rate. |
| **A prospect list** | Every business with how many of its reviewers could not reach it by phone or message, newest first, with examples and contact details. | 12 lists, 2,113 businesses; 1,129 have at least one such review and 321 have three or more. |

![One business among 829: its brief, the quote behind it in Vietnamese and English, and what it is praised for more than similar businesses](docs/business.png)

## What the long context is for

Savant reads up to 3.71 million tokens here in one request. We built on that, then measured what it buys. Both halves are below, because the second half surprised us.

What it buys:

- **One text, no pipeline.** A market is one prompt. Nothing is chunked, embedded, indexed or picked by a search, so a new market in any language works as soon as it is collected. The same cached text answers any question and writes every brief.
- **It reaches all of it.** Answering questions about the six-city market, Savant quoted from every tenth of the prompt, as accurately in the middle as at the ends.
- **Hundreds of businesses in one answer.** One request returned briefs for 541 of the six-city market's 543 businesses. Not every answer that long comes back whole (only 234 of those briefs had a quote that checked out), so each answer is checked and only the missing part is asked for again.

What it does not buy, each measured ([BENCH.md](BENCH.md)):

- **A better answer about themes.** Eight six-city questions were asked again with only a 200K-token window filled by a search. From the window Savant wrote 62 findings that stand, against 47 from the whole market, with more checked quotes (301 against 183). Reviews repeat each other, so a sample carries the themes.
- **Customer moves.** Given only the reviews Snap picked, Savant found as many moves as from the whole market: 265 and 250 in two reads across 9 cities, against 237. With six cities in one prompt the whole read found 23 and the picked reviews alone 94 and 57. That step now reads only the picked reviews.
- **Rare things a sample would miss.** Asked for things fewer than 1 review in 1,000 says, two whole-market reads gave 5 and 3 findings that held up, and windows of 200K and 1M tokens gave 3 to 12. A reader only has to see a thing once to name it; Snap's count over every review says whether it is repeated.
- **Finding every review that says something.** One read finds between a third and three quarters of them. Snap reads every review instead and finds 94 to 97 in 100.
- **Saying how often.** Asked to put six cities in order by how often a thing is said, Savant did worse than a coin toss from the whole market. Asked what is missing in one city, about half its claims held. Every number on the page is a count.

So the design is a division of labour, and the counting is what makes it trustworthy. Savant reads the market and decides what is worth saying and whose words say it best. Snap reads every review, twice, and decides how many. Code checks every quote. Reviews are short and repeat each other, which is why a sample of them carries the themes; a corpus whose documents depend on each other would be a different test.

## How it works

A **market** is one prompt's worth of businesses: one city, or several cities read together.

1. **Plan** (`townread/newmarket.py`): from one typed line, Savant writes the search plan: the kind of business, the districts to search, the phrases in the local languages, and the first questions worth asking.
2. **Collect** (`townread/scrape.py`, `townread/sites.py`): the businesses and their reviews from Google Maps through Nimble, and optionally each business's own website.
3. **Build the prompt** (`townread/corpus.py`): one text with every business and every review, each with an id. Reviewers' names are left out. A market made of several cities shares its token budget evenly between them.
4. **Read** (`townread/ask.py`): one Savant request holds the whole text and the question. The answer comes back as findings, each with quotes and a one-sentence test of what a review must say to support it.
5. **Check the quotes** (`townread/verify.py`): every quote is looked up in the review it cites.
6. **Count, twice** (`townread/audit.py`): Snap reads every review against every test. A review that passes is read again, alone, under a stricter instruction, and counts only if it passes both times.
7. **Correct** (`townread/audit.py`): Savant gets its draft back with the counts and rewrites it to agree with them.
8. **Translate** (`townread/audit.py`): Savant puts the quotes that are not in English into English. The original stays as the evidence.
9. **Compare** (`townread/standing.py`): from the counts alone, where each business stands against similar ones, and whether each finding is rising or falling.
10. **Brief** (`townread/briefs.py`): Savant reads the market with the comparison table and writes a brief for every business.
11. **Follow the customers** (`townread/moves.py`): Snap picks out the reviews that tell of a move, Savant reads those reviews twice and says between which two businesses, and code checks the quote, the name and the direction.
12. **Show** (`townread/server.py`, `web/`): one page. A market switch, the questions asked, the businesses, and the full review behind every quote.

## How right is it

Two other models (Claude Sonnet 5.5 and Claude Opus 5.5) judged samples at every step. In short:

| | |
|---|---|
| Quotes found word for word in the review Savant cited | 3,065 of 3,172 (97%); 71 more were in another review and re-pointed, 36 were dropped |
| Counted reviews that really say what they were counted for | 1,112 of 1,169 (95%); 81% before the second look and tighter tests |
| The same, city by city in the six-city market | 90% to 100%, with no language worse than English |
| Reviews Snap finds when asked for every complaint of one kind | 94 to 97 in 100, against 36 to 72 for one Savant read |
| Do a business's next reviews say what its report said? | 1.78 times as often as their star ratings predict; 0.80 for everything the report did not say |

[BENCH.md](BENCH.md) has the tables, the methods that did not work, and how to run each one again.

## Run it

```bash
export NIMBLE_API_KEY=... SUBQ_API_KEY=...     # or SUBQ_API_KEY_1, _2, ... to run several questions side by side
python -m townread.server --port 4340 --new-markets    # then open http://127.0.0.1:4340 and press + to build a market from one line

# or step by step
python -m townread.scrape manila "veterinary clinic,animal hospital" --areas "Makati,Quezon City,Taguig" --country PH --match "veterin,animal hospital" --top 200
python -m townread.corpus manila --kind "Veterinary clinics" --city "Metro Manila"
python -m townread.corpus sea --kind "Veterinary clinics" --city "Southeast Asia, six cities" --from manila,singapore,jakarta,kuala-lumpur,bangkok,saigon --budget 3381835
python -m townread.ask sea "How do the reasons pet owners leave their vet differ between these cities?"   # read, check, count, correct, translate
python -m townread.audit                       # count and correct any stored answer that has not been through it
python -m townread.briefs sea                  # a brief for every business
python -m townread.moves manila                # who takes whose customers
python -m townread.sites singapore && python -m townread.corpus singapore-sites --kind "Veterinary clinics" --city "Singapore, with websites" --from singapore --sites
python -m townread.outreach manila             # the prospect list, as a CSV in data/outreach/
python -m townread.server --port 4341 --anonymous      # the same page with business and doctor names replaced
uv run --with hypothesis --with pytest pytest  # 28 rules, most checked over generated inputs
```

Python 3.11 or newer, standard library only. `data/` is not in git: it holds third-party review text.

## The markets

| Kind | Market | Businesses | Reviews | Tokens in the prompt | Questions answered | Time per answer | Businesses with a report | Briefs with a checked quote | Moves |
|---|---|---|---|---|---|---|---|---|---|
| Veterinary clinics | Southeast Asia, six cities | 829 | 32,454 | 3,710,767 | 15 | 5 to 19 min | 546 | 478 of 543 | 108 |
| Veterinary clinics | Five cities | 511 | 20,909 | 2,903,010 | 13 | 3 to 14 min | 321 | 280 of 321 | not read |
| Veterinary clinics | Metro Manila | 200 | 5,702 | 639,103 | 12 | 3 to 9 min | 100 | 99 of 100 | 31 |
| Veterinary clinics | Singapore | 120 | 4,616 | 757,173 | 8 | 2 to 6 min | 79 | 75 of 75 | 41 |
| Veterinary clinics | Jakarta | 200 | 8,359 | 734,172 | 7 | 3 to 12 min | 104 | 103 of 104 | 29 |
| Veterinary clinics | Kuala Lumpur | 188 | 7,054 | 775,929 | 7 | 1 to 8 min | 109 | 108 of 109 | 43 |
| Veterinary clinics | Bangkok | 200 | 7,226 | 673,900 | 7 | 2 to 7 min | 93 | 91 of 93 | 14 |
| Veterinary clinics | Ho Chi Minh City | 200 | 7,177 | 822,001 | 7 | 2 to 9 min | 88 | 88 of 88 | 12 |
| Veterinary clinics | Dubai and the UAE | 200 | 8,271 | 1,005,586 | 7 | 3 to 24 min | 115 | 113 of 115 | 22 |
| Veterinary clinics | London | 200 | 8,172 | 1,056,210 | 7 | 2 to 5 min | 106 | 104 of 106 | 74 |
| Veterinary clinics | Sydney | 155 | 5,910 | 697,032 | 7 | 2 to 10 min | 77 | 76 of 77 | 33 |
| Veterinary clinics | Singapore, with websites | 120 | 4,616 | 875,986 | 4 | 3 to 9 min | none yet | not written | not read |
| Veterinary clinics | Sydney, with websites | 155 | 5,910 | 869,614 | 4 | 5 to 16 min | 13 | not written | not read |
| Beauty salons | Dubai | 150 | 6,959 | 712,182 | 2 | 4 to 8 min | 79 | 77 of 79 | 3 |
| Beauty salons | Abu Dhabi | 150 | 6,590 | 601,466 | 2 | 2 to 5 min | 102 | 102 of 102 | 1 |
| Beauty salons | Sharjah | 150 | 6,434 | 522,817 | 2 | 4 to 5 min | 30 | 30 of 30 | 2 |

The twelve single-city markets hold 2,113 businesses and 82,470 reviews. The two joint markets and the two website markets are built from the same reviews.

## What it costs

At list prices the 111 stored answers cost $10.79 of Savant and $34.85 of Snap. A question about one city costs about $0.27 all in, of which the Savant read is 8 cents, or 1 to 4 cents once the prompt is cached. A six-city question costs about $0.83, most of it Snap reading 32,454 reviews twice. Collecting a market of 150 to 200 businesses costs $1.40 to $2 at Nimble.

## Limits

- **A count leans low.** A review counts only when Snap passes it twice, so about 1 uncounted review in 100 should have counted.
- **The reviews are a sample.** Google gives 20 reviews per request. Each business is read in three orders (newest, lowest rated, most relevant), about 40 reviews each, so low ratings are over-represented. Comparisons between businesses allow for star rating; a share of a whole market does not.
- **A trend only uses each business's 20 newest reviews**, the one stretch that is read in full.
- **Answers take minutes**: 1 to 10 for a city, 5 to 20 for six cities. This is for reports and research, not live chat.
- **Savant's answers vary from one request to the next.** The same request can come back complete or cut short. Every step that depends on it checks what came back and asks again when it has to.
- **Moves are a floor.** Only reviews that name the other business in a way the code can confirm are kept.
- **Names in a public copy.** `--anonymous` replaces business names, the distinctive words in them and doctors' names. A nickname a reviewer made up for a business can still get through, and two branches with the same name share one label, so check a screen before publishing it.
- **Other models.** Claude Sonnet 5.5 and Claude Opus 5.5 are the judges in the benchmarks, and OpenAI's embedding model runs the search that Savant is compared against. Neither is part of the product.
