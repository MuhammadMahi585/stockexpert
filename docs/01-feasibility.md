# StockExpert: feasibility report

Date: 27 December 2026. Status: draft. Decided: StockExpert will be a **private tool for one user**. This replaces the earlier paid-product plan. Data source and design not yet agreed.

## What "private tool" changes

- **No public pages, sharing or customers.** Everything sits behind the owner login. Going public or paid later reopens the PSX licence and SECP questions.
- **Yahoo is not the recommended source.** Its [terms](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) prohibit automated collection for any purpose without permission. The Yahoo results below only show what data exists.
- **PSX portal scraping stays ruled out.** Personal use allows a single copy, not systematic retrieval.
- **Recommended source: EODHD.** It lists [597 active Karachi tickers](https://eodhd.com/exchange/KAR). Its [personal plans](https://eodhd.com/pricing) offer daily history at USD 19.99 a month; company financials are a separate USD 59.99 plan. The free package has 1 year of history and 20 calls a day, enough for a quality check. Its full terms, KSE-100 coverage and accuracy are not checked yet.
- Where sections below differ, this section takes priority.

## Verdict

**Feasible as an end-of-day ranking and research tool. Not feasible as a free, public, real-time prediction service.**

| Area | Verdict | Why |
|---|---|---|
| Daily price history, free | Yes, with risk | Yahoo Finance covers 93 of the 100 KSE-100 stocks, but it is an unofficial source |
| Real-time prices, free | No | PSX licenses live data, and its portal rejected our direct data requests |
| Short-term ranking | Possible, unproven | Must beat simple baselines after costs in a backtest |
| Long-term ranking | Partly | Needs company financials over time; no free, reliable source confirmed yet |
| Public launch | Conditional | Needs PSX data permission and an answer from SECP on analyst registration |
| Hosting on free tiers | Likely | Workload is one small daily batch job; current tier limits not checked |

## 1. Data

All checks were run on 27 December 2026.

### Yahoo Finance (`SYMBOL.KA`)

- KSE-100: 93 of 100 stocks found. All 93 were current to 24 December 2026, and every last close matched PSX within 0.1%.
- 86 of those 93 have history from 2016 or earlier.
- Missing: AHCL, BML, ENGROH, GAL, HUBC, NOVENTRA, TPLRF1. HUBC and ENGROH are important gaps.
- Wider market: 26 of 48 sampled PSX symbols were found.
- The KSE index symbol tried (`^KSE`) returned nothing, so a benchmark needs another source.
- The "current price" field is stuck in July 2024 on the stocks inspected. Use the daily history only.
- Only last closes were compared with PSX. Older history and dividend/split adjustments still need checking.
- It is an undocumented endpoint and can change or stop. Its terms have not been reviewed.

### PSX Data Portal

- Company and screener pages load normally. The screener lists 760 securities with price, P/E, dividend yield, market cap, free float and volume.
- The data addresses commonly used by scrapers (`/timeseries/...`, `/symbols`, `/market-watch`) returned 404 to direct requests. Pages carry a per-page key, which suggests scripts are being blocked. We did not try to bypass this.
- PSX's website terms prohibit systematic retrieval without written permission and limit downloads to personal, non-commercial use.
- PSX's legal notice prohibits redistributing data without a licence. It also covers commercial use of derived data.
- Licensing contact: marketdatarequest@psx.com.pk. No price list was found.

### Consequence for the design

Put every source behind one replaceable interface, so a licensed PSX feed can replace Yahoo without changing the rest of the app.

## 2. Which stocks can be ranked

About 259 securities trade roughly PKR 5 million or more a day, and about 190 trade PKR 10 million or more (30-day average volume x latest price). Thinly traded stocks produce impressive but untradeable signals, so they should be excluded. The KSE-100 is a sensible starting universe.

## 3. Can growth be predicted?

Nobody can reliably say which stocks will grow. A realistic goal is a ranking whose top group beats the market more often than chance, with its record shown openly.

Published PSX evidence is mixed. One study of KSE-100 data (2004-2019) finds a momentum effect; another, of 466 firms (2009-2017), does not. Studies also disagree about value. So each signal must be tested, not assumed.

### Proposed method

| | Short term | Long term |
|---|---|---|
| Horizon | About 20 trading days | About 12 months |
| Inputs | Momentum, reversal, volatility, volume, sector strength | Value, profitability, growth, debt, dividends, 12-month momentum |
| First model | Transparent factor score | Transparent factor score |
| Advanced model | Gradient-boosted ranking (LightGBM) | Only if enough history of financials exists |

Pakistan-specific inputs to test: SBP policy rate, USD/PKR, oil price, sector, and days locked at the circuit breaker.

### Rules for an honest test

1. Walk-forward testing only, with a gap between training and test periods.
2. Use only information that was public on each date, including when financial results were published.
3. Include trading costs, capital gains tax and circuit-breaker days when no trade was possible.
4. Compare with the KSE-100, an equal-weight basket and simple momentum.
5. Using today's KSE-100 members for past years inflates results, because failed companies are missing. Obtain past membership or state the bias.
6. The advanced model ships only if it beats the simple score. If neither beats the baselines, the site says so and presents a screener, not predictions.

## 4. Regulation

News reports say amendments notified in January 2026 require research analysts to register with SECP, partly in response to social-media stock commentary. SECP's site refused our requests, so **we have not read the regulation** and cannot say whether an algorithmic ranking site is covered. Ask SECP or a Pakistani securities lawyer before any public launch. A disclaimer alone should not be assumed to be enough.

## 5. Competition

FinHisaab, Ticker Analysts and PSX Invest already advertise PSX screening or AI analysis. A possible difference is a **published track record**: every past pick kept, including the losers, against the KSE-100.

## 6. Technology

| Part | Proposal | Reason |
|---|---|---|
| Website | Next.js | Your choice |
| API | Express | Your choice |
| Model job | Python, run daily | Strongest free tools for ranking models and backtests; not installed on this PC yet |
| Database | Supabase (Postgres) | Prices, dates and rankings are relational; also offers sign-in, and you want to learn it |
| CI/CD | GitHub Actions | Tests on each push; can also run the daily job |

MongoDB would also work and you may know it better. Using both would add work without a benefit.

## 7. Main risks

| Risk | Response |
|---|---|
| Yahoo stops working | Replaceable source, stored history, stale-data warning |
| Model has no real edge | Baselines and the ship rule in section 3 |
| Data or analyst rules block a public launch | Keep it private until both are answered |
| Users treat rankings as advice | Show uncertainty, reasons and past misses |

## 8. Proposed stages

1. Agree scope and write the design
2. Diagrams and Figma screens
3. Data collection and quality checks
4. Backtest: **go/no-go point for predictions**
5. API and website
6. CI/CD, security checks and deployment guide

## Sources

- PSX: [data vending and legal notice](https://www.psx.com.pk/psx/product-and-services/data-services-vending), [terms of use](https://www.psx.com.pk/psx/terms-of-use), [screener](https://dps.psx.com.pk/screener)
- SECP registration: [ProPakistani, 8 January 2026](https://propakistani.pk/2026/01/08/research-analysts-to-require-secp-registration-under-new-rules/), [APP](https://www.app.com.pk/business/secp-revamps-research-analyst-regulations-to-enhance-investor-confidence-transparency/)
- Factor studies, read as search summaries and not in full: [Carhart model on KSE-100](https://ir.iba.edu.pk/businessreview/vol19/iss1/2) and [machine learning on Pakistani equities](https://ideas.repec.org/a/spr/futbus/v11y2025i1d10.1186_s43093-025-00560-4.html) and [466-firm momentum study](https://ideas.repec.org/a/sae/globus/v26y2025i2p364-379.html). The search summary did not label which link belongs to which finding, so confirm before citing.
- Competitors: [FinHisaab](https://finhisaab.com/kse-100-stock-screener), [Ticker Analysts](https://tickeranalysts.com/blog/how-to-invest-in-psx-2026), [PSX Invest](https://superbcompanies.com/organizations/psx-invest/)
