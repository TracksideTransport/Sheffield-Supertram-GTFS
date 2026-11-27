"""Parse a TransXChange 2.x document (one TNDS file) into plain dataclasses.

TNDS stop points carry only ATCO code and name; coordinates come from NaPTAN elsewhere.
Journey times are the departure time plus the running total of ``RunTime`` (and ``WaitTime``)
along the journey pattern's timing links. Unknown day tags raise ``TxcError`` instead of being
guessed. Parsing uses ``defusedxml`` because the files are downloaded, untrusted data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as safe_et

from supertram_gtfs.bank_holidays import KNOWN_BANK_HOLIDAYS

NS = "{http://www.transxchange.org.uk/}"
_MON_SUN = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY_TAGS = {
    "Monday": ("mon",), "Tuesday": ("tue",), "Wednesday": ("wed",), "Thursday": ("thu",),
    "Friday": ("fri",), "Saturday": ("sat",), "Sunday": ("sun",),
    "MondayToFriday": _MON_SUN[:5], "MondayToSaturday": _MON_SUN[:6], "MondayToSunday": _MON_SUN,
    "Weekend": ("sat", "sun"), "SaturdayToSunday": ("sat", "sun"),
}
_DURATION = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


class TxcError(ValueError):
    """The document has a shape this parser does not understand."""


@dataclass(frozen=True)
class TxcStop:
    atco: str
    name: str


@dataclass(frozen=True)
class TxcCall:
    atco: str
    arrival_s: int
    departure_s: int


@dataclass(frozen=True)
class TxcJourney:
    code: str
    line: str
    direction: str
    headsign: str
    days: frozenset[str]
    bank_holiday_operation: frozenset[str]
    bank_holiday_non_operation: frozenset[str]
    special_operation: tuple[tuple[date, date], ...]
    special_non_operation: tuple[tuple[date, date], ...]
    calls: tuple[TxcCall, ...]


@dataclass(frozen=True)
class TxcDocument:
    service_code: str
    line: str
    start_date: date
    end_date: date | None
    stops: tuple[TxcStop, ...]
    journeys: tuple[TxcJourney, ...]


def _t(el: Element | None, path: str) -> str:
    found = el.find(path) if el is not None else None
    if found is None or not (found.text or "").strip():
        raise TxcError(f"missing element {path}")
    return found.text.strip()


def _seconds(duration: str) -> int:
    m = _DURATION.match(duration)
    if not m:
        raise TxcError(f"unsupported duration {duration!r}")
    h, mi, s = (int(g or 0) for g in m.groups())
    return h * 3600 + mi * 60 + s


def _clock(hhmmss: str) -> int:
    h, m, s = (int(p) for p in hhmmss.split(":"))
    return h * 3600 + m * 60 + s


def _date(text: str) -> date:
    return date.fromisoformat(text.strip())


def _days(profile: Element | None) -> frozenset[str]:
    out: set[str] = set()
    if profile is None:
        return frozenset(_MON_SUN)
    for el in profile.iterfind(f"{NS}RegularDayType/{NS}DaysOfWeek/*"):
        name = el.tag.removeprefix(NS)
        if name not in _DAY_TAGS:
            raise TxcError(f"unknown day-of-week tag {name!r}")
        out.update(_DAY_TAGS[name])
    return frozenset(out)


def _bank_holidays(profile: Element | None, which: str) -> frozenset[str]:
    if profile is None:
        return frozenset()
    names = frozenset(el.tag.removeprefix(NS)
                      for el in profile.iterfind(f"{NS}BankHolidayOperation/{NS}{which}/*"))
    unknown = names - KNOWN_BANK_HOLIDAYS
    if unknown:
        raise TxcError(f"unsupported bank holiday name(s): {', '.join(sorted(unknown))}")
    return names


def _ranges(profile: Element | None, which: str) -> tuple[tuple[date, date], ...]:
    if profile is None:
        return ()
    return tuple((_date(_t(r, f"{NS}StartDate")), _date(_t(r, f"{NS}EndDate")))
                 for r in profile.iterfind(f"{NS}SpecialDaysOperation/{NS}{which}/{NS}DateRange"))


def parse_txc(path: Path) -> TxcDocument:
    root = safe_et.parse(path).getroot()
    stops = tuple(TxcStop(_t(s, f"{NS}StopPointRef"), _t(s, f"{NS}CommonName"))
                  for s in root.iterfind(f"{NS}StopPoints/{NS}AnnotatedStopPointRef"))
    sections: dict[str, list[tuple[str, str, int, int]]] = {}
    for sec in root.iterfind(f"{NS}JourneyPatternSections/{NS}JourneyPatternSection"):
        sections[sec.get("id")] = [
            (_t(link, f"{NS}From/{NS}StopPointRef"), _t(link, f"{NS}To/{NS}StopPointRef"),
             _seconds(_t(link, f"{NS}RunTime")),
             _seconds(link.findtext(f"{NS}WaitTime") or "PT0S"))
            for link in sec.iterfind(f"{NS}JourneyPatternTimingLink")]
    service = root.find(f"{NS}Services/{NS}Service")
    if service is None:
        raise TxcError("no Service element")
    line = _t(service, f"{NS}Lines/{NS}Line/{NS}LineName")
    period = service.find(f"{NS}OperatingPeriod")
    end = period.findtext(f"{NS}EndDate") if period is not None else None
    patterns = {}
    for jp in service.iterfind(f"{NS}StandardService/{NS}JourneyPattern"):
        refs = [r.text.strip() for r in jp.iterfind(f"{NS}JourneyPatternSectionRefs")]
        patterns[jp.get("id")] = (_t(jp, f"{NS}Direction"), _t(jp, f"{NS}DestinationDisplay"), refs)
    service_profile = service.find(f"{NS}OperatingProfile")
    journeys = []
    for vj in root.iterfind(f"{NS}VehicleJourneys/{NS}VehicleJourney"):
        direction, headsign, refs = patterns[_t(vj, f"{NS}JourneyPatternRef")]
        profile = vj.find(f"{NS}OperatingProfile")
        profile = profile if profile is not None else service_profile
        clock = _clock(_t(vj, f"{NS}DepartureTime"))
        links = [link for ref in refs for link in sections[ref]]
        if not links:
            raise TxcError("journey pattern has no timing links")
        calls = [TxcCall(links[0][0], clock, clock)]
        for _from, to, run, wait in links:
            clock += run
            calls.append(TxcCall(to, clock, clock + wait))
            clock += wait
        journeys.append(TxcJourney(
            code=_t(vj, f"{NS}VehicleJourneyCode"), line=line, direction=direction, headsign=headsign,
            days=_days(profile),
            bank_holiday_operation=_bank_holidays(profile, "DaysOfOperation"),
            bank_holiday_non_operation=_bank_holidays(profile, "DaysOfNonOperation"),
            special_operation=_ranges(profile, "DaysOfOperation"),
            special_non_operation=_ranges(profile, "DaysOfNonOperation"),
            calls=tuple(calls)))
    return TxcDocument(_t(service, f"{NS}ServiceCode"), line, _date(_t(period, f"{NS}StartDate")),
                       _date(end) if end else None, stops, tuple(journeys))
