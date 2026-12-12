"""Build docs/data/town_status.json: every town in the six counties, with estate counts and stage.

Run after build_data.py / build_parcels.py. County-level source status comes from COUNTY below.
"""
import json, re, datetime as dt
from collections import defaultdict

COUNTY = {
    "Morris":     dict(stage="done",     cases="Surrogate index + case pages (address, executor)", owners="Decedent's address on the filing + Morris County Tax Board owner search", note="Sold check (2026 deeds), zoning and tax bill mailing address from the county tax board."),
    "Middlesex":  dict(stage="done",     cases="Surrogate index + case pages (address, executor, attorney)", owners="Decedent's address on the filing + taxrecords-nj.com (Middlesex board) owner search", note="Sold check not yet available for Middlesex."),
    "Burlington": dict(stage="done",     cases="Surrogate index, by date of death (town listed)", owners="taxrecords-nj.com (Burlington board) owner search in the decedent's town", note="Owner-name matches only; executor not shown online."),
    "Camden":     dict(stage="blocked",  cases="Surrogate index, dockets 2026-2xxx", owners="Town tax portals (Edmunds), once the decedent's town is known", note="County owner search and deed index are behind reCAPTCHA, and the index has no town. Next: find each town from obituaries, then search that town's tax portal."),
    "Hudson":     dict(stage="done",     cases="Surrogate index (town listed; open estates may be hidden, newest filings lag)", owners="taxrecords-nj.com (Hudson board) owner search in the decedent's town", note="Many Hudson decedents rented, so fewer matches."),
    "Monmouth":   dict(stage="unavailable", cases="Surrogate index needs an exact first and last name", owners="Monmouth tax board", note="New filings can't be listed."),
}


def key(t):
    t = re.sub(r"\(.*?\)", "", (t or "").upper()).replace(".", "")
    t = re.sub(r"\b(TOWNSHIP|TOWNHSIP|TWP|BOROUGH|BORO|CITY|TOWN|VILLAGE|OF|THE)\b", "", t)
    alias = {"COLONIA": "WOODBRIDGE", "SEWAREN": "WOODBRIDGE", "ISELIN": "WOODBRIDGE", "FORDS": "WOODBRIDGE", "AVENEL": "WOODBRIDGE",
             "PARLIN": "SAYREVILLE", "SAYERVILLE": "SAYREVILLE", "KENDALL PARK": "SOUTH BRUNSWICK", "MONMOUTH JUNCTION": "SOUTH BRUNSWICK",
             "HIGHLAND": "HIGHLAND PARK", "MT LAUREL": "MOUNT LAUREL", "MT HOLLY": "MOUNT HOLLY", "BROWNS MILLS": "PEMBERTON",
             "MARLTON": "EVESHAM", "WILLINGBORO": "WILLINGBORO"}
    t = re.sub(r"[^A-Z ]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return alias.get(t, t)


munis = json.load(open("docs/data/munis.geojson"))
towns = {}
for f in munis["features"]:
    p = f["properties"]
    c = p["COUNTY"].title()
    towns[(c, key(p["MUN_LABEL"]))] = dict(county=c, municipality=p["MUN_LABEL"])

d = json.load(open("docs/data/data.json"))
agg = defaultdict(lambda: dict(cases=0, matched=0, mapped=0, nonres=0, latest=""))
for c in d["cases"]:
    town = c["town"] or (c["parcels"][0]["muni"] if c["parcels"] else "")
    k = (c["county"], key(town)) if town else (c["county"], "")
    if k not in towns and town:
        # try prefix match inside the county
        hit = next((tk for tk in towns if tk[0] == c["county"] and (tk[1].startswith(k[1]) or k[1].startswith(tk[1]))), None)
        k = hit or (c["county"], "")
    a = agg[k]
    a["cases"] += 1
    a["matched"] += bool(c["parcels"])
    a["mapped"] += any("lat" in p for p in c["parcels"])
    a["nonres"] += sum(1 for p in c["parcels"] if p.get("cls") and p["cls"] != "2")
    dd = c["issued"] or c["dod"]
    try:
        iso = dt.datetime.strptime(dd, "%m/%d/%Y").date().isoformat()
        a["latest"] = max(a["latest"], iso)
    except ValueError:
        pass


def stage(county, a):
    s = COUNTY[county]["stage"]
    if s == "unavailable": return "Index unavailable"
    if s == "notpulled": return "County not pulled"
    if not a or not a["cases"]: return "No estates found"
    if a["mapped"]: return "Mapped"
    if s == "matching": return "Matching in progress"
    return "Cases pulled, not matched"


rows = []
for k, t in sorted(towns.items(), key=lambda kv: (kv[1]["county"], kv[1]["municipality"])):
    a = agg.get(k)
    cs = COUNTY[t["county"]]
    rows.append(dict(county=t["county"], municipality=t["municipality"], stage=stage(t["county"], a),
                     cases=a["cases"] if a else 0, matched=a["matched"] if a else 0, mapped=a["mapped"] if a else 0,
                     nonres=a["nonres"] if a else 0,
                     match_rate=round(100 * a["matched"] / a["cases"]) if a and a["cases"] and cs["stage"] == "done" else None,
                     latest=a["latest"] if a else "", cases_source=cs["cases"], owner_source=cs["owners"], note=cs["note"]))
# estates whose town isn't known (Camden index, unmatched Morris cases)
for cty in COUNTY:
    a = agg.get((cty, ""))
    if a and a["cases"]:
        cs = COUNTY[cty]
        rows.append(dict(county=cty, municipality=f"{cty} County: town not listed", stage="Town not listed",
                         cases=a["cases"], matched=a["matched"], mapped=a["mapped"], nonres=a["nonres"], match_rate=None,
                         latest=a["latest"], cases_source=cs["cases"], owner_source=cs["owners"], note=cs["note"]))

out = dict(generated=dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), window_start=d["window_start"],
           counties=[dict(county=k, **v) for k, v in COUNTY.items()], towns=rows)
json.dump(out, open("docs/data/town_status.json", "w"), separators=(",", ":"))
from collections import Counter
print(len(rows), "rows", Counter(r["stage"] for r in rows))
unk = sum(r["cases"] for r in rows if r["stage"] == "Town not listed")
print("cases total", sum(r["cases"] for r in rows), "of", len(d["cases"]), "| town not listed", unk)
