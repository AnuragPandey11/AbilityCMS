"""⚠ EVERY assumed value in the system. Nothing else belongs in this module.

BACKEND_SPEC §0.3 — the most important rule in the specification:

    Several inputs are not yet known: units per Tag, the client's PR/CUF/
    Availability formulas, alarm thresholds, and polling intervals. This
    specification supplies placeholder values so that work can proceed.
    Every one of them is wrong until the client confirms it.

Replacing an assumption must therefore be a single-file edit, never a search
across the project. No assumed constant, threshold, unit, or formula
coefficient may appear anywhere else in the codebase.

Each block names the OPEN item from MASTER §8.1 that closes it. When an answer
arrives, edit here, re-seed, and recompute — nothing else.

Observations from the client's test broker that bear on these values are
recorded in `docs/BROKER_OBSERVATIONS.md`. An observation constrains an
assumption; it never closes one (MASTER §5.4 — observation reveals the *shape*
of data, never its *meaning*).

⚠ **Units are no longer assumed; scaling still is.** The client supplied a signal
schedule on 10 Sep 2026 (`docs/TAG_CATALOGUE.md`) giving units for 7 of the 17
Device Types. Those units are marked SUPPLIED below. What the schedule does *not*
give is a scaling factor or a valid range for anything — its Range column is
blank throughout — so `scale` and the bounds here remain placeholders, and they
are the dangerous half: a unit says what 11.37 means, a scale says whether the
register holds 11.37 or 11370.
"""

from __future__ import annotations

from typing import Final, Literal, NamedTuple

# ════════════════════════════════════════════════════════════════════════════
# Quality codes — BACKEND_SPEC §6.4. Not assumed; the classification
# *thresholds* below are.
# ════════════════════════════════════════════════════════════════════════════

QUALITY_GOOD: Final = 0
QUALITY_OUT_OF_RANGE: Final = 1
QUALITY_STALE: Final = 2
QUALITY_UNPARSEABLE: Final = 3

RollupMethod = Literal["avg", "last", "max"]
TagCategory = Literal["performance", "electrical", "diagnostic", "environmental", "status"]


class TagSpec(NamedTuple):
    """One row of the Tag registry's assumed defaults.

    `scale` is the factor applied to a raw published value. It is an assumption
    of last resort: the authoritative scale is per-Device, in
    `device_tag_bindings` (MASTER §3.5 — field wiring never matches the
    datasheet). This value seeds a binding when nothing better is known.
    """

    unit: str
    scale: float
    valid_min: float
    valid_max: float
    rollup_method: RollupMethod
    category: TagCategory
    cumulative: bool = False  # counter, not instantaneous → rollover applies


# ════════════════════════════════════════════════════════════════════════════
# §12.1 Units and scaling — ⚠ ASSUMED. Closes on OPEN-15.
#
# The client has undertaken to supply the real table. Not inferable: `10.92` is
# equally plausible as volts or kilovolts, and a factor-of-1000 error looks
# entirely plausible in every chart and report it touches.
# ════════════════════════════════════════════════════════════════════════════

TAG_SPECS: Final[dict[str, TagSpec]] = {
    # ── AC power ────────────────────────────────────────────────────────────
    # ⚠ valid_min is negative, not 0. A meter reads negative active power when
    # the Plant imports — at night, or when auxiliaries draw from the grid — and
    # the first live ingest run flagged a perfectly normal -6.42 kW as
    # out-of-range against an assumed floor of 0. An Inverter cannot go negative,
    # but that is a per-Device binding narrowing, not a property of the metric.
    "AC_ACTIVE_POWER":     TagSpec("kW",    0.1,  -5000.0,  5000.0, "avg", "performance"),
    # Apparent power is an unsigned magnitude, so 0 is a real floor here.
    "AC_APPARENT_POWER":   TagSpec("kVA",   0.1,      0.0,  5000.0, "avg", "electrical"),
    "AC_REACTIVE_POWER":   TagSpec("kVAr",  0.1,  -5000.0,  5000.0, "avg", "electrical"),
    "POWER_FACTOR":        TagSpec("ratio", 0.001,   -1.0,     1.0, "avg", "electrical"),
    "FREQUENCY":           TagSpec("Hz",    0.01,    45.0,    55.0, "avg", "electrical"),
    # ── LV voltages ─────────────────────────────────────────────────────────
    # Retained for any Device that genuinely reports at LV. The client's MFM does
    # not: its voltages are kV (SUPPLIED), so the HV family below is the default.
    #
    # ⚠ valid_max raised 500 → 1500 on 17 Sep 2026. The 500 V ceiling was ours,
    # not the client's, and it assumed a 415 V LT system. Their Inverters publish
    # ~800 V line-to-line (observed `VRY` 799.9, `VYB` 795.5, `VBR` 794.8), which
    # is ordinary for a utility-scale machine and was being flagged out-of-range
    # on every reading. 1500 V covers the 690 / 800 / 1000 V LT families without
    # reaching the 11 kV a feeder would show, so a genuine kV/V confusion still
    # trips the check rather than passing silently.
    "AC_VOLTAGE_RY":       TagSpec("V",     0.1,      0.0,  1500.0, "avg", "electrical"),
    "AC_VOLTAGE_YB":       TagSpec("V",     0.1,      0.0,  1500.0, "avg", "electrical"),
    "AC_VOLTAGE_BR":       TagSpec("V",     0.1,      0.0,  1500.0, "avg", "electrical"),
    "AC_VOLTAGE_AVG":      TagSpec("V",     0.1,      0.0,  1500.0, "avg", "electrical"),
    # ── HV voltages — unit SUPPLIED (kV), scale still assumed ───────────────
    # The client's schedule gives MFM RY/YB/BR/AVG VOLTAGE in kV, and the broker
    # publishes 11.37 on an 11 kV feeder. This is the default voltage family.
    "HV_VOLTAGE_RY":       TagSpec("kV",    0.01,     0.0,   800.0, "avg", "electrical"),
    "HV_VOLTAGE_YB":       TagSpec("kV",    0.01,     0.0,   800.0, "avg", "electrical"),
    "HV_VOLTAGE_BR":       TagSpec("kV",    0.01,     0.0,   800.0, "avg", "electrical"),
    "HV_VOLTAGE_AVG":      TagSpec("kV",    0.01,     0.0,   800.0, "avg", "electrical"),
    # ── Currents ────────────────────────────────────────────────────────────
    "AC_CURRENT_R":        TagSpec("A",     0.01,     0.0,  4000.0, "avg", "electrical"),
    "AC_CURRENT_Y":        TagSpec("A",     0.01,     0.0,  4000.0, "avg", "electrical"),
    "AC_CURRENT_B":        TagSpec("A",     0.01,     0.0,  4000.0, "avg", "electrical"),
    # ── DC side ─────────────────────────────────────────────────────────────
    "DC_VOLTAGE":          TagSpec("V",     0.1,      0.0,  1500.0, "avg", "electrical"),
    "DC_CURRENT":          TagSpec("A",     0.01,     0.0,   500.0, "avg", "electrical"),
    # ── Energy counters ─────────────────────────────────────────────────────
    # `last`, never `avg`: averaging a cumulative counter is meaningless.
    "ENERGY_TODAY":        TagSpec("kWh",   0.1,      0.0, 1e5,  "last", "performance", True),
    "ENERGY_TOTAL":        TagSpec("kWh",   1.0,      0.0, 1e9,  "last", "performance", True),
    "ENERGY_EXPORT_TODAY": TagSpec("kWh",   0.1,      0.0, 1e5,  "last", "performance", True),
    "ENERGY_IMPORT_TODAY": TagSpec("kWh",   0.1,      0.0, 1e5,  "last", "performance", True),
    "ENERGY_EXPORT_TOTAL": TagSpec("kWh",   1.0,      0.0, 1e9,  "last", "performance", True),
    "ENERGY_IMPORT_TOTAL": TagSpec("kWh",   1.0,      0.0, 1e9,  "last", "performance", True),
    # ── Temperatures ────────────────────────────────────────────────────────
    "DEVICE_TEMPERATURE":  TagSpec("degC",  0.1,    -20.0,   120.0, "max", "diagnostic"),
    "MODULE_TEMPERATURE":  TagSpec("degC",  0.1,    -40.0,   100.0, "avg", "environmental"),
    "AMBIENT_TEMPERATURE": TagSpec("degC",  0.1,    -40.0,    60.0, "avg", "environmental"),
    # ── Irradiance and weather ──────────────────────────────────────────────
    "GHI":                 TagSpec("W/m2",  1.0,      0.0,  1500.0, "avg", "environmental"),
    "POA_IRRADIANCE":      TagSpec("W/m2",  1.0,      0.0,  1500.0, "avg", "environmental"),
    "WIND_SPEED":          TagSpec("m/s",   0.1,      0.0,    60.0, "avg", "environmental"),
    "WIND_DIRECTION":      TagSpec("deg",   1.0,      0.0,   360.0, "avg", "environmental"),
    "HUMIDITY":            TagSpec("%",     0.1,      0.0,   100.0, "avg", "environmental"),
    # ── Per-phase power factor — SUPPLIED by the client's MFM schedule ──────
    "POWER_FACTOR_R":      TagSpec("ratio", 0.001,   -1.0,     1.0, "avg", "electrical"),
    "POWER_FACTOR_Y":      TagSpec("ratio", 0.001,   -1.0,     1.0, "avg", "electrical"),
    "POWER_FACTOR_B":      TagSpec("ratio", 0.001,   -1.0,     1.0, "avg", "electrical"),

    # ── Inverter — units SUPPLIED (TAG_CATALOGUE §2.4) ──────────────────────
    "DC_POWER":            TagSpec("kW",    0.1,      0.0,  5000.0, "avg", "performance"),
    "INVERTER_EFFICIENCY": TagSpec("%",     0.1,      0.0,   100.0, "avg", "performance"),
    "ENERGY_MONTHLY":      TagSpec("kWh",   0.1,      0.0, 1e7,  "last", "performance", True),
    # ⚠ MWh, not kWh — the client's own schedule changes unit for this one Tag
    # while DAILY and MONTHLY stay kWh. A 1000x trap inside one Device (T-5).
    "ENERGY_CUMULATIVE_MWH": TagSpec("MWh", 1.0,      0.0, 1e7,  "last", "performance", True),
    "SPECIFIC_YIELD":      TagSpec("kWh/kWp", 0.01,   0.0,    20.0, "avg", "performance"),
    # ⚠ Client gives kWh; a peak is a power and should be kW (T-7). Unit is
    # transcribed as supplied so the discrepancy stays visible.
    "TODAY_PEAK":          TagSpec("kWh",   0.1,      0.0,  5000.0, "max", "performance"),
    "PV_VOLTAGE":          TagSpec("kV",    0.01,     0.0,     2.0, "avg", "electrical"),
    "PV_CURRENT":          TagSpec("A",     0.01,     0.0,  1000.0, "avg", "electrical"),
    # A code, not a measurement, so its range says only what a register can
    # hold: 0..65535, one 16-bit word. It was an assumed 0..1000, and the
    # client's Inverters send 512, 1024 and 40960 (0xA000), so most of their
    # status readings were stored flagged (8 Oct 2026; migration 0034 widens
    # the per-Device copies already bound).
    "DEVICE_STATUS":       TagSpec("code",  1.0,      0.0, 65535.0, "last", "status"),

    # ── Weather, extended — units SUPPLIED (TAG_CATALOGUE §2.2) ─────────────
    # The client distinguishes instantaneous irradiance (W/m2) from cumulative
    # insolation (kWh/m2). Conflating them is a 1000x error, and it is what the
    # broker's ambiguous `AverageGHI` turns on.
    # ⚠ WMS ranges are the one place the client has stated valid_min/max: the
    # second revision of their signal sheet fills the Range column for the WMS
    # rows only (TAG_CATALOGUE §2.2). Those bounds are transcribed, not assumed —
    # every other range in this table is still ours.
    "GTI":                 TagSpec("W/m2",  1.0,      0.0,  1500.0, "avg", "environmental"),
    "GHI_CUMULATIVE":      TagSpec("kWh/m2", 0.01,    0.0,    15.0, "last", "environmental", True),
    "GTI_CUMULATIVE":      TagSpec("kWh/m2", 0.01,    0.0,    15.0, "last", "environmental", True),
    "GHI_CUMULATIVE_YESTERDAY": TagSpec("kWh/m2", 0.01, 0.0,  15.0, "last", "environmental"),
    "GTI_CUMULATIVE_YESTERDAY": TagSpec("kWh/m2", 0.01, 0.0,  15.0, "last", "environmental"),
    "DIFFUSE_RADIATION":   TagSpec("W/m2",  1.0,      0.0,  1500.0, "avg", "environmental"),
    "DIFFUSE_RADIATION_AVG": TagSpec("W/m2", 1.0,     0.0,  1500.0, "avg", "environmental"),
    "DIRECT_RADIATION":    TagSpec("W/m2",  1.0,      0.0,  1500.0, "avg", "environmental"),
    "DIRECT_RADIATION_AVG": TagSpec("W/m2", 1.0,      0.0,  1500.0, "avg", "environmental"),
    "RAIN_GAUGE":          TagSpec("mm/h",  0.1,      0.0,   200.0, "avg", "environmental"),
    "CLOUD_COVER":         TagSpec("%",     0.1,      0.0,   100.0, "avg", "environmental"),

    # ── PPC — the curtailment inputs (tender §18) ───────────────────────────
    # Inverter AVG CURRENT — the client's second sheet revision gives A, not the
    # kV the first one did (TAG_CATALOGUE §4.1 resolved).
    "AC_CURRENT_AVG":      TagSpec("A",     0.01,     0.0,  4000.0, "avg", "electrical"),

    # ── PPC setpoints (TAG_CATALOGUE §2.7). Commanded values, not measurements:
    # `last`, category status, so a setpoint change is never throttled away.
    "ACTIVE_POWER_SETPOINT":   TagSpec("kW",   0.1, 0.0, 5000.0, "last", "status"),
    "REACTIVE_POWER_SETPOINT": TagSpec("kVAr", 0.1, -5000.0, 5000.0, "last", "status"),
    "VOLTAGE_SETPOINT":        TagSpec("kV",   0.01, 0.0, 800.0, "last", "status"),
    "POWER_FACTOR_SETPOINT":   TagSpec("ratio", 0.001, -1.0, 1.0, "last", "status"),
    # ⚠ valid_min 0.0, not 45.0 — unlike the FREQUENCY measurement above. A
    # setpoint of 0 is the client's "not commanded" sentinel, published on every
    # message while FCE (frequency control enable) is off, and observed as such
    # 17 Sep 2026 alongside VS, PFS and RPS all reading 0. A 45 Hz floor would
    # flag a normal, correct reading as out-of-range on every single message,
    # which trains everyone to ignore the flag.
    "FREQUENCY_SETPOINT":      TagSpec("Hz",   0.01,  0.0, 55.0, "last", "status"),

    # ── Transformer analogue temperatures (TAG_CATALOGUE §2.5, second revision).
    # OTI = oil temperature indicator, WTI = winding temperature indicator. The
    # first sheet showed the Transformer as entirely DI; these three rows on the
    # second reopen a threshold rule on the Transformer (OPEN-18).
    "OTI_TEMPERATURE":     TagSpec("degC",  0.1,    -20.0,   150.0, "max", "diagnostic"),
    "WTI_1_TEMPERATURE":   TagSpec("degC",  0.1,    -20.0,   150.0, "max", "diagnostic"),
    "WTI_2_TEMPERATURE":   TagSpec("degC",  0.1,    -20.0,   150.0, "max", "diagnostic"),

    # ── UPS (TAG_CATALOGUE §2.11). Auxiliary supply, not generation: diagnostic.
    "UPS_INPUT_VOLTAGE":   TagSpec("V",     0.1,      0.0,   500.0, "avg", "diagnostic"),
    "UPS_INPUT_FREQUENCY": TagSpec("Hz",    0.01,    45.0,    55.0, "avg", "diagnostic"),
    "UPS_OUTPUT_VOLTAGE":  TagSpec("V",     0.1,      0.0,   500.0, "avg", "diagnostic"),
    "UPS_OUTPUT_FREQUENCY": TagSpec("Hz",   0.01,    45.0,    55.0, "avg", "diagnostic"),
    "UPS_OUTPUT_CURRENT":  TagSpec("A",     0.01,     0.0,   500.0, "avg", "diagnostic"),
    "UPS_BATTERY_VOLTAGE": TagSpec("V",     0.1,      0.0,   500.0, "avg", "diagnostic"),
    "UPS_TEMPERATURE":     TagSpec("degC",  0.1,    -20.0,   100.0, "max", "diagnostic"),

    # ── Module Tracker angles (TAG_CATALOGUE §2.13). Signed: a tracker rotates
    # both ways from horizontal.
    "TRACKER_TARGET_ANGLE":    TagSpec("deg", 0.1, -90.0, 90.0, "avg", "diagnostic"),
    "TRACKER_ACTUAL_ANGLE":    TagSpec("deg", 0.1, -90.0, 90.0, "avg", "diagnostic"),
    "TRACKER_ANGLE_DEVIATION": TagSpec("deg", 0.1, -90.0, 90.0, "max", "diagnostic"),

    # ── Communication health, arriving in band (MASTER §9.7) ────────────────
    "LINK_STATUS":         TagSpec("bool",  1.0,      0.0,     1.0, "last", "status"),
    "LINK_FAIL":           TagSpec("bool",  1.0,      0.0,     1.0, "last", "status"),
    # ── Upstream-computed performance (see SOURCE_KEY_ALIASES note) ─────────
    "REPORTED_PERFORMANCE_RATIO": TagSpec("%", 1.0,   0.0,   200.0, "avg", "performance"),
}


