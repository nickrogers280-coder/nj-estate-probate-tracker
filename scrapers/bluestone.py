"""Bluestone Surrogate search scraper (Middlesex, Morris).

Both counties run the same ASP.NET/DevExpress app. We fill the form like a browser:
last name '%' (wildcard) plus a date filter, and split by last-name prefix when the
grid pages (15 rows per page).
"""
import csv, re, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests
from bs4 import BeautifulSoup

COUNTIES = {
    # Middlesex: 'to_date' box is an exact Date of Death
    "Middlesex": dict(url="https://surrogatesearch.co.middlesex.nj.us/SurrogateSearch/default.aspx",
                      prefix="ctl00$ContentPlaceHolder1$ASPxSplitterDefaultMain$", mode="dod"),
    # Morris: 'from_date'/'to_date' are an Issued date range
    "Morris": dict(url="https://suwebbluestone.co.morris.nj.us/morrisprobate/",
                   prefix="ctl00$ContentPlaceHolder1$ASPxSplitter1$", mode="issued"),
}


def _fields(soup):
    data = {}
    for el in soup.find("form").find_all(["input", "select", "textarea"]):
        n = el.get("name")
        if n and el.get("type") not in ("submit", "button", "image"):
            data[n] = el.get("value", "")
    return data


def _headers(soup):
    hdr = soup.select_one("tr[id*=DXHeadersRow]")
    if not hdr:
        return None
    return [td.get_text(" ", strip=True) for td in hdr.find_all("td", recursive=False)]


def _rows(soup):
    heads = _headers(soup)
    out = []
    for tr in soup.select("tr[id*=DXDataRow]"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        a = tr.find("a", href=re.compile(r"case_detail", re.I))
        if heads and len(heads) == len(cells):
            row = {h or f"c{i}": v for i, (h, v) in enumerate(zip(heads, cells))}
        else:
            row = {f"c{i}": v for i, v in enumerate(cells)}
        row["detail"] = a["href"] if a else ""
        out.append(row)
    return out


def _search(cfg, name_pat, d1, d2):
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    soup = BeautifulSoup(s.get(cfg["url"], timeout=60).text, "lxml")
    data = _fields(soup)
    P = cfg["prefix"]
    data[P + "ASPxTextBox_search_entry"] = name_pat
    if cfg["mode"] == "dod":
        data[P + "ASPxTextBox_to_date"] = d1
    else:
        data[P + "ASPxTextBox_from_date"] = d1
        data[P + "ASPxTextBox_to_date"] = d2
    btn = soup.select_one("input[id$=ASPxButton_search_I]")
    data[btn["name"]] = btn.get("value", "Search")
    soup2 = BeautifulSoup(s.post(cfg["url"], data=data, timeout=90).text, "lxml")
    m = re.search(r"Page \d+ of \d+ \((\d+) items\)", soup2.get_text(" "))
    return _rows(soup2), (int(m.group(1)) if m else None)


def query(cfg, d1, d2=None, prefix=""):
    rows, total = _search(cfg, prefix + "%", d1, d2 or d1)
    if total and total > len(rows):
        rows = []
        for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            rows += query(cfg, d1, d2, prefix + ch)[0]
    return rows, total


def run(county, start, end, out):
    cfg = COUNTIES[county]
    days = [(start + dt.timedelta(days=i)) for i in range((end - start).days + 1)]
    fmt = lambda d: d.strftime("%m/%d/%Y")

    def one(d):
        rows, _ = query(cfg, fmt(d))
        for r in rows:
            r["_query_date"] = fmt(d)
        return rows

    allrows = []
    with ThreadPoolExecutor(4) as ex:
        for rows in ex.map(one, days):
            allrows += rows
    keys = []
    for r in allrows:
        for k in r:
            if k not in keys:
                keys.append(k)
    seen, uniq = set(), []
    for r in allrows:
        k = tuple(sorted(r.items()))
        if k not in seen:
            seen.add(k); uniq.append(r)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader(); w.writerows(uniq)
    print(county, len(uniq), "rows ->", out)
    return uniq


if __name__ == "__main__":
    county = sys.argv[1]
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 90
    end = dt.date.today()
    run(county, end - dt.timedelta(days=days), end, f"data/{county.lower()}_raw.csv")
