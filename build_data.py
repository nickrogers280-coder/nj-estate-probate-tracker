"""Combine estate cases + matched parcels into site/data.json for the map."""
import csv, json, re, datetime as dt, os
from concurrent.futures import ThreadPoolExecutor
import scrapers.parcels as parcels

CUT = dt.date(2026, 9, 12)
SKIP = re.compile(r"guardian|caveat|adoption|minor|incapacit|conservator|medical records|"
                  r"ad prosequendum|order to|apple order|produce will", re.I)


def d(s):
    for fmt in ("%m/%d/%Y",):
        try:
            return dt.datetime.strptime((s or "").strip(), fmt).date()
        except ValueError:
            pass
    return None


def recent(*ds):
    return any(x and x >= CUT for x in map(d, ds))


def title(n):
    return " ".join(w.capitalize() for w in re.sub(r"\s+", " ", n.replace(",", " ")).split())


def pick(r, *names):
    for k, v in r.items():
        kk = re.sub(r"[^a-z]", "", (k or "").lower())
        if any(kk == n for n in names):
            return v or ""
    return ""


cases = []
mx_src = "data/middlesex_list.csv" if os.path.exists("data/middlesex_list.csv") else "data/middlesex_raw.csv"
for r in csv.DictReader(open(mx_src)):
    name, ctype = pick(r, "name", "fullname", "decedent"), pick(r, "casetype", "type", "casedesc")
    issued, dod = pick(r, "issued", "dateissued", "filed"), pick(r, "dod", "dateofdeath", "death", "deathdate")
    if SKIP.search(ctype) or not recent(issued, dod):
        continue
    cases.append(dict(county="Middlesex", name=title(name), type=ctype, docket=pick(r, "docket", "docketnumber", "instrnum"),
                      issued=issued, dod=dod, town=pick(r, "town", "township", "municipality", "city"), detail=r.get("detail", "")))
mo_src = "data/morris_list.csv" if os.path.exists("data/morris_list.csv") else "data/morris_raw.csv"
for r in csv.DictReader(open(mo_src)):
    if SKIP.search(r.get("Case Desc", "")) or not recent(r.get("Issued"), r.get("Filed"), r.get("DOD")):
        continue
    cases.append(dict(county="Morris", name=title(r["Name"]), type=r["Case Desc"], docket=r["Docket"],
                      issued=r["Issued"] or r["Filed"], dod=r["DOD"], town="", detail=r.get("detail", "")))
for r in csv.DictReader(open("data/camden_raw.csv")):
    if SKIP.search(r["case_type"]) or not recent(r["date_of_letters"]):
        continue
    t = r["case_type"].split(" - ")[-1].title()
    cases.append(dict(county="Camden", name=title(f"{r['last_name']} {r['first_name']}"), type=t,
                      docket=r["docket"], issued=r["date_of_letters"], dod="", town=""))
for r in csv.DictReader(open("data/burlington_raw.csv")):
    dod = d(r["dod"])
    if not dod or dod < CUT - dt.timedelta(days=60):
        continue
    cases.append(dict(county="Burlington", name=title(f"{r['last_name']} {r['first_name']}"), type="Estate",
                      docket=r["docket"], issued="", dod=dod.strftime("%m/%d/%Y"), town=r["city"].title()))
if os.path.exists("data/hudson_raw.csv"):
    for r in csv.DictReader(open("data/hudson_raw.csv")):
        if SKIP.search(r["type"]) or not recent(r.get("issued"), r.get("dod")):
            continue
        cases.append(dict(county="Hudson", name=title(f"{r['last']} {r['first']}"),
                          type=r["type"], docket=r["docket"], issued=r["issued"],
                          dod=r["dod"], town=r["town"].title()))

# de-duplicate (same person, same county) keeping the first/most relevant case type
seen, uniq = {}, []
for c in cases:
    k = (c["county"], c["name"])
    if k in seen:
        seen[k]["type"] += f"; {c['type']}" if c["type"] not in seen[k]["type"] else ""
        continue
    seen[k] = c; uniq.append(c)
cases = uniq
import scrapers.addrmatch as addrmatch
DET = json.load(open("data/details.json")) if os.path.exists("data/details.json") else {}
ROLE = re.compile(r"(?i)executor|executrix|administrat|fiduciar|trustee|substitut")
for i, c in enumerate(cases):
    c["id"] = i
    c["parcels"] = []
    det = DET.get(f"{c['county']}|{c['docket']}")
    if det:
        c["home"] = dict(addr=det.get("address", "").title(), town=det.get("city", "").title())
        c["fiduciaries"] = [p for p in det.get("parties", []) if ROLE.search(p.get("role", ""))]
        if det.get("attorney"):
            c["attorney"] = det["attorney"]
        c["detail_url"] = det.get("detail_url", "")
        if not c["town"] and det.get("city"):
            c["town"] = det["city"].title()
    c.pop("detail", None)

