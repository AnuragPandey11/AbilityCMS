"""Report definitions, runs and downloads; and the per-Plant report tables."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import text

from solarcms.api.deps import CurrentUser, SessionDep, require_permission
from solarcms.domain.periods import report_window
from solarcms.schemas.reports import (
    CUSTOM_REPORT_PIN_LIMIT,
    CustomReportDefinition,
    CustomReportPins,
    CustomReportSave,
)
from solarcms.services import custom_reports, report_tables
from solarcms.services.storage import LocalArtifactStore, get_store

router = APIRouter(prefix="/reports", tags=["reports"])


# ── Report tables: one Plant, one period, answered while the reader waits ────

async def _report_table(
    session: SessionDep, kind: str, plant_id: int, period: str,
    from_date: date | None, to_date: date | None,
    from_time: time | None, to_time: time | None,
) -> tuple[report_tables.ReportTable, datetime]:
    if kind not in report_tables.REPORT_KINDS:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"no report kind {kind!r}; expected one of "
            f"{', '.join(report_tables.REPORT_KINDS)}")
    plant = await report_tables.fetch_plant(session, plant_id)
    if plant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "plant not found")
    now = datetime.now(UTC)
    try:
        # The days are the Plant's, not the browser's and not UTC's: "today"
        # in Kolkata began at 18:30 UTC yesterday.
        window = report_window(period, now, plant.zone, from_date, to_date,
                               from_time, to_time)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return await report_tables.compose(session, kind, plant, window, now), now


@router.get("/tables/{kind}")
async def report_table(
    kind: str, plant_id: int, session: SessionDep,
    period: str = Query("today"),
    from_date: date | None = None,
    to_date: date | None = None,
    from_time: time | None = None,
    to_time: time | None = None,
    _: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    """The table a Report download would contain, as JSON — the screen's preview.

    `period` is today, yesterday, last_7_days, last_30_days, any last_N_days,
    or custom (with `from_date` and `to_date`, inclusive, as the Plant's own dates, and
    optionally `from_time` and `to_time` on them — `HH:MM` on the Plant's
    clock, the period stopping at `to_time`, and 23:59 meaning the day's end).
    """
    table, now = await _report_table(session, kind, plant_id, period, from_date, to_date,
                                     from_time, to_time)
    return report_tables.to_payload(table, now)


_MEDIA_TYPES = {
    # UTF-8 with a byte-order mark, or Excel opens "°C" as "Â°C".
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "html": "text/html; charset=utf-8",
}


def _rendered(table: report_tables.ReportTable, file_format: str) -> bytes:
    if file_format == "csv":
        return ("﻿" + report_tables.render_csv(table)).encode("utf-8")
    if file_format == "xlsx":
        return report_tables.render_xlsx(table)
    if file_format == "pdf":
        pdf = report_tables.render_pdf(table)
        if pdf is None:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "PDF rendering is not installed on this server; the Excel download "
                "carries the same table, or print the page to PDF.")
        return pdf
    return report_tables.render_html(table).encode("utf-8")


@router.get("/tables/{kind}/export")
async def export_report_table(
    kind: str, plant_id: int, session: SessionDep,
    file_format: str = Query(..., alias="format", pattern="^(csv|xlsx|pdf|html)$"),
    period: str = Query("today"),
    from_date: date | None = None,
    to_date: date | None = None,
    from_time: time | None = None,
    to_time: time | None = None,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> Response:
    """The same table as a file. Computed afresh, never from the preview the
    browser holds, so a file cannot carry figures the server did not make.

    `html` is the printable page the PDF is rendered from, offered because PDF
    rendering (WeasyPrint) is an optional extra: without it `pdf` is refused
    with 503 and a browser can still print the page to PDF.
    """
    table, _now = await _report_table(session, kind, plant_id, period, from_date, to_date,
                                      from_time, to_time)

    content = _rendered(table, file_format)

    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, after)
        VALUES (:client_id, :user_id, 'report.export', 'plants', :plant_id,
                CAST(:after AS jsonb))
    """), {"client_id": table.plant.client_id, "user_id": user.user_id,
           "plant_id": table.plant.id,
           "after": json.dumps({"kind": kind, "format": file_format,
                                "period": table.window.period,
                                "first_day": table.window.first_day.isoformat(),
                                "last_day": table.window.last_day.isoformat(),
                                "from_time": report_tables.clock(table.window.from_time),
                                "to_time": report_tables.clock(table.window.to_time)})})

    disposition = "inline" if file_format == "html" else "attachment"
    return Response(
        content=content, media_type=_MEDIA_TYPES[file_format],
        headers={"Content-Disposition":
                 f'{disposition}; filename="{table.filename_stem}.{file_format}"'},
    )


