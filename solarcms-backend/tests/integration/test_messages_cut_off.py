"""Messages that arrive cut off are named on Data Issues — against a real
database, read as the Device's own Client Admin through `mqtt_raw_v`.

A gateway building its message in a 255-character text field sent it without
its end whenever the values ran long (27 Dec 2026). Ingest keeps the readings
such a message finished and says so on its raw row; this proves the screen
then names it, counts the unreadable ones too, and never lists the kept text
as a key the equipment sent.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import text

from solarcms.api.auth import hash_password
from solarcms.cache import live
from solarcms.db.rls import SecurityContext
from solarcms.db.session import scoped_session
from solarcms.domain.decoding import KEPT_TEXT_KEY, kept_text, salvage_cut_off, storable_json
from tests.conftest import requires_db
from tests.integration.access import grant_admin_tabs

pytestmark = [pytest.mark.asyncio, requires_db]

PASSWORD = "CutOffPass!123"
WHOLE = ('{"F": "50.1", "Q": "-12.4", "CE": "370091.0", "DE": "778.4", "IB": "145.9", '
         '"IR": "145.6", "IY": "145.7", "ME": "0.0", "MT": "34.7", "UT": "12:00:21", '
         '"PAC": "198.8", "PVI": "182.2", "PVV": "1067.4", "STS": "1", "VBR": "800.5", '
         '"VRY": "804.0", "VYB": "802.1"}')


def _app():  # type: ignore[no-untyped-def]
    from solarcms.api.main import create_app
    return create_app()


async def _inverter_sending_cut_off_messages() -> dict[str, Any]:
    """An Inverter whose raw rows are what ingest writes for such a gateway:
    twelve cut off, three unreadable, five whole."""
    suffix = uuid.uuid4().hex[:8]
    client_code, plant_code = f"CUT{suffix}".upper(), f"P{suffix}".upper()
    topic = f"SCMS/V1/{client_code}/{plant_code}/MCR/INVERTER_2"
    cut = salvage_cut_off(WHOLE[:255])
    assert cut is not None
    async with scoped_session(SecurityContext.platform(0), role=None) as s:
        client_id = (await s.execute(text("""
            INSERT INTO clients (code, name, status) VALUES (:c, 'Cut', 'active') RETURNING id
        """), {"c": client_code})).scalar_one()
        plant_id = (await s.execute(text("""
            INSERT INTO plants (client_id, code, name, status, timezone)
            VALUES (:c, :code, 'Cut Plant', 'active', 'Asia/Kolkata') RETURNING id
        """), {"c": client_id, "code": plant_code})).scalar_one()
        email = f"cut-{suffix}@test.local"
        user_id = (await s.execute(text("""
            INSERT INTO users (email, password_hash, full_name) VALUES (:e, :h, 'Cut')
            RETURNING id
        """), {"e": email, "h": hash_password(PASSWORD)})).scalar_one()
        await s.execute(text("""
            INSERT INTO memberships (user_id, client_id, role_id)
            SELECT :u, :c, id FROM roles WHERE code = 'admin'
        """), {"u": user_id, "c": client_id})
        await grant_admin_tabs(s)
        model_id = (await s.execute(text("""
            INSERT INTO device_models (device_type_id, manufacturer, model_code)
            SELECT id, 'Cut', :m FROM device_types WHERE code = 'INVERTER' RETURNING id
        """), {"m": f"cut-{suffix}"})).scalar_one()
        device_id = (await s.execute(text("""
            INSERT INTO devices (client_id, plant_id, device_model_id, code, name,
                                 expected_interval_s, source_address, collector_code)
            VALUES (:c, :p, :m, 'INVERTER_2', 'Inverter 2', 30, :topic, 'MCR') RETURNING id
        """), {"c": client_id, "p": plant_id, "m": model_id, "topic": topic})).scalar_one()
        for key, tag in (("PAC", "AC_ACTIVE_POWER"), ("VYB", "AC_VOLTAGE_YB")):
            await s.execute(text("""
                INSERT INTO device_tag_bindings (client_id, device_id, tag_id, source_key,
                                                 scale, value_offset, enabled)
                SELECT :c, :d, id, :k, 1.0, 0.0, true FROM tags WHERE code = :t
            """), {"c": client_id, "d": device_id, "k": key, "t": tag})

        rows: list[dict[str, Any]] = []
        for index in range(20):
            if index < 12:
                payload, quarantined, reason = cut.values, False, cut.reason
            elif index < 15:
                # As ingest keeps it: a NUL, which Postgres refuses, made storable.
                payload = {KEPT_TEXT_KEY: kept_text(b"\x00garbage, not a message")}
                quarantined, reason = True, "undecodable payload: Expecting value: line 1"
            else:
                payload, quarantined, reason = json.loads(WHOLE), False, None
            rows.append({"seq": index, "minutes": 60 - index * 2,
                         "payload": storable_json(payload),
                         "q": quarantined, "reason": reason})
        await s.execute(text("""
            INSERT INTO mqtt_raw (time, topic, seq, payload, client_id, device_id,
                                  quarantined, reason)
            VALUES (now() - make_interval(mins => CAST(:minutes AS integer)), :topic, :seq,
                    CAST(:payload AS jsonb), :client, :device, :q, :reason)
        """), [{**row, "topic": topic, "client": client_id, "device": device_id}
               for row in rows])
    return {"email": email, "plant_id": plant_id, "device_id": device_id}


async def _issues(setup: dict[str, Any]) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(transport=ASGITransport(app=_app()),
                                 base_url="http://test") as opener:
        login = await opener.post(
            "/auth/login", json={"email": setup["email"], "password": PASSWORD})
    assert login.status_code == 200, login.text
    try:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=_app()), base_url="http://test",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        ) as http:
            response = await http.get(f"/plants/{setup['plant_id']}/data-issues")
    finally:
        await live.close_redis()
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["issues"]
    return found


class TestMessagesCutOff:
    async def test_the_devices_own_client_is_told_and_given_the_evidence(self) -> None:
        setup = await _inverter_sending_cut_off_messages()
        [issue] = [i for i in await _issues(setup) if i["kind"] == "messages_cut_off"]
        assert issue["category"] == "data_lost"
        assert issue["device_id"] == setup["device_id"]
        assert issue["facts"]["cut_off"] == 12
        assert issue["facts"]["unreadable"] == 3
        assert issue["facts"]["messages"] == 20
        # The latest one's own account: where it was cut, and how it ended.
        assert "255 characters" in issue["facts"]["sample"] or \
            "undecodable" in issue["facts"]["sample"]

    async def test_the_kept_text_is_never_listed_as_a_key_the_equipment_sent(self) -> None:
        setup = await _inverter_sending_cut_off_messages()
        issues = await _issues(setup)
        assert not [i for i in issues if KEPT_TEXT_KEY in json.dumps(i["facts"], default=str)
                    and i["kind"] != "messages_cut_off"]


class TestWhatARawRowCanHold:
    async def test_a_bare_nan_is_refused_by_postgres_and_stored_as_ingest_writes_it(
        self,
    ) -> None:
        # Python reads `{"P": NaN}` and writes it back unchanged; `jsonb`
        # refuses it, and one such row fails the whole batch it is written in.
        from sqlalchemy.exc import DBAPIError

        insert = text("""
            INSERT INTO mqtt_raw (time, topic, seq, payload, quarantined)
            VALUES (now(), :topic, 0, CAST(:payload AS jsonb), false)
        """)
        topic = f"SCMS/V1/NAN/{uuid.uuid4().hex[:8]}/DEVICE"
        with pytest.raises(DBAPIError):
            async with scoped_session(SecurityContext.platform(0), role=None) as s:
                await s.execute(insert, {"topic": topic, "payload": '{"P": NaN}'})
        async with scoped_session(SecurityContext.platform(0), role=None) as s:
            await s.execute(insert, {
                "topic": topic,
                "payload": storable_json({"P": float("nan"), "Q": float("inf"), "R": 1.5})})
            stored = (await s.execute(
                text("SELECT payload FROM mqtt_raw WHERE topic = :topic"),
                {"topic": topic})).scalar_one()
        assert stored == {"P": "nan", "Q": "inf", "R": 1.5}
