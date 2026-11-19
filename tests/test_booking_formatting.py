"""Helpers for showing booking times, lengths and the calendar."""

from datetime import date, timedelta

import pytest

from career_hub.booking.formatting import calendar_months, length_label


@pytest.mark.parametrize(
    ("minutes", "label"),
    [
        (15, "15 minutes"),
        (45, "45 minutes"),
        (60, "1 hour"),
        (90, "1 hour 30 minutes"),
        (120, "2 hours"),
    ],
)
def test_length_label(minutes: int, label: str) -> None:
    """Lengths read naturally."""
    assert length_label(timedelta(minutes=minutes)) == label


def test_four_weeks_across_two_months() -> None:
    """19 November to 17 December: two months, weeks starting on Monday."""
    months = calendar_months(date(2026, 11, 19), date(2026, 12, 17))

    assert [m.title for m in months] == ["November 2026", "December 2026"]
    november = months[0]
    # The first week shown is 16-22 November (it contains the 19th); earlier weeks are left out.
    assert november.weeks[0] == [date(2026, 11, d) for d in range(16, 23)]
    # The last November week ends with days from December, shown as empty cells.
    assert november.weeks[-1][:2] == [date(2026, 11, 30), None]
    december = months[1]
    # December starts on a Tuesday, so Monday's cell is empty.
    assert december.weeks[0][0] is None
    assert december.weeks[0][1] == date(2026, 12, 1)
    # The last week shown contains the 17th; later weeks are left out.
    assert date(2026, 12, 17) in december.weeks[-1]


def test_range_over_new_year() -> None:
    """December rolls over into January of the next year."""
    months = calendar_months(date(2026, 12, 20), date(2027, 1, 17))

    assert [m.title for m in months] == ["December 2026", "January 2027"]


def test_every_week_has_seven_days() -> None:
    """Every row is a full week, Monday to Sunday."""
    for month in calendar_months(date(2031, 6, 28), date(2031, 7, 26)):
        assert all(len(week) == 7 for week in month.weeks)