# ── Custom reports: any Devices' readings, across Plants, at any interval ────


async def _custom_table(
    session: SessionDep, definition: CustomReportDefinition, now: datetime,
    *, show_rejected: bool = True,
) -> report_tables.ReportTable:
    try:
        return await custom_reports.build(
            session, definition, now, show_rejected=show_rejected)
    except custom_reports.ReportRefused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("/custom/catalog")
async def custom_report_catalog(
    session: SessionDep,
    plant_ids: list[int] = Query(..., min_length=1, max_length=50),
    _: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    """The chosen Plants' Devices and the readings each one sends — the builder's lists."""
    return await custom_reports.catalog(session, plant_ids)


@router.post("/custom/table")
async def custom_report_table(
    body: CustomReportDefinition, session: SessionDep,
    marks: bool = Query(False),
    _: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    """A custom report's table, as JSON — the screen's preview.

    `marks=true` says the caller draws the `rejected` list. Without it a
    rejected value is left out of its cell, as before the list existed: a
    screen built earlier (a tab left open across a deploy, the backend deployed
    first) would otherwise show `-1.00 %` as an ordinary figure. The files are
    rendered here and always carry the mark.
    """
    now = datetime.now(UTC)
    table = await _custom_table(session, body, now, show_rejected=marks)
    return report_tables.to_payload(table, now)


@router.post("/custom/export")
async def export_custom_report(
    body: CustomReportDefinition, session: SessionDep,
    file_format: str = Query(..., alias="format", pattern="^(csv|xlsx|pdf|html)$"),
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> Response:
    """The same table as a file, computed afresh like every Report download."""
    table = await _custom_table(session, body, datetime.now(UTC))
    content = _rendered(table, file_format)
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, after)
        VALUES (:client_id, :user_id, 'report.export', 'plants', :plant_id,
                CAST(:after AS jsonb))
    """), {"client_id": table.plant.client_id, "user_id": user.user_id,
           "plant_id": table.plant.id,
           "after": json.dumps({"kind": "custom", "format": file_format,
                                "definition": body.model_dump(mode="json")})})
    disposition = "inline" if file_format == "html" else "attachment"
    return Response(
        content=content, media_type=_MEDIA_TYPES[file_format],
        headers={"Content-Disposition":
                 f'{disposition}; filename="{table.filename_stem}.{file_format}"'},
    )


@router.get("/custom/saved")
async def list_saved_custom_reports(
    session: SessionDep,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> list[dict[str, Any]]:
    """Custom reports saved in this Client, newest first (shared within it).

    `pin_position` is where the caller keeps the report among their quick
    reports (1 first), or null — another User's pins are never read here.
    """
    rows = (await session.execute(text("""
        SELECT r.id, r.name, r.definition, r.created_at, r.updated_at, r.created_by,
               u.email AS created_by_email, p.position AS pin_position
          FROM custom_reports r
          LEFT JOIN users u ON u.id = r.created_by
          LEFT JOIN custom_report_pins p ON p.report_id = r.id AND p.user_id = :user
         ORDER BY r.updated_at DESC
    """), {"user": user.user_id})).all()
    return [
        {**dict(row._mapping),
         "can_change": row.created_by == user.user_id or "config.modify" in user.permissions}
        for row in rows
    ]


async def _saved_owner(session: SessionDep, report_id: int) -> Any:
    row = (await session.execute(text(
        "SELECT id, client_id, created_by, name FROM custom_reports WHERE id = :id"
    ), {"id": report_id})).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such saved report")
    return row


def _may_change(row: Any, user: CurrentUser) -> None:
    # Shared within the Client for everyone to run; changed by the person who
    # saved it, or by an administrator.
    if row.created_by != user.user_id and "config.modify" not in user.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Only the person who saved this report, or an administrator, "
                            "can change or remove it.")


@router.post("/custom/saved", status_code=status.HTTP_201_CREATED)
async def save_custom_report(
    body: CustomReportSave, session: SessionDep,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    row = (await session.execute(text("""
        INSERT INTO custom_reports (client_id, name, definition, created_by)
        VALUES (:client_id, :name, CAST(:definition AS jsonb), :user)
        RETURNING id, name, created_at
    """), {"client_id": user.client_id, "name": body.name.strip(),
           "definition": body.definition.model_dump_json(), "user": user.user_id})).first()
    assert row is not None
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, after)
        VALUES (:client_id, :user_id, 'custom_report.save', 'custom_reports', :id,
                CAST(:after AS jsonb))
    """), {"client_id": user.client_id, "user_id": user.user_id, "id": row.id,
           "after": json.dumps({"name": body.name.strip()})})
    return dict(row._mapping)


