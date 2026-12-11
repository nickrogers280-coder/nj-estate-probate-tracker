"""Middlesex County Surrogate estate index scraper.

The Bluestone search accepts '%' as a last-name wildcard and an exact Death Date
(the 'to_date' box), so we query one date of death at a time.
"""
import csv, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
from bs4 import BeautifulSoup

URL = "https://surrogatesearch.co.middlesex.nj.us/SurrogateSearch/default.aspx"
P = "ctl00$ContentPlaceHolder1$ASPxSplitterDefaultMain$"
COLS = ["name", "case_type", "town", "docket", "issued", "dod", "dob"]


def form_fields(soup):
    form = soup.find("form")
    data = {}
    for el in form.find_all(["input", "select", "textarea"]):
        n = el.get("name")
        if not n or el.get("type") in ("submit", "button", "image"):
            continue
        data[n] = el.get("value", "")
    return data


def parse_rows(soup):
    out = []
    for tr in soup.select("tr[id*=DXDataRow]"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        cells = cells[-7:]
        if len(cells) == 7:
            out.append(dict(zip(COLS, cells)))
    return out


def _search(name_pat, dod):
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    soup = BeautifulSoup(s.get(URL, timeout=60).text, "lxml")
    data = form_fields(soup)
    data[P + "ASPxTextBox_search_entry"] = name_pat
    data[P + "ASPxTextBox_to_date"] = dod
    btn = soup.select_one("input[id$=ASPxButton_search_I]")
    data[btn["name"]] = btn.get("value", "Search")
    soup2 = BeautifulSoup(s.post(URL, data=data, timeout=60).text, "lxml")
    import re as _re
    m = _re.search(r"Page \d+ of (\d+) \((\d+) items\)", soup2.get_text(" "))
    total = int(m.group(2)) if m else None
    return parse_rows(soup2), total


def query_dod(dod, prefix=""):
    """Return all rows for a date of death; splits by last-name prefix when results page."""
    rows, total = _search(prefix + "%", dod)
    note = ""
    if total and total > len(rows):
        rows = []
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            _, sub, _n = query_dod(dod, prefix + ch)
            rows += sub
        note = f"split {prefix or 'all'}: expected {total}, got {len(rows)}"
    for r in rows:
        r["query_dod"] = dod
    return dod, rows, note


def main(days=180, end=None, out="data/middlesex_raw.csv"):
    end = end or dt.date.today()
    dates = [(end - dt.timedelta(days=i)).strftime("%m/%d/%Y") for i in range(days)]
    allrows, notes = [], []
    with ThreadPoolExecutor(4) as ex:
        for dod, rows, pg in ex.map(query_dod, dates):
            allrows += rows
            if pg:
                notes.append(f"{dod}: {pg} -> got {len(rows)}")
    seen, uniq = set(), []
    for r in allrows:
        k = (r["docket"], r["name"], r["case_type"])
        if k not in seen:
            seen.add(k); uniq.append(r)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS + ["query_dod"])
        w.writeheader(); w.writerows(uniq)
    print(len(uniq), "rows ->", out)
    print("\n".join(notes))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 180)
