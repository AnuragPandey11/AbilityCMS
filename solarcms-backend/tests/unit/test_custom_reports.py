"""How a custom report is planned and summarised (domain/custom_reports.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from solarcms.domain import custom_reports as c

NOW = datetime(2026, 10, 8, 12, tzinfo=UTC)
DAY = timedelta(days=1)


class TestPlan:
    def test_a_multiple_of_15_minutes_reads_the_15_minute_tier(self) -> None:
        for minutes in (15, 30, 60, 1440):
            assert c.plan(minutes, NOW - DAY, NOW, 4, NOW).tier == "agg_15m"

    def test_anything_else_reads_the_minute_tier(self) -> None:
        for minutes in (1, 5, 10, 20):
            assert c.plan(minutes, NOW - DAY, NOW, 4, NOW).tier == "agg_1m"

    def test_rows_and_cells(self) -> None:
        report = c.plan(60, NOW - DAY, NOW, 3, NOW)
        assert report.rows == 24
        assert report.cells == 72
        assert report.interval == timedelta(hours=1)

    def test_a_part_interval_still_makes_a_row(self) -> None:
        assert c.plan(60, NOW - timedelta(minutes=90), NOW, 1, NOW).rows == 2

    def test_refuses_too_many_cells_with_a_sentence(self) -> None:
        with pytest.raises(c.ReportTooLarge, match="longer interval"):
            c.plan(1, NOW - 30 * DAY, NOW, 10, NOW)

    def test_refuses_too_much_minute_data(self) -> None:
        # 20 rows of a day each, few cells, but a year of minute rows per column.
        with pytest.raises(c.ReportTooLarge, match="15 minutes or more"):
            c.plan(1440 - 1, NOW - 300 * DAY, NOW, 10, NOW)

    def test_refuses_beyond_retention(self) -> None:
        with pytest.raises(c.ReportTooLarge, match="kept for a year"):
            c.plan(1439, NOW - 400 * DAY, NOW, 1, NOW)

    def test_refuses_a_period_not_yet_started(self) -> None:
        with pytest.raises(c.ReportTooLarge):
            c.plan(15, NOW, NOW, 1, NOW)


class TestSummary:
    def test_auto_follows_the_reading(self) -> None:
        assert c.summary_for("avg", False, "auto") == "avg"
        assert c.summary_for("max", False, "auto") == "max"
        assert c.summary_for("last", False, "auto") == "last"
        assert c.summary_for("avg", True, "auto") == "last"

    def test_change_only_for_registers(self) -> None:
        assert c.summary_for("last", True, "change") == "change"
        assert c.summary_for("avg", False, "change") == "avg"

    def test_an_explicit_choice_is_kept(self) -> None:
        assert c.summary_for("avg", False, "max") == "max"
        assert c.summary_for("last", True, "min") == "min"


class TestChanges:
    def test_each_interval_advances_from_the_previous_last(self) -> None:
        assert c.changes([10.0, 15.0, 15.0, 22.0], [8.0, 11.0, 15.0, 16.0]) == [
            2.0, 5.0, 0.0, 7.0]

    def test_a_missing_interval_breaks_the_chain(self) -> None:
        assert c.changes([10.0, None, 20.0], [9.0, None, 18.0]) == [1.0, None, None]

    def test_a_backwards_step_is_undefined_never_negative(self) -> None:
        assert c.changes([100.0, 3.0, 5.0], [90.0, 1.0, 3.0]) == [10.0, None, 2.0]


class TestPlantStartAndStop:
    """Each day's start or stop lands in the row whose interval holds it."""

    from zoneinfo import ZoneInfo

    ZONE = ZoneInfo("Asia/Kolkata")
    # 1 Oct 2026, 00:00 in Kolkata.
    MIDNIGHT = datetime(2026, 9, 30, 18, 30, tzinfo=UTC)

    def _days(self, count: int) -> list[datetime]:
        return [self.MIDNIGHT + DAY * i for i in range(count)]

    def _at(self, day: int, hh: int, mm: int, ss: int = 0) -> datetime:
        return self.MIDNIGHT + DAY * day + timedelta(hours=hh, minutes=mm, seconds=ss)

    def test_one_row_a_day_shows_each_days_time_on_the_plants_clock(self) -> None:
        moments = [c.DayTransition(self._at(0, 6, 12, 40), True),
                   c.DayTransition(self._at(2, 6, 9, 5), True)]
        assert c.place_transitions(self._days(3), DAY, moments, self.ZONE) == [
            "06:12:40", None, "06:09:05"]

    def test_a_time_in_a_silence_reads_by(self) -> None:
        moments = [c.DayTransition(self._at(0, 13, 55), False)]
        assert c.place_transitions(self._days(1), DAY, moments, self.ZONE) == ["by 13:55:00"]

    def test_an_hourly_report_puts_the_time_in_its_hour_and_leaves_the_rest_empty(self) -> None:
        hours = [self.MIDNIGHT + timedelta(hours=h) for h in range(24)]
        placed = c.place_transitions(
            hours, timedelta(hours=1), [c.DayTransition(self._at(0, 6, 12, 40), True)], self.ZONE)
        assert placed[6] == "06:12:40"
        assert [v for i, v in enumerate(placed) if i != 6] == [None] * 23

    def test_a_time_outside_the_rows_is_left_out(self) -> None:
        moments = [c.DayTransition(self._at(-1, 6, 0), True),
                   c.DayTransition(self._at(3, 6, 0), True)]
        assert c.place_transitions(self._days(3), DAY, moments, self.ZONE) == [None, None, None]

    def test_two_mornings_in_one_day_long_row_are_both_shown(self) -> None:
        # Rows cut at 06:20: the row from 06:20 on the 1st holds that day's
        # 06:30 and the next day's 06:10.
        rows = [self.MIDNIGHT + timedelta(hours=6, minutes=20)]
        moments = [c.DayTransition(self._at(1, 6, 10), True),
                   c.DayTransition(self._at(0, 6, 30), True)]
        assert c.place_transitions(rows, DAY, moments, self.ZONE) == ["06:30:00 · 06:10:00"]

    def test_no_rows_no_cells(self) -> None:
        moment = c.DayTransition(self._at(0, 6, 0), True)
        assert c.place_transitions([], DAY, [moment], self.ZONE) == []

    def test_an_interval_longer_than_a_day_is_refused_with_the_reason(self) -> None:
        assert c.operating_refusal(24 * 60) is None
        assert c.operating_refusal(15) is None
        refusal = c.operating_refusal(2 * 24 * 60)
        assert refusal is not None and "a day or less" in refusal
