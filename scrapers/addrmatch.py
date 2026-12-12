"""Match a decedent's listed home address to a parcel in the statewide NJ parcel layer.

The Surrogate case page gives street address + town. The parcel layer has
PCL_MUN (state district code) and PROP_LOC (property location), so we look up
the town's code and search PROP_LOC by house number + main street word.
"""
import json, re, functools, requests

URL = ("https://services2.arcgis.com/XVOqAjTOJ5P6ngMu/arcgis/rest/services/"
       "Parcels_Composite_NJ_WM/FeatureServer/0/query")
FIELDS = ("PCL_MUN,MUN_NAME,PCLBLOCK,PCLLOT,PCLQCODE,PROP_CLASS,PROP_LOC,NET_VALUE,LAND_VAL,"
          "IMPRVT_VAL,CALC_ACRE,BLDG_DESC,YR_CONSTR,SALE_PRICE,DEED_DATE,LAST_YR_TX,ZIP5")
CPREFIX = {"Camden": "04", "Burlington": "03", "Hudson": "09", "Middlesex": "12", "Monmouth": "13", "Morris": "14"}
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"
RATIOS = json.load(open("data/eq_ratios_2026.json"))

SUFFIX = [("TOWNSHIP", "TWP"), ("BOROUGH", "BORO"), ("VILLAGE", "VILLAGE"), ("CITY", "CITY"), ("TOWN", "TOWN")]
DIRS = {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"}


def _norm_town(t):
    t = re.sub(r"[^A-Z ]", " ", t.upper()); t = re.sub(r"\s+", " ", t).strip()
    for a, b in SUFFIX:
        t = re.sub(rf"\b{a}\b", b, t)
    t = re.sub(r"^(CITY|TOWNSHIP|TWP|BOROUGH|BORO|TOWN|VILLAGE) OF ", "", t)
    return t


@functools.lru_cache(None)
def district(county, town):
    """State district code (e.g. 1408) for a town name in a county, or None."""
    if not town:
        return None
    pre, want = CPREFIX[county], _norm_town(town)
    cands = {k: _norm_town(v["name"]) for k, v in RATIOS.items() if k.startswith(pre)}
    for k, v in cands.items():
        if v == want:
            return k
    base = re.sub(r" (TWP|BORO|CITY|TOWN|VILLAGE)$", "", want)
    hits = [k for k, v in cands.items() if re.sub(r" (TWP|BORO|CITY|TOWN|VILLAGE)$", "", v) == base]
    return hits[0] if len(hits) == 1 else None


def _street_parts(addr):
    a = re.sub(r"[.,#]", " ", (addr or "").upper())
    a = re.sub(r"\b(APT|UNIT|STE|SUITE|FL|FLOOR|BLDG)\b.*$", "", a).strip()
    m = re.match(r"^(\d+[A-Z]?)(?:-\d+)?\s+(.+)$", a)
    if not m:
        return None, None
    words = [w for w in m.group(2).split() if w not in DIRS]
    return m.group(1), (words[0] if words else None)


def lookup(county, town, addr):
    """Return list of parcel attribute dicts (with lat/lon) at this address."""
    d = district(county, town)
    num, word = _street_parts(addr)
    if not (d and num and word):
        return []
    where = f"PCL_MUN='{d}' AND (PROP_LOC LIKE '{num} {word}%' OR PROP_LOC LIKE '{num} % {word}%')"
    j = S.get(URL, params=dict(where=where, outFields=FIELDS, returnGeometry="true", outSR=4326,
                               returnCentroid="true", f="json"), timeout=60).json()
    out = []
    for f in j.get("features", []):
        a = f["attributes"]
        c = f.get("centroid") or {}
        if not c and f.get("geometry", {}).get("rings"):
            pts = f["geometry"]["rings"][0]
            c = {"x": sum(p[0] for p in pts) / len(pts), "y": sum(p[1] for p in pts) / len(pts)}
        a["lat"], a["lon"] = c.get("y"), c.get("x")
        out.append(a)
    return out


def ratio(code):
    r = RATIOS.get(code or "")
    return r["ratio"] if r else None


if __name__ == "__main__":
    print(district("Morris", "DENVILLE TOWNSHIP"), district("Middlesex", "Metuchen Borough"))
    for r in lookup("Middlesex", "Metuchen Borough", "33 Newman Street"):
        print(r["PCLBLOCK"], r["PCLLOT"], r["PROP_LOC"], r["NET_VALUE"], r["LAST_YR_TX"], r["lat"], r["lon"])
    for r in lookup("Morris", "DENVILLE TOWNSHIP", "224 RIVERSIDE DRIVE"):
        print(r["PCLBLOCK"], r["PCLLOT"], r["PROP_LOC"], r["NET_VALUE"])


def by_pin(code, block, lot, qual=""):
    """Parcel-layer record for a district code + block/lot (first match, qualifier preferred)."""
    nb = lambda x: str(x or "").strip().rstrip(".")
    where = f"PCL_MUN='{code}' AND PCLBLOCK='{nb(block)}' AND PCLLOT='{nb(lot)}'"
    j = S.get(URL, params=dict(where=where, outFields=FIELDS, returnGeometry="true", outSR=4326, f="json"), timeout=60).json()
    fs = j.get("features", [])
    if qual:
        fs = [f for f in fs if (f["attributes"].get("PCLQCODE") or "").upper() == qual.upper()] or fs
    if not fs:
        return None
    a = fs[0]["attributes"]
    rings = (fs[0].get("geometry") or {}).get("rings")
    if rings:
        pts = rings[0]
        a["lat"], a["lon"] = sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)
    return a