@router.put("/custom/saved/{report_id}")
async def update_custom_report(
    report_id: int, body: CustomReportSave, session: SessionDep,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    _may_change(await _saved_owner(session, report_id), user)
    row = (await session.execute(text("""
        UPDATE custom_reports SET name = :name, definition = CAST(:definition AS jsonb),
               updated_at = now()
         WHERE id = :id RETURNING id, name, updated_at
    """), {"id": report_id, "name": body.name.strip(),
           "definition": body.definition.model_dump_json()})).first()
    assert row is not None
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, after)
        VALUES (:client_id, :user_id, 'custom_report.update', 'custom_reports', :id,
                CAST(:after AS jsonb))
    """), {"client_id": user.client_id, "user_id": user.user_id, "id": report_id,
           "after": json.dumps({"name": body.name.strip()})})
    return dict(row._mapping)


@router.delete("/custom/saved/{report_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response)
async def delete_custom_report(
    report_id: int, session: SessionDep,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> Response:
    owner = await _saved_owner(session, report_id)
    _may_change(owner, user)
    await session.execute(text("DELETE FROM custom_reports WHERE id = :id"), {"id": report_id})
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, before)
        VALUES (:client_id, :user_id, 'custom_report.delete', 'custom_reports', :id,
                CAST(:before AS jsonb))
    """), {"client_id": user.client_id, "user_id": user.user_id, "id": report_id,
           "before": json.dumps({"name": owner.name})})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/custom/pins")