def _di(name: str) -> tuple[str, TagSpec]:
    """A Digital Input: a two-state contact, not a measurement.

    Always `last` — averaging a contact is meaningless — and always
    min_interval_s 0 via STATUS_TAGS_ARE_NEVER_THROTTLED below. The client's VCB
    and Transformer report nothing but these.
    """
    return name, TagSpec("bool", 1.0, 0.0, 1.0, "last", "status")


# ════════════════════════════════════════════════════════════════════════════
# Digital Inputs — SUPPLIED 10 Sep 2026 (docs/TAG_CATALOGUE.md §2.1, §2.5, §2.6)
#
# Roughly 30 of the client's ~75 signals are DI contacts. The Tag model absorbs
# them with no schema change — they are rows, which is exactly what I-2 exists
# for — but they behave differently from measurements in two ways that matter:
#
#   * They must never be throttled. A trip contact that opens and re-closes
#     inside a 60 s window is the single most important event a Device will ever
#     report, and a periodic sample would miss it entirely.
#   * They are alarmed on *state*, not on a threshold. There is no analogue value
#     to compare, which is why the `is_true` / `is_false` operators exist.
# ════════════════════════════════════════════════════════════════════════════

DIGITAL_INPUT_TAGS: Final[dict[str, TagSpec]] = dict(
    (
        # VCB — the entire Device is DI (TAG_CATALOGUE §2.1)
        _di("VCB_ON_FEEDBACK"),
        _di("VCB_TRIP_FEEDBACK"),
        _di("VCB_IN_TEST_MODE"),
        _di("VCB_IN_SERVICE"),
        _di("VCB_SPRING_CHARGE"),
        _di("VCB_OC_RELAY"),
        _di("AC_FAIL"),
        _di("DC_FAIL"),
        _di("VCB_TC_HEALTHY"),
        _di("VCB_EMERGENCY_PB"),
        _di("VCB_RELAY_UNHEALTHY"),
        _di("VCB_REMOTE_SELECTION"),
        # Transformer — also entirely DI (TAG_CATALOGUE §2.5). Note there is no
        # analogue temperature anywhere here: the contact fires at the
        # transformer's own protection setting, not at one we invent.
        _di("OIL_TEMP_ALARM"),
        _di("OIL_TEMP_TRIP"),
        _di("WINDING_TEMP_1_ALARM"),
        _di("WINDING_TEMP_1_TRIP"),
        _di("WINDING_TEMP_2_ALARM"),
        _di("WINDING_TEMP_2_TRIP"),
        _di("BUCHHOLZ_RELAY_ALARM"),
        _di("BUCHHOLZ_RELAY_TRIP"),
        _di("MOG_ALARM"),
        # Battery charger (TAG_CATALOGUE §2.6). ⚠ OPEN-19: which Device Type
        # these belong to is unsettled, so they are defined but bound to nothing.
        _di("CHARGER_OVER_CURRENT"),
        _di("CHARGER_FAILURE"),
        _di("CHARGER_DC_OVER_VOLTAGE"),
        _di("CHARGER_DC_UNDER_VOLTAGE"),
        _di("CHARGER_DC_EARTH_FAULT"),
        _di("CHARGER_RECT_FUSE_FAILURE"),
        _di("BATTERY_OVER_TEMP"),
        _di("CHARGER_SOURCE1_MCB_TRIP"),
        _di("CHARGER_SOURCE2_MCB_TRIP"),
        # PPC control-enable flags — with the setpoints, these are what make
        # Curtailment separable from a fault (tender §18).
        _di("ACTIVE_POWER_CONTROL_ENABLE"),
        _di("REACTIVE_POWER_CONTROL_ENABLE"),
        _di("VOLTAGE_CONTROL_ENABLE"),
        _di("POWER_FACTOR_CONTROL_ENABLE"),
        _di("FREQUENCY_CONTROL_ENABLE"),
        # Isolator (TAG_CATALOGUE §2.9) — one contact.
        _di("ISOLATOR_FEEDBACK"),
        # Fire system (TAG_CATALOGUE §2.10). FAULT has no type on the sheet;
        # treated as DI because a fire panel's fault output is a contact.
        _di("FIRE_SYSTEM_STATUS"),
        _di("FIRE_SYSTEM_FAULT"),
        # Module tracker operating modes (TAG_CATALOGUE §2.13).
        _di("TRACKER_CLEANING_MODE"),
        _di("TRACKER_TRACKING_MODE"),
        _di("TRACKER_ZERO_ANGLE_MODE"),
        _di("TRACKER_BACK_TRACKING_MODE"),
        # SLDC telemetry (TAG_CATALOGUE §2.8 — list incomplete, OPEN-17)
        _di("SLDC_TELEMETRY_HEALTHY"),
    )
)

TAG_SPECS.update(DIGITAL_INPUT_TAGS)

# Guardrail 11: a status Tag is never throttled.
STATUS_TAGS_ARE_NEVER_THROTTLED: Final = True


# ════════════════════════════════════════════════════════════════════════════
# Per-string PV inputs — SUPPLIED (docs/TAG_CATALOGUE.md §2.4a, third revision).
#
# The client's Inverter schedule lists PV1..PV28 VOLTAGE / CURRENT / ACTIVE
# POWER. How many of them a given Inverter actually has is a property of the
# *unit*, not of the Model — a 12-string and a 24-string machine are the same
# datasheet — so `devices.string_count` decides how many are bound, and the Tag
# registry simply holds all 28. Rows, not columns: this is I-2 doing its job.
#
# ⚠ The sheet's per-string voltage is V while the aggregate PV VOLTAGE is kV
# (§4.3 already questions the latter). Transcribed as given; T-6 stands.
# ⚠ The sheet lists `PV221` between PV20 and PV22, which is a typo for PV21.
# Read as PV21 — the sequence is otherwise unbroken 1..28 — and recorded as T-15.
# ════════════════════════════════════════════════════════════════════════════

MAX_PV_STRINGS: Final = 28

PV_STRING_TAGS: Final[dict[str, TagSpec]] = {}
for _n in range(1, MAX_PV_STRINGS + 1):
    PV_STRING_TAGS[f"PV{_n}_VOLTAGE"] = TagSpec("V", 0.1, 0.0, 1500.0, "avg", "electrical")
    PV_STRING_TAGS[f"PV{_n}_CURRENT"] = TagSpec("A", 0.01, 0.0, 100.0, "avg", "electrical")
    PV_STRING_TAGS[f"PV{_n}_ACTIVE_POWER"] = TagSpec(
        "kW", 0.1, 0.0, 500.0, "avg", "performance"
    )

TAG_SPECS.update(PV_STRING_TAGS)


# ════════════════════════════════════════════════════════════════════════════
# Plant-level KPI Tags — SUPPLIED (the sheet's `DASHBOARD` block).
#
# The client's Device List contains a row named DASHBOARD carrying PR, CUF, peak
# power, plant start/stop time and the functional-Inverter count. It is a Device
# in their sense: a panel that publishes Plant-level figures. Our Device Type
# code for it is `PLANT_KPI`, because `dashboard` already names a UI concept in
# this system (MASTER §1) and one word must not mean two things.
#
# These are the Tags a Plant reports about *itself*. Most are derived (below);
# the YESTERDAY family is not computed at all but copied at the day boundary,
# which is the client's own instruction: "AT 11:55 PM ... DATA WILL BE MOVE TO
# THIS PARAMETER".
# ════════════════════════════════════════════════════════════════════════════

PLANT_KPI_TAGS: Final[dict[str, TagSpec]] = {
    # PR and CUF as percentages, not fractions — the client's formula ends
    # `* 100.0` and their own broker publishes 87.1, not 0.871.
    "PERFORMANCE_RATIO":           TagSpec("%", 1.0, 0.0, 200.0, "avg", "performance"),
    "PERFORMANCE_RATIO_YESTERDAY": TagSpec("%", 1.0, 0.0, 200.0, "last", "performance"),
    "CUF":                         TagSpec("%", 1.0, 0.0, 100.0, "avg", "performance"),
    "CUF_YESTERDAY":               TagSpec("%", 1.0, 0.0, 100.0, "last", "performance"),
    "TODAY_PEAK_POWER":            TagSpec("kW", 1.0, 0.0, 1e6, "max", "performance"),
    "PEAK_POWER_YESTERDAY":        TagSpec("kW", 1.0, 0.0, 1e6, "last", "performance"),
    # ⚠ A time-of-day stored as hours since local midnight (0 to 24), not a
    # timestamp: `readings.value` is a float column and every other Tag in the
    # system is a measurement. 13.75 is 13:45. The Plant's timezone converts it
    # back for display — which is why `plants.timezone` is NOT NULL.
    "TODAY_PEAK_POWER_TIME":       TagSpec("hour", 1.0, 0.0, 24.0, "last", "performance"),
    "PEAK_POWER_TIME_YESTERDAY":   TagSpec("hour", 1.0, 0.0, 24.0, "last", "performance"),
    "PLANT_START_TIME":            TagSpec("hour", 1.0, 0.0, 24.0, "last", "performance"),
    "PLANT_STOP_TIME":             TagSpec("hour", 1.0, 0.0, 24.0, "last", "performance"),
    "INVERTERS_FUNCTIONAL":        TagSpec("count", 1.0, 0.0, 10000.0, "last", "diagnostic"),
    # The aggregate the Plant exports, summed across its meters — the input to
    # PR and CUF, and the figure a Portfolio tile shows.
    "PLANT_ACTIVE_POWER":          TagSpec("kW", 1.0, -1e6, 1e6, "avg", "performance"),
    "PLANT_ENERGY_TODAY":          TagSpec("kWh", 1.0, 0.0, 1e7, "last", "performance", True),
}

