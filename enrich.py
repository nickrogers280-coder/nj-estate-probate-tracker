"""Add deal signals to site/data.json after build_data.py.

- Morris: 2026 SR1A (recorded deed) on each matched lot -> sold/transferred check,
  and the tax board record -> zoning, building sq ft, owner mailing address.
- All counties: sheriff foreclosure sale listings matched by address or by name.
Results are cached in data/ so reruns only fetch new lots.
"""
import csv, json, os, re, sys, time, random, datetime as dt
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "scrapers")
import morris_sr1a, morris_tax
from bs4 import BeautifulSoup

D = json.load(open("site/data.json"))
cases = D["cases"]


def load(p):
    return json.load(open(p)) if os.path.exists(p) else {}


def save(o, p):
    json.dump(o, open(p, "w"))


def pdate(s):
    for f in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return dt.datetime.strptime(s.strip(), f).date()
        except Exception:
            pass
    return None


# ---------------------------------------------------------------- Morris SR1A
SR = load("data/sr1a_cache.json")
TD = load("data/morris_taxdetail.json")
DIST = {}  # Morris tax board 2-digit district by town name
morris_tax._base()
for k, v in morris_tax._DISTRICTS.items():
    DIST[re.sub(r"[^A-Z]", "", v.upper())] = k


def mdist(muni):
    return DIST.get(re.sub(r"[^A-Z]", "", (muni or "").upper()))


def taxdetail(dist, block, lot):
    P = "ctl00$TaxBoardContent$ctl07$"
    soup = BeautifulSoup(morris_tax.S.get(morris_tax.URL, timeout=60).text, "lxml")
    d = {i["name"]: i.get("value", "") for i in soup.find_all("input") if i.get("name") and i.get("type") in ("hidden", "text")}
    for sel in soup.find_all("select"):
        o = sel.find("option", selected=True) or sel.find("option"); d[sel["name"]] = o.get("value")
    names = {re.sub(r".*\$", "", k): k for k in d}
    pre = names.get("BlockTextBox", "").replace("BlockTextBox", "")
    btn = next((i["name"] for i in soup.find_all("input") if i.get("name", "").endswith("SearchBlockButton")), None)
    if not pre or not btn:
        return {}
    d.update({pre + "BlockTaxYearDropDownList": "2026T", pre + "BlockDistrictDropDownList": dist,
              pre + "BlockTextBox": block, pre + "LotTextBox": lot, btn: "Search"})
    s2 = BeautifulSoup(morris_tax.S.post(morris_tax.URL, data=d, timeout=90).text, "lxml")
    d2 = {i["name"]: i.get("value", "") for i in s2.find_all("input") if i.get("name") and i.get("type") in ("hidden", "text")}
    for sel in s2.find_all("select"):
        o = sel.find("option", selected=True) or sel.find("option"); d2[sel["name"]] = o.get("value")
    d2["__EVENTTARGET"], d2["__EVENTARGUMENT"] = "ctl00$TaxBoardContent$SearchGridView", "Detail$0"
    t = BeautifulSoup(morris_tax.S.post(morris_tax.URL, data=d2, timeout=90).text, "lxml").get_text(" | ", strip=True)
    g = lambda lab: (re.search(rf"\| {lab} \| ([^|]*?) \|", t) or [None, ""])[1].strip()
    return dict(zoning=g("Zoning"), sqft=g("Building Square Feet"), mail_street=g("Owner's Street"),
                mail_city=g("Owner's City, State"), deed_date=g("Deed Date"), sale_price=g("Sales Price"),
                owner=g("Owner's Name"))


jobs = []
for c in cases:
    if c["county"] != "Morris":
        continue
    for p in c["parcels"]:
        dist = mdist(p["muni"])
        if not dist:
            continue
        k = f"{dist}|{p['block']}|{p['lot']}"
        p["_mk"] = k
        if k not in SR or k not in TD:
            jobs.append((dist, p["block"], p["lot"], k))
jobs = list({j[3]: j for j in jobs}.values())
print("Morris lots to check:", len(jobs))


