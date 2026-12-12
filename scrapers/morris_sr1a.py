"""Morris County Tax Board SR1A (deed/sale) search by block and lot.

Every recorded NJ deed transfer files an SR1A. Searching the matched lot for the
current year shows whether it sold or transferred after the date of death.
"""
import re, requests
from bs4 import BeautifulSoup

URL = "https://mcweb1.co.morris.nj.us/MCTaxBoard/SearchSR1A.aspx"
P = "ctl00$TaxBoardContent$ctl07$"
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"


def _base():
    soup = BeautifulSoup(S.get(URL, timeout=60).text, "lxml")
    data = {i["name"]: i.get("value", "") for i in soup.find_all("input")
            if i.get("name") and i.get("type") in ("hidden", "text")}
    for sel in soup.find_all("select"):
        o = sel.find("option", selected=True) or sel.find("option")
        data[sel["name"]] = o.get("value")
    return data


def search(district, block, lot, year="2026"):
    d = _base()
    d.update({P + "BlockTaxYearDropDownList": year, P + "BlockDistrictDropDownList": district.zfill(2),
              P + "BlockTextBox": block, P + "LotTextBox": lot, P + "SearchBlockButton": "Search By Block and Lot"})
    soup = BeautifulSoup(S.post(URL, data=d, timeout=90).text, "lxml")
    heads, rows = None, []
    for tr in soup.find_all("tr"):
        c = [x.get_text(" ", strip=True) for x in tr.find_all(["td", "th"], recursive=False)]
        if "Grantor Name" in c and "Sales Price" in c:
            heads = c; continue
        if heads and len(c) >= 8 and re.fullmatch(r"\d{4}", c[0] or ""):
            r = dict(zip(heads, c))
            rows.append(dict(year=r.get("Year"), block=r.get("Block", "").rstrip(".").lstrip("0"),
                             lot=r.get("Lot", "").rstrip(".").lstrip("0"), qual=r.get("Qual Cd", ""),
                             grantor=r.get("Grantor Name", ""), grantee=r.get("Grantee Name", ""),
                             location=r.get("Property Location", ""), price=r.get("Sales Price", "")))
    return rows, soup


if __name__ == "__main__":
    import sys
    rows, soup = search(*sys.argv[1:4])
    print(rows[:5])
    if not rows:
        t = soup.get_text(" | ", strip=True); k = t.find("Search Results"); print(t[k:k+1500] if k >= 0 else t[-1500:])


def _post_detail(soup, i):
    d2 = {x["name"]: x.get("value", "") for x in soup.find_all("input")
          if x.get("name") and x.get("type") in ("hidden", "text")}
    for sel in soup.find_all("select"):
        o = sel.find("option", selected=True) or sel.find("option")
        d2[sel["name"]] = o.get("value")
    d2["__EVENTTARGET"], d2["__EVENTARGUMENT"] = "ctl00$TaxBoardContent$SearchGridView", f"Detail${i}"
    t = BeautifulSoup(S.post(URL, data=d2, timeout=90).text, "lxml").get_text(" | ", strip=True)
    g = lambda lab: (re.search(rf"\| {lab} \| ([^|]*?) \|", t) or [None, ""])[1].strip()
    return dict(deed_date=g("Deed Date"), recorded=g("Date Recorded"), price=g("Sales Price"),
                grantor=g("Grantor Name"), grantee=g("Grantee Name"))


def sales(district, block, lot, year="2026"):
    """2026 SR1A transfers on one lot, with deed date / grantor from the detail view."""
    rows, soup = search(district, block, lot, year)
    out = []
    for i, r in enumerate(rows[:4]):
        try:
            r.update(_post_detail(soup, i))
        except Exception:
            pass
        out.append(r)
        if i + 1 < len(rows):
            _, soup = search(district, block, lot, year)
    return out