TAG_SPECS.update(PLANT_KPI_TAGS)


# ── Annunciator — SUPPLIED as SIGNAL1..SIGNAL20, all Bit, all unnamed.
#
# The client's sheet gives twenty numbered contacts with no meanings. That is
# genuinely what an annunciator is: a panel of lamps whose legends are written at
# the plant, not at the factory. They are seeded as generic DI Tags and the
# *binding* is where a Plant says what its SIGNAL7 actually means — which is
# per-Device, exactly where Plant-specific naming belongs (never a code path).
ANNUNCIATOR_SIGNAL_COUNT: Final = 20
ANNUNCIATOR_TAGS: Final[dict[str, TagSpec]] = {
    f"ANNUNCIATOR_SIGNAL_{_n}": TagSpec("bool", 1.0, 0.0, 1.0, "last", "status")
    for _n in range(1, ANNUNCIATOR_SIGNAL_COUNT + 1)
}

TAG_SPECS.update(ANNUNCIATOR_TAGS)

# The sheet's "TOTAL CURRENT" row — derived, see DERIVED_TAGS below.
TAG_SPECS["AC_CURRENT_TOTAL"] = TagSpec("A", 0.01, 0.0, 12000.0, "avg", "electrical")


# ════════════════════════════════════════════════════════════════════════════
# Derived Tags — the sheet's "Need to Calculate" rows. **SUPPLIED formulas.**
#
# These are the client's own arithmetic, transcribed verbatim from the FORMULA
# column, and they are the first thing in this module that is not an assumption:
# where a formula below is the client's, it is marked SUPPLIED and closing
# OPEN-16 for that metric. Where one is ours, it says ⚠ ASSUMED and why.
#
# The expression is stored on the Tag row and evaluated by `domain/derived.py`,
# so adding a calculated metric is an INSERT like any other Tag. Nothing here is
# a code path: names are Tag codes and Plant/Device constants, never Plant names.
#
# A published value always wins over a computed one (`evaluate_all`), so a meter
# that genuinely transmits AVG VOLTAGE keeps its own figure.
# ════════════════════════════════════════════════════════════════════════════

# Constants a formula may reference, supplied per Device or Plant by the caller:
#   INV_CAPACITY  device rated_capacity_kw   (the client writes it this way)
#   DC_CAPACITY   plant  dc_capacity_kwp
#   AC_CAPACITY   plant  ac_capacity_kw
FORMULA_CONSTANTS: Final[tuple[str, ...]] = ("INV_CAPACITY", "DC_CAPACITY", "AC_CAPACITY")

DERIVED_TAG_FORMULAS: Final[dict[str, tuple[str, str]]] = {
    # ── SUPPLIED: (VOLTAGE RY + VOLTAGE YB + VOLTAGE BR)/3
    "HV_VOLTAGE_AVG": (
        "(HV_VOLTAGE_RY + HV_VOLTAGE_YB + HV_VOLTAGE_BR) / 3", "device",
    ),
    # ── ⚠ PROPOSED (19 Oct 2026): the same average on the LT side, in V. The
    # client supplied it for the kV Tags only, and a meter on an LT line — the
    # SPINNING_AND_GENERAL_MILLS solar MFM at ~427 V — reports its three line
    # voltages as AC_VOLTAGE_* (`docs/binding_corrections/`), so it had no
    # Grid Voltage. Theirs, applied to the other three Tags.
    "AC_VOLTAGE_AVG": (
        "(AC_VOLTAGE_RY + AC_VOLTAGE_YB + AC_VOLTAGE_BR) / 3", "device",
    ),
    # ── SUPPLIED: ( R PHASE CURRENT + Y PHASE CURRENT + B PHASE CURRENT )
    "AC_CURRENT_TOTAL": (
        "AC_CURRENT_R + AC_CURRENT_Y + AC_CURRENT_B", "device",
    ),
    # ── SUPPLIED: ACTIVE_POWER / (EFFICIENCY/100)
    # Undefined while EFFICIENCY is 0, which is every Inverter at night. That is
    # correct: DC power is not zero then, it is unknown.
    "DC_POWER": (
        "AC_ACTIVE_POWER / (INVERTER_EFFICIENCY / 100)", "device",
    ),
    # ── SUPPLIED: (DAILY_ENERGY / INV_CAPACITY)
    "SPECIFIC_YIELD": (
        "ENERGY_TODAY / INV_CAPACITY", "device",
    ),
    # ── SUPPLIED: (TODAY_ENERGY/(CUMMULATIVE GHI*DC CAPACITY)) * 100.0
    #
    # ⚠ This is **not** the IEC 61724 PR in `formulas.py`. Theirs is a
    # percentage where ours is a fraction, and ours divides by whichever sensor
    # `PLANT_IRRADIATION_SOURCE` names — GHI (horizontal) today, as theirs does,
    # though IEC 61724 means plane-of-array (GTI), which on a tilted array reads
    # higher and so gives a lower PR (86.7% against 100.0% on KULAR_GREEN,
    # 14 Oct 2026). Both are kept: this one is what the client's reports must
    # agree with, and `formulas.performance_ratio` stays as the reference
    # definition so the two can be compared rather than conflated (the same
    # reason REPORTED_PERFORMANCE_RATIO exists). PR_VARIANT records which
    # produced a row.
    "PERFORMANCE_RATIO": (
        "(PLANT_ENERGY_TODAY / (AVG.GHI_CUMULATIVE * DC_CAPACITY)) * 100.0", "plant",
    ),
    # ── ⚠ ASSUMED. The sheet marks CUF "Need to Calculate" but leaves the
    # FORMULA column blank for it, so this is the conventional definition —
    # energy over nameplate AC capacity times the hours in the period — and it is
    # the one figure in this block the client has not actually specified (T-16).
    "CUF": (
        "(PLANT_ENERGY_TODAY / (AC_CAPACITY * 24)) * 100.0", "plant",
    ),
    "INVERTERS_FUNCTIONAL": ("COUNT.INVERTERS_ONLINE", "plant"),
}

# ── Inputs the Plant KPI service assembles rather than reads from one Tag.
#
# `PLANT_ENERGY_TODAY` and `PLANT_ACTIVE_POWER` are not formulas because a
# formula cannot express a *precedence*, and these need one: a Plant's energy for
# the day is what its settlement meter recorded, and only if it has no meter is
# summing the Inverters the right answer. Encoding "prefer the ABT Meter, then an
# MFM, then the Inverters" as arithmetic would be a lie about what the number is,
# so the service does it explicitly and names which source it used.
#
# ⚠ I-11 still governs the *Financial* Report: it reads the ABT Meter directly
# and refuses to fall back at all. This precedence is for the operational KPI
# panel, which must show something when the settlement meter is silent.
PLANT_ENERGY_SOURCE_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "ENERGY_EXPORT_TODAY"),
    ("MFM", "ENERGY_EXPORT_TODAY"),
    ("INVERTER", "ENERGY_TODAY"),
)
PLANT_POWER_SOURCE_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "AC_ACTIVE_POWER"),
    ("MFM", "AC_ACTIVE_POWER"),
    ("INVERTER", "AC_ACTIVE_POWER"),
)

# ── Energy over a period, from lifetime counters — ⚠ PROPOSED (OPEN-14).
#
# The same Device-Type order as `PLANT_ENERGY_SOURCE_PRECEDENCE` above, read from
# each Type's *lifetime* register instead of its daily one, because a period
# longer than a day (a month, a Report) cannot be answered from a register that
# resets at midnight. The order must match — a KPI screen and a Report must not
# prefer different meters — and `test_assumptions_integrity` asserts it.
#
# ⚠ Which meter is commercially binding is the client's to say (OPEN-14). The
# ABT Meter first is the engineering default, not their answer. Financial
# Reports are not governed by this list at all: I-11 restricts them to the ABT
# Meter with no fallback.
PLANT_ENERGY_COUNTER_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "ENERGY_EXPORT_TOTAL"),
    ("MFM", "ENERGY_EXPORT_TOTAL"),
    ("INVERTER", "ENERGY_TOTAL"),
)

# ── Energy imported from the grid, from lifetime counters — ⚠ PROPOSED (OPEN-14).
#
# The meters in the same order as export. No Inverter fallback: an Inverter
# measures what it generates, not what the Plant draws from the grid, so a
# Plant without a meter has no import figure rather than a zero.
PLANT_IMPORT_COUNTER_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "ENERGY_IMPORT_TOTAL"),
    ("MFM", "ENERGY_IMPORT_TOTAL"),
)

# ── Revenue — ⚠ PROPOSED (the user's choices of 1 Nov 2026; OPEN-14, I-11).
#
# Revenue is exported energy times the Plant's tariff (`plants.energy_tariff_inr_per_kwh`).
# Export is read from the ABT Meter, the sealed settlement instrument, and —
# the user's decision — from the MFM where a Plant has no ABT Meter, with every
# such figure labelled an *estimate*, never settlement. That fallback is why
# this is a screen figure and not a Financial Report: I-11 still governs those,
# with no fallback (`services/reporting.SETTLEMENT_DEVICE_TYPES`). No Inverter
# fallback: generation is not export.
REVENUE_EXPORT_COUNTER_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "ENERGY_EXPORT_TOTAL"),
    ("MFM", "ENERGY_EXPORT_TOTAL"),
)
# The one Type whose export is settlement; anything else answering is an estimate.
REVENUE_SETTLEMENT_TYPE: Final = "ABT_METER"
# "Total Energy Generated" on the Revenue screen is what the Inverters made —
# beside export, so the two can differ by the Plant's own losses and auxiliary
# load. A Plant with no Inverter register falls back to the meters, and says so.
REVENUE_GENERATION_COUNTER_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("INVERTER", "ENERGY_TOTAL"),
    ("ABT_METER", "ENERGY_EXPORT_TOTAL"),
    ("MFM", "ENERGY_EXPORT_TOTAL"),
)
# Yearly revenue is per Indian financial year, April to March — the requirement
# names the financial year. The KPI "year" stays the calendar year
# (`KPI_YEAR_START_MONTH`); the two are different questions.
REVENUE_YEAR_START_MONTH: Final = 4
# The trends: the last 30 Plant days, the last 12 months, and financial years
# back to the Plant's first reading, at most this many.
REVENUE_TREND_DAYS: Final = 30
REVENUE_TREND_MONTHS: Final = 12
REVENUE_TREND_MAX_YEARS: Final = 5

# ── A ratio a Report flags as implausible — ⚠ ASSUMED.
#
# A PR or CUF above this, or below zero, means the numerator and denominator
# covered different spans (a month of energy over a week of irradiation). The
# Report shows it unaltered and flags it (Guardrail 33). Loose on purpose, and
# the same ceiling the screen's `ratioIsImplausible` uses: a PR slightly above 1
# is real in cold, bright conditions, and flagging good data is its own lie.
REPORT_RATIO_CEILING: Final = 1.2

# ── Grid frequency for a Report — ⚠ PROPOSED.
#
# Every one of these measures the same grid, so the order only decides whose
# reading is quoted: the meter at the point of connection first, then the
# Inverters. Their frequencies are averaged together rather than summed.
PLANT_FREQUENCY_SOURCE_PRECEDENCE: Final[tuple[tuple[str, str], ...]] = (
    ("ABT_METER", "FREQUENCY"),
    ("MFM", "FREQUENCY"),
    ("INVERTER", "FREQUENCY"),
)

# ── Counter plausibility — ⚠ ASSUMED.
#
# A step in a lifetime energy counter is refused, and reported, when it goes
# backwards (a rollover, a replaced meter or a reset — indistinguishable without
# the rollover maximum OPEN-14 asks for, MASTER §5.4) or when it is larger than
# the equipment could have produced in the time between the two readings:
# nameplate AC capacity x elapsed hours x this margin. The margin allows for
# modest overloading and for the rounding of a coarse aggregate bucket; it is
# deliberately loose, because refusing real generation is its own kind of lie,
# while the failures it exists to catch are orders of magnitude larger (a
# 240 kWp rooftop "producing" 808,000 kWh in two minutes).
COUNTER_JUMP_CAPACITY_MARGIN: Final = 1.5
# Steps closer together than this are judged as though this far apart, so two
# readings a second apart cannot make a normal increment look impossible.
COUNTER_STEP_MIN_ELAPSED_S: Final = 60.0

# ── Irradiation — ⚠ ASSUMED physical ceiling.
#
# Global horizontal irradiance at the ground does not exceed ~1.2 kW/m² for
# long; cloud-edge enhancement briefly reaches ~1.4 to 1.5. A cumulative
# irradiation register climbing faster than this per hour is a fault, not sun.
MAX_IRRADIATION_KWH_PER_M2_PER_HOUR: Final = 1.5
# The daily cumulative irradiation Tags, which reset at local midnight by
# design — so a backwards step in them is expected, not suspect.
PLANT_IRRADIATION_SOURCE: Final[tuple[str, str]] = ("WMS", "GHI_CUMULATIVE")

