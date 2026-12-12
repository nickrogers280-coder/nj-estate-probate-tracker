"""Camden County Surrogate (surrogate.simande.com) scraper.

The search is a plain GET form. Docket numbers are YYYY-NNNN and run in sequence,
so we pull every docket starting with a given prefix (e.g. '2026-2'), page by page.
"""
import csv, re, sys, datetime as dt
import requests
from bs4 import BeautifulSoup

BASE = "https://surrogate.simande.com/"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0"
COLS = ["last_name", "first_name", "docket", "case_type", "date_of_letters", "info_url"]


def page(docket_prefix, n):
    params = dict(utf8="✓", case_type="", first_name="", last_name="",
                  docket_number=docket_prefix, commit="Search", page=n)
    soup = BeautifulSoup(S.get(BASE, params=params, timeout=60).text, "lxml")
    rows = []
    for tr in soup.find_all("tr")[1:]:
        tds = tr.find_all("td")
        if len(tds) >= 5:
            a = tr.find("a", href=True)
            vals = [td.get_text(" ", strip=True) for td in tds[:5]]
            rows.append(dict(zip(COLS, vals + [requests.compat.urljoin(BASE, a["href"]) if a else ""])))
    has_next = any(f"page={n+1}" in a["href"] for a in soup.find_all("a", href=True))
    return rows, has_next


def by_prefix(prefix):
    out, n = [], 1
    while True:
        rows, nxt = page(prefix, n)
        out += rows
        if not nxt or not rows:
            break
        n += 1
    return out


def run(prefixes, since, out="data/camden_raw.csv"):
    rows = []
    for p in prefixes:
        rows += by_prefix(p)
    seen, keep = set(), []
    for r in rows:
        if r["docket"] in seen or not r["docket"].startswith(prefixes[0][:5]):
            continue
        seen.add(r["docket"])
        try:
            d = dt.datetime.strptime(r["date_of_letters"], "%m/%d/%Y").date()
        except ValueError:
            d = None
        if d is None or d >= since:
            keep.append(r)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader(); w.writerows(keep)
    print("Camden", len(keep), "rows ->", out)
    return keep


if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    year = dt.date.today().year
    run([f"{year}-2", f"{year}-19", f"{year}-18"], dt.date.today() - dt.timedelta(days=days))
