# StockExpert: design

Date: 27 December 2026. Status: **approved 27 December 2026**.
**Approved addition:** `07-version-3-rules.md` adds stop losses, a 2 to 3 year plan, a portfolio page and a news page.
Items marked *(my call)* are starting assumptions. Change any of them.

## 1. Purpose

A private website that ranks Pakistan Stock Exchange shares each trading day and shows its owner:

- the 10 strongest candidates for about 1 month (20 trading days)
- the 10 strongest candidates for about 12 months
- why each was picked, how risky it is, and how past picks actually performed

The rankings support the owner's own research. They do not promise growth.

### Goals

- Top lists ready each evening after the market closes
- Every score can be explained in plain words
- Every past pick is kept and measured, including losers
- Built the way a professional team would: tests, CI/CD, documentation
- The owner learns Supabase

### Not included

- Public pages, sharing or other users
- Real-time or intraday prices
- Placing trades or connecting to a broker
- Company financials (possible later, separate USD 59.99/month plan)
- News that changes a ranking or a trade. Headlines are shown for information only

### It has failed if

- it shows old data as if it were current
- it reports good results that came from a testing mistake
- past picks can be quietly changed
- EODHD data or keys end up in a public place

## 2. Approaches considered

| Data route | Trade-off | Decision |
|---|---|---|
| **EODHD, free test first** | Automatic; about USD 20/month if the test passes | **Chosen by you** |
| PSX files downloaded by hand | Free; daily manual work and slow history | Not chosen |
| Made-up data only | Free; no real picks | Used for development and automated tests only |

EODHD's [terms](https://eodhd.com/financial-apis/terms-conditions) let an individual store and analyse data for private investing. They prohibit sharing, redistributing, displaying or granting others access, and payments are non-refundable.

## 3. What you see

```
+--------------------------------------------------------------+
| StockExpert      Data: Thu 24 Dec 2026  OK        [Sign out] |
| [1 month]  [12 months]          Model status: NOT YET PROVEN |
+--------------------------------------------------------------+
|  #  Stock   Score  Risk    Why                               |
|  1  AAA      91    Medium  Strong 3-month trend, rising vol. |
|  2  BBB      88    Low     Near 52-week high, steady         |
|  ...                                                         |
+--------------------------------------------------------------+
| Past picks vs average stock:  [line chart]   [See record]    |
+--------------------------------------------------------------+
```

| Page | Shows |
|---|---|
| Sign in | Email and password, create account (invited emails only), forgotten password by email link |
| Home | Both top-10 lists, data date, model status |
| Stock | Price chart, score breakdown, risk, past rankings |
| Track record | Every completed and open pick against the benchmarks |
| Model | Backtest results, method and version |
| System | Last job, data problems, stocks excluded and why |

A score of 91 means "ranked above 91% of eligible stocks today". It is **not** a 91% chance of rising, and the page says so.

If fewer than 10 stocks qualify, the list is shorter. If data is more than one trading day late, a red banner appears and no new picks are created.

## 4. How it fits together

```
EODHD --> Python daily job --> Supabase (Postgres) --> Express API --> Next.js --> you
               |                      |
         full history file       sign-in service
```

| Part | Job |
|---|---|
| `apps/web` | Next.js, TypeScript. Screens only |
| `apps/api` | Express, TypeScript. Checks sign-in, reads results |
| `jobs/model` | Python. Downloads, checks, scores, records, backtests |
| `supabase/` | Database tables and access rules, as versioned files |
| `tools/` | Free data check |

- The browser never contacts EODHD and never receives its key.
- The Python job is the only part that writes rankings.
- EODHD sits behind one replaceable module, so another source can be added later.
- Express is kept because you asked for it; Next.js alone could do this small job *(my call to keep it)*.

### Daily job

Runs Monday to Friday at 21:00 Pakistan time through GitHub Actions *(my call)*. If prices are not ready it tries again the next morning. EODHD's actual update time for Karachi must be confirmed.

1. Download the last 430 days of prices, splits and dividends for every stock.
2. Check them. If serious checks fail, stop and keep yesterday's lists.
3. Choose eligible stocks.
4. Calculate both rankings.
5. Save the rankings and top 10 together, so a half-finished list can never appear.
6. Update the results of older picks.

Running it twice for the same day must not create duplicates.

## 5. Data rules

**Eligible stock** *(my call; adjustable)*:

- ordinary share, not a fund, preference share, right or bond
- median traded value of at least PKR 10 million a day over 60 trading days
- traded on at least 95% of the last 60 trading days
- at least 252 trading days of history for the 12-month list, 130 for the 1-month list

**Prices.** Returns use the close adjusted for dividends and splits. Traded value uses the unadjusted close multiplied by volume. Adjusted prices are recalculated by the provider after each dividend, so mixing old and new copies would show false falls. The daily job therefore re-downloads the last 400 days for every stock in one go, and the full history weekly. EODHD adjusts volume for splits, so traded value around split dates is flagged for review.

**Quality checks:** missing days, duplicates, zero or negative prices, high below low, moves larger than the circuit breaker allows, and sudden falls in stock count.

**Storage.** Full history is kept as a compressed file in private Supabase storage; the database holds the latest 5 years. This is meant to stay within the free tier, whose current limits must be confirmed before setup.

### Tables

