"""Read cumulative registers from an aggregate tier, for `domain/counters`.

The I/O half of the energy calculation: one query per call, returning each
Device's readings of the requested (Device Type, Tag) pairs in time order. The
arithmetic — which steps count, which Type answers — is `domain/counters`, so
the KPI endpoint, the Block endpoint and the Reports all reach the same figure
from the same rule.

⚠ `client_id` is **required** from the scheduler. It reads with platform
privileges, so the barrier views do not scope it (`app_is_platform_admin()` is
true); without the predicate a Report would include another Client's meters.
The API passes none — RLS on `devices` already scopes every row it can see.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from solarcms.domain.assumptions import (
    PLANT_IRRADIANCE_LIVE_SOURCE,
    PLANT_IRRADIANCE_TILTED_SOURCE,
    QUALITY_GOOD,
)
from solarcms.domain.counters import (
    CounterBucket,
    DeviceSeries,
    PlantEnergy,
    samples_from_buckets,
)
from solarcms.domain.irradiation import (
    IrradianceBucket,
    LiveIrradiance,
    integrate_irradiance,
    live_for_pr,
    live_hold,
)
from solarcms.domain.tiering import TIERS, Tier
from solarcms.services import scope


@dataclass(frozen=True, slots=True)
class RegisterBuckets:
    """One Device's register: its series, and the aggregate buckets it came from."""

    plant_id: int
    series: DeviceSeries
    buckets: tuple[CounterBucket, ...]


async def read_counter_series(
    session: AsyncSession,
    *,
    tier: Tier,
    pairs: Sequence[tuple[str, str]],
    start: datetime,
    end: datetime | None = None,
    plant_ids: Sequence[int] | None = None,
    block_id: int | None = None,
    client_id: int | None = None,
) -> dict[int, list[DeviceSeries]]:
    """Per Plant, every Device's series for the given pairs, from `tier`.

    Reads the tier's `_v` barrier view — the API holds no privilege on the
    telemetry relations themselves (migrations 0008/0010). The relation name is
    interpolated rather than bound because no driver can parameterise a table
    name; it comes from the `Tier` enum, never from a caller's input.
    """
    result: dict[int, list[DeviceSeries]] = {}
    for item in await read_register_buckets(
            session, tier=tier, pairs=pairs, start=start, end=end, plant_ids=plant_ids,
            block_id=block_id, client_id=client_id):
        result.setdefault(item.plant_id, []).append(item.series)
    return result


