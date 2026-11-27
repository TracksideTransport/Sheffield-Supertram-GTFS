# Supertram GTFS + GTFS-RT Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a static GTFS feed for the Sheffield Supertram and a GTFS-Realtime `TripUpdates` publisher that matches TSY's live stop boards to that feed, as a demonstrator for a pitch to Travel South Yorkshire.

**Architecture:** A static GTFS build (from TransXChange if the timetable source check succeeds) feeds an index. A `DepartureSource` adapter (replay by default, live off by default) yields parsed stop boards. A matcher pairs board rows to scheduled trips, and a publisher writes `trip-updates.pb` plus a JSON mirror.

**Tech Stack:** Python 3 (stdlib `xml`, `csv`, `zoneinfo`, `urllib`), `gtfs-realtime-bindings==2.2.0`, `pytest`, MobilityData `gtfs-validator` jar.

**Spec:** `docs/superpowers/specs/2026-11-27-supertram-gtfs-rt-design.md`. Reference repo (read-only): `the owner's Nottingham-Tram-GTFS repository` (`net_gtfs/gtfs_io.py`, `writer.py`, `validate.py`, protobuf code in `service_alerts.py`). Copy small helpers; do not import from it.

## Global Constraints

- Scope: `TripUpdates` only. **No Service Alerts. No VehiclePositions.**
- Static feed must pass `gtfs-validator` with **zero errors**.
- Lines in scope: the four TSY lists as Supertram (BLUE, YELL, PURP, TT); stops are NaPTAN ATCO codes (e.g. `9400ZZSYCAT2`); all times `Europe/London` via `zoneinfo`, never fixed offsets.
- Delay = expected minus aimed, in **seconds**, from **minute-resolution** inputs. Never invent vehicle IDs, positions or sub-minute precision.
- Rows with no live expected time are omitted from `TripUpdates` (consumers fall back to the schedule). Cancelled rows become `CANCELED` trips.
- Replay is the default source. The live adapter is **off by default**, polite (poll interval >= 60 s, descriptive User-Agent, timeout, backoff), and **never bypasses, solves or works around** bot checks or CAPTCHAs: on a block it stops and reports.
- **Never store, log or publish** API credentials. Sanitise response `id` fields before anything is written to disk.
- Local files only: no hosting. Keep built outputs private until reuse rights are clear (see `LICENSING.md`, Task 10).
- Fixtures are captured by the owner in their own browser, never by script.
- **Stop and ask the owner** if no TransXChange/TNDS/BODS tram timetable is found (Task 1). Do not start PDF transcription.

## Review Focus

- A live row expected **earlier** than aimed: negative delay, not clamped to zero.
- Aimed time **after midnight** on the service day (GTFS times > 24:00:00), including a row dated the next calendar day.
- Two rows with identical line, direction, stop and aimed time (bunched trams): paired in order and flagged, never duplicated onto one trip.
- A response that is **not** a board: HTML bot-check page, empty `departures`, missing keys, unknown line code (e.g. `PURP` not yet seen) or a stop not in the static feed: logged, skipped, previous feed kept, no crash.
- Credentials leaking: API credentials must not appear in any fixture, output file or log.

---

### Task 1: Scaffold, environment, and timetable source check (gate)

**Files:**
- Create: `requirements.txt`, `.gitignore`, `supertram_gtfs/__init__.py`, `tests/__init__.py`, `docs/timetable-source-findings.md`

**Interfaces:**
- Produces: package `supertram_gtfs`; a recorded decision in `docs/timetable-source-findings.md` stating one of `TXC_AVAILABLE` (with URL, licence, access method) or `NONE_FOUND`.

- [ ] **Step 1:** `git init`; create a venv; write `requirements.txt` (`gtfs-realtime-bindings==2.2.0`, `pytest`); `.gitignore` excludes `.venv/`, `build/`, `__pycache__/`, `*.zip`. Install.
- [ ] **Step 2:** Add `tests/test_smoke.py::test_package_imports` asserting `import supertram_gtfs` and `from google.transit import gtfs_realtime_pb2` succeed. Run `pytest -q`; expected PASS.
- [ ] **Step 3: Timeboxed source check (max ~1 hour).** Look for the Supertram timetable as TransXChange: BODS dataset search (operator "South Yorkshire Supertram / SYFT / Travel South Yorkshire", mode tram), Traveline National Dataset (TNDS), and TSY's own pages. Record in `docs/timetable-source-findings.md`: result, URL, licence terms, whether an account or API key is needed.
- [ ] **Step 4:** If a source needs an account/key, **ask the owner** to provide it; do not register accounts yourself. If `NONE_FOUND`, **stop and ask the owner** how to proceed. Do not continue to Task 2.
- [ ] **Step 5: Commit** `chore: scaffold project and record timetable source findings`.

