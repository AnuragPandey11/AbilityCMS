"""Every Redis key pattern in the system, in one place.

BACKEND_SPEC §7. Nothing durable is stored in Redis — a full flush must cost at
most one heartbeat cycle. Everything here is either a current value that the next
message replaces, a cache that expires, or a queue that is replayed.
"""

from __future__ import annotations

from typing import Final

# Current value per Device: hash of tag_id → value, plus `_ts`. 15 minutes, long
# enough to survive a brief publisher outage without serving a stale dashboard.
LIVE_DEVICE: Final = "live:device:{device_id}"
LIVE_DEVICE_TTL_S: Final = 900
# In the same hash, `_rejected:{tag_id}` → JSON: a Tag whose latest value was
# refused, what arrived and why. Never beside the Tag's own field: one is the
# current value, the other says there is none to use. The leading underscore
# is what every reader of the hash already skips, so none can take it for a
# value (`live.parse_device_hash` is the one that reads it).
LIVE_REJECTED_FIELD_PREFIX: Final = "_rejected:"

# When a Device was last *heard*, as distinct from when a Reading was last
# *stored*. Throttling (`tags.min_interval_s`) can drop every Tag in a message,
# and a message that stores nothing must still count as the Device speaking —
# otherwise a Device publishing every 3 s on 300 s-throttled Tags is invisible
# for 57 of every 60 s and the health sweep records it as offline. Same TTL as
# the live hash: after a flush, one sweep falls back to `readings_v`.
SEEN_DEVICE: Final = "seen:device:{device_id}"
SEEN_DEVICE_TTL_S: Final = LIVE_DEVICE_TTL_S

# When each of a topic's latest messages *arrived* (epoch seconds, newest
# first) — what "how often does it send" is measured from. Written before
# throttling, for the same reason as `seen:device`: the gaps between stored rows
# measure the throttle, not the publisher. A meter sending every 30 s with every
# Tag throttled to 60 s leaves an `mqtt_raw` row every third message, and Data
# Issues told the client their meters sent every ~90 s (OASIS_2MW, 30 Oct 2026).
# Per topic, never per Device: an Inverter's string topics arrive a second
# after its own, and interleaved they read as a Device sending every second.
TOPIC_ARRIVALS: Final = "arrivals:topic:{topic}"
TOPIC_ARRIVALS_KEPT: Final = 21  # twenty gaps
TOPIC_ARRIVALS_TTL_S: Final = 2 * 3600

# The Plant KPI Device's figures for its day — start, stop, today's peak and its
# time. Kept for the day, not for the live hash's 15 minutes: each is a comparison
# against everything since the Plant's day began, and losing them to a quiet
# spell made the scheduler record a fresh "start" and a new, lower "peak" after
# every silence (measured 24 Sep 2026: six starts in one day, and a day peaking at
# 3,468 kW carried to YESTERDAY as 1,743). Two days, so a rollover the scheduler
# slept through can still be completed; rebuilt from `readings` if Redis loses it.
PLANT_KPI_DAY: Final = "plant_kpi:day:{device_id}"
PLANT_KPI_DAY_TTL_S: Final = 2 * 86_400

# Plant and Portfolio rollups. Short TTL: these are recomputed cheaply and a stale
# KPI tile is worse than a missing one.
LIVE_PLANT: Final = "live:plant:{plant_id}"
LIVE_PORTFOLIO: Final = "live:portfolio:{client_id}"
LIVE_ROLLUP_TTL_S: Final = 30

# Topic → Device resolution. Invalidated explicitly whenever a Device or binding
# changes, so the TTL is a backstop rather than the mechanism.
RESOLVE_TOPIC: Final = "resolve:topic:{topic}"
RESOLVE_TOPIC_TTL_S: Final = 300
# Published when a topic's resolution changes, so ingest drops its in-memory
# copy at once: a topic, or "*" for every topic (a Tag edit, a re-seed).
RESOLVE_INVALIDATE: Final = "resolve:invalidate"
RESOLVE_INVALIDATE_ALL: Final = "*"

# Memoised range-query responses, keyed by a hash of the query.
ANALYTICS: Final = "cache:analytics:{digest}"
ANALYTICS_TTL_S: Final = 60

# Per (rule, device) debounce state for the alarm worker.
ALARM_STATE: Final = "alarm:state:{rule_id}:{device_id}"
ALARM_STATE_TTL_S: Final = 3600

# Last write time per (device, tag), for min_interval_s throttling. TTL above
# the longest throttle window so an expired key means "write it" — and no
# shorter than a current value's own life (`LIVE_DEVICE_TTL_S`), because ingest
# reads a missing stamp as "not stored inside that time" when a cut-off message
# decides which current values to withdraw. At 600 s a value stored 11 minutes
# before a restart was withdrawn with 4 of its 15 minutes left.
THROTTLE: Final = "throttle:{device_id}:{tag_id}"
THROTTLE_TTL_S: Final = max(600, LIVE_DEVICE_TTL_S)

