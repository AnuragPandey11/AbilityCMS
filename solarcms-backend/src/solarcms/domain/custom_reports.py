"""How a custom report is read: which tier serves it, and how each column is summarised.

A custom report is any Devices' readings at any interval the client picks.
Two rules keep it honest and cheap:

* **The interval is built from a tier that divides it.** A multiple of 15
  minutes reads the 15-minute tier, anything else the 1-minute tier — never the
  hourly or daily tier, whose buckets are cut on UTC hours and UTC midnight and
  so start at :30 and 05:30 on a Kolkata clock (CLAUDE.md, the Reports note).
  Every interval therefore starts on the Plant's own clock.
* **A report too big to read is refused with the reason, before anything is
  read** — the number of cells, and the rows the database would have to visit —
  so the reader is told to choose a longer interval or fewer readings rather
  than left waiting on a request that times out.

Each column is summarised the way its reading is meant to be (`auto`): a
register at its last value, a reading whose roll-up is the maximum at its
maximum, everything else as the mean. "Change" is how far a register advanced
in each interval — energy per interval from a lifetime or daily counter — and
applies to registers only; a non-register column keeps its own summary and the
report says so.

Two readings are not read from the aggregates at all: **Plant start and stop**
(`OPERATING_TAGS`). They are offered on each Plant's `PLANT_KPI` Device, so a
saved report names them as it names any other reading, but each value is the
day's transition worked out from history by the Plant Status card's own rule
(`services/operating.operating_days`) — never the scheduler's stored copy,
which is minute-precise, keeps a 23:55 day and is only as good as the
scheduler's uptime. `place_transitions` puts each day's time in the row whose
interval holds it; it is one time a day, so an interval longer than a day is
refused (`MAX_OPERATING_INTERVAL_MINUTES`).

**A meter's energy today** is worked out too, where the meter does not send it
(`TODAY_FROM_LIFETIME`): from its lifetime register's advance since the
Plant's midnight, the dashboard's own `counter_today` rule
(`since_midnight`).

**No cell is left empty where something can be said** (27 Dec 2026, the user's
decision). Three things fill a row no accepted reading fell in, in this order:
a value that arrived and was **rejected** is shown as it arrived, marked, and
used in no figure; failing that the reading's **latest value is repeated**
(`hold_latest`) for up to `REPORT_HOLD_MULTIPLIER` times how often it is
stored (`hold_limit`); and a meter's energy today keeps its **running total**
through a row whose only step was refused. Past the hold a cell is empty
again — a Device silent that long was not measured.

Pure (Guardrail 9).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from solarcms.domain.assumptions import REPORT_HOLD_MULTIPLIER
from solarcms.domain.counters import CounterBucket, integrate_counter, samples_from_buckets
from solarcms.domain.slots import METER_TYPES

# A report has at most this many cells (rows by columns): beyond it a table is
# not something a person reads, and an Excel file of it is not something a
# laptop opens quickly.
MAX_CELLS = 200_000
# ...and the database visits at most this many aggregate rows to make one.
MAX_SOURCE_ROWS = 2_000_000
# How long each tier keeps its rows (CLAUDE.md, "Retention is a tier cascade").
TIER_RETENTION = {"agg_1m": timedelta(days=365), "agg_15m": timedelta(days=3 * 365)}
TIER_MINUTES = {"agg_1m": 1, "agg_15m": 15}

Summary = str  # "avg" | "min" | "max" | "last" | "change"


class ReportTooLarge(ValueError):
    """A plan the server refuses, with a sentence the reader can act on."""


@dataclass(frozen=True, slots=True)
class ReportPlan:
    tier: str
    interval: timedelta
    rows: int
    cells: int


def plan(
    interval_minutes: int, start: datetime, end: datetime, columns: int, now: datetime,
) -> ReportPlan:
    """The tier and the size of a report, or `ReportTooLarge` saying why not."""
    if end <= start:
        raise ReportTooLarge("The period has not started yet, so there is nothing to report.")
    tier = "agg_15m" if interval_minutes % 15 == 0 else "agg_1m"
    interval = timedelta(minutes=interval_minutes)
    span = end - start
    rows = math.ceil(span / interval)
    cells = rows * columns
    if cells > MAX_CELLS:
        raise ReportTooLarge(
            f"That is {rows:,} rows by {columns} column{'s' if columns != 1 else ''} — more "
            "than one report can hold "
            f"({MAX_CELLS:,} values). Choose a longer interval, a shorter period, "
            "or fewer readings."
        )
    source_rows = columns * span / timedelta(minutes=TIER_MINUTES[tier])
    if source_rows > MAX_SOURCE_ROWS:
        raise ReportTooLarge(
            f"At {interval_minutes}-minute intervals this period needs minute-by-minute "
            "data for every column. Choose an interval of 15 minutes or more, or a shorter period."
        )
    if start < now - TIER_RETENTION[tier]:
        raise ReportTooLarge(
            "Minute-by-minute readings are kept for a year. For a period that reaches "
            "further back, choose an interval of 15 minutes or more."
            if tier == "agg_1m" else
            "15-minute readings are kept for three years; this period reaches further back."
        )
    return ReportPlan(tier=tier, interval=interval, rows=rows, cells=cells)


def summary_for(rollup_method: str, is_cumulative: bool, aggregation: str) -> Summary:
    """How one column is summarised per interval, given the reader's choice."""
    register = is_cumulative or rollup_method == "last"
    if aggregation == "change":
        return "change" if is_cumulative else _auto(rollup_method, register)
    if aggregation == "auto":
        return _auto(rollup_method, register)
    return aggregation