# ── A weather station that is not measuring — ⚠ PROPOSED (15 and 19 Oct 2026).
#
# The client has supplied no rule. VARDHMAN_GROUP's two stations send their
# daily total (`AGHI`) and `GTI` as 0 all day while their live `GHI` reads the
# sun (653 and 658 W/m² at 12:05 IST, 19 Oct 2026). So the Plant had no PR at
# all, and the Irradiance tile, which prefers GTI, read 0 at noon; and
# averaging a station like that with a working one halves the Plant's sun and
# doubles its PR, plausibly (`domain/irradiation`).
#
# The live counterpart of `PLANT_IRRADIATION_SOURCE`: the same sensor, as
# W/m² now rather than kWh/m² so far today. Integrated over time it stands in
# for a station whose own daily register is missing or stuck — and it must be
# the *same* sensor, or the PR variant (`PR_VARIANT`) would name the wrong one
# (`test_assumptions_integrity` holds the two together).
PLANT_IRRADIANCE_LIVE_SOURCE: Final[tuple[str, str]] = ("WMS", "GHI")
# Where a Plant has no horizontal sensor at all — ⚠ PROPOSED (15 Dec 2026, the
# user's decision). AURO_TEXTIELS1_100KW and AURO_TEXTIELS2_125KW carry only a
# tilted sensor: `GHI` and `AGHI` read 0 all day while `GTI` peaks at 360 to
# 660 W/m², so neither Plant had a PR. The live GTI, integrated, stands in for
# the whole Plant then, and that PR is a different claim — plane-of-array, which
# reads lower than a GHI one — so it carries `PR_VARIANT_TILTED` and every
# screen says so. Never mixed with GHI: a Plant with any horizontal reading
# keeps it (`domain/irradiation.live_for_pr`).
PLANT_IRRADIANCE_TILTED_SOURCE: Final[tuple[str, str]] = ("WMS", "GTI")
# The live irradiance Tags that should all read sun when any one does. GHI,
# GTI and plane-of-array each include the diffuse sky, so in daylight none is
# near zero. Direct and diffuse are left out: an overcast sky has no direct
# beam, and a clear one very little diffuse — either can read ~0 honestly.
IRRADIANCE_SUN_TAGS: Final[tuple[str, ...]] = ("GHI", "GTI", "POA_IRRADIANCE")
# A sun reading this bright anywhere on the Plant is daylight, against which a
# sensor reading next to nothing is not measuring.
IRRADIANCE_DAYLIGHT_W_PER_M2: Final = 50.0
# "Next to nothing": under this share of the brightest reading of the same
# kind. Two sensors under one sky differ by percent, not by ninety percent; a
# tilted sensor in morning light still reads ~40% of horizontal, from the
# diffuse sky alone.
IRRADIANCE_DEAD_SHARE: Final = 0.1
# Daily totals (kWh/m²) are judged only once the brightest has reached this —
# about an hour of morning sun — so a register one update behind at dawn
# (0.00 beside 0.01) is not called dead.
IRRADIATION_JUDGED_KWH_PER_M2: Final = 0.2
# Working stations whose totals differ by more than this share of their mean
# are flagged, never resolved: a dirty, shaded or misaligned sensor, or one
# that stopped reporting for part of the period. Nobody can say which is right.
IRRADIATION_STATION_SPREAD: Final = 0.10


# ════════════════════════════════════════════════════════════════════════════
# Day-boundary rollover — SUPPLIED.
#
# "AT 11:55 PM PR DATA WILL BE MOVE TO THIS PARAMETER" — the client's own note
# against every YESTERDAY row. It is a copy, not a calculation: the value that
# stood at the boundary is preserved, whatever produced it.
#
# ⚠ 23:55 **Plant-local**, not UTC. A Plant in Asia/Kolkata rolls over at 18:25
# UTC, and running this on the server's day boundary would attribute five and a
# half hours of generation to the wrong day.
# ════════════════════════════════════════════════════════════════════════════

DAY_ROLLOVER_LOCAL_TIME: Final = (23, 55)  # hour, minute — the client's 11:55 PM
DAY_ROLLOVER_PAIRS: Final[tuple[tuple[str, str], ...]] = (
    ("PERFORMANCE_RATIO", "PERFORMANCE_RATIO_YESTERDAY"),
    ("CUF", "CUF_YESTERDAY"),
    ("TODAY_PEAK_POWER", "PEAK_POWER_YESTERDAY"),
    ("TODAY_PEAK_POWER_TIME", "PEAK_POWER_TIME_YESTERDAY"),
    ("GHI_CUMULATIVE", "GHI_CUMULATIVE_YESTERDAY"),
    ("GTI_CUMULATIVE", "GTI_CUMULATIVE_YESTERDAY"),
)

# ── Plant start and stop — DECIDED 24 Sep 2026 by the project.
#
# The Plant starts when its Inverters' summed AC output rises above 0.5 kW and
# stops the moment it falls back to 0; the gap between the two is hysteresis,
# so dawn hovering at 0.3 kW neither starts nor stops it. `domain/operating`
# holds the rule; the card and the Plant KPI Device both use it.
#
# ⚠ This **supersedes the client's sheet**, which says one threshold of 0.1 MW
# for both ("When the active power is greater than 0.1 MW, that time shall be
# considered the Plant Start Time", and less than, the Stop Time — TAG_CATALOGUE
# §2.15.4; the constant was `PLANT_RUNNING_THRESHOLD_KW = 100.0`), and it reads
# the Inverters where the sheet read "the active power". Worth knowing if this
# is ever re-pointed at a meter: a stop at exactly 0 would then rarely fire,
# because a meter at night reads the Plant's own auxiliary import. Both figures
# are in the Tag's own unit, kW — a 1000x trap otherwise, of exactly the kind
# OPEN-15 exists to prevent.
PLANT_OPERATING_SOURCE: Final = ("INVERTER", "AC_ACTIVE_POWER")
PLANT_START_ABOVE_KW: Final = 0.5
PLANT_STOP_AT_OR_BELOW_KW: Final = 0.0
# A summed output within this of the stop threshold is at it: float noise
# standing for zero. UNIT1's Inverter sends `PAC` 2.377443E-41 all night and
# OASIS_2MW's meters 1.5E-17, so an exact `<= 0.0` never fired there — the
# Plant started each morning, never stopped, and "Plant Stop (Yesterday)" read
# "—" with a tooltip saying the Inverters went quiet while generating (7 Nov
# 2026). The threshold itself stays 0 kW, which is what the card prints.
PLANT_STOP_NOISE_KW: Final = 1e-9

# ── Grid status — ⚠ ASSUMED.
#
# "Connected" is read from the breaker's ON FEEDBACK contact: closed means the
# Plant's boundary is closed onto the grid. An interpretation, not a supplied
# definition — the client's sheet names the contact and says nothing about what
# it is evidence of — and it cannot see a grid that is closed onto but dead
# (voltage absent upstream). A Plant with no VCB has no grid status at all,
# never an assumed "connected".
GRID_STATUS_SOURCE: Final = ("VCB", "VCB_ON_FEEDBACK")

# ── Inverter downtime and the energy it cost — ⚠ PROPOSED (9 Oct 2026, the
# user's choices from rendered options; the client has supplied no definition).
#
# An Inverter is **down** in a minute when it is reporting, its AC output is at
# or below `INVERTER_PRODUCING_ABOVE_KW`, and more than half of the *other*
# reporting Inverters at the Plant are above it — it stood still while the
# others ran. Minutes it sent nothing are "no data", never downtime
# (Guardrail 16: absence never proves equipment). A stop shorter than
# `INVERTER_DOWNTIME_MIN_MINUTES` is not counted: Inverters wake a few minutes
# apart at dawn, and without it every late riser accrues a fault a day.
#
# Energy lost is counted **only while stopped** (the user's choice over a
# comparison with neighbours at all hours, or with sunlight): in each down
# minute, what the typical producing neighbour made per kWp of panels, times
# this Inverter's own DC size. Needs every one of those sizes recorded —
# `devices.dc_capacity_kwp`, never estimated from the Plant's total (the
# user's choice). The threshold is the Plant start rule's, in the Tag's own
# unit, kW.
INVERTER_PRODUCING_ABOVE_KW: Final = PLANT_START_ABOVE_KW
INVERTER_DOWNTIME_MIN_MINUTES: Final = 10

# ── Grid, Plant and Inverter availability — ⚠ PROPOSED (1 Nov 2026). The
# definitions are the client's (Grid: voltage and frequency within limits;
# Plant: able to generate; Inverter: healthy and ready); every number below is
# ours, pending OPEN-16. `domain/availability.py` holds the rules.
#
# Each is counted over **daylight** minutes only: the brightest measuring
# station's GHI at or above this, or — where no station is measuring — the sun
# this high above the horizon at the Plant's latitude and longitude. Night has
# nothing to be available for, and counting it would put every Plant near 50%.
AVAILABILITY_DAYLIGHT_W_PER_M2: Final = 50.0
AVAILABILITY_DAYLIGHT_SUN_ELEVATION_DEG: Final = 10.0
# Grid frequency within this band counts as within limits. The generating
# band of India's Grid Code; ⚠ the client's own limits are wanted. There is no
# voltage band yet: no Plant records its nominal voltage, so voltage is judged
# only as present or absent.
AVAILABILITY_GRID_FREQUENCY_HZ: Final = (47.5, 52.5)
# A grid reading within this share of its Tag's range of zero is "absent" —
# 0 Hz, 0 kV, and float noise for zero (OASIS_2MW's meters send 1.5E-17). The
# same share Data Issues reads as equipment saying "nothing".
AVAILABILITY_ZERO_FRACTION: Final = 0.01
# The PPC holding output at or below this with active power control enabled
# is curtailment: those minutes are neither available nor down. A setpoint of
# 0 with control disabled is "not commanded" and is ignored.
AVAILABILITY_CURTAILED_AT_OR_BELOW_KW: Final = 0.5
# How many completed days a request works out at most; the rest are worked out
# on the next requests (each day once, then kept), and the response says how
# many are still to come. A month is one pass.
AVAILABILITY_DAYS_PER_PASS: Final = 31



# ════════════════════════════════════════════════════════════════════════════
# Source-key aliases — ⚠ ASSUMED. Constrained by observation, closes on OPEN-15.
#
# Published payload keys are not canonical Tag codes. This maps the key names
# seen in the field to the registry above, and seeds per-Device bindings during
# onboarding. It is a *default*: the authoritative mapping for any specific
# Device is its row in `device_tag_bindings`, because two Devices of the same
# Model on different firmware legitimately use different keys for the same Tag
# (MASTER §5.2).
#
# Deliberately keyed by payload key only — never by Client, Plant or Device
# name, which would violate I-1.
# ════════════════════════════════════════════════════════════════════════════

