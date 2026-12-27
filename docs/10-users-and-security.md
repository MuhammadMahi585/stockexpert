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
3. **Links in the emails.** Authentication > Emails > Templates:
   - Confirm signup: `{{ .SiteURL }}/confirm?token_hash={{ .TokenHash }}&type=email`
   - Reset password: `{{ .SiteURL }}/confirm?token_hash={{ .TokenHash }}&type=recovery`
4. **Website address.** Authentication > URL Configuration > Site URL: `http://localhost:3000` now, and the real address after going online.
5. **Passwords.** Authentication > Sign In / Providers > Email: at least 10 characters, and link lifetime 3600 seconds or less.

## Run it on this computer

`cd web`, `npm install` once, then `npm run dev`, and open http://localhost:3000.

## Security test of 27 December 2026

`npm test` in `web` builds the finished website and attacks it: 37 tests. A pretend Supabase is used, so no real account or email is involved. `test_users.py` attacks the database rules: 20 tests. The real Supabase project was also probed from outside with its public key.

| Attack | Result |
|---|---|
| Open pages, tables or price files without signing in | Refused |
| Sign up with an address that is not invited | Refused by the database |
| Read or change another person's data | Refused |
| Forged, changed or copied sign-in cookies | Refused; a copied cookie dies when the owner signs out |
| Script or database code typed into forms and links | Shown as text or refused |
| Forms sent from another website, very large requests | Refused |
| Sending people to another website after sign-in | Not possible |
| Opening `.env` or finding secrets in files sent to browsers | Not possible |
| Finding out who has an account, through the website | Not possible |

Found and fixed: a stranger could sign up with an invited address and a password of their own choice before the real person did. The password is now chosen only after the email link is opened.

Known and small: someone who calls Supabase directly can guess whether an address is invited. They still cannot get in without that person's email.

Not covered: this was not an independent professional test, the website is not online yet, and Supabase's own limits on repeated password guesses were not tested. Repeat the tests on the real address after going online.