def _auto(rollup_method: str, register: bool) -> Summary:
    if register:
        return "last"
    if rollup_method in ("max", "min"):
        return rollup_method
    return "avg"


def changes(lasts: Sequence[float | None], firsts: Sequence[float | None]) -> list[float | None]:
    """How far a register advanced in each interval.

    From the previous interval's last reading to this one's; for the first
    interval, from its own first reading. A backwards step (a rollover, a reset
    or a replaced meter — OPEN-14) is never counted as negative energy: it is
    left undefined. A missing interval breaks the chain rather than lumping the
    gap's advance into the next interval.
    """
    out: list[float | None] = []
    previous: float | None = None
    for index, last in enumerate(lasts):
        start = previous if index > 0 else firsts[index] if index < len(firsts) else None
        if last is None or start is None:
            out.append(None)
        else:
            step = last - start
            out.append(step if step >= 0 else None)
        previous = last
    return out


def hold_limit(expected_interval_s: float | None, min_interval_s: float | None) -> timedelta:
    """How long a reading's latest value is repeated in the rows after it.

    `REPORT_HOLD_MULTIPLIER` times how often the reading is *stored*: the
    slower of how often its Device sends and the reading's own throttle, since
    a reading kept every five minutes from a Device sending every 44 s has a
    value every five minutes.
    """
    spacing = max(float(expected_interval_s or 0.0), float(min_interval_s or 0.0), 1.0)
    return timedelta(seconds=REPORT_HOLD_MULTIPLIER * spacing)


def hold_latest(
    shown: Sequence[float | None], latest: Sequence[float | None],
    times: Sequence[datetime], limit: timedelta,
) -> tuple[list[float | None], list[int | None]]:
    """Each empty row given the latest reading before it, while that is recent.

    `shown` is each row's own figure and `latest` the last reading taken in it
    (None where none was). A row with no figure takes the latest reading of
    the nearest earlier row that has one, if that row began no more than
    `limit` before this one; otherwise it stays empty. Returned beside the
    values: for each row filled this way, the row its value came from — so a
    mark on that value travels with it — and None for every other row.

    ⚠ The latest *reading*, never the earlier row's average or peak: what is
    repeated is the last thing the Device said. And never forwards from a held
    row — the age is always measured from a row a reading was taken in.
    """
    out = list(shown)
    source: list[int | None] = [None] * len(out)
    last: int | None = None
    for index, value in enumerate(out):
        if index < len(latest) and latest[index] is not None:
            last = index
        if value is not None or last is None:
            continue
        if last == index:
            out[index] = latest[index]
        elif times[index] - times[last] <= limit:
            out[index] = latest[last]
            source[index] = last
    return out, source


LABELS = {
    "avg": "average", "min": "lowest reading", "max": "highest reading",
    "last": "last reading", "change": "change over each interval",
}


# ── Plant start and stop ─────────────────────────────────────────────────────

Transition = Literal["start", "stop"]

# The Plant KPI Device's two readings that are worked out from history rather
# than read from the aggregates, and which transition each one is.
OPERATING_TAGS: dict[str, Transition] = {
    "PLANT_START_TIME": "start",
    "PLANT_STOP_TIME": "stop",
}
OPERATING_DEVICE_TYPE = "PLANT_KPI"
# A start and a stop happen once a day, so a row may span at most a day.
MAX_OPERATING_INTERVAL_MINUTES = 24 * 60


@dataclass(frozen=True, slots=True)
class DayTransition:
    """One day's start or stop, and whether it was seen happen.

    Not observed when it fell inside a silence: the time is then only when it
    was first heard, and reads "by 06:12:40" as on the Plant Status card.
    """

    at: datetime
    observed: bool


def operating_refusal(interval_minutes: int) -> str | None:
    """Why Plant start and stop cannot be shown at this interval, or None."""
    if interval_minutes > MAX_OPERATING_INTERVAL_MINUTES:
        return ("Plant start and stop happen once a day, so they need an interval of a day "
                "or less. Choose “1 day” or shorter, or leave them out.")
    return None