### Task 2: Board model, parser, and sanitiser

**Files:**
- Create: `supertram_gtfs/board.py`
- Test: `tests/test_board.py`, `tests/fixtures/boards/cat2_2026-11-27T155453Z.json` (synthetic, built from the recon values below)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Departure(line: str, dir: str, headsign: str, aimed: datetime, expected: datetime | None, cancelled: bool)`; datetimes tz-aware `Europe/London`.
  - `@dataclass(frozen=True) Board(stop_id: str, fetched_at: datetime, departures: tuple[Departure, ...])`; `fetched_at` UTC.
  - `parse_board(payload: dict, stop_id: str) -> Board`; raises `BoardSchemaError` if `departures.all` or `request_time` is missing, or a row lacks `line`/`aimed_departure_time`/`date`.
  - `sanitise_payload(payload: dict) -> dict`: returns a copy with every `id` key removed (top level and per departure).
  - `class BoardSchemaError(ValueError)`.

Recon values for the fixture (stop `9400ZZSYCAT2`, request_time `2026-11-27T15:54:53+00:00`): YELL/inbound/Meadowhall aimed 15:52 expected 16:08; YELL/inbound/Meadowhall aimed 16:04 expected 16:08; BLUE/Herdings Park aimed 15:56 not live; TT/Rotherham Parkgate aimed 16:00 not live. The fixture has no `id` fields.

- [ ] **Step 1: Failing tests:** `test_parse_board_live_rows` (the two YELL rows have `expected` 16:08 Europe/London and the delays implied are 960 s and 240 s once matched later), `test_parse_board_non_live_rows_have_none_expected`, `test_parse_board_missing_departures_raises`, `test_sanitise_removes_every_id_key`, `test_no_fixture_contains_app_key` (scans `tests/fixtures/**` for the strings `app_key` and `app_id`).
- [ ] **Step 2:** Run; expected FAIL (module missing).
- [ ] **Step 3:** Implement as above. Combine `date` + `aimed_departure_time` / `expected_departure_date` + `expected_departure_time` with `ZoneInfo("Europe/London")`; `cancelled` from `status.cancellation.value`.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: parse TSY stop boards and sanitise credentials`.

### Task 3: TransXChange to internal timetable

*(Applies only when Task 1 recorded `TXC_AVAILABLE`.)*

**Files:**
- Create: `supertram_gtfs/txc.py`
- Test: `tests/test_txc.py`, `tests/fixtures/txc/mini.xml` (small hand-trimmed sample of the real file: one route, two journeys, one day type)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) TxcStop(atco: str, name: str, lat: float, lon: float)`
  - `@dataclass(frozen=True) TxcCall(atco: str, arrival_s: int, departure_s: int)`; seconds after midnight of the service day, may exceed 86400.
  - `@dataclass(frozen=True) TxcJourney(journey_id: str, line: str, direction: str, headsign: str, days: frozenset[str], calls: tuple[TxcCall, ...])`
  - `parse_txc(path: Path) -> tuple[list[TxcStop], list[TxcJourney]]`

- [ ] **Step 1: Failing tests:** `test_parse_txc_stops_have_atco_and_coords`, `test_parse_txc_journey_calls_are_cumulative_seconds`, `test_parse_txc_journey_after_midnight_exceeds_86400`, `test_parse_txc_day_types_mapped_to_mon_sun_names`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement with `xml.etree.ElementTree` (namespace-aware), summing `RunTime` and `WaitTime` per `JourneyPatternTimingLink`.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: parse TransXChange tram timetable`.

### Task 4: Static GTFS writer, calendar, and validation

**Files:**
- Create: `supertram_gtfs/gtfs_io.py`, `supertram_gtfs/static_feed.py`, `supertram_gtfs/validate.py`, `data/config/agency.csv`, `data/config/lines.csv`
- Test: `tests/test_static_feed.py`

**Interfaces:**
- Consumes: `parse_txc` from Task 3.
- Produces:
  - `write_gtfs(root: Path, filename: str, fieldnames: list[str], rows: list[dict]) -> Path` (copy the pattern from Nottingham's `gtfs_io.py`).
  - `build_static(txc_path: Path, config_dir: Path, out_dir: Path) -> Path`: writes `agency, routes, stops, trips, stop_times, calendar` and `build/supertram-gtfs.zip`; `trip_id` is `{journey_id}` unique per service day type; `stop_id` is the ATCO code.
  - `data/config/lines.csv` columns `line,dir,route_id,direction_id`; one row per `(line, dir)` seen in the timetable; the builder fills it by matching `TxcJourney.direction` to the board `dir` values `inbound`/`outbound` using headsigns (Malin Bridge/Middlewood are `outbound` from Cathedral CAT1; Meadowhall/Herdings Park are `inbound` from CAT2). Confirm against the data and record the mapping with a comment row.
  - `run_canonical_validator(zip_path: Path, jar: Path | None = None) -> bool | None` (copy pattern from Nottingham `validate.py`; `None` when the jar is absent).
  - `validate_feed(root: Path) -> list[str]`: internal consistency errors (every `stop_times.stop_id` in `stops`, times non-decreasing per trip, every trip's `route_id` in `routes`).

- [ ] **Step 1: Failing tests:** `test_build_static_writes_required_files`, `test_trip_stop_times_non_decreasing`, `test_after_midnight_times_use_24h_plus`, `test_every_stop_time_stop_exists`, `test_lines_csv_covers_every_route_direction`, `test_internal_validation_passes_on_mini_feed`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Calendar from TXC day types; add `calendar_dates` only if the source gives exceptions (bank holidays); otherwise note it as a known gap in `README.md`.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5:** Download the MobilityData `gtfs-validator` jar to `tools/` (git-ignored). Run it on the real build; expected **0 errors**. Fix and rebuild until clean. Record warnings in `docs/validation-notes.md`.
- [ ] **Step 6: Commit** `feat: build and validate static Supertram GTFS`.

### Task 5: Capture snippet and fixture loader

**Files:**
- Create: `tools/capture.js`, `supertram_gtfs/fixtures.py`, `docs/capture.md`
- Test: `tests/test_fixtures.py`

**Interfaces:**
- Produces:
  - `tools/capture.js`: a console snippet for the owner's own browser, run on a TSY live-departures page. It hooks `XMLHttpRequest`, calls the page's own `updateModalDepartures(<atco>)` once, strips every `id` key in the browser, and downloads `{stop_id}_{UTC timestamp}.json`.
  - `load_fixture_dir(path: Path) -> list[Board]` ordered by `fetched_at`; raises `BoardSchemaError` on a bad file, and refuses any file containing `app_key` or `app_id`.

- [ ] **Step 1: Failing tests:** `test_load_fixture_dir_orders_by_fetched_at`, `test_load_fixture_dir_rejects_credentials`, `test_load_fixture_dir_skips_non_json_files`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. `docs/capture.md` tells the owner exactly what to capture: a city-centre shared stop (e.g. `9400ZZSYCAT1`, `9400ZZSYCAT2`), plus 2-3 other stops across the lines, at a few times of day, **a handful of page loads in total**, no polling, ideally including a delayed or bunched case. Ask the owner to run it and drop files into `tests/fixtures/boards/real/`.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: capture snippet and fixture loader`.

### Task 6: Source adapters (replay and live)

**Files:**
- Create: `supertram_gtfs/sources.py`
- Test: `tests/test_sources.py`

**Interfaces:**
- Consumes: `Board`, `parse_board`, `sanitise_payload`, `load_fixture_dir`.
- Produces:
  - `class DepartureSource(Protocol)`: `def boards(self) -> Iterator[Board]`.
  - `ReplaySource(fixture_dir: Path, speed: float = 1.0, sleep: Callable[[float], None] = time.sleep)`: yields boards in `fetched_at` order, sleeping `(gap / speed)` between boards (`speed=0` means no sleep).
  - `class SourceBlocked(RuntimeError)`; `class SourceError(RuntimeError)`.
  - `LiveSource(stop_ids: list[str], fetch: Callable[[str], dict], min_interval_s: int = 60, sleep=time.sleep, now=time.time)`: yields one parsed board per stop per cycle; enforces `min_interval_s >= 60` (raises `ValueError` below); raises `SourceBlocked` on HTTP 403/429 or a non-JSON body; backs off on 5xx.
  - `HttpFetch(user_agent: str, timeout_s: float = 10)`: callable that gets the journey-planner page, reads the per-session token from the `cryptoToken` hidden input, and requests `jpapi/api/departures/bus/{token}/{atco}`. It sends a descriptive User-Agent, never follows redirects to another host, and raises `SourceBlocked` if the page is a bot check.

- [ ] **Step 1: Failing tests:** `test_replay_yields_boards_in_order`, `test_replay_sleeps_scaled_gaps` (inject `sleep`), `test_replay_speed_zero_never_sleeps`, `test_live_rejects_interval_under_60`, `test_live_raises_source_blocked_on_403`, `test_live_raises_source_blocked_on_html_body`, `test_live_does_not_write_credentials_from_ids` (a response containing `id` URLs with `app_key` produces a `Board` and sanitised payload with no `app_key`).
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. `HttpFetch` is exercised only through an injected fake transport in tests; no network in tests.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: replay and live departure sources`.

### Task 7: Static index and matcher

**Files:**
- Create: `supertram_gtfs/index.py`, `supertram_gtfs/matcher.py`
- Test: `tests/test_matcher.py`, `tests/fixtures/static_mini/` (hand-written GTFS: routes YELL/BLUE/TT, stops incl. `9400ZZSYCAT2`, trips with 15:52 and 16:04 YELL departures at CAT2 and one trip running past midnight)

**Interfaces:**
- Consumes: `Board`, `Departure`; static feed directory; `data/config/lines.csv`.
- Produces:
  - `@dataclass(frozen=True) TripStop(trip_id: str, route_id: str, direction_id: int, stop_sequence: int)`.
  - `StaticIndex.load(feed_dir: Path) -> StaticIndex`; `index.find(route_id: str, direction_id: int, stop_id: str, service_date: date, departure_s: int) -> list[TripStop]` (resolves `calendar`/`calendar_dates`; searches both `service_date` with `departure_s` and `service_date - 1 day` with `departure_s + 86400`).
  - `LineMap.load(path: Path) -> LineMap`; `.route_direction(line: str, dir: str) -> tuple[str, int] | None`.
  - `@dataclass(frozen=True) Match(trip_id: str, route_id: str, direction_id: int, start_date: str, stop_id: str, stop_sequence: int, delay_s: int | None, cancelled: bool, ambiguous: bool)`; `start_date` is `YYYYMMDD`.
  - `@dataclass(frozen=True) Unmatched(stop_id: str, line: str, aimed: datetime, reason: str)`.
  - `match_board(board: Board, index: StaticIndex, lines: LineMap) -> tuple[list[Match], list[Unmatched]]`.

- [ ] **Step 1: Failing tests:** `test_match_live_row_gets_delay_seconds` (YELL aimed 16:04 expected 16:08 gives `delay_s == 240`), `test_match_late_first_tram_960s` (aimed 15:52 expected 16:08 gives 960), `test_match_early_row_negative_delay`, `test_match_after_midnight_trip_matches_previous_service_day`, `test_match_duplicate_rows_paired_in_order_and_flagged_ambiguous`, `test_match_cancelled_row_sets_cancelled`, `test_non_live_row_has_delay_none`, `test_unknown_line_goes_to_unmatched`, `test_unknown_stop_goes_to_unmatched`, `test_unmatched_time_goes_to_unmatched_without_inventing_a_trip`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Pair duplicates with distinct candidate trips in `trip_id` order; if candidates are fewer than rows, the extra rows are `Unmatched("no remaining scheduled trip")`.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: static index and board-to-trip matcher`.

### Task 8: TripUpdates publisher

**Files:**
- Create: `supertram_gtfs/publisher.py`
- Test: `tests/test_publisher.py`

**Interfaces:**
- Consumes: `Match`.
- Produces:
  - `build_trip_updates(matches: Iterable[Match], *, generated_at: int) -> gtfs_realtime_pb2.FeedMessage`: `gtfs_realtime_version = "2.0"`, `incrementality = FULL_DATASET`, `header.timestamp = generated_at`. One entity per trip; entity id is the `trip_id`. Matches with `delay_s is None` and `cancelled is False` are omitted. Cancelled trips get `schedule_relationship = CANCELED` and no `stop_time_update`. Live trips get one `stop_time_update` per matched stop, sorted by `stop_sequence`, with `departure.delay = delay_s` and `stop_id` set. `TripDescriptor` carries `trip_id`, `route_id`, `direction_id`, `start_date`.
  - `write_outputs(feed: FeedMessage, out_dir: Path) -> None`: writes `trip-updates.pb` and `trip-updates.json` atomically (temp file then `os.replace`).
  - `feed_to_dict(feed: FeedMessage) -> dict`.

- [ ] **Step 1: Failing tests:** `test_header_is_full_dataset_v2`, `test_non_live_matches_are_omitted`, `test_cancelled_trip_has_canceled_relationship_and_no_stop_updates`, `test_two_stops_on_one_trip_merge_into_one_entity_sorted`, `test_delay_is_written_in_seconds`, `test_write_outputs_is_atomic_and_round_trips` (parse `trip-updates.pb` back and compare), `test_outputs_contain_no_credentials`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: GTFS-RT TripUpdates publisher`.

### Task 9: CLI, replay run, and serve

**Files:**
- Create: `supertram_gtfs/cli.py`, `supertram_gtfs/__main__.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces `python -m supertram_gtfs` with subcommands:
  - `build-static --txc PATH` writes `build/supertram-gtfs.zip`.
  - `replay --fixtures DIR [--speed N] --out build/rt` runs boards through match and publish, one feed write per board batch, using `ReplaySource`.
  - `live --stops ATCO[,ATCO...] --out build/rt` uses `LiveSource` with `HttpFetch`; refuses to start without `--i-understand-this-reads-a-third-party-site`, and on `SourceBlocked` logs the reason, **keeps the last good feed**, and exits non-zero.
  - `serve --dir build [--port 8000]` serves static files over HTTP on `127.0.0.1` only.
  - `run_once(boards: Iterable[Board], index: StaticIndex, lines: LineMap, out_dir: Path, generated_at: int) -> int` returns the number of trips published.

- [ ] **Step 1: Failing tests:** `test_replay_end_to_end_writes_feed_for_mini_fixture`, `test_live_requires_acknowledgement_flag`, `test_live_blocked_keeps_previous_feed`, `test_unmatched_rows_are_logged_not_fatal`, `test_serve_binds_loopback_only`.
- [ ] **Step 2:** Run; expected FAIL.
- [ ] **Step 3:** Implement. Log unmatched rows with stop, line and reason, never the raw payload.
- [ ] **Step 4:** Run; expected PASS.
- [ ] **Step 5: Commit** `feat: CLI with replay, live and serve`.

### Task 10: Demo run, consumer check, and documentation

**Files:**
- Create: `README.md`, `LICENSING.md`, `docs/pitch-notes.md` (the last is kept locally, not published)

- [ ] **Step 1:** Build the real static feed. Ask the owner to capture real fixtures per `docs/capture.md` (Task 5) if not already done.
- [ ] **Step 2:** Run `python -m supertram_gtfs replay --fixtures tests/fixtures/boards/real --speed 0 --out build/rt`. Expected: `build/rt/trip-updates.pb` and `.json`, no `app_key` in either (`grep -ri app_key build tests docs` returns nothing).
- [ ] **Step 3:** Run `python -m supertram_gtfs serve --dir build`, then register both the static zip and `trip-updates.pb` with the gtfs-mcp tool (`register_feed`) and confirm `trip_updates` returns the delayed trams with the expected delays. Record the result in the local pitch notes.
- [ ] **Step 4:** Write `README.md` (commands, data flow, known limits: minute resolution, partial live coverage, no positions, no alerts) and `LICENSING.md` (timetable terms from Task 1; outputs private until reuse rights are clear).
- [ ] **Step 5:** Run `pytest -q` and the validator once more; expected all pass and zero validator errors.
- [ ] **Step 6: Commit** `docs: README, licensing and pitch notes`.
