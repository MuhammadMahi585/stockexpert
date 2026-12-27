# Version 3: new rules

Status: **approved.** Date: 27 December 2026.
Preview: `design/screens-v3.html`. Every company, price and headline in it is made up.
Every number below is a starting assumption. None has been tested on real PSX data.

## Pages

| Page | Question it answers |
|---|---|
| Today | What do I do on the next trading day, and how is my money split? |
| Short term | What do I buy, at what price, where is the stop loss, when do I sell? |
| Long term | Which shares do I hold for 2 to 3 years, and when do I buy each part? |
| My portfolio | Which of my shares should I sell, how many, and why? |
| News and market | Is the market healthy, and what is in the news? |
| All shares, Track record, Model, System | Same as version 2 |

3D charts show an overview only. The same main numbers are always in text or a table.

## Short-term plan, up to 1 month

- Up to 10 shares, from the 1-month ranking.
- Buy at the next trading day's opening price. Skip the share if it opens more than 2% above the last close.
- Stop loss: 4% to 12% below the buying price, wider for shares that move more.
- Money per share: 10% at most, and less for risky shares, so that a stop costs about 1% of the plan.
- Sell at the stop loss or after 20 trading days, whichever comes first. Replace a sold share with the best one not owned.
- Stop distance: 3 times the share's normal daily move over 60 days, kept between 4% and 12%.
- A share sold at its stop is not bought again for 20 trading days.
- A stop loss is not a guaranteed price. At a daily price limit there may be no buyer.

## Long-term plan, 2 to 3 years

- 10 shares with 10% each, and at most 2 from one sector. This gives at least 5 sectors.
- Buy in three equal parts, about 4 weeks apart.
- Review every 3 months. Sell a share that is outside the top 30.
- A place freed by a safety exit stays in cash until the next review.
- Safety exit: 25% below the highest price since buying.
- Sell after 3 years at most (756 trading days).
- Status is never better than `LIMITED_EVIDENCE`. Prices alone say nothing about profit, debt or value, and few separate 3-year periods exist to test.

## My portfolio

- The owner adds a picture. Reading it must be free: a text reader inside the browser (Tesseract.js is the first choice), not a paid AI service.
- The picture is never uploaded. The owner checks and corrects every number before any answer is used.
- Highest price and days held are not in most broker screenshots. The owner enters the buying date, and the app calculates both.
- Answers follow the two plans' rules in this order: stop loss, time limit, rank (long term), too much in one share (more than 12.5% of the total, only with 8 or more shares; sell back to 10%).
- Sell all, except for "too much in one share", which sells only the extra.
- Reading accuracy must be tested on the owner's own broker screenshots. If it is poor, the owner types the numbers.

## Market signal

Five checks from daily prices: average share above its 200-day average; at least half of shares above theirs; average share up over 1 month; daily swings not more than 10% above normal; more shares near a yearly high than a yearly low.

| Good checks | Signal | Effect on the short-term plan |
|---|---|---|
| 4 or 5 | Invest as planned | Full size |
| 2 or 3 | Go slowly | Half size for new shares |
| 0 or 1 | Wait | No new shares; keep following stop losses |

The signal is used only if it improves the past-data test after costs.

## Headlines

- Refreshed every hour, for Pakistan and the world. Show the headline, source, time and a link, not the article.
- A small free AI model (FinBERT is the first choice) labels each headline good, bad or no clear effect.
- Headlines **never** change the signal, the lists or a sell answer. One study of US index news found no edge that lasted after costs (https://arxiv.org/abs/2505.01432). It was read from search results, not in full, and no test on the KSE-100 was found.
- If headlines are more than 2 hours old, the page says so.
- Possible sources, to check before building:
  - GDELT: reported to be free, with a source link required, and at most one request every 5 seconds. Pakistan filtering is not confirmed.
  - Business Recorder and Dawn feeds: they exist, but their terms of use were not found. Use only after their terms are read.
- Check that the free GitHub Actions allowance covers an hourly job.

## What this changes in the build

| Part | Change |
|---|---|
| Core Task 5 | Market signal; sector limit for the long-term list |
| Core Task 6 | Stop loss, "pay up to" price, trailing exit, three-part buying |
| Core Task 7 | Test each plan with and without stop losses and the market signal. Keep a rule only if it helps |
| Core Task 8 | Tables for holdings, plan actions, signals and headlines; sector for each share |
| Core Task 9 | Daily plan actions; a separate hourly headline job |
| Website plan | New pages, picture reader, 3D charts |

Stop losses often reduce returns in strategies that follow trends, because shares are sold just before they recover. The test must show whether they help here.

**Sector is now required**, for the long-term limit. EODHD has not been confirmed to supply it for PSX. Without it, a sector list is kept by hand.

## Dividends page (added 27 December 2026)

**Question it answers:** which shares pay me while I hold them for years, and how much could that be?

| Part of the score | Points | Full points when |
|---|---|---|
| How much it paid | 45 | Dividends of the last 12 months are 15% or more of today's price |
| How regularly | 25 | Four payments in 12 months |
| The price | 30 | The price is at or above its 200-day average; none at 20% below |

- Only shares that trade enough are ranked. A share that paid once is shown separately with a warning.
- Income is estimated two ways: the same payments again, and half of them. Amounts are before tax.
- More than two banks in the ten best gives a warning.
- The rule is **not tested**. It gets the label "Not tested yet" until years of past dividends are available.
- It does not know profit, debt or how safe the dividend is.
- It is a list to look at. It does not change the long-term plan.

Code: `jobs/model/src/stockexpert/dividends.py`. `tools/make-dividends.py` builds `data/preview.html` with real numbers; that file stays private.
