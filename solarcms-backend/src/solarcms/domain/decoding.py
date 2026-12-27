"""Topic parsing, value scaling, and quality classification. Pure — no I/O.

BACKEND_SPEC §6.3. Everything here is callable with plain Python values and
returns plain Python values, which is what makes it fully unit-testable.

Two rules from the specification shape this module:

* **The topic is the sole source of origin** (§6.1, Guardrail 5). The payload is
  never inspected to determine Client, Plant, Collector, or Device. A wrong
  inference silently merges one Client's data into another's history, which is
  unrecoverable and invisible.
* **Nothing is discarded.** Out-of-range and unparseable values are stored and
  flagged (§6.4) — `3.29151E-41` in a reactive-power Tag is diagnostic
  information, not noise.

The canonical topic contract is `scms/v1/{client_code}/{plant_code}/
{collector_code}/{device_code}`. The client's test broker does not use it (see
`docs/BROKER_OBSERVATIONS.md`), so topics are matched against a *registry* of
patterns rather than split positionally. The registry is data — rows, seeded per
deployment — so that a Client publishing a different shape is an INSERT, never a
code path named after them (I-1, Guardrail 2).
"""

from __future__ import annotations

import contextlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Final

from solarcms.domain.assumptions import (
    FORMULA_CONSTANTS,
    NEGATIVE_DELTA_IS_SUSPECT,
    QUALITY_GOOD,
    QUALITY_OUT_OF_RANGE,
    QUALITY_STALE,
    QUALITY_UNPARSEABLE,
    STALE_SOURCE_TIME_MULTIPLIER,
)
from solarcms.domain.derived import DerivedTag, evaluate_all, referenced_names

# Field names a topic pattern may capture. A pattern using any other name is
# rejected at construction — a typo must not silently produce an unmatched topic.
CAPTURABLE_FIELDS: Final[frozenset[str]] = frozenset(
    {"client_code", "plant_code", "collector_code", "device_code", "category"}
)


class InvalidPattern(ValueError):
    """A topic pattern is malformed. Raised at registry load, never per message."""


@dataclass(frozen=True, slots=True)
class TopicPattern:
    """One row of the ingress registry: a topic shape and how to read it.

    Segments are matched positionally. A segment written `{field_name}` captures
    that segment's text; any other segment must match literally.

        scms/v1/{client_code}/{plant_code}/{collector_code}/{device_code}
        {plant_code}/{category}

    `priority` orders evaluation — lowest first — so the canonical contract can
    be matched ahead of a legacy shape that would also match.
    """

    pattern: str
    priority: int = 100

    def __post_init__(self) -> None:
        for segment in self.pattern.split("/"):
            if segment.startswith("{") and segment.endswith("}"):
                name = segment[1:-1]
                if name not in CAPTURABLE_FIELDS:
                    raise InvalidPattern(
                        f"pattern {self.pattern!r} captures unknown field {name!r}; "
                        f"expected one of {sorted(CAPTURABLE_FIELDS)}"
                    )
            elif "{" in segment or "}" in segment:
                raise InvalidPattern(
                    f"pattern {self.pattern!r} has a malformed segment {segment!r}"
                )

    def match(self, topic: str) -> dict[str, str] | None:
        """Return captured fields, or None if this pattern does not apply."""
        expected = self.pattern.split("/")
        actual = topic.split("/")
        if len(expected) != len(actual):
            return None
        captured: dict[str, str] = {}
        for want, got in zip(expected, actual, strict=True):
            if want.startswith("{"):
                if not got:
                    return None  # an empty segment identifies nothing
                captured[want[1:-1]] = got
            elif want != got:
                return None
        return captured


def parse_topic(topic: str, patterns: list[TopicPattern]) -> dict[str, str] | None:
    """Match a topic against the registry, lowest `priority` first.

    Returns the captured origin fields, or None when no pattern applies — which
    the caller must treat as quarantine, never as a reason to guess (§5.1).
    """
    for pattern in sorted(patterns, key=lambda p: p.priority):
        captured = pattern.match(topic)
        if captured is not None:
            return captured
    return None


