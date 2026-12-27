# Edge cases and missing features

## Covered now, each with an automated test

| What can go wrong | What the program does |
|---|---|
| Only some shares have today's price | Waits, then tries again the next morning |
| A share is split or pays a dividend | Corrects all older prices, so it does not look like a loss |
| The provider's rows are broken or empty | Repairs days without trading, leaves out broken rows, stops if there are many |
| A share you should hold cannot be downloaded | The whole day waits, so no stop loss is missed |
| The opening price is locked at the daily limit | The order is not carried out; a sale is tried again each day |
| A share stops trading or leaves the market | Its loss stays in the record |
| The computer or job is off for days | Missed days are worked through one by one |
| The job runs twice | The second run changes nothing |
| The list comes after the market opened | It is marked late |
| The provider stops updating | An error after 5 weekdays without prices |
| A company pays one big dividend | It is not ranked, and the page says why |

## To add with the real website, in this order

1. **Email alert** when a stop loss is reached, a sale is due or the daily job fails.
2. **Real purchases**: type what you bought and at what price, so advice uses your prices and not the plan's.
3. **Costs and tax**: your broker's fee and the current tax rates, set by you, taken off every result.
4. **Type a live price**: copy the price from your broker's app into a share to see at once whether to buy, wait or sell.
5. **Upcoming dividends**: the last day to buy for the next payment, when a source gives it.
6. **Company value**: profit, debt and price compared with earnings. Needs a source with past company accounts.
7. **Backup**: download all your records as one file. The free database plan has no backups.
8. **Holiday calendar** for PSX, so the plan shows the right next trading day.

## Known and left for later

- If the number of listed shares really falls by more than 10% in one day, the job stops until the owner confirms it.
- A sale delayed by locked days at the end of the main test can use the first days of the final exam. The effect is very small.
- Rights issues are not in the provider's split and dividend lists.

## Live prices: what was found on 27 December 2026

- EODHD returned no live or delayed quote for a PSX share.
- TradingView's free website charts do not list PSX.
- PSX requires a licence to reuse its live data and publishes no price for one person.
- PSX Lens offers free prices after the close, but does not say where its licence comes from. It is not used.
- The owner's broker app is the place for live prices. Both plans decide after the close and buy at the next opening, so they do not need live data.
