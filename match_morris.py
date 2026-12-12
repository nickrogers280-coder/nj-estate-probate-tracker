"""Match Morris estate cases to parcels via the Morris tax board owner search."""
import csv, re, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import scrapers.morris_tax as mt

SKIP = re.compile(r"guardian|caveat|adoption|minor|incapacit|conservator|name change", re.I)
CUTOFF = dt.date(2026, 9, 12)


def recent(r):
    for k in ("Issued", "Filed", "DOD"):
        try:
            if dt.datetime.strptime(r.get(k, ""), "%m/%d/%Y").date() >= CUTOFF:
                return True
        except ValueError:
            pass
    return False


cases = [r for r in csv.DictReader(open("data/morris_raw.csv"))
         if not SKIP.search(r.get("Case Desc", "")) and recent(r)]
seen, uniq = set(), []
for r in cases:
    if r["Name"] not in seen:
        seen.add(r["Name"]); uniq.append(r)
print("cases to match:", len(uniq), flush=True)
mt._base()  # warm district map


def one(r):
    try:
        return r, mt.match_decedent(r["Name"])
    except Exception as e:
        return r, [{"error": str(e)}]


out = []
with ThreadPoolExecutor(4) as ex:
    for i, (r, hits) in enumerate(ex.map(one, uniq)):
        for h in hits:
            if "error" in h:
                continue
            out.append({"county": "Morris", "decedent": r["Name"], "case_type": r.get("Case Desc", ""),
                        "docket": r.get("Docket", ""), "filed": r.get("Filed", ""), "issued": r.get("Issued", ""),
                        "dod": r.get("DOD", ""), "municipality": h["municipality"], "block": h["block"],
                        "lot": h["lot"], "qual": h["qual"], "location": h["location"], "owner": h["owner"],
                        "match_confidence": h["match_confidence"], "match_basis": h["match_basis"]})
        if i % 50 == 0:
            print(i, "done,", len(out), "parcels", flush=True)

keys = list(out[0].keys()) if out else []
with open("data/morris_matched.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(out)
print("Morris: cases", len(uniq), "matched parcels", len(out),
      "decedents matched", len({o["decedent"] for o in out}))