def collector_in_topic(
    topic: str | None, patterns: list[TopicPattern]
) -> tuple[bool, str | None]:
    """What the topic says about which enclosure a Device sits in.

    Returns `(known, collector_code)`:

        ("scms/v1/c/p/MCR/INV-1", …) → (True,  "MCR")   six segments
        ("scms/v1/c/p/MFM",       …) → (True,  None)    five: in no enclosure
        (an unmatched topic,      …) → (False, None)    says nothing
        (None,                    …) → (False, None)    no topic yet

    ⚠ `(True, None)` and `(False, None)` are different answers and must not be
    collapsed. The first is the topic *stating* that this Device sits in no
    enclosure — which is a fact, and one that a hand-typed collector name may
    not override. The second is the absence of any statement, which is the only
    case where a human gets to say.

    This is Guardrail 5 applied to membership: the topic is the sole authority
    for origin, and which room a Device publishes from is part of its origin.
    """
    if not topic:
        return (False, None)
    captured = parse_topic(topic, patterns)
    if captured is None:
        return (False, None)
    return (True, captured.get("collector_code"))


@dataclass(frozen=True, slots=True)
class TagBinding:
    """What a specific Device was actually wired as.

    Per-Device, not per-Model: the Model's Tag defaults are a template, and field
    wiring never matches the datasheet (MASTER §3.5). Two Devices of one Model on
    different firmware may bind the same Tag to different source keys and scales,
    and both are correct.
    """

    source_key: str
    tag_id: int
    tag_code: str
    scale: float = 1.0
    offset: float = 0.0
    valid_min: float | None = None
    valid_max: float | None = None
    min_interval_s: int = 0
    cumulative: bool = False


@dataclass(frozen=True, slots=True)
class DerivedBinding:
    """A Tag this Device computes rather than receives.

    Present when the Tag registry carries a device-scope formula and every input
    that formula reads is bound on this Device. Nothing is configured per Device:
    a meter that publishes three phase voltages gets AVG VOLTAGE computed because
    it has the inputs, and a VCB — which publishes nothing but contacts — gets
    nothing, because it has none of them.
    """

    tag_id: int
    tag_code: str
    expression: str
    valid_min: float | None = None
    valid_max: float | None = None
    min_interval_s: int = 0


@dataclass(frozen=True, slots=True)
class DeviceResolution:
    """Everything needed to decode one Device's payload, resolved upstream.

    Assembled by the worker from the database (cached in Redis, §6.3 rule 3) and
    passed in, so that this module performs no I/O.
    """

    device_id: int
    client_id: int
    plant_id: int
    expected_interval_s: int
    bindings: dict[str, TagBinding]  # source key → binding
    # Tags this Device computes. Empty for most Devices.
    derived: tuple[DerivedBinding, ...] = ()
    # Values a formula may read that are not Tags: the Device's own rated
    # capacity (the client writes it `INV_CAPACITY`), and its Plant's.
    constants: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DecodedReading:
    """One row destined for `readings`, plus the alarm stream and Redis."""

    device_id: int
    client_id: int
    plant_id: int
    tag_id: int
    tag_code: str
    value: float
    quality: int
    time: datetime  # receipt — the authoritative index column
    source_time: datetime | None  # device clock; NULL where none is published


@dataclass(slots=True)
class DecodeResult:
    """Outcome of decoding one message."""

    readings: list[DecodedReading] = field(default_factory=list)
    rejection: str | None = None  # set → quarantine to mqtt_raw, raise an Alarm
    unmapped_keys: list[str] = field(default_factory=list)  # published, not bound
    throttled_keys: list[str] = field(default_factory=list)  # dropped by min_interval_s
    suspect_counters: list[str] = field(default_factory=list)  # negative delta
    # Calculated Tags this message could not work out although one of their
    # inputs arrived in it, by tag id → the refused input that stopped it, or
    # None where the formula is simply undefined (efficiency 0 at night). The
    # Tag's current value no longer stands either way (`derive`).
    unresolved_derived: dict[int, str | None] = field(default_factory=dict)

    @property
    def quarantined(self) -> bool:
        return self.rejection is not None


# How a raw row says its message arrived cut off — read back by Data Issues.
CUT_OFF_REASON: Final = "message cut off"
# A cut inside a text value that itself holds commas needs more than one step
# back to reach the last finished reading; past this the body is not a cut-off
# flat message, and is quarantined whole.
_CUT_OFF_STEPS_BACK: Final = 6
# How much of an unreadable message is kept beside its error, and the payload
# key it is kept under on its raw row. Never a reading: `normalise_payload`
# drops it, so no screen lists it as a key the equipment sent.
UNREADABLE_KEPT_CHARACTERS: Final = 4000
KEPT_TEXT_KEY: Final = "_payload"
# The reason a raw row carries when nothing of its message could be read...
UNREADABLE_REASON: Final = "undecodable payload"
# ...and when that is because it stops before its end — an envelope cut inside
# its `readings`, a message cut before its first reading was finished. Cut, as
# surely as one `salvage_cut_off` could read from; only nothing could be kept.
ENDS_EARLY_REASON: Final = f"{UNREADABLE_REASON} (ends early"