SOURCE_KEY_ALIASES: Final[dict[str, str]] = {
    # ── Short-code family, observed on the client's test broker 16 Sep 2026 ───
    #
    # ⚠ `KULAR_GREEN/DATA` changed its payload keys between 10 and 16 September:
    # the long names below (`VoltageRY`, `CurrentR`, `AvgPowerFactor`) were
    # replaced by these short ones, and the feeder meter decoded nothing at all
    # in the interval (BROKER_OBSERVATIONS.md §7). Both families are kept — a
    # publisher that reverts, or another Plant that never changed, still decodes.
    #
    # These are aliases, which is to say defaults for seeding a binding. Which
    # key a specific Device really uses is its binding, and that remains the
    # authority (MASTER §5.2).
    "VRY": "HV_VOLTAGE_RY",
    "VYB": "HV_VOLTAGE_YB",
    "VBR": "HV_VOLTAGE_BR",
    "IR": "AC_CURRENT_R",
    "IY": "AC_CURRENT_Y",
    "IB": "AC_CURRENT_B",
    "PF": "POWER_FACTOR",
    "Hz": "FREQUENCY",
    # The weather topic shortened its keys the same week the meter did. Six are
    # renames of what WMS-01 already understood; the other seven (GHI, GTI, the
    # four radiation figures, CLOUD_COVER) are signals it never sent before —
    # this broker is now the first to publish the full WMS schedule rather than
    # a seven-signal subset.
    "GHI": "GHI",
    "GTI": "GTI",
    "AGHI": "GHI_CUMULATIVE",
    "AGTI": "GTI_CUMULATIVE",
    "WD": "WIND_DIRECTION",
    "WS": "WIND_SPEED",
    "AT": "AMBIENT_TEMPERATURE",
    "MT": "MODULE_TEMPERATURE",
    "DIF": "DIFFUSE_RADIATION",
    "DIFA": "DIFFUSE_RADIATION_AVG",
    "DIR": "DIRECT_RADIATION",
    # ⚠ Inferred, not confirmed: the pattern reads DIFfuse / DIFfuse-Average /
    # DIRect / Direct-Average, which would make this "DIRA". The broker sends
    # "DA" instead — plausible as a shorthand break, not yet verified against a
    # second reading. Flagged so a stray mis-map is easy to spot later.
    "DA": "DIRECT_RADIATION_AVG",
    "CC": "CLOUD_COVER",
    # ── Short-code family, second wave — observed 17 Sep 2026 on the canonical
    # six-level topics (`SCMS/V1/KULAR_GREEN/KULAR_GREEN/MCR/...`). 17 Inverters,
    # an MFM, a PPC and a WMS, all publishing keys the table below did not cover.
    #
    # ⚠ Meanings are ASSUMED (MASTER §5.4: observation reveals shape, never
    # meaning). They are not guesses, though — the arithmetic closes across three
    # independent readings, which is the strongest evidence available short of
    # the client saying so:
    #
    #     sqrt(3) * VRY 800 V * IR 40 A * PF 1.0  = 55.4 kW   vs  PAC  55.097
    #     PVV 1089 V * PVI 52.1 A            = 56.7 kW   →  55.1 / 56.7 = 97.1%
    #                                                       vs  EFF  98.45
    #     17 Inverters * ~50 kW              ≈ 850 kW    vs  MFM P 879.78
    #
    # Each still needs client confirmation (OPEN-15) before a number computed
    # from it is shown as authoritative.
    "PAC": "AC_ACTIVE_POWER",     # Inverter AC output, kW
    "P": "AC_ACTIVE_POWER",       # meter active power, kW
    "Q": "AC_REACTIVE_POWER",     # kVAr; observed negative, as a meter importing reactive
    "EFF": "INVERTER_EFFICIENCY", # %
    "F": "FREQUENCY",             # Hz — short form of the existing "Hz" alias
    "CE": "ENERGY_TOTAL",         # cumulative, kWh. ⚠ NOT ENERGY_CUMULATIVE_MWH:
                                  # 80476 as MWh would be 80 GWh from one machine.
    "DE": "ENERGY_TODAY",         # daily, kWh
    "ME": "ENERGY_MONTHLY",       # monthly, kWh
    "PVV": "DC_VOLTAGE",          # PV-side voltage, V (observed ~1089)
    "PVI": "DC_CURRENT",          # PV-side current, A
    "STS": "DEVICE_STATUS",       # a status code, not a measurement (observed 512)
    "EXP": "ENERGY_EXPORT_TOTAL",
    "IMP": "ENERGY_IMPORT_TOTAL",
    "PFR": "POWER_FACTOR_R",
    "PFY": "POWER_FACTOR_Y",
    "PFB": "POWER_FACTOR_B",
    # PPC setpoints and their control-enable contacts. The `*S` / `*CE` pairing is
    # the client's own (TAG_CATALOGUE §2.7); every target Tag already existed.
    "APS": "ACTIVE_POWER_SETPOINT",
    "RPS": "REACTIVE_POWER_SETPOINT",
    "VS": "VOLTAGE_SETPOINT",
    "PFS": "POWER_FACTOR_SETPOINT",
    "FS": "FREQUENCY_SETPOINT",
    "APCE": "ACTIVE_POWER_CONTROL_ENABLE",
    "RPCE": "REACTIVE_POWER_CONTROL_ENABLE",
    "VCE": "VOLTAGE_CONTROL_ENABLE",
    "PFCE": "POWER_FACTOR_CONTROL_ENABLE",
    "FCE": "FREQUENCY_CONTROL_ENABLE",
    # CamelCase family, observed on the client's test broker
    "VoltageRY": "HV_VOLTAGE_RY",
    "VoltageYB": "HV_VOLTAGE_YB",
    "VoltageBR": "HV_VOLTAGE_BR",
    "CurrentR": "AC_CURRENT_R",
    "CurrentY": "AC_CURRENT_Y",
    "CurrentB": "AC_CURRENT_B",
    "AvgPowerFactor": "POWER_FACTOR",
    "Frequency": "FREQUENCY",
    "ActivePower": "AC_ACTIVE_POWER",
    "ReactivePower": "AC_REACTIVE_POWER",
    "ApparentPower": "AC_APPARENT_POWER",
    "TodayExport": "ENERGY_EXPORT_TODAY",
    "TodayImport": "ENERGY_IMPORT_TODAY",
    "Export": "ENERGY_EXPORT_TOTAL",
    "Import": "ENERGY_IMPORT_TOTAL",
    # ⚠ Mapped to the CUMULATIVE tags, not the instantaneous ones. The client's
    # schedule lists `GHI IRRADIATION` (W/m2) and `CUMMULATIVE GHI` (kWh/m2) as
    # separate signals, and the observed 5.517 is implausible as the former and
    # ordinary as the latter (TAG_CATALOGUE §5.4). Provisional pending B-11 —
    # which of the four cumulative signals it is, and over what window, is
    # unstated. Storing it as W/m2 would have been a 1000x error that every range
    # check would have passed.
    "AverageGHI": "GHI_CUMULATIVE",
    "AverageGTI": "GTI_CUMULATIVE",
    "WindDirection": "WIND_DIRECTION",
    "WindSpeed": "WIND_SPEED",
    "AmbientTemp": "AMBIENT_TEMPERATURE",
    "ModuleTemp": "MODULE_TEMPERATURE",
    # The client's upstream already computes PR and publishes it. We store it
    # under its own Tag rather than treating it as our PR, so that ours and
    # theirs can be reconciled instead of silently conflated — directly useful
    # evidence for OPEN-16.
    "PerformanceRatio": "REPORTED_PERFORMANCE_RATIO",
    # SCREAMING_SNAKE family, observed in the client's REST payload (MASTER §9)
    "TOTAL_ACTIVE_POWER": "AC_ACTIVE_POWER",
    "TOTAL_REACTIVE_POWER": "AC_REACTIVE_POWER",
    "TOTAL_APPARENT_POWER": "AC_APPARENT_POWER",
    "VOLTAGE_RY": "HV_VOLTAGE_RY",
    "VOLTAGE_YB": "HV_VOLTAGE_YB",
    "VOLTAGE_BR": "HV_VOLTAGE_BR",
    "AMBIENT_TEMPERATURE": "AMBIENT_TEMPERATURE",
    "WIND_SPEED": "WIND_SPEED",
    "WIND_DIRECTION": "WIND_DIRECTION",
    "LINK_STS": "LINK_STATUS",
    "LINK_FAIL": "LINK_FAIL",
    # ── Client signal-schedule names, SUPPLIED 10 Sep 2026 ──────────────────
    # Transcribed as the client writes them, typos included: the alias table is
    # exactly where a supplier's spelling belongs, so that no misspelling has to
    # leak into a canonical Tag code. "AMBINT", "CUMMULATIVE", "PETPOINT" and
    # "REACIVE" are the client's (docs/TAG_CATALOGUE.md).
    "RY VOLTAGE": "HV_VOLTAGE_RY",
    "YB VOLTAGE": "HV_VOLTAGE_YB",
    "BR VOLTAGE": "HV_VOLTAGE_BR",
    "AVG VOLTAGE": "HV_VOLTAGE_AVG",
    "R CURRENT": "AC_CURRENT_R",
    "Y CURRENT": "AC_CURRENT_Y",
    "B CURRENT": "AC_CURRENT_B",
    "R POWER FACTOR": "POWER_FACTOR_R",
    "Y POWER FACTOR": "POWER_FACTOR_Y",
    "B POWER FACTOR": "POWER_FACTOR_B",
    "ACTIVE POWER": "AC_ACTIVE_POWER",
    "REACTIVE POWER": "AC_REACTIVE_POWER",
    "FREQUENCY": "FREQUENCY",
    "EXPORT": "ENERGY_EXPORT_TOTAL",
    "IMPORT": "ENERGY_IMPORT_TOTAL",
    # WMS
    "AMBINT TEMP.": "AMBIENT_TEMPERATURE",
    "MODULE TEMP.": "MODULE_TEMPERATURE",
    "WIND SPEED": "WIND_SPEED",
    "WIND DIRECTION": "WIND_DIRECTION",
    "GHI IRRADIATION": "GHI",
    "GTI IRRADIATION": "GTI",
    "CUMMULATIVE GHI": "GHI_CUMULATIVE",
    "CUMMULATIVE GTI": "GTI_CUMULATIVE",
    "YEST. CUMMULATIVE GHI": "GHI_CUMULATIVE_YESTERDAY",
    "YEST. CUMMULATIVE GTI": "GTI_CUMULATIVE_YESTERDAY",
    "HUMIDITY": "HUMIDITY",
    "RAIN GAUGE": "RAIN_GAUGE",
    "DIFFUSED RADIATION": "DIFFUSE_RADIATION",
    "DIFFUSED RADIATION AVERAGE": "DIFFUSE_RADIATION_AVG",
    "DIRECT RADIATION": "DIRECT_RADIATION",
    "DIRECT RADIATION AVERAGE": "DIRECT_RADIATION_AVG",
    "CLOUD COVER": "CLOUD_COVER",
    # Inverter
    # T-4 closed by the second revision: A, not kV. It has its own Tag, so it is
    # no longer folded onto the R phase.
    "AVG CURRENT": "AC_CURRENT_AVG",
    "DC POWER": "DC_POWER",
    "POWER FACTOR": "POWER_FACTOR",
    "EFFICIENCY": "INVERTER_EFFICIENCY",
    "DAILY ENERGY": "ENERGY_TODAY",
    "MONTHLY ENERGY": "ENERGY_MONTHLY",
    "CUMULATIVE ENERGY": "ENERGY_CUMULATIVE_MWH",  # ⚠ MWh, not kWh (T-5)
    "SPECIFIC YIELD": "SPECIFIC_YIELD",
    "DEVICE STATUS": "DEVICE_STATUS",
    "PV VOLTAGE": "PV_VOLTAGE",
    "PV CURRENT": "PV_CURRENT",
    "TODAY PEAK": "TODAY_PEAK",
    # VCB (all DI)
    "ON FEEDBACK": "VCB_ON_FEEDBACK",
    "VCB TRIP FEEDBACK": "VCB_TRIP_FEEDBACK",
    "VCB IN TEST MODE": "VCB_IN_TEST_MODE",
    "VCB IN SERVICE": "VCB_IN_SERVICE",
    "VCB SPRING CHARGE": "VCB_SPRING_CHARGE",
    "VCB OC RLAY": "VCB_OC_RELAY",
    "AC FAIL": "AC_FAIL",
    "DC FAIL": "DC_FAIL",
    "VCB TC HEALTHY": "VCB_TC_HEALTHY",
    "VCB EMERGRNCY PB": "VCB_EMERGENCY_PB",
    "VCB RELAY UNHEALTHY": "VCB_RELAY_UNHEALTHY",
    "VCB REMOTE SELECTION": "VCB_REMOTE_SELECTION",
    # Transformer (all DI)
    "OIL TEMP. ALARM": "OIL_TEMP_ALARM",
    "OIL TEMP. TRIP": "OIL_TEMP_TRIP",
    "WINDING TEMP.1 ALARM": "WINDING_TEMP_1_ALARM",
    "WINDING TEMP.1 TRIP": "WINDING_TEMP_1_TRIP",
    "WINDING TEMP.2 ALARM": "WINDING_TEMP_2_ALARM",
    "WINDING TEMP.2 TRIP": "WINDING_TEMP_2_TRIP",
    "BUCHHOLZ RELAY ALARM": "BUCHHOLZ_RELAY_ALARM",
    "BUCHHOLZ RELAY TRIP": "BUCHHOLZ_RELAY_TRIP",
    "MOG ALARM": "MOG_ALARM",
    # Battery charger (all DI) — ⚠ Device Type unsettled (OPEN-19)
    "OVER CURRENT": "CHARGER_OVER_CURRENT",
    "CHARGER FAILURE": "CHARGER_FAILURE",
    "DC OVER VOLTAGE": "CHARGER_DC_OVER_VOLTAGE",
    "DC UNDER VOLTAGE": "CHARGER_DC_UNDER_VOLTAGE",
    "DC EARTH FAULT": "CHARGER_DC_EARTH_FAULT",
    "RECT. FUSE FAILURE": "CHARGER_RECT_FUSE_FAILURE",
    "BATTERY OVER TEMP.": "BATTERY_OVER_TEMP",
    "SOURCE1 MCB TRIP": "CHARGER_SOURCE1_MCB_TRIP",
    "SOURCE2 MCB TRIP": "CHARGER_SOURCE2_MCB_TRIP",
    # PPC — the curtailment inputs
    "ACTIVE POWER PETPOINT": "ACTIVE_POWER_SETPOINT",
    "REACTIVE POWER SETPOINT": "REACTIVE_POWER_SETPOINT",
    "ACTIVE POWER CONTROL ENABLE": "ACTIVE_POWER_CONTROL_ENABLE",
    "REACIVE POWER CONTROL ENABLE": "REACTIVE_POWER_CONTROL_ENABLE",
    "SLDC TELEMETRY HEALTHY": "SLDC_TELEMETRY_HEALTHY",
    "VOLTAGE CONTROL ENABLE": "VOLTAGE_CONTROL_ENABLE",
    "POWER FECTOR SETPOINT": "POWER_FACTOR_SETPOINT",
    "POWER FECTOR CONTROL ENABLE": "POWER_FACTOR_CONTROL_ENABLE",
    "FREQUENCY SETPOINT": "FREQUENCY_SETPOINT",
    "FREQUENCY CONTROL ENABLE": "FREQUENCY_CONTROL_ENABLE",
    "VOLTAGE SETPOINT": "VOLTAGE_SETPOINT",
    # Inverter three-phase rows, which the Inverter sheet writes differently
    # from the MFM sheet for the same quantities.
    "VOLTAGE RY": "HV_VOLTAGE_RY",
    "VOLTAGE YB": "HV_VOLTAGE_YB",
    "VOLTAGE BR": "HV_VOLTAGE_BR",
    "R PHASE CURRENT": "AC_CURRENT_R",
    "Y PHASE CURRENT": "AC_CURRENT_Y",
    "B PHASE CURRENT": "AC_CURRENT_B",
    "TOTAL CURRENT": "AC_CURRENT_TOTAL",
    # Transformer analogue temperatures (second revision)
    "OTI TEMP": "OTI_TEMPERATURE",
    "WTI-1 TEMP": "WTI_1_TEMPERATURE",
    "WTI-2 TEMP": "WTI_2_TEMPERATURE",
    # Isolator, fire system, module tracker
    "ISOLATER FEEDBACK": "ISOLATOR_FEEDBACK",  # the client's spelling
    "STATUS": "FIRE_SYSTEM_STATUS",
    "FAULT": "FIRE_SYSTEM_FAULT",
    "TARGETED ANGLE": "TRACKER_TARGET_ANGLE",
    "ACTUAL ANGLE": "TRACKER_ACTUAL_ANGLE",
    "DEVIATION": "TRACKER_ANGLE_DEVIATION",
    "CLEANING MODE": "TRACKER_CLEANING_MODE",
    "TRACKING MODE": "TRACKER_TRACKING_MODE",
    "ZERO ANGLE MODE": "TRACKER_ZERO_ANGLE_MODE",
    "BACK TRACKING MODE": "TRACKER_BACK_TRACKING_MODE",
    # UPS
    "INPUT VOLTAGE": "UPS_INPUT_VOLTAGE",
    "INPUT FREQUENCY": "UPS_INPUT_FREQUENCY",
    "OUTPUT VOLTAGE": "UPS_OUTPUT_VOLTAGE",
    "OUTPUT FREQUENCY": "UPS_OUTPUT_FREQUENCY",
    "OUTPUT AMP.": "UPS_OUTPUT_CURRENT",
    "BATTERY VOLTAGE": "UPS_BATTERY_VOLTAGE",
    "TEMP.": "UPS_TEMPERATURE",
    # Plant KPI panel — the sheet's DASHBOARD block
    "PR": "PERFORMANCE_RATIO",
    "YESTERDAY PR": "PERFORMANCE_RATIO_YESTERDAY",
    "CUF": "CUF",
    "YESTERDAY CUF": "CUF_YESTERDAY",
    "TODAY PEAK POWER": "TODAY_PEAK_POWER",
    "TODAY PEAK POWER TIME": "TODAY_PEAK_POWER_TIME",
    "YEST. PEAK POWER": "PEAK_POWER_YESTERDAY",
    "YEST. PEAK POWER TIME": "PEAK_POWER_TIME_YESTERDAY",
    "NO. OF INVERTER FUNCTIONAL": "INVERTERS_FUNCTIONAL",
    "PLANT START TIME": "PLANT_START_TIME",
    "PLANT STOP TIME": "PLANT_STOP_TIME",
}

