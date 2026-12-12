"""Morris County Tax Board owner search (mcweb1.co.morris.nj.us/MCTaxBoard).

Owner names are stored 'LAST, FIRST ...'. We search 'LAST, FIRST' across all
municipalities and keep rows whose owner text starts with that.
"""
import re
import requests
from bs4 import BeautifulSoup

URL = "https://mcweb1.co.morris.nj.us/MCTaxBoard/SearchTaxRecords.aspx"
P = "ctl00$TaxBoardContent$ctl05$"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0"
_DISTRICTS = {}


def _base():
    soup = BeautifulSoup(S.get(URL, timeout=60).text, "lxml")
    data = {i["name"]: i.get("value", "") for i in soup.find_all("input")
            if i.get("name") and i.get("type") in ("hidden", "text")}
    for sel in soup.find_all("select"):
        o = sel.find("option", selected=True) or sel.find("option")
        data[sel["name"]] = o.get("value")
        if sel["name"].endswith("OwnersDistrictDropDownList") and not _DISTRICTS:
            _DISTRICTS.update({o2.get("value"): o2.text.strip() for o2 in sel.find_all("option")})
    return data


def _parse(html):
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for tr in soup.find_all("tr"):
        c = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        if len(c) >= 6 and re.fullmatch(r"\d{1,2}", c[0]) and re.match(r"^\d", c[1]):
            rows.append(dict(district=c[0].zfill(2), block=c[1].rstrip(".").lstrip("0") or "0",
                             lot=c[2].rstrip(".").lstrip("0") or "0", qual=c[3],
                             location=c[4], owner=c[5]))
    pages = re.search(r"viewing page \d+ of (\d+)", soup.get_text(" "))
    return rows, int(pages.group(1)) if pages else 1, soup


def search(owner, year="2026T"):
    data = _base()
    data.update({P + "OwnerTaxYearDropDownList": year, P + "OwnersDistrictDropDownList": "00",
                 P + "OwnersNameTextBox": owner, P + "SearchOwnerButton": "Search"})
    html = S.post(URL, data=data, timeout=90).text
    rows, npages, soup = _parse(html)
    # Follow pager links (ASP.NET postbacks) for multi-page results
    for n in range(2, min(npages, 5) + 1):
        link = soup.find("a", string=re.compile(rf"^\s*Page {n}\s*$"))
        m = re.search(r"__doPostBack\('([^']+)','([^']*)'\)", link.get("href", "")) if link else None
        if not m:
            break
        d2 = {i["name"]: i.get("value", "") for i in soup.find_all("input")
              if i.get("name") and i.get("type") in ("hidden", "text")}
        for sel in soup.find_all("select"):
            o = sel.find("option", selected=True) or sel.find("option")
            d2[sel["name"]] = o.get("value")
        d2["__EVENTTARGET"], d2["__EVENTARGUMENT"] = m.group(1), m.group(2)
        more, _, soup = _parse(S.post(URL, data=d2, timeout=90).text)
        rows += more
    for r in rows:
        r["municipality"] = _DISTRICTS.get(r["district"], r["district"])
    return rows


def match_decedent(full_name):
    """Surrogate names are 'LAST FIRST [MIDDLE]'."""
    parts = full_name.upper().replace(",", " ").split()
    if len(parts) < 2:
        return []
    last, first = parts[0], parts[1]
    rows = search(f"{last}, {first}")
    hits = [r for r in rows if r["owner"].upper().startswith(f"{last}, ") and first in r["owner"].upper()]
    how = "owner name starts LAST, FIRST"
    if not hits:
        # Fallback: listed under spouse first, e.g. 'LABELL, JOHN & THERESA'
        rows = search(f"{last},")
        hits = [r for r in rows if r["owner"].upper().startswith(f"{last}, ")
                and re.search(rf"\b{re.escape(first)}\b", r["owner"].upper())]
        how = "first name appears with spouse on title"
    for r in hits:
        r["match_basis"] = how
        r["match_confidence"] = "likely" if len({(h['district'], h['location']) for h in hits}) == 1 else "possible"
    return hits
