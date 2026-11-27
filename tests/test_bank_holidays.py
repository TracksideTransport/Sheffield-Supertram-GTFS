from datetime import date

from supertram_gtfs.bank_holidays import bank_holiday_dates


def test_christmas_2026_dates():
    d = bank_holiday_dates(2026)
    assert d["ChristmasEve"] == date(2026, 12, 24)
    assert d["ChristmasDay"] == date(2026, 12, 25)
    assert d["BoxingDay"] == date(2026, 12, 26)
    assert d["BoxingDayHoliday"] == date(2026, 12, 28)  # 26 Dec 2026 is a Saturday
    assert "ChristmasDayHoliday" not in d  # 25 Dec 2026 is a Friday: no substitute
    assert d["NewYearsEve"] == date(2026, 12, 31)


def test_2027_dates():
    d = bank_holiday_dates(2027)
    assert d["NewYearsDay"] == date(2027, 1, 1)
    assert "NewYearsDayHoliday" not in d
    assert d["GoodFriday"] == date(2027, 3, 26)
    assert d["EasterMonday"] == date(2027, 3, 29)
    assert d["MayDay"] == date(2027, 5, 3)
    assert d["SpringBank"] == date(2027, 5, 31)
    assert d["LateSummerBankHolidayNotScotland"] == date(2027, 8, 30)


def test_weekend_christmas_substitutes():
    sat = bank_holiday_dates(2027)  # 25 Dec 2027 is a Saturday, 26 Dec a Sunday
    assert sat["ChristmasDayHoliday"] == date(2027, 12, 27)
    assert sat["BoxingDayHoliday"] == date(2027, 12, 28)