| Table | Contents |
|---|---|
| `securities` | Symbol, name, type, active or delisted |
| `daily_prices` | One row per stock per day |
| `model_versions` | Settings, status and approval date |
| `ranking_runs` | Date, horizon, model version, data date |
| `rankings` | Score, rank, risk and reasons for every eligible stock |
| `picks` | The top 10 and the date they were chosen. Cannot be edited or deleted by the app |
| `pick_results` | Entry price (next trading day's open), return so far, final return and benchmark return |
| `backtests` | Results for each test period |
| `job_runs` | Start, finish, status and problems |

## 6. Prediction method

### Version 1: transparent score

Each signal is converted to a rank from 0 to 100 among eligible stocks that day, then combined.

| 1-month list | Weight | 12-month list | Weight |
|---|---:|---|---:|
| 3-month return, skipping the last 5 days | 30% | 12-month return, skipping the last month | 40% |
| Strength against the average stock, 1 month | 20% | Price against its 200-day average | 20% |
| Closeness to 52-week high | 20% | Lower volatility over 12 months | 20% |
| Volume trend, 20 days against 60 | 15% | Smaller worst fall over 12 months | 20% |
| Lower volatility over 60 days | 15% | | |

These weights are starting assumptions *(my call)*, not proven values. For stocks with under a year of history, closeness to the high uses the history available. The 12-month list is price-only and is labelled **limited**, because it knows nothing about profit, debt or value.

**Risk** is Low, Medium or High by thirds of 60-day volatility. A stock that locked at its circuit breaker in the last 5 days is always High.

### Version 2: machine learning

A LightGBM ranking model for the 1-month list only. It uses the version 1 signals plus sector (if available), and may later test the SBP policy rate, USD/PKR and oil. It replaces version 1 only if it beats it in the same test. The 12-month list stays with version 1, because ten or so years contain too few independent 12-month periods to train reliably.

## 7. Proving it works

The free EODHD plan has only 1 year of history, so **this step needs at least one paid month.**

- **Walk forward:** learn from the past, test on the following year, move ahead, repeat. Leave a gap as long as the prediction period between the two.
- **Realistic trading:** score after today's close, buy at the next day's open, hold 20 or 252 trading days.
- **Costs:** 0.5% each way for commission and slippage *(my call)*. Tax is reported separately because it depends on you.
- **Circuit breakers:** a stock that opens locked at its limit cannot be bought. A locked stock is sold on the next day it can trade.
- **Failed companies included:** use delisted stocks. If EODHD's delisted data is incomplete, results carry a warning.
- **Final exam:** the most recent 12 months stay untouched until the method is fixed, and are used once.
- **Compared with:** the average eligible stock, KSE-100 if available, simple 3-month momentum, and random picks.

- **No double counting:** lists are made daily, but 20-day results overlap. Headline results use one list every 20 trading days (every 252 for the 12-month list). The track record page follows the same rule and shows the other daily lists separately.

### Status rule *(my call)*

The 1-month list is **PASSED** only when all are true:

1. After costs, it beats the average eligible stock over the full test.
2. It does so in at least 60% of the test years.
3. It beats the random picks in at least 95 of 100 trials.
4. The result still holds if costs double.
5. It also beats the average eligible stock in the final exam.

Otherwise it is **NOT YET PROVEN** or **FAILED**. If it fails, the list is replaced by a plain stock screener. The 12-month list can never show better than **LIMITED EVIDENCE** in this version.

Even PASSED is evidence from the past, not a guarantee.

## 8. Security

- Three people, each with a separate account and portfolio. Only invited email addresses can make an account; Supabase refuses every other address
- A forgotten password is changed through a link sent to that person's email
- The API also checks that the signed-in user is the owner
- Database access rules deny everything by default
- Keys live only in `.env` and in the secret stores of GitHub and the hosts
- **GitHub repository must be private.** Downloaded data is never committed
- Automated tests use made-up data only

## 9. Testing and CI/CD

On every push, GitHub Actions checks formatting and types, runs tests for all three parts, builds the apps, and scans for leaked secrets and vulnerable packages.

Tests that matter most:

- a score for a date does not change when later prices are added (catches "seeing the future")
- costs, locked days and delisted stocks are handled correctly
- old picks cannot be changed
- a failed or late download never creates new picks
- someone who is not the owner sees nothing

You push to GitHub and deploy. Suggested hosts: Vercel for the website and Render for the API, both to be checked for current free-tier rules. A free API host may be slow on the first visit.

## 10. Stages

| # | Stage | Finished when |
|---|---|---|
| 1 | Free data test | The check prints PASS |
| 2 | Diagrams and Figma screens | You approve them |
| 3 | Project setup, database, CI | Tests pass on GitHub |
| 4 | Data download and checks | Made-up and real data load correctly |
| 5 | Version 1 score and backtest | Status rule applied; **go/no-go** |
| 6 | API and website | All pages work with sign-in |
| 7 | Machine-learning version | Kept only if it wins |
| 8 | Deployment guide and launch | You deploy; first live list recorded |

Diagrams for stage 2: user flow, system overview, database, daily job sequence, and CI/CD flow.

**When to pay:** after stage 1 passes and stage 4 works on made-up data. This avoids paying while software is being built.

## 11. Still to confirm

| Question | When |
|---|---|
| Is EODHD's Karachi data accurate and complete? | Stage 1 |
| Is a KSE-100 benchmark available? If not, use the average eligible stock | Stage 1 |
| How much delisted history exists? | Stage 1 count, stage 4 detail |
| May stored data be kept after cancelling? Ask EODHD support | Before paying |
| Current free-tier limits for Supabase, Vercel, Render and GitHub Actions | Stage 3 |

If stage 1 fails, stop and choose another source before spending money.

## 12. Left to the builder

Library choices, chart library, exact API addresses, file layout inside each app and visual styling, within the rules above.
