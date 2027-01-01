#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Persian (Jalali) to Gregorian date converter CLI that prints the converted date, its weekday, and a human-readable days-since report.

## Interface (class PersianDateConverter, all methods static)
- PERSIAN_MONTHS = Farvardin, Ordibehesht, Khordad, Tir, Mordad, Shahrivar, Mehr, Aban, Azar, Dey, Bahman, Esfand; PERSIAN_MONTH_LENGTHS = 31, 31, 31, 31, 31, 31, 30, 30, 30, 30, 30, 29.
- is_persian_leap_year(year) -> bool: (year * 33 + 33) % 132 < 6.
- persian_to_gregorian(persian_year, persian_month, persian_day) -> (y, m, d): month outside 1-12 -> ValueError("Month must be between 1 and 12, got {m}"); month 12 has length 30 in leap years; day outside the month length -> ValueError("Day must be between 1 and {max} for month {m}, got {d}"); day count = sum of year lengths for years 1 through y-1 (366 in leap years) plus month lengths for months 1 through m-1 plus (day - 1); the count is added to the reference date 622-03-19 and the resulting date returned as (year, month, day).
- days_since(gregorian_year, gregorian_month, gregorian_day) -> (delta_days, input_date, today).
- format_days_since(days) -> str: negative "{n} days in the future"; zero "Today!"; one "1 day ago (yesterday)"; under 7 "{n} days ago"; under 30 weeks of 7 days ("{w} weeks ago" or "{w} weeks and {r} days ago"); under 365 months of 30 days (same pattern with months); otherwise years of 365 days with optional months of 30 days and leftover days ("{y} years ago", "{y} years and {d} days ago", "{y} years and {m} months ago", or "{y} years, {m} months, and {d} days ago").
- format_persian_date(year, month, day) -> "{year}/{month:02d}/{day:02d} ({month name})".
- main().

## CLI contract (no argparse)
Exactly three arguments: day month year. Otherwise print four usage lines ("Usage: python convert_date.py <day> <month> <year>", the example "python convert_date.py 10 12 1404" with its note that it converts 10/12/1404 Persian to Gregorian, and the note "Date format is day month year (Persian calendar)") and exit 1. Day outside 1-31 -> "Error: Day must be between 1 and 31" exit 1; month outside 1-12 -> "Error: Month must be between 1 and 12" exit 1; non-integer arguments surface through the generic ValueError handler.

