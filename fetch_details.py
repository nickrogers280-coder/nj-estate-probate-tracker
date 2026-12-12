"""Fetch Surrogate case detail pages (Middlesex, Morris) -> data/details.json.

Cached by county|docket, so reruns only fetch new cases. Two workers with a pause
between pages to stay gentle on the county servers.
"""
import csv, json, os, sys, time, random
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "scrapers")
import case_detail, re, datetime as dt
CUT = dt.date(2026, 9, 12)
SKIP = re.compile(r"guardian|caveat|adoption|minor|incapacit|conservator|medical records|ad prosequendum|order to|apple order|produce will", re.I)


def _recent(r):
    for k, v in r.items():
        if re.search(r"(?i)issued|filed|dod|death", k or ""):
            try:
                if dt.datetime.strptime((v or "").strip(), "%m/%d/%Y").date() >= CUT:
                    return True
            except ValueError:
                pass
    return False

CACHE = "data/details.json"
cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
todo = []
for county, f, dk in [("Morris", "data/morris_list.csv", "Docket"), ("Middlesex", "data/middlesex_list.csv", "Docket #")]:
    if not os.path.exists(f):
        continue
    for r in csv.DictReader(open(f)):
        docket = r.get(dk) or r.get("Docket") or r.get("Docket #") or ""
        if not docket:
            docket = next((v for k, v in r.items() if "docket" in k.lower() or k.lower() in ("instr_num",)), "")
        ctype = " ".join(v for k, v in r.items() if re.search(r"(?i)case|type|desc", k or "") and v)
        if SKIP.search(ctype) or not _recent(r):
            continue
        if r.get("detail") and f"{county}|{docket}" not in cache:
            todo.append((county, docket, r["detail"]))
print(len(todo), "to fetch")


def one(t):
    county, docket, href = t
    time.sleep(0.5 + random.random())
    try:
        return t, case_detail.fetch(county, href)
    except Exception as e:
        return t, None


n = 0
with ThreadPoolExecutor(2) as ex:
    for (county, docket, href), res in ex.map(one, todo):
        if res:
            cache[f"{county}|{docket}"] = res
        n += 1
        if n % 50 == 0:
            json.dump(cache, open(CACHE, "w")); print(n, flush=True)
json.dump(cache, open(CACHE, "w"))
print("cached", len(cache))
