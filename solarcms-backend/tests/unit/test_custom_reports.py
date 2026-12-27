"""How a custom report is planned and summarised (domain/custom_reports.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from solarcms.domain import custom_reports as c
from solarcms.domain.counters import (
    CounterBucket,
    DeviceSeries,
    device_advances,
    samples_from_buckets,
)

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


class TestTodaySource:
    """Which meter readings are worked out rather than read as sent."""

    def test_a_meter_that_sends_only_its_lifetime_register_has_it_worked_out(self) -> None:
        bound = {"ENERGY_EXPORT_TOTAL", "ENERGY_IMPORT_TOTAL"}
        assert c.today_source("MFM", "ENERGY_EXPORT_TODAY", bound) == "ENERGY_EXPORT_TOTAL"
        assert c.today_source("ABT_METER", "ENERGY_IMPORT_TODAY", bound) == "ENERGY_IMPORT_TOTAL"

    def test_a_register_the_meter_sends_is_read_as_sent(self) -> None:
        bound = {"ENERGY_EXPORT_TODAY", "ENERGY_EXPORT_TOTAL"}
        assert c.today_source("MFM", "ENERGY_EXPORT_TODAY", bound) is None

    def test_nothing_to_work_it_out_from(self) -> None:
        assert c.today_source("MFM", "ENERGY_EXPORT_TODAY", {"AC_ACTIVE_POWER"}) is None

    def test_only_a_meter(self) -> None:
        assert c.today_source("INVERTER", "ENERGY_EXPORT_TODAY", {"ENERGY_EXPORT_TOTAL"}) is None

    def test_only_a_todays_register(self) -> None:
        assert c.today_source("MFM", "ENERGY_EXPORT_TOTAL", {"ENERGY_EXPORT_TOTAL"}) is None


class TestSinceMidnight:
    """A meter's energy today, from its lifetime register."""

    from zoneinfo import ZoneInfo

    ZONE = ZoneInfo("Asia/Kolkata")
    # 1 Oct 2026, 00:00 in Kolkata.
    MIDNIGHT = datetime(2026, 9, 30, 18, 30, tzinfo=UTC)
    QUARTER = timedelta(minutes=15)
    HOUR = timedelta(hours=1)
    LATER = datetime(2026, 11, 1, tzinfo=UTC)

    def _at(self, day: int, hh: int, mm: int = 0) -> datetime:
        return self.MIDNIGHT + DAY * day + timedelta(hours=hh, minutes=mm)

    def _register(self, *readings: tuple[datetime, float]) -> list[CounterBucket]:
        # One reading per 15-minute bucket, as a meter read every quarter-hour.
        return [CounterBucket(start, value, value) for start, value in readings]

    def _quarters(self, day: int, hh: int, values: list[float]) -> list[tuple[datetime, float]]:
        return [(self._at(day, hh) + self.QUARTER * i, v) for i, v in enumerate(values)]

    def _worked_out(
        self, buckets: list[CounterBucket], times: list[datetime], interval: timedelta,
        max_rate: float | None = None,
    ) -> c.SinceMidnight:
        return c.since_midnight(buckets, times, interval, width=self.QUARTER, zone=self.ZONE,
                                now=self.LATER, max_rate_per_hour=max_rate)

    def test_one_row_a_day_is_each_days_energy_and_starts_again_at_midnight(self) -> None:
        buckets = self._register(
            (self._at(0, 6), 1000.0), (self._at(0, 12), 1600.0), (self._at(0, 18), 2000.0),
            (self._at(1, 6), 2000.0), (self._at(1, 12), 2500.0), (self._at(1, 18), 2900.0))
        result = self._worked_out(buckets, [self._at(0, 0), self._at(1, 0)], DAY)
        assert result.values["last"] == [1000.0, 900.0]
        # Each day's own energy, not today's total less yesterday's.
        assert result.values["change"] == [1000.0, 900.0]
        assert result.refused == 0

    def test_a_days_total_is_the_dashboards_figure(self) -> None:
        # The dashboard reads a day from its midnight and integrates it with
        # `device_advances`; the report's figure for that day must equal it.
        day_one = self._quarters(1, 0, [5000.0 + 7.5 * i for i in range(40)])
        buckets = self._register(
            *self._quarters(0, 20, [4000.0 + 9.0 * i for i in range(16)]), *day_one)
        result = self._worked_out(buckets, [self._at(0, 0), self._at(1, 0)], DAY)
        dashboard = device_advances([DeviceSeries(
            1, "MFM", "MFM", "ENERGY_EXPORT_TOTAL",
            samples_from_buckets(self._register(*day_one), self.QUARTER, self.LATER))],
            plant_ac_capacity_kw=None)
        assert result.values["last"][1] == pytest.approx(dashboard[(1, "ENERGY_EXPORT_TOTAL")])
        assert result.values["last"][1] == pytest.approx(39 * 7.5)

    def test_hourly_rows_climb_through_the_day_and_their_changes_add_up(self) -> None:
        buckets = self._register(*self._quarters(0, 6, [100.0 + 10.0 * i for i in range(16)]))
        hours = [self._at(0, h) for h in range(6, 10)]
        result = self._worked_out(buckets, hours, self.HOUR)
        assert result.values["last"] == [30.0, 70.0, 110.0, 150.0]
        assert result.values["change"] == [30.0, 40.0, 40.0, 40.0]
        assert sum(v for v in result.values["change"] if v is not None) == 150.0

    def test_a_period_starting_mid_morning_still_counts_the_morning(self) -> None:
        buckets = self._register(*self._quarters(0, 6, [100.0 + 10.0 * i for i in range(24)]))
        result = self._worked_out(buckets, [self._at(0, 10), self._at(0, 11)], self.HOUR)
        assert result.values["last"] == [190.0, 230.0]

    def test_a_backwards_step_is_refused_and_counted_never_a_figure(self) -> None:
        buckets = self._register(*self._quarters(0, 6, [1000.0, 1100.0, 50.0, 60.0]))
        result = self._worked_out(buckets, [self._at(0, 0)], DAY)
        assert result.values["last"] == [110.0]
        assert result.refused == 1

    def test_a_jump_no_plant_could_make_is_refused(self) -> None:
        # 5,000 kWh in a quarter-hour from a Plant that can make 1,000 kW.
        buckets = self._register(*self._quarters(0, 6, [1000.0, 1100.0, 6100.0, 6150.0]))
        result = self._worked_out(buckets, [self._at(0, 0)], DAY, max_rate=1000.0)
        assert result.values["last"] == [150.0]
        assert result.refused == 1

    def test_a_day_with_nothing_read_is_undefined_never_zero(self) -> None:
        buckets = self._register(*self._quarters(1, 6, [100.0, 110.0]))
        result = self._worked_out(buckets, [self._at(0, 0), self._at(1, 0)], DAY)
        assert result.values["last"] == [None, 10.0]
        assert result.values["change"][0] is None

    def test_a_gaps_energy_is_not_lumped_into_the_row_after_it(self) -> None:
        buckets = self._register(
            *self._quarters(0, 6, [100.0, 110.0, 120.0, 130.0]),
            *self._quarters(0, 9, [300.0, 310.0]))
        hours = [self._at(0, h) for h in range(6, 10)]
        result = self._worked_out(buckets, hours, self.HOUR)
        # The day's total still counts what the silence made...
        assert result.values["last"] == [30.0, None, None, 210.0]
        # ...but no one hour is handed it.
        assert result.values["change"] == [30.0, None, None, None]

    def test_every_summary_has_a_value_for_every_row(self) -> None:
        buckets = self._register(*self._quarters(0, 6, [100.0, 110.0, 130.0, 160.0]))
        result = self._worked_out(buckets, [self._at(0, 6)], self.HOUR)
        assert result.values["max"] == [60.0]
        assert result.values["min"] == [0.0]
        assert result.values["avg"] == [pytest.approx((0.0 + 10.0 + 30.0 + 60.0) / 4)]
        assert {len(v) for v in result.values.values()} == {1}


    # ── No row left empty where something can be said (27 Dec 2026) ──────────

    def _minutes(self, start: datetime, count: int) -> list[datetime]:
        return [start + timedelta(minutes=i) for i in range(count)]

    def test_a_row_whose_only_step_was_refused_keeps_the_running_total(self) -> None:
        # ARISHT UNIT2, 24 Dec 2026: the gateway began sending the register ten
        # times bigger at 10:14. In a 15-minute report that step is a whole row,
        # and the row was empty — read by the client's client as lost data.
        buckets = self._register(*self._quarters(0, 9, [1000.0, 1040.0, 1080.0, 10_900.0,
                                                         10_940.0]))
        rows = [self._at(0, 9) + self.QUARTER * i for i in range(5)]
        result = self._worked_out(buckets, rows, self.QUARTER, max_rate=1000.0)
        assert result.values["last"] == [0.0, 40.0, 80.0, 80.0, 120.0]
        assert result.refused == 1

    def test_a_refused_steps_size_is_the_rows_change_and_is_named_for_marking(self) -> None:
        buckets = self._register(*self._quarters(0, 9, [1000.0, 1040.0, 1080.0, 10_900.0,
                                                         10_940.0]))
        rows = [self._at(0, 9) + self.QUARTER * i for i in range(5)]
        result = self._worked_out(buckets, rows, self.QUARTER, max_rate=1000.0)
        assert result.values["change"] == [0.0, 40.0, 40.0, 9_820.0, 40.0]
        assert result.rejected_change == frozenset({3})
        # Shown, and in no total: the day's energy does not include it.
        assert result.values["last"][-1] == 120.0

    def test_the_total_is_repeated_through_a_gap_shorter_than_the_hold(self) -> None:
        # A meter stored every other minute: its total stands in the minute between.
        start = self._at(0, 9)
        buckets = [CounterBucket(start + timedelta(minutes=m), v, v)
                   for m, v in ((0, 500.0), (2, 504.0), (4, 508.0))]
        result = c.since_midnight(
            buckets, self._minutes(start, 5), timedelta(minutes=1),
            width=timedelta(minutes=1), zone=self.ZONE, now=self.LATER,
            max_rate_per_hour=None, hold=timedelta(minutes=5))
        assert result.values["last"] == [0.0, 0.0, 4.0, 4.0, 8.0]
        # The gap reads nothing, and the row after it is handed what accrued.
        assert result.values["change"] == [0.0, 0.0, 4.0, 0.0, 4.0]
        assert result.held == 2

    def test_the_total_is_not_repeated_past_the_hold(self) -> None:
        start = self._at(0, 9)
        buckets = [CounterBucket(start + timedelta(minutes=m), v, v)
                   for m, v in ((0, 500.0), (1, 502.0), (9, 530.0))]
        result = c.since_midnight(
            buckets, self._minutes(start, 10), timedelta(minutes=1),
            width=timedelta(minutes=1), zone=self.ZONE, now=self.LATER,
            max_rate_per_hour=None, hold=timedelta(minutes=3))
        assert result.values["last"] == [0.0, 2.0, 2.0, 2.0, 2.0, None, None, None, None, 30.0]
        # A silence longer than the hold: its energy is in the day's total and
        # in no one row.
        assert result.values["change"][-1] is None
        assert result.held == 3

    def test_a_total_is_never_carried_across_midnight(self) -> None:
        # 23:58 on day 0, then nothing until 00:03 on day 1.
        late = self._at(0, 23, 58)
        buckets = [CounterBucket(late, 900.0, 905.0),
                   CounterBucket(self._at(1, 0, 3), 906.0, 907.0)]
        result = c.since_midnight(
            buckets, self._minutes(late, 6), timedelta(minutes=1),
            width=timedelta(minutes=1), zone=self.ZONE, now=self.LATER,
            max_rate_per_hour=None, hold=timedelta(minutes=10))
        #                                   23:58 23:59 00:00 00:01 00:02 00:03
        assert result.values["last"] == [5.0, 5.0, None, None, None, 1.0]

    def test_a_first_row_whose_step_was_refused_keeps_the_mornings_total(self) -> None:
        # A period from 10:00: the meter made 590 kWh before it, then its
        # register jumped at 10:00 (refused) and was next read at 10:04. The
        # rows read 0.00 where the dashboard said 590.
        start = self._at(0, 10)
        morning = [CounterBucket(self._at(0, 9) + timedelta(minutes=m), v, v)
                   for m, v in ((0, 1000.0), (30, 1300.0), (59, 1590.0))]
        buckets = [*morning,
                   CounterBucket(start, 15_900.0, 15_900.0),
                   CounterBucket(start + timedelta(minutes=4), 15_940.0, 15_940.0)]
        result = c.since_midnight(
            buckets, self._minutes(start, 6), timedelta(minutes=1),
            width=timedelta(minutes=1), zone=self.ZONE, now=self.LATER,
            max_rate_per_hour=1000.0, hold=timedelta(minutes=5))
        assert result.values["last"] == [590.0, 590.0, 590.0, 590.0, 630.0, 630.0]
        assert result.refused == 1

    def test_a_table_starting_inside_a_bucket_still_counts_that_buckets_step(self) -> None:
        # A period from 10:10 read from quarter-hour buckets: the 10:00 bucket
        # begins before the table and ends inside it, so it is in no row — and
        # it was left out of the morning's total too.
        buckets = self._register(
            *self._quarters(0, 9, [1000.0, 1100.0, 1200.0, 1300.0, 1400.0, 1_000_000.0,
                                   1_000_050.0]))
        start = self._at(0, 10, 10)
        rows = [start + self.QUARTER * i for i in range(2)]
        result = self._worked_out(buckets, rows, self.QUARTER, max_rate=1000.0)
        # 400 kWh by 10:15 (the 10:00 bucket's step included), a refused jump
        # in the first row, then 50 more.
        assert result.values["last"] == [400.0, 450.0]

    def test_the_mornings_total_is_not_carried_into_the_next_day(self) -> None:
        # Day 0 reached 590 before the table; the table is day 1's, whose first
        # row is read with nothing yet counted.
        day_one = self._at(1, 6)
        buckets = [CounterBucket(self._at(0, 9), 1000.0, 1000.0),
                   CounterBucket(self._at(0, 10), 1590.0, 1590.0),
                   CounterBucket(day_one, 1600.0, 1600.0),
                   CounterBucket(day_one + timedelta(minutes=1), 1604.0, 1604.0)]
        result = c.since_midnight(
            buckets, self._minutes(day_one, 2), timedelta(minutes=1),
            width=timedelta(minutes=1), zone=self.ZONE, now=self.LATER,
            max_rate_per_hour=None, hold=timedelta(minutes=5))
        assert result.values["last"] == [0.0, 4.0]



