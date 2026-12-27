"""Ingest's round trips per message (docs/CAPACITY_AND_DEPLOYMENT.md §4.5).

About fifteen network round trips per message capped ingest at ~31 messages/s
across availability zones, against the 95/s fifty Plants publish. These pin
what replaced them: a cached topic never opens a database session; per-Device
state comes from memory after the first message; everything a message changes
in Redis goes in one pipeline; and a failed write changes nothing, so the
retry decides exactly the same again. No Redis or database here.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from solarcms.cache import keys
from solarcms.config import get_settings
from solarcms.domain.decoding import DerivedBinding, DeviceResolution, TagBinding
from solarcms.logging import RepeatGate
from solarcms.workers import ingest as ingest_module
from solarcms.workers.delivery import RedeliveryFilter
from solarcms.workers.ingest import Batch, DeviceMemory, IngestWorker
from tests.unit.test_ingest_flush import FakeHeartbeat

RESOLUTION = DeviceResolution(
    device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
    bindings={
        "PAC": TagBinding(source_key="PAC", tag_id=10, tag_code="AC_ACTIVE_POWER"),
        "TE": TagBinding(source_key="TE", tag_id=11, tag_code="ENERGY_TOTAL", cumulative=True),
    },
)


class Calls:
    def __init__(self) -> None:
        self.sessions = 0
        self.redis_reads = 0
        self.pipelines: list[dict[str, Any]] = []
        self.fail_next_write = False
        self.arrivals: list[dict[str, list[datetime]]] = []
        self.fail_arrivals = False


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch) -> tuple[IngestWorker, Calls]:
    calls = Calls()

    async def cached(_topic: str) -> DeviceResolution:
        calls.redis_reads += 1
        return RESOLUTION

    @asynccontextmanager
    async def session(*_a: Any, **_k: Any):  # type: ignore[no-untyped-def]
        calls.sessions += 1
        yield None

    async def read_state(*_a: Any, **_k: Any) -> dict[Any, Any]:
        calls.redis_reads += 1
        return {}

    async def write_state(**kwargs: Any) -> None:
        if calls.fail_next_write:
            calls.fail_next_write = False
            raise ConnectionError("redis went away")
        calls.pipelines.append(kwargs)

    async def record_arrivals(arrivals: dict[str, list[datetime]]) -> None:
        if calls.fail_arrivals:
            raise ConnectionError("redis went away")
        calls.arrivals.append({topic: list(times) for topic, times in arrivals.items()})

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    monkeypatch.setattr(ingest_module.live, "record_topic_arrivals", record_arrivals)
    monkeypatch.setattr(ingest_module, "scoped_session", session)
    monkeypatch.setattr(ingest_module.live, "read_current_values", read_state)
    monkeypatch.setattr(ingest_module.live, "read_throttle_state", read_state)
    monkeypatch.setattr(ingest_module.live, "read_counter_values", read_state)
    monkeypatch.setattr(ingest_module.live, "write_message_state", write_state)

    w = IngestWorker.__new__(IngestWorker)
    w.settings = get_settings()
    w.batch = Batch()
    w._flush_lock = asyncio.Lock()
    w._stopping = asyncio.Event()
    w._seq = 0
    w.patterns = []
    w.stats = {k: 0 for k in ("received", "stored", "quarantined", "throttled", "unmapped",
                              "suspect_counters", "flushes", "acknowledged",
                              "resends_skipped", "retries", "cut_off")}
    w.heartbeat = FakeHeartbeat()  # type: ignore[assignment]
    w.heartbeat.extra["messages"] = 0
    w._mqtt = None
    w._generation = 1
    w._redelivery = RedeliveryFilter()
    w._stream_backlog = []
    w._topics = {}
    w._devices = {}
    w._seen = {}
    w._arrivals = {}
    w._repeats = RepeatGate(3600)
    return w, calls


def message(power: float, energy: float) -> bytes:
    return json.dumps({"PAC": power, "TE": energy}).encode()


async def test_a_cached_topic_never_opens_a_database_session(worker: Any) -> None:
    w, calls = worker
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    await w.handle("scms/v1/C/P/M/INV1", message(11, 101))
    assert calls.sessions == 0


async def test_device_state_is_read_from_redis_once_then_held(worker: Any) -> None:
    w, calls = worker
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    first = calls.redis_reads
    await w.handle("scms/v1/C/P/M/INV1", message(11, 101))
    assert calls.redis_reads == first, "the second message read Redis again"


async def test_one_pipeline_per_message_with_only_what_is_read_back(worker: Any) -> None:
    w, calls = worker
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    [written] = calls.pipelines
    assert written["current"] == {10: 10.0, 11: 100.0}
    assert written["counters"] == {11: 100.0}, "only registers are read back as counters"
    assert sorted(written["throttled_now"]) == [10, 11]


async def test_a_failed_write_changes_nothing_so_the_retry_decides_the_same(
        worker: Any) -> None:
    w, calls = worker
    calls.fail_next_write = True
    with pytest.raises(ConnectionError):
        await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    assert w.batch.readings == []
    assert w._devices[7].throttle == {}, "throttle advanced although nothing was written"
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    assert len(w.batch.readings) == 2


async def test_last_heard_is_written_with_the_next_tick(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w, _calls = worker
    touched: list[dict[int, datetime]] = []

    async def touch(seen: dict[int, datetime]) -> None:
        touched.append(dict(seen))

    monkeypatch.setattr(ingest_module.live, "touch_devices_seen", touch)
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    assert touched == []
    await w._write_seen()
    assert list(touched[0]) == [7]
    await w._write_seen()
    assert len(touched) == 1, "nothing new was heard, so nothing is written"


async def test_a_message_the_throttle_stores_nothing_from_still_counts_as_an_arrival(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # OASIS_2MW's meters, 30 Oct 2026: sent every 30 s, every Tag throttled to
    # 60 s, so only every third message left a raw row — and the gaps between
    # raw rows were reported as the meter sending every ~90 s.
    w, calls = worker
    throttled = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={"P": TagBinding(source_key="P", tag_id=10, tag_code="AC_ACTIVE_POWER",
                                  min_interval_s=60)},
    )

    async def cached(_topic: str) -> DeviceResolution:
        return throttled

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    topic = "scms/v1/C/P/M/MFM"
    await w.handle(topic, json.dumps({"P": 1.0}).encode())
    await w.handle(topic, json.dumps({"P": 2.0}).encode())
    assert len(w.batch.raw) == 1, "the second message is inside the throttle"
    await w._write_seen()
    [written] = calls.arrivals
    assert len(written[topic]) == 2, "both messages arrived"
    await w._write_seen()
    assert len(calls.arrivals) == 1, "nothing new arrived, so nothing is written"


async def test_arrivals_not_written_are_kept_for_the_next_tick_and_bounded(
        worker: Any) -> None:
    w, calls = worker
    topic = "scms/v1/C/P/M/INV1"
    base = datetime(2026, 10, 30, 12, tzinfo=UTC)
    sent = [base.replace(second=s) for s in range(keys.TOPIC_ARRIVALS_KEPT + 5)]
    w._arrivals = {topic: list(sent)}
    calls.fail_arrivals = True
    await w._write_seen()
    assert w._arrivals[topic] == sent[-keys.TOPIC_ARRIVALS_KEPT:], "the newest are kept"
    calls.fail_arrivals = False
    await w._write_seen()
    assert calls.arrivals == [{topic: sent[-keys.TOPIC_ARRIVALS_KEPT:]}]
    assert w._arrivals == {}


async def test_an_announced_change_drops_the_remembered_resolution(worker: Any) -> None:
    w, calls = worker
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    reads = calls.redis_reads
    w.forget_resolution("scms/v1/C/P/M/INV1")
    await w.handle("scms/v1/C/P/M/INV1", message(11, 101))
    assert calls.redis_reads == reads + 1
    w.forget_resolution(keys.RESOLVE_INVALIDATE_ALL)
    assert w._topics == {}


def test_memory_holds_what_redis_held() -> None:
    memory = DeviceMemory(throttle={1: datetime.now(UTC)}, counters={2: 5.0}, current={3: 1.0})
    assert memory.counters[2] == 5.0


async def test_a_refused_reading_is_written_as_a_refusal_not_a_value(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # UNIT1's Inverter sends an efficiency of -1 (22 Oct 2026). It is stored and
    # throttled like any reading; it is not the Tag's current value, and the
    # accepted value from before it does not stay standing in its place.
    w, calls = worker
    ranged = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={"EFF": TagBinding(source_key="EFF", tag_id=12, tag_code="INVERTER_EFFICIENCY",
                                    valid_min=0.0, valid_max=100.0)},
    )

    async def cached(_topic: str) -> DeviceResolution:
        return ranged

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    await w.handle("scms/v1/C/P/M/INV1", json.dumps({"EFF": 98.5}).encode())
    assert w._devices[7].current == {12: 98.5}
    await w.handle("scms/v1/C/P/M/INV1", json.dumps({"EFF": -1}).encode())
    written = calls.pipelines[-1]
    assert written["current"] == {}
    assert written["rejected"][12]["value"] == -1.0
    assert written["rejected"][12]["source_key"] == "EFF"
    assert written["throttled_now"] == [12]
    assert w._devices[7].current == {}, "98.5 is not the efficiency now"
    assert len(w.batch.readings) == 2, "both are stored"


# ── A message that arrives without its end (27 Dec 2026) ─────────────────────
#
# A gateway building its message in a 255-character text field sent it cut off
# whenever the values ran long: in daylight, every Inverter message. It was not
# JSON, so the whole message was quarantined — and its text thrown away.

CUT_OFF = b'{"PAC": "198.8", "TE": "370091.0", "VRY": "804.0", "VYB": "80'


async def test_a_cut_off_message_keeps_the_readings_it_finished(worker: Any) -> None:
    w, calls = worker
    await w.handle("scms/v1/C/P/M/INV1", CUT_OFF)
    assert sorted((row[3], row[4]) for row in w.batch.readings) == [(10, 198.8), (11, 370091.0)]
    [written] = calls.pipelines
    assert written["current"] == {10: 198.8, 11: 370091.0}
    assert w.stats["quarantined"] == 0 and w.stats["cut_off"] == 1


async def test_its_raw_row_says_it_was_cut_and_keeps_what_arrived(worker: Any) -> None:
    w, _calls = worker
    await w.handle("scms/v1/C/P/M/INV1", CUT_OFF)
    [(_at, _topic, _seq, payload, _client, device_id, quarantined, reason)] = w.batch.raw
    assert not quarantined and device_id == 7
    # The finished readings, and nothing of the unfinished one...
    assert json.loads(payload) == {"PAC": "198.8", "TE": "370091.0", "VRY": "804.0"}
    # ...which is kept, as it arrived, in the reason.
    assert reason.startswith("message cut off at 61 characters: 3 complete values kept")
    assert '"VYB": "80' in reason


async def test_a_cut_off_message_with_nothing_new_to_store_is_still_recorded(
        worker: Any) -> None:
    w, _calls = worker
    await w.handle("scms/v1/C/P/M/INV1", CUT_OFF)
    w.batch.raw.clear()
    # Seconds later, in the same clock minute: every reading is throttled.
    await w.handle("scms/v1/C/P/M/INV1", CUT_OFF)
    assert len(w.batch.raw) == 1 and w.batch.raw[0][7].startswith("message cut off")


async def test_an_unreadable_message_is_quarantined_with_its_text(worker: Any) -> None:
    w, _calls = worker
    await w.handle("scms/v1/C/P/M/INV1", b"\x00garbage, not a message")
    [(_at, _topic, _seq, payload, _client, _device, quarantined, reason)] = w.batch.raw
    assert quarantined and reason.startswith("undecodable payload")
    # Kept as it arrived — but for the NUL, which Postgres refuses in a raw
    # row, and which would fail the whole batch it was written in.
    assert json.loads(payload) == {"_payload": "\ufffdgarbage, not a message"}
    assert "\\u0000" not in payload and "\x00" not in reason
    assert w.batch.readings == []


async def test_a_readable_message_carrying_an_escaped_nul_is_still_storable(
        worker: Any) -> None:
    w, _calls = worker
    await w.handle("scms/v1/C/P/M/INV1", b'{"PAC": 10, "NOTE": "a\\u0000b"}')
    [row] = w.batch.raw
    assert "\\u0000" not in row[3] and json.loads(row[3])["PAC"] == 10


# ── What a cut-off message must not do (the review of 27 Dec 2026) ───────────

PHASES = DeviceResolution(
    device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
    bindings={
        "VBR": TagBinding(source_key="VBR", tag_id=1, tag_code="AC_VOLTAGE_BR"),
        "VRY": TagBinding(source_key="VRY", tag_id=2, tag_code="AC_VOLTAGE_RY"),
        "VYB": TagBinding(source_key="VYB", tag_id=3, tag_code="AC_VOLTAGE_YB"),
    },
    derived=(DerivedBinding(
        tag_id=4, tag_code="AC_VOLTAGE_AVG",
        expression="(AC_VOLTAGE_RY + AC_VOLTAGE_YB + AC_VOLTAGE_BR) / 3"),),
)


def _phases(worker: Any, monkeypatch: pytest.MonkeyPatch) -> tuple[IngestWorker, Calls]:
    w, calls = worker

    async def cached(_topic: str) -> DeviceResolution:
        return PHASES

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    return w, calls


async def test_a_cut_message_never_works_a_formula_out_from_last_nights_value(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # MAHAVIR: the night's whole message leaves VYB = 0.0 standing; the day's
    # message is cut inside VYB. Filled in from the night, the three-phase
    # average was stored as 534.8 V, good, every minute of daylight.
    w, calls = _phases(worker, monkeypatch)
    await w.handle("t", b'{"VBR": "0.0", "VRY": "0.0", "VYB": "0.0"}')
    w.batch.readings.clear()
    w._devices[7].throttle.clear()        # the next clock minute
    await w.handle("t", b'{"VBR": "800.5", "VRY": "804.0", "VYB": "80')
    stored = {row[3]: row[4] for row in w.batch.readings}
    assert stored == {1: 800.5, 2: 804.0}, "a formula was worked out from an older value"
    # ...and the average the night left standing is withdrawn, not left as now.
    assert 4 in calls.pipelines[-1]["cleared"]
    assert 4 not in w._devices[7].current


async def test_a_whole_message_still_works_its_formulas_out(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w, _calls = _phases(worker, monkeypatch)
    await w.handle("t", b'{"VBR": "800.5", "VRY": "804.0", "VYB": "802.1"}')
    stored = {row[3]: row[4] for row in w.batch.readings}
    assert stored[4] == pytest.approx((800.5 + 804.0 + 802.1) / 3)


async def test_a_cut_message_withdraws_values_nothing_has_refreshed_in_a_quarter_hour(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Every cut message renews the Device's current values for 15 minutes,
    # including last night's value of the reading it never finishes — which the
    # dashboard would show as now, all day.
    w, calls = _phases(worker, monkeypatch)
    await w.handle("t", b'{"VBR": "0.0", "VRY": "0.0", "VYB": "0.0"}')
    memory = w._devices[7]
    long_ago = datetime.now(UTC) - timedelta(hours=6)
    memory.throttle.update({1: long_ago, 2: long_ago, 3: long_ago, 4: long_ago})
    await w.handle("t", b'{"VBR": "800.5", "VRY": "804.0", "VYB": "80')
    assert 3 in calls.pipelines[-1]["cleared"], "last night's VYB still stands as now"
    assert memory.current == {1: 800.5, 2: 804.0}


async def test_a_cut_message_leaves_a_value_refreshed_minutes_ago_alone(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # A reading that arrives on another topic of the Device, or in the last
    # whole message a few minutes back, is not stale.
    w, calls = _phases(worker, monkeypatch)
    await w.handle("t", b'{"VBR": "799.0", "VRY": "801.0", "VYB": "800.0"}')
    w._devices[7].throttle.clear()
    w._devices[7].throttle[3] = datetime.now(UTC) - timedelta(minutes=3)
    await w.handle("t", b'{"VBR": "800.5", "VRY": "804.0", "VYB": "80')
    assert 3 not in calls.pipelines[-1]["cleared"]
    assert w._devices[7].current[3] == 800.0


async def test_a_whole_message_withdraws_nothing_for_being_old(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Unchanged for whole messages: a key that stops arriving keeps its last
    # value, and Data Issues names it.
    w, calls = _phases(worker, monkeypatch)
    await w.handle("t", b'{"VBR": "0.0", "VRY": "0.0", "VYB": "0.0"}')
    long_ago = datetime.now(UTC) - timedelta(hours=6)
    w._devices[7].throttle.update({1: long_ago, 2: long_ago, 3: long_ago, 4: long_ago})
    await w.handle("t", b'{"VBR": "800.5", "VRY": "804.0"}')
    assert 3 not in calls.pipelines[-1]["cleared"]


async def test_an_unthrottled_tags_alarm_entries_carry_no_window(worker: Any) -> None:
    w, _calls = worker
    await w.handle("scms/v1/C/P/M/INV1", message(10, 100))
    assert {entry["window_s"] for entry in w.batch.stream_entries} == {0}


async def test_a_cut_message_carrying_every_input_still_works_its_formula_out(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Where the cut falls moves with the values' lengths. A message cut after
    # all three phases must give their average — and when two of them are
    # passed over as already kept this minute, from what was kept seconds ago.
    throttled = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={key: TagBinding(source_key=key, tag_id=tag_id, tag_code=code,
                                  min_interval_s=60)
                  for key, tag_id, code in (("VBR", 1, "AC_VOLTAGE_BR"),
                                            ("VRY", 2, "AC_VOLTAGE_RY"),
                                            ("VYB", 3, "AC_VOLTAGE_YB"))},
        derived=PHASES.derived)

    async def cached(_topic: str) -> DeviceResolution:
        return throttled

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    w, calls = worker
    # Cut inside VBR: VRY and VYB kept, no average.
    await w.handle("t", b'{"VRY": "804.0", "VYB": "802.0", "VBR": "80')
    assert 4 not in w._devices[7].current
    # Seconds later, cut after all three: VRY and VYB are inside their window.
    memory = w._devices[7]
    for tag_id in (2, 3):
        memory.throttle[tag_id] = datetime.now(UTC)
    await w.handle("t", b'{"VRY": "804.0", "VYB": "802.0", "VBR": "800.5", "PAC": "19')
    assert memory.current[4] == pytest.approx((804.0 + 802.0 + 800.5) / 3)
    assert 4 not in calls.pipelines[-1]["cleared"]


async def test_a_value_rejected_by_a_cut_message_is_not_also_withdrawn(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # Rejected and cleared at once, the screen dropped the "rejected" mark.
    ranged = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={"PAC": TagBinding(source_key="PAC", tag_id=10, tag_code="AC_ACTIVE_POWER"),
                  "EFF": TagBinding(source_key="EFF", tag_id=11,
                                    tag_code="INVERTER_EFFICIENCY", valid_min=0, valid_max=100),
                  "TM": TagBinding(source_key="TM", tag_id=12, tag_code="MODULE_TEMPERATURE")})

    async def cached(_topic: str) -> DeviceResolution:
        return ranged

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    w, calls = worker
    await w.handle("t", b'{"PAC": "0.0", "EFF": "0.0", "TM": "20.0"}')
    w._devices[7].throttle.clear()
    await w.handle("t", b'{"PAC": "198.8", "EFF": "-1", "TM')
    written = calls.pipelines[-1]
    assert 11 in written["rejected"] and 11 not in written["cleared"]
    assert 12 in written["cleared"]          # no stamp: not stored in a quarter-hour


async def test_a_tag_kept_too_rarely_to_judge_is_never_withdrawn_for_being_old(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    slow = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={"PAC": TagBinding(source_key="PAC", tag_id=10, tag_code="AC_ACTIVE_POWER"),
                  "SN": TagBinding(source_key="SN", tag_id=13, tag_code="SERIAL",
                                   min_interval_s=3600)})

    async def cached(_topic: str) -> DeviceResolution:
        return slow

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    w, calls = worker
    await w.handle("t", b'{"PAC": "0.0", "SN": "7"}')
    w._devices[7].throttle[13] = datetime.now(UTC) - timedelta(minutes=40)
    await w.handle("t", b'{"PAC": "198.8", "XX": "1')
    assert 13 not in calls.pipelines[-1]["cleared"]


async def test_a_throttled_tags_alarm_entries_carry_its_window(
        worker: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    throttled = DeviceResolution(
        device_id=7, client_id=1, plant_id=2, expected_interval_s=30,
        bindings={"PAC": TagBinding(source_key="PAC", tag_id=10, tag_code="AC_ACTIVE_POWER",
                                    min_interval_s=60)})

    async def cached(_topic: str) -> DeviceResolution:
        return throttled

    monkeypatch.setattr(ingest_module, "resolve_cached", cached)
    w, _calls = worker
    await w.handle("t", b'{"PAC": 10}')
    assert [entry["window_s"] for entry in w.batch.stream_entries] == [60]