ACACHE = json.load(open("data/addr_cache.json")) if os.path.exists("data/addr_cache.json") else {}
def addr_job(c):
    h = c.get("home") or {}
    k = f"{c['county']}|{h.get('town','')}|{h.get('addr','')}"
    if k not in ACACHE:
        try:
            ACACHE[k] = addrmatch.lookup(c["county"], h.get("town"), h.get("addr"))
        except Exception:
            return c, None
    return c, ACACHE[k]
with ThreadPoolExecutor(4) as ex:
    for c, hits in ex.map(addr_job, [c for c in cases if (c.get("home") or {}).get("addr")]):
        if hits and len(hits) <= 3:
            c["_home_hits"] = hits
json.dump(ACACHE, open("data/addr_cache.json", "w"))

# attach matched parcels
idx = {(c["county"], c["name"]): c for c in cases}
matched = []
if os.path.exists("data/morris_matched.csv"):
    for r in csv.DictReader(open("data/morris_matched.csv")):
        c = idx.get(("Morris", title(r["decedent"])))
        if c:
            matched.append((c, r))


def geo(pair):
    c, r = pair
    try:
        a = parcels.lookup(c["county"], r["municipality"], r["block"], r["lot"], r.get("qual", ""))
    except Exception:
        a = None
    return c, r, a


def rich(a):
    """Fields we keep from a statewide parcel-layer record."""
    code = a.get("PCL_MUN")
    ratio = addrmatch.ratio(code)
    val = a.get("NET_VALUE") or 0
    out = dict(cls=a.get("PROP_CLASS"), clsName=a.get("class_name") or parcels.CLASS_NAMES.get(a.get("PROP_CLASS"), a.get("PROP_CLASS")),
               value=a.get("NET_VALUE"), land=a.get("LAND_VAL"), acres=a.get("CALC_ACRE"), built=a.get("YR_CONSTR"),
               bldg=a.get("BLDG_DESC"), tax=a.get("LAST_YR_TX"), code=code, ratio=ratio,
               mkt=round(val / (ratio / 100)) if val and ratio else None)
    if a.get("SALE_PRICE"):
        out["salePrice"] = a["SALE_PRICE"]
    dd = a.get("DEED_DATE")
    if dd:
        if isinstance(dd, (int, float)):
            out["deedDate"] = dt.datetime.utcfromtimestamp(dd / 1000).strftime("%m/%d/%Y")
        elif re.fullmatch(r"\d{6}", str(dd)):  # MOD-IV deed date is YYMMDD
            y, m, d_ = int(dd[:2]), int(dd[2:4]), int(dd[4:])
            y += 2000 if y <= dt.date.today().year % 100 else 1900
            if 1 <= m <= 12 and 1 <= d_ <= 31:
                out["deedDate"] = f"{m:02d}/{d_:02d}/{y}"
    return {k: v for k, v in out.items() if v not in (None, "")}


with ThreadPoolExecutor(6) as ex:
    for c, r, a in ex.map(geo, matched):
        p = dict(muni=r["municipality"], block=r["block"], lot=r["lot"], qual=r.get("qual", ""),
                 addr=r["location"], owner=r["owner"], conf=r["match_confidence"], basis=r["match_basis"])
        if a:
            p.update(lat=round(a["lat"], 6), lon=round(a["lon"], 6), **rich(a))
        c["parcels"].append(p)
        if not c["town"]:
            c["town"] = r["municipality"]

# Middlesex owner-name matches (county tax board, looked up in the browser)
def _variants(x):
    x = str(x or "").strip().rstrip(".")
    out = [x]
    if "." in x:
        a, b = x.split(".", 1)
        out += [f"{a}.{b.ljust(2, '0')}", f"{a}.{b.rstrip('0')}" if b.rstrip("0") else a]
    return list(dict.fromkeys(out))


MXM = json.load(open("data/middlesex_matched.json")) if os.path.exists("data/middlesex_matched.json") else []
for r in MXM:
    r.setdefault("county", "Middlesex")
EXTRA = json.load(open("data/owner_matched_extra.json")) if os.path.exists("data/owner_matched_extra.json") else []
MXM += EXTRA  # Burlington + Hudson owner-name matches (county tax boards, looked up in the browser)
by_docket = {(c["county"], c["docket"]): c for c in cases}
def mx_geo(r):
    for b in _variants(r["block"]):
        for l in _variants(r["lot"]):
            try:
                a = addrmatch.by_pin(r["district"], b, l, r.get("qual", ""))
            except Exception:
                a = None
            if a:
                return r, a
    return r, None
