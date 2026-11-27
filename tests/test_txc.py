from datetime import date
from pathlib import Path

import pytest

from supertram_gtfs.txc import TxcError, parse_txc

MINI = Path(__file__).parent / "fixtures/txc/mini.xml"


def journeys():
    return {j.code: j for j in parse_txc(MINI).journeys}


def test_parse_txc_document_identity_and_period():
    doc = parse_txc(MINI)
    assert (doc.service_code, doc.line) == ("TT", "TT")
    assert (doc.start_date, doc.end_date) == (date(2026, 12, 3), date(2026, 12, 12))


def test_parse_txc_stops_have_atco_and_name():
    stops = {s.atco: s.name for s in parse_txc(MINI).stops}
    assert stops["9400ZZSYCAT1"] == "Cathedral To City Hall"
    assert len(stops) == 3


def test_parse_txc_journey_calls_are_cumulative_seconds():
    j = journeys()["VJ1"]
    assert [(c.atco, c.arrival_s, c.departure_s) for c in j.calls] == [
        ("9400ZZSYCIR1", 30000, 30000),
        ("9400ZZSYHYP1", 30120, 30120),
        ("9400ZZSYCAT1", 30330, 30330),
    ]
    assert (j.direction, j.headsign, j.line) == ("outbound", "Cathedral", "TT")


def test_parse_txc_journey_after_midnight_exceeds_86400():
    j = journeys()["VJ3"]
    assert j.calls[0].departure_s == 23 * 3600 + 55 * 60
    assert j.calls[-1].arrival_s == 86100 + 330 + 0 and j.calls[-1].arrival_s > 86400


def test_parse_txc_day_types_mapped_to_mon_sun_names():
    js = journeys()
    assert js["VJ1"].days == frozenset({"mon", "tue", "wed", "thu", "fri"})
    assert js["VJ2"].days == frozenset({"sun"})
    assert js["VJ3"].days == frozenset({"mon", "tue", "wed", "thu", "fri", "sat"})


def test_parse_txc_bank_holiday_and_special_days():
    js = journeys()
    assert js["VJ1"].bank_holiday_non_operation == frozenset({"ChristmasDay", "BoxingDay"})
    assert js["VJ1"].special_non_operation == ((date(2026, 12, 7), date(2026, 12, 8)),)
    assert js["VJ2"].bank_holiday_operation == frozenset({"MayDay"})
    assert js["VJ3"].bank_holiday_operation == frozenset()


def test_parse_txc_unknown_day_tag_raises(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text(MINI.read_text().replace("<Sunday/>", "<Fortnightly/>"))
    with pytest.raises(TxcError):
        parse_txc(bad)


def test_parse_txc_rejects_entity_declarations(tmp_path):
    hostile = tmp_path / "hostile.xml"
    text = MINI.read_text().replace(
        '<TransXChange', '<!DOCTYPE TransXChange [<!ENTITY lol "lol">]>\n<TransXChange', 1)
    hostile.write_text(text.replace("Cathedral To City Hall", "&lol;"))
    with pytest.raises(Exception) as err:
        parse_txc(hostile)
    assert "ntit" in type(err.value).__name__ or "ntit" in str(err.value)


def test_parse_txc_unknown_bank_holiday_name_raises(tmp_path):
    odd = tmp_path / "odd.xml"
    odd.write_text(MINI.read_text().replace("<ChristmasDay/><BoxingDay/>", "<AllBankHolidays/><BoxingDay/>", 1))
    with pytest.raises(TxcError):
        parse_txc(odd)
