"""The Plant Status card: running, start, stop, peak and the grid.

Everything here is **derived from stored history on each request**, never
remembered between requests. A start time kept in a cache is lost when the
process restarts and is wrong for any day the process was down at dawn; the
day's readings are the evidence either way, so they are what is read. It is the
same reasoning that makes absence debounce derive from the data each sweep.

Three sources, each chosen for a reason:

* **Running, start, stop** — the Inverters' summed AC output
  (`PLANT_OPERATING_SOURCE`) folded by `domain/operating`.
* **Peak** — the maximum of whatever the Current Power tile resolves to on
  this Plant, found by resolving that slot rather than naming a Tag here. On a
  Plant with a settlement meter the tile is the meter, and a peak taken from
  the Inverters would be a different claim printed beside it.
* **Grid** — the breakers' ON FEEDBACK contact (`GRID_STATUS_SOURCE`), from
  current values, because a contact's state *now* is the question.

Read through the `*_v` barrier views: the API holds no privilege on the
telemetry relations, and the views scope every row to Plants this session can
see (migrations 0008/0010).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from solarcms.cache import live
from solarcms.domain.assumptions import (
    GRID_STATUS_SOURCE,
    HEALTH_DEGRADED_MULTIPLIER,
    PLANT_OPERATING_SOURCE,
    PLANT_START_ABOVE_KW,
    PLANT_STOP_AT_OR_BELOW_KW,
)
from solarcms.domain.operating import (
    Breaker,
    OperatingDay,
    Transition,
    first_crossing,
    grid_status,
    held_series,
    operating_day,
    peak,
)
from solarcms.domain.slots import KIND_DEVICE_TAG, resolve_all
from solarcms.services import dashboard, scope

# The slot whose history the peak is the maximum of. A slot code, not a Tag:
# which Device answers it is the resolver's decision on each Plant.
CURRENT_POWER_SLOT = "kpi.current_power"

# One-minute buckets: the finest aggregate, and start and stop are stated to
# the minute. Not raw readings, because a Plant's day of them is tens of
# thousands of rows per request.
RESOLUTION = "agg_1m"
BUCKET = timedelta(minutes=1)


def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    """The start of a Plant-local calendar day, in UTC."""
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)


async def _devices(
    session: AsyncSession, plant_id: int, type_code: str, tag_code: str
) -> list[Any]:
    """The Plant's Devices of one Type bound to one Tag, with how long a value holds."""
    return list((await session.execute(text("""
        SELECT d.id, d.code, COALESCE(h.comm_status, 'unknown') AS comm_status,
               GREATEST(d.expected_interval_s, coalesce(t.min_interval_s, 0), 60)
                   AS stored_every_s
          FROM devices d
          JOIN device_models dm ON dm.id = d.device_model_id
          JOIN device_types dt  ON dt.id = dm.device_type_id
          JOIN device_tag_bindings b ON b.device_id = d.id AND b.enabled
          JOIN tags t ON t.id = b.tag_id AND t.code = :tag_code
          LEFT JOIN device_health h ON h.device_id = d.id
         WHERE d.plant_id = :plant_id AND d.status <> 'decommissioned'
           AND dt.code = :type_code
           -- A meter on another line answers no Plant figure (migration 0043).
           AND d.measures_generation
         ORDER BY d.code
    """), {"plant_id": plant_id, "type_code": type_code, "tag_code": tag_code})).all())


def _hold(devices: list[Any]) -> dict[int, timedelta]:
    """How long each Device's value stands: until the sweep would call it late."""
    return {
        device.id: timedelta(seconds=HEALTH_DEGRADED_MULTIPLIER * device.stored_every_s)
        for device in devices
    }


async def _series(
    session: AsyncSession, devices: list[Any], tag_code: str, aggregate: str,
    start: datetime, end: datetime,
) -> tuple[list[tuple[datetime, float | None]], int]:
    """Those Devices' combined per-minute series, and how many buckets were flagged.

    Each bucket's `max_value`: "the moment it rose above 0.5" is the first
    reading above it, and a one-minute average of a ramp would place it late.
    A bucket holding any flagged reading is left out and counted — a flagged
    value is stored, never plotted as data, and here never a start.
    """
    good, flagged = await _bucket_rows(session, devices, tag_code, start, end)
    return held_series(good, _hold(devices), aggregate), flagged