async def read_register_buckets(
    session: AsyncSession,
    *,
    tier: Tier,
    pairs: Sequence[tuple[str, str]],
    start: datetime,
    end: datetime | None = None,
    plant_ids: Sequence[int] | None = None,
    block_id: int | None = None,
    client_id: int | None = None,
    generation_only: bool = True,
) -> list[RegisterBuckets]:
    """`read_counter_series`' read, keeping each Device's buckets beside its series —
    for a caller that cuts a register into days itself (`domain/custom_reports`).

    `generation_only=False` is for a caller asking about Devices the reader
    chose rather than about the Plant's energy: a custom report's meter column.
    """
    if plant_ids is None and block_id is None:
        raise ValueError("read_counter_series needs plant_ids or block_id")
    # The ids first, so the view is read for exactly these Devices and Tags
    # rather than for the whole fleet (`services/scope.py`, §4.9).
    # A meter on another line than the solar output is never a Plant's energy.
    devices = await scope.device_ids(
        session, plant_ids=plant_ids, block_id=block_id, client_id=client_id,
        type_codes=[type_code for type_code, _tag in pairs],
        generation_only=generation_only)
    tags = await scope.tag_ids(session, [tag_code for _type, tag_code in pairs])
    if not devices or not tags:
        return []
    scope_sql = ["a.device_id = ANY(:device_ids)", "a.tag_id = ANY(:tag_ids)"]
    params: dict[str, Any] = {
        "start": start, "end": end, "device_ids": devices, "tag_ids": tags,
        "pairs": [f"{type_code}:{tag_code}" for type_code, tag_code in pairs],
    }
    # Kept beside the ids, though the ids already imply them: `client_id` is
    # the scheduler's only isolation, and stating it twice costs nothing.
    if plant_ids is not None:
        scope_sql.append("d.plant_id = ANY(:plant_ids)")
        params["plant_ids"] = list(plant_ids)
    if block_id is not None:
        scope_sql.append("d.block_id = :block_id")
        params["block_id"] = block_id
    if client_id is not None:
        scope_sql.append("d.client_id = :client_id")
        params["client_id"] = client_id

    rows = (await session.execute(text(f"""
        SELECT d.plant_id, d.id AS device_id, d.code AS device_code,
               dt.code AS type_code, t.code AS tag_code, d.rated_capacity_kw,
               a.bucket, a.min_value, a.last_value
          FROM {tier.value}_v a
          JOIN devices d        ON d.id = a.device_id
          JOIN device_models dm ON dm.id = d.device_model_id
          JOIN device_types dt  ON dt.id = dm.device_type_id
          JOIN tags t           ON t.id = a.tag_id
         WHERE {" AND ".join(scope_sql)}
           AND a.bucket >= :start
           AND (CAST(:end AS timestamptz) IS NULL OR a.bucket < CAST(:end AS timestamptz))
           AND (dt.code || ':' || t.code) = ANY(:pairs)
           AND a.last_value IS NOT NULL
         ORDER BY d.id, t.code, a.bucket
    """), params)).all()

    # A bucket's `last_value` is the last reading *in* it, taken near its end,
    # so the sample is stamped at the bucket's end. Stamping it at the start
    # would attribute every hour's energy to the hour before — and a Report's
    # daily totals to the wrong local day around midnight. The first bucket's
    # `min_value` is where the register stood when the series began; see
    # `samples_from_buckets` for what was lost without it.
    resolution = next(spec.resolution for spec in TIERS if spec.tier == tier)
    now = datetime.now(UTC)
    grouped: dict[tuple[int, int, str], dict[str, Any]] = {}
    for row in rows:
        key = (row.plant_id, row.device_id, row.tag_code)
        entry = grouped.setdefault(key, {
            "plant_id": row.plant_id, "device_id": row.device_id,
            "device_code": row.device_code, "type_code": row.type_code,
            "tag_code": row.tag_code,
            "rated": float(row.rated_capacity_kw) if row.rated_capacity_kw else None,
            "buckets": [],
        })
        entry["buckets"].append(CounterBucket(
            row.bucket,
            float(row.min_value) if row.min_value is not None else None,
            float(row.last_value)))

    return [
        RegisterBuckets(
            plant_id=entry["plant_id"],
            series=DeviceSeries(
                device_id=entry["device_id"], device_code=entry["device_code"],
                device_type_code=entry["type_code"], tag_code=entry["tag_code"],
                samples=samples_from_buckets(entry["buckets"], resolution, now),
                rated_capacity_kw=entry["rated"],
            ),
            buckets=tuple(entry["buckets"]),
        )
        for entry in grouped.values()
    ]



