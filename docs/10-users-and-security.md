# Users and security

## How accounts work

- Accounts, passwords and emails are handled by Supabase. The website never stores a password.
- Only addresses in the `invited_emails` table can get an account. The database itself refuses the rest, so calling Supabase directly does not help an attacker.
- A new person types only an email address, opens the link in that email and then chooses a password.
- Each person can read and change only their own data. The database checks this, not only the website.
- A password can be changed only within 15 minutes of opening an email link. All devices are then signed out.

## Settings to make in Supabase, once

1. **Invite your brothers.** SQL Editor, with their real addresses in small letters:
   `insert into invited_emails values ('first@example.com'), ('second@example.com');`
2. **Email sending.** Supabase's own email service sends only to members of your Supabase team. For your brothers, open Authentication > Emails > SMTP Settings and add an email service. A Gmail address with an app password is free.
3. **Links in the emails.** Supabase's normal emails work without changes, but the link must be opened in the same browser that asked for it. To allow any device, change the links in Authentication > Emails > Templates:
   - Confirm signup: `{{ .SiteURL }}/confirm?token_hash={{ .TokenHash }}&type=email`
   - Reset password: `{{ .SiteURL }}/confirm?token_hash={{ .TokenHash }}&type=recovery`
4. **Website address.** Authentication > URL Configuration > Site URL: `http://localhost:3000` now, and the real address after going online.
5. **Passwords.** Authentication > Sign In / Providers > Email: at least 10 characters, and link lifetime 3600 seconds or less.

## Run it on this computer

In the `web` folder: `npm install` and `npm run build` once, then `npm start`, and open http://localhost:3000. After signing in, the share pages open. They are built by `tools/make-preview.py` into `data/preview.html`, which only signed-in people can open. Each person's portfolio is saved in their own row in Supabase.

EODHD's personal terms do not allow showing its data to other people, so ask EODHD before your brothers use the share pages.

## Security test of 27 December 2026

`npm test` in `web` builds the finished website and attacks it: 44 tests. A pretend Supabase is used, so no real account or email is involved. `test_users.py` attacks the database rules: 22 tests. The real Supabase project was also probed from outside with its public key.

| Attack | Result |
|---|---|
| Open pages, tables or price files without signing in | Refused |
| Sign up with an address that is not invited | Refused by the database |
| Read or change another person's data | Refused |
| Forged, changed or copied sign-in cookies | Refused; a copied cookie dies when the owner signs out |
| Script or database code typed into forms and links | Shown as text or refused |
| Forms sent from another website, very large requests | Refused |
| Sending people to another website after sign-in | Not possible |
| Read or change another person's portfolio, or save nonsense in it | Refused |
| Opening `.env` or finding secrets in files sent to browsers | Not possible |
| Finding out who has an account, through the website | Not possible |

Found and fixed: a stranger could sign up with an invited address and a password of their own choice before the real person did. The password is now chosen only after the email link is opened.

Known and small: someone who calls Supabase directly can guess whether an address is invited. They still cannot get in without that person's email.

Not covered: this was not an independent professional test, the website is not online yet, and Supabase's own limits on repeated password guesses were not tested. Repeat the tests on the real address after going online.

## The admin's portfolio from JS Global emails

- One account, the address in `ADMIN_EMAIL`, has its portfolio filled from its own Gmail each time the website opens. Every other account types its own shares. Each person sees only their own shares and advice.
- To turn it on: switch on 2-Step Verification in the Google account, open myaccount.google.com/apppasswords, make a password named StockExpert, put it in `.env` as `GMAIL_APP_PASSWORD`, and start the website again.
- An app password opens the whole mailbox, so treat it like the real password. The website opens the mailbox for reading only and asks only for JS Global trade confirmations and account statements. The password never goes to the browser. Delete it in the Google account to stop this at once.
- Each file must add up to its own printed total. If one file cannot be read, or the mailbox does not answer, the saved list stays as it was and the page says so.
- An account statement corrects the number of shares. Until the next one, shares received without a trade (IPO, bonus or rights shares) are missing.
- A visit stops after 60 seconds, and two open tabs share one visit, so they cannot block each other.
- What was read is kept in `data/js-global`, which git ignores.

## Headlines, Shariah list and the 3-month plan

- **Headlines:** the website asks four news feeds at most once an hour, while somebody has it open. If a site does not answer, its older headlines stay and the page says so.
- **Shariah status:** comes from PSX's own notice (now PSX/N-1483, from 1 December 2026). PSX changes the list about twice a year. Open the new notice by hand and read it with `tools/read-shariah.py`, which saves nothing unless the number of compliant companies matches the notice. Companies without recent accounts show "No opinion from PSX".
- **3-month plan:** `design/plan.js` holds the calculations and `web/tests/plan.test.ts` tests them. The score has not been tested on past years. Each person's budget is saved in their own row, in `buying_plan`.

## Daily prices on the free plan

- While the website runs, it starts `tools/update-prices.py` every half hour. The script asks EODHD only when a closing price is missing, never more than 20 times a day, and then builds the share pages again.
- The order is: shares people own and the shares in their 3-month plans, then the other companies, oldest first. Shares that hardly trade are asked once a month.
- `data/watch.json` lists the shares to update first. It does not say whose they are.
- Ranks and the market signal compare all companies, so they use the newest day that all of them have. This can be one to two weeks behind. Each share shows the date of its own price.
- The System page shows when the last update ran, how many requests were used, and any problem.
