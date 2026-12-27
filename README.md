# StockExpert

A private website that helps a small group of people invest in the Pakistan Stock Exchange (PSX). It ranks shares by clear rules, shows what to buy, when to sell and when to wait, and checks each person's own portfolio.

It never buys or sells anything, and it is not a licensed adviser. The rules have not been proven on past years yet.

**Documents:** [Requirements (SRS)](./docs/StockExpert-SRS.pdf) | [Design (SDD)](./docs/StockExpert-SDD.pdf) | [Figma diagrams](https://www.figma.com/board/5oztlzXwetoq2wr4rYStsb) | [Figma screens](https://www.figma.com/design/nWjUmlhO05X5h9gWbEjwlD)

![Today page](./assets/readme/home.jpg)

All companies, prices and portfolios in these pictures are made up.

## Contents

- [How it was made](#how-it-was-made)
- [What to buy](#what-to-buy)
- [Your own shares](#your-own-shares)
- [The market and companies](#the-market-and-companies)
- [Accounts](#accounts)
- [On a phone](#on-a-phone)
- [Built with](#built-with)
- [Run it on your computer](#run-it-on-your-computer)
- [Settings](#settings)
- [Tests](#tests)
- [Folders](#folders)
- [Put it online](#put-it-online)

## How it was made

The project follows the full software development life cycle. Each step has something you can open.

| Step | What was done | Where to see it |
| --- | --- | --- |
| 1. Study | Checked the data sources, costs and rules for using PSX prices | [Feasibility study](./docs/01-feasibility.md) |
| 2. Requirements | Wrote down what the software must do and how each point is checked | [SRS (PDF)](./docs/StockExpert-SRS.pdf) |
| 3. Design | Drew the user flow, system, database, daily job and CI/CD, then the first screens | [Figma diagrams](https://www.figma.com/board/5oztlzXwetoq2wr4rYStsb), [Figma screens](https://www.figma.com/design/nWjUmlhO05X5h9gWbEjwlD) |
| 4. Development | Built the model, the website and the database | [Model](./jobs/model), [website](./web), [database](./supabase/migrations) |
| 5. Testing | 412 automatic tests: unit, system, integration and security | [Tests](#tests), [security test](./docs/10-users-and-security.md) |
| 6. Design document | Described how the finished software works inside | [SDD (PDF)](./docs/StockExpert-SDD.pdf) |
| 7. CI/CD | Every push is tested and scanned for secrets and unsafe libraries | [Workflows](./.github/workflows) |

Still to do: a [test with real users](./docs/08-user-test.md) and publishing.

## What to buy

### Short term, up to 1 month

The 10 strongest shares, the highest price to pay, the stop loss and the last day to sell. New buying stops when the market signal says wait.

![Short-term plan](./assets/readme/short-term.jpg)

### Long term, 2 to 3 years

10 shares, bought in three equal parts and reviewed every 3 months.

![Long-term plan](./assets/readme/long-term.jpg)

### Dividends

The shares with the best and most regular payments, the months they paid, and the income an amount of money could bring.

![Dividends](./assets/readme/dividends.jpg)

## Your own shares

### Portfolio

Total value, profit or loss, best and weakest share, dividends and the largest company and sector.

![My portfolio](./assets/readme/portfolio.jpg)

### Keep or sell

Each share gets one answer with its reason: keep it, or sell and how many.

![Advice for each share](./assets/readme/advice.jpg)

### 3-month buying plan

Type a budget and choose Shariah compliant shares only, if you want. The plan says which shares to buy, how many and in which month.

![3-month buying plan](./assets/readme/buying-plan.jpg)

It also shows a bad, a middle and a good case for the whole portfolio. This is a range from past price moves, not a promise.

![Possible profit or loss](./assets/readme/possible-result.jpg)

## The market and companies

### News and market

Five checks decide between invest, go slowly and wait. Headlines from Pakistan and the world refresh every hour.

![News and market](./assets/readme/news.jpg)

### Companies

Search the KSE-100 companies, filter the Shariah compliant ones, and open any company to see its chart and what to check before deciding.

![Companies](./assets/readme/companies.jpg)

![One company](./assets/readme/company.jpg)

### All shares

Every ranked share, with filters for sector, risk, price and signal.

![All shares](./assets/readme/all-shares.jpg)

### System

Shows when prices were last updated and any problem.

- The free price plan allows 20 requests a day, so each person's own shares are updated first.
- Prices are closing prices, not live prices.
- Ranks compare all companies on the same day, so they can be one to two weeks old.

![System](./assets/readme/system.jpg)

## Accounts

Only invited email addresses can make an account. Each person sees only their own shares, budget and advice. A forgotten password is changed through an email link.

![Sign in](./assets/readme/sign-in.jpg)

## On a phone

<p>
  <img src="./assets/readme/phone-home.jpg" alt="Today page on a phone" width="260">
  <img src="./assets/readme/phone-portfolio.jpg" alt="My portfolio on a phone" width="260">
  <img src="./assets/readme/phone-plan.jpg" alt="Buying plan on a phone" width="260">
</p>

## Built with

| Part | Tool |
| --- | --- |
| Website and server | Next.js 16 (App Router), React 19, TypeScript |
| Ranking and prices | Python 3.12, pandas, NumPy |
| Database and sign-in | Supabase (PostgreSQL 17) with row-level security |
| Share prices | EODHD |
| Portfolio from broker emails | imapflow and unpdf, for the admin only |
| Tests | pytest and Vitest |
| Checks on every push | GitHub Actions, Ruff, gitleaks, pip-audit, npm audit |

## Run it on your computer

You need [Node.js](https://nodejs.org) 22 or newer, [uv](https://docs.astral.sh/uv/) for Python, a free [Supabase](https://supabase.com) project and an [EODHD](https://eodhd.com) key.

1. Download the project and open its folder in a terminal.
2. Copy `.env.example` to `.env` and fill in the settings below.
3. In Supabase, open the SQL Editor and run the files in `supabase/migrations` in order.
4. Invite yourself in the SQL Editor, with your own address in small letters:

```sql
insert into invited_emails values ('you@example.com');
```

5. Install the Python part:

```bash
cd jobs/model
uv sync
cd ../..
```

6. Install and start the website:

```bash
cd web
npm install
npm run build
npm start
```

Open [http://localhost:3000](http://localhost:3000) and create your account.

**Prices:** the share pages need saved prices in the `data` folder, which is private and not part of the project. To see the pages with a made-up market, run this from the main folder and open `sample/data/preview.html`:

```bash
uv run --project jobs/model python tools/make-sample-page.py sample
```

## Settings

Put these in `.env`. That file is never uploaded to GitHub. Keep it private.

| Name | Needed | What it is for |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | Address of the Supabase project |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Public key for sign-in |
| `EODHD_API_KEY` | For prices | Closing prices, dividends and splits |
| `ADMIN_EMAIL` | No | The one account whose portfolio is filled from broker emails |
| `GMAIL_APP_PASSWORD` | No | Lets the website read those emails |
| `DATABASE_URL` | Prices in Supabase | Address of the database, from Connect > Session pooler |
| `SUPABASE_SERVICE_KEY` | Paid price plan | Saving the full price history |

### Daily prices from GitHub

GitHub can collect prices every day and save them in Supabase, also when your computer is off. It is free and shares the 20 daily requests with the website.

1. Put `DATABASE_URL` in `.env` and run `jobs/model/.venv/Scripts/python tools/update-prices.py` once. This copies the saved prices to Supabase.
2. On GitHub, open Settings > Secrets and variables > Actions and add `EODHD_API_KEY` and `DATABASE_URL`.
3. Open Actions > Daily prices > Run workflow. After that it runs by itself.

## Put it online

The website can run for free on [Vercel](https://vercel.com). GitHub builds the share pages after each price update and Supabase keeps them, so your computer can be off.

1. Set up the [daily prices](#daily-prices-from-github) first.
2. On Vercel, import this repository and set **Root Directory** to `web`.
3. Add `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `ADMIN_EMAIL` and `GMAIL_APP_PASSWORD`. Never add `DATABASE_URL` or `SUPABASE_SERVICE_KEY` there: the website does not need them.
4. In Supabase, open Authentication > URL Configuration and set **Site URL** to the new address, so the links in emails open the right website.

Invite only yourself until EODHD and PSX allow you to show their prices to other people.

## Tests

For the website, in the `web` folder:

```bash
npm test
```

For the model, in the `jobs/model` folder:

```bash
uv run pytest
```

| Kind | Tests | What they check |
| --- | --- | --- |
| Unit | 259 | Ranks, plans, dividends, prices and data checks |
| System | 9 | The whole program, from download to finished list. Needs `TEST_DATABASE_URL` too |
| Integration | 57 | Database rules in a real PostgreSQL. Set `TEST_DATABASE_URL` to run them |
| Website | 87 | Sign-in, attacks, portfolios, headlines and the buying plan |

## Folders

```
web                 website
  app               pages and server routes
  lib               sign-in, security, headlines, prices, broker files
  tests             website and security tests
jobs/model          Python program: prices, ranks, plans, past-data tests
design              share pages, buying plan, logo
supabase            database tables and access rules
tools               build the pages, pictures and documents
docs                SRS, SDD, design rules and security notes
.github/workflows   checks on every push, and the daily job
assets/readme       pictures used on this page
```