async def _bucket_rows(
    session: AsyncSession, devices: list[Any], tag_code: str,
    start: datetime, end: datetime,
) -> tuple[list[tuple[datetime, int, float]], int]:
    """Each Device's good one-minute `max_value`s, ascending, and the flagged count."""
    if not devices:
        return [], 0
    # Tag id, not a join on its code: the filter then reaches the view's scan
    # (`services/scope.py`, §4.9).
    tags = await scope.tag_ids(session, [tag_code])
    if not tags:
        return [], 0
    rows = (await session.execute(text("""
        SELECT a.bucket, a.device_id, a.max_value,
               coalesce(a.worst_quality, 0) <> 0 AS flagged
          FROM agg_1m_v a
         WHERE a.device_id = ANY(:device_ids) AND a.tag_id = ANY(:tag_ids)
           AND a.bucket >= :start AND a.bucket < :end
         ORDER BY a.bucket, a.device_id
    """), {"device_ids": [device.id for device in devices], "tag_ids": tags,
          "start": start, "end": end})).all()
    good = [
        (row.bucket, row.device_id, float(row.max_value))
        for row in rows if not row.flagged and row.max_value is not None
    ]
    return good, sum(1 for row in rows if row.flagged)


def _observed(at: datetime | None, after: datetime | None, gap: timedelta) -> bool:
    """Whether a transition was seen happen, rather than found already done.

    Seen when the sample before it is no further back than a Device's value
    holds for: then the change happened inside one ordinary reporting interval.
    Across a longer silence it happened somewhere in the silence, and the time
    printed is only when it was first *heard*.
    """
    return at is not None and after is not None and at - after <= gap


def carried_over_midnight(
    before: OperatingDay, after: OperatingDay, gap: timedelta,
) -> bool:
    """Whether a run went on across midnight, heard throughout.

    The day before ended generating, and the day after's first reading was
    already above the start threshold and came within one ordinary interval of
    the last. Then the second day has no start of its own and the first had no
    stop — neither a silence nor a start, and saying either would be wrong. A
    real array does not generate at midnight; a simulator with a shifted sun
    does, and so would a Plant whose timezone is mis-recorded.
    """
    return (
        before.running
        and before.last_sample is not None
        and after.start is not None
        and after.start_after is None
        and after.start - before.last_sample <= gap
    )


async def _exact(
    session: AsyncSession, devices: list[Any], tag_code: str, minute: datetime | None,
    kind: Transition,
) -> datetime | None:
    """A transition the fold found to the minute, pinned to the reading that made it.

    Reads the raw readings of that minute — plus enough before it for every
    Device's held value to be known on entry — through the same `held_series`
    the fold uses. Raw readings are kept thirty days, so today and yesterday
    always have them; where they do not, or nothing in the minute crosses on its
    own, the minute stands.
    """
    if minute is None or not devices:
        return minute
    hold = _hold(devices)
    tags = await scope.tag_ids(session, [tag_code])
    if not tags:
        return minute
    rows = (await session.execute(text("""
        SELECT r.time, r.device_id, r.value
          FROM readings_v r
         WHERE r.device_id = ANY(:device_ids) AND r.tag_id = ANY(:tag_ids)
           AND coalesce(r.quality, 0) = 0 AND r.value IS NOT NULL
           AND r.time >= :start AND r.time < :end
         ORDER BY r.time, r.device_id
    """), {"device_ids": [device.id for device in devices], "tag_ids": tags,
          "start": minute - max(hold.values()), "end": minute + BUCKET})).all()
    series = held_series(
        [(row.time, row.device_id, float(row.value)) for row in rows], hold, "sum")
    return first_crossing(series, minute, minute + BUCKET, kind) or minute


def _day_json(day: date, folded: OperatingDay, gap: timedelta) -> dict[str, Any]:
    return {
        "date": day.isoformat(),
        "start_at": folded.start,
        # The last moment the Plant is known to have been off before it — so
        # an unobserved start reads "between 00:00 and 13:55", not "13:55".
        "start_after": folded.start_after,
        "start_observed": _observed(folded.start, folded.start_after, gap),
        "stop_at": folded.stop,
        "stop_after": folded.stop_after,
        "stop_observed": _observed(folded.stop, folded.stop_after, gap),
        # Still generating at the day's last reading. For a finished day with no
        # stop, this is what separates "went quiet while running" from "never ran".
        "ended_running": folded.running,
        "last_sample_at": folded.last_sample,
    }


