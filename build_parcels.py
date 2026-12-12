"""Fetch parcel polygons for matched parcels -> site/parcels.geojson, and flag
adjoining estate-owned lots (same estate, or a different estate next door).
"""
import json, requests
from concurrent.futures import ThreadPoolExecutor
from shapely.geometry import shape
from scrapers.parcels import URL, _norm_num, _muni_key, CLASS_NAMES

d = json.load(open("site/data.json"))
pairs = [(c, p) for c in d["cases"] for p in c["parcels"]]
S = requests.Session()
F = "PCL_MUN,MUN_NAME,PCLBLOCK,PCLLOT,PCLQCODE,PROP_CLASS,PROP_LOC,NET_VALUE,LAND_VAL,CALC_ACRE,YR_CONSTR,BLDG_DESC"


def geom(cp):
    c, p = cp
    if p.get("code"):
        where = f"PCL_MUN='{p['code']}' AND PCLBLOCK='{_norm_num(p['block'])}' AND PCLLOT='{_norm_num(p['lot'])}'"
    else:
        where = f"COUNTY='{c['county'].upper()}' AND PCLBLOCK='{_norm_num(p['block'])}' AND PCLLOT='{_norm_num(p['lot'])}'"
    try:
        j = S.get(URL, params=dict(where=where, outFields=F, outSR=4326, geometryPrecision=6, f="geojson"), timeout=60).json()
    except Exception:
        return cp, None
    fs = j.get("features", [])
    if not p.get("code"):
        mk = _muni_key(p["muni"])
        fs = [f for f in fs if _muni_key(f["properties"]["MUN_NAME"]).startswith(mk[:6])]
    if p.get("qual"):
        fs = [f for f in fs if (f["properties"].get("PCLQCODE") or "").upper() == p["qual"].upper()] or fs
    return cp, (fs[0] if fs else None)


feats, shapes = [], []
with ThreadPoolExecutor(6) as ex:
    for (c, p), f in ex.map(geom, pairs):
        if not f or not f.get("geometry"):
            continue
        a = f["properties"]
        f["properties"] = dict(
            case=c["id"], county=c["county"], decedent=c["name"], type=c["type"], docket=c["docket"],
            issued=c["issued"], dod=c["dod"], muni=p["muni"], block=p["block"], lot=p["lot"], qual=p.get("qual", ""),
            addr=a.get("PROP_LOC") or p["addr"], owner=p.get("owner", ""), conf=p["conf"],
            cls=a.get("PROP_CLASS"), clsName=CLASS_NAMES.get(a.get("PROP_CLASS"), a.get("PROP_CLASS")),
            value=a.get("NET_VALUE"), land=a.get("LAND_VAL"), acres=round(a.get("CALC_ACRE") or 0, 3),
            built=a.get("YR_CONSTR"), bldg=a.get("BLDG_DESC"))
        feats.append(f)
        try:
            shapes.append((c, p, shape(f["geometry"]).buffer(0)))
        except Exception:
            pass

# adjacency: lots that touch (within ~1 m) another estate-matched lot
for c in d["cases"]:
    for p in c["parcels"]:
        p.pop("adj", None)
n = 0
for i, (c1, p1, g1) in enumerate(shapes):
    for c2, p2, g2 in shapes[i + 1:]:
        if p1["block"] == p2["block"] and p1["lot"] == p2["lot"]:
            continue  # same lot (spouses, condo units), not a neighbor
        if g1.equals(g2) or (p1.get("qual") or "").upper().startswith("C") or (p2.get("qual") or "").upper().startswith("C"):
            continue
        if g1.distance(g2) < 0.00001:  # ~1 m in degrees
            for (ca, pa, cb, pb) in ((c1, p1, c2, p2), (c2, p2, c1, p1)):
                pa.setdefault("adj", []).append(dict(case=cb["id"], name=cb["name"], block=pb["block"], lot=pb["lot"],
                                                     same=ca["id"] == cb["id"]))
            n += 1
for f in feats:
    pr = f["properties"]
    c = next(x for x in d["cases"] if x["id"] == pr["case"])
    p = next((x for x in c["parcels"] if x["block"] == pr["block"] and x["lot"] == pr["lot"]), {})
    if p.get("adj"):
        pr["adj"] = len(p["adj"])

json.dump(d, open("site/data.json", "w"), separators=(",", ":"))
json.dump(dict(type="FeatureCollection", generated=d["generated"], features=feats),
          open("site/parcels.geojson", "w"), separators=(",", ":"))
print(len(pairs), "matched parcels ->", len(feats), "polygons;", n, "adjoining pairs")
