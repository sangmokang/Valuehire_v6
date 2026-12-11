"""Parse reviewed raw date citations into conservative duration bounds."""

import re
from calendar import month_abbr, month_name
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

_ONE_DAY = timedelta(days=1)
_RANGE_SEPARATOR = re.compile(r"\s*[~–—〜]\s*|\s+-\s+|\s+to\s+", re.IGNORECASE)
_NUMERIC = re.compile(r"(\d{4})(?:[.\-/](\d{1,2})(?:[.\-/](\d{1,2}))?)?\.?")
_KOREAN = re.compile(r"(\d{4})\s*년(?:\s*(\d{1,2})\s*월(?:\s*(\d{1,2})\s*일)?)?")
_ENGLISH = re.compile(r"([A-Za-z]+)\.?\s+(?:(\d{1,2}),?\s+)?(\d{4})")
_MONTHS = {
    month.casefold(): number
    for names in (month_abbr, month_name)
    for number, month in enumerate(names)
    if number
}


class Precision(StrEnum):
    YEAR = "YEAR"
    MONTH = "MONTH"
    DAY = "DAY"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class DateWindow:
    earliest: date
    latest: date
    precision: Precision


@dataclass(frozen=True, slots=True)
class CareerSpan:
    date_raw: str
    evidence_id: str
    raw_start: int
    raw_end: int
    start: DateWindow
    end_exclusive: DateWindow | None
    current: bool


@dataclass(frozen=True, slots=True)
class DurationBounds:
    minimum_days: int
    maximum_days: int | None


def _parse_date(raw: str) -> DateWindow:
    raw = raw.strip()
    numeric = _NUMERIC.fullmatch(raw) or _KOREAN.fullmatch(raw)
    if numeric:
        year, month, day = numeric.groups()
        y = int(year)
        m = int(month) if month else None
    else:
        english = _ENGLISH.fullmatch(raw)
        if not english:
            raise ValueError("DATE_AMBIGUOUS")
        month, day, year = english.groups()
        y = int(year)
        m = _MONTHS.get(month.casefold())
        if m is None:
            raise ValueError("DATE_AMBIGUOUS")

    if day:
        value = date(y, m, int(day))
        return DateWindow(value, value, Precision.DAY)
    if m is not None:
        first = date(y, m, 1)
        after = date(y + (m == 12), m % 12 + 1, 1)
        return DateWindow(first, after - _ONE_DAY, Precision.MONTH)
    return DateWindow(date(y, 1, 1), date(y, 12, 31), Precision.YEAR)


def parse_raw_interval(
    evidence_text: str,
    *,
    evidence_id: str,
    raw_start: int,
    raw_end: int,
    date_raw: str,
    as_of: date,
) -> CareerSpan | None:
    """Validate the exact cited source span before resolving dates."""
    if not evidence_id or not 0 <= raw_start < raw_end <= len(evidence_text):
        raise ValueError("INVALID_DATE_CITATION")
    if evidence_text[raw_start:raw_end] != date_raw:
        raise ValueError("INVALID_DATE_CITATION")

    parts = _RANGE_SEPARATOR.split(date_raw.strip())
    if len(parts) != 2:
        return None
    start_raw, end_raw = parts
    current = end_raw.casefold() in {"present", "current", "ongoing", "현재", "재직 중", "재직중"}
    try:
        start = _parse_date(start_raw)
        if start.earliest > as_of:
            return None
        as_of_end = as_of + _ONE_DAY
        if current:
            end = DateWindow(as_of_end, as_of_end, Precision.DAY)
        elif end_raw.casefold() in {"", "?", "unknown", "미확인"}:
            end = None
        else:
            parsed_end = _parse_date(end_raw)
            if parsed_end.earliest > as_of:
                return None
            end = DateWindow(
                parsed_end.earliest + _ONE_DAY,
                min(parsed_end.latest + _ONE_DAY, as_of_end),
                parsed_end.precision,
            )
        if end is not None and start.earliest >= end.latest:
            return None
        return CareerSpan(date_raw, evidence_id, raw_start, raw_end, start, end, current)
    except (ValueError, OverflowError):
        return None


def _union_days(intervals: list[tuple[date, date]]) -> int:
    right = date.min
    total = 0
    for start, end in sorted(intervals):
        if end > max(start, right):
            total += (end - max(start, right)).days
            right = end
    return total


def duration_bounds(
    spans: Iterable[CareerSpan],
    *,
    exhaustive: bool = False,
) -> DurationBounds:
    """Supply only verified intervals for the requirement-specific activity."""
    minimum = []
    maximum = []
    max_known = exhaustive
    for span in spans:
        if span.end_exclusive is None:
            max_known = False
            continue
        minimum.append((span.start.latest, span.end_exclusive.earliest))
        maximum.append((span.start.earliest, span.end_exclusive.latest))
    return DurationBounds(
        _union_days(minimum), _union_days(maximum) if max_known and maximum else None
    )
