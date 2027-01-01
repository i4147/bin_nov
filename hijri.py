#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement hijri.py, a date formatter that renders today's Gregorian date as a Persian (Jalali) calendar string with Persian digits, printed via faprint.

## Goal
Convert a Gregorian date to the Jalali calendar and output a string of the form: Persian weekday name, two spaces, Jalali day in Persian digits, two spaces, Jalali month name in Persian, two spaces, Jalali year in Persian digits. Run with no arguments it prints the string for today.

## Interface
- georgian_to_hijri(year: int, month: int, day: int) -> str: the formatted Persian date.
- to_persian_digits(s: str) -> str: maps ASCII digits 0 through 9 to the Persian digits zero through nine.
- gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]: pure arithmetic Jalali conversion.
- get_current_ymd() -> tuple[int, int, int]: today's (year, month, day) via datetime.date.today.
Script entry: get today, print georgian_to_hijri(y, m, d) through faprint.

## Behavior and Invariants
- Weekday names indexed by date.weekday() (0 is Monday): دو شنبه, سه شنبه, چهار شنبه, پنج شنبه, جمعه, شنبه, یکشنبه.
- Jalali month names in order فروردین through اسفند; the month index is one-based so months[jm - 1] is printed.
- The conversion algorithm: accumulate Gregorian day number from year 1600 with leap corrections (divisible by 4, minus centuries, plus 400-year cycles), add month-of-day offsets and the day, subtract 79 to reach the Jalali epoch, then decompose into 33-year cycles (12053 days), 1461-day cycles, and finally either the first 186 days as six 31-day months or the remainder as 30-day months, yielding jy starting at 979.
- Output uses exactly two spaces between the four components; day and year go through to_persian_digits; all return values are plain ints/strings.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: datetime (module and date), string (digits). External: faprint.faprint used only as the printing function at entry. Keep the four functions; no argparse.

## Spec Gaps
None.
"""

from __future__ import annotations
import datetime
from datetime import date as datetime_date
from string import digits as string_digits

from faprint import faprint


def georgian_to_hijri(year: int, month: int, day: int) -> str:

    weekdays: list[str] = ["دو شنبه", "سه شنبه", "چهار شنبه", "پنج شنبه", "جمعه", "شنبه", "یکشنبه"]
    months: list[str] = [
        "فروردین",
        "اردیبهشت",
        "خرداد",
        "تیر",
        "مرداد",
        "شهریور",
        "مهر",
        "آبان",
        "آذر",
        "دی",
        "بهمن",
        "اسفند",
    ]
    jy, jm, jd = gregorian_to_jalali(year, month, day)
    weekday_index: int = datetime_date(year, month, day).weekday()
    weekday: str = weekdays[weekday_index]
    return f"{weekday}  {to_persian_digits(str(jd))}  {months[jm - 1]}  {to_persian_digits(str(jy))}"


def to_persian_digits(s: str) -> str:

    return s.translate(str.maketrans(string_digits, "۰۱۲۳۴۵۶۷۸۹"))


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    g_days: list[int] = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2: int = gy - 1600
    gm2: int = gm - 1
    gd2: int = gd - 1
    g_day_no: int = 365 * gy2 + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400
    g_day_no += g_days[gm2] + gd2
    j_day_no: int = g_day_no - 79
    j_np: int = j_day_no // 12053
    j_day_no %= 12053
    jy: int = 979 + 33 * j_np + 4 * (j_day_no // 1461)
    j_day_no %= 1461
    if j_day_no >= 366:
        jy += (j_day_no - 1) // 365
        j_day_no = (j_day_no - 1) % 365
    if j_day_no < 186:
        jm = 1 + j_day_no // 31
        jd = 1 + j_day_no % 31
    else:
        j_day_no -= 186
        jm = 7 + j_day_no // 30
        jd = 1 + j_day_no % 30
    return jy, jm, jd


def get_current_ymd() -> tuple[int, int, int]:
    today = datetime.date.today()
    return today.year, today.month, today.day


if __name__ == "__main__":
    y, m, d = get_current_ymd()
    faprint(georgian_to_hijri(y, m, d))
