"""A custom report leaves no cell empty where something can be said — against
a real database, through the API role and the aggregate views.

Three rules (the user's decision, 27 Dec 2026), each of which changes the
report's SQL or what it does with the rows:

* a reading stored less often than the rows repeats its latest value, for up to
  five times its usual spacing, and no longer;
* a value that arrived and was rejected is shown, marked, where its row has
  nothing accepted — and the mark travels with it while it is repeated;
* a meter's energy today keeps its running total through a row whose only step
  was refused.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import text

from solarcms.api.auth import hash_password
from solarcms.db.rls import SecurityContext
from solarcms.db.session import scoped_session
from solarcms.domain.assumptions import QUALITY_OUT_OF_RANGE, QUALITY_UNPARSEABLE
from tests.conftest import requires_db
from tests.integration.access import grant_admin_tabs

pytestmark = [pytest.mark.asyncio, requires_db]

PASSWORD = "FillPass!123"


def _app():  # type: ignore[no-untyped-def]
    from solarcms.api.main import create_app
    return create_app()


def _start() -> datetime:
    """A whole five minutes, about an hour ago — recent enough that every tier
    still reads it from the rows themselves."""
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    start = now - timedelta(minutes=now.minute % 5 + 60)
    # The Plant's clock is UTC and energy today starts again at its midnight:
    # the half hour of readings must sit inside one day, whenever this runs.
    if (start + timedelta(minutes=30)).date() != start.date():
        start -= timedelta(minutes=40)
    return start


async def _plant() -> dict[str, Any]:
    """A Client, its admin, an Inverter sending every 49 s and a meter."""
    suffix = uuid.uuid4().hex[:8]
    start = _start()
    async with scoped_session(SecurityContext.platform(0), role=None) as s:
        client_id = (await s.execute(text("""
            INSERT INTO clients (code, name, status) VALUES (:c, 'Fill', 'active') RETURNING id
        """), {"c": f"fill-{suffix}"})).scalar_one()
        plant_id = (await s.execute(text("""
            INSERT INTO plants (client_id, code, name, status, timezone, ac_capacity_kw)
            VALUES (:c, :code, 'Fill Plant', 'active', 'UTC', 1000) RETURNING id
        """), {"c": client_id, "code": f"F-{suffix}"})).scalar_one()
        email = f"fill-{suffix}@test.local"
        user_id = (await s.execute(text("""
            INSERT INTO users (email, password_hash, full_name) VALUES (:e, :h, 'Fill')
            RETURNING id
        """), {"e": email, "h": hash_password(PASSWORD)})).scalar_one()
        await s.execute(text("""
            INSERT INTO memberships (user_id, client_id, role_id)
            SELECT :u, :c, id FROM roles WHERE code = 'admin'
        """), {"u": user_id, "c": client_id})
        await grant_admin_tabs(s)

        devices: dict[str, int] = {}
        tags: dict[str, int] = {}
        for code, type_code, bound in (
            ("INVERTER_1", "INVERTER", ("AC_ACTIVE_POWER", "INVERTER_EFFICIENCY")),
            ("SOLAR_MFM", "MFM", ("ENERGY_EXPORT_TOTAL",)),
        ):
            model_id = (await s.execute(text("""
                INSERT INTO device_models (device_type_id, manufacturer, model_code)
                SELECT id, 'Fill', :m FROM device_types WHERE code = :t RETURNING id
            """), {"m": f"fill-{suffix}-{type_code}", "t": type_code})).scalar_one()
            devices[code] = (await s.execute(text("""
                INSERT INTO devices (client_id, plant_id, device_model_id, code, name,
                                     expected_interval_s)
                VALUES (:c, :p, :m, :code, :name, 49) RETURNING id
            """), {"c": client_id, "p": plant_id, "m": model_id, "code": code,
                   "name": code})).scalar_one()
            for tag_code in bound:
                tags[tag_code] = (await s.execute(text(
                    "SELECT id FROM tags WHERE code = :t"), {"t": tag_code})).scalar_one()
                await s.execute(text("""
                    INSERT INTO device_tag_bindings (client_id, device_id, tag_id, source_key,
                                                     scale, value_offset, enabled)
                    VALUES (:c, :d, :t, :k, 1.0, 0.0, true)
                """), {"c": client_id, "d": devices[code], "t": tags[tag_code],
                       "k": tag_code})

        def at(minutes: int, seconds: int = 0) -> datetime:
            return start + timedelta(minutes=minutes, seconds=seconds)

        rows: list[dict[str, Any]] = []
        # Power, kept every 98 s as "60 s since the last" kept it: minutes 0, 1,
        # 3, 4 and 6 hold a reading, 2 and 5 hold none. Then a real silence.
        for index, (minute, second) in enumerate(((0, 10), (1, 48), (3, 26), (4, 54), (6, 32))):
            rows.append({"t": at(minute, second), "d": devices["INVERTER_1"],
                         "tag": tags["AC_ACTIVE_POWER"], "v": 100.0 + index, "q": 0})
        rows.append({"t": at(20, 5), "d": devices["INVERTER_1"],
                     "tag": tags["AC_ACTIVE_POWER"], "v": 150.0, "q": 0})
        # Efficiency: the Inverter's "not available", rejected, twice — then nothing.
        for minute, second in ((0, 10), (1, 48)):
            rows.append({"t": at(minute, second), "d": devices["INVERTER_1"],
                         "tag": tags["INVERTER_EFFICIENCY"], "v": -1.0,
                         "q": QUALITY_OUT_OF_RANGE})
        # ...and later one that could not be read at all: what is stored for
        # it never arrived, and must never be shown as a value.
        rows.append({"t": at(22, 10), "d": devices["INVERTER_1"],
                     "tag": tags["INVERTER_EFFICIENCY"], "v": 0.0,
                     "q": QUALITY_UNPARSEABLE})
        # The meter's lifetime register: 40 kWh, then a jump no Plant could
        # make (the gateway changed its scale), then 40 kWh more.
        for minute, value in ((1, 1000.0), (7, 1040.0), (12, 9_000_000.0), (17, 9_000_040.0)):
            rows.append({"t": at(minute), "d": devices["SOLAR_MFM"],
                         "tag": tags["ENERGY_EXPORT_TOTAL"], "v": value, "q": 0})
        await s.execute(text("""
            INSERT INTO readings (time, client_id, device_id, tag_id, value, quality)
            VALUES (:t, :c, :d, :tag, :v, :q)
        """), [{**row, "c": client_id} for row in rows])
    # Other tests' refreshes have moved the tiers' watermarks past these rows.
    async with scoped_session(SecurityContext.platform(0), role=None) as s:
        await s.execute(text("COMMIT"))
        for view in ("agg_1m", "agg_15m"):
            await s.execute(text(f"CALL refresh_continuous_aggregate('{view}', NULL, NULL)"))
    return {"email": email, "plant_id": plant_id, "devices": devices, "start": start}


async def _login(email: str) -> httpx.AsyncClient:
    async with httpx.AsyncClient(transport=ASGITransport(app=_app()),
                                 base_url="http://test") as opener:
        login = await opener.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return httpx.AsyncClient(transport=ASGITransport(app=_app()), base_url="http://test",
                             headers={"Authorization": f"Bearer {login.json()['access_token']}"})


async def _report(setup: dict[str, Any], series: list[dict[str, Any]], interval: int,
                  aggregation: str = "auto", *, marks: bool = True,
                  ) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    """The report over the day(s) the readings are in, and its rows keyed by
    minutes after the first reading's five-minute start."""
    start: datetime = setup["start"]
    body = {
        "plant_ids": [setup["plant_id"]], "series": series, "interval_minutes": interval,
        "aggregation": aggregation, "period": "custom",
        "from_date": start.date().isoformat(),
        "to_date": (start + timedelta(minutes=30)).date().isoformat(),
    }
    async with await _login(setup["email"]) as http:
        # `marks`: what a screen that draws the rejected list sends.
        response = await http.post(
            "/reports/custom/table", json=body, params={"marks": "true"} if marks else None)
    assert response.status_code == 200, response.text
    table = response.json()
    rows = {}
    for index, row in enumerate(table["rows"]):
        minutes = (datetime.fromisoformat(row["time"]) - start) / timedelta(minutes=1)
        if 0 <= minutes < 30:
            rows[int(minutes)] = {**row, "_index": index}
    return table, rows