## Output shape
All diagnostics print to stdout. Banner of 40 dashes, "PERSIAN TO GREGORIAN DATE CONVERTER" (flag emoji prefix), another 40 dashes; "Persian date:  {persian date}" (flag emoji prefix); "Gregorian date: {y}/{m:02d}/{d:02d}" (globe emoji prefix); "Weekday:       {Monday through Sunday}" (calendar emoji prefix); 40 dashes; "DAYS SINCE CALCULATION" (chart emoji prefix) with 40 dashes; "Input date:    {gregorian}"; "Today:         {today as %Y/%m/%d}"; "Days since:    {n with thousands separators} days"; "Human format:  {human string}". When positive, a STATISTICS block (chart emoji prefix): weeks (n // 7), months (n // 30, marked approx), years (n / 365, two decimals, marked approx). When zero: "Today's date! No time has passed." When negative: "This date is {n} days in the future." Closing line of 40 "=" characters. ValueError -> "Error: {e}" exit 1; any other exception -> "Unexpected error: {e}" exit 1 (each with a cross-mark emoji prefix).

## Constraints
Stdlib only: datetime, sys. Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import datetime
import sys


class PersianDateConverter:
    PERSIAN_MONTHS = [
        "Farvardin",
        "Ordibehesht",
        "Khordad",
        "Tir",
        "Mordad",
        "Shahrivar",
        "Mehr",
        "Aban",
        "Azar",
        "Dey",
        "Bahman",
        "Esfand",
    ]
    PERSIAN_MONTH_LENGTHS = [31, 31, 31, 31, 31, 31, 30, 30, 30, 30, 30, 29]

    @staticmethod
    def is_persian_leap_year(year):
        return (year * 33 + 33) % 132 < 6

    @staticmethod
    def persian_to_gregorian(persian_year, persian_month, persian_day):
        if persian_month < 1 or persian_month > 12:
            raise ValueError(f"Month must be between 1 and 12, got {persian_month}")
        max_day = PersianDateConverter.PERSIAN_MONTH_LENGTHS[persian_month - 1]
        if persian_month == 12 and PersianDateConverter.is_persian_leap_year(persian_year):
            max_day = 30
        if persian_day < 1 or persian_day > max_day:
            raise ValueError(f"Day must be between 1 and {max_day} for month {persian_month}, got {persian_day}")
        days = 0
        for year in range(1, persian_year):
            if PersianDateConverter.is_persian_leap_year(year):
                days += 366
            else:
                days += 365
        for month in range(1, persian_month):
            month_length = PersianDateConverter.PERSIAN_MONTH_LENGTHS[month - 1]
            if month == 12 and PersianDateConverter.is_persian_leap_year(persian_year):
                month_length = 30
            days += month_length
        days += persian_day - 1
        ref_date = datetime.date(622, 3, 19)
        result_date = ref_date + datetime.timedelta(days=days)
        return result_date.year, result_date.month, result_date.day

    @staticmethod
    def days_since(gregorian_year, gregorian_month, gregorian_day):
        input_date = datetime.date(gregorian_year, gregorian_month, gregorian_day)
        today = datetime.date.today()
        delta = today - input_date
        return delta.days, input_date, today

    @staticmethod
    def format_days_since(days):
        if days < 0:
            return f"{abs(days)} days in the future"
        elif days == 0:
            return "Today!"
        elif days == 1:
            return "1 day ago (yesterday)"
        elif days < 7:
            return f"{days} days ago"
        elif days < 30:
            weeks = days // 7
            remaining_days = days % 7
            if remaining_days == 0:
                return f"{weeks} weeks ago"
            else:
                return f"{weeks} weeks and {remaining_days} days ago"
        elif days < 365:
            months = days // 30
            remaining_days = days % 30
            if remaining_days == 0:
                return f"{months} months ago"
            else:
                return f"{months} months and {remaining_days} days ago"
        else:
            years = days // 365
            remaining_days = days % 365
            months = remaining_days // 30
            remaining_days = remaining_days % 30
            if months == 0 and remaining_days == 0:
                return f"{years} years ago"
            elif months == 0:
                return f"{years} years and {remaining_days} days ago"
            elif remaining_days == 0:
                return f"{years} years and {months} months ago"
            else:
                return f"{years} years, {months} months, and {remaining_days} days ago"

    @staticmethod
    def format_persian_date(year, month, day):
        month_name = PersianDateConverter.PERSIAN_MONTHS[month - 1]
        return f"{year}/{month:02d}/{day:02d} ({month_name})"


def main():
    if len(sys.argv) != 4:
        print("Usage: python convert_date.py <day> <month> <year>")
        print("Example: python convert_date.py 10 12 1404")
        print("         (Converts 10/12/1404 Persian to Gregorian)")
        print("\nNote: Date format is day month year (Persian calendar)")
        sys.exit(1)
    try:
        day = int(sys.argv[1])
        month = int(sys.argv[2])
        year = int(sys.argv[3])
        if day < 1 or day > 31:
            print("Error: Day must be between 1 and 31")
            sys.exit(1)
        if month < 1 or month > 12:
            print("Error: Month must be between 1 and 12")
            sys.exit(1)
        converter = PersianDateConverter()
        gregorian_year, gregorian_month, gregorian_day = converter.persian_to_gregorian(year, month, day)
        days_since, input_date, today = converter.days_since(gregorian_year, gregorian_month, gregorian_day)
        print("-" * 40)
        print("📅 PERSIAN TO GREGORIAN DATE CONVERTER")
        print("-" * 40)
        persian_date_str = converter.format_persian_date(year, month, day)
        print(f"\n🇮🇷 Persian date:  {persian_date_str}")
        gregorian_date_str = f"{gregorian_year}/{gregorian_month:02d}/{gregorian_day:02d}"
        print(f"🌍 Gregorian date: {gregorian_date_str}")
        weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        weekday = weekday_names[input_date.weekday()]
        print(f"📆 Weekday:       {weekday}")
        print("\n" + "-" * 40)
        print("📊 DAYS SINCE CALCULATION")
        print("-" * 40)
        print(f"\n📅 Input date:    {gregorian_date_str}")
        print(f"📅 Today:         {today.strftime('%Y/%m/%d')}")
        print(f"📊 Days since:    {days_since:,} days")
        print(f"📝 Human format:  {converter.format_days_since(days_since)}")
        if days_since > 0:
            print("\n📈 STATISTICS:")
            print(f"   • Weeks:       {days_since // 7:,} weeks")
            print(f"   • Months:      {days_since // 30:,} months (approx)")
            print(f"   • Years:       {days_since / 365:.2f} years (approx)")
        elif days_since == 0:
            print("\n🎉 Today's date! No time has passed.")
        else:
            print(f"\n⏳ This date is {abs(days_since)} days in the future.")
        print("\n" + "=" * 40)
    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
