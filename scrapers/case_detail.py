"""Read a Bluestone (Middlesex / Morris) Surrogate case detail page.

Returns the decedent's listed address and town, the fiduciaries (executor /
administrator) with their relation, and the attorney when one is entered.
"""
import re, requests
from bs4 import BeautifulSoup

S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"
BASE = {"Middlesex": "https://surrogatesearch.co.middlesex.nj.us/SurrogateSearch/",
        "Morris": "https://suwebbluestone.co.morris.nj.us/morrisprobate/"}


def _label_value(soup, label):
    """Value of the input that follows a caption like 'Attorney:'."""
    for cap in soup.find_all(string=re.compile(rf"^\s*{label}\s*:?\s*$", re.I)):
        node = cap.parent
        for _ in range(6):
            node = node.find_next()
            if node is None:
                break
            if node.name == "input" and node.get("type") != "hidden":
                return (node.get("value") or "").strip()
    return ""


def fetch(county, href):
    url = requests.compat.urljoin(BASE[county], href)
    soup = BeautifulSoup(S.get(url, timeout=60).text, "lxml")
    out = dict(detail_url=url, address=_label_value(soup, "Address"), city=_label_value(soup, "City"),
               zip=_label_value(soup, "Zip"), attorney=_label_value(soup, "Attorney"), parties=[])
    # Middlesex: a Parties grid with Name / Type / Relation / Status
    for tr in soup.select("tr[id*=DXDataRow]"):
        c = [td.get_text(" ", strip=True) for td in tr.find_all("td", recursive=False)]
        c = [x for x in c if x]
        if len(c) >= 2 and re.search(r"(?i)executor|executrix|administrat|trustee|legatee|heir|guardian|fiduciar|attorney", " ".join(c[1:3])):
            out["parties"].append(dict(name=c[0], role=c[1], relation=c[2] if len(c) > 2 else ""))
    # Morris: 'Fiduciaries' section lists names only
    if not out["parties"]:
        t = soup.get_text(" | ", strip=True)
        m = re.search(r"Fiduciaries \| (.+?) \| Loading", t)
        if m:
            for n in m.group(1).split(" | "):
                if re.search(r"[A-Za-z]{2}", n) and not re.search(r"(?i)name|type|relation|no data", n):
                    out["parties"].append(dict(name=n.strip(), role="Fiduciary", relation=""))
    return out


if __name__ == "__main__":
    import json
    print(json.dumps(fetch("Middlesex", "WebPages/web_case_detail_middlesex.aspx?Q_PK_ID=5407850"), indent=1))
    print(json.dumps(fetch("Morris", "WebPages/web_case_detail_morris.aspx?Q_PK_ID=5215250"), indent=1))
