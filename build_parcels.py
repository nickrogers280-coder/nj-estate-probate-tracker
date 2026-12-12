"""Fetch parcel polygons for matched parcels -> site/parcels.geojson (one feature per estate-parcel)."""
import json, re, requests
from concurrent.futures import ThreadPoolExecutor
from scrapers.parcels import URL, FIELDS, _norm_num, _muni_key, CLASS_NAMES

d = json.load(open("site/data.json"))
pairs = [(c, p) for c in d["cases"] for p in c["parcels"]]
S = requests.Session()

def geom(cp):
    c, p = cp
    where = f"COUNTY='{c['county'].upper()}' AND PCLBLOCK='{_norm_num(p['block'])}' AND PCLLOT='{_norm_num(p['lot'])}'"
    try:
        j = S.get(URL, params=dict(where=where, outFields=FIELDS, outSR=4326, geometryPrecision=6, f="geojson"), timeout=60).json()
    except Exception:
        return cp, None
    mk = _muni_key(p["muni"])
    fs = [f for f in j.get("features", []) if _muni_key(f["properties"]["MUN_NAME"]).startswith(mk[:6])]
    if p.get("qual"):
        fs = [f for f in fs if (f["properties"].get("PCLQCODE") or "").upper() == p["qual"].upper()] or fs
    return cp, (fs[0] if fs else None)

feats = []
with ThreadPoolExecutor(6) as ex:
    for (c, p), f in ex.map(geom, pairs):
        if not f or not f.get("geometry"):
            continue
        a = f["properties"]
        f["properties"] = dict(
            case=c["id"], county=c["county"], decedent=c["name"], type=c["type"], docket=c["docket"],
            issued=c["issued"], dod=c["dod"], muni=p["muni"], block=p["block"], lot=p["lot"], qual=p.get("qual", ""),
            addr=a.get("PROP_LOC") or p["addr"], owner=p["owner"], conf=p["conf"],
            cls=a.get("PROP_CLASS"), clsName=CLASS_NAMES.get(a.get("PROP_CLASS"), a.get("PROP_CLASS")),
            value=a.get("NET_VALUE"), land=a.get("LAND_VAL"), acres=round(a.get("CALC_ACRE") or 0, 3),
            built=a.get("YR_CONSTR"), bldg=a.get("BLDG_DESC"))
        feats.append(f)
json.dump(dict(type="FeatureCollection", generated=d["generated"], features=feats),
          open("site/parcels.geojson", "w"), separators=(",", ":"))
print(len(pairs), "matched parcels ->", len(feats), "polygons")
