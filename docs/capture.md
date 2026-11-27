# Capturing real fixtures

Real boards are captured by the owner, in their own browser, never by script.

1. Open a TSY live-departures page for a tram stop, e.g.
   `https://journeyplanner.travelsouthyorkshire.com/?stoptype=tram_stop&fromcode=9400ZZSYCAT2`.
2. Paste `tools/capture.js` into the browser console and run it. It downloads one sanitised JSON
   file named `{ATCO}_{UTC timestamp}.json`. It makes one request, then stops.
3. Put the files in `tests/fixtures/boards/real/`.

What to capture, in a **handful of page loads in total** (no polling):
- A city-centre shared stop (`9400ZZSYCAT1` and `9400ZZSYCAT2`).
- Two or three other stops across the lines (BLUE, YELL, PURP, TT).
- A few times of day, ideally including a delayed or bunched case.

Check no credentials remain: `grep -ri app_key tests/fixtures` must print nothing.

## Real boards already captured

`tests/fixtures/boards/real/` holds six boards captured on 2026-11-27 around 17:13-17:15 UTC from
the TSY pages (via the browser pane, one page load each, sanitised, rows trimmed to the fields the
parser reads): Cathedral (both platforms), Meadowhall Interchange, Malin Bridge, Herdings Park and
Rotherham Parkgate. Only the Cathedral towards Meadowhall board had live times (two YELL trams,
+16 and +8 minutes, plus a scheduled echo of the 17:16 departure). Capture more at other times of
day, especially disruptions, to widen the replay set.