async def _peak(
    session: AsyncSession, plant_id: int, start: datetime, end: datetime,
) -> dict[str, Any]:
    """Today's maximum of the Current Power tile's own source."""
    specs, _ = await dashboard.load_slot_specs(session, plant_id)
    spec = next((candidate for candidate in specs if candidate.code == CURRENT_POWER_SLOT), None)
    if spec is None:
        return {"value": None, "at": None, "unit": None, "source": None,
                "undefined_reason": "the Current Power slot is not configured"}
    facts, units = await dashboard.gather(session, plant_id)
    resolved = resolve_all([spec], facts, units)[0]
    source = resolved.source
    if source is None or source.kind != KIND_DEVICE_TAG or source.tag_code is None:
        return {"value": None, "at": None, "unit": resolved.unit, "source": None,
                "undefined_reason": "nothing at this Plant can answer Current Power"}

    candidates = await _devices(
        session, plant_id, source.device_type_code or "", source.tag_code)
    if source.aggregate == "first":
        # The one Device the tile is reading now, or the first bound if none is.
        chosen = [d for d in candidates if d.id in source.device_ids][:1] or candidates[:1]
    else:
        chosen = candidates
    series, _ = await _series(
        session, chosen, source.tag_code, source.aggregate, start, end)
    found = peak(series)
    return {
        "value": None if found is None else found[1],
        "at": None if found is None else found[0],
        "unit": resolved.unit,
        "source": {
            "device_type_code": source.device_type_code, "tag_code": source.tag_code,
            "aggregate": source.aggregate, "device_count": len(chosen),
        },
        "undefined_reason": None if found is not None else "no reading of it today",
    }


async def _grid(session: AsyncSession, plant_id: int) -> dict[str, Any]:
    type_code, tag_code = GRID_STATUS_SOURCE
    breakers = await _devices(session, plant_id, type_code, tag_code)
    tag_id = (await session.execute(
        text("SELECT id FROM tags WHERE code = :code"), {"code": tag_code})).scalar()
    contacts: list[Breaker] = []
    for breaker in breakers:
        raw = (await live.read_current_values(breaker.id)).get(str(tag_id))
        try:
            # A contact is stored as 1.0 or 0.0 (`coerce_value`).
            closed = None if raw is None else float(raw) != 0.0
        except ValueError:
            closed = None
        contacts.append(Breaker(closed=closed, online=breaker.comm_status == "online"))
    status = grid_status(contacts)
    return {
        "state": status.state, "breakers": status.breakers,
        "reporting": status.reporting, "closed": status.closed, "open": status.open,
        "undefined_reason": status.reason,
        "source": {"device_type_code": type_code, "tag_code": tag_code},
    }


def _gap(devices: list[Any]) -> timedelta:
    """The longest silence that is still one ordinary interval for these Devices."""
    return max(_hold(devices).values(), default=timedelta(0)) + BUCKET


def _state_now(
    devices: list[Any], folded_today: OperatingDay, moment: datetime, tag_code: str,
    *, whose: str,
) -> tuple[str | None, str | None]:
    """Running, stopped, not started or unknown — and why, where it is unknown.

    "Running" is only said on fresh evidence: Inverters that went quiet
    mid-afternoon leave a running fold behind them, and silence is not a stop —
    but neither is it still running. One function for the Plant card, the
    Inverter view and the String Analysis screen, so no two of them can call
    the same Inverter generating and idle at once.
    """
    if not devices:
        return None, f"nothing here is bound to {tag_code}"
    if folded_today.running and (
        folded_today.last_sample is None
        or moment - folded_today.last_sample > _gap(devices)
    ):
        return "unknown", f"no {whose} has reported since it was last generating"
    if folded_today.running:
        return "running", None
    if folded_today.start is not None:
        return "stopped", None
    if folded_today.last_sample is None:
        return "unknown", f"no {whose} reading today"
    return "not_started", None


