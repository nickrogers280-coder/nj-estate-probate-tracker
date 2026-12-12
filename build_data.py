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


cases = []
for r in csv.DictReader(open("data/middlesex_raw.csv")):
    if SKIP.search(r["case_type"]) or not recent(r["issued"], r["dod"]):
        continue
    cases.append(dict(county="Middlesex", name=title(r["name"]), type=r["case_type"], docket=r["docket"],
                      issued=r["issued"], dod=r["dod"], town=r["town"]))
for r in csv.DictReader(open("data/morris_raw.csv")):
    if SKIP.search(r.get("Case Desc", "")) or not recent(r.get("Issued"), r.get("Filed"), r.get("DOD")):
        continue
    cases.append(dict(county="Morris", name=title(r["Name"]), type=r["Case Desc"], docket=r["Docket"],
                      issued=r["Issued"] or r["Filed"], dod=r["DOD"], town=""))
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
        if SKIP.search(r["case_type"]):
            continue
        cases.append(dict(county="Hudson", name=title(f"{r['last_name']} {r['first_name']}"),
                          type=r["case_type"].title(), docket=r["docket"], issued=r["issued"],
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
for i, c in enumerate(cases):
    c["id"] = i
    c["parcels"] = []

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


with ThreadPoolExecutor(6) as ex:
    for c, r, a in ex.map(geo, matched):
        p = dict(muni=r["municipality"], block=r["block"], lot=r["lot"], qual=r.get("qual", ""),
                 addr=r["location"], owner=r["owner"], conf=r["match_confidence"], basis=r["match_basis"])
        if a:
            p.update(lat=round(a["lat"], 6), lon=round(a["lon"], 6), cls=a.get("PROP_CLASS"),
                     clsName=a.get("class_name"), value=a.get("NET_VALUE"), acres=a.get("CALC_ACRE"),
                     built=a.get("YR_CONSTR"), bldg=a.get("BLDG_DESC"))
        c["parcels"].append(p)
        if not c["town"]:
            c["town"] = r["municipality"]

os.makedirs("site", exist_ok=True)
out = dict(generated=dt.date.today().isoformat(), window_start=CUT.isoformat(), cases=cases)
json.dump(out, open("site/data.json", "w"), separators=(",", ":"))
by = {}
for c in cases:
    b = by.setdefault(c["county"], [0, 0, 0])
    b[0] += 1; b[1] += bool(c["parcels"]); b[2] += sum(1 for p in c["parcels"] if "lat" in p)
print("cases / with parcel / mapped pins:", by)
print(os.path.getsize("site/data.json") // 1024, "KB")
