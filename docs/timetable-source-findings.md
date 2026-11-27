# Timetable source findings (2026-11-27)

Decision: **TXC_AVAILABLE via TNDS (confirmed 2026-11-27 from `servicereport.csv`).**

## Checked

- **BODS** (`data.bus-data.dft.gov.uk/timetable/`): operator/NOC search returns "no results" for
  `SYFT`, `Supertram` and `Travel South Yorkshire`. Scripted requests get HTTP 403 (not worked
  around); the public site search was read in a browser. BODS is bus-focused, so trams are not
  published there. Its area list has "National - National Tram" and "South Yorkshire", but no
  Supertram dataset surfaced.
- **TNDS (Traveline National Dataset):** described as covering bus, light rail, tram and ferry in
  Great Britain, in TransXChange XML, updated weekly. TSY's own ETA responses cite
  `source: "tnds, Vix"` for Supertram departures, which strongly suggests Supertram timetables
  are in TNDS. Not yet confirmed from the data itself.
- **TSY pages:** timetables are PDFs only.

## Access (TNDS)

TNDS is distributed to registered users (free registration with Traveline; contact
`tnds@traveline.info` for the South Yorkshire region). Creating the account and any credentials is
the owner's step. Licence terms to be read from the registration page before redistribution.

## Next

Owner: register for TNDS, download the South Yorkshire TransXChange files, and place them in
`data/source/` (git-ignored). Until then, Tasks 2, 5, 6, 7, 8, 9 proceed with synthetic fixtures;
Tasks 3, 4 real-data steps and Task 10 wait on the file.

## Update 2026-11-27: confirmed

`servicereport.csv` (TNDS FTP root, dated 26 Nov 2026) lists Supertram under region `Y`, operator
`SYFTL`, national operator code `SYFT`, data source `LA`:

| Line | Description | Document start dates |
|---|---|---|
| BLUE | Halfway - Malin Bridge; Herdings Park - Malin Bridge | 2026-11-01, 12-03, 12-13, 12-24 |
| YELL | Meadowhall - Middlewood | 2026-11-01, 12-03, 12-13, 12-24 |
| PURP | Herdings Park - Meadowhall | 2026-12-03, 12-13 |
| TT | Parkgate - Cathedral (Sheffield) | 2026-11-01, 12-03, 12-13, 12-24 |

All four lines are present. Each line has several documents with different start dates (timetable
versions), some in the future relative to today. The static build must combine them into correct
service periods in `calendar`/`calendar_dates`, not just take one.

Fetch: `Y.zip` from the FTP root (about 170 MB). The owner downloads it (the FTP login needs their
password) into `data/source/`. Licence terms still to be read before redistribution.