# The repeating groups, generated rather than typed: 84 PV-string rows and 20
# annunciator contacts are the same three patterns repeated, and a hand-written
# list of 104 aliases is a transcription error waiting to happen.
for _n in range(1, MAX_PV_STRINGS + 1):
    SOURCE_KEY_ALIASES[f"PV{_n} VOLTAGE"] = f"PV{_n}_VOLTAGE"
    SOURCE_KEY_ALIASES[f"PV{_n} CURRENT"] = f"PV{_n}_CURRENT"
    SOURCE_KEY_ALIASES[f"PV{_n} ACTIVE POWER"] = f"PV{_n}_ACTIVE_POWER"
# ⚠ The sheet's PV221 typo (T-15): aliased to PV21 so a publisher that copies
# the sheet literally still decodes, rather than landing in unmapped_keys.
SOURCE_KEY_ALIASES["PV221 VOLTAGE"] = "PV21_VOLTAGE"
SOURCE_KEY_ALIASES["PV221 CURRENT"] = "PV21_CURRENT"
SOURCE_KEY_ALIASES["PV221 ACTIVE POWER"] = "PV21_ACTIVE_POWER"

for _n in range(1, ANNUNCIATOR_SIGNAL_COUNT + 1):
    SOURCE_KEY_ALIASES[f"SIGNAL{_n}"] = f"ANNUNCIATOR_SIGNAL_{_n}"


# ════════════════════════════════════════════════════════════════════════════
# §12.2 Formula coefficients — ⚠ ASSUMED. Closes on OPEN-16.
#
# The formulas themselves live in `domain/formulas.py`; only their constants
# live here. Each formula logs which variant it used, so that when the client's
# definition arrives, historical figures can be identified and recomputed.
# ════════════════════════════════════════════════════════════════════════════

G_REF_W_PER_M2: Final = 1000.0  # standard test condition irradiance
# ════════════════════════════════════════════════════════════════════════════
# Source keys whose meaning depends on the Device Type — ⚠ ASSUMED.
#
# `SOURCE_KEY_ALIASES` is keyed by the payload key alone, which is right for
# almost every key and **wrong for these**. The client's broker sends `VRY` from
# both an Inverter and an MFM, and it means different things:
#
#     MFM      VRY = 11.037   → an 11 kV feeder.   HV_VOLTAGE_RY, in kV.  ✓
#     INVERTER VRY = 799.9    → an 800 V LT bus.   HV_VOLTAGE_RY would
#                               store "799.9 kV" - wrong by 1000x.
#
# Only one of the three inverter phases happened to exceed `HV_VOLTAGE_RY`'s
# ceiling; `VYB` 795.5 and `VBR` 794.8 would have been stored, flagged good, and
# quietly wrong. That is the exact failure BACKEND_SPEC §12 exists to prevent,
# and it is why a global key→Tag table cannot be the last word.
#
# A binding remains the authority (MASTER §5.2). This table is what a binding is
# *seeded from* when the Device's Type is known, and it is consulted before
# `SOURCE_KEY_ALIASES`.
# ════════════════════════════════════════════════════════════════════════════

SOURCE_KEY_ALIASES_BY_DEVICE_TYPE: Final[dict[str, dict[str, str]]] = {
    "INVERTER": {
        # LT machine terminals, in volts. See the 1000x note above.
        "VRY": "AC_VOLTAGE_RY",
        "VYB": "AC_VOLTAGE_YB",
        "VBR": "AC_VOLTAGE_BR",
        # ⚠ ASSUMED, and the weaker of the two calls in this table. `MT` is
        # module temperature on the Weather Station, where the name is
        # unambiguous. On an Inverter it is far more likely the machine's own
        # heatsink: the WMS reported 34.5 °C for the modules at the same moment
        # these Inverters reported 48.7-49.5 degC, and a 15 °C spread between two
        # readings of the same quantity is not a measurement difference.
        "MT": "DEVICE_TEMPERATURE",
    },
    # The client's broker abbreviates every signal on these two Types, and the
    # abbreviations are generic words — `ON`, `TRIP`, `TEST`, `SPR` mean
    # something else on almost any other equipment — so they are Type-scoped
    # rather than global, for the same reason `VRY` is. Transcribed from the
    # signal schedule's own ordering; observed on KULAR_GREEN 20 Sep 2026.
    "VCB": {
        "ON": "VCB_ON_FEEDBACK",
        "TRIP": "VCB_TRIP_FEEDBACK",
        "TEST": "VCB_IN_TEST_MODE",
        "SERV": "VCB_IN_SERVICE",
        "SPR": "VCB_SPRING_CHARGE",
        "OCR": "VCB_OC_RELAY",
        "ACF": "AC_FAIL",
        "DCF": "DC_FAIL",
        "TCH": "VCB_TC_HEALTHY",
        "EPB": "VCB_EMERGENCY_PB",
        "RLYF": "VCB_RELAY_UNHEALTHY",
        "REM": "VCB_REMOTE_SELECTION",
    },
    "TRANSFORMER": {
        "OTA": "OIL_TEMP_ALARM",
        "OTT": "OIL_TEMP_TRIP",
        "WT1A": "WINDING_TEMP_1_ALARM",
        "WT1T": "WINDING_TEMP_1_TRIP",
        "WT2A": "WINDING_TEMP_2_ALARM",
        "WT2T": "WINDING_TEMP_2_TRIP",
        "BRA": "BUCHHOLZ_RELAY_ALARM",
        "BRT": "BUCHHOLZ_RELAY_TRIP",
        "MOGA": "MOG_ALARM",
        # `OT` is Oil Temperature throughout the DI names, so `OTI` is its
        # Indicator, and `WTI` the Winding one. The schedule names two winding
        # indicators; this machine publishes a single one, so WTI_2_TEMPERATURE
        # is simply never bound — a Tag the Model offers and this Device does
        # not report, which is the normal case and not a gap.
        "OTI": "OTI_TEMPERATURE",
        "WTI": "WTI_1_TEMPERATURE",
    },
}

# ── PV-string short keys — ⚠ ASSUMED, observed 6 Oct 2026 ────────────────────
# The client's broker began publishing per-string figures on topics of their
# own (`…/MCR/INVERTER_1_STRING16`, `…_STRING28`, `…/SMB1_STRING24`) under the
# keys `I1`..`I28` and `P1`..`P28`. Read as PVn current and PVn power because
# the arithmetic closes on the first reading taken: KULAR_GREEN INVERTER_1's
# I1..I28 summed to 148.49 A, which is *exactly* that Inverter's own `PVI` in
# the same round — so these are the machine's own PV inputs, not a second
# instrument. On VARDHMAN_GROUP `P1` 8.99 against `I1` 11.0 A at `PVV` 795.9 V
# (8.75 kW) puts `Pn` in kW.
#
# Type-scoped, never global, for the reason `ON` and `TRIP` are: `I1` and `P1`
# are generic words a meter or a protection relay could equally use for
# something else. OPEN-24 (a)/(c) — still to be confirmed by the client.
for _type in ("INVERTER", "SMB"):
    _scoped = SOURCE_KEY_ALIASES_BY_DEVICE_TYPE.setdefault(_type, {})
    for _n in range(1, MAX_PV_STRINGS + 1):
        _scoped[f"I{_n}"] = f"PV{_n}_CURRENT"
        _scoped[f"P{_n}"] = f"PV{_n}_ACTIVE_POWER"

# A topic whose Device code ends `_STRING`, optionally followed by a number,
# carries the PV strings of the Device named before the suffix: `INVERTER_1_
# STRING16` is strings 1..16 of INVERTER_1 and `SMB1_STRING24` strings 17..24 of
# SMB1. ⚠ ASSUMED — a publisher convention seen on three Clients on 6 Oct 2026,
# not a stated contract (B-15). The suffix's number is the last string in the
# message, never a string count: it is a register map's upper bound, and how
# many inputs are wired stays `devices.string_count`, set by a person.
STRING_TOPIC_DEVICE_SUFFIX: Final = r"_STRING\d*"


def alias_for(source_key: str, device_type_code: str | None = None) -> str | None:
    """The Tag a payload key maps to, Device Type taken into account.

    The Type-specific table wins where it has an entry, because the same key
    genuinely means different things on different equipment. Everything else
    falls through to the global table.
    """
    if device_type_code is not None:
        specific = SOURCE_KEY_ALIASES_BY_DEVICE_TYPE.get(device_type_code, {})
        if source_key in specific:
            return specific[source_key]
    return SOURCE_KEY_ALIASES.get(source_key)


DEFAULT_GRID_EMISSION_FACTOR_KG_PER_KWH: Final = 0.82  # CEA all-India average, approximate
# Names the sensor PR divides by, so it must follow `PLANT_IRRADIATION_SOURCE`
# (`tests/unit/test_assumptions_integrity.py` holds the two together). It said
# "poa_uncorrected" — plane-of-array — while the source was the horizontal
# GHI_CUMULATIVE, and every screen printed "plane-of-array" beneath a figure
# that was not (14 Oct 2026).
# ── PR is never shown above this — the client's instruction (22 Oct 2026).
# Applied where PR is worked out, so every screen, report and download agrees.
PR_DISPLAY_CAP: Final = 1.0

PR_VARIANT: Final = "ghi_uncorrected"  # not temperature-corrected
# PR over `PLANT_IRRADIANCE_TILTED_SOURCE`, for a Plant with no horizontal sensor.
PR_VARIANT_TILTED: Final = "poa_uncorrected"
CUF_VARIANT: Final = "ac_capacity_calendar_hours"  # no exclusions
# ⚠ The name says more than the figure does. Availability is the share of time
# the Plant's registered Devices were reporting (`services/kpis.plant_availability`
# over `health_logic.uptime_seconds_from_events`): `offline` and `degraded` time
# count as down and only never-seen time is left out, so a communication loss
# *is* counted, and an Inverter reporting 0 kW on time is available. Kept as the
# identifier it is — screens key their wording on it (`format/value.variantWords`,
# corrected 22 Oct 2026) — until the client supplies a definition (OPEN-16).
AVAILABILITY_VARIANT: Final = "time_based_excluding_comms"

# Less sunlight than this over a period is no sunlight to PR — twelve minutes at
# `IRRADIANCE_DAYLIGHT_W_PER_M2`, below which the meter's own resolution swamps
# the figure. ⚠ PROPOSED. OASIS_2MW's station sends GHI 9.75E-42 for zero, and
# PR refused only an exact zero, so a day's energy was divided by almost nothing
# and the dial printed 1.02E+42% (21 Oct 2026).
PR_MIN_IRRADIATION_WH_PER_M2: Final = 10.0
# A divisor smaller than this in a calculated Tag's formula is float noise
# standing for zero (`P: "1.500121E-17"` from OASIS_2MW's meters, `GHI:
# "2.530885E-41"`), and the quotient is undefined as it is for zero. No
# quantity a formula divides by is that small in its own units.
FORMULA_DIVISOR_FLOOR: Final = 1e-9

