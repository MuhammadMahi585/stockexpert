# User test

Follow each step and write Yes or No. If a step fails, write what you saw.

The screens are still a design preview with made-up numbers. Repeat Part A on the finished website.

## Part A: the screens

Open `design/screens-v3.html` in your browser.

| # | Do this | You should see | Yes / No |
|---|---|---|---|
| 1 | Press **Sign out** | The sign-in page with the stock chart picture | |
| 2 | Press **Sign in** with both boxes empty | A message asking for your email address | |
| 3 | Type `test@example.com` and any made-up password, press **Show** | The password becomes readable | |
| 4 | Press **Sign in** | The Today page | |
| 4a | Sign out, press **Forgot your password?**, type `test@example.com` and follow the steps with a made-up password | You choose a new password and return to the sign-in page | |
| 4b | Press **Create your account** and type two different made-up passwords | A message that the two passwords are different | |
| 5 | Open **Short term** | Up to 10 shares, each with buy day, highest price to pay, stop loss and sell day | |
| 6 | On **Today**, change your money amount to a small number | The number of shares changes and the total never goes above your money | |
| 7 | Open **Long term** | 10 shares and three buying dates | |
| 7a | Open **Dividends** and change the money amount | Ten shares, the income in a year changes, and shares that paid only once are listed separately | |
| 8 | Open **My portfolio** and change a share's quantity | The sell advice changes and gives a reason | |
| 9 | Open **News and market** | Headlines, and one answer: invest, go slowly or wait | |
| 10 | Open **All shares**, turn on the Shariah filter | Only shares marked compliant stay | |
| 11 | Press **Dark mode** | Every page is still easy to read | |
| 12 | Repeat steps 1 to 9 on your phone | Nothing is cut off and nothing scrolls sideways | |
| 13 | Without help, find which share to buy first and at what price to sell it | You find both in under one minute | |

## Part B: the daily job

Do this after the EODHD check has passed and the Supabase project exists.

| # | Do this | You should see | Yes / No |
|---|---|---|---|
| 1 | Run the daily job after 21:00 on a trading day | `published` | |
| 2 | Run it again the same evening | `already_done` | |
| 3 | Run it on a Sunday | `no_new_day` | |
| 4 | Compare 10 prices with the PSX website | They match | |
| 5 | Put a wrong key in `.env` and run it | A clear message, and yesterday's list is still there | |
| 6 | Look at `picks` in Supabase and try to change a row | `picks cannot be changed` | |

The command, from the main folder:

```powershell
uv run --env-file .env --project jobs/model stockexpert daily
```