def one(j):
    dist, b, l, k = j
    time.sleep(0.4 + random.random() * 0.6)
    out = {}
    try:
        if k not in SR:
            out["sr"] = morris_sr1a.sales(dist, b, l)
        if k not in TD:
            out["td"] = taxdetail(dist, b, l)
    except Exception as e:
        out["err"] = str(e)
    return k, out


n = 0
with ThreadPoolExecutor(2) as ex:
    for k, o in ex.map(one, jobs):
        if "sr" in o: SR[k] = o["sr"]
        if "td" in o: TD[k] = o["td"]
        n += 1
        if n % 25 == 0:
            save(SR, "data/sr1a_cache.json"); save(TD, "data/morris_taxdetail.json"); print(n, flush=True)
save(SR, "data/sr1a_cache.json"); save(TD, "data/morris_taxdetail.json")

for c in cases:
    dod = pdate(c.get("dod") or "")
    for p in c["parcels"]:
        k = p.pop("_mk", None)
        if not k:
            continue
        td = TD.get(k) or {}
        for f in ("zoning", "sqft", "mail_street", "mail_city"):
            if td.get(f):
                p[f] = td[f]
        sales = []
        nb = lambda x: str(x or "").strip().rstrip(".").lstrip("0") or "0"
        sur = (c["name"].split() or [""])[0].upper()
        for s in SR.get(k) or []:
            if nb(s.get("block")) != nb(p["block"]) or nb(s.get("lot")) != nb(p["lot"]) or (s.get("qual") or "").upper() != (p.get("qual") or "").upper():
                continue
            if sur and sur in (s.get("grantee") or "").upper():
                continue  # the decedent (or a same-name person) was the buyer, not the seller
            dd = pdate(s.get("deed_date") or "")
            sales.append(dict(deed=s.get("deed_date"), rec=s.get("recorded"), price=s.get("price"),
                              grantor=s.get("grantor"), grantee=s.get("grantee"),
                              after=bool(dd and dod and dd >= dod)))
        p["sr1a"] = sales
        p["sr1a_checked"] = dt.date.today().isoformat()

# ---------------------------------------------------------------- sheriff sales
SH = list(csv.DictReader(open("data/sheriff_raw.csv"))) if os.path.exists("data/sheriff_raw.csv") else []


def akey(addr):
    a = re.sub(r"[^A-Z0-9 ]", " ", (addr or "").upper())
    m = re.match(r"\s*0*(\d+)[A-Z]?\s+(?:[NSEW]\s+|NORTH\s+|SOUTH\s+|EAST\s+|WEST\s+)?([A-Z0-9]+)", a)
    return (m.group(1), m.group(2)) if m else None


by_addr = {}
for s in SH:
    k = akey(s["address"])
    if k:
        by_addr.setdefault((s["county"],) + k, []).append(s)
hits = 0
for c in cases:
    found = {}
    for p in c["parcels"]:
        k = akey(p.get("addr"))
        for s in by_addr.get((c["county"],) + k, []) if k else []:
            town = re.sub(r"\s+(TWP|TOWNSHIP|BORO|BOROUGH|CITY|TOWN)\b.*", "", (p.get("muni") or "").upper())[:6]
            if town and town not in s["address"].upper().replace(" ", "")[:200] and town.replace(" ", "") not in s["address"].upper().replace(" ", ""):
                continue
            found[s["sheriff_no"]] = dict(no=s["sheriff_no"], date=s["sale_date"], plaintiff=s["plaintiff"][:120],
                                          address=s["address"], url=s["url"], how="address")
    last, first = (c["name"].upper().split() + [""])[:2]
    if len(last) > 2 and first:
        for s in SH:
            if s["county"] == c["county"] and re.search(rf"\b{re.escape(first)}\b[^;,]*\b{re.escape(last)}\b|\b{re.escape(last)}\b,?\s+{re.escape(first)}\b", s["defendant"].upper()):
                found.setdefault(s["sheriff_no"], dict(no=s["sheriff_no"], date=s["sale_date"], plaintiff=s["plaintiff"][:120],
                                                       address=s["address"], url=s["url"], how="defendant name"))
    if found:
        c["sheriff"] = list(found.values()); hits += 1
print("estates with a sheriff sale match:", hits)
D["sheriff_checked"] = dt.date.today().isoformat()
json.dump(D, open("site/data.json", "w"), separators=(",", ":"))
