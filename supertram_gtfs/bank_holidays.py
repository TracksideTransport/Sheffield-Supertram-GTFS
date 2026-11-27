"""England bank-holiday dates keyed by the names TransXChange uses in OperatingProfile."""

from __future__ import annotations

from datetime import date, timedelta


KNOWN_BANK_HOLIDAYS = frozenset({
    "NewYearsDay", "NewYearsDayHoliday", "GoodFriday", "EasterMonday", "MayDay", "SpringBank",
    "LateSummerBankHolidayNotScotland", "ChristmasEve", "ChristmasDay", "ChristmasDayHoliday",
    "BoxingDay", "BoxingDayHoliday", "NewYearsEve",
})


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _first_monday(year: int, month: int) -> date:
    d = date(year, month, 1)
    return d + timedelta(days=(7 - d.weekday()) % 7)


def _last_monday(year: int, month: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=d.weekday())


def bank_holiday_dates(year: int) -> dict[str, date]:
    out: dict[str, date] = {
        "NewYearsDay": date(year, 1, 1),
        "GoodFriday": _easter(year) - timedelta(days=2),
        "EasterMonday": _easter(year) + timedelta(days=1),
        "MayDay": _first_monday(year, 5),
        "SpringBank": _last_monday(year, 5),
        "LateSummerBankHolidayNotScotland": _last_monday(year, 8),
        "ChristmasEve": date(year, 12, 24),
        "ChristmasDay": date(year, 12, 25),
        "BoxingDay": date(year, 12, 26),
        "NewYearsEve": date(year, 12, 31),
    }
    jan1 = date(year, 1, 1).weekday()
    if jan1 >= 5:  # Saturday or Sunday: substitute is the following Monday
        out["NewYearsDayHoliday"] = date(year, 1, 1) + timedelta(days=7 - jan1)
    dec25 = date(year, 12, 25).weekday()
    if dec25 == 4:  # Friday: Boxing Day is a Saturday
        out["BoxingDayHoliday"] = date(year, 12, 28)
    elif dec25 == 5:  # Saturday: Boxing Day is a Sunday
        out["ChristmasDayHoliday"] = date(year, 12, 27)
        out["BoxingDayHoliday"] = date(year, 12, 28)
    elif dec25 == 6:  # Sunday: Boxing Day is Monday
        out["ChristmasDayHoliday"] = date(year, 12, 27)
    return out