with ThreadPoolExecutor(6) as ex:
    for r, a in ex.map(mx_geo, MXM):
        cty = r.get("county", "Middlesex")
        c = by_docket.get((cty, r.get("docket"))) or idx.get((cty, r.get("decedent")))
        if not c:
            continue
        r.setdefault("case_town", c.get("town") or "")
        town_code = r.get("searched") if r.get("searched") and not r["searched"].endswith("00") else addrmatch.district(cty, r["case_town"])
        p = dict(muni=((a or {}).get("MUN_NAME") or "").title() or r["case_town"], block=r["block"], lot=r["lot"], qual=r.get("qual", ""),
                 addr=(a or {}).get("PROP_LOC") or "", owner=r["owner"],
                 conf="likely" if town_code == r["district"] else "possible",
                 basis="owner name matches, in the decedent's town" if town_code == r["district"] else "owner name matches, different town",
                 code=r["district"])
        if a:
            p.update(lat=round(a["lat"], 6), lon=round(a["lon"], 6), **rich(a))
        c["parcels"].append(p)

# decedent's listed home address (Surrogate case page) -> parcel
nb = lambda x: str(x or "").lstrip("0").rstrip(".") or "0"
for c in cases:
    hits = c.pop("_home_hits", None)
    if not hits:
        continue
    home_codes = {h.get("PCL_MUN") for h in hits}
    for h in hits:
        if any(p.get("home") and nb(p["block"]) == nb(h["PCLBLOCK"]) and nb(p["lot"]) == nb(h["PCLLOT"]) for p in c["parcels"]):
            continue  # duplicate record for a lot already added
        same = next((p for p in c["parcels"] if not p.get("home") and p.get("owner") and nb(p["block"]) == nb(h["PCLBLOCK"]) and nb(p["lot"]) == nb(h["PCLLOT"])
                     and (p.get("code") in (None, h.get("PCL_MUN")))), None)
        if same:
            same.update(conf="confirmed", basis="decedent's listed address and owner name both match", home=True)
            continue
        c["parcels"].insert(0, dict(muni=(h.get("MUN_NAME") or c["home"]["town"] or "").title(), block=nb(h["PCLBLOCK"]), lot=nb(h["PCLLOT"]),
                                    qual=h.get("PCLQCODE") or "", addr=h.get("PROP_LOC") or "", owner="",
                                    conf="home", basis="decedent's listed address on the estate filing", home=True,
                                    lat=round(h["lat"], 6) if h.get("lat") else None, lon=round(h["lon"], 6) if h.get("lon") else None,
                                    **rich(h)))
    # a known home town lets us drop same-name owners elsewhere (likely different people)
    if c["parcels"]:
        keep = [p for p in c["parcels"] if p.get("home") or p.get("code") in home_codes
                or addrmatch.district(c["county"], p.get("muni")) in home_codes]
        dropped = len(c["parcels"]) - len(keep)
        if dropped:
            c["dropped"] = dropped
        c["parcels"] = keep
    for p in c["parcels"]:
        if p.get("lat") is None:
            p.pop("lat", None); p.pop("lon", None)

# Home addresses that are really care homes / apartment buildings: several estates list the
# same lot, or the lot is tax-exempt (class 15) or apartments (4C). Keep only if the owner name confirms.
from collections import Counter
key = lambda p: (p.get("code"), p["block"], p["lot"], p.get("qual", ""))
shared = Counter(key(p) for c in cases for p in c["parcels"] if p.get("conf") == "home")
facility = 0
for c in cases:
    keep = []
    for p in c["parcels"]:
        # an address-only match counts only on a home, vacant land or farm lot; anything else
        # (assisted living, nursing homes, apartment and commercial buildings) needs the owner name too
        if p.get("conf") == "home" and (shared[key(p)] > 1 or str(p.get("cls", "")) not in ("2", "1", "3A", "3B")):
            facility += 1
            c["facility"] = p.get("addr")
            continue
        keep.append(p)
    c["parcels"] = keep
print("home addresses dropped as facility / apartment:", facility)

FS = json.load(open("data/first_seen.json")) if os.path.exists("data/first_seen.json") else {}
today = dt.date.today().isoformat()
for c in cases:
    k = f"{c['county']}|{c['docket']}|{c['name']}"
    c["first_seen"] = FS.setdefault(k, today)
json.dump(FS, open("data/first_seen.json", "w"))

os.makedirs("site", exist_ok=True)
out = dict(generated=dt.date.today().isoformat(), window_start=CUT.isoformat(), cases=cases)
json.dump(out, open("site/data.json", "w"), separators=(",", ":"))
by = {}
for c in cases:
    b = by.setdefault(c["county"], [0, 0, 0])
    b[0] += 1; b[1] += bool(c["parcels"]); b[2] += sum(1 for p in c["parcels"] if "lat" in p)
print("cases / with parcel / mapped pins:", by)
print(os.path.getsize("site/data.json") // 1024, "KB")
