from datetime import date

import pytest

from ingestion.timeline import DurationBounds, Precision, duration_bounds, parse_raw_interval

AS_OF = date(2026, 12, 11)


def cited(raw):
    evidence = "Verified employment: " + raw
    return parse_raw_interval(
        evidence,
        evidence_id="e1",
        raw_start=21,
        raw_end=len(evidence),
        date_raw=raw,
        as_of=AS_OF,
    )


def test_raw_citation_normalizes_months_without_assuming_a_day():
    span = cited("2021.03 ~ 2021.04")
    assert span is not None
    assert span.start.precision == Precision.MONTH
    assert span.start.earliest == date(2021, 3, 1)
    assert span.start.latest == date(2021, 3, 31)
    assert span.end_exclusive.latest == date(2021, 5, 1)
    assert duration_bounds([span], exhaustive=True) == DurationBounds(2, 61)


@pytest.mark.parametrize(
    "raw",
    [
        "2021년 3월 ~ 2021년 4월",
        "Mar 2021 to Apr 2021",
        "March 2021 – April 2021",
    ],
)
def test_korean_and_english_dates(raw):
    assert duration_bounds([cited(raw)], exhaustive=True) == DurationBounds(2, 61)


def test_current_and_overlapping_intervals_use_the_union():
    first = cited("2026-12-01 ~ 2026-12-07")
    second = cited("2026-12-04 ~ 현재")
    assert second.current
    assert second.end_exclusive.latest == date(2026, 12, 12)
    assert duration_bounds([first, second], exhaustive=True) == DurationBounds(11, 11)


def test_uncited_or_open_date_does_not_create_an_upper_bound():
    span = cited("2020 ~ unknown")
    assert duration_bounds([span], exhaustive=True) == DurationBounds(0, None)
    assert duration_bounds([], exhaustive=True) == DurationBounds(0, None)
    assert duration_bounds([cited("2020 ~ 2021")]).maximum_days is None
    assert cited("2021.02.30 ~ 2022") is None
    assert cited("2022 ~ 2020") is None
    with pytest.raises(ValueError, match="INVALID_DATE_CITATION"):
        parse_raw_interval(
            "2021.03~2021.04",
            evidence_id="e1",
            raw_start=0,
            raw_end=15,
            date_raw="2021-03~2021-04",
            as_of=AS_OF,
        )
