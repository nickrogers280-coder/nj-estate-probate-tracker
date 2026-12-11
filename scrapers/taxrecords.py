"""Owner-name -> block/lot lookup on county tax board assessment search sites.

Uses each county's own published entry link (from that county's Board of Taxation page).
The search form is loaded from the entry link and submitted as the browser would.
"""
import re
import requests
from bs4 import BeautifulSoup

# Official entry links, as published on each county Board of Taxation page (2026-12).
ENTRY = {
    "Middlesex": "https://taxrecords-nj.com/pub/cgi/prc6.cgi?district=1201&ms_user=ctb12",
    "Hudson": "https://taxrecords-nj.com/pub/cgi/prc6.cgi?district=0901&ms_user=ctb09",
    "Burlington": "https://taxrecords-nj.com/pub/cgi/prc6.cgi?district=0300&ms_user=ctb03",
    # Monmouth (tax1.co.monmouth.nj.us) uses the same software; add once the county's
    # own published entry link is confirmed. Camden uses taxdatahub.com (different site).
}

_session = requests.Session()
_session.headers["User-Agent"] = "Mozilla/5.0"
_forms = {}


def _form(county):
    """Load and cache the search form (fields + district name->code map)."""
    if county not in _forms:
        url = ENTRY[county]
        soup = BeautifulSoup(_session.get(url, timeout=60).text, "lxml")
        form = soup.find("form")
        fields = {}
        for el in form.find_all(["input", "select"]):
            n = el.get("name")
            if not n or el.get("type") in ("submit", "reset"):
                continue
            if el.name == "select":
                opt = el.find("option", selected=True) or el.find("option")
                fields[n] = opt.get("value", opt.text) if opt else ""
            else:
                fields[n] = el.get("value", "")
        dsel = form.find("select", attrs={"name": "district"})
        districts = {o.text.strip().upper(): o.get("value") for o in dsel.find_all("option")}
        action = requests.compat.urljoin(url, form.get("action") or "inf.cgi")
        _forms[county] = (action, fields, districts)
    return _forms[county]


def district_code(county, town):
    """Match a Surrogate 'town' string (e.g. 'North Brunswick Township') to a district code."""
    _, _, districts = _form(county)
    t = re.sub(r"\b(TOWNSHIP|TWP|BOROUGH|BORO|CITY|TOWN|OF)\b", "", town.upper()).strip()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return None
    for name, code in districts.items():
        if name == t or name.startswith(t) or t.startswith(name):
            return code
    return None


def search_owner(county, district, owner):
    """Return list of dicts: block, lot, qual, class, location, owner."""
    action, fields, _ = _form(county)
    data = dict(fields)
    data.update({"district": district, "owner": owner, "p_loc": "", "block": "",
                 "lot": "", "qual": "", "ms_ln": "1000", "out_type": "1"})
    if district:
        data["select_cc"] = district[:2] + "00"
    html = _session.post(action, data=data, timeout=60).text
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
        cells = [c for c in cells if c != "More Info"]
        if len(cells) >= 6 and re.match(r"^[\d.]+$", cells[0] or ""):
            rows.append(dict(block=cells[0], lot=cells[1], qual=cells[2],
                             prop_class=cells[3], location=cells[4], owner=cells[5]))
    return rows


def match_decedent(county, town, full_name):
    """Surrogate names are 'Last First [Middle]'. Search 'LAST FIRST' in the decedent's town,
    then keep rows whose owner text contains both last and first name."""
    parts = full_name.upper().replace(",", " ").split()
    if len(parts) < 2:
        return []
    last, first = parts[0], parts[1]
    code = district_code(county, town)
    if not code:
        return []
    rows = search_owner(county, code, f"{last} {first}")
    if not rows:
        rows = search_owner(county, code, last)
    hits = [r for r in rows if last in r["owner"].upper() and first in r["owner"].upper()]
    for r in hits:
        r["district"] = code
    return hits