async def device_states(
    session: AsyncSession, plant_id: int, timezone: str | None,
    now: datetime | None = None,
) -> dict[int, tuple[str | None, str | None]]:
    """Each Inverter's operating state on its own output, in one query.

    The same fold and the same `_state_now` as `device_operating_status`, which
    the Inverter view calls one Device at a time; a screen of every Inverter
    cannot afford five queries each. It skips the to-the-second pinning of
    start and stop (`_exact`), which never changes the state. An Inverter not
    bound to the operating Tag is absent — its state is not known.
    """
    moment = now or datetime.now(UTC)
    type_code, tag_code = PLANT_OPERATING_SOURCE
    devices = await _devices(session, plant_id, type_code, tag_code)
    if not devices:
        return {}
    zone = _zone(timezone)
    today_start = _midnight(moment.astimezone(zone).date(), zone)
    hold = _hold(devices)
    # Back far enough that each Device's value on entry to the day is known,
    # exactly as the two-day read in `_operating` would have it.
    good, _ = await _bucket_rows(
        session, devices, tag_code, today_start - max(hold.values()), moment + BUCKET)

    by_device: dict[int, list[tuple[datetime, int, float]]] = {}
    for row in good:
        by_device.setdefault(row[1], []).append(row)
    states: dict[int, tuple[str | None, str | None]] = {}
    for device in devices:
        series = held_series(by_device.get(device.id, []), {device.id: hold[device.id]}, "sum")
        folded = operating_day(s for s in series if s[0] >= today_start)
        states[device.id] = _state_now([device], folded, moment, tag_code, whose="Inverter")
    return states


async def _operating(
    session: AsyncSession, devices: list[Any], tag_code: str, zone: ZoneInfo,
    moment: datetime, *, whose: str,
) -> dict[str, Any]:
    """Running, start and stop for a set of Devices summed — a Plant's Inverters,
    or one Inverter alone. `whose` names them in the reasons ("Inverter")."""
    today = moment.astimezone(zone).date()
    yesterday = today - timedelta(days=1)
    today_start = _midnight(today, zone)
    yesterday_start = _midnight(yesterday, zone)

    series, flagged = await _series(
        session, devices, tag_code, "sum", yesterday_start, moment + BUCKET)
    folded_yesterday = operating_day(s for s in series if s[0] < today_start)
    folded_today = operating_day(s for s in series if s[0] >= today_start)
    # Each start and stop to the second, from the reading that made it.
    folded_yesterday = replace(
        folded_yesterday,
        start=await _exact(session, devices, tag_code, folded_yesterday.start, "start"),
        stop=await _exact(session, devices, tag_code, folded_yesterday.stop, "stop"),
    )
    folded_today = replace(
        folded_today,
        start=await _exact(session, devices, tag_code, folded_today.start, "start"),
        stop=await _exact(session, devices, tag_code, folded_today.stop, "stop"),
    )

    reporting = sum(1 for device in devices if device.comm_status == "online")
    gap = _gap(devices)
    state, reason = _state_now(devices, folded_today, moment, tag_code, whose=whose)

    carried = carried_over_midnight(folded_yesterday, folded_today, gap)
    return {
        "operating": {
            "state": state,
            "undefined_reason": reason,
            "last_sample_at": folded_today.last_sample or folded_yesterday.last_sample,
            "source": {"device_type_code": PLANT_OPERATING_SOURCE[0], "tag_code": tag_code,
                       "aggregate": "sum", "device_count": len(devices),
                       "reporting": reporting},
            "start_above": PLANT_START_ABOVE_KW,
            "stop_at_or_below": PLANT_STOP_AT_OR_BELOW_KW,
            "unit": "kW",
            "resolution": RESOLUTION,
            "flagged_buckets": flagged,
        },
        "today": {**_day_json(today, folded_today, gap), "start_carried_over": carried},
        "yesterday": {**_day_json(yesterday, folded_yesterday, gap), "ran_past_midnight": carried},
    }


