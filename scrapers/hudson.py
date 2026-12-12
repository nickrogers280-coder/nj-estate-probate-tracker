"""Hudson County Surrogate index (hudsonsurrogate.org), behind a browser check, so we
use headless Chrome. The free-text search matches any field, so searching the year
(e.g. '2026') returns every case with a 2026 issued/death date on one page; we then
filter to the window. NOTE: Hudson hides cases that are still open.
"""
import asyncio, csv, sys, datetime as dt
from playwright.async_api import async_playwright

URL = "https://www.hudsonsurrogate.org/index-search/?search_criteria="
COLS = ["docket", "first_name", "last_name", "case_type", "issued", "dod", "town"]
CHROME = "/usr/bin/google-chrome"


def _d(s):
    try:
        return dt.datetime.strptime(s, "%m/%d/%Y").date()
    except ValueError:
        return None


async def fetch(term):
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        pg = await b.new_page()
        rows = []
        for attempt in range(4):
            await pg.goto(URL + term, timeout=90000)
            try:
                await pg.wait_for_selector("text=Search Results", timeout=30000)
            except Exception:
                pass
            await pg.wait_for_timeout(3000 + attempt * 3000)
            rows = await pg.eval_on_selector_all(
                "table tr", "els=>els.map(e=>[...e.cells].map(c=>c.innerText.trim()))")
            if sum(1 for r in rows if len(r) >= 7) > 10:
                break
        print(f"Hudson '{term}': {len(rows)} table rows")
        await b.close()
    return [dict(zip(COLS, r[:7])) for r in rows if len(r) >= 7 and r[0][:1].isdigit()]


def run(since, until, out="data/hudson_raw.csv"):
    years = sorted({since.year, until.year})
    rows = []
    for y in years:
        rows += asyncio.run(fetch(str(y)))
    keep, seen = [], set()
    for r in rows:
        iss, dod = _d(r["issued"]), _d(r["dod"])
        hit = (iss and since <= iss <= until) or (dod and since <= dod <= until)
        k = (r["docket"], r["case_type"], r["last_name"], r["first_name"])
        if hit and k not in seen:
            seen.add(k); keep.append(r)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader(); w.writerows(keep)
    print("Hudson", len(keep), "rows ->", out)


if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    today = dt.date.today()
    run(today - dt.timedelta(days=days), today)