async def set_custom_report_pins(
    body: CustomReportPins, session: SessionDep,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    """Replace the caller's quick reports with `report_ids`, in that order.

    The whole list in one request, so pinning, unpinning, replacing one when
    the row is full and reordering are each one write and never leave a
    half-changed row. Pins are the caller's own (RLS on `custom_report_pins`).
    """
    ids = body.report_ids
    if len(ids) > CUSTOM_REPORT_PIN_LIMIT:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"At most {CUSTOM_REPORT_PIN_LIMIT} reports can be kept as quick reports; "
            "unpin one first.")
    if ids:
        # Through `custom_reports`' own RLS: a report of another Client, or one
        # deleted a moment ago, is refused rather than pinned unseen.
        visible = set((await session.execute(text(
            "SELECT id FROM custom_reports WHERE id = ANY(:ids)"
        ), {"ids": ids})).scalars())
        if len(visible) != len(ids):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "One of these reports has been deleted or is not visible to you; "
                "refresh the page and pin again.")
    # Two saves from one User at once would each delete then insert, and the
    # second insert would collide; one at a time per User.
    await session.execute(text(
        "SELECT pg_advisory_xact_lock(hashtext('custom_report_pins'), CAST(:user AS integer))"
    ), {"user": user.user_id})
    before = list((await session.execute(text(
        "SELECT report_id FROM custom_report_pins WHERE user_id = :user ORDER BY position"
    ), {"user": user.user_id})).scalars())
    await session.execute(text("DELETE FROM custom_report_pins WHERE user_id = :user"),
                          {"user": user.user_id})
    if ids:
        await session.execute(text("""
            INSERT INTO custom_report_pins (user_id, report_id, position)
            SELECT :user, pinned.id, pinned.position
              FROM unnest(CAST(:ids AS bigint[])) WITH ORDINALITY AS pinned(id, position)
        """), {"user": user.user_id, "ids": ids})
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id,
                               before, after)
        VALUES (:client_id, :user_id, 'custom_report.pins', 'users', :user_id,
                CAST(:before AS jsonb), CAST(:after AS jsonb))
    """), {"client_id": user.client_id, "user_id": user.user_id,
           "before": json.dumps({"report_ids": before}),
           "after": json.dumps({"report_ids": ids})})
    return {"limit": CUSTOM_REPORT_PIN_LIMIT, "report_ids": ids}


# ── Report definitions and runs: a Client's Reports, rendered by the scheduler


@router.get("/definitions")
async def list_definitions(
    session: SessionDep,
    _: CurrentUser = Depends(require_permission("report.generate")),
) -> list[dict[str, Any]]:
    rows = (await session.execute(text("""
        SELECT id, code, name, description, is_financial, query_spec
          FROM report_definitions
         WHERE client_id IS NULL OR client_id = app_client_id()
         ORDER BY code
    """))).all()
    return [dict(row._mapping) for row in rows]


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
async def request_run(
    definition_id: int, period_start: datetime, period_end: datetime,
    session: SessionDep,
    client_id: int | None = None,
    user: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    """Queue a Report. Async — the scheduler renders it.

    ⚠ A Financial Report is refused unless the Plant has an ABT Meter. I-11
    forbids computing one from an MFM: the ABT Meter is the sealed, revenue-grade
    settlement instrument and only it has commercial standing. Refusing is the
    correct failure — producing an invoice figure from an operational meter is
    the incorrect one.

    `report_runs.client_id` is NOT NULL, and a Super Admin is a member of no
    Client, so `app_client_id()` alone is not enough to file the run — the same
    gap `POST /plants` had (I-9). A Client Admin's own Client is used and any
    `client_id` they send is ignored; a Super Admin must name one.
    """
    if user.is_platform_admin and user.client_id is None:
        if client_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "choose the Client this Report belongs to. A platform "
                "administrator is a member of no Client, so it cannot be "
                "inferred from the session.")
        owner = (await session.execute(
            text("SELECT id FROM clients WHERE id = :id"),
            {"id": client_id})).first()
        if owner is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"no Client with id {client_id}")
        resolved_client_id = owner.id
    elif user.client_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "a Client context is required to request a Report")
    else:
        resolved_client_id = user.client_id

    definition = (await session.execute(text("""
        SELECT id, is_financial, code FROM report_definitions
         WHERE id = :id AND (client_id IS NULL OR client_id = :client_id)
    """), {"id": definition_id, "client_id": resolved_client_id})).first()
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "report definition not found")

    if definition.is_financial:
        abt_meters = (await session.execute(text("""
            SELECT count(*) FROM devices d
              JOIN device_models dm ON dm.id = d.device_model_id
              JOIN device_types dt  ON dt.id = dm.device_type_id
             WHERE dt.code = 'ABT_METER' AND d.status = 'active'
               AND d.client_id = :client_id
        """), {"client_id": resolved_client_id})).scalar()
        if not abt_meters:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "financial reports require an ABT Meter; none is registered. I-11 "
                "forbids computing them from an MFM.",
            )

    row = (await session.execute(text("""
        INSERT INTO report_runs (client_id, definition_id, requested_by, period_start,
                                 period_end, state)
        VALUES (:client_id, :definition_id, :user_id, :start, :end, 'queued')
        RETURNING id, state, created_at
    """), {"client_id": resolved_client_id, "definition_id": definition_id,
           "user_id": user.user_id, "start": period_start,
           "end": period_end})).first()
    assert row is not None
    await session.execute(text("""
        INSERT INTO audit_log (client_id, user_id, action, entity_type, entity_id, after)
        VALUES (:client_id, :user_id, 'report.request', 'report_runs', :id,
                CAST(:after AS jsonb))
    """), {"client_id": resolved_client_id, "user_id": user.user_id, "id": row.id,
           "after": json.dumps({"definition": definition.code,
                                "period_start": period_start.isoformat(),
                                "period_end": period_end.isoformat(),
                                "is_financial": definition.is_financial})})
    return {"run_id": row.id, "state": row.state, "created_at": row.created_at}


@router.get("/runs/{run_id}")
async def get_run(
    run_id: int, session: SessionDep,
    _: CurrentUser = Depends(require_permission("report.generate")),
) -> dict[str, Any]:
    row = (await session.execute(text("""
        SELECT id, state, period_start, period_end, artifact_urls, row_count, error,
               created_at, completed_at
          FROM report_runs WHERE id = :run_id
    """), {"run_id": run_id})).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "run not found")
    return dict(row._mapping)


@router.get("/artifacts/{key:path}")
async def download_artifact(
    key: str, expires: int, signature: str,
) -> Response:
    """Serve a rendered Report against a signed URL.

    Deliberately **not** behind the bearer-token guard: a signed URL is the
    credential, which is what lets a Report be emailed as a link. The signature
    covers the key and the expiry, so neither can be altered, and the URL stops
    working when it expires.
    """
    if not LocalArtifactStore.verify(key, expires, signature):
        # One response for a bad signature, a tampered key and an expired link:
        # distinguishing them tells a prober which part to keep guessing at.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired link")

    content = await get_store().get(key)
    if content is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "artifact not found")

    media_type = ("application/pdf" if key.endswith(".pdf")
                  else "application/vnd.openxmlformats-officedocument."
                       "spreadsheetml.sheet")
    filename = key.rsplit("/", 1)[-1]
    return Response(
        content=content, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