class TestHold:
    """A reading's latest value, repeated in the rows after it for a while."""

    START = datetime(2026, 12, 27, 2, 4, tzinfo=UTC)

    def _rows(self, count: int) -> list[datetime]:
        return [self.START + timedelta(minutes=i) for i in range(count)]

    def test_the_hold_is_five_times_how_often_the_reading_is_stored(self) -> None:
        # ARISHT's Inverters send every 49 s and a reading is kept once a minute.
        assert c.hold_limit(49, 60) == timedelta(seconds=300)
        # A Device slower than the throttle is stored as often as it sends...
        assert c.hold_limit(86, 60) == timedelta(seconds=430)
        # ...and a reading kept every five minutes has a value every five.
        assert c.hold_limit(44, 300) == timedelta(seconds=1500)
        assert c.hold_limit(None, None) == timedelta(seconds=5)

    def test_an_empty_row_takes_the_reading_before_it(self) -> None:
        shown = [10.0, None, 12.0, None, None, 15.0]
        values, source = c.hold_latest(shown, shown, self._rows(6), timedelta(minutes=5))
        assert values == [10.0, 10.0, 12.0, 12.0, 12.0, 15.0]
        assert source == [None, 0, None, 2, 2, None]

    def test_past_the_limit_a_row_is_empty_again(self) -> None:
        # A real outage must still show: the Device said nothing for six minutes.
        shown = [10.0, None, None, None, None, None, None, 20.0]
        values, _source = c.hold_latest(shown, shown, self._rows(8), timedelta(minutes=3))
        assert values == [10.0, 10.0, 10.0, 10.0, None, None, None, 20.0]

    def test_nothing_is_invented_before_the_first_reading(self) -> None:
        shown = [None, None, 7.0]
        values, source = c.hold_latest(shown, shown, self._rows(3), timedelta(minutes=5))
        assert values == [None, None, 7.0]
        assert source == [None, None, None]

    def test_what_is_repeated_is_the_last_reading_not_the_rows_average(self) -> None:
        # A five-minute row averaging 40 whose last reading was 55.
        times = [self.START + timedelta(minutes=5 * i) for i in range(2)]
        values, _source = c.hold_latest([40.0, None], [55.0, None], times, timedelta(minutes=10))
        assert values == [40.0, 55.0]

    def test_a_register_held_through_a_gap_changes_by_nothing_then_by_the_gaps_energy(
        self,
    ) -> None:
        lasts, _source = c.hold_latest(
            [100.0, None, 103.0], [100.0, None, 103.0], self._rows(3), timedelta(minutes=5))
        assert c.changes(lasts, [99.0, None, 103.0]) == [1.0, 0.0, 3.0]