async def read_live_irradiance(
    session: AsyncSession,
    *,
    tier: Tier,
    start: datetime,
    end: datetime | None = None,
    plant_ids: Sequence[int] | None = None,
    client_id: int | None = None,
    tilted_fallback: bool = True,
) -> dict[int, list[LiveIrradiance]]:
    """Per Plant, each weather station's live GHI over the window, integrated.

    Where no station of a Plant read any GHI while a tilted sensor read the
    sun, that Plant's live GTI is returned instead, marked `tilted`
    (`irradiation.live_for_pr`) — unless `tilted_fallback` is off, for a caller
    that prints the figure under the name GHI.

    The stand-in for a station whose daily register is missing or stuck
    (`domain/irradiation`). Read no coarser than hourly, whatever `tier` says:
    a daily bucket's mean covers only the hours the station reported, and
    multiplied by twenty-four it credits a station silent at night with its
    daytime sun all night long. The raw tier has no buckets, so the minute
    tier stands in for it.

    `client_id` is required from the scheduler, as for `read_counter_series`.
    """
    if plant_ids is None:
        raise ValueError("read_live_irradiance needs plant_ids")
    if tier == Tier.AGG_1D:
        tier = Tier.AGG_1H
    elif tier == Tier.READINGS:
        tier = Tier.AGG_1M
    type_code, tag_code = PLANT_IRRADIANCE_LIVE_SOURCE
    tilted_code = PLANT_IRRADIANCE_TILTED_SOURCE[1]
    # The ids first, as `read_counter_series` does (`services/scope.py`, §4.9).
    devices = await scope.device_ids(
        session, plant_ids=plant_ids, client_id=client_id, type_codes=[type_code])
    tags = await scope.tag_ids(
        session, [tag_code, tilted_code] if tilted_fallback else [tag_code])
    if not devices or not tags:
        return {}
    scope_sql = ["a.device_id = ANY(:device_ids)", "a.tag_id = ANY(:tag_ids)",
                 "d.plant_id = ANY(:plant_ids)"]
    params: dict[str, Any] = {
        "start": start, "end": end, "device_ids": devices, "tag_ids": tags,
        "plant_ids": list(plant_ids),
    }
    if client_id is not None:
        scope_sql.append("d.client_id = :client_id")
        params["client_id"] = client_id

    # How far apart the station's readings are stored by design: the slower of
    # how often it sends and how often its GHI is kept (`tags.min_interval_s`).
    rows = (await session.execute(text(f"""
        SELECT d.plant_id, d.id AS device_id, d.code AS device_code, t.code AS tag_code,
               GREATEST(coalesce(d.expected_interval_s, 0), coalesce(t.min_interval_s, 0))
                   AS spacing_s,
               a.bucket, a.avg_value, a.worst_quality
          FROM {tier.value}_v a
          JOIN devices d ON d.id = a.device_id
          JOIN tags t    ON t.id = a.tag_id
         WHERE {" AND ".join(scope_sql)}
           AND a.bucket >= :start
           AND (CAST(:end AS timestamptz) IS NULL OR a.bucket < CAST(:end AS timestamptz))
         ORDER BY d.id, t.code, a.bucket
    """), params)).all()

    width = next(spec.resolution for spec in TIERS if spec.tier == tier)
    now = datetime.now(UTC)
    grouped: dict[tuple[int, int, str], tuple[str, float, list[IrradianceBucket]]] = {}
    for row in rows:
        _code, _spacing, buckets = grouped.setdefault(
            (row.plant_id, row.device_id, row.tag_code),
            (row.device_code, float(row.spacing_s or 0), []))
        buckets.append(IrradianceBucket(
            row.bucket,
            float(row.avg_value) if row.avg_value is not None else None,
            # A flagged reading in the bucket makes it not data (Guardrail 23).
            good=(row.worst_quality or QUALITY_GOOD) == QUALITY_GOOD,
        ))

    horizontal: dict[int, list[LiveIrradiance]] = {}
    tilted: dict[int, list[LiveIrradiance]] = {}
    for (plant_id, device_id, code), (device_code, spacing_s, buckets) in grouped.items():
        # Each reading held to the next across the station's own spacing
        # (`irradiation.live_hold`), as the operating status holds a Device's.
        hold = live_hold([bucket.start for bucket in buckets], width, spacing_s)
        side = tilted if code == tilted_code else horizontal
        side.setdefault(plant_id, []).append(LiveIrradiance(
            device_id=device_id, device_code=device_code,
            integral=integrate_irradiance(buckets, width, now, hold)))
    result: dict[int, list[LiveIrradiance]] = {}
    for plant_id in {*horizontal, *tilted}:
        chosen = live_for_pr(horizontal.get(plant_id, []), tilted.get(plant_id, []))
        if chosen:
            result[plant_id] = chosen
    return result

def split_by_pair(
    series: Sequence[DeviceSeries], pair: tuple[str, str],
) -> tuple[list[DeviceSeries], list[DeviceSeries]]:
    """(the series for `pair`, everything else)."""
    matching = [s for s in series if (s.device_type_code, s.tag_code) == pair]
    rest = [s for s in series if (s.device_type_code, s.tag_code) != pair]
    return matching, rest


def energy_source_payload(energy: PlantEnergy) -> dict[str, Any]:
    """Which meter answered, and why the ones before it did not.

    Travels with the figure for the reason a dashboard slot's provenance does:
    energy off the settlement meter and energy summed from twelve Inverters are
    different claims, and which one this is must be answerable from the
    response alone.
    """
    return {
        "device_type_code": energy.device_type_code,
        "tag_code": energy.tag_code,
        "device_count": len(energy.devices),
        "devices": [device.series.device_code for device in energy.devices],
        # False when no capacity was recorded: impossible jumps could not be
        # caught, and a figure that skipped a check should say so.
        "jump_check": energy.jump_check,
        "passed_over": [
            {"device_type_code": p.device_type_code, "reason": p.reason}
            for p in energy.passed_over
        ],
        "undefined_reason": energy.undefined_reason,
    }


def counter_anomalies_payload(energy: PlantEnergy) -> list[dict[str, Any]]:
    """Every step refused as generation, for the response and the Report.

    ⚠ Read beside the figure: each one is energy the total does not contain,
    because a counter that went backwards or jumped cannot say how much was
    really produced across the gap.
    """
    return [
        {
            "device_code": series.device_code,
            "tag_code": series.tag_code,
            "kind": anomaly.kind,
            "previous_at": anomaly.previous_at.isoformat(),
            "at": anomaly.at.isoformat(),
            "from_value": anomaly.from_value,
            "to_value": anomaly.to_value,
            "limit": anomaly.limit,
        }
        for series, anomaly in energy.anomalies
    ]
