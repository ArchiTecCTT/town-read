# How right is it?

Run 2026-12-16 to 18. Every number here comes from a script in `bench/` and can be run again.

## The short version

| Question | Answer | Where |
|---|---|---|
| Does one long read find every review that says something? | No: between a third and three quarters, in three markets and four languages. | [1](#1-finding-every-complaint-of-one-kind) |
| Does Snap, reading every review on its own? | Nearly: 94 to 97 in 100. | [1](#1-finding-every-complaint-of-one-kind) |
| Is a review counted on the page really saying it? | 95% of 1,169 judged reviews, between 90% and 100% by market and language. It was 81% at the start. | [2](#2-how-right-are-the-counts) |
| Are the counts fair between languages? | In all six cities of the largest market 90% to 100% of counted reviews hold, and Snap misses no more in Thai, Vietnamese or Indonesian than in English. | [3](#3-are-the-counts-fair-between-languages) |
| Do the business reports say anything real? | Yes. A business's six newest reviews, hidden while its report was made, say what the report said 1.8 times as often as their star ratings predict. | [4](#4-do-the-reports-predict-the-next-reviews) |
| Does Savant use the whole window? | It quotes from every tenth of a 3.7M-token prompt, as accurately in the middle as at the ends. | [5](#5-does-savant-use-the-whole-window) |
| Would a search and a smaller window have seen the same reviews? | No. A 200K-token window filled by search holds 23% of the quotes Savant used and 9% of the reviews behind its findings. | [6](#6-what-a-smaller-window-would-have-been-given) |
| Would the answer have been worse from that window? | No. On eight questions Savant wrote 62 findings that stand from 200K tokens, against 47 from the whole 3.71M. Reviews repeat themselves. | [6](#6-what-a-smaller-window-would-have-been-given) |
| Can Savant be trusted on how often something is said? | No. Asked to order six cities by rate, it does worse than a coin toss. Every rate on the page is Snap's count. | [7](#7-savant-does-not-know-how-often) |
| Does the same request always come back the same? | No. One answer can be complete and the next cut short, so every step checks what came back and asks again for what is missing. | [8](#8-savants-answers-vary-from-one-request-to-the-next) |
| Does finding who takes whose customers need the whole market? | No. From only the reviews Snap picked, Savant finds as many moves. From six cities in one prompt it finds far fewer than from the cities one at a time. | [9](#9-who-takes-whose-customers) |
| Does a sample miss the rare things? | No. Windows of 200K and 1M tokens named as many rare, repeated things as the whole market, because Snap's count does the checking. | [10](#10-rare-things-does-a-sample-miss-them) |
| How long until an answer shows? | A first take in 19 to 76 seconds from a cached prompt. The checked answer in 1.5 to 15 minutes: the wait before its first word is Savant thinking, and it ran from 84 to 642 seconds on the same question. | [11](#11-how-long-until-something-shows) |

So Town Read uses each model for what it is good at. Savant reads the market and says what the findings are, in whose words. Snap reads every review, twice, and says how many.

**What this says about the long prompt.** Town Read was built on putting a whole market into one request, and it works: 3.71M tokens, quotes from every part of it, hundreds of businesses in one answer, no search step to build. But four tests asked whether the whole market has to be there (themes in section 6, rates in 7, customer moves in 9, rare things in 10), and each time a smaller prompt did as well once Snap's count over every review was part of the loop. Reviews are short and repeat each other. The part of the design that reads everything is Snap. These results are reported as they came out.

## The judges

Two judges, Claude Sonnet 5.5 and Claude Opus 5.5, each read a review alone against a statement and answer yes or no. A review is settled when both agree; the rest are left out and reported as disputed. Neither SubQ model sees the judges' answers.

## 1. Finding every complaint of one kind

**The task.** In every review of a city's veterinary clinics, find each one where the customer could not reach the clinic from outside: unanswered calls, no reply to messages, unable to book by phone or message, a call back that never came. The full wording is `CLAIM` in `townread/outreach.py`.

**The answer key.** Every review any method flags goes into a pool with 400 reviews picked at random from the ones nobody flagged. Both judges read every pooled review. A true complaint is one both confirm.

| | Metro Manila | Bangkok | Jakarta |
|---|---|---|---|
| Reviews | 5,702 | 7,226 | 8,359 |
| Language | English, Tagalog and mixed | Thai (4,964 reviews), English | Indonesian (about half, by a rough word count), English |
| Reviews judged | 677 | 632 | 715 |
| Complaints both judges confirm | 147 | 105 | 180 |
| Disputed and left out | 26 | 20 | 45 |
| Complaints among the 400 nobody flagged | 1 | 0 | 0 |

Each cell is the share of its flags that are right, then the share of all complaints it found.

| Method | Metro Manila | Bangkok | Jakarta |
|---|---|---|---|
| Savant, one read | 71%, 72% | 56%, 61% | 68%, 36% |
| Savant, two reads merged | 71%, 78% | 50%, 78% | not run |
| Snap reads every review once (yes at 0.5) | 93%, 95% | 84%, 97% | 91%, 94% |
| **Snap, two looks (what the page counts)** | **98%, 84%** | **98%, 87%** | **99%, 83%** |
| Savant's read merged with Snap's | 75%, 98% | 62%, 98% | 79%, 94% |

Jakarta has one Savant read: the second ran for an hour without finishing and was stopped.

- **A single long read skips things.** It finds between a third and three quarters of the complaints. Reading again finds more and adds more wrong flags.
- **Snap reading every review finds 94 to 97 in 100**, in about a minute, for 7 cents in Manila.
- **Two looks trade finding for being right.** 98 or 99 of 100 reviews Snap passes twice are true complaints, and it keeps 83 to 87 of 100. The page counts with two looks, because a number that can be opened has to hold. The prospect list (`townread/outreach.py`) uses one look, because there a missed business costs more than a wrong one.

### Every method tried on Manila

| Method | Flagged | Right | Wrong | Precision | Found (of 147) | Time | Cost |
|---|---|---|---|---|---|---|---|
| Keyword search (40 phrases, English and Tagalog) | 85 | 58 | 27 | 68% | 39% | instant | none |
| Savant, one read | 149 | 106 | 43 | 71% | 72% | 18 min | $0.09 |
| Savant, one read, question stated before the reviews too | 147 | 100 | 47 | 68% | 68% | 22 min | $0.09 |
| Savant, one read, maximum effort | 113 | 88 | 25 | 78% | 60% | 23 min | $0.10 |
| Savant, two reads merged | 161 | 115 | 46 | 71% | 78% | 18 min | $0.18 |
| Savant, four reads merged | 209 | 130 | 79 | 62% | 88% | 22 min | $0.36 |
| Snap reads every review | 149 | 139 | 10 | 93% | 95% | 67 s | $0.07 |
| Snap reads every review, then each one it flags again, strictly | 126 | 123 | 3 | 98% | 84% | 67 s, plus seconds for the second look | $0.07 |
| Savant, one read, then Snap checks each flag | 105 | 101 | 4 | 96% | 69% | 18 min | $0.09 |
| Savant, four reads merged, then Snap checks each flag | 130 | 123 | 7 | 95% | 84% | 22 min | $0.36 |
| Savant, one read, merged with Snap reading every review | 193 | 144 | 49 | 75% | 98% | 19 min | $0.16 |
| Snap's yes, or a Savant flag Snap gives at least 0.2 | 160 | 143 | 17 | 89% | 97% | 19 min | $0.16 |
| Savant settles the reviews the two disagree on | 125 | 118 | 7 | 94% | 80% | 20 min | $0.17 |

Times are wall-clock with runs in parallel. Savant's reads were slow here because it was asked to list every supporting review itself; an ordinary answer about one city takes 1 to 10 minutes.

- **Stating the question first and maximum effort did not help.** Both found fewer complaints than the plain read.
- **Savant is a poor referee for single reviews.** Asked to settle the 115 reviews the two disagreed on, it rejected most of the true ones.
- **The 0.2 rule was tuned on Manila and does not carry over.** In Bangkok it scored 79% and 97%, no better than Snap alone. It is not used.

### Snap's own probability, against the judges

Bangkok, where every review Snap gave 0.2 or more was judged:

| Snap's probability | Reviews in the market | Judged | True complaints |
|---|---|---|---|
| under 0.2 | 7,057 | 461 | 1 (0%) |
| 0.2 to 0.5 | 35 | 29 | 2 (7%) |
| 0.5 to 0.8 | 23 | 20 | 6 (30%) |
| 0.8 to 0.95 | 24 | 19 | 13 (68%) |
| 0.95 and up | 87 | 83 | 83 (100%) |

Snap is sure of itself and mostly right to be: 99% of reviews get under 0.2 or over 0.95. The few in between are where it is wrong, and it rates them higher than they deserve. That is why a count needs more than a 0.5 cut-off.

### How many reviews per Snap call

Manila, same answer key, one look.

| Reviews per call | Precision | Found (of 147) |
|---|---|---|
| 1 | 93% | 139 |
| 4 | 90% | 140 |
| 8 | 88% | 141 |
| 16 | 88% | 140 |

The first look sends 4 reviews per call: Snap's limit is on requests per minute, so that is a quarter of the wait for 3 points of precision, which the second look wins back. The second look sends each review alone.

## 2. How right are the counts?

Every point of an answer carries a one-sentence test written by Savant. The number beside the point is the number of reviews that pass it. To check, the judges read a sample of the reviews that were counted and a sample of those that were not, against the same test (`bench/counts.py`, `bench/doublecheck.py`).

How the counting got here:

| Step | Counted reviews the judges confirm | Sample |
|---|---|---|
| First version: Snap's yes at 0.5 | 225 of 279 (81%) | Manila, 2 answers |
| Savant told to write one plain, single-condition test per point | 238 of 274 (87%) | the same 2 questions, asked again |
| Count only at 0.8 | 490 of 536 (91%) | Manila, London, Jakarta |
| **Two looks: 0.8, then 0.7 on a stricter second look at the review alone** | **443 of 459 (97%)** | the same 536 reviews |

The second look keeps 90% of the reviews that truly count and drops two thirds of the wrong ones. The rule was picked on an earlier Manila sample, so the London and Jakarta figures (234 of 248, 94%) are the ones measured on data it had not seen.

Fresh samples drawn after the rule was built into the product:

| Market | Language | Counted reviews the judges confirm | Uncounted reviews that should have counted |
|---|---|---|---|
| Bangkok | Thai, English | 132 of 147 (90%) | 0 of 159 |
| Ho Chi Minh City | Vietnamese | 146 of 154 (95%) | 1 of 160 |
| Sydney | English | 141 of 153 (92%) | 1 of 158 |
| Six cities together, 3 findings | five languages | 250 of 256 (98%) | see section 3 |

All judged reviews counted with two looks: **1,112 of 1,169 (95%)**.

- **The count leans low, not high.** About 1 uncounted review in 100 should have counted (9 of 1,072 sampled). On a finding that 3% of reviews state, that is a count roughly a fifth too small.
- **It depends on the test.** A concrete test scores 95 to 100% ("the pet died or declined after treatment" 20 of 20, "grooming injuries" 20 of 20, "rude or dismissive staff" 20 of 20). A test that asks for a judgment scores lower ("opaque and rising bills" 11 of 16).

## 3. Are the counts fair between languages?

A city's share is only comparable with another's if Snap catches the same part of what is said in each language. For three findings counted across the six cities, the judges read, in every city, 15 reviews Snap counted and the 25 uncounted reviews a search finds closest to the finding, which is where a missed review would be (`bench/fair.py`).

| City | Counted reviews the judges confirm | Closest uncounted reviews that should have counted |
|---|---|---|
| Bangkok | 43 of 43 (100%) | 4 of 68 (6%) |
| Ho Chi Minh City | 40 of 41 (98%) | 0 of 74 (0%) |
| Jakarta | 42 of 43 (98%) | 6 of 71 (8%) |
| Kuala Lumpur | 45 of 45 (100%) | 8 of 65 (12%) |
| Metro Manila | 42 of 42 (100%) | 16 of 70 (23%) |
| Singapore | 38 of 42 (90%) | 9 of 66 (14%) |

Snap is not blind in Thai, Vietnamese or Indonesian. Its misses are, if anything, more frequent in the English and Tagalog cities, so the gap shown between a city like Singapore and one like Ho Chi Minh City is understated rather than invented. The search that picked the closest reviews started from an English sentence, so treat the right-hand column as a sign, not a rate.

## 4. Do the reports predict the next reviews?

A report says what a business stands out for against businesses in its city whose reviewers gave the same stars. If that is real, the business's next reviewers should say it too.

For every business, its six newest reviews were hidden. The report was worked out from the rest. Then the hidden reviews were opened: for each thing the report said, how many of them say it, against how many would from their star ratings alone (`bench/predict.py`, no model called: the counts on disk are split in two).

| | Business-and-finding pairs | Hidden reviews | Say it | Expected from their stars | Ratio |
|---|---|---|---|---|---|
| What the reports said | 1,693 | 10,151 | 830 | 467 | **1.78** |
| Everything the reports did not say | 84,661 | 507,210 | 8,128 | 10,205 | 0.80 |

It holds in every one of the twelve single-city markets, from 1.3 (beauty salons in Dubai) to 2.4 (Bangkok clinics, beauty salons in Sharjah). The effect is smaller than in the reviews the report was made from, as it should be: some of what a report picks up is chance, and chance does not repeat.

## 5. Does Savant use the whole window?

Each market's prompt is cut into ten stretches of equal length. The table shows where the quotes Savant cited sit, how many were in the cited review word for word as cited, and where the businesses that got a brief sit (`bench/depth.py`).

| Market | What | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Six cities, 3.71M tokens | Quotes Savant cited from this tenth | 37 | 23 | 22 | 11 | 29 | 20 | 30 | 26 | 29 | 34 |
|  | Of those, word for word as cited | 95% | 83% | 95% | 100% | 86% | 80% | 93% | 88% | 97% | 91% |
|  | Businesses given a brief with a checked quote | 46 | 56 | 26 | 39 | 56 | 51 | 48 | 68 | 76 | 73 |
| Five cities, 2.90M tokens | Quotes Savant cited from this tenth | 55 | 32 | 18 | 16 | 37 | 11 | 32 | 7 | 32 | 43 |
|  | Of those, word for word as cited | 95% | 97% | 67% | 88% | 97% | 100% | 88% | 100% | 94% | 95% |
|  | Businesses given a brief with a checked quote | 36 | 36 | 23 | 36 | 38 | 35 | 30 | 25 | 26 | 33 |
| Metro Manila, 0.64M tokens | Quotes Savant cited from this tenth | 73 | 44 | 51 | 19 | 36 | 28 | 32 | 38 | 39 | 46 |
|  | Of those, word for word as cited | 100% | 98% | 96% | 95% | 100% | 96% | 97% | 100% | 97% | 100% |
|  | Businesses given a brief with a checked quote | 10 | 8 | 8 | 7 | 11 | 10 | 10 | 16 | 11 | 8 |
|  | Complaints one read found, of those in the answer key | 16 of 22 | 16 of 25 | 11 of 13 | 9 of 13 | 8 of 12 | 11 of 17 | 5 of 8 | 8 of 12 | 16 of 16 | 6 of 9 |
| Bangkok, 0.67M tokens | Quotes Savant cited from this tenth | 25 | 29 | 24 | 15 | 24 | 26 | 26 | 16 | 22 | 32 |
|  | Of those, word for word as cited | 96% | 90% | 100% | 93% | 96% | 100% | 96% | 100% | 91% | 100% |
|  | Businesses given a brief with a checked quote | 8 | 7 | 7 | 9 | 7 | 5 | 10 | 5 | 12 | 21 |
|  | Complaints one read found, of those in the answer key | 7 of 13 | 9 of 14 | 5 of 10 | 8 of 13 | 6 of 13 | 8 of 15 | 9 of 9 | 4 of 4 | 5 of 5 | 3 of 9 |
| Jakarta, 0.73M tokens | Quotes Savant cited from this tenth | 21 | 18 | 18 | 31 | 31 | 33 | 24 | 22 | 19 | 19 |
|  | Of those, word for word as cited | 100% | 100% | 100% | 100% | 97% | 100% | 96% | 100% | 100% | 100% |
|  | Businesses given a brief with a checked quote | 8 | 9 | 10 | 8 | 8 | 11 | 13 | 11 | 14 | 11 |
|  | Complaints one read found, of those in the answer key | 1 of 15 | 9 of 20 | 6 of 16 | 8 of 21 | 6 of 22 | 5 of 19 | 7 of 21 | 11 of 21 | 6 of 12 | 5 of 13 |

- **No dead zone.** Savant cites from every stretch of a 3.71M-token prompt, and a quote from the middle is as likely to be exact as one from either end.
- **The misses are not about position either.** In the three single-city markets the complaints one read failed to find are spread over the whole prompt.
- **Briefs reach every stretch too**, once each request is checked and asked again where it fell short (section 8).

## 6. What a smaller window would have been given

A pipeline built on a smaller model cannot read a market. It searches for the reviews closest to the question and reads those. `bench/retrieval.py` runs that search with a strong multilingual embedding model (OpenAI text-embedding-3-large) for every question already answered, fills a window of each size with the closest reviews, and looks at what is inside.

| Market | Window | Share of the market it holds | Quotes Savant used that are inside | Reviews counted under Savant's findings that are inside | Findings with at least 3 of their reviews inside |
|---|---|---|---|---|---|
| Six cities (3.71M tokens, 13 answers) | 128K | 2% | 44 of 239 (18%) | 6% | 58 of 65 |
| | 200K | 4% | 56 of 239 (23%) | 9% | 63 of 65 |
| | 1M | 19% | 120 of 239 (50%) | 38% | 64 of 65 |
| Five cities (2.90M tokens, 13 answers) | 128K | 4% | 50 of 277 (18%) | 10% | 64 of 71 |
| | 200K | 5% | 64 of 277 (23%) | 15% | 66 of 71 |
| | 1M | 27% | 173 of 277 (62%) | 53% | 68 of 71 |
| Metro Manila (0.64M tokens, 12 answers) | 128K | 13% | 183 of 402 (46%) | 33% | 83 of 91 |
| | 200K | 21% | 226 of 402 (56%) | 49% | 85 of 91 |

- **Three quarters of the evidence would never have been seen.** Of the quotes Savant chose from the six-city market, 77% lie outside a 200K window and half lie outside a 1M window.
- **The slice is skewed.** Across the six-city questions a 200K window is 24% Metro Manila and 7% Ho Chi Minh City, though each city has about a sixth of the reviews. The search starts from an English question.
- **A good search does surface a few examples of nearly every theme.** 63 of 65 findings have three or more of their reviews inside a 200K window. So a smaller model could have named most of the themes of a common question. The next test checks that directly.

### Does the answer get worse from a smaller window? No.

The test above looks at what a window holds. This one asks the question again. Eight questions already answered from the six-city market were put to Savant with only a search-filled window of 200K or 1M tokens, under the same instructions. Every answer was then checked the same way: quotes word for word, and every finding counted by Snap over the whole market. A finding stands when three or more reviews pass its test (`bench/smallwindow.py`).

| Question | Whole market (3.71M) | 200K by search | 1M by search |
|---|---|---|---|
| For each of the six cities, what is one thing its clinics do well that ... | 6 findings, 19 quotes, 6 cities, 6 min | 6 findings, 18 quotes, 6 cities, 5 min | 6 findings, 6 quotes, 6 cities, 20 min |
| How do the reasons pet owners leave their vet differ between Metro Manila, ... | 7 findings, 30 quotes, 6 cities, 6 min | 8 findings, 42 quotes, 6 cities, 9 min | 8 findings, 47 quotes, 6 cities, 13 min |
| What do reviewers say about booking an appointment, waiting to be seen and ... | 7 findings, 28 quotes, 5 cities, 7 min | 8 findings, 41 quotes, 6 cities, 7 min | 8 findings, 43 quotes, 6 cities, 11 min |
| What do reviewers say about how the clinic keeps them informed before, ... | 6 findings, 25 quotes, 5 cities, 14 min | 8 findings, 41 quotes, 6 cities, 5 min | 8 findings, 36 quotes, 6 cities, 9 min |
| What do reviewers say about how vets explain the diagnosis, the options ... | 4 findings, 13 quotes, 5 cities, 5 min | 8 findings, 37 quotes, 6 cities, 4 min | 1 findings, 0 quotes, 0 cities, 8 min |
| What do the best-loved clinics in every city have in common, whatever the ... | 5 findings, 18 quotes, 6 cities, 5 min | 8 findings, 47 quotes, 6 cities, 4 min | 8 findings, 49 quotes, 6 cities, 14 min |
| What makes pet owners stay loyal to a clinic and keep coming back for years? | 8 findings, 27 quotes, 5 cities, 11 min | 8 findings, 31 quotes, 4 cities, 4 min | 7 findings, 40 quotes, 6 cities, 4 min |
| What patterns show up across all six cities that no single owner would see ... | 4 findings, 23 quotes, 6 cities, 9 min | 8 findings, 44 quotes, 5 cities, 3 min | 8 findings, 43 quotes, 6 cities, 7 min |
| **All eight** | **47 findings, 183 quotes** | **62 findings, 301 quotes** | **54 findings, 264 quotes** |

- **The small window did as well.** From 200K tokens Savant wrote 62 findings that stand against 47 from the whole market, with more quotes, all found word for word, and quotes from as many cities. The reviews counted under the findings come to about the same (33,644 against 37,148).
- **Each side has findings the other lacks**: 20 only in the whole read, 34 only in the 200K read. Two findings are taken as the same when half the reviews counted under the smaller are counted under the other. Savant's answers also differ this much between two reads of the same prompt.
- **Why.** Reviews repeat themselves. A theme said by 3% of 32,454 reviews is said about 35 times in a 1,189-review window, which is plenty to name it and quote it. Savant also writes shorter answers from the whole market: 4 to 8 findings where the window read gave 8 nearly every time.
- **One run each, and one 1M read came back nearly empty** (1 finding, no quotes), the same kind of short answer as in section 8.

So for an ordinary question about themes, the whole market in one prompt is not what makes the answer good. What the long prompt gives this design is one cached text for everything (answers, briefs, websites beside reviews) with no search step to build or tune. That is a convenience, not a measured gain in quality.

## 7. Savant does not know how often

Snap has counted how often each of 16 findings is said in each of the six cities, so the true order of the cities is known for each. Savant was asked to put the cities in order for every finding, without the counts, from the whole market and from slices of it (`bench/rank.py`). The score is the share of city pairs put the right way round, among pairs whose true rates differ by half or more. A coin toss scores 50%.

| What Savant was shown | Tokens | Pairs in the right order | Top city right (of 16) |
|---|---|---|---|
| The whole market | 3,710,675 | 39 of 125 (31%) | 1 |
| The whole market, again | 3,710,675 | 31 of 125 (25%) | 1 |
| 1M tokens found by search | 829,885 | 79 of 125 (63%) | 8 |
| 1M tokens picked at random | 1,000,977 | 65 of 125 (52%) | 2 |
| 200K tokens found by search | 176,473 | 83 of 125 (66%) | 8 |
| 200K tokens picked at random | 220,775 | 64 of 125 (51%) | 6 |
| 200K tokens picked at random, again | 222,310 | 69 of 125 (55%) | 4 |

- **From the whole market Savant gets the order backwards more often than not.** It puts Jakarta and Ho Chi Minh City near the top (average place 2.0 to 2.5 of 6) and Singapore near the bottom. By the counts Singapore comes first (1.9) and Ho Chi Minh City last (4.9), and section 3 shows the counts are not what is skewed.
- **Part of the reason is what is being measured.** A Singapore review is four times as long as a Bangkok one (450 characters against 102 at the median), so any one thing turns up in more of them. Savant seems to weigh a theme against everything else said in that city. Its order is not noise, but it is not the share of reviews either, and the share of reviews is what a number on the page has to mean.
- **A random slice is a coin toss. A search slice does better only because the search has already done some counting**: the city with more matching reviews gets more room in the slice.
- **The same holds for what is missing.** Savant was asked for things that reviewers in one city almost never mention while the other cities do, and Snap counted each claim in every city (`bench/absence.py`). A claim holds when the named city has the lowest rate and it is at most a third of the middle rate of the others. From the whole market 2 of 6 claims held (a second read of the whole market offered none); from 1M-token slices 2 of 5; from 200K-token slices 4 of 7. Too few to rank the windows, and enough to say that about half of what Savant believes is missing is not.
- **This is the reason for the whole design.** No rate, share or comparison on the page is Savant's impression. Savant's draft says which things matter; Snap counts them; Savant rewrites the draft to agree with the counts.

## 8. Savant's answers vary from one request to the next

The brief writer asks Savant, with the whole market in the prompt, for a few sentences about each business and one quote from that business's own reviews. The quote is checked like any other. The same kind of request came back very differently from one time to the next:

| Request | Businesses asked for | Briefs written | With a quote that checked out |
|---|---|---|---|
| Six cities, every business in one answer | 543 | 541 | 234 (47 of the first 54, 1 of the last 55) |
| Five cities, every business in one answer | 321 | 319 | 280, even from start to end |
| Six cities in five shares, share 1 | 109 | 109 | 103 |
| share 2 | 109 | 20 | 17 |
| share 3 | 109 | 34 | 14 |
| share 4 | 109 | 109 | 30 |
| share 5 | 107 | 107 | 72 |
| Jakarta alone, first request | 104 | 104 | 0: the quotes were left out |
| Jakarta alone, asked again | 104 | 104 | 103 |

It is not the language (Bangkok alone: 91 of 93 in Thai; Ho Chi Minh City alone: 88 of 88 in Vietnamese) and not the length of the answer alone (the five-city answer was as long and stayed even). Some answers simply stop early or skip part of what was asked.

So nothing downstream takes one answer as final. The brief writer checks what came back, asks again only for the businesses still without a checked quote, and keeps what each answer got right (`gather` in `townread/briefs.py`). With that, and with the share that must be backed set to 97%, the six-city market has a checked quote for 539 of its 546 businesses after sixteen requests, the five-city market for 318 of 321 after four, and the twelve single-city markets for 1,066 of 1,078. The reading step does the same for an answer that arrives cut short.

## 9. Who takes whose customers

A review sometimes says the customer came from, or left for, another business of the market. `townread/moves.py` finds these. Snap reads every review and picks the ones likely to tell of a move. Savant reads the picked reviews and says, for each, which business the customer left and which they went to. A move is kept only when its quote is word for word in the review, what the reviewer calls the other business is shown to be that business, and Snap, reading the review alone, agrees on the direction.

**Naming the other business.** Three ways count: the reviewer's words are part of the business's name; or Savant gives a second quote, word for word from a review of the other business, that names the same person or place; or, when matching text cannot show it, Snap is given only the reviewer's words and the business's name and agrees they are the same. The third way exists because Bangkok reviewers write clinic names in Thai while the listings are in English: only 2 of Savant's first 20 Bangkok moves passed a text match. On Bangkok, Snap gave the business Savant named at least 0.5 for 15 of 25 moves and never gave a randomly chosen other business more than 0.24.

### Does it need the whole market? No.

The first version gave Savant the whole market with Snap's list. The test: give it the same instructions and the same list, with only the picked reviews in the text under their businesses' headings, twice (`bench/movesnarrow.py`). Every list went through the same checks.

| Market | Whole market: tokens | Listed | Kept | Picked reviews only: tokens | Listed (two reads) | Kept (two reads) | Kept by any of the three reads |
|---|---|---|---|---|---|---|---|
| Metro Manila | 641,736 | 26 | 22 | 141,916 | 30 and 27 | 28 and 25 | 31 |
| Singapore | 760,829 | 61 | 32 | 226,993 | 52 and 42 | 30 and 28 | 45 |
| Jakarta | 736,008 | 23 | 18 | 114,015 | 28 and 25 | 23 and 21 | 27 |
| Kuala Lumpur | 779,440 | 41 | 32 | 174,145 | 45 and 46 | 38 and 37 | 44 |
| Bangkok | 676,146 | 25 | 18 | 144,448 | 21 and 17 | 16 and 13 | 20 |
| Ho Chi Minh City | 824,482 | 15 | 9 | 194,026 | 16 and 15 | 12 and 11 | 16 |
| Dubai | 1,009,342 | 28 | 20 | 199,583 | 29 and 32 | 23 and 23 | 31 |
| London | 1,062,536 | 71 | 49 | 314,329 | 78 and 77 | 64 and 54 | 72 |
| Sydney | 700,613 | 49 | 37 | 179,523 | 41 and 50 | 31 and 38 | 46 |
| **Nine cities** | | **339** | **237** | | **340 and 331** | **265 and 250** | **332** |
| Six cities in one market | 3,725,773 | 30 | 23 | 878,411 | 124 and 67 | 94 and 57 | 120 |

- **In a city the picked reviews alone do as well**: 265 and 250 moves kept against 237, from about a fifth of the tokens. The second-quote joins, which should need the other business's reviews, were found nearly as often (5 and 7 against 9): those reviews are often among the picked ones.
- **With six cities in one prompt the whole read does far worse.** It listed 30 moves where the six cities read one at a time list 191. From the 3,035 picked reviews alone it listed 124 and 67.
- **Two reads do not list the same moves.** Across the nine cities any one read kept 237 to 265 and the three together 332.

So the product now reads only the picked reviews, twice, and keeps whatever passes the checks from either read.

### What the product finds

| Market | Reviews | Snap picked | Savant listed, two reads | Kept | Told by the name | By a second quote | By Snap on the name |
|---|---|---|---|---|---|---|---|
| Metro Manila | 5,702 | 554 | 58 | 31 | 25 | 0 | 6 |
| Singapore | 4,616 | 760 | 95 | 41 | 39 | 1 | 1 |
| Jakarta | 8,359 | 396 | 54 | 29 | 24 | 0 | 5 |
| Kuala Lumpur | 7,054 | 731 | 91 | 43 | 36 | 0 | 7 |
| Bangkok | 7,226 | 478 | 35 | 14 | 3 | 0 | 11 |
| Ho Chi Minh City | 7,177 | 525 | 22 | 12 | 6 | 2 | 4 |
| Dubai | 8,271 | 780 | 52 | 22 | 17 | 0 | 5 |
| London | 8,172 | 1,294 | 153 | 74 | 66 | 0 | 8 |
| Sydney | 5,910 | 745 | 72 | 33 | 31 | 2 | 0 |
| Beauty salons, Dubai | 6,959 | 155 | 9 | 3 | 3 | 0 | 0 |
| Beauty salons, Abu Dhabi | 6,590 | 111 | 3 | 1 | 1 | 0 | 0 |
| Beauty salons, Sharjah | 6,434 | 81 | 4 | 2 | 1 | 0 | 1 |
| **Twelve city markets** | **82,470** | **6,610** | **648** | **305** | **252** | **5** | **48** |
| Six cities in one market | 32,454 | 3,035 | 175 | 108 | 85 | 3 | 20 |
| Five cities in one market | 20,909 | 2,900 | 162 | 99 | 91 | 2 | 6 |

Moves are a floor: a review that tells of a move without naming the other business in a way that can be confirmed is left out, and a third read would add more.

## 10. Rare things: does a sample miss them?

A common theme shows in any sample. A thing said by 10 reviews in 32,454 should not: a 200K-token window holds about 1 review in 27, and no search can be aimed at something nobody has named yet. If the whole market in one prompt is needed anywhere, it should be here. Three questions about rare things were put to Savant with the whole six-city market (twice), and with windows of 1M and 200K tokens filled at random or by a search for the question's own words (`bench/rare.py`). Every answer went through the product's checks. A finding is rare and repeated when Snap counts it in 3 to 32 reviews (at most 1 in 1,000) at 3 or more businesses.

| What Savant was shown | Tokens | Findings written | Stand (3 or more reviews) | Rare and repeated |
|---|---|---|---|---|
| Whole market | 3,710,772 | 7 | 7 | 5 |
| Whole market, again | 3,710,772 | 12 | 6 | 3 |
| 1M at random | 1,009,158 | 22 | 22 | 12 |
| 1M by search | 966,552 | 20 | 12 | 6 |
| 200K at random | 226,511 | 20 | 12 | 3 |
| 200K by search | 210,703 | 21 | 21 | 8 |

- **The whole market was not needed here either.** Two whole reads gave 5 and 3 rare and repeated findings; the windows gave 3 to 12.
- **Why a window works.** The reader does not have to see a thing three times to name it. It names what it sees once, Snap counts it over every review, and the count says whether it is repeated. Three of the eighteen answers listed only one-off things, each said by a single review: two from windows and one from a whole read. The count removed all of them.
- **Savant writes less the more it is shown.** The whole reads wrote 7 and 12 findings over three questions, the windows 20 to 22. The same happened with themes (section 6) and with customer moves (section 9).
- **What the whole read's findings looked like:** teeth pulled beyond the agreed plan (14 reviews); a cat's whiskers cut off in grooming (11 reviews); an owned pet's ear tipped like a stray's (14 reviews); ear cut or tipped without consent (10 reviews); the vet's answer is 'google it' (14 reviews). From the windows: pressure to delete negative reviews (11 reviews); premature euthanasia suggestions (32 reviews); negative reviews deleted or hidden (13 reviews); expired medicine dispensed (12 reviews); a dead pet returned in a plastic or trash bag (3 reviews); the pet goes missing while at the clinic (31 reviews); a surcharge for arriving late (28 reviews); cash only, no card or transfer (23 reviews).
- One run per window and three questions, so the order of the rows means little. What the table supports is that no row is far ahead.

## 11. How long until something shows

Run 2026-12-18, at low thinking effort.

**Reading is quick once the prompt is cached. Thinking is the wait.** Given a question that needs no thought, Savant answers from a cached prompt in 6 seconds (Metro Manila, 639K tokens) and 15 seconds (six cities, 3.71M tokens). The six-city prompt takes 104 seconds when it is not cached. A real question about Metro Manila, from the same cached prompt, took 341 seconds to its first word, with 24,584 tokens of thinking. Nothing is sent while Savant thinks, so there is nothing to show.

**The same question, four times.** "Why do pet owners leave their vet and never come back?", six cities, cached prompt:

| Run | Tokens of thinking | First word | Findings | Count finished | Reviews counted |
|---|---|---|---|---|---|
| 1 | 13,665 | 217 s | 5 | 425 s | 7,765 |
| 2 | not kept | 158 s | 6 | 377 s | 8,362 |
| 3 | 52,592 | 643 s | 8 | 862 s | 9,742 |
| 4 | 5,479 | 86 s | 8 | 300 s | 8,669 |

The wait follows the thinking, and the thinking varies almost tenfold on one question. The count is steady: 195 to 205 seconds each time, for Snap to read 32,454 reviews against every finding and the ones that pass a second time. The findings differ from run to run as well (section 8).

**So the page shows a first take.** A second, short request goes out at the same moment: one sentence and three things, each with one quote, checked like any other. Asked directly from a cached prompt it took 19, 49 and 25 seconds on Metro Manila and 76 and 46 seconds on six cities, and all 15 quotes were found word for word. Through the page it showed after 32 seconds on Metro Manila and after 31 and 38 seconds on six cities. It goes to another key: two reads of the six-city prompt in one minute pass a key's limit of 5.5M tokens a minute, and the first take then waits behind the answer.

**What reaches the page** (`bench/live.py`, one run each):

| Market | Tokens in the prompt | First finding on the page | Checked answer |
|---|---|---|---|
| Sydney, not cached | 697,032 | 135 s | 193 s |
| Sydney, cached | 697,032 | 33 s | 84 s |
| Ho Chi Minh City, read ahead by the server | 822,001 | 99 s | 149 s |
| Six cities, not cached | 3,710,767 | 393 s | 600 s |
| Six cities, cached | 3,710,767 | 153 s | 317 s |

In every run the reviews the page lit while Snap counted added up, finding by finding, to the counts in the stored answer. A whole review is put into English in 8 to 22 seconds the first time it is opened, and at once after that.

## Limits

- **Savant runs at a fixed temperature of 1**, so its numbers move between runs. Most Savant rows are one run.
- **Answer keys are pooled.** A complaint no method flagged is only caught by the 400-review sample.
- **Count checks are samples**: 20 reviews a side per point.
- **The reviews themselves are a sample.** Google gives 20 reviews per request; each business is read in three orders (newest, lowest rated, most relevant), so low ratings are over-represented. Comparisons between businesses allow for star rating; shares of a whole market do not.
- **The judges are models too.** They disagree with each other on 3% to 6% of the pooled reviews (26 of 677, 20 of 632, 45 of 715).

## Run it again

```bash
Q="Which reviews say the reviewer could not reach the clinic ..."   # the full question is the one stored in data/experiments/recall/end-1.json
python -m townread.ask jakarta "$Q" --list-support --no-audit --out data/experiments/jakarta/recall --name read-1
python -m townread.outreach jakarta             # Snap's one look over every review
python -m bench.second jakarta                  # the answer key and the table for another market
python -m bench.gold && python -m bench.reach   # the same for Manila, with every method
python -m bench.batch 4 8 16
python -m bench.counts sydney <answer id>       # judges against the counts of one answer
python -m bench.doublecheck london jakarta manila
python -m bench.predict
python -m bench.depth sea world manila
uv run --with numpy python -m bench.retrieval sea world manila
uv run --with numpy python -m bench.rank sea
uv run --with numpy python -m bench.fair sea 0 7 14
uv run --with numpy python -m bench.absence sea
uv run --with numpy python -m bench.smallwindow sea dc74c2 b4f8cf 02257c ec2b13 c55e76 e42757 a03f9e 2dd5f3
uv run --with numpy python -m bench.rare sea
python -m bench.movesnarrow bangkok --runs 2
python -m townread.first sea "Which clinics do reviewers trust most with emergencies at night?"   # a first take, timed
python -m bench.live sydney "What do owners say about pain relief?" --port 4340   # what reaches the page, from Ask to the checked answer
```

`bench.gold`, `bench.second`, `bench.counts` and `bench.fair` need `ANTHROPIC_API_KEY`. `bench.retrieval`, `bench.rank` and `bench.fair` need `OPENAI_API_KEY` for the search.