class TestNoCellLeftEmpty:
    async def test_a_reading_stored_every_98s_fills_every_minute(self) -> None:
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "AC_ACTIVE_POWER"}], 1)
        power = [rows[m]["c0"] for m in range(7)]
        #                0      1      2*     3      4      5*     6     (* repeated)
        assert power == [100.0, 101.0, 101.0, 102.0, 103.0, 103.0, 104.0]
        assert any("repeat the reading before them" in note for note in table["notes"])

    async def test_a_silence_longer_than_the_hold_is_still_empty(self) -> None:
        # The Device sends every 49 s and a reading is kept once a minute, so
        # its value stands for five minutes — and the outage after that shows.
        setup = await _plant()
        _table, rows = await _report(setup, [
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "AC_ACTIVE_POWER"}], 1)
        assert [rows[m]["c0"] for m in range(7, 12)] == [104.0] * 5
        assert [rows[m]["c0"] for m in range(12, 20)] == [None] * 8
        assert rows[20]["c0"] == 150.0

    async def test_a_rejected_value_is_shown_marked_and_keeps_its_mark_while_repeated(
        self,
    ) -> None:
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "INVERTER_EFFICIENCY"}], 1)
        marked = {mark["row"] for mark in table["rejected"]}
        # Arrived at minutes 0 and 1; repeated for five minutes after; then nothing.
        assert [rows[m]["c0"] for m in range(7)] == [-1.0] * 7
        assert all(rows[m]["_index"] in marked for m in range(7))
        assert rows[7]["c0"] is None and rows[7]["_index"] not in marked
        assert any("marked *" in note for note in table["notes"])

    async def test_energy_today_keeps_its_total_through_a_refused_step(self) -> None:
        # ARISHT UNIT2, 24 Dec 2026, in miniature: the row whose only step was
        # the impossible one was empty, and read as lost data.
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["SOLAR_MFM"], "tag_code": "ENERGY_EXPORT_TODAY"}], 5)
        assert [rows[m]["c0"] for m in (0, 5, 10, 15)] == [0.0, 40.0, 40.0, 80.0]
        assert table["rejected"] == []
        assert any("keeps the total reached before it" in note for note in table["notes"])

    async def test_the_refused_step_is_the_rows_change_marked_and_in_no_total(self) -> None:
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["SOLAR_MFM"], "tag_code": "ENERGY_EXPORT_TODAY"}],
            5, aggregation="change")
        assert [rows[m]["c0"] for m in (0, 5, 15)] == [0.0, 40.0, 40.0]
        assert rows[10]["c0"] == pytest.approx(9_000_000.0 - 1040.0)
        assert {mark["row"] for mark in table["rejected"]} == {rows[10]["_index"]}

    async def test_an_unreadable_reading_is_never_shown_as_a_value(self) -> None:
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "INVERTER_EFFICIENCY"}], 1)
        assert rows[22]["c0"] is None
        assert rows[22]["_index"] not in {mark["row"] for mark in table["rejected"]}

    async def test_a_screen_that_cannot_draw_the_mark_is_sent_no_rejected_value(self) -> None:
        # A tab left open across the deploy, or the backend deployed first:
        # that screen would show -1.00 % as an ordinary figure.
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "INVERTER_EFFICIENCY"},
            {"device_id": setup["devices"]["INVERTER_1"], "tag_code": "AC_ACTIVE_POWER"}],
            1, marks=False)
        assert [rows[m]["c0"] for m in range(8)] == [None] * 8
        assert table["rejected"] == []
        assert not any("marked *" in note for note in table["notes"])
        # Accepted values and their repeats are untouched.
        assert [rows[m]["c1"] for m in range(3)] == [100.0, 101.0, 101.0]

    async def test_the_refused_steps_size_is_not_sent_to_such_a_screen_either(self) -> None:
        setup = await _plant()
        table, rows = await _report(setup, [
            {"device_id": setup["devices"]["SOLAR_MFM"], "tag_code": "ENERGY_EXPORT_TODAY"}],
            5, aggregation="change", marks=False)
        assert rows[10]["c0"] is None and table["rejected"] == []
        assert [rows[m]["c0"] for m in (0, 5, 15)] == [0.0, 40.0, 40.0]
