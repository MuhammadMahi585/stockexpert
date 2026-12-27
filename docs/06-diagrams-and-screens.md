# Diagrams and screens

**Version 3 is waiting for approval:** `design/screens-v3.html`. Its new rules are in `07-version-3-rules.md`. Everything below about version 2 still applies unless that file changes it.

Status: version 2 approved on 27 December 2026. Shariah is a filter only, without its own tested list.
All companies and numbers in the screens are made up.

## Diagrams (FigJam)

https://www.figma.com/board/5oztlzXwetoq2wr4rYStsb

1. User flow
2. System overview
3. Database
4. Daily job
5. CI/CD

## Screens, version 2 (approved)

`design/screens-v2.html` holds every page, with working filters, dark mode and phone layouts.
Add `#late` to the address to see Home with late data.
It is a design preview only, not app code. It is not in Figma, because the Starter plan's limit on tool calls was reached.

### Filters

| Page | Filters |
|---|---|
| Home | 1 or 12 months, search, Shariah compliant, sector, risk, price, strong signal, sort order |
| Stock | Chart period |
| Track record | Chart period, lists ahead or behind, past list to open |
| Model | 1 or 12 months |
| System | Problems only |

### Rules

- Home filters search every ranked share, not only the top 10.
- Ranks and scores never change when a filter is on.
- Only the unfiltered top 10 is tested and counted in the track record. Home says so when a filter is on.
- The track record headline always counts every finished list.
- "Strong" means a signal in the top fifth of shares.

### Company details on the Stock page

| Detail | Where it comes from |
|---|---|
| Highest and lowest close, normal daily trading | Calculated from the price data |
| What it does, sector, listed since, KSE-100 member | A company file kept by hand, unless the data provider supplies it |
| Shariah status, stars and ratios | The PSX KMI All Share Islamic Index list |

### Buy and sell plan

- Follows the approved trading rule: buy at the next trading day's opening price, sell at the closing price after 20 or 252 trading days.
- Sample dates: list of Thu 24 Dec 2026, buy Mon 28 Dec (PSX is closed on 25 Dec), sell Fri 22 Jan 2027. The January date assumes no extra holiday.
- The selling price is a range, never one exact price. The real price should end inside it about 8 times in 10.
- The page shows the break-even price after 0.5% costs each way, before tax.
- Ranges must be tested on past data first. They are labelled "not yet proven" until then.
- Track record shows sector, buy price, sell price and result for each past pick.
- When prices are late, no buy date is shown.

### Models

The strongest model is chosen by test, not by how advanced it sounds.

| Model | Role |
|---|---|
| Clear score | First model, already approved |
| LightGBM and CatBoost | Main challengers |
| Chronos and TimesFM | Experiment |
| Combined model | Used only if it beats the others |
| Price range model | Sell range; proposed as LightGBM quantile models, adjusted so 8 in 10 results fall inside |

Reason: a study covering 2001-2023 reports that tree models beat Chronos and TimesFM for daily stock returns when those are used without extra training: https://arxiv.org/abs/2511.18578. Read from search results, not in full. It does not cover Pakistan, so the test here decides.

### How the model improves

- The clear score never learns by itself. Its weights change only by hand.
- The learning models are trained again every 3 months on all data so far *(proposed)*.
- A new copy makes practice picks for 3 months beside the current one. It takes over only if it does better after costs and the owner approves.
- 3 months gives only about three separate 1-month lists, so a close result means keep the current model.
- The track record is a check. The model is never adjusted to make it look better.
- Tree models are retrained, not fine-tuned. Fine-tuning applies only to Chronos or TimesFM, and only if they first show promise.

### Shariah status

- Three answers: compliant, not compliant, not known. A share that is not in the saved list is "not known", never guessed.
- The page shows the list's date and the accounts it was based on, because the status changes at each review.
- PSX's published notice is opened and copied into the company file by hand. It is not scraped.
- Limits shown in the sample: debt 33% (cut from 37% in February 2026), non-compliant investments 33%, non-compliant income 5%. SECP has asked PSX to consider 30% for investments. Store the limits with each list, and confirm them in the PSX notice before building.
- These facts were read from search results, not from the full notices:
  - https://www.secp.gov.pk/media-center/press-releases/secp-revises-shariah-screening-criteria-for-psx-kmi-all-share-index/
  - https://www.psx.com.pk/psx/themes/psx/uploads/PSX-KM-ALL-Recomposition-Dec-2025-N-658.pdf
  - https://mettisglobal.news/PSX-recomposes-KMI-All-Share-Islamic-Index-9-companies-in-and-26-out-65013

### Still to settle

- Settled: Shariah is a filter only. The filtered list is not tested or tracked.
- The database needs a place for company details, dated Shariah statuses and price ranges. Diagram 3 does not show it yet.

- The sector filter needs a sector for each share. The data plan has not confirmed one. Without it, a sector list must be kept by hand or the filter removed.
- If version 2 is approved, the website part of the design (`03-design.md`) needs these filters added. Build plan Tasks 1-9 still stand. The price range model, extra challengers and retraining need new tasks after them, because they need real data.

## Screens, version 1 (kept for comparison)

- Figma: https://www.figma.com/design/nWjUmlhO05X5h9gWbEjwlD (Home, Home with late data, Stock, Sign in)
- `design/screens.html` (Home, Track record, Model, System)

Version 1's sample scores do not follow the design's meaning of a score. Version 2's do.