def unreadable_reason(text: str, error: Exception) -> str:
    """Why nothing could be read from a message, saying when it merely stops.

    The parser ran out of input — its complaint is at the text's last
    character, or it is an unterminated string — where a message was cut; an
    error anywhere before the end is a malformed message that has its end.
    Data Issues tells the two apart by this, because only the first is a
    length limit.
    """
    position = getattr(error, "pos", None)
    message = getattr(error, "msg", "")
    ran_out = isinstance(position, int) and (
        position >= len(text.rstrip()) or message.startswith("Unterminated string"))
    if ran_out and text.strip():
        return f"{ENDS_EARLY_REASON} at {len(text)} characters): {error}"
    return f"{UNREADABLE_REASON}: {error}"


def readable_text(raw: bytes) -> str:
    """A message's bytes as text, all of it — what `salvage_cut_off` reads.

    ⚠ Never with a NUL in it: Postgres refuses one in `text` and in `jsonb`
    alike ("\\u0000 cannot be converted to text"), and one such row fails the
    whole batch it is written in — every Plant's readings behind one
    unreadable message. Bytes that are not text become U+FFFD, as does NUL.
    """
    return raw.decode("utf-8", errors="replace").replace("\x00", "\ufffd")


def kept_text(raw: bytes) -> str:
    """As much of an unreadable message as a raw row keeps beside its error.

    ⚠ For keeping only. A cut-off message is salvaged from `readable_text`,
    the whole of it: clipped first, a long message kept only the readings in
    its first `UNREADABLE_KEPT_CHARACTERS` and said it was cut there.
    """
    return readable_text(raw)[:UNREADABLE_KEPT_CHARACTERS]


def storable_json(payload: object) -> str:
    """`payload` as JSON a `jsonb` column accepts: an escaped NUL inside a
    value (valid JSON, refused by Postgres) is written as U+FFFD."""
    try:
        text = json.dumps(payload, allow_nan=False)
    except ValueError:
        # A bare NaN or Infinity: Python reads and writes them, JSON has no
        # such number and `jsonb` refuses the row — and with it the batch.
        text = json.dumps(_finite(payload))
    return text.replace("\\u0000", "\\ufffd")


