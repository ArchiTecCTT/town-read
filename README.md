# Town Read

Ask one question of every public review of every business of one kind in a town, and watch it get answered. [SubQ Savant](https://subq.ai) reads the whole market in one prompt. The largest market here is 829 veterinary clinics in six Southeast Asian cities: 32,454 reviews in five languages, 3.71 million tokens, one request.

![A question about 829 clinics in six cities. Every review is a dot, grouped by city; the reviews that say the open finding are lit, and its checked quotes are beside it](docs/answer.png)

![The same question being answered: Savant's first take, its findings as it writes them, then the wall lighting up as Snap counts](docs/live.gif)

- **Every review is a dot.** The page draws the whole market as a wall of dots, one per review, grouped by city. Open a finding and the reviews that say it light up; open a dot and you read that review, with English beside it when it is in another language.
- **Answers arrive while you watch.** Savant's first take usually comes back in under a minute. Then its findings appear as it writes them, and the wall lights up review by review as the count runs.
- **Every step is on the page.** A question is a session, and its steps show the way a coding agent shows its tool calls: Savant's read, the first take, the quote check, Snap's count and the correction, each with its tokens, counts and seconds. Building a market from one line shows its steps too: the plan, the Google Maps searches, the reviews collected.
- **Every quote is checked.** It is looked up, word for word, in the review it cites. A quote that is not there is moved to the review that holds it, or dropped.
- **Every finding is counted.** [SubQ Snap](https://subq.ai) reads every review of the market against each finding, twice. The number beside a finding is that count. Two other models checked 1,169 counted reviews and agreed with 95% of them.
- **Savant corrects itself.** It gets its draft back with the counts, drops any finding that fewer than three reviews support, and rewrites the rest to agree with the numbers.

The pictures on this page were taken with `--anonymous`, which replaces business and doctor names. Built for the SubQ ContextMax contest, December 2026. The measurements behind every claim here are in [BENCH.md](BENCH.md).

## How it uses Savant

A market is one prompt, and every request that reads it sends all of it: up to 3.71 million tokens here.

- **One text, no pipeline.** Nothing is chunked, embedded, indexed or picked by a search before Savant sees it, so a new market in any language works as soon as it is collected.
- **Questions about the whole market.** "What do reviewers in one city almost never mention that the others bring up often?" "For each of the six cities, what is one thing its clinics do well that the others could copy?" One answer names businesses in six cities, because all 829 are in view at once.
- **It reaches all of it.** Answering questions about the six-city market, Savant quoted from every tenth of the prompt, as accurately in the middle as at the ends.
- **Hundreds of businesses in one answer.** One request returned briefs for 541 of the six-city market's 543 businesses. Not every answer that long comes back whole (only 234 of those briefs had a quote that checked out), so each answer is checked and only the missing part is asked for again.
- **Read once, asked many times.** The prompt is cached after its first read. The next question's first take comes back in 20 to 75 seconds, and the same cached text writes a brief for every business.

Savant decides what is worth saying and whose words say it best. It is not asked to count. Snap reads every review against each finding, twice, and decides how many; code checks every quote. Why two models: one long read sees the whole market, but it skips reviews.

![Share of complaints found against share of flags that are right, for Savant and Snap in three cities](docs/reach.svg)

[BENCH.md](BENCH.md) has what each model was measured to be good and bad at, the methods that did not work, and how to run each test again.

## What it does

| | What you get | What was measured |
|---|---|---|
| **Watch a question get answered** | Savant's first take, then its findings as they are written, then every review that passes a finding's test, lit on the wall as Snap gets to it. | First take in 19 to 76 seconds over five questions from a cached prompt, with all 15 quotes word for word. In every timed run the passes shown added up to the count that was stored. |
| **Every review on one wall** | One dot per review, grouped by city. The open finding's reviews are lit, so you see how much of each city says it. A dot opens its review, with English beside it when it is in another language. | 32,454 dots for the six-city market. |
| **Ask a whole market** | An answer in findings. Each has a count, each city's share, and quotes that open the full review. Quotes in Thai, Vietnamese, Indonesian or Tagalog come with Savant's English beside them. | 116 answers across 16 markets, 776 findings counted. 304 of the 738 market-wide findings are said by fewer than 1 review in 100, and 76 by fewer than 3 in 1,000: the rarest is 3 reviews in 20,909. 681 quotes translated. |
| **A report for every business** | Where it stands against businesses in its city whose reviewers gave the same stars: what it is praised or blamed for more than they are. No model call; it falls out of the counts. | 1,101 of 2,113 businesses in the twelve city markets stand out on something. Their six newest reviews, hidden while the report was made, say what the report said 1.78 times as often as their star ratings predict. |
| **A brief for every business** | Savant reads the market again and writes two or three sentences for each business, with one quote from that business's own reviews. | 1,066 of 1,078 briefs in the twelve single-city markets carry a quote found word for word in that business's own reviews. In the six-city market, 539 of 546. |
| **Who takes whose customers** | Reviews that say a customer moved from one business to another, with both businesses identified, even when the reviewer writes the name in another script, uses a short form, or names a person or place that another review ties to that business. | 305 moves in the twelve city markets and 108 in the six-city market, each with a checked quote. Of the 305, 252 name the other business outright, 48 use a short form or another script that Snap confirmed, and 5 are told by a second quote from the other business's own reviews. |
| **Any town from one line** | Type "Beauty salons in Sharjah". Savant plans the search, [Nimble](https://nimbleway.com) collects the businesses and reviews, the prompt is built, and the first two questions are asked and counted. | Three markets built this way: beauty salons in Dubai, Abu Dhabi and Sharjah, 150 businesses each. |
| **Websites against reviews** | Each business's own website goes into the prompt beside its reviews. Savant finds where a site promises something the reviews contradict, or confirm, and quotes both. | 8 answers on two markets (Singapore, 120 sites; Sydney, 155). 34 findings quote the website and the reviews side by side, each counted among that business's own reviews. |
| **What is changing** | Whether a finding is said more or less in each business's newest reviews than in the ones just before. | 8 of 776 counted findings show a clear change. Most things reviewers say are said at a steady rate. |
| **A prospect list** | Every business with how many of its reviewers could not reach it by phone or message, newest first, with examples and contact details. | 12 lists, 2,113 businesses; 1,129 have at least one such review and 321 have three or more. |

![One business among 829: its brief, the quote behind it in Thai and English, and what it is praised for more than similar businesses](docs/business.png)

## How it works

A **market** is one prompt's worth of businesses: one city, or several cities read together.

1. **Plan** (`townread/newmarket.py`): from one typed line, Savant writes the search plan: the kind of business, the districts to search, the phrases in the local languages, and the first questions worth asking.
2. **Collect** (`townread/scrape.py`, `townread/sites.py`): the businesses and their reviews from Google Maps through Nimble, and optionally each business's own website.
3. **Build the prompt** (`townread/corpus.py`): one text with every business and every review, each with an id. Reviewers' names are left out. A market made of several cities shares its token budget evenly between them.
4. **Read** (`townread/ask.py`, `townread/first.py`): one Savant request holds the whole text and the question. The answer comes back as findings, each with quotes and a one-sentence test of what a review must say to support it. A second, short request goes to another key at the same moment and gives a first take to show in the meantime: one sentence and three things, each with a checked quote.
5. **Check the quotes** (`townread/verify.py`): every quote is looked up in the review it cites.
6. **Count, twice** (`townread/audit.py`): Snap reads every review against every test. A review that passes is read again, alone, under a stricter instruction, and counts only if it passes both times.
7. **Correct** (`townread/audit.py`): Savant gets its draft back with the counts and rewrites it to agree with them.
8. **Translate** (`townread/audit.py`): Savant puts the quotes that are not in English into English. The original stays as the evidence.
9. **Compare** (`townread/standing.py`): from the counts alone, where each business stands against similar ones, and whether each finding is rising or falling.
10. **Brief** (`townread/briefs.py`): Savant reads the market with the comparison table and writes a brief for every business.
11. **Follow the customers** (`townread/moves.py`): Snap picks out the reviews that tell of a move, Savant reads those reviews twice and says between which two businesses, and code checks the quote, the name and the direction.
12. **Show** (`townread/server.py`, `web/`): one page. A market switch, the questions asked, the businesses, the wall of reviews, and the full review behind every quote and every dot. While a question is answered, the page shows the first take, then the findings as Savant writes them, then each review that passes a finding's test as soon as both looks agree. A whole review is put into English when it is opened (`townread/english.py`), and kept.

## How right is it

Two other models (Claude Sonnet 5.5 and Claude Opus 5.5) judged samples at every step. In short:

| | |
|---|---|
| Quotes found word for word in the review Savant cited | 3,184 of 3,293 (97%); 72 more were in another review and re-pointed, 37 were dropped |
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
python -m townread.server --savant-keys 1,2,3 --warm   # Savant only on those keys (Snap uses all); read a market's prompt ahead while the page looks at it
python -m townread.server --host reviews.example.com   # one more name the server answers to, for a copy behind a proxy
python -m townread.english sea --keys 4,5      # every review not in English put into English ahead of time
python -m bench.live sydney "What do owners say about pain relief?" --port 4340   # time what reaches the page, from Ask to the final answer
uv run --with hypothesis --with pytest pytest  # 33 rules, most checked over generated inputs
```

Python 3.11 or newer, standard library only. `data/` is not in git: it holds third-party review text.

## The markets

| Kind | Market | Businesses | Reviews | Tokens in the prompt | Questions answered | Time per answer | Businesses with a report | Briefs with a checked quote | Moves |
|---|---|---|---|---|---|---|---|---|---|
| Veterinary clinics | Southeast Asia, six cities | 829 | 32,454 | 3,710,767 | 16 | 5 to 22 min | 560 | 539 of 546 | 108 |
| Veterinary clinics | Five cities | 511 | 20,909 | 2,903,010 | 13 | 6 to 16 min | 321 | 318 of 321 | 99 |
| Veterinary clinics | Metro Manila | 200 | 5,702 | 639,103 | 13 | 5 to 12 min | 103 | 99 of 100 | 31 |
| Veterinary clinics | Singapore | 120 | 4,616 | 757,173 | 8 | 4 to 8 min | 79 | 75 of 75 | 41 |
| Veterinary clinics | Jakarta | 200 | 8,359 | 734,172 | 7 | 8 to 17 min | 104 | 103 of 104 | 29 |
| Veterinary clinics | Kuala Lumpur | 188 | 7,054 | 775,929 | 7 | 3 to 9 min | 109 | 108 of 109 | 43 |
| Veterinary clinics | Bangkok | 200 | 7,226 | 673,900 | 7 | 6 to 13 min | 93 | 91 of 93 | 14 |
| Veterinary clinics | Ho Chi Minh City | 200 | 7,177 | 822,001 | 7 | 4 to 14 min | 88 | 88 of 88 | 12 |
| Veterinary clinics | Dubai and the UAE | 200 | 8,271 | 1,005,586 | 7 | 4 to 25 min | 115 | 113 of 115 | 22 |
| Veterinary clinics | London | 200 | 8,172 | 1,056,210 | 7 | 4 to 7 min | 106 | 104 of 106 | 74 |
| Veterinary clinics | Sydney | 155 | 5,910 | 697,032 | 8 | 3 to 12 min | 82 | 76 of 77 | 33 |
| Veterinary clinics | Singapore, with websites | 120 | 4,616 | 875,986 | 4 | 5 to 10 min | none yet | not written | not read |
| Veterinary clinics | Sydney, with websites | 155 | 5,910 | 869,614 | 4 | 6 to 17 min | 13 | not written | not read |
| Beauty salons | Dubai | 150 | 6,959 | 712,182 | 2 | 7 to 12 min | 79 | 77 of 79 | 3 |
| Beauty salons | Abu Dhabi | 150 | 6,590 | 601,466 | 3 | 3 to 8 min | 107 | 102 of 102 | 1 |
| Beauty salons | Sharjah | 150 | 6,434 | 522,822 | 3 | 3 to 7 min | 36 | 30 of 30 | 2 |

The twelve single-city markets hold 2,113 businesses and 82,470 reviews. The two joint markets and the two website markets are built from the same reviews.

## What it costs

At list prices the 116 stored answers cost $11.06 of Savant and $36.60 of Snap. A question about one city costs about $0.27 all in, of which the Savant read is 8 cents, or 1 to 4 cents once the prompt is cached. A six-city question costs about $0.93, most of it Snap reading 32,454 reviews twice. Collecting a market of 150 to 200 businesses costs $1.40 to $2 at Nimble.

## Limits

- **A count leans low.** A review counts only when Snap passes it twice, so about 1 uncounted review in 100 should have counted.
- **The reviews are a sample.** Google gives 20 reviews per request. Each business is read in three orders (newest, lowest rated, most relevant), about 40 reviews each, so low ratings are over-represented. Comparisons between businesses allow for star rating; a share of a whole market does not.
- **A trend only uses each business's 20 newest reviews**, the one stretch that is read in full.
- **The full answer takes minutes.** A first take comes in 20 to 75 seconds once a market's prompt is cached. The answer itself, counted and corrected, takes 1.5 to 7 minutes for a city and 5 to 15 for six cities at low thinking effort, and longer at high. Most of that is Savant thinking before it writes its first word.
- **Savant's answers vary from one request to the next.** The same request can come back complete or cut short. Every step that depends on it checks what came back and asks again when it has to.
- **Moves are a floor.** Only reviews that name the other business in a way the code can confirm are kept.
- **Names in a public copy.** `--anonymous` replaces business names, the distinctive words in them and doctors' names, as they are usually written, and leaves out each business's rating and number of reviews. It is for screenshots, not for hiding who a business is: a short name in other letters, a nickname, staff who are not called "Dr" and phone numbers in a review can still get through, two branches with the same name share one label, and a review's own words can be searched for. Check a screen before publishing it.
- **The server is for one person on their own machine.** It listens on 127.0.0.1, answers only its own page (calls from other websites and other names are refused), and runs at most four questions and one market build at a time. A copy that lets strangers ask needs a login or a daily budget in front of it.
- **Other models.** Claude Sonnet 5.5 and Claude Opus 5.5 are the judges in the benchmarks, and OpenAI's embedding model runs the search that Savant is compared against. Neither is part of the product.
