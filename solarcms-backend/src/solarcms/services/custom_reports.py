"""Custom reports: any Devices' readings, across Plants, at the interval the client picks.

The table this builds is the same `ReportTable` the standard reports build, so
the preview, CSV, Excel and PDF are rendered by the same code and cannot
disagree (CLAUDE.md, "The Reports screen previews what it downloads").

Everything is read through the request's RLS session: a Device the caller
cannot see is refused by name, never silently left out, and a saved report run
by someone else shows them only what they may see.

Values come from the 15-minute or 1-minute tier (`domain/custom_reports.plan`),
re-bucketed to the chosen interval on the **first Plant's clock**. A bucket
flagged for a rejected value is left out of every summary and counted in the
notes (Guardrail 23); an interval nobody reported is empty, never zero.

Plant start and stop are the exception: offered on each Plant's `PLANT_KPI`
Device like any reading, but worked out per day from the Inverters' history by
the Plant Status card's own rule (`domain/custom_reports.OPERATING_TAGS`).
So is a meter's energy today where it sends only lifetime totals: offered as
the today's register it does not send, and worked out from the lifetime one's
advance since the Plant's midnight (`domain/custom_reports.since_midnight`).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from solarcms.domain.assumptions import (
    PLANT_START_ABOVE_KW,
    PLANT_STOP_AT_OR_BELOW_KW,
    QUALITY_UNPARSEABLE,
    REPORT_HOLD_MULTIPLIER,
)
from solarcms.domain.counters import jump_rate
from solarcms.domain.custom_reports import (
    LABELS,
    MAX_SOURCE_ROWS,
    OPERATING_DEVICE_TYPE,
    OPERATING_TAGS,
    TODAY_FROM_LIFETIME,
    DayTransition,
    ReportTooLarge,
    SinceMidnight,
    changes,
    hold_latest,
    hold_limit,
    operating_refusal,
    place_transitions,
    plan,
    since_midnight,
    summary_for,
    today_source,
)
from solarcms.domain.periods import local_midnight, report_window
from solarcms.domain.slots import METER_TYPES
from solarcms.domain.tiering import TIERS, Tier
from solarcms.schemas.reports import CustomReportDefinition
from solarcms.services import operating
from solarcms.services.energy import read_register_buckets
from solarcms.services.report_tables import Column, PlantInfo, ReportTable, period_notes


class ReportRefused(ValueError):
    """A definition that cannot be run, with a sentence the reader can act on."""


def _digits(unit: str | None) -> int:
    # Power factor (`ratio`) to two decimals, as on every screen.
    return 0 if unit in ("count", "code", "bool") else 2


async def catalog(session: AsyncSession, plant_ids: list[int]) -> dict[str, Any]:
    """The Devices of the chosen Plants and the readings each one sends."""
    plants = (await session.execute(text("""
        SELECT p.id, p.code, p.name, p.timezone, c.code AS client_code
          FROM plants p JOIN clients c ON c.id = p.client_id
         WHERE p.id = ANY(:ids) ORDER BY p.code
    """), {"ids": plant_ids})).all()
    visible = [p.id for p in plants]
    devices = (await session.execute(text("""
        SELECT d.id, d.code, d.name, d.plant_id, dt.code AS type_code, dt.name AS type_name
          FROM devices d
          JOIN device_models dm ON dm.id = d.device_model_id
          JOIN device_types dt ON dt.id = dm.device_type_id
         WHERE d.plant_id = ANY(:ids) AND d.status <> 'decommissioned'
         ORDER BY d.plant_id, dt.code, d.code
    """), {"ids": visible})).all()
    device_ids = [d.id for d in devices]
    tags: dict[int, list[dict[str, Any]]] = defaultdict(list)
    if device_ids:
        # Every Tag a Device is bound to — and the calculated ones it has
        # actually produced in the last week, which have no binding of their own.
        rows = (await session.execute(text("""
            SELECT DISTINCT x.device_id, t.code, t.name, t.unit, t.category, t.is_cumulative
              FROM (
                    SELECT b.device_id, b.tag_id FROM device_tag_bindings b
                     WHERE b.device_id = ANY(:ids) AND b.enabled
                    UNION
                    SELECT a.device_id, a.tag_id FROM agg_1h_v a
                      JOIN tags f ON f.id = a.tag_id AND f.formula IS NOT NULL
                     WHERE a.device_id = ANY(:ids) AND a.bucket > now() - interval '7 days'
                   ) x
              JOIN tags t ON t.id = x.tag_id
             ORDER BY x.device_id, t.code
        """), {"ids": device_ids})).all()
        for row in rows:
            if row.code in OPERATING_TAGS:
                continue  # offered below, worked out from history
            tags[row.device_id].append({
                "code": row.code, "name": row.name, "unit": row.unit,
                "category": row.category, "cumulative": row.is_cumulative,
            })
        # Plant start and stop, on the Plant's own KPI Device. Never bound and
        # never a formula, so the union above cannot find them; worked out per
        # day in `build`. No unit: the cell is a time of day, not a number.
        kpi_devices = [d.id for d in devices if d.type_code == OPERATING_DEVICE_TYPE]
        if kpi_devices:
            operating_tags = (await session.execute(text("""
                SELECT code, name, category FROM tags WHERE code = ANY(:codes) ORDER BY code DESC
            """), {"codes": list(OPERATING_TAGS)})).all()
            for device_id in kpi_devices:
                tags[device_id].extend(
                    {"code": t.code, "name": t.name, "unit": None,
                     "category": t.category, "cumulative": False}
                    for t in operating_tags)
        # A meter's energy today, on a meter that sends only lifetime totals:
        # offered as the register it does not send, worked out in `build`.
        worked_out = [
            (d.id, code) for d in devices for code in TODAY_FROM_LIFETIME
            if today_source(d.type_code, code, {t["code"] for t in tags.get(d.id, [])})]
        if worked_out:
            today_tags = {t.code: t for t in (await session.execute(text("""
                SELECT code, name, unit, category, is_cumulative FROM tags WHERE code = ANY(:codes)
            """), {"codes": list(TODAY_FROM_LIFETIME)})).all()}
            for device_id, code in worked_out:
                if (t := today_tags.get(code)) is not None:
                    tags[device_id].append({
                        "code": t.code, "name": t.name, "unit": t.unit,
                        "category": t.category, "cumulative": t.is_cumulative})
            for device_id in {device_id for device_id, _code in worked_out}:
                tags[device_id].sort(key=lambda tag: tag["code"])
    return {
        "plants": [{"id": p.id, "code": p.code, "name": p.name, "timezone": p.timezone,
                    "client_code": p.client_code} for p in plants],
        "devices": [{"id": d.id, "code": d.code, "name": d.name, "plant_id": d.plant_id,
                     "type_code": d.type_code, "type_name": d.type_name,
                     "tags": tags.get(d.id, [])} for d in devices],
    }


async def build(
    session: AsyncSession, definition: CustomReportDefinition, now: datetime,
    *, show_rejected: bool = True,
) -> ReportTable:
    """The table a custom report shows and downloads.

    `show_rejected=False` is for a caller that cannot draw the mark — a screen
    built before `ReportTable.rejected` existed, which would show a rejected
    value as an ordinary figure. For it such a cell stays empty, as it was.
    """
    device_ids = sorted({s.device_id for s in definition.series})
    devices = {
        row.id: row for row in (await session.execute(text("""
            SELECT d.id, d.code, d.plant_id, p.code AS plant_code, p.name AS plant_name,
                   p.timezone, p.client_id, p.ac_capacity_kw, dt.code AS type_code,
                   d.expected_interval_s
              FROM devices d JOIN plants p ON p.id = d.plant_id
              JOIN device_models dm ON dm.id = d.device_model_id
              JOIN device_types dt ON dt.id = dm.device_type_id
             WHERE d.id = ANY(:ids)
        """), {"ids": device_ids})).all()
    }
    missing = [i for i in device_ids if i not in devices]
    if missing:
        raise ReportRefused(
            f"{len(missing)} of the chosen Devices {'is' if len(missing) == 1 else 'are'} "
            "not visible to you any more; "
            "remove them from the report and run it again.")
    tag_codes = sorted({s.tag_code for s in definition.series})
    tags = {
        row.code: row for row in (await session.execute(text("""
            SELECT id, code, name, unit, rollup_method, is_cumulative, min_interval_s
              FROM tags WHERE code = ANY(:codes)
        """), {"codes": tag_codes})).all()
    }
    unknown = [c for c in tag_codes if c not in tags]
    if unknown:
        raise ReportRefused(f"There is no reading called {', '.join(unknown)}.")

    # The first Plant's clock decides the days and the interval boundaries.
    first = devices[definition.series[0].device_id]
    zone = ZoneInfo(first.timezone)
    try:
        window = report_window(definition.period, now, zone, definition.from_date,
                               definition.to_date, definition.from_time, definition.to_time)
    except ValueError as exc:
        raise ReportRefused(str(exc)) from exc
    try:
        report_plan = plan(definition.interval_minutes, window.start, window.end,
                           len(definition.series), now)
    except ReportTooLarge as exc:
        raise ReportRefused(str(exc)) from exc

    def is_operating(ref: Any) -> bool:
        return (ref.tag_code in OPERATING_TAGS
                and devices[ref.device_id].type_code == OPERATING_DEVICE_TYPE)

    # A meter's energy today, worked out where the meter sends none of its own.
    bound = await _bound_tags(
        session, [i for i in device_ids if devices[i].type_code in METER_TYPES],
        [*TODAY_FROM_LIFETIME, *TODAY_FROM_LIFETIME.values()])
    sources = {
        (ref.device_id, ref.tag_code): lifetime for ref in definition.series
        if (lifetime := today_source(devices[ref.device_id].type_code, ref.tag_code,
                                     bound.get(ref.device_id, set())))}

    # The Plant is named in a heading only when there is more than one to tell apart.
    several_plants = len({d.plant_id for d in devices.values()}) > 1
    operating_refs = [ref for ref in definition.series if is_operating(ref)]
    read_refs = [ref for ref in definition.series
                 if not is_operating(ref) and (ref.device_id, ref.tag_code) not in sources]
    times = [window.start + report_plan.interval * i for i in range(report_plan.rows)]
    transitions, operating_notes = await _operating_transitions(
        session, operating_refs, devices, window.start, window.end, definition, now)
    worked_out, today_notes = await _today_from_lifetime(
        session, sources, devices, tags, Tier(report_plan.tier), window.start, window.end,
        times, report_plan.interval, now, several_plants=several_plants)

    # The `_any` columns are every period whose readings arrived as numbers,
    # rejected ones included: shown, marked, only in a row with no accepted
    # period at all. ⚠ Never a period holding an unreadable reading — what is
    # stored for one never arrived. ⚠ A period is rejected as a whole
    # (`worst_quality`), so on the 15-minute tier a marked figure can be worked
    # out from accepted and rejected readings together; the note says so.
    view = f"{report_plan.tier}_v"
    read_devices = sorted({ref.device_id for ref in read_refs})
    read_tags = sorted({tags[ref.tag_code].id for ref in read_refs})
    rows = (await session.execute(text(f"""
        SELECT time_bucket(make_interval(mins => CAST(:interval AS integer)), a.bucket,
                           CAST(:zone AS text), CAST(:origin AS timestamptz)) AS interval_start,
               a.device_id, a.tag_id,
               sum(a.avg_value * a.sample_count) FILTER (WHERE good)
                 / NULLIF(sum(a.sample_count) FILTER (WHERE good), 0) AS avg_v,
               min(a.min_value) FILTER (WHERE good) AS min_v,
               max(a.max_value) FILTER (WHERE good) AS max_v,
               last(a.last_value, a.bucket) FILTER (WHERE good) AS last_v,
               first(a.min_value, a.bucket) FILTER (WHERE good) AS first_v,
               sum(a.avg_value * a.sample_count) FILTER (WHERE arrived)
                 / NULLIF(sum(a.sample_count) FILTER (WHERE arrived), 0) AS avg_any,
               min(a.min_value) FILTER (WHERE arrived) AS min_any,
               max(a.max_value) FILTER (WHERE arrived) AS max_any,
               last(a.last_value, a.bucket) FILTER (WHERE arrived) AS last_any,
               count(*) FILTER (WHERE NOT good) AS flagged
          FROM (SELECT *, COALESCE(worst_quality, 0) = 0 AS good,
                       COALESCE(worst_quality, 0) < CAST(:unreadable AS integer) AS arrived
                  FROM {view}
                 WHERE device_id = ANY(:devices) AND tag_id = ANY(:tags)
                   AND bucket >= :start AND bucket < :end) a
         GROUP BY 1, 2, 3
    """), {"interval": definition.interval_minutes, "zone": first.timezone,
           "origin": window.start, "devices": read_devices,
           "tags": read_tags, "start": window.start,
           "end": window.end, "unreadable": QUALITY_UNPARSEABLE})).all() if read_refs else []

    by_series: dict[tuple[int, int], dict[datetime, Any]] = defaultdict(dict)
    flagged = 0
    for row in rows:
        # Not `row.t`: on a SQLAlchemy Row that is the row itself, as a tuple.
        by_series[(row.device_id, row.tag_id)][row.interval_start] = row
        flagged += int(row.flagged or 0)

    columns = [Column("time", "Time", "datetime")]
    table_rows: list[dict[str, Any]] = [
        {"time": moment.astimezone(zone).isoformat()} for moment in times]
    summaries: dict[str, list[str]] = defaultdict(list)
    held = 0
    rejected: list[tuple[int, str]] = []
    for index, ref in enumerate(definition.series):
        device = devices[ref.device_id]
        tag = tags[ref.tag_code]
        key = f"c{index}"
        if is_operating(ref):
            # The Plant is the subject, not its KPI panel: "SF_NORTH · Plant Start Time".
            columns.append(Column(
                key,
                f"{device.plant_code} · {tag.name}" if several_plants else tag.name, "text"))
            placed = place_transitions(
                times, report_plan.interval,
                transitions.get((device.plant_id, OPERATING_TAGS[ref.tag_code]), []), zone)
            for row_index, shown in enumerate(placed):
                table_rows[row_index][key] = shown
            continue
        how = summary_for(tag.rollup_method, tag.is_cumulative, definition.aggregation)
        columns.append(Column(
            key,
            f"{device.plant_code} · {device.code} · {tag.name}" if several_plants
            else f"{device.code} · {tag.name}",
            "count" if tag.unit in ("count", "code", "bool") else "number",
            "" if tag.unit in ("code", "bool") else (tag.unit or ""), _digits(tag.unit)))
        summaries[LABELS[how]].append(tag.name)
        series = by_series.get((ref.device_id, tag.id), {})
        # How long this reading's latest value stands in for a row nothing fell in.
        limit = hold_limit(device.expected_interval_s, tag.min_interval_s)
        marked: set[int] = set()
        if (ref.device_id, ref.tag_code) in sources:
            result = worked_out.get((ref.device_id, ref.tag_code))
            values = result.values[how] if result else [None] * len(times)
            if result is not None:
                held += result.held
                if how == "change" and show_rejected:
                    marked = set(result.rejected_change)
                elif how == "change":
                    values = [None if row_index in result.rejected_change else value
                              for row_index, value in enumerate(values)]
        elif how == "change":
            # The register's latest reading stands through a short gap, so the
            # row after it is handed what accrued since, and the gap reads 0 —
            # never across a silence longer than the hold (`changes`).
            lasts, source = hold_latest(
                [_float(series[t].last_v) if t in series else None for t in times],
                [_float(series[t].last_v) if t in series else None for t in times],
                times, limit)
            firsts = [_float(series[t].first_v) if t in series else None for t in times]
            values = changes(lasts, firsts)
            held += sum(1 for origin in source if origin is not None)
        else:
            figures: list[float | None] = []
            latest: list[float | None] = []
            arrived: set[int] = set()
            for row_index, moment in enumerate(times):
                found = series.get(moment)
                value = _float(getattr(found, f"{how}_v")) if found is not None else None
                last = _float(found.last_v) if found is not None else None
                if found is not None and value is None and show_rejected:
                    # Nothing accepted in this row: what arrived, as it arrived.
                    value = _float(getattr(found, f"{how}_any"))
                    last = _float(found.last_any)
                    if value is not None:
                        arrived.add(row_index)
                figures.append(value)
                latest.append(last if last is not None else value)
            values, source = hold_latest(figures, latest, times, limit)
            held += sum(1 for origin in source if origin is not None)
            # A repeated value keeps the mark of the reading it repeats.
            marked = arrived | {row_index for row_index, origin in enumerate(source)
                                if origin in arrived}
        for row_index, value in enumerate(values):
            table_rows[row_index][key] = value
        rejected.extend((row_index, key) for row_index in sorted(marked)
                        if values[row_index] is not None)

    plant_codes = sorted({d.plant_code for d in devices.values()})
    info = PlantInfo(
        id=first.plant_id, client_id=first.client_id,
        code=(plant_codes[0] if len(plant_codes) == 1
              else f"{plant_codes[0]}+{len(plant_codes) - 1}"),
        name=first.plant_name if len(plant_codes) == 1 else f"{len(plant_codes)} Plants",
        timezone=first.timezone, dc_kwp=None, ac_kw=None,
    )
    table = ReportTable(
        kind="custom", plant=info, window=window, columns=columns, rows=table_rows,
        source_tier=report_plan.tier, title_text=definition.name or "Custom report",
        rejected=rejected,
    )
    interval_text = _interval_text(definition.interval_minutes)
    table.notes.insert(0, f"One row every {interval_text}" + (", showing " + "; ".join(
        f"the {label} of {', '.join(sorted(set(names))[:4])}"
        f"{' and others' if len(set(names)) > 4 else ''}"
        for label, names in summaries.items()) if summaries else "") + ".")
    table.notes.extend(operating_notes)
    table.notes.extend(today_notes)
    if definition.aggregation == "change" and LABELS["change"] not in summaries:
        table.notes.append("“Change” applies to registers only; none of these readings is one, "
                           "so each keeps its own summary.")
    zones = {d.timezone for d in devices.values()}
    if len(zones) > 1:
        table.notes.append(f"The chosen Plants keep different clocks; every time here is "
                           f"{first.plant_code}'s ({first.timezone}).")
    if flagged:
        table.notes.append(f"{flagged:,} {report_plan.tier.removeprefix('agg_')} period(s) held "
                           "a rejected value, which is left out of every average, peak and "
                           "total.")
    if rejected:
        table.notes.append(
            f"{len(rejected):,} value(s) are marked *: the row held a reading that was "
            "rejected as outside what it can be, or a register step no Plant could make, and "
            "nothing wholly accepted. The figure is worked out from everything that arrived "
            "in that row, the rejected reading included, and is counted in no total.")
    if held:
        table.notes.append(
            f"{held:,} value(s) repeat the reading before them: where a reading arrived less "
            f"often than the rows, its latest value stands for up to {REPORT_HOLD_MULTIPLIER} "
            "times its usual spacing. A cell left empty means nothing arrived for longer than "
            "that.")
    table.notes[:0] = period_notes(table, now, [("readings", Tier(report_plan.tier))])
    return table


async def _operating_transitions(
    session: AsyncSession, refs: list[Any], devices: dict[int, Any],
    start: datetime, end: datetime, definition: CustomReportDefinition, now: datetime,
) -> tuple[dict[tuple[int, str], list[DayTransition]], list[str]]:
    """Each chosen Plant's starts and stops over the window, and the notes about them.

    Keyed by (Plant, "start" | "stop"). Refused, with the reason, where the
    interval is longer than a day or the minute-by-minute history needed is not
    kept or too large to read.
    """
    if not refs:
        return {}, []
    refusal = operating_refusal(definition.interval_minutes)
    if refusal:
        raise ReportRefused(refusal)
    if start < now - timedelta(days=365):
        raise ReportRefused(
            "Plant start and stop are worked out from minute-by-minute readings, which are "
            "kept for a year; this period reaches further back.")
    plants: dict[int, Any] = {}
    for ref in refs:
        plants.setdefault(devices[ref.device_id].plant_id, devices[ref.device_id])
    out: dict[tuple[int, str], list[DayTransition]] = {}
    notes: list[str] = []
    for plant_id, plant in sorted(plants.items(), key=lambda item: item[1].plant_code):
        inverters = await operating.plant_inverters(session, plant_id)
        if not inverters:
            notes.append(f"{plant.plant_code} has no Inverter bound to AC power, so it has "
                         "no start or stop to show.")
            continue
        # The whole span is read a minute at a time, Inverter by Inverter.
        minutes = (min(end, now) - start + timedelta(days=1)) / timedelta(minutes=1)
        if minutes * len(inverters) > MAX_SOURCE_ROWS:
            raise ReportRefused(
                f"Plant start and stop for {plant.plant_code} are worked out minute by minute "
                f"from its {len(inverters)} Inverters, and this period is too long to read "
                "that way. Choose a shorter period, or leave them out.")
        zone = ZoneInfo(plant.timezone)
        last_moment = min(end, now) - timedelta(microseconds=1)
        days = await operating.operating_days(
            session, inverters, plant.timezone,
            start.astimezone(zone).date(), last_moment.astimezone(zone).date(), now)
        out[(plant_id, "start")] = [
            DayTransition(d.start, d.start_observed) for d in days if d.start is not None]
        out[(plant_id, "stop")] = [
            DayTransition(d.stop, d.stop_observed) for d in days if d.stop is not None]
    notes.append(
        "Plant start and stop are each day's first rise of the Inverters' summed AC power "
        f"above {PLANT_START_ABOVE_KW:g} kW, and its fall to {PLANT_STOP_AT_OR_BELOW_KW:g} kW "
        "with no restart after it — the Plant Status card's rule, a proposed one. "
        "“by …” marks one that fell in a silence: the time it was first heard. A day still "
        "generating at its last reading has no stop.")
    return out, notes


async def _bound_tags(
    session: AsyncSession, device_ids: list[int], codes: list[str],
) -> dict[int, set[str]]:
    """Which of `codes` each Device has an enabled binding to."""
    if not device_ids:
        return {}
    rows = (await session.execute(text("""
        SELECT b.device_id, t.code
          FROM device_tag_bindings b JOIN tags t ON t.id = b.tag_id
         WHERE b.device_id = ANY(:ids) AND b.enabled AND t.code = ANY(:codes)
    """), {"ids": device_ids, "codes": codes})).all()
    out: dict[int, set[str]] = defaultdict(set)
    for row in rows:
        out[row.device_id].add(row.code)
    return out


async def _today_from_lifetime(
    session: AsyncSession, sources: dict[tuple[int, str], str], devices: dict[int, Any],
    tags: dict[str, Any], tier: Tier, start: datetime, end: datetime,
    times: list[datetime], interval: timedelta, now: datetime, *, several_plants: bool,
) -> tuple[dict[tuple[int, str], SinceMidnight], list[str]]:
    """A meter's energy today, from its lifetime register, row by row — and the notes.

    Keyed by (Device, today's Tag). Read as the dashboard's "Energy Exported"
    reads it (`read_register_buckets`), from the earliest midnight among the
    meters' Plants — so a period starting at 10:00 still counts the morning —
    and never only the meters that measure the solar output: the reader chose
    this meter.
    """
    if not sources:
        return {}, []
    zones = {device_id: ZoneInfo(devices[device_id].timezone) for device_id, _tag in sources}
    since = min(local_midnight(start.astimezone(zone).date(), zone) for zone in zones.values())
    found = await read_register_buckets(
        session, tier=tier,
        pairs=sorted({(devices[device_id].type_code, lifetime)
                      for (device_id, _tag), lifetime in sources.items()}),
        start=since, end=end,
        plant_ids=sorted({devices[device_id].plant_id for device_id, _tag in sources}),
        generation_only=False)
    registers = {(item.series.device_id, item.series.tag_code): item for item in found}
    width = next(spec.resolution for spec in TIERS if spec.tier == tier)
    stored_every = {row.code: row.min_interval_s for row in (await session.execute(text("""
        SELECT code, min_interval_s FROM tags WHERE code = ANY(:codes)
    """), {"codes": sorted(set(sources.values()))})).all()}

    def named(device_id: int) -> str:
        device = devices[device_id]
        return f"{device.plant_code} · {device.code}" if several_plants else str(device.code)

    out: dict[tuple[int, str], SinceMidnight] = {}
    refused: set[str] = set()
    for (device_id, tag_code), lifetime in sources.items():
        register = registers.get((device_id, lifetime))
        if register is None:
            continue
        result = since_midnight(
            register.buckets, times, interval, width=width, zone=zones[device_id], now=now,
            max_rate_per_hour=jump_rate(
                register.series, _float(devices[device_id].ac_capacity_kw)),
            hold=hold_limit(devices[device_id].expected_interval_s, stored_every.get(lifetime)))
        out[(device_id, tag_code)] = result
        if result.refused:
            refused.add(named(device_id))

    meters = sorted({named(device_id) for device_id, _tag in sources})
    readings = sorted({tags[tag_code].name for _device, tag_code in sources})
    one = len(meters) == 1
    register_of = "the meter's lifetime register" if one else "each meter's lifetime register"
    notes = [
        f"{' and '.join(readings)} for {', '.join(meters)} "
        f"{'is' if len(readings) == 1 else 'are'} worked out from {register_of}: how far it "
        "had advanced since its first reading after the Plant's midnight, as the dashboard's "
        "Energy Exported and Energy Imported are, because "
        f"{'that meter sends' if one else 'those meters send'} no register of today's energy. "
        "Provisional until the client says which register is binding (OPEN-14)."]
    if refused:
        notes.append(
            f"A lifetime-register step of {', '.join(sorted(refused))} went backwards or jumped "
            "further than the Plant could produce and was not counted; the energy today after "
            "it is short by an amount this report cannot state. A row whose only step was that "
            "one keeps the total reached before it.")
    return out, notes


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _interval_text(minutes: int) -> str:
    if minutes % (24 * 60) == 0:
        days = minutes // (24 * 60)
        return "day" if days == 1 else f"{days} days"
    if minutes % 60 == 0:
        hours = minutes // 60
        return "hour" if hours == 1 else f"{hours} hours"
    return "minute" if minutes == 1 else f"{minutes} minutes"