# Last value of a cumulative counter per (device, tag), to detect a decrease.
COUNTER: Final = "counter:{device_id}:{tag_id}"
COUNTER_TTL_S: Final = 86400

# Payload keys a Device published that no binding maps. The single most useful
# fact during commissioning — it is the difference between "this Device sends
# nothing" and "this Device sends things nobody has named yet" — and it exists
# nowhere else: an unmapped key is by definition absent from `readings`.
UNMAPPED_KEYS: Final = "unmapped:device:{device_id}"
UNMAPPED_KEYS_TTL_S: Final = 86400

# Live fan-out across API replicas. Not optional: with more than one API process,
# a WebSocket held by process A never sees a Reading received by the ingest
# worker without it.
WS_FANOUT: Final = "ws:fanout"

# The alarm worker's input. Capped so a stalled consumer cannot exhaust memory —
# alarms are latency-sensitive, and a backlog older than 100k entries is not
# worth evaluating.
STREAM_READINGS: Final = "stream:readings"
STREAM_MAXLEN: Final = 100_000
# The alarm worker's consumer group on it. Named here, not only in the worker,
# because System Health asks the group how far behind it is: the stream's own
# length counts entries already evaluated and kept for replay, up to MAXLEN.
STREAM_READINGS_GROUP: Final = "alarm-workers"

# Bumped whenever an Alarm Rule is created, edited, enabled or disabled, or
# re-seeded. The alarm worker caches each Device's rules and reloads them when
# this changes — a rule edit used to need the worker restarted, and nothing
# said so. No TTL: losing it (a Redis restart) reads as a change, which is the
# safe direction; the worker also reloads every few minutes regardless.
ALARM_RULES_VERSION: Final = "alarm_rules:version"


def live_device(device_id: int) -> str:
    return LIVE_DEVICE.format(device_id=device_id)


def seen_device(device_id: int) -> str:
    return SEEN_DEVICE.format(device_id=device_id)


def topic_arrivals(topic: str) -> str:
    return TOPIC_ARRIVALS.format(topic=topic)


def plant_kpi_day(device_id: int) -> str:
    return PLANT_KPI_DAY.format(device_id=device_id)


def live_plant(plant_id: int) -> str:
    return LIVE_PLANT.format(plant_id=plant_id)


def live_portfolio(client_id: int) -> str:
    return LIVE_PORTFOLIO.format(client_id=client_id)


def resolve_topic(topic: str) -> str:
    return RESOLVE_TOPIC.format(topic=topic)


def alarm_state(rule_id: int, device_id: int) -> str:
    return ALARM_STATE.format(rule_id=rule_id, device_id=device_id)


def throttle(device_id: int, tag_id: int) -> str:
    return THROTTLE.format(device_id=device_id, tag_id=tag_id)


def counter(device_id: int, tag_id: int) -> str:
    return COUNTER.format(device_id=device_id, tag_id=tag_id)


def analytics(digest: str) -> str:
    return ANALYTICS.format(digest=digest)


def unmapped_keys(device_id: int) -> str:
    return UNMAPPED_KEYS.format(device_id=device_id)

# Each long-running process's heartbeat: a JSON document it rewrites every
# HEARTBEAT_INTERVAL_S — alive, last unit of work completed, last write, last
# error (`cache/heartbeat.py`). Kept a week rather than expiring with the beat,
# so a process that died says *when* it last spoke instead of vanishing from
# the page. Losing Redis loses only this, and the next beat restores it.
# One Plant's open Data Issue counts, as the navigation badge needs them.
# Per Plant and per audience — a platform administrator also sees unregistered
# topics — and never per User: what a Plant's issues are does not depend on who
# asks, and the Plants listed are still the caller's own, read through RLS
# before any key is (docs/CAPACITY_AND_DEPLOYMENT.md §4.11).
DATA_ISSUE_COUNTS: Final = "data_issues:counts:{plant_id}:{audience}"
DATA_ISSUE_COUNTS_TTL_S: Final = 120

HEARTBEAT: Final = "heartbeat:{process}"
# Every running copy of a process (field: host:pid, value: its heartbeat), so
# two copies — a rolling deploy, or a standby in another availability zone — no
# longer overwrite each other and leave System Health showing one
# (docs/CAPACITY_AND_DEPLOYMENT.md §4.7). A hash, read with one HGETALL: one key
# per copy had to be found with SCAN, which walks the whole keyspace and took
# 0.5 s for a header asked every few seconds once 1,200 Devices' keys were in
# Redis. `HEARTBEAT` is the single-key form from before 9 Oct 2026, still read.
HEARTBEAT_INSTANCES: Final = "heartbeats:{process}"
HEARTBEAT_TTL_S: Final = 7 * 86_400
