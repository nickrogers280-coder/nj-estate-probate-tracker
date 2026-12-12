# New Jersey Estate & Probate Tracker

Pulls recent estate filings from New Jersey county Surrogate indexes, matches each decedent to the property they owned (block/lot), and puts the results on a map.

**Private repo.** Estate data is sensitive. Scraped data stays out of git (`data/` is ignored). The map must sit behind a sign-in, not a public page.

## Counties

| County | Estate index | How it searches | Status |
|---|---|---|---|
| Middlesex | surrogatesearch.co.middlesex.nj.us (Bluestone) | Last name `%` + exact date of death | `scrapers/middlesex.py` working |
| Morris | suwebbluestone.co.morris.nj.us/morrisprobate (Bluestone) | Last name `%` + issued-date range | `scrapers/bluestone.py` working; owner match via `scrapers/morris_tax.py` |
| Monmouth | mcapps.co.monmouth.nj.us/Surrogate | Exact first + last name only | Reverse-check owners |
| Camden | surrogate.simande.com | Docket prefix (dockets run in sequence) | `scrapers/camden.py` working |
| Hudson | hudsonsurrogate.org/index-search | Year search in headless Chrome; open cases hidden; bot check | `scrapers/hudson.py` (blocked by bot check on last run) |
| Burlington | bcnj.co.burlington.nj.us/Views/SurrogateSearch | Exact date of death, headless Chrome | `scrapers/burlington.py` working |

## Matching estates to block/lot

- NJ statewide parcel layer (ArcGIS `Parcels_Composite_NJ_WM`): block, lot, class, value and geometry. Owner names are blank statewide (Daniel's Law), so it's used for pin locations only.
- Monmouth tax board (`tax1.co.monmouth.nj.us`) and Morris tax board (`mcweb1.co.morris.nj.us/MCTaxBoard`) support owner-name search.
- Other counties: county clerk deed index by party name. The deed into the decedent gives the block/lot.

## Run

```bash
pip install -r requirements.txt
python -m scrapers.middlesex 180   # days of date-of-death to scan -> data/middlesex_raw.csv
```

## Scheduled runs

`.github/workflows/scheduled-pull.yml` runs weekly, and you can also start it by hand from the Actions tab. Results upload as a private build artifact, not to the repo.

## Build the map

```bash
python match_morris.py          # Morris owner matching -> data/morris_matched.csv
python build_data.py            # -> site/data.json (git-ignored)
```

`site/index.html` + `site/munis.geojson` + `site/data.json` make up the map page.