def _finite(value: object) -> object:
    """`value` with every NaN and infinity written as the word it arrived as."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_finite(item) for item in value]
    return value


# What may follow the last finished reading of a message cut off at its end:
# nothing, or ONE unfinished `"key": value` — a key or a text value that may
# lack its closing quote, or a bare value (a number) that may lack its end.
# Anything else — a second reading, a closing brace, a stray token — means the
# message was not cut at its end but is malformed somewhere, and nothing may
# be read from it.
_TEXT = r'"(?:[^"\\]|\\.)*'                    # an opened text value, any length
_UNFINISHED_MEMBER: Final = re.compile(
    rf'''(?:
        {_TEXT}\\?                                 # a key, cut before its closing quote
      | {_TEXT}"\s*                                # a whole key, and no more
      | {_TEXT}"\s*:\s*                            # ...and its colon
      | {_TEXT}"\s*:\s*{_TEXT}(?:\\|")?           # ...and a text value, finished or not
      | {_TEXT}"\s*:\s*[^\s",:{{}}\[\]]+           # ...or a bare value, finished or not
    )?''', re.S | re.X)


@dataclass(frozen=True, slots=True)
class CutOffMessage:
    """A flat message that arrived without its end: what could still be read."""

    values: dict[str, object]
    length: int
    # What followed the last finished reading — the unfinished one, as it arrived.
    tail: str

    @property
    def reason(self) -> str:
        return (f"{CUT_OFF_REASON} at {self.length} characters: {len(self.values)} complete "
                f"values kept; it ends {self.tail[:80]!r}")


def salvage_cut_off(text: str) -> CutOffMessage | None:
    """The readings a cut-off flat message finished sending, or None.

    A gateway that builds its message in a fixed-length text field sends it
    without its end whenever the values run long (27 Dec 2026: three Plants'
    Inverters, cut at 255 characters, in daylight only — at night every value
    is "0.0" and the message fits). What arrives is not JSON, and it was
    quarantined whole: 94% of MAHAVIR's daytime Inverter messages on 26 Dec,
    every row of a report blank for hours, with fifteen complete readings in
    each message thrown away for the sake of the one that was cut.

    ⚠ **Only a reading followed by a comma is kept.** The comma is the proof
    its value was finished: a number cut short (`"PAC": 19` of `198.8`) is
    valid JSON and a wrong value, so whatever follows the last comma is never
    read, however complete it looks. ⚠ **And what follows that comma must be
    one unfinished reading and nothing else** (`_UNFINISHED_MEMBER`), or the
    message was not cut at its end at all: `{"CE": 370,091.0, "DE": 778.4}` —
    a number written with a thousands separator — parses up to its first comma
    as `CE = 370`, a wrong value that was once stored as good. A message with
    its closing brace, a trailing comma, or a bad token in the middle is
    malformed, not cut, and is refused whole. ⚠ Flat bodies only — an envelope
    cut inside its `readings` list is refused too. Nothing is inferred about
    the values that did not arrive: their Tags simply have no reading, and
    ingest lets no older value stand in for them.
    """
    body = text.strip()
    if not body.startswith("{"):
        return None
    end = len(body)
    for _ in range(_CUT_OFF_STEPS_BACK):
        cut = body.rfind(",", 0, end)
        if cut <= 0:
            return None
        try:
            found = json.loads(body[:cut] + "}")
        except json.JSONDecodeError:
            end = cut
            continue
        if not isinstance(found, dict) or not found:
            return None
        tail = body[cut + 1:].strip()
        # Not flat: a value that is itself a list or an object.
        if any(isinstance(value, dict | list) for value in found.values()):
            return None
        # Not cut at its end: what was dropped is more than one unfinished reading.
        if _UNFINISHED_MEMBER.fullmatch(tail) is None:
            return None
        return CutOffMessage(found, len(text), tail)
    return None


def normalise_payload(payload: dict[str, object]) -> tuple[dict[str, object], str | None]:
    """Reduce either published payload shape to flat {source_key: value}.

    Two shapes exist and both must work:

    * **The canonical envelope** (BACKEND_SPEC §6.2), which the contract we hand
      the client specifies::

          {"device": "INV-01", "timestamp": "...",
           "readings": [{"tag": "AC_ACTIVE_POWER", "value": "1985"}]}

    * **Flat**, which is what the client's test broker actually publishes today::

          {"VoltageRY": "11.36", "Frequency": "50.01"}

    Returns the flat values and the payload timestamp, if any.

    ⚠ The envelope's `device` field is deliberately **ignored**. The topic is the
    sole authority for origin (Guardrail 5); trusting a payload field here would
    let a mislabelled message write into another Device's history, and nothing
    downstream could detect it.
    """
    if KEPT_TEXT_KEY in payload:
        # A raw row's copy of a message that could not be read — not a reading.
        payload = {key: value for key, value in payload.items() if key != KEPT_TEXT_KEY}
    readings = payload.get("readings")
    if not isinstance(readings, list):
        return payload, None  # already flat

    flat: dict[str, object] = {}
    for item in readings:
        if not isinstance(item, dict):
            continue
        tag = item.get("tag")
        if isinstance(tag, str):
            flat[tag] = item.get("value")

    timestamp = payload.get("timestamp")
    return flat, timestamp if isinstance(timestamp, str) else None


def coerce_value(raw: object) -> float | None:
    """Coerce a published value to a float, or None if it cannot be read.

    The client's systems transmit numbers as strings — `"336"`, not `336`
    (MASTER §9.5) — so string input is the normal case, not an error. Booleans
    are accepted because status Tags legitimately arrive as JSON true/false.

    ⚠ A Digital Input arrives as the *string* `"TRUE"` / `"FALSE"` from this
    broker, not as a JSON boolean — observed on KULAR_GREEN's VCB and
    TRANSFORMER, 20 Sep 2026. Without this the VCB decodes nothing at all: all
    twelve of its signals are contacts, every one would coerce to None and be
    stored flagged unparseable, and the Device would look registered and alive
    while carrying no readable value.
    """
    if isinstance(raw, bool):
        return 1.0 if raw else 0.0
    if isinstance(raw, int | float):
        value = float(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if text.upper() == "TRUE":
            return 1.0
        if text.upper() == "FALSE":
            return 0.0
        try:
            value = float(text)
        except ValueError:
            return None
    else:
        return None
    # NaN and infinity are not storable values; they are unparseable input.
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def apply_scaling(raw_value: float, binding: TagBinding) -> float:
    """Apply the Device's own scale and offset."""
    return raw_value * binding.scale + binding.offset


