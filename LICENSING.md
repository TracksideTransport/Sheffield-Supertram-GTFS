# Licensing and data provenance

Keep built outputs (`build/`) **private** until reuse rights are confirmed with the data owners.

| Data | Source | Terms | Status |
|---|---|---|---|
| Timetables (`data/source/`, `build/supertram-gtfs.zip`) | Traveline National Dataset (TNDS), region Y, operator SYFTL, obtained via the owner's registered FTP account | Described as Open Government Licence by some sources, but a Transport Scotland document says third-party use needs a signed agreement. **Not verified.** | Owner to read the TNDS licence agreement from the registration; contact `tnds@traveline.info` if unclear. Do not redistribute until then. |
| Stop coordinates (`data/config/stop_coords.csv`) | NaPTAN, DfT API (`atcoAreaCodes=940`, national tram area) | Open Government Licence (published open data) | Attribute NaPTAN / DfT. |
| Shapes and route colours (`data/sources/osm-tram-relations.json`, `shapes.txt`, `routes.txt` colours) | OpenStreetMap `route=tram` relations via the Overpass API (fetched 2026-11-27) | **ODbL**: attribution ("© OpenStreetMap contributors") is required and is written to `attributions.txt`. ODbL is also share-alike for *derivative databases*; whether a feed containing OSM-derived shapes counts as one (rather than a "produced work") is for the owner to decide before publishing. Stripping `shapes.txt` removes the question. | Do not publish the feed with shapes until this is decided. |
| Live boards (test fixtures) | TSY journey planner, which proxies TransportAPI (`source: "tnds, Vix"`) | Not open data; unofficial use | Fixtures are captured by the owner in their own browser, sanitised of credentials, kept in tests only. Do not publish a live feed built from the public site. |

This project never uses, stores, logs or publishes third-party API credentials: live-board fixtures
are sanitised before they are saved, and the fixture loader refuses any file containing
credential-like fields.