# ── PR from the periods both sides measured — ⚠ PROPOSED (the user's request,
# 21 Oct 2026; `domain/pr_matching`). An 8-hour outage left
# SPINNING_AND_GENERAL_MILLS at PR 264.3% and UNIT1 at 177.2%: the meters'
# registers stepped across the hole and counted the afternoon's energy, the
# stations' live GHI had no afternoon to add up.
#
# The span a period counts or is left out in. Fine enough that an outage
# costs PR only its own hours; coarse enough that a meter's register, stored
# once a minute, moves several times inside one.
PR_MATCH_PERIOD_MINUTES: Final = 15
# A register step up to this long is shared between the periods it spans in
# proportion to time; a longer one — a register stepping across an outage — is
# known only as a whole. Two hours, because KULAR_GREEN's GHI register was read
# 61 and 65 minutes apart on 9 Oct 2026: kept whole, those steps chained the
# afternoon into one block, and a single refused glitch inside it (+0.57
# kWh/m² in five minutes) threw out 2¼ hours instead of its own half-hour.
# An outage is longer than this, and is never spread.
PR_SPLIT_MAX_MINUTES: Final = 120
# In a period, a station whose sunlight puts PR above this read too little for
# what the Plant evidently received — dead, sending noise for zero, or scaled
# wrong — and is set aside for that period. Twice a perfect Plant, so a flat
# sensor on a tilted array (KULAR_GREEN reads 100.5% for a day), a cold bright
# morning or a tracker at low sun is never mistaken for a fault.
PR_PERIOD_CEILING: Final = 2.0
# A stretch left out, or a station set aside, is named on screen and in Data
# Issues only when it holds at least this share of the period's energy or
# sunlight — dawn's few kWh over a register still at 0.00 are not news.
PR_LEFT_OUT_NOTED_SHARE: Final = 0.01

# The month a KPI "year" begins in, in the Plant's own calendar. Decided
# 23 Sep 2026 by the development team: the calendar year, January to December —
# not the Indian financial year (April to March), which the client may yet ask
# for. One constant, so that answer is a one-line change (`domain/periods`).
KPI_YEAR_START_MONTH: Final = 1


# ════════════════════════════════════════════════════════════════════════════
# §12.3 Alarm thresholds — ⚠ ASSUMED. Seed data only; closes on OPEN-14.
#
# The client has decades of domain knowledge here; anything invented is worse.
# These become rows in `alarm_rules`, editable by a user with config.modify —
# they are not consulted at evaluation time.
# ════════════════════════════════════════════════════════════════════════════


class AlarmRuleSeed(NamedTuple):
    code: str
    name: str
    scope: str  # 'global' or a device_type code
    tag_code: str | None
    operator: str  # gt | lt | outside | special
    threshold: float | None
    threshold_high: float | None
    duration_s: int
    severity: Literal["critical", "high", "medium", "low"]


ALARM_RULE_SEEDS: Final[tuple[AlarmRuleSeed, ...]] = (
    AlarmRuleSeed("COMM_LOST", "Communication Lost", "global",
                  None, "special", None, None, 300, "medium"),
    AlarmRuleSeed("COLLECTOR_OFFLINE", "Collector Offline", "global",
                  None, "special", None, None, 300, "high"),
    # Equipment that is publishing and registered to nothing. Every message is
    # quarantined rather than decoded, so the Device runs and produces no
    # history at all — a loss that is permanent past raw retention and that
    # nothing else in the system reports. High rather than critical: the
    # equipment is healthy, it is the record that is being lost.
    AlarmRuleSeed("UNREGISTERED_DEVICE_PUBLISHING", "Unregistered Device Publishing",
                  "global", None, "special", None, None, 300, "high"),
    # A whole Plant delivering nothing. Unbuildable per Device, because every
    # per-Device check is driven by data that is no longer arriving: a
    # subscription filter matching nothing delivers no message, quarantines no
    # message, and fires no rule. Critical — the Plant is dark to us.
    AlarmRuleSeed("PLANT_SILENT", "Plant Silent", "global",
                  None, "special", None, None, 0, "critical"),
    # ⚠ CORRECTED 10 Sep 2026. These were 440 V and 380 V — sensible on a 415 V
    # LV board, and wrong by a factor of 1000 here. The client's MFM reports in
    # kV (TAG_CATALOGUE §2.3) and the broker publishes 11.37. These are the ±10%
    # statutory band around 11 kV and remain ASSUMED until the client states the
    # real limits.
    AlarmRuleSeed("GRID_VOLTAGE_HIGH", "Grid Voltage High", "MFM",
                  "HV_VOLTAGE_RY", "gt", 12.1, None, 60, "high"),
    AlarmRuleSeed("GRID_VOLTAGE_LOW", "Grid Voltage Low", "MFM",
                  "HV_VOLTAGE_RY", "lt", 10.5, None, 60, "high"),
    AlarmRuleSeed("FREQUENCY_EXCURSION", "Frequency Excursion", "MFM",
                  "FREQUENCY", "outside", 49.0, 51.0, 30, "high"),
    AlarmRuleSeed("INV_DC_OVERVOLTAGE", "Inverter DC Over-Voltage", "INVERTER",
                  "DC_VOLTAGE", "gt", 1450.0, None, 30, "critical"),
    AlarmRuleSeed("INV_OVERTEMP", "Inverter Over-Temperature", "INVERTER",
                  "DEVICE_TEMPERATURE", "gt", 75.0, None, 300, "medium"),
    # ⚠ REMOVED 10 Sep 2026: "Transformer Over-Temperature" thresholded
    # DEVICE_TEMPERATURE > 85 C. The client's Transformer publishes no analogue
    # value at all — only DI alarm and trip contacts (TAG_CATALOGUE §2.5,
    # OPEN-18) — so that rule had no input and could never have fired. It is
    # replaced by the DI state rules in DIGITAL_INPUT_RULE_SEEDS below, which is
    # the better instrument anyway: the contact fires at the transformer's own
    # protection setting, chosen by its manufacturer, rather than at a number we
    # invented.
    AlarmRuleSeed("INV_UNDERPERFORMANCE", "Inverter Underperformance", "INVERTER",
                  "AC_ACTIVE_POWER", "special", None, None, 900, "medium"),
    AlarmRuleSeed("ZERO_GEN_DAYLIGHT", "Zero Generation in Daylight", "INVERTER",
                  "AC_ACTIVE_POWER", "special", None, None, 600, "high"),
    AlarmRuleSeed("FROZEN_SENSOR", "Frozen Sensor", "global",
                  None, "special", None, None, 0, "low"),
    AlarmRuleSeed("STRING_CURRENT_DEVIATION", "String Current Deviation", "SMB",
                  "DC_CURRENT", "special", None, None, 600, "medium"),
)

# ════════════════════════════════════════════════════════════════════════════
# Digital Input rule seeds — ⚠ ASSUMED severities, SUPPLIED signals.
#
# `is_true` / `is_false` carry no threshold: there is nothing to compare. The
# contact itself is the condition.
#
# Debounce is 0 s on every *trip* contact. A protection trip is not a transient
# to wait out, and delaying a Buchholz trip 120 s "to be sure" would be
# indefensible. It is non-zero on *health* contacts, where a momentary flicker is
# not a fault.
# ════════════════════════════════════════════════════════════════════════════

DIGITAL_INPUT_RULE_SEEDS: Final[tuple[AlarmRuleSeed, ...]] = (
    AlarmRuleSeed("TX_OIL_TEMP_ALARM", "Transformer Oil Temperature Alarm", "TRANSFORMER",
                  "OIL_TEMP_ALARM", "is_true", None, None, 0, "high"),
    AlarmRuleSeed("TX_OIL_TEMP_TRIP", "Transformer Oil Temperature Trip", "TRANSFORMER",
                  "OIL_TEMP_TRIP", "is_true", None, None, 0, "critical"),
    AlarmRuleSeed("TX_WINDING_1_ALARM", "Transformer Winding 1 Temperature Alarm",
                  "TRANSFORMER", "WINDING_TEMP_1_ALARM", "is_true", None, None, 0, "high"),
    AlarmRuleSeed("TX_WINDING_1_TRIP", "Transformer Winding 1 Temperature Trip",
                  "TRANSFORMER", "WINDING_TEMP_1_TRIP", "is_true", None, None, 0, "critical"),
    AlarmRuleSeed("TX_WINDING_2_ALARM", "Transformer Winding 2 Temperature Alarm",
                  "TRANSFORMER", "WINDING_TEMP_2_ALARM", "is_true", None, None, 0, "high"),
    AlarmRuleSeed("TX_WINDING_2_TRIP", "Transformer Winding 2 Temperature Trip",
                  "TRANSFORMER", "WINDING_TEMP_2_TRIP", "is_true", None, None, 0, "critical"),
    AlarmRuleSeed("TX_BUCHHOLZ_ALARM", "Buchholz Relay Alarm", "TRANSFORMER",
                  "BUCHHOLZ_RELAY_ALARM", "is_true", None, None, 0, "high"),
    AlarmRuleSeed("TX_BUCHHOLZ_TRIP", "Buchholz Relay Trip", "TRANSFORMER",
                  "BUCHHOLZ_RELAY_TRIP", "is_true", None, None, 0, "critical"),
    AlarmRuleSeed("TX_MOG_ALARM", "Magnetic Oil Gauge Alarm", "TRANSFORMER",
                  "MOG_ALARM", "is_true", None, None, 0, "medium"),
    AlarmRuleSeed("VCB_TRIP", "VCB Trip", "VCB",
                  "VCB_TRIP_FEEDBACK", "is_true", None, None, 0, "high"),
    AlarmRuleSeed("VCB_RELAY_UNHEALTHY", "VCB Relay Unhealthy", "VCB",
                  "VCB_RELAY_UNHEALTHY", "is_true", None, None, 60, "medium"),
    # is_false: the healthy state is 1, so the *absence* of health is the fault.
    AlarmRuleSeed("VCB_TC_UNHEALTHY", "VCB Trip Coil Unhealthy", "VCB",
                  "VCB_TC_HEALTHY", "is_false", None, None, 60, "high"),
    AlarmRuleSeed("VCB_AC_FAIL", "VCB AC Supply Fail", "VCB",
                  "AC_FAIL", "is_true", None, None, 30, "medium"),
    AlarmRuleSeed("VCB_DC_FAIL", "VCB DC Supply Fail", "VCB",
                  "DC_FAIL", "is_true", None, None, 30, "medium"),
    AlarmRuleSeed("VCB_EMERGENCY_PB", "VCB Emergency Pushbutton Operated", "VCB",
                  "VCB_EMERGENCY_PB", "is_true", None, None, 0, "critical"),
    AlarmRuleSeed("SLDC_TELEMETRY_UNHEALTHY", "SLDC Telemetry Unhealthy",
                  "SLDC_TELEMETRY", "SLDC_TELEMETRY_HEALTHY", "is_false",
                  None, None, 300, "medium"),
)

# All seeds, threshold and state alike, as one catalogue for the seeder.
ALL_ALARM_RULE_SEEDS: Final[tuple[AlarmRuleSeed, ...]] = (
    *ALARM_RULE_SEEDS, *DIGITAL_INPUT_RULE_SEEDS,
)

# Coefficients for the two comparative rules. These are the valuable ones — a
# fixed threshold cannot detect a Device merely doing worse than its neighbours.
UNDERPERFORMANCE_FRACTION: Final = 0.10  # >10% below same-variant sibling median
UNDERPERFORMANCE_MIN_IRRADIANCE_W_PER_M2: Final = 400.0
ZERO_GENERATION_MIN_IRRADIANCE_W_PER_M2: Final = 200.0
ZERO_GENERATION_POWER_EPSILON_KW: Final = 1.0
STRING_DEVIATION_FRACTION: Final = 0.20  # >20% below string-box median
# ⚠ ASSUMED. The String Analysis screen (`domain/strings.py`) calls a PV string
# "low" only when the median of its Inverter's producing strings is at least
# this — below it (dawn, dusk, heavy overcast) every string carries a few amps,
# a 20% difference is a fraction of an amp, and orientation alone produces it.
# About 150 to 200 W/m² on a typical module; the analogue of
# UNDERPERFORMANCE_MIN_IRRADIANCE_W_PER_M2, measured on the string itself so
# that a Plant with no Weather Station can still be judged.
STRING_LOW_MIN_MEDIAN_A: Final = 2.0


# ════════════════════════════════════════════════════════════════════════════
# §12.4 Intervals — ⚠ ASSUMED.
#
# ⚠ Observation contradicts the publish-interval assumption: the client's test
# broker publishes every ~2.75 s, not 60 s. The assumed value is retained as
# the *registration default* for a Device whose rate nobody has stated, but
# `devices.expected_interval_s` is per-Device and set from observation at
# commissioning. Health detection uses the column, never this constant.
# ════════════════════════════════════════════════════════════════════════════

DEFAULT_PUBLISH_INTERVAL_S: Final = 60  # tender §14 caps acquisition at 1 minute
MIN_INTERVAL_S_BY_CATEGORY: Final[dict[str, int]] = {
    "performance": 60,
    "electrical": 60,
    "diagnostic": 300,
    "environmental": 60,
    # ⚠ Zero, deliberately. A status Tag is a Digital Input, and throttling one
    # discards a trip contact that opened and re-closed inside the window
    # (Guardrail 11). Every other category is a periodic measurement where
    # sampling loses only resolution.
    "status": 0,
}
# Every minute, like the performance Tags. It was 300 s on the grounds that a
# monotonic counter loses nothing when sampled less often — true of a total,
# false of "now": each Device's latest stored value was up to five minutes old,
# each on its own schedule, so at ~60 kWh a minute the Inverters' sum and the
# meter's advance since midnight swapped places on screen and PR wobbled with
# them (KULAR_GREEN, 14 Oct 2026). ⚠ Coverage counts what was owed against the
# Tag's *current* throttle, so a period reaching back before this change reads
# slightly low for these Tags; the history of throttles is not kept.
MIN_INTERVAL_S_CUMULATIVE: Final = 60
LIVE_ROLLUP_HEARTBEAT_S: Final = 5
HEALTH_SWEEP_INTERVAL_S: Final = 60

