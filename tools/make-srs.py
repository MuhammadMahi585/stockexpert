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


ids: list[str] = []


def reqs(prefix, rows):
    out = []
    for i, (text, pri, check) in enumerate(rows, 1):
        rid = f"{prefix}-{i:02d}"
        ids.append(rid)
        out.append((f"<b>{rid}</b>", text, pri, check))
    return table(
        ["ID", "Requirement", "Priority", "How it is checked"], out, [13, 53, 11, 23], "req"
    )


def fig(name, cap):
    return f'<figure><img src="srs-images/{name}.png" alt="{html.escape(cap)}"><figcaption>{cap}</figcaption></figure>'


M, S, C = "Must", "Should", "Could"

CONTEXT = """<svg viewBox="0 0 680 330" role="img" aria-label="System context">
<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="#0C5A45"/></marker></defs>
<g fill="none" stroke="#0C5A45" stroke-width="1.6" marker-end="url(#a)">
<path d="M150 58H208"/><path d="M150 148H208"/><path d="M365 103H428"/><path d="M504 145V205"/><path d="M428 240H367"/><path d="M210 240H152"/></g>
<g fill="#EEF4F1" stroke="#9DBFB1"><rect x="10" y="28" width="140" height="60" rx="10"/><rect x="10" y="118" width="140" height="60" rx="10"/><rect x="10" y="210" width="140" height="60" rx="10"/></g>
<g fill="#0C5A45"><rect x="210" y="28" width="155" height="150" rx="10"/><rect x="430" y="60" width="150" height="85" rx="10"/><rect x="430" y="207" width="150" height="66" rx="10"/><rect x="210" y="207" width="155" height="66" rx="10"/></g>
<g font-size="13" text-anchor="middle" fill="#10261E"><text x="80" y="54">EODHD</text><text x="80" y="72">daily prices</text><text x="80" y="144">News sources</text><text x="80" y="162">hourly headlines</text><text x="80" y="236">Owner</text><text x="80" y="254">web browser</text></g>
<g font-size="13" text-anchor="middle" fill="#fff"><text x="287" y="84">Python jobs</text><text x="287" y="104">check, rank, plan,</text><text x="287" y="122">test, read headlines</text><text x="505" y="97">Supabase</text><text x="505" y="116">database, sign-in</text><text x="505" y="236">Express API</text><text x="505" y="254">owner only</text><text x="287" y="236">Next.js website</text><text x="287" y="254">screens, picture reader</text></g>
<text x="340" y="312" font-size="12" text-anchor="middle" fill="#4B6259">Arrows show how data moves. The browser never contacts EODHD.</text></svg>"""

