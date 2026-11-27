# Supertram GTFS + GTFS-Realtime (unofficial proof of concept)

Turns the live tram departure boards that Travel South Yorkshire (TSY) already shows on its
website into a standard GTFS-Realtime `TripUpdates` feed, backed by a static GTFS feed built from
the official timetable data (TNDS). Built as a demonstrator for a pitch to TSY: *your live data
already exists, publish it as an open standard.*

Design: [`docs/superpowers/specs/2026-11-27-supertram-gtfs-rt-design.md`](docs/superpowers/specs/2026-11-27-supertram-gtfs-rt-design.md).
Plan: [`docs/superpowers/plans/2026-11-27-supertram-gtfs-rt.md`](docs/superpowers/plans/2026-11-27-supertram-gtfs-rt.md).

## What it does

```
TNDS TransXChange (data/source/) --build-static--> build/supertram-gtfs.zip  (4 lines, 75 stops)
TSY stop boards (fixtures | live) --replay/live--> match to trips --> build/rt/trip-updates.pb (+ .json)
```

- **Static GTFS:** BLUE, YELL, PURP, TT. About 4,992 trips and 104,924 stop times across the
  timetable versions in TNDS, with shapes and route colours from OpenStreetMap (below). Service days are explicit `calendar_dates` (weekdays, England bank
  holidays, special date ranges). Stops are NaPTAN ATCO codes (`9400ZZSY…`) with NaPTAN coordinates.
- **TripUpdates:** each board row is matched to a scheduled trip by line, direction, stop and
  aimed time. Delay = expected minus aimed, in seconds. Cancelled rows become `CANCELED` trips.
  Rows with no live time are omitted (consumers fall back to the schedule).

## Shapes (OpenStreetMap)

`shapes.txt` is built from the 8 OSM `route=tram` relations (BLUE, YELL, PURP, TT, one per
direction) cached in `data/sources/osm-tram-relations.json`. All relations are merged into one
directed track graph and each trip's stops are map-matched onto it, so a trip can use track that
belongs to another line (e.g. Blue and Purple running out to Meadowhall). The result: 32 shapes
covering all 4,992 trips, every stop within about 7 m of its shape. Route colours come from the
relations' `colour` tag. Builds read the cache and stay offline; refresh it with:

```bash
curl -s -A "supertram-gtfs-poc/0.1" --data-urlencode 'data=[out:json][timeout:120];(relation(165857);relation(9701743);relation(165858);relation(9701599);relation(9701871);relation(9701872);relation(165852);relation(9701823););out geom;' https://overpass-api.de/api/interpreter -o data/sources/osm-tram-relations.json
```

The OSM data is © OpenStreetMap contributors, ODbL: see [`LICENSING.md`](LICENSING.md).

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q

# Static feed (needs the TNDS files in data/source/supertram_txc/; see LICENSING.md)
.venv/bin/python -m supertram_gtfs build-static --txc data/source/supertram_txc
bash scripts/validate-static.sh build/supertram-gtfs.zip      # MobilityData gtfs-validator, gates on ERRORs

# Real-time feed from recorded boards (default source)
.venv/bin/python -m supertram_gtfs replay --fixtures tests/fixtures/boards/real --speed 0 --out build/rt

# Serve both files on 127.0.0.1 for a consumer such as gtfs-mcp
.venv/bin/python -m supertram_gtfs serve --dir build --port 8765
```

`live` exists but is **off by default** and refuses to run without
`--i-understand-this-reads-a-third-party-site`. It polls no faster than every 60 s with a
descriptive User-Agent, and **stops on any bot check or CAPTCHA** rather than working around it.
Capture real boards for replay by following [`docs/capture.md`](docs/capture.md).

## Known limits (be upfront about these)

- **Minute resolution.** TSY's boards give `HH:MM`; delays are rounded to the minute.
- **Partial live coverage.** In our recon only some trams had live times (2 of 26 at one stop,
  none at another). Everything else stays scheduled-only.
- **Shapes follow OSM, not TSY's own survey.** If the OSM relations lag a diversion, shapes lag too.
- **No vehicle positions.** The boards carry no vehicle ID or location.
- **No alerts.** Out of scope for now; TSY's disruptions page is hand-edited HTML.
- **Stop-level only.** A board gives one stop's ETA, not the whole trip.
- Times in the timetable run to `calendar_dates` end 2027-05-15 (the latest explicit end date in
  TNDS); open-ended documents are cut there.

## CI

`.github/workflows/ci.yml` runs pytest and builds the feed from the small TransXChange test sample,
then fails on any ERROR from MobilityData's `gtfs-validator` (version and SHA-256 pinned in
`scripts/validate-static.sh`). The real feed uses licensed data that is not in git, so validate it
locally with the same script before sharing it.