# How long a custom report repeats a reading's latest value in the rows after
# it, as a multiple of how often that reading is stored (the slower of its
# Device's interval and its own throttle) — the user's choice, 27 Dec 2026.
# A reading stored every 98 s leaves one row in three of a one-minute report
# empty, and to the client's client an empty cell read as data the platform had
# lost. Past this the cell is empty again: a Device silent for longer was not
# measured, and a figure repeated across an outage is one nobody read
# (Guardrail 23). Reports only — no figure is worked out from a held value.
REPORT_HOLD_MULTIPLIER: Final = 5

# Health classification multipliers of expected_interval_s (BACKEND_SPEC §10.2)
HEALTH_DEGRADED_MULTIPLIER: Final = 2
HEALTH_OFFLINE_MULTIPLIER: Final = 10
FROZEN_VALUE_READING_COUNT: Final = 60
STALE_SOURCE_TIME_MULTIPLIER: Final = 2  # quality classification, §6.4

# ⚠ ASSUMED. How long a topic with no computable interval may be quiet before
# discovery stops offering it as something to register. A topic seen once has no
# gap to measure, so it gets this rather than a multiple of nothing; it is also
# the floor under every measured interval, so a Device on a 5 s cycle is not
# called dead thirty seconds after a momentary drop.
UNREGISTERED_LIVENESS_FLOOR_S: Final = 900  # 15 minutes

# ⚠ ASSUMED. The window the Plant-level heartbeat looks back over. A Plant with
# registered, topic-carrying Devices that delivers *nothing* for longer than
# this — and longer than its slowest Device's own interval — is silent as a
# whole, which no per-Device check can see: per-Device alarming is driven by
# data arriving, and here none is.
PLANT_SILENCE_WINDOW_S: Final = 600  # 10 minutes


# ════════════════════════════════════════════════════════════════════════════
# §12.5 Escalation — ⚠ ASSUMED. From tender §23's own example.
#
# ⚠ Three escalation levels cannot be expressed by role under the CONFIRMED
# four-role model (MASTER §3.6) — escalation is driven by named people
# (`notify_user_id`), with role as a coarse fallback. Raise with OPEN-2.
# ════════════════════════════════════════════════════════════════════════════

ESCALATION_DELAYS_MINUTES: Final[tuple[int, ...]] = (0, 10, 20)  # L1 immediate, L2, L3
ESCALATION_MIN_SEVERITY: Final = "high"  # low/medium never escalate


# ════════════════════════════════════════════════════════════════════════════
# Counter handling — ⚠ ASSUMED. Closes on OPEN-14.
#
# A counter that decreases is either a rollover or a meter replacement. Those
# are indistinguishable in the stream and opposite in meaning, so neither is
# assumed: the delta is flagged and alarmed, never silently accepted.
# ════════════════════════════════════════════════════════════════════════════

COUNTER_ROLLOVER_MAXIMUM: Final[float | None] = None  # unknown — client must state
NEGATIVE_DELTA_IS_SUSPECT: Final = True


# ════════════════════════════════════════════════════════════════════════════
# Incident snapshots — PROPOSED, OPEN-6.
# ════════════════════════════════════════════════════════════════════════════

INCIDENT_SNAPSHOT_WINDOW_MINUTES: Final = 15  # ± around the trigger
INCIDENT_SNAPSHOT_MIN_SEVERITY: Final = "high"


# ════════════════════════════════════════════════════════════════════════════
# Platform health — ⚠ ASSUMED (30 Sep 2026). How the System Health page
# judges the platform's own processes (`domain/system_health.py`). Not about
# any Plant: whether *we* are running, which no Device reading can say.
#
# Four times this project has had a process that caught its own failure,
# logged it and carried on, with nothing written for days (CLAUDE.md, "Things
# that surprised the build"). These are the thresholds that make that loud.
# ════════════════════════════════════════════════════════════════════════════

# How often each process says it is alive. Independent of its work, so a
# process whose work is hung still beats — and reads *stalled*, not *down*.
HEARTBEAT_INTERVAL_S: Final = 10
# No heartbeat for this long and the process is not running. Four missed beats,
# so a slow Redis write or a long GC pause does not flap it.
PROCESS_DOWN_AFTER_S: Final = 45
# Running, but no unit of work has *completed* for this long: stalled. Per
# process, from its own cadence — ingest flushes every 2 s, the alarm worker
# reads the stream every 2 s, the sweep runs every HEALTH_SWEEP_INTERVAL_S and
# the scheduler ticks every 60 s but a tick can render a report.
PROCESS_STALLED_AFTER_S: Final[dict[str, int]] = {
    "ingest": 60,
    "alarm": 60,
    "health_sweeper": 4 * HEALTH_SWEEP_INTERVAL_S,
    "scheduler": 300,
}
# Errors this recent make a process *degraded* even when its latest unit of
# work succeeded — the intermittent failure that is otherwise invisible.
PROCESS_RECENT_ERROR_WINDOW_S: Final = 900
# Ingest connected and subscribed, yet nothing has arrived for this long: either
# every Plant is silent, or the equipment is publishing somewhere ingest is not
# listening — another broker, or topics outside MQTT_SUBSCRIBE_TOPICS. The
# second happened for 27 hours with no Alarm (CLAUDE.md), because a filter
# that matches nothing produces nothing to quarantine.
BROKER_QUIET_AFTER_S: Final = 600
# The supervisor's restart backoff: 1 s, doubling to this ceiling, back to 1 s
# once a process has stayed up for SUPERVISOR_STABLE_AFTER_S.
SUPERVISOR_MAX_BACKOFF_S: Final = 60
SUPERVISOR_STABLE_AFTER_S: Final = 60


# ════════════════════════════════════════════════════════════════════════════
# Data Issues — what the broker sends that the platform cannot use or does not
# trust (`domain/data_issues.py`, the Data Issues screen). ⚠ ASSUMED, all of it:
# these decide when something is *worth showing an administrator*, never how a
# value is stored or computed, so a wrong one costs a missed or noisy row.
# ════════════════════════════════════════════════════════════════════════════

# How far back a Device's own messages are read to learn which keys it sends.
# Several cycles of the slowest cadence seen on the client's broker (86 s), so a
# key that rides in only some messages is still seen.
DATA_ISSUE_PAYLOAD_WINDOW_S: Final = 2 * 3600
# At most this many recent messages per topic. Enough to cover messages that
# carry different subsets of keys; few enough to stay cheap on a 30 s cycle.
DATA_ISSUE_PAYLOAD_MESSAGES: Final = 20
# How far back rejected (flagged) values are counted.
DATA_ISSUE_FLAGGED_WINDOW_S: Final = 3600
# A Tag is reported when its latest value was rejected, or when at least this
# share of the window's values were. Below it, one empty message in a hundred
# is noise rather than something to fix.
DATA_ISSUE_FLAGGED_SHARE: Final = 0.10
# The recorded interval is called wrong when the measured one is more than this
# many times slower (the health sweep then reads a healthy Device as late)…
DATA_ISSUE_INTERVAL_SLOWER: Final = 1.5
# …or less than this fraction of it (silence is noticed later than it could be).
DATA_ISSUE_INTERVAL_FASTER: Final = 0.5
# Gaps needed before a measured interval is trusted at all.
DATA_ISSUE_INTERVAL_MIN_GAPS: Final = 5
# Two messages on one topic closer than this fraction of its interval cannot
# both be live: they are a backlog replayed by the broker after a reconnect,
# stored at the moment they *arrived* because this broker's payloads carry no
# time of measurement (BROKER_OBSERVATIONS §2.2).
DATA_ISSUE_REPLAY_GAP_FRACTION: Final = 0.2
# A replay is reported once at least this many messages arrived that way inside
# one minute — one early message is jitter, not a backlog.
DATA_ISSUE_REPLAY_MIN_MESSAGES: Final = 5
# How far back replays are looked for.
DATA_ISSUE_REPLAY_WINDOW_S: Final = 24 * 3600
# A PV input above a Device's string count is said to carry current when it has
# read more than this in the last day — the same order as the String Analysis
# thresholds, so "hidden but working" and "no current" agree.
DATA_ISSUE_STRING_CURRENT_A: Final = 0.5
# How far back that "has read more than" is judged. A day, so a String Analysis
# opened at night still knows which inputs carried current at noon.
DATA_ISSUE_STRING_WINDOW_S: Final = 24 * 3600
# A rejected value within this fraction of its Tag's range of zero is how
# equipment says "nothing" — 0 Hz from an Inverter that has shut down for the
# night, -1 W/m² from a pyranometer in the dark — and no mapping can change
# it, so it is not reported as an issue (the charts already count it). A
# value far outside its range is a unit, a scale or a sentinel (6553.5 is a
# 16-bit register's "no reading"), and is.
DATA_ISSUE_IDLE_ZERO_FRACTION: Final = 0.01
# How many recent messages of an unregistered topic its interval is measured
# over — as discovery's topic view measures it, by the median gap.
DATA_ISSUE_INTERVAL_SAMPLE: Final = 50
# A mapped reading that has held one value for this long, on a Device whose
# other readings changed meanwhile, is listed as possibly having no sensor
# behind it (the client's request, 1 Nov 2026: a weather station with no cloud
# cover sensor sends `CC` = 0, and Plant Status printed "0.00 %"). A fixed
# register map sends every input, and one with nothing wired to it reads its
# default for ever. A week, so a clear or still spell rarely trips it; a dry
# one will trip a rain gauge, which is acknowledged. ⚠ PROPOSED — it only
# *asks*: whether a sensor is fitted is the client's to say, never inferred
# from a reading (a cloudless week really is 0 %).
# Messages that arrived without their end, or could not be read at all, are
# counted over a day — the fault is the message's length, which on three
# Plants (27 Dec 2026) only exceeded the gateway's limit in daylight, so a
# shorter window clears the issue every evening and raises it every morning.
# A handful in a day is line noise, not a gateway's limit.
DATA_ISSUE_CUT_OFF_WINDOW_S: Final = 24 * 3600
DATA_ISSUE_CUT_OFF_MIN_MESSAGES: Final = 10
DATA_ISSUE_CONSTANT_WINDOW_S: Final = 7 * 86_400
# Judged only once this many hours of the window held good readings — three
# days' worth — so a Device registered yesterday is not asked about its first day.
DATA_ISSUE_CONSTANT_MIN_HOURS: Final = 72
# "One value" allows for float noise: OASIS_2MW's meters send 1.5E-17 for zero,
# and a comparison with zero that does not allow for it is how a night of noise
# froze a screen (20 Oct 2026).
DATA_ISSUE_CONSTANT_SPREAD: Final = 1e-9


# ════════════════════════════════════════════════════════════════════════════
# Forecasting — from the Plant's own history only (`domain/forecast.py`).
# ⚠ PROPOSED, and chosen by the user on 8 Oct 2026 over a weather service: no
# weather forecast is used, so nothing here can foresee a cloudy tomorrow. Each
# figure is a method parameter, not a fact about any Plant.
# ════════════════════════════════════════════════════════════════════════════

# Days of the Plant's recent output that make its daily profile. Two weeks: long
# enough that one cloudy day does not decide the shape, short enough that the
# season (the sun setting earlier each week in October) has not moved it far.
FORECAST_HISTORY_DAYS: Final = 14
# Fewer days than this at a time of day, and no forecast is made for it.
FORECAST_MIN_DAYS: Final = 3
# The "clear day" envelope: this quantile of the days' output at each time of
# day. Not the maximum, which one reflection off a cloud edge would set.
FORECAST_ENVELOPE_QUANTILE: Final = 0.9
# The band drawn around a forecast: the days' output between these quantiles.
FORECAST_BAND_LOW_QUANTILE: Final = 0.1
FORECAST_BAND_HIGH_QUANTILE: Final = 0.9
# How many of the latest 15-minute buckets judge how bright it is *now*
# (output ÷ envelope) — two, so one passing cloud does not swing the forecast.
FORECAST_CLEARNESS_BUCKETS: Final = 2
# Below this share of the envelope's daily peak (dawn, dusk, night) the ratio
# is noise over a near-zero denominator, and the typical day is used instead.
FORECAST_ENVELOPE_FLOOR_SHARE: Final = 0.05
# Brighter than the clear-day envelope is real (light focused off a cloud edge)
# but does not last, so "as bright as now" is never carried forward above this.
FORECAST_CLEARNESS_CAP: Final = 1.2
# How long "as bright as now" is trusted: its weight falls in a straight line
# from 1 now to 0 this many hours ahead, the typical day taking over.
FORECAST_PERSISTENCE_HOURS: Final = 3.0
# A day's register counts as complete once it has stopped rising for this long
# before the day's last reading — generation over, the total final. A day cut
# short by an outage is left out of the history rather than read as a poor day.
FORECAST_REGISTER_SETTLED_MIN: Final = 60
# A daily register falling below this share of the day's highest value so far
# has restarted (its own midnight need not be the Plant's); a smaller dip — one
# Inverter of a summed figure going quiet — has not. The frontend's yesterday
# figure uses the same share (`useYesterdayEnergy.RESET_SHARE`).
REGISTER_RESET_SHARE: Final = 0.5
# Days the method is checked against what happened (forecast vs actual).
FORECAST_BACKTEST_DAYS: Final = 7
# How long one Plant's forecast is reused before being worked out again.
FORECAST_CACHE_S: Final = 60