def clock_text(moment: DayTransition, zone: ZoneInfo) -> str:
    """`06:12:40`, or `by 06:12:40` where it was not seen happen."""
    shown = moment.at.astimezone(zone).strftime("%H:%M:%S")
    return shown if moment.observed else f"by {shown}"


def place_transitions(
    times: Sequence[datetime], interval: timedelta,
    moments: Sequence[DayTransition], zone: ZoneInfo,
) -> list[str | None]:
    """Each row's start (or stop) time, in the row whose interval holds it.

    A row with none is empty — a day that did not start, a day still running
    with no stop yet, a day nothing was heard — never a guessed time. Two in
    one row (possible only where a day-long row is cut inside a day, at 10:00
    say, so that two mornings fall in one row) are both shown, in order.
    """
    rows: list[str | None] = [None] * len(times)
    if not times:
        return rows
    first, end = times[0], times[-1] + interval
    for moment in sorted(moments, key=lambda m: m.at):
        if not first <= moment.at < end:
            continue
        index = min(int((moment.at - first) // interval), len(times) - 1)
        shown = clock_text(moment, zone)
        rows[index] = shown if rows[index] is None else f"{rows[index]} · {shown}"
    return rows


# ── A meter's energy today, from its lifetime register ───────────────────────

# A meter's register of today's energy, and the lifetime register it is worked
# out from where the meter sends none of its own. The client's MFMs send only
# `EXP`/`IMP` — lifetime totals (BROKER_OBSERVATIONS §8) — so until this, no
# custom report could show an MFM's generation today (the client's request,
# 22 Dec 2026). The rule is the dashboard's `counter_today`
# (`dashboard_spec._meter_today`, "Energy Exported" / "Energy Imported"): a
# register the meter sends is read as sent, and only where it sends none is the
# lifetime register's advance since the Plant's midnight worked out. ⚠ PROPOSED
# (OPEN-14), like the precedence it follows.
TODAY_FROM_LIFETIME: dict[str, str] = {
    "ENERGY_EXPORT_TODAY": "ENERGY_EXPORT_TOTAL",
    "ENERGY_IMPORT_TODAY": "ENERGY_IMPORT_TOTAL",
}

# A sample is stamped at its bucket's end, which belongs to that bucket.
_INSTANT = timedelta(microseconds=1)


def today_source(type_code: str, tag_code: str, bound: Collection[str]) -> str | None:
    """The lifetime register a meter's today's reading is worked out from.

    None where it is read as sent instead: the Device is not a meter, the
    reading is not a today's register, the meter sends that register itself (a
    published value beats a computed one), or it has no lifetime register to
    work it out from. `bound` is the Tags the Device has an enabled binding to.
    """
    lifetime = TODAY_FROM_LIFETIME.get(tag_code)
    if lifetime is None or type_code not in METER_TYPES:
        return None
    if tag_code in bound or lifetime not in bound:
        return None
    return lifetime


@dataclass(frozen=True, slots=True)
class _Point:
    """One counted step of a lifetime register, as a today's register reads it."""

    since: datetime | None
    opened: float   # the day's total before the step
    value: float    # ...and after it
    day: date       # the Plant-local day it belongs to


@dataclass(frozen=True, slots=True)
class SinceMidnight:
    """A today's register worked out from a lifetime one, row by row."""

    # Each row's value under every summary a column can take (`Summary`).
    values: dict[Summary, list[float | None]]
    # Steps refused as a backwards step or a jump no Plant could make.
    refused: int
    # Rows given the running total because nothing was read in them (`hold`).
    held: int = 0
    # Rows whose "change" is a refused step's own size — shown, marked, and
    # counted in no total.
    rejected_change: frozenset[int] = frozenset()


def since_midnight(
    buckets: Sequence[CounterBucket], times: Sequence[datetime], interval: timedelta, *,
    width: timedelta, zone: ZoneInfo, now: datetime, max_rate_per_hour: float | None,
    hold: timedelta = timedelta(0),
) -> SinceMidnight:
    """How far a lifetime register had advanced since its Plant's midnight, per row.

    What the meter's own daily register would have read, worked out as the
    dashboard's `counter_today` works it out for today: each Plant-local day is
    read on its own, from its first bucket's lowest reading
    (`samples_from_buckets`), and integrated by `integrate_counter` — so a
    backwards step or an impossible jump is refused and counted, never a
    figure. A day's total is therefore its latest reading less its first after
    midnight, whichever tier it is read from; energy while the register went
    unread across a midnight is in neither day, as on the dashboard.

    A step is placed in the row holding the aggregate bucket it ends in, as the
    aggregate query places a reading that was read (samples are stamped at
    their bucket's end; `width` is the bucket's). Under each summary a row has:
    `last` the day's total at its last reading, `max`/`min` the highest total
    and the lowest before a step, `avg` the mean of its totals, and `change`
    the energy counted in it.

    A row no step was counted in (27 Dec 2026, the user's decision — it was
    always undefined, and an empty cell read as data the platform had lost):

    * the register **was read** in it, but its step was refused — the day's
      **running total** stands, since nothing more could be counted; its
      `change` is the refused step's own size, listed in `rejected_change`
      for the caller to mark, and in no total;
    * **nothing was read** in it — the running total is repeated while the last
      reading is no more than `hold` old and the same Plant-local day, with a
      `change` of 0, counted in `held`; otherwise the row is undefined, never
      0.0. A total is never carried across midnight: the register starts again.

    The `change` of a row whose first step began in a silence longer than
    `hold` before it is undefined, as in `changes`: a gap's energy is not
    lumped into the row after it.
    """
    days: dict[date, list[CounterBucket]] = {}
    for bucket in sorted(buckets, key=lambda b: b.start):
        days.setdefault(bucket.start.astimezone(zone).date(), []).append(bucket)

    rows: list[list[_Point]] = [[] for _ in times]
    # The Plant-local day of the last reading taken in each row; None where none was.
    read_on: list[date | None] = [None] * len(times)
    refused_size: dict[int, float] = {}
    # What each day had reached before the table's first row: a period that
    # starts at 10:00 still counts the morning, and a first row whose only step
    # was refused must keep *that* total, not 0.
    before: dict[date, float] = {}
    refused = 0
    for day, day_buckets in days.items():
        for bucket in day_buckets:
            index = _row_of(bucket.start + width, times, interval, width)
            if index is not None:
                read_on[index] = day
        integral = integrate_counter(
            samples_from_buckets(day_buckets, width, now), max_rate_per_hour=max_rate_per_hour)
        refused += len(integral.anomalies)
        total = 0.0
        for step in integral.steps:
            opened, total = total, total + step.amount
            index = _row_of(step.at, times, interval, width)
            if index is not None:
                rows[index].append(_Point(step.since, opened, total, day))
            elif times and step.at < times[0] + width:
                # Before the table: its bucket began before the first row, even
                # where it ends after it (a period starting at 10:10 read from
                # quarter-hour buckets). A step past the last row ends later.
                before[day] = total
        for anomaly in integral.anomalies:
            index = _row_of(anomaly.at, times, interval, width)
            if index is not None:
                refused_size[index] = (
                    refused_size.get(index, 0.0) + anomaly.to_value - anomaly.from_value)

    values: dict[Summary, list[float | None]] = {
        how: [] for how in ("last", "max", "min", "avg", "change")}

    def every(total: float | None, change: float | None) -> None:
        for how in ("last", "max", "min", "avg"):
            values[how].append(total)
        values["change"].append(change)

    totals: dict[date, float] = dict(before)   # each day's running total, as rows go by
    last_read: int | None = None         # the last row a reading was taken in
    held = 0
    rejected_change: set[int] = set()
    for index, points in enumerate(rows):
        if points:
            values["last"].append(points[-1].value)
            values["max"].append(max(point.value for point in points))
            values["min"].append(min(point.opened for point in points))
            values["avg"].append(sum(point.value for point in points) / len(points))
            first = points[0].since
            after_a_gap = (first is not None and first < times[index]
                           and (index == 0 or not rows[index - 1])
                           and times[index] - first > hold)
            values["change"].append(
                None if after_a_gap else sum(point.value - point.opened for point in points))
            totals[points[-1].day] = points[-1].value
            last_read = index
            continue
        day_read = read_on[index]
        if day_read is not None:
            # Read, and nothing counted: its only step was refused, or it is the
            # day's first reading. The day's total so far stands.
            size = refused_size.get(index)
            if size is not None:
                rejected_change.add(index)
            every(totals.setdefault(day_read, 0.0), size)
            last_read = index
            continue
        row_day = times[index].astimezone(zone).date()
        if (last_read is not None and row_day in totals and read_on[last_read] == row_day
                and times[index] - times[last_read] <= hold):
            every(totals[row_day], 0.0)
            held += 1
            continue
        every(None, None)
    return SinceMidnight(values, refused, held, frozenset(rejected_change))


def _row_of(
    at: datetime, times: Sequence[datetime], interval: timedelta, width: timedelta,
) -> int | None:
    """The row holding the bucket a sample stamped `at` ends — None outside them all."""
    if not times:
        return None
    seconds = width.total_seconds()
    epoch = (at - _INSTANT).timestamp()
    bucket = datetime.fromtimestamp(epoch - epoch % seconds, tz=UTC)
    if bucket < times[0]:
        return None
    index = (bucket - times[0]) // interval
    return index if index < len(times) else None