async def operating_status(
    session: AsyncSession, plant_id: int, timezone: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The whole card's derived half. Weather and totals come from the slots."""
    moment = now or datetime.now(UTC)
    zone = _zone(timezone)
    today_start = _midnight(moment.astimezone(zone).date(), zone)
    type_code, tag_code = PLANT_OPERATING_SOURCE
    inverters = await _devices(session, plant_id, type_code, tag_code)
    return {
        "plant_id": plant_id,
        "as_of": moment,
        **(await _operating(session, inverters, tag_code, zone, moment, whose="Inverter")),
        "peak": await _peak(session, plant_id, today_start, moment + BUCKET),
        "grid": await _grid(session, plant_id),
    }


async def device_operating_status(
    session: AsyncSession, device_id: int, now: datetime | None = None,
) -> dict[str, Any] | None:
    """The same rule for one Device on its own output — the Inverter view's
    "operating status". None when the Device is not visible to this session.

    The thresholds are the Plant's, applied to one machine: a Plant starts
    when the first of its Inverters does, so an Inverter's own start is the
    same crossing seen from inside it.
    """
    moment = now or datetime.now(UTC)
    _, tag_code = PLANT_OPERATING_SOURCE
    found = (await session.execute(text("""
        SELECT d.id, d.plant_id, p.timezone
          FROM devices d JOIN plants p ON p.id = d.plant_id
         WHERE d.id = :device_id
    """), {"device_id": device_id})).first()
    if found is None:
        return None
    rows = (await session.execute(text("""
        SELECT d.id, d.code, COALESCE(h.comm_status, 'unknown') AS comm_status,
               GREATEST(d.expected_interval_s, coalesce(t.min_interval_s, 0), 60)
                   AS stored_every_s
          FROM devices d
          JOIN device_tag_bindings b ON b.device_id = d.id AND b.enabled
          JOIN tags t ON t.id = b.tag_id AND t.code = :tag_code
          LEFT JOIN device_health h ON h.device_id = d.id
         WHERE d.id = :device_id
    """), {"device_id": device_id, "tag_code": tag_code})).all()
    return {
        "device_id": device_id,
        "plant_id": found.plant_id,
        "as_of": moment,
        **(await _operating(
            session, list(rows), tag_code, _zone(found.timezone), moment, whose="Inverter")),
    }


# ── Start and stop over a run of days (custom reports) ───────────────────────

# Raw readings are kept thirty days; a day older than this keeps the minute the
# fold found rather than asking `_exact` for rows that are gone.
EXACT_WITHIN = timedelta(days=29)


@dataclass(frozen=True, slots=True)
class DayTimes:
    """One Plant-local day's start and stop, as the Plant Status card states them."""

    day: date
    start: datetime | None
    start_observed: bool
    stop: datetime | None
    stop_observed: bool


async def plant_inverters(session: AsyncSession, plant_id: int) -> list[Any]:
    """The Devices whose summed output decides a Plant's start and stop."""
    type_code, tag_code = PLANT_OPERATING_SOURCE
    return await _devices(session, plant_id, type_code, tag_code)


async def operating_days(
    session: AsyncSession, devices: list[Any], timezone: str | None,
    first_day: date, last_day: date, now: datetime,
) -> list[DayTimes]:
    """Each day's start and stop from `first_day` to `last_day`, by the card's rule.

    One read of the whole span — from the midnight before `first_day`, so a run
    carried across that midnight is recognised as one and not as a start — and
    each day folded on its own, exactly as `_operating` folds today and
    yesterday. A day's times are pinned to the second where raw readings are
    still kept, and stay at the minute beyond that.
    """
    if not devices or last_day < first_day:
        return []
    zone = _zone(timezone)
    _, tag_code = PLANT_OPERATING_SOURCE
    start = _midnight(first_day - timedelta(days=1), zone)
    end = min(_midnight(last_day + timedelta(days=1), zone), now + BUCKET)
    series, _ = await _series(session, devices, tag_code, "sum", start, end)
    by_day: dict[date, list[tuple[datetime, float | None]]] = {}
    for at, value in series:
        by_day.setdefault(at.astimezone(zone).date(), []).append((at, value))

    gap = _gap(devices)
    out: list[DayTimes] = []
    previous = operating_day(by_day.get(first_day - timedelta(days=1), []))
    day = first_day
    while day <= last_day:
        folded = operating_day(by_day.get(day, []))
        carried = carried_over_midnight(previous, folded, gap)
        if _midnight(day, zone) >= now - EXACT_WITHIN:
            folded = replace(
                folded,
                start=await _exact(session, devices, tag_code, folded.start, "start"),
                stop=await _exact(session, devices, tag_code, folded.stop, "stop"),
            )
        out.append(DayTimes(
            day=day,
            # A run carried over midnight did not start that day (`carried_over_midnight`).
            start=None if carried else folded.start,
            start_observed=_observed(folded.start, folded.start_after, gap),
            stop=folded.stop,
            stop_observed=_observed(folded.stop, folded.stop_after, gap),
        ))
        previous = folded
        day += timedelta(days=1)
    return out
