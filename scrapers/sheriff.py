"""County sheriff foreclosure sale listings (salesweb.civilview.com).

One page per county lists every scheduled sale: sheriff #, sale date, plaintiff,
defendant(s) and property address. Used to flag estate properties headed to sale.
"""
import csv, re, sys
import requests
from bs4 import BeautifulSoup

BASE = "https://salesweb.civilview.com"
IDS = {"Morris": 9, "Middlesex": 73, "Monmouth": 8, "Camden": 1, "Hudson": 10, "Burlington": 3}


def county(name):
    h = requests.get(f"{BASE}/Sales/SalesSearch", params={"countyId": IDS[name]},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=60).text
    t = BeautifulSoup(h, "lxml").find_all("table")
    out = []
    if len(t) < 2:
        return out
    for tr in t[1].find_all("tr")[1:]:
        td = [re.sub(r"\s+", " ", x.get_text(" ", strip=True)) for x in tr.find_all("td")]
        a = tr.find("a", href=True)
        if len(td) >= 6:
            out.append(dict(county=name, sheriff_no=td[1], sale_date=td[2], plaintiff=td[3],
                            defendant=td[4], address=td[5], url=BASE + a["href"] if a else ""))
    return out


if __name__ == "__main__":
    rows = []
    for c in IDS:
        r = county(c); print(c, len(r)); rows += r
    with open("data/sheriff_raw.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
