"""Builds docs/StockExpert-SRS.pdf. Run from the project folder."""

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter

ROOT = Path.cwd()
OUT = ROOT / "docs" / "StockExpert-SRS.pdf"
SRC = ROOT / "docs" / "srs-source.html"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

heads: list[tuple[str, str]] = []


def h1(n, t):
    heads.append((n, t))
    return f'<h1 id="s{n}"><span>{n}</span>{t}</h1>'


def h2(n, t):
    return f"<h2><span>{n}</span>{t}</h2>"


def table(cols, rows, widths=None, cls=""):
    w = "".join(f'<col style="width:{x}%">' for x in widths) if widths else ""
    head = "".join(f"<th>{c}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><colgroup>{w}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


states: dict[str, str] = {}


def reqs(prefix, rows):
    """Rows of text, priority, check and, when it is not simply built, the state."""
    out = []
    for i, (text, pri, check, *state) in enumerate(rows, 1):
        rid = f"{prefix}-{i:02d}"
        states[rid] = state[0] if state else "Built"
        out.append((f"<b>{rid}</b>", text, pri, check, states[rid]))
    return table(
        ["ID", "Requirement", "Priority", "How it is checked", "State"],
        out,
        [13, 44, 10, 21, 12],
        "req",
    )


def fig(name, cap):
    return f'<figure><img src="../assets/readme/{name}.jpg" alt="{html.escape(cap)}"><figcaption>{cap}</figcaption></figure>'


M, S, C = "Must", "Should", "Could"
OFF, PARTLY, NOT = "Built, off", "Partly", "Not yet"

CONTEXT = """<svg viewBox="0 0 680 300" role="img" aria-label="System overview">
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 10 5 0 10z" fill="#0C5A45"/></marker></defs>
<g fill="none" stroke="#0C5A45" stroke-width="1.6" marker-end="url(#a)"><path d="M150 48H238"/><path d="M430 48H518"/><path d="M150 138L238 82"/><path d="M530 138L432 82"/><path d="M340 200V90"/><path d="M150 232H238"/></g>
<g fill="#EEF4F1" stroke="#9DBFB1"><rect x="10" y="108" width="140" height="60" rx="10"/><rect x="10" y="202" width="140" height="60" rx="10"/><rect x="530" y="108" width="140" height="60" rx="10"/><rect x="520" y="18" width="150" height="60" rx="10"/></g>
<g fill="#0C5A45"><rect x="10" y="18" width="140" height="60" rx="10"/><rect x="240" y="8" width="190" height="80" rx="10"/><rect x="240" y="202" width="190" height="60" rx="10"/></g>
<g font-size="13" text-anchor="middle" fill="#10261E"><text x="80" y="134">News sites</text><text x="80" y="152">hourly headlines</text><text x="80" y="228">EODHD</text><text x="80" y="246">closing prices</text><text x="600" y="134">Gmail</text><text x="600" y="152">admin’s broker files</text><text x="595" y="44">Supabase</text><text x="595" y="62">sign-in, own data</text></g>
<g font-size="13" text-anchor="middle" fill="#fff"><text x="80" y="44">Invited person</text><text x="80" y="62">web browser</text><text x="335" y="43">Next.js website</text><text x="335" y="62">sign-in, pages, server</text><text x="335" y="228">Python program</text><text x="335" y="246">prices, checks, ranks</text></g>
<text x="340" y="290" font-size="12" text-anchor="middle" fill="#4B6259">The browser contacts only the website, never EODHD, Gmail or the database.</text></svg>"""

MISSING = [
    (
        "FR-DATA-01, 02, 05<br>FR-RANK-05, FR-SYS-02",
        "The full daily job needs a paid price plan and keys. The free update is used instead",
    ),
    (
        "FR-DAY-01",
        "Shows whether buying is allowed, but not the date or how many shares to sell and keep",
    ),
    ("FR-DAY-04", "Shows the date of the prices, but does not hide the lists when prices are late"),
    ("FR-SHORT-06", "The sell rule works, but the portfolio page does not name a replacement"),
    (
        "FR-LONG-03, FR-PORT-06",
        "The tested plan uses the top-30 rule. The portfolio page does not yet, because the 12-month list is an early look",
    ),
    ("FR-PORT-02, NFR-08", "Pictures are shown but not read. Shares are typed in"),
    ("FR-NEWS-03<br>FR-PROOF-03", "Needs several years of prices"),
    ("FR-NEWS-05", "Filter by place works. Good or bad labels are not built"),
    ("FR-NEWS-08", "The monthly chart by sector works, without a table"),
    ("FR-LIST-08", "Earlier ranks are saved only by the daily job"),
    (
        "FR-PROOF-02",
        "Average share and random lists are shown. Momentum is only in the test program, and KSE-100 is not included",
    ),
    ("FR-PROOF-06", "Needs enough history to compare models fairly"),
    ("NFR-02, 12", "The checks are written and start with the first push to GitHub"),
    ("NFR-07", "The website is ready for Vercel, but not published yet"),
    ("NFR-09", "The user test has not been done yet"),
    ("NFR-10", "Keyboard use and labels are built. Contrast is not fully measured"),
    (
        "NFR-11",
        "Checked at 320, 375 and 768 pixels in one browser family. Firefox and Safari are not tested",
    ),
]

body = "".join(
    [
        h1("1", "Introduction"),
        h2("1.1", "Purpose"),
        "<p>This document states what StockExpert must do, how each requirement is checked, and whether it is built. Version 2 was updated after development, so it matches the finished application. How the software works inside is described in the Software Design Document (SDD).</p>",
        h2("1.2", "Product scope"),
        "<p>StockExpert is a private website for a small group of invited people. It studies closing prices from the Pakistan Stock Exchange (PSX), ranks shares, and turns the ranking into two clear plans: a short-term plan of up to 1 month and a long-term plan of 2 to 3 years. It lists shares for dividends, reviews each person’s own shares, suggests how to spend a 3-month budget, shows a market signal and lists hourly headlines.</p>",
        "<p>The results support each person’s own decisions. They do not promise a profit, are not advice from a licensed adviser, and the application never places a trade.</p>",
        h2("1.3", "Not included"),
        "<ul><li>Public pages, or accounts for people who are not invited</li><li>Placing orders, or signing in to a broker account</li><li>Prices during the trading day</li><li>Company profit, debt or value in the ranking</li><li>Headlines that change a ranking, a signal or a sell answer</li><li>Paid artificial intelligence services</li></ul>",
        h2("1.4", "Status of the rules"),
        "<p>All rules in this document are approved. Their numbers are starting assumptions. They have been tried on about one year of real prices, which is too short to prove them. No list may be called Passed yet.</p>",
        h2("1.5", "What changed in version 2"),
        table(
            ["Version 1", "Version 2", "Reason"],
            [
                (
                    "One owner",
                    "Several invited people with separate data",
                    "More people will use it",
                ),
                (
                    "A separate Express API",
                    "The website’s own server",
                    "One program is simpler to run and protect",
                ),
                (
                    "A paid price plan of about USD 20 a month",
                    "The free plan, at most 20 requests a day",
                    "No monthly cost",
                ),
                (
                    "Portfolio from a picture",
                    "Typed shares, and broker emails for the admin",
                    "Exact numbers. Picture reading is not built",
                ),
                ("No buying plan for a budget", "A 3-month buying plan", "New request"),
                ("No company search", "A Companies page", "New request"),
            ],
            [30, 38, 32],
        ),
        h2("1.6", "Terms"),
        table(
            ["Term", "Meaning"],
            [
                ("PSX", "Pakistan Stock Exchange"),
                ("Trading day", "A day on which more than half of the active shares have a price"),
                (
                    "Eligible share",
                    "A share that passes the trading and history rules in section 3.2",
                ),
                (
                    "Score",
                    "The percentage of eligible shares ranked below this one. It is not a chance of profit",
                ),
                ("Stop loss", "The price at which the plan says to sell, to limit a loss"),
                (
                    "Safety exit",
                    "A stop that rises with the share’s highest price. Used in the long-term plan",
                ),
                (
                    "Price limit",
                    "The largest move PSX allows in one day. At the limit there may be no buyer or seller",
                ),
                (
                    "Common day",
                    "The newest day for which the prices of all shares that trade enough were asked. Ranks use it",
                ),
                (
                    "Final exam",
                    "The latest 12 months of data, kept apart and used for testing only once",
                ),
                ("KMI All Share", "The PSX list of Shariah-compliant shares"),
                ("RLS", "Row-level security: database rules that decide who can read each row"),
                (
                    "Must / Should / Could",
                    "Needed for release / important but the release can go without it / useful if time allows",
                ),
            ],
            [26, 74],
        ),
        h1("2", "Overall description"),
        h2("2.1", "System overview"),
        f'<figure class="svg">{CONTEXT}<figcaption>Figure 1. System overview</figcaption></figure>',
        h2("2.2", "Users"),
        table(
            ["User", "What this person can do"],
            [
                ("Visitor", "Sign in, or ask for an account. Sees no prices or shares"),
                (
                    "Invited person",
                    "Uses every page, and keeps a portfolio and budget that other users cannot see",
                ),
                (
                    "Admin",
                    "The same, and the portfolio is filled from the admin’s own broker emails",
                ),
            ],
            [24, 76],
        ),
        "<p>Users invest personal money, are not expected to know statistics, and use a computer or a phone. Pages must therefore use plain words and state the action first.</p>",
        h2("2.3", "Pages"),
        table(
            ["Page", "Question it answers"],
            [
                ("Today", "May I buy now, and how is my money split?"),
                (
                    "Short term",
                    "What do I buy, at what price, where is the stop loss, and when do I sell?",
                ),
                (
                    "Long term",
                    "Which shares do I hold for 2 to 3 years, and when do I buy each part?",
                ),
                ("Dividends", "Which shares pay the most reliable income?"),
                (
                    "My portfolio",
                    "What is it worth, what should I sell, and what should I buy next?",
                ),
                ("News and market", "Is the market healthy, and what is in the news?"),
                ("Companies", "What should I know about one company before I decide?"),
                ("All shares", "How does every eligible share rank, with filters?"),
                ("Track record", "How did past lists perform, including losses?"),
                ("Model", "Has the method passed its tests?"),
                ("System", "When were prices updated, and was there a problem?"),
                (
                    "Account pages",
                    "Sign in, create an account, choose a new password, my name, sign out",
                ),
            ],
            [24, 76],
        ),
        h2("2.4", "Constraints"),
        "<ul><li>Price data comes from EODHD. Its personal terms do not allow showing the data to other people without permission.</li><li>PSX and Yahoo pages are not scraped.</li><li>Keys, personal data and downloaded prices are never committed to GitHub.</li><li>Automated tests and pictures use made-up data only.</li><li>Free prices are updated by GitHub once its secrets are set, or while the website is running.</li><li>Technology: Next.js, Supabase and Python.</li></ul>",
        h2("2.5", "Assumptions and dependencies"),
        table(
            ["Assumption", "If it is wrong"],
            [
                (
                    "EODHD’s closing prices for PSX are accurate",
                    "Compare with PSX and choose another source",
                ),
                ("The free plan stays at 20 requests a day", "Update fewer shares, or pay"),
                (
                    "News sites keep their public feeds",
                    "The page names the missing site and shows older headlines",
                ),
                (
                    "The broker keeps the same PDF layout",
                    "The saved shares stay, and the page says so",
                ),
                (
                    "PSX publishes its Shariah list twice a year",
                    "The page shows the date of the list used",
                ),
                ("The PSX price limit is 10% or PKR 1, whichever is larger", "Change the setting"),
            ],
            [54, 46],
        ),
        h1("3", "Functional requirements"),
        "<p><b>State:</b> Built means it works today. “Built, off” means it is built and tested, but not switched on. Partly and Not yet are explained in section 7.3.</p>",
        h2("3.1", "Accounts and sign-in"),
        reqs(
            "FR-SIGN",
            [
                (
                    "An invited person signs in with an email and password.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Only an invited email address can get an account. The database itself refuses every other address.",
                    "Must",
                    "Sign up with another address, also without the website",
                ),
                (
                    "A person can choose a new password through a link sent by email. The page never says whether an address has an account.",
                    "Must",
                    "Test with a known and an unknown address",
                ),
                (
                    "Every page except the account pages, and every data address, refuses visitors.",
                    "Must",
                    "Automated test with no user and with forged cookies",
                ),
                (
                    "A person can reach sign out from every page. Signing out also ends a copied session.",
                    "Must",
                    "Automated test",
                ),
                (
                    "A password is chosen only after opening an email link, within 15 minutes. All devices are then signed out.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Each person can read and change only their own name, portfolio and budget.",
                    "Must",
                    "Tests with two people in a real database",
                ),
            ],
        ),
        h2("3.2", "Data collection and checks"),
        reqs(
            "FR-DATA",
            [
                (
                    "Daily job: download the last 430 days of prices for every share each trading day at 21:00 Pakistan time, and try again the next morning.",
                    "Must",
                    "Job test with a fake data source",
                    OFF,
                ),
                (
                    "Download the full price history once a week and keep it as a private compressed file.",
                    "Must",
                    "Job test",
                    OFF,
                ),
                (
                    "Check for missing days, duplicates, zero or negative prices, a high below a low, moves larger than the price limit, and sudden falls in the number of shares.",
                    "Must",
                    "One test for each fault",
                ),
                (
                    "Treat an error message returned in place of prices as a failed download.",
                    "Must",
                    "Automated test",
                ),
                (
                    "The daily job creates no new picks if serious checks fail, if more than 5% of downloads fail, or if data is more than one trading day late.",
                    "Must",
                    "Tests at 4% and 6% failures",
                    OFF,
                ),
                (
                    "On a market holiday, finish normally and create no picks.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Accept a share only if it is an ordinary share, has a median traded value of at least PKR 10 million a day over 60 days, traded on at least 95% of those days, and has 130 days (1 month) or 252 days (12 months) of history.",
                    "Must",
                    "Tests on each side of every limit",
                ),
                (
                    "Running the job twice for the same day must not create duplicates.",
                    "Must",
                    "Run twice and compare",
                ),
                (
                    "Free update: while the website runs, collect new closing prices after 19:00 on trading days with at most 20 requests a day.",
                    "Must",
                    "Tests with a pretend clock and data source",
                ),
                (
                    "Free update: ask for shares that people own or plan to buy first, then the others, oldest first.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Compare shares only on the common day, and show the date of every price.",
                    "Must",
                    "Automated test and reading check",
                ),
                (
                    "Free update from GitHub: collect prices every day and save them in the database, also when the website’s computer is off. Share the 20 requests with the website, and never name a share in a log.",
                    M,
                    "Tests with two places and a real database",
                ),
            ],
        ),
        h2("3.3", "Ranking"),
        reqs(
            "FR-RANK",
            [
                (
                    "Rank all eligible shares from 0 to 100 for 1 month and for 12 months, using the weights in Appendix A. With less than 252 days of prices, the 12-month list is only an early look.",
                    "Must",
                    "Hand-calculated examples",
                ),
                (
                    "A score for a date must not change when later prices are added.",
                    "Must",
                    "Automated test on both lists",
                ),
                (
                    "Show Low, Medium or High risk by thirds of 60-day price movement. A share at its price limit in the last 5 days is High.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Give the main reasons for each rank in plain words, and one thing to watch out for.",
                    "Must",
                    "Automated test and reading check",
                ),
                (
                    "Save each list and its picks together, or not at all.",
                    "Must",
                    "Stop the job halfway and run it again",
                    OFF,
                ),
                (
                    "Saved picks can never be changed or deleted.",
                    "Must",
                    "Try to update, delete and empty the table",
                ),
            ],
        ),
        h2("3.4", "Today"),
        reqs(
            "FR-DAY",
            [
                (
                    "State whether new buying is allowed on the next trading day, and the number of shares to buy, sell and keep.",
                    "Must",
                    "Browser test",
                    PARTLY,
                ),
                (
                    "Let a person enter an amount of money and split it between the two plans from 0% to 100%.",
                    "Must",
                    "Browser test at 0, 50 and 100%",
                ),
                (
                    "Show the market signal and whether the method is proven.",
                    "Must",
                    "Browser test",
                ),
                (
                    "When prices are late, show a clear warning and no buying plan.",
                    "Must",
                    "Browser test with late data",
                    PARTLY,
                ),
            ],
        ),
        fig("home", "Figure 2. Today. All companies and numbers in the figures are made up."),
        h2("3.5", "Short-term plan"),
        reqs(
            "FR-SHORT",
            [
                ("Show up to 10 shares from the 1-month ranking.", "Must", "Automated test"),
                (
                    "For each share show when to buy, the highest price to pay, the stop loss, when to sell, the number of shares and the reasons.",
                    "Must",
                    "Browser test",
                ),
                (
                    "Buy at the next trading day’s opening price. Skip the share if it opens more than 2% above the last close.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Set the stop loss 4% to 12% below the buying price, wider for shares that move more.",
                    "Must",
                    "Automated test at both ends",
                ),
                (
                    "Put at most 10% of the plan in one share, and size it so that reaching the stop costs about 1% of the plan.",
                    "Must",
                    "Check the sums",
                ),
                (
                    "Sell at the stop loss or after 20 trading days, whichever comes first, then name the best share not owned as its replacement.",
                    "Must",
                    "Automated test",
                    PARTLY,
                ),
                (
                    "Show the possible loss in rupees if the stop loss is reached.",
                    "Should",
                    "Check the sums",
                ),
                (
                    "State that a stop loss does not guarantee the selling price.",
                    "Must",
                    "Reading check",
                ),
            ],
        ),
        fig("short-term", "Figure 3. Short-term plan"),
        h2("3.6", "Long-term plan"),
        reqs(
            "FR-LONG",
            [
                (
                    "Show 10 shares from the 12-month ranking with 10% each and at most 2 from one sector.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Divide buying into three equal parts, about 4 weeks apart, and show when each part is due and its amount.",
                    "Must",
                    "Check the sums",
                ),
                (
                    "Review every 3 months. Sell a share that is no longer in the top 30 and name its replacement.",
                    "Must",
                    "Automated test",
                    PARTLY,
                ),
                (
                    "Sell a share that falls 25% below its highest price since buying.",
                    "Must",
                    "Automated test",
                ),
                ("Sell after 756 trading days (3 years) at most.", "Must", "Automated test"),
                (
                    "Never show a status better than “Limited evidence”, and say that company profit, debt and value are not considered.",
                    "Must",
                    "Automated test and reading check",
                ),
            ],
        ),
        fig("long-term", "Figure 4. Long-term plan"),
        h2("3.7", "My portfolio"),
        reqs(
            "FR-PORT",
            [
                (
                    "Accept a picture of a portfolio from a file, a phone or by dropping it on the page, and show it beside the numbers.",
                    "Must",
                    "Browser test on computer and phone",
                ),
                (
                    "Read the picture inside the browser, free of charge, and never upload it.",
                    "Must",
                    "Check network traffic during reading",
                    NOT,
                ),
                (
                    "Let a person type and correct every number: shares owned, average price, highest price, days held and plan.",
                    "Must",
                    "Browser test",
                ),
                (
                    "After a share is saved, count the trading days and follow the highest price automatically.",
                    "Must",
                    "Automated test",
                ),
                (
                    "For each share answer Keep, Sell all or Sell part, with the number of shares, the reason and the profit or loss in rupees.",
                    "Must",
                    "Browser test of each rule",
                ),
                (
                    "Use the rules in this order: stop loss, time limit, long-term rank, then too much money in one share. The last rule applies only with 8 or more shares.",
                    "Must",
                    "Browser test",
                    PARTLY,
                ),
                (
                    "Save the shares in the person’s own account. The person can delete them.",
                    "Must",
                    "Access tests with two people",
                ),
                (
                    "Say clearly when a share cannot be matched, has no price or is not ranked.",
                    "Must",
                    "Browser test",
                ),
                (
                    "Show the total value, profit or loss, change on the last trading day, best and weakest share, yearly dividends, and the largest company and sector.",
                    "Must",
                    "Hand-calculated examples",
                ),
                (
                    "Fill the admin’s portfolio from the admin’s own broker emails. The mailbox is opened for reading only, and no other account can start this.",
                    "Should",
                    "Automated test with made-up files",
                ),
                (
                    "Refuse a broker file that does not match its own total, and keep the saved shares.",
                    "Must",
                    "Tests with changed files",
                ),
            ],
        ),
        fig("portfolio", "Figure 5. My portfolio"),
        h2("3.8", "News and market"),
        reqs(
            "FR-NEWS",
            [
                (
                    "Show one market signal for the common day: Invest as planned (4 or 5 good checks), Go slowly (2 or 3) or Wait (0 or 1). The five checks are in Appendix B.",
                    "Must",
                    "Tests for every count from 0 to 5",
                ),
                (
                    "Go slowly halves the size of new short-term purchases. Wait allows none. Stop losses always stay active.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Use the signal in the plans only if it improves the past-data test after costs.",
                    "Must",
                    "Test report",
                    NOT,
                ),
                (
                    "Refresh Pakistan and world headlines every hour while a page is open. Show the headline, source, time and link, not the full article.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Label each headline good, bad or no clear effect with a small free language model, and allow filtering by place and tone.",
                    "Should",
                    "Check a labelled sample by hand",
                    PARTLY,
                ),
                (
                    "Headlines must never change the signal, a ranking or a sell answer.",
                    "Must",
                    "Reading check of the rules",
                ),
                (
                    "Show when headlines were collected, and name a news site that did not answer.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Show the whole market’s yearly pattern and monthly change by sector, with the main numbers also in a table.",
                    "Should",
                    "Compare with calculated values",
                    PARTLY,
                ),
            ],
        ),
        fig("news", "Figure 6. News and market"),
        h2("3.9", "All shares and Companies"),
        reqs(
            "FR-LIST",
            [
                (
                    "Filter all shares by name, sector, risk, price, signal strength and Shariah status, and choose the sort order.",
                    "Must",
                    "Browser test of each filter",
                ),
                (
                    "Filters must never change ranks or scores. Shariah is a filter only and has no separate tested list.",
                    "Must",
                    "Browser test",
                ),
                (
                    "Show Shariah status as compliant, not compliant or not known, with the date of the PSX list used. Never guess.",
                    "Must",
                    "Compare with the official list",
                ),
                (
                    "Search the companies by name, symbol or sector, and open one to see its price chart, risk, dividends, past performance, ranks and Shariah details.",
                    "Must",
                    "Browser test",
                ),
                (
                    "Show a likely range for the next month, never one exact future price, and say that it is not a direction.",
                    "Should",
                    "Reading check",
                ),
                (
                    "Before a decision, list what is good, what needs care and what is not known about the company.",
                    "Must",
                    "Browser test",
                ),
                (
                    "Calculate P/E from the yearly profit a person types, for up to three years. Never invent a profit figure.",
                    "Should",
                    "Hand-calculated examples",
                ),
                ("Show the earlier ranks of a company.", "Should", "Browser test", NOT),
            ],
        ),
        h2("3.10", "Track record and Model"),
        reqs(
            "FR-PROOF",
            [
                (
                    "Show past lists with each buying price, selling price and result after costs, including losses. Say whether a list was followed live or replayed later.",
                    "Must",
                    "Compare with calculated results",
                ),
                (
                    "Compare results with the average eligible share, simple 3-month momentum and random picks, and with KSE-100 if available.",
                    "Must",
                    "Automated test",
                    PARTLY,
                ),
                (
                    "Test each plan on past data with and without stop losses and the market signal. Keep a rule only if it helps.",
                    "Must",
                    "Test report",
                    NOT,
                ),
                (
                    "Show the method as Passed only when all tests in Appendix C are met.",
                    "Must",
                    "One test for each rule",
                ),
                (
                    "Never adjust a method to improve its displayed record. Every change becomes a new version.",
                    "Must",
                    "Version records",
                ),
                (
                    "Challenge the current method with learning models. Replace it only if a model wins the same test and the change is approved.",
                    "Could",
                    "Test report",
                    NOT,
                ),
            ],
        ),
        h2("3.11", "System"),
        reqs(
            "FR-SYS",
            [
                (
                    "Show when prices were last checked, the requests used, any problem, the date of the ranks and why shares are left out.",
                    "Must",
                    "Automated test and browser test",
                ),
                (
                    "Send an alert through GitHub when a daily job fails.",
                    "Must",
                    "Make a job fail on purpose",
                    OFF,
                ),
                (
                    "Tell a person who has a page open when newer prices are ready.",
                    "Should",
                    "Browser test",
                ),
            ],
        ),
        h2("3.12", "Dividends"),
        reqs(
            "FR-DIV",
            [
                (
                    "List the ten best shares for long-term dividends, using what each share paid in the last 12 months, how regularly it paid, and its price against its 200-day average.",
                    M,
                    "Tests with worked examples",
                ),
                (
                    "Leave a share that paid only once out of the ranking and show it separately with a warning.",
                    M,
                    "Automated test",
                ),
                (
                    "For an amount of money, show the income in a year if the payments repeat and if they halve, before tax.",
                    M,
                    "Change the amount in the browser",
                ),
                ("Warn when more than two of the ten shares are banks.", S, "Browser test"),
                (
                    "Show the label Not tested yet until the rule has been tested on years of past dividends.",
                    M,
                    "Inspection",
                ),
            ],
        ),
        h2("3.13", "3-month buying plan"),
        reqs(
            "FR-PLAN",
            [
                (
                    "Let a person type a budget for 3 months and choose Shariah compliant shares only. Save both in the person’s own account.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Choose at most 5 shares and at most 2 from one sector, by trend, dividends and calmness. Leave out high risk, falling and rarely traded shares.",
                    "Must",
                    "Tests with worked examples",
                ),
                (
                    "Consider what the person already owns: skip a company from 25% and a sector from 35% of the whole portfolio.",
                    "Must",
                    "Automated test",
                ),
                (
                    "Show the whole number of shares to buy in each month. The total with costs never goes above the budget.",
                    "Must",
                    "Tests with many budgets",
                ),
                (
                    "Show the portfolio after 3 months in a bad, a middle and a good case, and how often a replay ended in a loss. Call it a range, not a promise.",
                    "Must",
                    "Tests with worked examples",
                ),
                (
                    "When the market signal says wait, say clearly to keep the money in cash.",
                    "Must",
                    "Browser test",
                ),
                ("Say that the score has not been tested on past years.", "Must", "Reading check"),
            ],
        ),
        fig("buying-plan", "Figure 7. 3-month buying plan"),
        h1("4", "External interfaces"),
        h2("4.1", "User interface"),
        "<ul><li>A side menu on computers and a bottom menu on phones</li><li>Light and dark modes</li><li>The StockExpert logo: a rising S with a gold point</li><li>3D charts that turn by dragging, by button and by keyboard. They give an overview only, and the main numbers are always in text or a table</li></ul>",
        h2("4.2", "Software interfaces"),
        table(
            ["System", "Use", "Rule"],
            [
                (
                    "EODHD",
                    "Closing prices, dividends and splits",
                    "Contacted only by the Python program. The key is never shown or logged",
                ),
                (
                    "News sites",
                    "Hourly headlines",
                    "Public feeds of Dawn, Business Recorder, Express Tribune and BBC. Headline and link only",
                ),
                (
                    "Supabase",
                    "Accounts and personal data",
                    "The database allows each person only their own row",
                ),
                (
                    "Gmail",
                    "The admin’s broker files",
                    "Read only, and only trade confirmations and account statements",
                ),
                ("GitHub Actions", "Tests, scans and the daily job", "Keys are kept as secrets"),
                (
                    "PSX Shariah notice",
                    "Shariah status",
                    "The official list is opened by hand and read by a small program",
                ),
            ],
            [23, 30, 47],
        ),
        h1("5", "Data requirements"),
        "<p>The first twelve tables belong to the full daily job. The free update uses securities, daily_prices, price_events and price_updates; the others stay empty until the full job is switched on. The last two hold accounts and personal data.</p>",
        table(
            ["Table", "Contents"],
            [
                ("securities", "Symbol, name, type, sector, active or removed"),
                ("daily_prices", "One row for each share and day; the latest 5 years"),
                ("model_versions", "Settings, status and approval date"),
                ("ranking_runs", "Date, period, version and data date"),
                ("rankings", "Score, rank, risk and reasons for every eligible share"),
                ("picks", "Chosen shares. Cannot be changed or deleted"),
                ("pick_results", "Buying price, current and final return, comparison return"),
                ("backtests", "Results for each test period"),
                ("job_runs", "Start, finish, status and problems"),
                ("plan_states", "The latest cash, shares and next orders of each plan"),
                (
                    "plan_actions",
                    "Every order and trade of each plan. Cannot be changed or deleted",
                ),
                ("market_signals", "Date, five check results and signal"),
                ("price_events", "Dividends and splits of each share"),
                ("price_updates", "When each share was last asked, and the requests used today"),
                ("share_page", "The finished share pages and how the last update went"),
                ("mail_files", "What was already read from a person’s broker emails"),
                ("invited_emails", "Addresses that may get an account"),
                ("profiles", "One row for each person: name, shares and budget"),
            ],
            [28, 72],
        ),
        "<p>On a computer, the share pages and a copy of the prices are private files. On a server without files, the pages come from the database. No portfolio picture is ever stored.</p>",
        h1("6", "Quality requirements"),
        "<p>Speed values are targets to be measured on the published website.</p>",
        reqs(
            "NFR",
            [
                (
                    "<b>Security.</b> Deny database access by default. Keys exist only in private settings, never in code, pages or logs.",
                    "Must",
                    "Access tests and secret scan",
                ),
                (
                    "<b>Security.</b> Scan code libraries for known faults on every push.",
                    "Must",
                    "GitHub check",
                    OFF,
                ),
                (
                    "<b>Privacy.</b> Pictures stay on the device. Shares and amounts are saved only in the person’s own row in Supabase, and are sent to nobody else.",
                    "Must",
                    "Check network traffic and access tests",
                ),
                (
                    "<b>Correctness.</b> Include trading costs of 0.5% each way, price limits and removed companies in all past-data tests.",
                    "Must",
                    "Automated tests",
                ),
                (
                    "<b>Reliability.</b> A failed or unfinished update leaves the previous pages and lists unchanged. Two updates never run together.",
                    "Must",
                    "Stop an update halfway",
                ),
                (
                    "<b>Honesty.</b> Every page with a pick shows the data date and whether the method is proven.",
                    "Must",
                    "Browser test",
                ),
                (
                    "<b>Speed.</b> A page is usable within 3 seconds on a normal home connection.",
                    "Should",
                    "Measure on the live site",
                    NOT,
                ),
                (
                    "<b>Speed.</b> Reading a portfolio picture takes no more than 20 seconds on a recent phone.",
                    "Should",
                    "Measure on a phone",
                    NOT,
                ),
                (
                    "<b>Ease of use.</b> Show the action before the explanation, in plain words.",
                    "Must",
                    "User test",
                    PARTLY,
                ),
                (
                    "<b>Accessibility.</b> Work with a keyboard, meet WCAG AA text contrast, and never use colour alone to give meaning.",
                    "Must",
                    "Automated and manual check",
                    PARTLY,
                ),
                (
                    "<b>Devices.</b> Work without sideways page scrolling from 320 pixels wide, in current Chrome, Edge, Firefox and Safari.",
                    "Must",
                    "Browser tests",
                    PARTLY,
                ),
                (
                    "<b>Maintenance.</b> Every push runs formatting, tests and builds before release.",
                    "Must",
                    "GitHub check",
                    OFF,
                ),
                ("<b>Cost.</b> Run on free plans.", "Should", "Review of bills"),
                (
                    "<b>Attacks.</b> Refuse forged sign-ins, scripts typed into forms, requests from other websites and very large requests.",
                    "Must",
                    "Automated attacks on the finished website",
                ),
            ],
        ),
        h1("7", "Acceptance and open points"),
        h2("7.1", "The application is accepted when"),
        "<ul><li>every Must requirement is built and passes its check;</li><li>the past-data test report is written, and it is decided to continue;</li><li>each person sees only their own data on the published website; and</li><li>each person has completed one full day using the application without help.</li></ul>",
        "<p>Until then, the lists are for practice and carry the label Not tested yet or Early look.</p>",
        h2("7.2", "State today"),
        "<p>COUNTS</p>",
        h2("7.3", "What is missing"),
        table(["ID", "What is missing"], MISSING, [26, 74]),
        h2("7.4", "Open points"),
        table(
            ["Point", "Needed before"],
            [
                (
                    "Permission from EODHD and PSX to show prices to several people",
                    "Other people use it",
                ),
                ("Email sending for invited people, and their addresses", "Other people use it"),
                ("Repeat the security tests on the real address", "Publishing"),
                (
                    "One paid month of prices, about USD 20, for the full history",
                    "Testing the rules on past years",
                ),
                ("Confirm the PSX price-limit rules", "Testing the rules on past years"),
            ],
            [64, 36],
        ),
        h1("8", "Appendices"),
        h2("A", "Ranking weights"),
        table(
            ["1-month signal", "Weight", "12-month signal", "Weight"],
            [
                (
                    "3-month return, without the last 5 days",
                    "30%",
                    "12-month return, without the last month",
                    "40%",
                ),
                (
                    "Strength against the average share, 1 month",
                    "20%",
                    "Price against its 200-day average",
                    "20%",
                ),
                ("Closeness to the yearly high", "20%", "Steady price over 12 months", "20%"),
                (
                    "Volume over 20 days against 60 days",
                    "15%",
                    "Smaller worst fall over 12 months",
                    "20%",
                ),
                ("Steady price over 60 days", "15%", "", ""),
            ],
            [38, 12, 38, 12],
        ),
        h2("B", "Market checks"),
        "<ol><li>The average share is above its own 200-day average.</li><li>At least half of all shares are above their 200-day averages.</li><li>The average share rose over the last month.</li><li>Daily price swings are no more than 10% above normal.</li><li>More shares are near a yearly high than a yearly low.</li></ol>",
        h2("C", "Tests for “Passed” (1-month list)"),
        "<ol><li>It beats the average eligible share after costs over the full test.</li><li>It does so in at least 60% of the test years.</li><li>It beats random picks in at least 95 of 100 trials.</li><li>It still beats the average share if costs double.</li><li>It also beats the average share in the final exam.</li></ol>",
        "<p>The 12-month ranking and the 2 to 3 year plan can never show better than “Limited evidence”.</p>",
    ]
)

listed = set()
for names, _ in MISSING:
    for part in re.split(r"<br>|, ", names):
        kind = part.rsplit("-", 1)[0] if "-" in part else kind
        listed.add(f"{kind}-{part.rsplit('-', 1)[-1]}")
assert listed == {i for i, state in states.items() if state != "Built"}
n = {k: list(states.values()).count(k) for k in ("Built", OFF, PARTLY, NOT)}
body = body.replace(
    "COUNTS",
    f"This document has {len(states)} requirements: {n['Built']} are built, {n[OFF]} are built but not switched on, "
    f"{n[PARTLY]} are partly built and {n[NOT]} are not built yet.",
)

CSS = """
@page{size:A4;margin:20mm 18mm 20mm;@bottom-left{content:"StockExpert SRS, version 2.0";font:9pt 'Segoe UI',sans-serif;color:#4B6259}@bottom-right{content:counter(page);font:9pt 'Segoe UI',sans-serif;color:#4B6259}}
@page:first{margin:0;@bottom-left{content:none}@bottom-right{content:none}}
*{box-sizing:border-box}body{font:10.5pt/1.5 'Segoe UI',sans-serif;color:#10261E;margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.cover{height:297mm;padding:34mm 24mm;background:linear-gradient(150deg,#063428,#0C5A45 70%,#127055);color:#F1FAF6;display:flex;flex-direction:column;break-after:page}
.cover svg{width:23mm;height:23mm}.cover .t{font-size:42pt;line-height:1.08;font-weight:700;letter-spacing:-.02em;margin:46mm 0 8mm}.cover p{font-size:14pt;margin:0;color:#D3EADF}.cover .meta{margin-top:auto;font-size:11pt;line-height:1.8}
.toc{break-after:page}.toc h1{border:0;break-before:auto}.toc a{display:flex;gap:4mm;padding:3mm 0;border-bottom:1px solid #D5E2DC;color:inherit;text-decoration:none;font-size:12pt}.toc a b{width:8mm}.toc a i{margin-left:auto;font-style:normal}
h1{font-size:21pt;line-height:1.2;margin:0 0 6mm;break-before:page;letter-spacing:-.01em}h1 span,h2 span{color:#0C5A45;margin-right:4mm}h2{font-size:13.5pt;margin:8mm 0 3mm;break-after:avoid}h1+h2{margin-top:0}
p{margin:0 0 3mm}ul,ol{margin:0 0 4mm;padding-left:6mm}li{margin:1mm 0}
table{width:100%;border-collapse:collapse;margin:0 0 5mm;font-size:9.5pt;line-height:1.4;table-layout:fixed}thead{display:table-header-group}tr{break-inside:avoid}th{text-align:left;background:#E4EEE9;padding:2mm 2.5mm;font-weight:600}td{padding:2mm 2.5mm;border-bottom:1px solid #D5E2DC;vertical-align:top;overflow-wrap:break-word}.req td:first-child{white-space:nowrap;font-size:8.6pt;padding-right:0}
figure{margin:5mm 0;break-inside:avoid}figure img{width:100%;border:1px solid #D5E2DC;border-radius:3mm}figure.svg svg{width:100%}figcaption{font-size:9pt;color:#4B6259;margin-top:1.5mm}
"""


def build(pages):
    logo = (ROOT / "design" / "logo.svg").read_text(encoding="utf8")
    toc = "".join(f'<a href="#s{n}"><b>{n}</b>{t}<i>{pages.get(n, "")}</i></a>' for n, t in heads)
    SRC.write_text(
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>StockExpert: Software Requirements Specification</title><style>{CSS}</style></head><body>'
        f'<section class="cover">{logo}<div class="t">Software<br>Requirements<br>Specification</div><p>StockExpert: a private share ranking and planning tool for the Pakistan Stock Exchange</p>'
        '<div class="meta">Version 2.0<br>28 December 2026<br>Matches the finished application</div></section>'
        f'<section class="toc"><h1>Contents</h1>{toc}</section>{body}</body></html>',
        encoding="utf8",
        newline="\n",
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        raw = Path(tmp) / "raw.pdf"
        subprocess.run(
            [
                EDGE,
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={tmp}/p",
                "--no-pdf-header-footer",
                "--generate-pdf-document-outline",
                f"--print-to-pdf={raw}",
                SRC.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=90,
        )
        w = PdfWriter(clone_from=PdfReader(str(raw)))
    w.metadata = None
    w.add_metadata(
        {
            "/Title": "StockExpert: Software Requirements Specification",
            "/Producer": "",
            "/Creator": "",
        }
    )
    w.write(OUT)


build({})
doc = pdfium.PdfDocument(str(OUT))
found = {}
for i in range(2, len(doc)):
    lines = doc[i].get_textpage().get_text_range()
    first = re.sub(r"\s+", "", lines)
    for n, t in heads:
        if n not in found and re.sub(r"\s+", "", n + t) in first[:120]:
            found[n] = i + 1
assert len(found) == len(heads), found
doc.close()
build(found)
doc = pdfium.PdfDocument(str(OUT))
shots = Path(sys.argv[1])
shots.mkdir(exist_ok=True)
from PIL import Image

ims = [doc[i].render(scale=1.15).to_pil() for i in range(len(doc))]
w, h = ims[0].size
for s in range(0, len(ims), 8):
    part = ims[s : s + 8]
    sheet = Image.new("RGB", (w * 4, h * 2), "white")
    for k, im in enumerate(part):
        sheet.paste(im, ((k % 4) * w, (k // 4) * h))
    sheet.save(shots / f"sheet{s // 8}.png")
text = " ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
print("pages", len(ims), "requirements", len(states), found)
print(PdfReader(str(OUT)).metadata)
