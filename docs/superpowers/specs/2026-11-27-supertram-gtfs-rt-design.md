# Sheffield Supertram GTFS + GTFS-Realtime: design

Status: draft for approval. Date: 2026-11-27.

## Intent and why

Build a proof of concept that turns the live tram ETAs Travel South Yorkshire (TSY) already shows
on its website into a standard GTFS-Realtime `TripUpdates` feed, backed by a static GTFS feed for
the Supertram network. Any transport app should be able to consume the result unchanged.

The owner intends to **pitch this to TSY**. The deliverable is therefore a demonstrator that makes
TSY's own data legible as an open standard, not a production scraper. The pitch is: "your live
data already exists in your systems; publish it as GTFS-RT." The pattern follows the owner's
`Nottingham-Tram-GTFS` repository (Python; static GTFS built from version-controlled source data;
a separate realtime publisher writing `.pb` files).

## Goals

- Static GTFS (schedule) for the four Supertram lines (BLUE, YELL, PURP, TT), valid per the
  MobilityData `gtfs-validator` with zero errors.
- GTFS-RT `TripUpdates` that reference that static feed: per-stop delay, and cancellations as
  `CANCELED` trips.
- A source adapter boundary so TSY's own system could replace the demo source later.
- Replayable: recorded departure boards run through the same converter, so the demo is repeatable
  and works with no live access.
- Honest about quality: stop-level times at minute resolution, and partial live coverage.

## Non-goals

- **Service Alerts.** Deliberately out of scope for now (decided by the owner). The disruptions
  source is hand-edited HTML, and nothing in this design depends on it.
- **VehiclePositions.** Out until a `timetables/bus` payload is observed with real tram
  `status.location` data. Do not design for it yet.
- Fares, pathways, shapes beyond what the validator needs.
- A hosted production service.

## Anti-goals

- Anything that looks like abusing TSY's site before they have agreed: heavy polling, bypassing
  bot checks or CAPTCHAs, or using credentials that are not ours.
- Publishing a feed that claims precision it does not have (second-level times, vehicle IDs).
- A GTFS-RT feed that references trips absent from the static feed.

## Constraints

- No official static GTFS exists that I found. Searches show tram timetables only as PDFs on
  travelsouthyorkshire.com, an empty data.gov.uk listing for the old SYPTE, and `tnds` named as a
  source on the live ETA responses. Whether the tram timetable exists as TNDS (TransXChange) or
  can be obtained from BODS is **not verified**.
- Timetable data may carry licensing limits, as in Nottingham (`LICENSING.md`). Keep outputs
  private until reuse rights are clear.
- The live source is TSY's journey-planner site, behind Radware bot protection. A normal browser
  works; scripted `curl` was blocked, and a CAPTCHA appeared once.
- Four lines share a section of track in the city centre, so a stop alone never identifies a trip.

## What was learned about the live source (recon, 2026-11-27)

All findings come from the site's own public scripts and a handful of one-off page loads.

- Host: `journeyplanner.travelsouthyorkshire.com/jpapi/api/`, a proxy for TransportAPI.com
  (`v3/uk/bus/stop_timetables`). Calls carry a per-session token in the path.
- Stop board: `GET departures/bus/{token}/{atco}` (JSON). Trams are served by the "bus" endpoint.
  Each departure has `line`, `dir`, `direction`, `operator` (`SYFT`), `aimed_departure_time`,
  `expected_departure_date/time`, `best_departure_estimate`, `source` (`tnds, Vix`),
  `status.cancellation`, `status.occupancy`. There is no trip ID, vehicle ID or position.
- Live coverage is partial: at one stop only 2 of 26 departures had expected times; at another,
  none. Two bunched YELL trams showed one 16 minutes late.
- Stop IDs are NaPTAN ATCO codes, e.g. `9400ZZSYCAT1` (Cathedral to City Hall) and
  `9400ZZSYCAT2` (Cathedral from City Hall). Stop search is `destinations/{token}/{term}&type=…`.
- Lines seen: BLUE (to Malin Bridge, Herdings Park), YELL (to Middlewood, Meadowhall), TT (Tram
  Train, to Rotherham Parkgate). PURP not yet observed.
- Other routes found in site scripts but unseen: `timetables/bus/{token}/{operator}/{line}/{dir}`
  (possible positions), `departures/train`, `destinations/busstops`, `businesstimetables/operators`.
  `disruptions/` is commented-out dead code. The live disruptions page is Kentico HTML.
- Third-party API credentials must never be used, stored or published; sanitise response `id`
  fields before anything reaches disk.