def classify_quality(
    value: float | None,
    binding: TagBinding,
    *,
    now: datetime,
    source_time: datetime | None,
    expected_interval_s: int,
) -> int:
    """Classify a value per §6.4. Order matters: unparseable dominates.

    Staleness is only assessable where the publisher sends a timestamp. The
    client's test broker sends none, so this check is inert for that source and
    silence is caught by the health sweeper instead.
    """
    if value is None:
        return QUALITY_UNPARSEABLE
    if binding.valid_min is not None and value < binding.valid_min:
        return QUALITY_OUT_OF_RANGE
    if binding.valid_max is not None and value > binding.valid_max:
        return QUALITY_OUT_OF_RANGE
    if source_time is not None:
        limit = timedelta(seconds=expected_interval_s * STALE_SOURCE_TIME_MULTIPLIER)
        if now - source_time > limit:
            return QUALITY_STALE
    return QUALITY_GOOD


def inside_throttle(written_at: datetime | None, now: datetime, min_interval_s: int) -> bool:
    """Whether a Tag already has its reading for the storage window `now` is in.

    A Tag is stored at most once per `min_interval_s`, and the windows are cut
    on the clock: with 60 s, the **first reading of every clock minute** is
    kept. It was "60 s since the last one kept", which on a Device sending
    every 49 s kept every *second* message — one reading per 98 s, never one a
    minute — so a third of the rows of a one-minute report were empty and every
    coverage figure, which expects one reading per `min_interval_s`, read ~60%
    on a Plant that was sending everything (ARISHT, 27 Dec 2026). The bound on
    what is stored is unchanged: one row per Tag per window. Windows are cut on
    the epoch, as the aggregate tiers' buckets are, so a 60 s Tag has one
    reading in every one-minute bucket its Device sent anything in.

    ⚠ A Device slower than the window still leaves windows empty — nothing was
    sent in them — and two readings may now be seconds apart across a window's
    edge, where they were always `min_interval_s` apart.
    """
    if min_interval_s <= 0 or written_at is None:
        return False
    if now < written_at:
        return True
    return written_at.timestamp() // min_interval_s == now.timestamp() // min_interval_s


def decode(
    topic: str,
    payload: dict[str, object],
    resolver: DeviceResolution,
    now: datetime,
    *,
    source_time: datetime | None = None,
    last_written: dict[int, datetime] | None = None,
    last_counter_value: dict[int, float] | None = None,
    standing: dict[str, float] | None = None,
) -> DecodeResult:
    """Decode one message into Readings. No I/O; fully unit-testable.

    `last_written` and `last_counter_value` are keyed by `tag_id` for this
    Device, supplied by the caller from Redis. They are read, never mutated —
    the caller owns that state.

    Note what is *not* here: nothing reads Client, Plant, or Device from
    `payload`. Origin came from the topic before this function was called, and
    `topic` is retained only for the quarantine message.
    """
    result = DecodeResult()

    if not isinstance(payload, dict):
        result.rejection = f"payload on {topic!r} is not a JSON object"
        return result
    if not payload:
        result.rejection = f"payload on {topic!r} is empty"
        return result

    # Accept either the canonical envelope or a flat body (see normalise_payload).
    values, envelope_timestamp = normalise_payload(payload)
    if not values:
        result.rejection = f"payload on {topic!r} carried no readings"
        return result
    if source_time is None and envelope_timestamp is not None:
        with contextlib.suppress(ValueError):
            source_time = datetime.fromisoformat(envelope_timestamp)

    last_written = last_written or {}
    last_counter_value = last_counter_value or {}

    for source_key, raw in values.items():
        binding = resolver.bindings.get(source_key)
        if binding is None:
            # Published but not bound. Not an error: a Device may report more
            # than has been mapped. Surfaced so commissioning can complete the
            # bindings rather than silently losing the Tag.
            result.unmapped_keys.append(source_key)
            continue

        # Throttle before doing any further work. A Tag's min_interval_s is the
        # deliberate write rate; the broker may publish far faster.
        if inside_throttle(last_written.get(binding.tag_id), now, binding.min_interval_s):
            result.throttled_keys.append(source_key)
            continue

        coerced = coerce_value(raw)
        value = apply_scaling(coerced, binding) if coerced is not None else None
        quality = classify_quality(
            value,
            binding,
            now=now,
            source_time=source_time,
            expected_interval_s=resolver.expected_interval_s,
        )

        # A counter that decreases is either a rollover or a meter replacement.
        # Those are indistinguishable in the stream and opposite in meaning
        # (MASTER §5.4, OPEN-14), so neither is assumed: flag, never correct.
        if binding.cumulative and value is not None and NEGATIVE_DELTA_IS_SUSPECT:
            previous = last_counter_value.get(binding.tag_id)
            if previous is not None and value < previous:
                result.suspect_counters.append(source_key)

        result.readings.append(
            DecodedReading(
                device_id=resolver.device_id,
                client_id=resolver.client_id,
                plant_id=resolver.plant_id,
                tag_id=binding.tag_id,
                tag_code=binding.tag_code,
                # An unparseable value is still a row: the quality flag carries
                # the fact, and a gap in the series would hide it.
                value=value if value is not None else 0.0,
                quality=quality,
                time=now,
                source_time=source_time,
            )
        )

    derived, result.unresolved_derived = derive(
        resolver, result.readings, now, source_time=source_time,
        standing=standing, last_written=last_written,
    )
    result.readings.extend(derived)
    return result


