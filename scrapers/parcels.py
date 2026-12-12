"""NJ statewide parcel layer (MOD-IV composite): block/lot -> location, class, value, acreage.
Owner names are blank statewide (Daniel's Law), so this is only used once block/lot is known.
"""
import re
import requests

URL = ("https://services2.arcgis.com/XVOqAjTOJ5P6ngMu/arcgis/rest/services/"
       "Parcels_Composite_NJ_WM/FeatureServer/0/query")
FIELDS = "PCL_MUN,LAST_YR_TX,MUN_NAME,PCLBLOCK,PCLLOT,PCLQCODE,PROP_CLASS,PROP_LOC,NET_VALUE,LAND_VAL,IMPRVT_VAL,CALC_ACRE,BLDG_DESC,LAND_DESC,YR_CONSTR,SALE_PRICE,DEED_DATE"
S = requests.Session()

CLASS_NAMES = {"1": "Vacant land", "2": "Residential", "3A": "Farm (regular)", "3B": "Farm (qualified)",
               "4A": "Commercial", "4B": "Industrial", "4C": "Apartment", "15A": "Public school",
               "15B": "Other school", "15C": "Public property", "15D": "Church/charitable",
               "15E": "Cemetery", "15F": "Other exempt"}


def _norm_num(x):
    x = (x or "").strip().rstrip(".")
    if re.fullmatch(r"\d+(\.\d+)?", x):
        a, _, b = x.partition(".")
        a = a.lstrip("0") or "0"
        b = b.rstrip("0")
        return a + ("." + b if b else "")
    return x


def _muni_key(name):
    n = re.sub(r"\b(TOWNSHIP|TWP|BOROUGH|BORO|CITY|TOWN|OF|THE)\b", "", (name or "").upper())
    return re.sub(r"[^A-Z]", "", n)


def lookup(county, municipality, block, lot, qual=""):
    """Return dict with lat/lon centroid and assessment fields, or None."""
    b, l = _norm_num(block), _norm_num(lot)
    where = (f"COUNTY='{county.upper()}' AND PCLBLOCK='{b}' AND PCLLOT='{l}'")
    params = dict(where=where, outFields=FIELDS, returnGeometry="true", outSR="4326",
                  returnCentroid="true", f="json", resultRecordCount=50)
    feats = S.get(URL, params=params, timeout=60).json().get("features", [])
    mk = _muni_key(municipality)
    feats = [f for f in feats if _muni_key(f["attributes"]["MUN_NAME"]).startswith(mk[:6])] or []
    if not feats:
        return None
    if qual:
        q = [f for f in feats if (f["attributes"].get("PCLQCODE") or "").upper() == qual.upper()]
        feats = q or feats
    f = feats[0]
    a = dict(f["attributes"])
    g = f.get("centroid") or {}
    if not g and f.get("geometry", {}).get("rings"):
        pts = f["geometry"]["rings"][0]
        g = {"x": sum(p[0] for p in pts) / len(pts), "y": sum(p[1] for p in pts) / len(pts)}
    a["lon"], a["lat"] = g.get("x"), g.get("y")
    a["class_name"] = CLASS_NAMES.get(a.get("PROP_CLASS"), a.get("PROP_CLASS"))
    return a
