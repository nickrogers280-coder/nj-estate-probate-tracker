"""Burlington County Surrogate record search (DevExpress grid driven by callbacks).

Uses headless Chrome (Playwright): type a Death Date, press Enter, read the grid,
and click through pages if needed.
"""
import asyncio, csv, re, sys, datetime as dt
from playwright.async_api import async_playwright

URL = "https://bcnj.co.burlington.nj.us/Views/SurrogateSearch/"
DOD = "#MainContent_bsflCriteria_bstxtDeathDate_I"
COLS = ["id", "name", "last_name", "first_name", "suffix", "docket", "city", "dod"]
CHROME = "/usr/bin/google-chrome"


async def grid_rows(pg):
    return await pg.eval_on_selector_all(
        "tr[id*=DXDataRow]",
        "els=>els.map(e=>[...e.querySelectorAll('td')].map(td=>td.innerText.trim()))")


async def one_date(pg, d):
    await pg.fill(DOD, "")
    await pg.fill(DOD, d)
    await pg.keyboard.press("Enter")
    await pg.wait_for_timeout(3500)
    try:
        await pg.wait_for_load_state("networkidle", timeout=10000)
    except Exception:
        pass
    out = []
    for _ in range(50):
        out += await grid_rows(pg)
        txt = await pg.inner_text("body")
        m = re.search(r"Page (\d+) of (\d+)", txt)
        if not m or m.group(1) == m.group(2):
            break
        nxt = pg.locator("[class*=dxp-button]:has-text('Next'), a.dxp-button[aria-label*=Next], [aria-label='Next']").first
        if await nxt.count() == 0:
            break
        await nxt.click()
        await pg.wait_for_timeout(2000)
    m = re.search(r"\((\d+) items\)", await pg.inner_text("body"))
    expected = int(m.group(1)) if m else None
    rows = []
    for c in out:
        # Grid cells: [.., ID, Name, Last, First, Suffix, Docket, City, Death Date, ..]
        # Anchor on the docket (8 digits) so blank cells don't shift columns.
        idx = next((i for i, x in enumerate(c) if re.fullmatch(r"\d{8}", x)), None)
        if idx is None or idx < 5 or idx + 2 >= len(c):
            continue
        rows.append(dict(id=c[idx-5], name=c[idx-4], last_name=c[idx-3], first_name=c[idx-2],
                         suffix=c[idx-1], docket=c[idx], city=c[idx+1], dod=c[idx+2]))
    print(d, "expected", expected, "got", len(rows), flush=True)
    return rows


async def run(start, end, out="data/burlington_raw.csv"):
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        pg = await b.new_page()
        await pg.goto(URL, timeout=90000)
        allrows, d = [], start
        while d <= end:
            ds = d.strftime("%m/%d/%Y")
            try:
                rows = await one_date(pg, ds)
            except Exception as e:  # reload and retry once
                await pg.goto(URL, timeout=90000)
                rows = await one_date(pg, ds)
            allrows += rows
            d += dt.timedelta(days=1)
        await b.close()
    seen, uniq = set(), []
    for r in allrows:
        k = (r["docket"], r["name"])
        if k not in seen:
            seen.add(k); uniq.append(r)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader(); w.writerows(uniq)
    print("Burlington", len(uniq), "rows ->", out)


if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 180
    end = dt.date.today()
    asyncio.run(run(end - dt.timedelta(days=days), end))