@lru_cache(maxsize=256)
def _formula_inputs(expression: str) -> frozenset[str]:
    """The Tags a device-scope formula reads — its capacities are not Tags."""
    return referenced_names(expression) - frozenset(FORMULA_CONSTANTS)


@dataclass(frozen=True, slots=True)
class CurrentState:
    """What one message changes about a Device's current values."""

    # tag id → value: accepted, so usable by every figure and formula.
    accepted: dict[int, float]
    # tag id → what was refused and why (`domain/slots.RejectedReading`'s fields).
    rejected: dict[int, dict[str, object]]
    # Calculated Tags that could not be worked out, and refused nothing: they
    # simply have no value now (efficiency 0 at night).
    cleared: tuple[int, ...]


def current_state(
    readings: list[DecodedReading],
    unresolved: dict[int, str | None],
    resolver: DeviceResolution,
) -> CurrentState:
    """Split a message's readings into what may stand as a current value and
    what may not (Guardrail 33).

    Every reading is still stored, flagged or not — this decides only what the
    screens and the formulas may treat as the Tag's value *now*. A refused
    reading carries what arrived, the payload key it came under and the range
    it was judged against, which is what lets somebody tell the equipment's
    fault from a wrong mapping from a bug of ours.
    """
    bindings = {b.tag_id: b for b in resolver.bindings.values()}
    derived = {d.tag_id: d for d in resolver.derived}
    accepted: dict[int, float] = {}
    rejected: dict[int, dict[str, object]] = {}
    for reading in readings:
        if reading.quality == QUALITY_GOOD:
            accepted[reading.tag_id] = reading.value
            continue
        binding = bindings.get(reading.tag_id)
        formula = derived.get(reading.tag_id)
        rejected[reading.tag_id] = {
            # An unreadable value is stored as 0.0 for the row's sake; it did
            # not *arrive* as 0, and is not shown as though it had.
            "value": None if reading.quality == QUALITY_UNPARSEABLE else reading.value,
            "quality": reading.quality,
            "source_key": binding.source_key if binding else None,
            "valid_min": binding.valid_min if binding else formula.valid_min if formula else None,
            "valid_max": binding.valid_max if binding else formula.valid_max if formula else None,
            "because": None,
        }
    cleared: list[int] = []
    for tag_id, because in unresolved.items():
        if because is None:
            cleared.append(tag_id)
            continue
        formula = derived.get(tag_id)
        rejected[tag_id] = {
            "value": None, "quality": None, "source_key": None,
            "valid_min": formula.valid_min if formula else None,
            "valid_max": formula.valid_max if formula else None,
            "because": because,
        }
    return CurrentState(accepted=accepted, rejected=rejected, cleared=tuple(cleared))


