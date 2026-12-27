"""Builds docs/StockExpert-SDD.pdf. Run from the project folder with pypdf, pypdfium2 and Pillow:
python tools/make-sdd.py FOLDER_FOR_PAGE_PICTURES
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "docs/sdd-source.html", ROOT / "docs/StockExpert-SDD.pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
TITLE = "StockExpert: Software Design Document"
SRS = (ROOT / "tools/make-srs.py").read_text(encoding="utf8")
CSS = re.search(r'CSS = """(.*?)"""', SRS, re.S)[1].replace("StockExpert SRS, version 2.0", "StockExpert SDD, version 1.0") + (
    "code{font:9pt Consolas,monospace;color:#0C5A45;overflow-wrap:anywhere}"
    ".f{background:#EEF4F1;border-radius:2mm;padding:3mm 4mm;margin:0 0 4mm;break-inside:avoid}"
    "a{color:#0C5A45}h1.on{break-before:auto;margin-top:12mm}h2.new{break-before:page}"
    "figure.half img{width:78%;display:block;margin:auto}figure.phones{display:flex;gap:6mm;flex-wrap:wrap}"
    "figure.phones img{width:calc((100% - 12mm)/3)}figure.phones figcaption{width:100%}"
)
heads: list[tuple[str, str]] = []


def h1(n, t, cls=""):
    heads.append((n, t))
    return f'<h1 id="s{n}" class="{cls}"><span>{n}</span>{t}</h1>'


def h2(n, t, cls=""):
    return f"<h2 class='{cls}'><span>{n}</span>{t}</h2>"


def p(*texts):
    return "".join(f"<p>{t}</p>" for t in texts)


def ul(*items, tag="ul"):
    return f"<{tag}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{tag}>"


def table(cols, rows, widths):
    assert all(len(r) == len(cols) == len(widths) for r in rows), cols
    group = "".join(f'<col style="width:{w}%">' for w in widths)
    head = "".join(f"<th>{c}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><colgroup>{group}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def fig(name, cap, cls="half"):
    return f'<figure class="{cls}"><img src="../assets/readme/{name}.jpg" alt="{cap}"><figcaption>{cap}</figcaption></figure>'


def box(x, y, w, h, title, *lines, dark=False):
    fill, ink = ("#0C5A45", "#F1FAF6") if dark else ("#E4EEE9", "#10261E")
    top = y + h / 2 - (len(lines) * 14) / 2 + 4
    text = f'<text x="{x + w / 2}" y="{top}" font-size="13" font-weight="600" text-anchor="middle" fill="{ink}">{title}</text>'
    for i, line in enumerate(lines):
        text += f'<text x="{x + w / 2}" y="{top + 15 * (i + 1)}" font-size="11" text-anchor="middle" fill="{ink}">{line}</text>'
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}"/>{text}'


def arrow(d, label="", x=0, y=0, anchor="middle"):
    out = f'<path d="{d}" fill="none" stroke="#4B6259" stroke-width="1.5" marker-end="url(#a)"/>'
    if label:
        out += f'<text x="{x}" y="{y}" font-size="11" text-anchor="{anchor}" fill="#4B6259">{label}</text>'
    return out


def svg(h, cap, *parts):
    mark = '<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="#4B6259"/></marker></defs>'
    return f'<figure class="svg"><svg viewBox="0 0 680 {h}" role="img" aria-label="{cap}">{mark}{"".join(parts)}</svg><figcaption>{cap}</figcaption></figure>'


def steps(cap, names, rows):
    """Who sends what to whom, from top to bottom."""
    gap = 680 / len(names)
    xs = [gap * (i + 0.5) for i in range(len(names))]
    h = 64 + 40 * len(rows)
    parts = [f'<path d="M{x} 40V{h - 6}" stroke="#B9CCC3" stroke-dasharray="4 4"/>' for x in xs]
    parts += [box(x - gap / 2 + 8, 4, gap - 16, 36, n, dark=True) for x, n in zip(xs, names, strict=True)]
    for i, (a, b, text) in enumerate(rows):
        y = 74 + 40 * i
        if a == b:
            parts.append(f'<circle cx="{xs[a]}" cy="{y - 4}" r="4" fill="#0C5A45"/>')
            end, dx = ("start", 10) if xs[a] < 400 else ("end", -10)
            parts.append(f'<text x="{xs[a] + dx}" y="{y}" font-size="11.5" text-anchor="{end}" fill="#10261E" stroke="#fff" stroke-width="4" paint-order="stroke">{text}</text>')
        else:
            parts.append(arrow(f"M{xs[a]} {y}H{xs[b] + (-3 if b > a else 3)}"))
            parts.append(f'<text x="{(xs[a] + xs[b]) / 2}" y="{y - 6}" font-size="11.5" text-anchor="middle" fill="#10261E" stroke="#fff" stroke-width="4" paint-order="stroke">{text}</text>')
    return svg(h, cap, *parts)


OVERVIEW = svg(
    400, "Figure 1. The parts of the system and how data moves between them.",
    box(20, 20, 150, 62, "Browser", "computer or phone", dark=True),
    box(265, 20, 170, 62, "Website", "Next.js server", dark=True),
    box(520, 20, 145, 62, "Supabase", "sign-in, database"),
    arrow("M170 51H262", "HTTPS", 216, 44), arrow("M435 51H517", "own row", 476, 44),
    box(20, 140, 150, 56, "News feeds", "4 news sites"),
    box(520, 140, 145, 56, "Gmail", "admin's broker files"),
    arrow("M170 160L262 84", "headlines", 196, 116, "end"), arrow("M520 160L438 84", "read only", 500, 116, "start"),
    box(265, 140, 170, 56, "Share pages", "one built HTML file"),
    arrow("M350 140V85", "serves", 358, 116, "start"),
    box(265, 246, 170, 56, "Price updater", "Python, every 30 min", dark=True),
    arrow("M350 246V199", "builds", 358, 226, "start"),
    box(20, 246, 150, 56, "EODHD", "closing prices"),
    arrow("M170 274H262", "max 20 a day", 216, 267),
    box(520, 246, 145, 56, "Saved prices", "private files"),
    arrow("M435 274H517", "saves", 476, 267),
    box(20, 336, 300, 50, "GitHub Actions: tests on every push"),
    box(365, 336, 300, 50, "GitHub Actions: daily prices", "saves prices and pages in Supabase"),
)

ER = svg(
    560, "Figure 2. The database tables. An arrow points to the table that a row belongs to. Ranks and picks also point to securities.",
    box(20, 20, 200, 64, "securities", "symbol (key), name, type,", "active, sector"),
    box(250, 20, 200, 64, "model_versions", "version + horizon (key),", "settings, status"),
    box(480, 20, 180, 64, "job_runs", "id (key), as_of, status,", "stock_count, problems"),
    box(20, 140, 200, 64, "daily_prices", "symbol + date (key), open, high,", "low, close, volume"),
    box(250, 140, 200, 64, "ranking_runs", "id (key), as_of, horizon,", "model_version, late"),
    box(480, 140, 180, 64, "backtests", "id (key), status,", "summary, periods"),
    arrow("M120 140V87"), arrow("M350 140V87"), arrow("M520 140V112H420V87"),
    box(20, 260, 200, 64, "rankings", "run + symbol (key), rank,", "score, risk, reasons"),
    box(250, 260, 200, 64, "picks (locked)", "run + symbol (key),", "rank, chosen_at", dark=True),
    box(480, 260, 180, 64, "market_signals", "as_of + version (key),", "level, good, checks"),
    arrow("M200 260L262 207"), arrow("M350 260V207"),
    box(20, 380, 200, 64, "plan_actions (locked)", "id (key), date, order or trade,", "price, units, reason", dark=True),
    box(250, 380, 200, 64, "pick_results", "run + symbol (key),", "entry, exit, net_return"),
    box(480, 380, 180, 64, "plan_states", "version + plan (key),", "as_of, state"),
    arrow("M350 380V327"),
    '<path d="M10 412V52" fill="none" stroke="#4B6259" stroke-width="1.5"/>', arrow("M20 412H10V52H17"),
    '<path d="M10 470H670" stroke="#B9CCC3" stroke-dasharray="4 4"/>',
    box(20, 486, 200, 60, "auth.users", "kept by Supabase"),
    box(250, 486, 200, 60, "profiles", "id (key), display_name,", "shares, buying_plan", dark=True),
    box(480, 486, 180, 60, "invited_emails", "email (key)"),
    arrow("M250 516H223"),
)

CICD = svg(
    210, "Figure 7. What happens after a change to the code.",
    box(10, 74, 100, 56, "Push", "to GitHub", dark=True),
    box(170, 6, 220, 56, "Model checks", "format, tests, PostgreSQL 17,", "library scan"),
    box(170, 74, 220, 56, "Secret scan", "looks for keys in all history"),
    box(170, 142, 220, 56, "Website checks", "types, tests, library scan"),
    arrow("M110 96L167 36"), arrow("M110 102H167"), arrow("M110 108L167 168"),
    box(450, 74, 90, 56, "All pass", "ready", dark=True),
    arrow("M390 36L447 96"), arrow("M390 102H447"), arrow("M390 168L447 108"),
    box(580, 74, 90, 56, "Publish", "by hand"), arrow("M540 102H577"),
)

body = "".join([
    h1("1", "Introduction"),
    h2("1.1", "Purpose"),
    p("This document describes how StockExpert is built inside: its parts, data, rules, screens, security and tests. It was written after development and describes the software as it is on 28 December 2026.",
      "The Software Requirements Specification (SRS) says <b>what</b> the software must do. This document says <b>how</b> it does it."),
    h2("1.2", "What the software does"),
    p("StockExpert is a private website for a small group of invited people who invest in the Pakistan Stock Exchange (PSX). It ranks shares by fixed rules, shows a short-term and a long-term plan, lists dividend shares, checks each person's own portfolio and suggests how to spend a 3-month budget. It never buys or sells anything and is not a licensed adviser."),
    h2("1.3", "Words used"),
    table(["Word", "Meaning"], [
        ("Adjusted price", "A past price corrected for dividends and splits, so that old and new prices can be compared"),
        ("Common day", "The newest day for which every share that trades enough has been asked. Ranks use this day"),
        ("Horizon", "How long a share is held: 1 month (<code>1m</code>) or 12 months (<code>12m</code>)"),
        ("KSE-100", "The index of the 100 main companies on PSX"),
        ("Market signal", "Invest, go slowly or wait, from five checks of the whole market"),
        ("Row-level security", "Database rules that decide which rows each person can read or change"),
        ("Stop loss", "The price at which a share is sold so that a small loss does not grow"),
    ], [24, 76]),
    h2("1.4", "Related documents"),
    ul("Requirements: <code>docs/StockExpert-SRS.pdf</code>",
       'Diagrams in Figma: <a href="https://www.figma.com/board/5oztlzXwetoq2wr4rYStsb">StockExpert diagrams</a>',
       'First screen designs in Figma: <a href="https://www.figma.com/design/nWjUmlhO05X5h9gWbEjwlD">StockExpert screens</a>',
       "Design rules: <code>docs/03-design.md</code> and <code>docs/07-version-3-rules.md</code>",
       "Accounts and security: <code>docs/10-users-and-security.md</code>"),
    h2("1.5", "Where the finished software differs from version 1 of the SRS"),
    table(["First plan", "What was built", "Why"], [
        ("One owner", "Several invited people, each with a separate account and portfolio", "The need changed during development"),
        ("A separate Express API", "The website's own server answers all requests", "One program is simpler to run and protect"),
        ("Paid prices for all shares every evening", "At most 20 free requests a day, own shares first", "It costs nothing. Ranks can be one to two weeks old"),
        ("Portfolio only from a picture", "Shares are typed in and saved. The admin's can also come from broker emails", "Broker files are exact. Reading pictures is not built yet"),
    ], [26, 42, 32]),

    h1("2", "System architecture"),
    h2("2.1", "Overview"),
    p("The system has three main parts: a website, a Python program for prices and rules, and a Supabase project for accounts and data. The browser speaks only to the website. It never contacts the price service, the mailbox or the database directly."),
    OVERVIEW,
    h2("2.2", "Technology", "new"),
    table(["Part", "Tool", "Why it was chosen"], [
        ("Website and server", "Next.js 16, React 19, TypeScript 7", "Pages and server in one program"),
        ("Share pages", "HTML, CSS and JavaScript in one file", "Fast, and the approved design is used without changes"),
        ("Rules and prices", "Python 3.12, pandas, NumPy, httpx", "Made for working with price tables"),
        ("Accounts and database", "Supabase: Auth and PostgreSQL 17", "Free plan, tested sign-in and row-level security"),
        ("Broker files", "imapflow and unpdf", "Read the mailbox and PDF files without another service"),
        ("Tests", "pytest and vitest", "Standard for each language"),
        ("Checks on every push", "GitHub Actions, Ruff, gitleaks, pip-audit, npm audit", "Free, and they run without anybody remembering to"),
    ], [24, 38, 38]),
    h2("2.3", "Main design decisions"),
    table(["Decision", "Reason", "Cost"], [
        ("Fixed rules, not a learning model", "Every rank can be explained and tested. A learning model needs years of data to be checked", "It cannot discover new patterns"),
        ("One engine for the past-data test and the daily plan", "What is shown is what is tested", "The engine must also handle holidays and price limits"),
        ("Pages are built ahead, then served", "Pages open quickly, and a failed update leaves the old page in place", "Prices are as new as the last build"),
        ("Access rules inside the database", "A mistake in the website cannot show one person's data to another", "Rules must be tested in a real PostgreSQL"),
        ("Unclear data stops the update", "A missing list is better than a wrong one", "A day can pass without a new list"),
    ], [32, 40, 28]),

    h1("3", "Components"),
    h2("3.1", "Python program: <code>jobs/model/src/stockexpert</code>"),
    table(["Module", "Responsibility"], [
        ("<code>config</code>", "All fixed settings and weights. Changing one means a new model version"),
        ("<code>eodhd</code>", "The only module that contacts the price service. Hides the key from every message"),
        ("<code>psx</code>", "Reads closing files downloaded by hand, as another source"),
        ("<code>quality</code>", "Trading calendar, repair of quiet days and checks that can stop an update"),
        ("<code>universe</code>", "Decides which shares trade enough, and long enough, to be ranked"),
        ("<code>signals</code>", "Calculates the nine raw signals. Uses nothing after the chosen day"),
        ("<code>ranking</code>", "Turns signals into score, rank, risk, reasons and a warning"),
        ("<code>market</code>", "The five market checks and the signal"),
        ("<code>dividends</code>", "Ranks shares for income"),
        ("<code>trading</code>", "Realistic buying and selling: next opening price, costs and price limits"),
        ("<code>plan</code>", "The short-term and long-term plans"),
        ("<code>backtest</code>", "Tests rules on past years and decides their status"),
        ("<code>refresh</code>", "Updates saved prices within the free limit"),
        ("<code>cloud</code>", "Shares the saved prices between GitHub, Supabase and the website"),
        ("<code>store</code>", "The only module that contacts the database"),
        ("<code>daily</code>, <code>history</code>, <code>cli</code>", "The daily job, the full price history and the command line"),
        ("<code>sample</code>", "A made-up market for tests and pictures"),
    ], [26, 74]),
    h2("3.2", "Website: <code>web</code>"),
    table(["File or folder", "Responsibility"], [
        ("<code>proxy.ts</code>", "Runs before every page: refreshes the sign-in and adds the security headers"),
        ("<code>app/(account)</code>", "Sign in, sign up, forgotten password, open an email link, choose a password"),
        ("<code>app/actions.ts</code>", "The server side of those forms"),
        ("<code>app/shares</code>", "Serves the share pages and their data requests (section 6)"),
        ("<code>lib/session</code>, <code>lib/supabase</code>", "Who is signed in, and safe cookies"),
        ("<code>lib/checks</code>", "Checks everything that a person sends"),
        ("<code>lib/security</code>", "The list of security headers"),
        ("<code>lib/mailbox</code>, <code>lib/broker</code>", "Read the broker's emails and work out the shares owned"),
        ("<code>lib/news</code>", "Collects headlines, at most once an hour"),
        ("<code>lib/prices</code>, <code>instrumentation.ts</code>", "Start the price updater every 30 minutes and report how it went"),
    ], [34, 66]),
    h2("3.3", "Share pages and tools"),
    table(["File", "Responsibility"], [
        ("<code>design/screens-v3.html</code>", "All share pages: layout, filters, charts and the portfolio rules"),
        ("<code>design/plan.js</code>", "The 3-month plan and portfolio totals, without page code so that they can be tested alone"),
        ("<code>tools/make-preview.py</code>", "Puts prices, ranks, dividends and Shariah status into the pages"),
        ("<code>tools/update-prices.py</code>", "Asks for new prices, then builds the pages again. A lock stops two copies from running together"),
        ("<code>tools/read-shariah.py</code>", "Reads the official PSX Shariah notice"),
        ("<code>tools/make-sample-page.py</code>", "Builds the pages with a made-up market. All pictures in this document come from it"),
    ], [36, 64]),

    h1("4", "Data design"),
    h2("4.1", "Tables"),
    ER,
    p("Dark boxes marked “locked” can never be changed. A database trigger refuses every update, delete and truncate, so past picks stay honest."),
    table(["Table", "What one row holds", "Who can use it"], [
        ("<code>profiles</code>", "One person's name, shares and budget", "Only that person"),
        ("<code>invited_emails</code>", "An address that may get an account", "Nobody through the website"),
        ("<code>price_events</code>", "One dividend or split of a share", "Only the price programs"),
        ("<code>price_updates</code>", "When each share was last asked, and the requests used today", "Only the price programs"),
        ("<code>share_page</code>", "The finished share pages and how the last update went", "Signed-in people, reading only"),
        ("<code>mail_files</code>", "What was read in one person's broker emails", "Only that person"),
        ("All other tables", "Prices, ranks, picks, plans, tests and job results", "Only the price programs and the daily list"),
    ], [26, 44, 30]),
    p("The tables for ranks and picks are created and tested, but empty: the daily list that fills them needs a paid price plan. The pages are built from saved price files, which are kept equal to <code>daily_prices</code> when the database address is set."),
    h2("4.2", "Personal data in <code>profiles</code>"),
    table(["Column", "Type", "Rule"], [
        ("<code>id</code>", "uuid", "The same as the Supabase account. Deleted together with it"),
        ("<code>display_name</code>", "text", "At most 40 characters"),
        ("<code>shares</code>", "jsonb list", "Smaller than 20,000 bytes: symbol, number, average price, plan and highest price"),
        ("<code>buying_plan</code>", "jsonb object", "Smaller than 500 bytes: budget and Shariah choice"),
        ("<code>created_at</code>", "timestamp", "Filled in by the database"),
    ], [24, 20, 56]),
    h2("4.3", "Private files"),
    p("The folder <code>data</code> is never uploaded to GitHub."),
    table(["File", "Contents"], [
        ("<code>data/eodhd/</code>", "Saved prices, dividends and splits, one file for each share"),
        ("<code>data/eodhd/refresh.json</code>", "When each share was last asked, requests used today and the last problem"),
        ("<code>data/watch.json</code>", "Shares to update first. It does not say whose they are"),
        ("<code>data/shariah.json</code>", "Shariah status from the official PSX notice"),
        ("<code>data/preview.html</code>", "The finished share pages. Only signed-in people can open them"),
    ], [34, 66]),
    p("Every file is first written under another name and then renamed. A stop in the middle cannot leave half a file."),

    h1("5", "How the main tasks work"),
    h2("5.1", "Create an account"),
    steps("Figure 3. Sign-up. The password is chosen only after the email link is opened.",
          ["Person", "Website", "Supabase"], [
              (0, 1, "types only an email address"), (1, 2, "asks for an account"),
              (2, 2, "refuses an address that is not invited"), (1, 0, "same answer for every address"),
              (2, 0, "email with a link that works once"), (0, 1, "opens the link and presses the button"),
              (1, 2, "checks the link"), (0, 1, "chooses a password within 15 minutes"),
              (1, 2, "saves it and signs out all devices")]),
    p("A forgotten password uses the same steps from the email onwards. The website never stores a password."),
    h2("5.2", "Update the prices"),
    steps("Figure 4. The price updater, started every 30 minutes while the website runs.",
          ["Website", "Updater", "EODHD", "Files"], [
              (0, 1, "starts it"), (1, 3, "which prices are missing?"),
              (1, 1, "own shares first, then the oldest"), (1, 2, "asks for one share"),
              (2, 1, "new prices"), (1, 3, "saves them"),
              (1, 1, "repeats, at most 20 requests a day"), (1, 3, "builds the share pages again")]),
    ul("Closing prices are expected from 19:00 Pakistan time. If the first share has no new price, the updater waits 3 hours. This also covers market holidays.",
       "During a trading day, some requests are kept for that evening, so own shares are never left without one.",
       "Shares that hardly trade are asked once a month. Dividends are asked again only after a price drop at the opening, or after 60 days.",
       "Ranks use the common day, because comparing prices of different days would be wrong."),
    h2("5.3", "Fill the admin's portfolio from broker emails"),
    steps("Figure 5. Reading the broker's files. Only the admin's account can start this.",
          ["Browser", "Website", "Gmail"], [
              (0, 1, "opens My portfolio"), (1, 1, "is this the admin?"),
              (1, 2, "asks for trade files, read only"), (2, 1, "PDF files not read before"),
              (1, 1, "each file must match its own total"), (1, 0, "shares and average prices"),
              (0, 1, "saves them in the admin's own row")]),
    p("If a file cannot be read or the mailbox does not answer, the saved list stays as it was and the page says so. A visit stops after 60 seconds, and two open tabs share one visit."),
    h2("5.4", "Show a person's own pages"),
    steps("Figure 6. Opening the share pages.", ["Browser", "Website", "Supabase"], [
        (0, 1, "asks for /shares"), (1, 2, "is this sign-in still valid?"),
        (2, 1, "yes, and the person's own row"), (1, 1, "adds that row and a one-time script code"),
        (1, 0, "the share pages"), (0, 1, "asks for fresh headlines"), (0, 1, "saves a change to own shares")]),

    h1("6", "Interfaces"),
    h2("6.1", "Website addresses"),
    table(["Address", "Method", "What it does", "Who"], [
        ("<code>/signin</code>, <code>/signup</code>, <code>/forgot</code>", "GET, POST", "Sign in, ask for an account, ask for a new password", "Everyone"),
        ("<code>/confirm</code>, <code>/open</code>", "GET, POST", "Open a link from an email", "Everyone"),
        ("<code>/reset</code>", "GET, POST", "Choose a password", "15 minutes after an email link"),
        ("<code>/</code>", "GET, POST", "My account: name and sign out", "Signed in"),
        ("<code>/shares</code>", "GET", "The share pages", "Signed in"),
        ("<code>/shares/news</code>", "GET", "Headlines and the result of the last price update", "Signed in"),
        ("<code>/shares/mine</code>", "PUT", "Save own shares", "Signed in"),
        ("<code>/shares/plan</code>", "PUT", "Save own budget", "Signed in"),
        ("<code>/shares/mail</code>", "POST", "Read the broker's emails", "Admin only"),
    ], [30, 14, 34, 22]),
    p("Answers use normal codes: 204 saved, 400 not valid, 401 not signed in, 403 not allowed and 500 not saved. Requests that change something must come from a page of this website."),
    h2("6.2", "Command line"),
    table(["Command", "What it does"], [
        ("<code>stockexpert daily</code>", "Download, check, rank, move the plans forward and publish"),
        ("<code>stockexpert history</code>", "Download the full price history"),
        ("<code>stockexpert sectors</code>", "Save the sector of each share"),
        ("<code>stockexpert backtest --horizon 1m</code>", "Test the rules on past years. The final exam is allowed once for each version"),
    ], [42, 58]),
    h2("6.3", "Outside services", "new"),
    table(["Service", "Used for", "If it fails"], [
        ("EODHD", "Closing prices, dividends and splits", "Old prices stay, and the System page shows the problem"),
        ("Supabase", "Sign-in and personal data", "People cannot sign in. Nothing is shown to strangers"),
        ("News feeds", "Headline, link and time only", "Older headlines stay, and the page names the missing site"),
        ("Gmail", "The admin's broker files", "The saved shares stay"),
    ], [18, 38, 44]),

    h1("7", "Rules and calculations"),
    h2("7.1", "Which shares are ranked"),
    p("A share needs ordinary-share status, 130 trading days of prices for the short list or 252 for the long list, a price on at least 95% of days, and a median of Rs 10 million traded a day over 60 days."),
    h2("7.2", "Ranking"),
    p("Each signal becomes a place between 0 and 1 among all ranked shares. The places are multiplied by the weights and added. The score shows what part of the shares is weaker, from 0 to 100."),
    table(["Short term, up to 1 month", "Weight", "Long term, 2 to 3 years", "Weight"], [
        ("3-month trend, without the last week", "30%", "12-month trend, without the last month", "40%"),
        ("1-month move against the average share", "20%", "Price against its 200-day average", "20%"),
        ("Closeness to the yearly high", "20%", "Steady price over the year", "20%"),
        ("Volume of 20 days against 60 days", "15%", "Smallest worst fall in the year", "20%"),
        ("Steady price over 60 days", "15%", "", ""),
    ], [38, 12, 38, 12]),
    '<div class="f">total = sum of (weight × place)<br>score = 100 × shares with a lower total ÷ all ranked shares</div>',
    p("Risk is Low, Medium or High by thirds of the 60-day price movement. A share that reached its daily price limit in the last days is always High. The two strongest parts of the total become the reasons, and the weakest signal becomes the warning."),
    h2("7.3", "Market signal"),
    ul("The average share is above its 200-day average.", "At least half of the shares are above their 200-day averages.",
       "The average share rose over the last month.", "Daily price swings are at most 10% above normal.",
       "More shares are near a yearly high than a yearly low.", tag="ol"),
    p("Four or five good checks mean invest. Two or three mean go slowly, with half amounts. Fewer mean wait: no new short-term buying."),
    h2("7.4", "The two plans"),
    table(["Rule", "Short-term plan", "Long-term plan"], [
        ("Shares", "10, at most 10% each", "10, at most 10% each and 2 in one sector"),
        ("Buying", "At the next opening, at most 2% above the last close", "The same, in 3 equal parts, 20 trading days apart"),
        ("Loss limit", "Stop loss 3 × the daily movement, between 4% and 12%", "Sell 25% below the highest price since buying"),
        ("Amount", "A stop costs at most 1% of the plan", "Equal amounts"),
        ("Holding time", "At most 20 trading days", "At most 756 trading days, about 3 years"),
        ("Review", "Every day", "Every 63 trading days. Sell if outside the top 30"),
        ("Market signal", "Used", "Not used for the plan itself"),
    ], [18, 41, 41]),
    p("Costs of 0.5% are counted for each buy and each sale. A share at its price limit is treated as impossible to buy or sell that day."),
    h2("7.5", "Dividends"),
    '<div class="f">score = 45% dividend yield + 25% regular payments + 30% price trend</div>',
    p("Yield is what a share paid in the last 12 months divided by its price. A share that paid only once is shown separately with a warning."),
    h2("7.6", "3-month buying plan"),
    p("A share must pass every check: ranked in both lists, not High risk, above its 200-day average, at least Rs 1 million traded a day, cheap enough for one month's budget and, if chosen, Shariah compliant."),
    '<div class="f">score = 35% short-term score + 30% long-term score + 20% dividend yield (full marks at 12%) + 15% calmness</div>',
    ul("At most 5 shares are chosen, and at most 2 from one sector.",
       "A company the person already owns is skipped from 25% of the whole portfolio, and a sector from 35%.",
       "Calmer shares get more money: the amount depends on 1 ÷ daily movement.",
       "Only whole shares are bought, in 3 monthly steps. The buying cost of 0.5% is included."),
    p("The possible result replays days of the last year 1,500 times in blocks of 5 days, over 63 trading days, with each share's average rise or fall taken out. The bad and good cases are the 10% and 90% points. It is a range of past movement, not a prediction."),
    h2("7.7", "How a rule earns the label “Passed”"),
    p("The 1-month list passes only if all of these are true:"),
    ul("It beats the average share after costs, in the past-data test and in one final exam on the last 252 days.",
       "The test covers at least 5 calendar years, and the list wins in at least 60% of them.",
       "It beats at least 95 of 100 random lists.", "It still wins if costs double.", "The plan made from it wins too."),
    p("The long-term list can never show better than “Limited evidence”. No rule has passed yet, because years of prices are needed, so the pages say <b>Not tested yet</b>."),

    h1("8", "Screens"),
    p("The menu is on the left on a computer and at the bottom on a phone. Every page shows the date of its prices. All companies, prices and portfolios in these pictures are made up."),
    table(["Page", "What it answers"], [
        ("Today", "May I buy now, and how is my money split?"),
        ("Short term, Long term", "Which 10 shares, at what price, and when do I sell?"),
        ("Dividends", "Which shares pay the most reliable income?"),
        ("My portfolio", "What do I own, what should I sell, and what should I buy next?"),
        ("News and market", "Is the market healthy, and what are the headlines?"),
        ("Companies, All shares", "Search, filter by Shariah status, sector, risk and price, and open one company"),
        ("Track record, Model", "Has the method worked, and how does it decide?"),
        ("System", "Are the prices fresh, and was there a problem?"),
    ], [28, 72]),
    fig("home", "Figure 8. Today."), fig("portfolio", "Figure 9. My portfolio, with totals first."),
    fig("buying-plan", "Figure 10. The 3-month buying plan."), fig("company", "Figure 11. One company."),
    fig("sign-in", "Figure 12. Sign in."),
    '<figure class="phones">' + "".join(f'<img src="../assets/readme/{n}.jpg" alt="">' for n in ("phone-home", "phone-portfolio", "phone-plan"))
    + "<figcaption>Figure 13. Today, My portfolio and the buying plan on a phone.</figcaption></figure>",
    ul("Pages have no sideways scrolling from 320 pixels wide.", "Colour never carries meaning alone: a word or sign is always beside it.",
       "The pages work with a keyboard and in dark mode."),

    h1("9", "Security design"),
    table(["Danger", "Protection"], [
        ("A stranger makes an account", "A database trigger refuses every address that is not invited, also when the website is bypassed"),
        ("Somebody sets a password for another person's address", "The password is chosen only after the email link is opened"),
        ("Reading another person's portfolio", "Row-level security: each person can read and change only their own row"),
        ("A stolen session", "Cookies cannot be read by scripts. Signing out ends the session on the server, also for a copied cookie"),
        ("Changing the password from an open session", "Allowed only within 15 minutes of opening an email link"),
        ("Script typed into a form", "Text is shown as text. Scripts run only with a code that changes on every visit"),
        ("Requests from another website", "The server compares the sender with its own address and refuses others"),
        ("Finding out who has an account", "Sign-up and forgotten password give the same answer for every address"),
        ("Keys in the code", "Keys are only in <code>.env</code> or GitHub secrets. Every push is scanned"),
        ("The admin's mailbox", "Opened for reading only, and only broker files are requested. The password never reaches the browser"),
    ], [36, 64]),
    p("The headers also stop the site from being shown inside another site, block the camera, microphone and location, and stop browsers from saving private pages."),
    p("<b>Known limits.</b> Somebody who contacts Supabase directly can guess whether an address is invited, but cannot get in. The tests were made with the project's own tools. They are not a professional security audit, and must be repeated on the real address after publishing."),

    h1("10", "Errors and recovery"),
    table(["Problem", "What the software does"], [
        ("One share cannot be downloaded", "Keeps its old price and tries again later"),
        ("More than 5% of downloads fail in the daily job", "Publishes nothing and saves the reason"),
        ("Prices look wrong or incomplete", "Publishes nothing. Unfinished days are left out"),
        ("Market holiday", "Ends normally without a new list"),
        ("The daily job runs twice", "The second run changes nothing"),
        ("The daily job stops in the middle", "The day is saved completely or not at all"),
        ("The free limit is reached", "Continues the next day with the oldest prices"),
        ("The updater is still running", "A second copy does not start. One run stops after 10 minutes"),
        ("The website and GitHub update at the same time", "A lock in the database lets only one run. Both share the count of 20 requests"),
        ("Supabase cannot be reached", "The website saves prices on its own computer and sends them later"),
        ("The website was off for some days", "GitHub keeps collecting. Otherwise missing days are fetched when it starts again"),
        ("A share is missing from the price list", "Shows it without advice instead of guessing"),
    ], [38, 62]),
    p("Messages and logs never contain keys, database addresses or personal data."),

    h1("11", "Testing", "on"),
    table(["Kind", "Tests", "What is checked"], [
        ("Unit, Python", "259", "Every rule, with examples calculated by hand and a made-up market"),
        ("System, Python", "9", "The whole program from download to published list"),
        ("Integration, database", "57", "Tables, locked records, access rules and shared prices in a real PostgreSQL"),
        ("Website", "87", "Sign-in, attacks, saving, broker files, headlines, prices and the buying plan"),
        ("<b>Total</b>", "<b>412</b>", ""),
    ], [26, 12, 62]),
    p("The security tests run against the finished website with a pretend Supabase, so no real account or email is used. The screens were also checked by hand at 320, 375 and 768 pixels and on a computer. A test plan for real users is in <code>docs/08-user-test.md</code>."),

    h1("12", "Build, checks and running"),
    CICD,
    p("Tests run on every push. Libraries are locked to exact versions, so every computer gets the same ones."),
    p("The website runs on a computer or on Vercel. A computer builds the share pages itself. Vercel keeps no files, so GitHub builds them after each update and saves them in <code>share_page</code>. Until EODHD and PSX allow showing prices to other people, only one person is invited. Other people also need email sending."),
    table(["Schedule", "What runs", "State"], [
        ("Every 30 minutes", "Price updater, while the website is on", "Working"),
        ("Every hour", "Headlines, while a page is open", "Working"),
        ("Every day, 19:35, 23:05 and 02:35", "Daily prices on GitHub, saved in Supabase", "Working"),
        ("Trading days, 21:00 and 08:00", "Daily list on GitHub", "Built and tested, needs a paid price plan and keys"),
        ("Saturday, 11:00", "Full price history on GitHub", "Built and tested, needs a paid price plan and keys"),
    ], [32, 36, 32]),

    h1("13", "Limits and next steps", "on"),
    table(["Not available yet", "What it needs"], [
        ("Proof that the rules work", "Several years of prices, then the past-data test and final exam"),
        ("Fresh ranks for all companies every day", "A paid price plan"),
        ("Reading a portfolio from a picture", "To be built. Until then, shares are typed in"),
        ("P/E ratio, profit and debt", "A source that allows this use"),
        ("A learning model", "Enough history to prove that it is better than the fixed rules"),
        ("Use by other people over the internet", "Permission for the prices, a server and email sending"),
    ], [42, 58]),

    h1("14", "From requirements to design"),
    p("Each group of requirements in the SRS, and where it is designed. Section 7.3 of the SRS lists every missing point."),
    table(["SRS group", "Design", "State"], [
        ("3.1 Accounts and sign-in", "Sections 5.1 and 9", "Built"),
        ("3.2 Data collection and checks", "Sections 5.2 and 10", "Built. The GitHub jobs are not switched on"),
        ("3.3 Ranking", "Sections 7.1 and 7.2", "Built"),
        ("3.4 Today", "Section 8", "Partly built"),
        ("3.5 Short-term plan", "Section 7.4", "Mostly built, not tested on past years"),
        ("3.6 Long-term plan", "Section 7.4", "Mostly built, not tested on past years"),
        ("3.7 My portfolio", "Section 5.3", "Mostly built. Pictures are not read"),
        ("3.8 News and market", "Sections 6.3 and 7.3", "Mostly built"),
        ("3.9 All shares and Companies", "Section 8", "Mostly built"),
        ("3.10 Track record and Model", "Section 7.7", "Partly built, waiting for years of prices"),
        ("3.11 System", "Section 10", "Built"),
        ("3.12 Dividends", "Section 7.5", "Built, not tested on past years"),
        ("3.13 3-month buying plan", "Section 7.6", "Built, not tested on past years"),
        ("6 Quality requirements", "Sections 9 to 12", "Partly checked"),
    ], [34, 30, 36]),
])


def build(pages):
    logo = (ROOT / "design/logo.svg").read_text(encoding="utf8")
    toc = "".join(f'<a href="#s{n}"><b>{n}</b>{t}<i>{pages.get(n, "")}</i></a>' for n, t in heads)
    SRC.write_text(
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{TITLE}</title><style>{CSS}</style></head><body>'
        f'<section class="cover">{logo}<div class="t">Software<br>Design<br>Document</div><p>StockExpert: a private share ranking and planning tool for the Pakistan Stock Exchange</p>'
        '<div class="meta">Version 1.0<br>28 December 2026<br>Written after development</div></section>'
        f'<section class="toc"><h1>Contents</h1>{toc}</section>{body}</body></html>',
        encoding="utf8", newline="\n",
    )  # fmt: skip
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        raw = Path(tmp) / "raw.pdf"
        subprocess.run(
            [EDGE, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/p", "--no-pdf-header-footer",
             "--generate-pdf-document-outline", f"--print-to-pdf={raw}", SRC.as_uri()],
            check=True, capture_output=True, timeout=90,
        )  # fmt: skip
        w = PdfWriter(clone_from=PdfReader(str(raw)))
    w.metadata = None
    w.add_metadata({"/Title": TITLE, "/Producer": "", "/Creator": ""})
    w.write(OUT)


build({})
doc = pdfium.PdfDocument(str(OUT))
found = {}
for i in range(2, len(doc)):
    lines = [re.sub(r"\s+", "", x) for x in doc[i].get_textpage().get_text_range().splitlines()]
    for n, t in heads:
        if n not in found and re.sub(r"\s+", "", n + t) in lines:
            found[n] = i + 1
assert len(found) == len(heads), found
doc.close()
build(found)
doc = pdfium.PdfDocument(str(OUT))
shots = Path(sys.argv[1])
shots.mkdir(exist_ok=True)
ims = [doc[i].render(scale=1.15).to_pil() for i in range(len(doc))]
w, h = ims[0].size
for s in range(0, len(ims), 6):
    sheet = Image.new("RGB", (w * 3, h * 2), "white")
    for k, im in enumerate(ims[s : s + 6]):
        sheet.paste(im, ((k % 3) * w, (k // 3) * h))
    sheet.save(shots / f"sheet{s // 6}.png")
print(len(doc), "pages")