body = "".join(
    [
        h1("1", "Introduction"),
        h2("1.1", "Purpose"),
        "<p>This document states what StockExpert must do and how each requirement will be checked. It is the reference for building and testing the application. How the software is built inside will be described in the Software Design Document (SDD), written after development.</p>",
        h2("1.2", "Product scope"),
        "<p>StockExpert is a private website for one owner. It studies daily prices from the Pakistan Stock Exchange (PSX), ranks shares, and turns the ranking into two clear plans: a short-term plan of up to 1 month and a long-term plan of 2 to 3 years. It also reviews the owner’s own shares, shows a market signal and lists hourly headlines.</p>",
        "<p>The results support the owner’s own decisions. They do not promise a profit, and the application never places a trade.</p>",
        h2("1.3", "Not included"),
        "<ul><li>Public pages, sharing, or more than one user</li><li>Placing orders or connecting to a broker account</li><li>Prices during the trading day</li><li>Company profit, debt or value analysis</li><li>Headlines that change a ranking, a signal or a sell answer</li><li>Paid artificial intelligence services</li></ul>",
        h2("1.4", "Status of the rules"),
        "<p>All rules in this document are approved, including the stop losses, the 2 to 3 year plan, the portfolio page, the market signal and the headlines that came with version 3 of the design. Their numbers are starting assumptions and have not been tested on real PSX data.</p>",
        h2("1.5", "Terms"),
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
        h2("2.2", "User"),
        "<p>There is one user, the owner. The owner invests personal money, is not expected to know statistics, and uses a computer and a phone. Pages must therefore use plain words and state the action first.</p>",
        h2("2.3", "Pages"),
        table(
            ["Page", "Question it answers"],
            [
                ("Today", "What do I do on the next trading day, and how is my money split?"),
                (
                    "Short term",
                    "What do I buy, at what price, where is the stop loss, and when do I sell?",
                ),
                (
                    "Long term",
                    "Which shares do I hold for 2 to 3 years, and when do I buy each part?",
                ),
                ("My portfolio", "Which of my shares should I sell, how many, and why?"),
                ("News and market", "Is the market healthy, and what is in the news?"),
                ("All shares", "How does every eligible share rank, with filters?"),
                ("Stock", "Why does this share have its rank, and what are its details?"),
                ("Track record", "How did every past pick perform, including losses?"),
                ("Model", "Has the method passed its tests?"),
                ("System", "Did the last job work, and is any data missing?"),
                ("Sign in", "Is this the owner?"),
            ],
            [24, 76],
        ),
        h2("2.4", "Constraints"),
        "<ul><li>Price data comes from EODHD. Its terms allow private use and do not allow sharing the data.</li><li>PSX and Yahoo pages are not scraped.</li><li>The GitHub repository stays private. Keys and downloaded data are never committed.</li><li>Automated tests use made-up data only.</li><li>Free hosting plans are preferred. Their limits must be checked before launch.</li><li>Fixed technology: Next.js, Express, Supabase and Python.</li></ul>",
        h2("2.5", "Assumptions and dependencies"),
        table(
            ["Assumption", "If it is wrong"],
            [
                (
                    "EODHD’s PSX data is accurate and includes removed companies",
                    "Choose another source before paying",
                ),
                ("EODHD gives a sector for each share", "The owner keeps a sector list by hand"),
                (
                    "At least one headline source allows this use",
                    "The headline section is left out",
                ),
                (
                    "The owner’s broker screenshots can be read in the browser",
                    "The owner types the numbers",
                ),
                (
                    "The free GitHub Actions allowance covers an hourly job",
                    "Refresh headlines less often",
                ),
                (
                    "The PSX price limit is 10% or PKR 1, whichever is larger",
                    "Change the setting before using real data",
                ),
            ],
            [58, 42],
        ),
        h1("3", "Functional requirements"),
        h2("3.1", "Sign-in"),
        reqs(
            "FR-SIGN",
            [
                ("The owner signs in with an email and password.", M, "Browser test"),
                (
                    "The owner can create the account on a sign-up page. Every other email address is refused.",
                    M,
                    "Sign up with another address; it must fail",
                ),
                (
                    "The owner can choose a new password through a link sent by email. The page never says whether an address has an account.",
                    M,
                    "Browser test with a known and an unknown address",
                ),
                (
                    "Every page except Sign in, and every API address, refuses anyone who is not the owner.",
                    M,
                    "Automated test with no user and with another user",
                ),
                ("The owner can sign out from every page.", M, "Browser test"),
            ],
        ),
        h2("3.2", "Data collection and checks"),
        reqs(
            "FR-DATA",
            [
                (
                    "Download the last 430 days of prices, splits and dividends for every share each trading day at 21:00 Pakistan time, and try again the next morning if needed.",
                    M,
                    "Job test with a fake data source",
                ),
                (
                    "Download the full price history once a week and keep it as a private compressed file.",
                    M,
                    "Job test",
                ),
                (
                    "Check for missing days, duplicates, zero or negative prices, a high below a low, moves larger than the price limit, and sudden falls in the number of shares.",
                    M,
                    "One test for each fault",
                ),
                (
                    "Treat an error message returned in place of prices as a failed download.",
                    M,
                    "Automated test",
                ),
                (
                    "Create no new picks if serious checks fail, if more than 5% of downloads fail, or if data is more than one trading day late.",
                    M,
                    "Tests at 4% and 6% failures",
                ),
                ("On a market holiday, finish normally and create no picks.", M, "Automated test"),
                (
                    "Accept a share only if it is an ordinary share, has a median traded value of at least PKR 10 million a day over 60 days, traded on at least 95% of those days, and has 130 days (1 month) or 252 days (12 months) of history.",
                    M,
                    "Tests on each side of every limit",
                ),
                (
                    "Running the job twice for the same day must not create duplicates.",
                    M,
                    "Run twice and compare",
                ),
            ],
        ),
        h2("3.3", "Ranking"),
        reqs(
            "FR-RANK",
            [
                (
                    "Rank all eligible shares from 0 to 100 for 1 month and for 12 months, using the weights in Appendix A.",
                    M,
                    "Hand-calculated examples",
                ),
                (
                    "A score for a date must not change when later prices are added.",
                    M,
                    "Automated test on both lists",
                ),
                (
                    "Show Low, Medium or High risk by thirds of 60-day price movement. A share at its price limit in the last 5 days is High.",
                    M,
                    "Automated test",
                ),
                (
                    "Give the main reasons for each rank in plain words, and one thing to watch out for.",
                    M,
                    "Automated test and reading check",
                ),
                (
                    "Save each list and its picks together, or not at all.",
                    M,
                    "Stop the job halfway and run it again",
                ),
                (
                    "Saved picks can never be changed or deleted.",
                    M,
                    "Try to update, delete and empty the table",
                ),
            ],
        ),
        h2("3.4", "Today"),
        reqs(
            "FR-DAY",
            [
                (
                    "State the next trading day and the number of shares to buy, sell and keep.",
                    M,
                    "Browser test",
                ),
                (
                    "Let the owner enter an amount of money and split it between the two plans from 0% to 100%.",
                    M,
                    "Browser test at 0, 50 and 100%",
                ),
                ("Show the market signal and whether the method is proven.", M, "Browser test"),
                (
                    "When prices are late, show a clear warning and no buying plan.",
                    M,
                    "Browser test with late data",
                ),
            ],
        ),
        fig("home", "Figure 2. Today page. All companies and numbers in the figures are made up."),
        h2("3.5", "Short-term plan"),
        reqs(
            "FR-SHORT",
            [
                ("Show up to 10 shares from the 1-month ranking.", M, "Automated test"),
                (
                    "For each share show the buying day, the highest price to pay, the stop loss, the last selling day, the number of shares and the reasons.",
                    M,
                    "Browser test",
                ),
                (
                    "Buy at the next trading day’s opening price. Skip the share if it opens more than 2% above the last close.",
                    M,
                    "Automated test",
                ),
                (
                    "Set the stop loss 4% to 12% below the buying price, wider for shares that move more.",
                    M,
                    "Automated test at both ends",
                ),
                (
                    "Put at most 10% of the plan in one share, and size it so that reaching the stop costs about 1% of the plan.",
                    M,
                    "Check the sums",
                ),
                (
                    "Sell at the stop loss or after 20 trading days, whichever comes first, then name the best share not owned as its replacement.",
                    M,
                    "Automated test",
                ),
                (
                    "Show the possible loss in rupees if every stop loss is reached.",
                    S,
                    "Check the sums",
                ),
                (
                    "State that a stop loss does not guarantee the selling price.",
                    M,
                    "Reading check",
                ),
            ],
        ),
        fig("short", "Figure 3. Short-term plan"),
        h2("3.6", "Long-term plan"),
        reqs(
            "FR-LONG",
            [
                (
                    "Show 10 shares from the 12-month ranking with 10% each and at most 2 from one sector.",
                    M,
                    "Automated test",
                ),
                (
                    "Divide buying into three equal parts, about 4 weeks apart, and show each date and amount.",
                    M,
                    "Check the sums and dates",
                ),
                (
                    "Review every 3 months. Sell a share that is no longer in the top 30 and name its replacement.",
                    M,
                    "Automated test",
                ),
                (
                    "Sell a share that falls 25% below its highest price since buying.",
                    M,
                    "Automated test",
                ),
                ("Sell after 756 trading days (3 years) at most.", M, "Automated test"),
                (
                    "Never show a status better than “Limited evidence”, and say that company profit, debt and value are not considered.",
                    M,
                    "Automated test and reading check",
                ),
            ],
        ),
        fig("long", "Figure 4. Long-term plan"),
        h2("3.7", "My portfolio"),
        reqs(
            "FR-PORT",
            [
                (
                    "Accept a picture of the owner’s portfolio from a file, a phone camera or by dropping it on the page.",
                    M,
                    "Browser test on computer and phone",
                ),
                (
                    "Read the picture inside the browser, free of charge, and never upload it.",
                    M,
                    "Check network traffic during reading",
                ),
                (
                    "Show every number that was read so the owner can correct it before any answer is used. Typing the numbers without a picture must also work.",
                    M,
                    "Browser test",
                ),
                (
                    "Calculate days held and the highest price since buying from the buying date.",
                    M,
                    "Automated test",
                ),
                (
                    "For each share answer Keep, Sell all or Sell part, with the number of shares, the reason and the profit or loss in rupees.",
                    M,
                    "One test for each rule",
                ),
                (
                    "Use the rules in this order: stop loss, time limit, long-term rank, then too much money in one share. The last rule applies only with 8 or more shares.",
                    M,
                    "Automated test",
                ),
                (
                    "Save the corrected shares privately so they need not be entered again. The owner can delete them.",
                    S,
                    "Browser and access tests",
                ),
                (
                    "Say clearly when a share cannot be matched or has no price.",
                    M,
                    "Automated test",
                ),
            ],
        ),
        fig("mine", "Figure 5. My portfolio"),
        h2("3.8", "News and market"),
        reqs(
            "FR-NEWS",
            [
                (
                    "Show one market signal each trading day: Invest as planned (4 or 5 good checks), Go slowly (2 or 3) or Wait (0 or 1). The five checks are in Appendix B.",
                    M,
                    "Tests for every count from 0 to 5",
                ),
                (
                    "Go slowly halves the size of new short-term purchases. Wait allows none. Stop losses always stay active.",
                    M,
                    "Automated test",
                ),
                (
                    "Use the signal in the plans only if it improves the past-data test after costs.",
                    M,
                    "Test report",
                ),
                (
                    "Refresh Pakistan and world headlines every hour. Show the headline, source, time and link, not the full article.",
                    M,
                    "Job test and terms check",
                ),
                (
                    "Label each headline good, bad or no clear effect with a small free language model, and allow filtering by place and tone.",
                    S,
                    "Check a labelled sample by hand",
                ),
                (
                    "Headlines must never change the signal, a ranking or a sell answer.",
                    M,
                    "Automated test",
                ),
                ("Warn when headlines are more than 2 hours old.", M, "Browser test"),
                (
                    "Show the whole market’s yearly pattern and monthly change by sector, with the main numbers also in a table.",
                    S,
                    "Compare with calculated values",
                ),
            ],
        ),
        fig("news", "Figure 6. News and market"),
        h2("3.9", "All shares and Stock"),
        reqs(
            "FR-LIST",
            [
                (
                    "Filter all shares by name, sector, risk, price, signal strength and Shariah status, and choose the sort order.",
                    M,
                    "Browser test of each filter",
                ),
                (
                    "Filters must never change ranks or scores. Shariah is a filter only and has no separate tested list.",
                    M,
                    "Automated test",
                ),
                (
                    "Show Shariah status as compliant, not compliant or not known, with the date of the PSX list used. Never guess.",
                    M,
                    "Automated test",
                ),
                (
                    "On the Stock page show the price chart, score parts, risk, sector, company details and past rankings.",
                    M,
                    "Browser test",
                ),
                (
                    "Show a likely selling range, never one exact future price, and label it “not yet proven” until tested.",
                    S,
                    "Test report: about 8 in 10 results inside",
                ),
            ],
        ),
        h2("3.10", "Track record and Model"),
        reqs(
            "FR-PROOF",
            [
                (
                    "Show every past pick with its buying price, selling price and result after costs, including losses.",
                    M,
                    "Compare with stored results",
                ),
                (
                    "Compare results with the average eligible share, simple 3-month momentum and random picks, and with KSE-100 if available.",
                    M,
                    "Automated test",
                ),
                (
                    "Test each plan on past data with and without stop losses and the market signal. Keep a rule only if it helps.",
                    M,
                    "Test report",
                ),
                (
                    "Show the method as Passed only when all five tests in Appendix C are met.",
                    M,
                    "One test for each rule",
                ),
                (
                    "Never adjust a method to improve its displayed record. Every change becomes a new version.",
                    M,
                    "Version records",
                ),
                (
                    "Challenge the current method with learning models. Replace it only if a model wins the same test and the owner approves.",
                    C,
                    "Test report",
                ),
            ],
        ),
        h2("3.11", "System"),
        reqs(
            "FR-SYS",
            [
                (
                    "Show the last job’s time, result, data date, problems and the shares left out, with reasons.",
                    M,
                    "Browser test",
                ),
                ("Send an alert through GitHub when a job fails.", M, "Make a job fail on purpose"),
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
        h1("4", "External interfaces"),
        h2("4.1", "User interface"),
        "<ul><li>A side menu on computers and a bottom menu on phones</li><li>Light and dark modes</li><li>The StockExpert logo: a rising S with a gold point</li><li>3D charts that turn by dragging, by button and by keyboard. They give an overview only, and the main numbers are always in text or a table</li></ul>",
        h2("4.2", "Software interfaces"),
        table(
            ["System", "Use", "Rule"],
            [
                (
                    "EODHD",
                    "Daily and historical prices",
                    "Contacted only by the Python job. The key is never shown or logged",
                ),
                (
                    "Headline source",
                    "Hourly headlines",
                    "Not chosen. GDELT, Business Recorder and Dawn are candidates; terms must be read first",
                ),
                (
                    "Supabase",
                    "Database, sign-in and private files",
                    "Browser keys can read nothing directly",
                ),
                (
                    "GitHub Actions",
                    "Tests and timed jobs",
                    "Private repository with stored secrets",
                ),
                ("PSX KMI All Share notice", "Shariah status", "Copied by hand after each review"),
            ],
            [23, 30, 47],
        ),
        h1("5", "Data requirements"),
        "<p>The first twelve tables are used by the daily job. The last three are added with the website.</p>",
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
                (
                    "holdings",
                    "The owner’s shares, amount, price, buying date and plan. No picture is stored",
                ),
                ("headlines", "Headline, source, time, link and tone"),
                ("shariah_status", "Share, status, list date and the limits used"),
            ],
            [28, 72],
        ),
        h1("6", "Quality requirements"),
        "<p>Speed values are targets to be measured before launch.</p>",
        reqs(
            "NFR",
            [
                (
                    "<b>Security.</b> Deny all database access by default. Keys exist only in private settings, never in code, pages or logs.",
                    M,
                    "Access tests and secret scan on every push",
                ),
                (
                    "<b>Security.</b> Scan code libraries for known faults on every push.",
                    M,
                    "GitHub check",
                ),
                (
                    "<b>Privacy.</b> Portfolio pictures stay on the device. No outside service receives the owner’s shares or money amounts.",
                    M,
                    "Check network traffic",
                ),
                (
                    "<b>Correctness.</b> Include trading costs of 0.5% each way, price limits and removed companies in all tests. Report tax separately.",
                    M,
                    "Automated tests",
                ),
                (
                    "<b>Reliability.</b> A failed or unfinished job leaves the previous lists unchanged.",
                    M,
                    "Stop the job halfway",
                ),
                (
                    "<b>Honesty.</b> Every page with a pick shows the data date and whether the method is proven.",
                    M,
                    "Browser test",
                ),
                (
                    "<b>Speed.</b> A page is usable within 3 seconds on a normal home connection, except when a free server is waking up.",
                    S,
                    "Measure on the live site",
                ),
                (
                    "<b>Speed.</b> Reading a portfolio picture takes no more than 20 seconds on a recent phone.",
                    S,
                    "Measure on the owner’s phone",
                ),
                (
                    "<b>Ease of use.</b> Show the action before the explanation, in plain words.",
                    M,
                    "Owner review",
                ),
                (
                    "<b>Accessibility.</b> Work with a keyboard, meet WCAG AA text contrast, and never use colour alone to give meaning.",
                    M,
                    "Automated and manual check",
                ),
                (
                    "<b>Devices.</b> Work without sideways page scrolling from 360 pixels wide, in current Chrome, Edge, Firefox and Safari.",
                    M,
                    "Browser tests",
                ),
                (
                    "<b>Maintenance.</b> Every push runs formatting, tests and builds before release.",
                    M,
                    "GitHub check",
                ),
                (
                    "<b>Cost.</b> Use free plans except for the price data, about USD 20 a month if the free check passes.",
                    S,
                    "Review before launch",
                ),
            ],
        ),
        h1("7", "Acceptance and open points"),
        h2("7.1", "The application is accepted when"),
        "<ul><li>every Must requirement passes its check;</li><li>the past-data test report is written and the owner has decided to continue;</li><li>the first live list is saved and visible only to the owner; and</li><li>the owner has completed one full day using the application without help.</li></ul>",
        "<p>If the 1-month method fails its tests, the buying plan is not released. The site then works as a share screener with the portfolio, news and system pages.</p>",
        h2("7.2", "Open points"),
        table(
            ["Point", "Needed before"],
            [
                ("Run the free EODHD data check", "Paying for data"),
                ("Ask EODHD if saved data may be kept after cancelling", "Paying for data"),
                ("Fill in the sector for each share", "Running the long-term plan"),
                ("Read the headline sources’ terms", "Building the headlines"),
                (
                    "Test picture reading on the owner’s broker screenshots",
                    "Building the portfolio page",
                ),
                ("Confirm PSX price-limit rules", "Testing on real data"),
                ("Confirm free-plan limits for hosting and jobs", "Launch"),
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

CSS = """
@page{size:A4;margin:20mm 18mm 20mm;@bottom-left{content:"StockExpert SRS, version 1.0";font:9pt 'Segoe UI',sans-serif;color:#4B6259}@bottom-right{content:counter(page);font:9pt 'Segoe UI',sans-serif;color:#4B6259}}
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
        '<div class="meta">Version 1.0, for review<br>27 December 2026<br>Based on design version 3</div></section>'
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
print("pages", len(ims), "requirements", len(ids), "unique", len(set(ids)), found)
print(PdfReader(str(OUT)).metadata)