def derive(
    resolver: DeviceResolution,
    readings: list[DecodedReading],
    now: datetime,
    *,
    source_time: datetime | None = None,
    standing: dict[str, float] | None = None,
    last_written: dict[int, datetime] | None = None,
) -> tuple[list[DecodedReading], dict[int, str | None]]:
    """Compute this Device's calculated Tags from what it just published.

    `standing` is the Device's last known value per Tag code, so a formula whose
    inputs arrive in *different* messages still resolves — the client's broker
    splits voltages and power across separate topics, and requiring every input
    in one payload would mean AVG VOLTAGE never computed at all.

    A published value always beats a computed one: if this Device genuinely
    transmits AVG VOLTAGE, `evaluate_all` leaves it alone. That is what makes
    this safe to run for every Device without a per-Device switch.

    **A refused input is never used** — not as sent, and not as the value it
    had before. UNIT1's Inverter sends an efficiency of -1 for "not available";
    flagged in its own message, it still reached `AC_ACTIVE_POWER / (EFF/100)`
    from the standing values, and DC Power read -49,410 kW on the dashboard
    as though it were a reading (22 Oct 2026). A formula that cannot be worked
    out while one of its inputs arrived is returned beside the readings, with
    the refused input that stopped it, so its old value can be withdrawn
    rather than left standing.
    """
    if not resolver.derived:
        return [], {}

    refused = {r.tag_code for r in readings if r.quality != QUALITY_GOOD}
    values: dict[str, float] = {
        code: value for code, value in (standing or {}).items() if code not in refused
    }
    values.update(resolver.constants)
    # This message wins over anything standing: it is the newer measurement.
    values.update({r.tag_code: r.value for r in readings if r.quality == QUALITY_GOOD})

    computed = evaluate_all(
        [DerivedTag(d.tag_code, d.expression, "device") for d in resolver.derived],
        values,
    )
    unresolved = _unresolved(resolver.derived, computed, values, readings, refused)
    written_at_by_tag = last_written or {}
    out: list[DecodedReading] = []
    for spec in resolver.derived:
        value = computed.get(spec.tag_code)
        if value is None:
            continue
        # A computed Tag is throttled by its own min_interval_s exactly as a
        # received one is. Without this, a broker publishing every 2.8s would
        # produce a derived row per formula per message — the throttle a Device's
        # own Tags observe, silently bypassed by the values we add ourselves.
        if inside_throttle(written_at_by_tag.get(spec.tag_id), now, spec.min_interval_s):
            continue
        # Range checking applies to a computed value exactly as it does to a
        # received one. A DC POWER of 40,000 kW from a 3% efficiency reading is
        # not a measurement, and it must be stored and flagged, never dropped.
        quality = QUALITY_GOOD
        if spec.valid_min is not None and value < spec.valid_min:
            quality = QUALITY_OUT_OF_RANGE
        elif spec.valid_max is not None and value > spec.valid_max:
            quality = QUALITY_OUT_OF_RANGE
        out.append(DecodedReading(
            device_id=resolver.device_id,
            client_id=resolver.client_id,
            plant_id=resolver.plant_id,
            tag_id=spec.tag_id,
            tag_code=spec.tag_code,
            value=value,
            quality=quality,
            time=now,
            source_time=source_time,
        ))
    return out, unresolved


def _unresolved(
    derived: tuple[DerivedBinding, ...],
    computed: dict[str, float],
    known: dict[str, float],
    readings: list[DecodedReading],
    refused: set[str],
) -> dict[int, str | None]:
    """The calculated Tags this message touched but could not work out.

    Touched means one of its inputs arrived in this message: a formula over
    signals on another topic (an Inverter's strings) is not withdrawn merely
    because a message on this one said nothing about it. A formula reading
    another calculated Tag that is itself withdrawn is withdrawn too, carrying
    the same refused input, so a chain cannot leave its last link standing.
    """
    touched = {r.tag_code for r in readings}
    root: dict[str, str] = {code: code for code in refused}
    out: dict[str, str | None] = {}
    changed = True
    while changed:
        changed = False
        for spec in derived:
            code = spec.tag_code
            # Worked out, already withdrawn, or published by the Device itself.
            if code in computed or code in out or code in known:
                continue
            inputs = _formula_inputs(spec.expression)
            if not inputs & touched:
                continue
            blocking = sorted(root[name] for name in inputs if name in root)
            out[code] = blocking[0] if blocking else None
            touched.add(code)
            if blocking:
                root[code] = blocking[0]
            changed = True
    return {spec.tag_id: out[spec.tag_code] for spec in derived if spec.tag_code in out}