## Approaches considered

1. **Static GTFS plus `TripUpdates` (chosen).** Build the static feed, then match ETAs to its
   trips. Most complete; the static feed is the largest piece of work and may have licensing limits.
2. `TripUpdates` only with synthetic trip IDs. Faster, but unusable by apps without a static feed.
3. Recorded-data demo only. Safe but proves less and shows TSY nothing of their own system.

The owner chose approach 1.

## Decided by the owner

- Approach 1, for a TSY pitch.
- Alerts excluded.
- **Timetable source.** Start with a short timeboxed check of TNDS and BODS for the tram
  timetable. If neither has it, **stop and ask the owner** before any PDF transcription. Do not
  start hand-building the static feed unasked. The zero-validator-errors goal applies even if the
  feed is later hand-built.
- **Definition of done for the proof of concept.** (a) A static GTFS feed that passes
  `gtfs-validator` with zero errors. (b) A converter that correctly matches recorded boards to
  trips, with tests that include a delayed or bunched-trams case. (c) A replayed `trip-updates.pb`
  that loads in a GTFS-RT consumer, such as the gtfs-mcp tool. Showing it in a real transport app
  is a bonus, not a requirement.

## Calls made by the author (not yet agreed)

- Python, matching the Nottingham repo.
- Source adapter with **replay as the default** and a **live adapter off by default**, used only for
  short, low-rate sessions.
- `TripUpdates` only (no `VehiclePositions`).
- Trip matching key: line, direction, stop and aimed time. Delay is expected minus aimed, in
  seconds, from minute-resolution inputs.

## Shape of the work (for the builder)

1. Obtain tram timetable data and build static GTFS (routes, stops from NaPTAN ATCO codes,
   trips, stop_times, calendar). Validate with `gtfs-validator`.
2. Source adapter interface; replay adapter reading recorded boards; live adapter for the
   `departures/bus` JSON, polite and rate-limited.
3. Matcher from board rows to static `trip_id`s, with explicit handling of unmatched rows.
4. Publisher writing `trip-updates.pb` (and a JSON mirror for debugging), `FULL_DATASET`.
5. Tests with recorded fixtures, including the shared city-centre section and the bunched-trams case.

## Left to the builder

- Module layout, CLI, packaging, and test tooling (Nottingham's conventions are a good default).
- Poll interval within the polite range, backoff, timeouts, and user agent text.
- How to treat rows with no live data (omit versus scheduled-only `TripUpdate`s).
- Handling of departures past midnight, service days, and bank holiday calendars.

## Resolutions from the builder check (author's calls, not yet agreed unless noted)

- **Nottingham reference is available** at `the owner's Nottingham-Tram-GTFS repository`
  (`net_gtfs/`: `gtfs_io.py`, `writer.py`, `validate.py`, and the protobuf publisher in
  `service_alerts.py`). Reuse its layout and, where sensible, its GTFS writing, validation and
  protobuf code. Its Nottingham-specific code (fares, lifts, NET alerts) is not reused.
- **Scope of "four lines".** In scope are the routes and stops TSY lists as Supertram: four routes
  and 51 stops across Sheffield and Rotherham, including Tram Train stops that appear on TSY's
  Supertram boards (e.g. Rotherham Parkgate). The builder may design the static route and
  `direction_id` structure around TSY's `line` and `dir` values (`inbound`/`outbound`).
- **Matcher collisions.** If two board rows share line, direction, stop and aimed time, pair them
  with scheduled trips in order and flag the pair in the output. Rows with no match are logged and
  omitted, never invented. Service-day handling follows the static calendar in `Europe/London`.
- **Delivery.** Local files only: `trip-updates.pb` and a JSON mirror, plus a documented one-line
  command to serve them over HTTP for local testing. No hosting.
- **Replay pacing.** Replay advances the feed timestamp through the recorded boards in order, at a
  configurable speed (real time by default), so the demo looks like a live feed.
- **Fixtures do not exist yet.** The recon payloads were not saved. A one-off capture is needed:
  the owner runs a small console snippet in their own browser at a few stops, at a few times of
  day, in a handful of page loads in total, and the output is saved as fixtures. It must include a
  city-centre shared stop and, if one occurs, a delayed or bunched case. The builder must not
  capture by script.

## Open questions

- Is the tram timetable available as TNDS/TransXChange or on BODS? To be settled by the first
  timeboxed step. If not, stop and ask the owner (see "Decided by the owner").
- Does the `timetables/bus` API return real tram positions? Not needed now.
- What may be redistributed? Needs a conversation with TSY.
