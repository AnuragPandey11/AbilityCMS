# SolarCMS — Master Specification

**Version:** 4.24 · **Date:** 27 December 2026 · **Status:** Living document

This document is authoritative. Where any other document, diagram, database schema, or conversation disagrees with it, **this document is correct and the other artefact must be corrected**. Nothing here is implied or assumed — every statement carries an explicit status marker.

**Supersedes:** `SINGLE_SOURCE_OF_TRUTH.md` v1.4 and `PLATFORM_ARCHITECTURE.md`. Both are absorbed in full; neither should be cited again.

---

## 0. How To Read This Document

### 0.1 Decision status markers

These describe **who decided**, not whether it is built.

| Marker | Meaning |
|---|---|
| **CONFIRMED** | Decided by the client. Not open to revision without a new client instruction. |
| **AGREED** | Decided during design work and internally consistent. Has not been put to the client. |
| **PROPOSED** | Recommended by engineering. Awaiting a decision. Do not build against it. |
| **OPEN** | A known question with no answer. Listed in §8. |
| **SUPERSEDED** | Was decided, then replaced. The replacement is named. |

### 0.2 Implementation status markers

These describe **whether it exists**, not whether it is decided.

| Marker | Meaning |
|---|---|
| **BUILT** | Exists and runs. |
| **IN SCHEMA** | Definition written in `backend/schema/001_core_schema.sql`. No application code uses it. |
| **SPECIFIED** | Definition written in this document but not in any schema file. |
| **NOT BUILT** | Described only in prose. No definition exists anywhere. |

⚠ Note on **IN SCHEMA**: `backend/schema/001_core_schema.sql` predates this document and uses superseded names (`tenants`, `tag_definitions`, `alarm_events`) and a retired `locations` table. It is a **reference sketch, not a migration**. Read it for intent only.

### 0.3 Precedence between documents

| Rank | Document | Authority |
|---|---|---|
| 1 | **This document** | Authoritative on vocabulary, decisions, data model, scope, and status |
| 2 | `BACKEND_SPEC.md` | Authoritative on *implementation* — structure, libraries, endpoints, build order. Subordinate to this document on all facts |
| 3 | `TAG_CATALOGUE.md` | The client's own Device List and signal schedule. Authoritative on **units** for the Device Types it covers; silent on scaling and ranges |
| 4 | `BROKER_OBSERVATIONS.md` | Observed behaviour of the client's test broker. Evidence of *shape*, never of meaning (§5.4) |
| 5 | `HIGH_LEVEL_DESIGN.md` | Non-technical explanation for stakeholders. Explanatory only, never authoritative. **Predates v2.0 — contains stale terminology** |
| 6 | `backend/schema/001_core_schema.sql` | Historical sketch. Superseded names throughout |
| 7 | `SINGLE_SOURCE_OF_TRUTH.md`, `PLATFORM_ARCHITECTURE.md`, `solar_architecture_specification*.md` | **SUPERSEDED.** Retain for history. Do not cite |

---

## 1. Ubiquitous Language

**Status: PROPOSED** — requires client sign-off before application to schema, API, and UI.

Every term below is used identically in database object names, API field names, UI labels, documentation, and speech. The "Retired" column lists words that must **not** appear in any artefact, because each has been used for more than one concept and is therefore ambiguous.

### 1.1 Core entities

| Canonical Term | Definition (exact) | Database Object | API Field | UI Label | Retired Synonyms |
|---|---|---|---|---|---|
| **Client** | A customer company that owns one or more Plants. The unit of data isolation. | `clients` | `client_id` | "Client" | tenant, company, organisation, customer, account |
| **Plant** | One physical generation site. Belongs to exactly one Client. | `plants` | `plant_id` | "Plant" | site, facility, installation, project |
| **Block** | An optional, Client-defined subdivision of a Plant. See §2.2. | `blocks` | `block_id` | "Block" | zone, section, array, sub-plant |
| **Device** | One physical piece of equipment installed at a Plant. | `devices` | `device_id` | "Device" | equipment, asset, unit, hardware |
| **Device Type** | The category a Device belongs to. Extensible; not a fixed list. | `device_types` | `device_type_id` | "Device Type" | equipment type, category, class |
| **Device Model** | The specific make and model of a Device. E.g. Sungrow SG250HX. | `device_models` | `device_model_id` | "Model" | equipment, make, product |
| **Tag** | One measurable quantity a Device Model can report. E.g. AC Active Power. | `tags` | `tag_id` | "Tag" | parameter, metric, point, signal, measurement |
| **Reading** | One value of one Tag, from one Device, at one instant. | `readings` | — | "Reading" | data point, sample, telemetry value |
| **Region** | A state or geographic grouping that Plants belong to. | `regions` | `region_id` | "Region" | state, territory, zone, area |
| **Collector** | The enclosure a set of Devices sits in — an MCR, an ICR, a panel — named by one segment of the topic. **Never a Device**: it publishes nothing, carries no current, and appears in the Single Line Diagram as a box drawn *around* its Devices, never as a node in the chain. Optional: a Device whose topic has no Collector segment sits in none, which is a real answer. See §3.4. | `devices.collector_code` | `collector_code` | "Collector" | logger, gateway, RTU, room, panel |
| **Portfolio** | The set of all Plants visible to the current User. **Computed, never stored.** ⚠ PROPOSED refinement (v4.1): the Portfolio is still a view computed on request, but the per-Plant figures beneath it are now *stored* for up to a minute (`plant_snapshots`, migration 0039). | *(none)* | — | "Portfolio" | fleet, group, estate |

### 1.2 Operational concepts

| Canonical Term | Definition (exact) | Database Object | UI Label | Retired Synonyms |
|---|---|---|---|---|
| **Alarm** | A single occurrence of a condition that breached an Alarm Rule. | `alarms` | "Alarm" | alert, event, incident, warning |
| **Alarm Rule** | A configured condition that raises an Alarm when breached. | `alarm_rules` | "Alarm Rule" | trigger, threshold, condition |
| **Notification** | One delivery attempt of an Alarm or Report to one recipient via one channel. | `notification_log` | "Notification" | alert, message, email, push |
| **Escalation** | Automatic re-notification to a higher level after an Alarm stays unacknowledged. | `escalation_policies`, `escalation_steps` | "Escalation" | chain, ladder, tier |
| **Device Health** | The current communication and data-quality state of a Device. Distinct from its Readings. | `device_health` | "Status" | connectivity, comms status, uptime |
| **Report** | A generated document covering a defined scope and period. | `report_definitions`, `report_runs` | "Report" | export, statement, summary |
| **Audit Record** | An immutable log entry of a user action or configuration change. | `audit_log` | "Audit Trail" | log, history, activity, trace |

### 1.3 Abbreviations

Permitted **only** in Device codes and schema comments. All user-facing text uses the full term.

| Abbreviation | Canonical Term |
|---|---|
| MFM | Meter |
| SMB | String Box |
| WMS | Weather Station |
| INV | Inverter |
| VCB | Vacuum Circuit Breaker |
| PPC | Power Plant Controller |
| ABT | Availability Based Tariff |
| SLDC | State Load Despatch Centre |
| SLD | Single Line Diagram *(after one full-term use)* |
| PR | Performance Ratio |
| CUF | Capacity Utilisation Factor |

### 1.4 Renames required

**Status: PROPOSED** (OPEN-5). The reference schema uses names that differ from the canonical terms. Ubiquitous language requires the database to match the spoken word. All are free today — no application code reads these tables and no data exists — and permanently expensive after go-live.

| Current name | Canonical name | Reason |
|---|---|---|
| `tenants` | `clients` | Nobody says "tenant" in a client meeting. The word appears in no requirement document. |
| `tag_definitions` | `tags` | The client's own application, SQL Server table, and engineers all say "Tag" (§9.3). Resolves OPEN-1 toward the domain experts' word. |
| `device_tag_bindings` | *unchanged* | Already correct under the Tag decision. |
| `alarm_events` | `alarms` | "Event" is used elsewhere for Device Health transitions. Two meanings, one word. |

---

## 2. Confirmed Facts

**Every row is CONFIRMED by the client.** Nothing here may be changed by engineering judgement.

| # | Fact |
|---|---|
| F-1 | Current scale is 200 MW across 92 Devices. |
| F-2 | Designed to a ceiling of 300 MW and 150+ Devices, permitting gradual growth without re-architecture. ⚠ PROPOSED revision (v4.1, 9 Oct 2026): the launch target is ~50 Plants, ~1,000–1,750 Devices (`docs/CAPACITY_AND_DEPLOYMENT.md` §6.1), past this ceiling; the scale changes of v4.1 are built for it, and measured at 1,200 Devices. |
| F-3 | **All data arrives via MQTT only.** No REST-poll ingestion. No SQL Server pull ingestion. |
| F-4 | The historical database is PostgreSQL with TimescaleDB. |
| F-5 | Redis is in scope, for serving current values to the analytics dashboard quickly. |
| F-6 | One Client may own multiple Plants. |
| F-7 | A Client-side User is either an **Admin** or an **Employee**. |
| F-8 | A Client Admin can see all Plants owned by that Client. |
| F-9 | A Client Employee can see only the Plants they are explicitly assigned to. |
| F-10 | A **Guest** role exists, separate from Admin and Employee, for demonstrating the system. |
| F-11 | A **Super Admin** can see all Clients and all their Plants. |
| F-12 | Device Types are not limited to the initial four. More will be added. |
| F-13 | Historical data is retained for a minimum of 10 years. |
| F-14 | Dashboards are configuration-driven. Separate dashboards must **not** be developed per Plant. |
| F-15 | A Client Admin holds `plant.manage` — may create Plants and Devices, and therefore issue broker credentials, **scoped to their own Client only** (I-9). |
| F-16 | The client publishes all data to MQTT. Any upstream OPC, SQL Server, or REST pipeline they operate is **their** responsibility and terminates before our boundary. **Our scope begins at the broker.** |
| F-17 | **We deploy and operate the production broker.** The client publishes into it. Pushing data is theirs; operating the broker is ours. |
| F-18 | The client publishes **per-Device** Readings, for every Device at every Plant — not Plant-level totals. |
| F-19 | Historical data accumulates **from go-live**. No back-loading. F-13 is forward-looking only. |

### 2.0.1 Consequences worth stating

**F-3 versus the evidence.** §9 shows the client currently runs an OPC → SQL Server → REST pipeline, which appeared to contradict F-3. **F-3 is upheld** — that pipeline is upstream of our boundary. The tender's REST API and SQL Server clauses remain out of scope (OPEN-7).

**F-16 governs transport, not content.** §9 describes what the client's systems *hold*. Changing transport to MQTT does not change what is in the payload. OPEN-14 through OPEN-16 concern content and are unaffected.

**F-17 makes the topic format ours to specify** and hand to the client, not negotiate. We also own credentials, access rules, TLS, and broker uptime. The boundary is the broker's ingress — monitoring must sit on **both** sides of it, so "data stopped" can be attributed to their publisher or our broker without argument.

⚠ **Transition risk.** The client currently operates a test broker that we subscribe to; production reverses this. **The §5.1 topic format must be agreed and used on the test broker now**, or development happens against one shape of data and is rewritten for another.

**F-18 makes tender §8 achievable** (per-Inverter monitoring, comparison, ranking). Note §9 showed solar Plants publishing Plant-level totals only — F-18 is therefore a change on the client's side, not a description of the sample.

**F-19 removes a substantial risk.** Migrating a decade of Readings would have been a separate project: extraction, historical Tag-name mapping, gap reconciliation. None required.

### 2.1 Hierarchy

**Status: CONFIRMED.**

```
Portfolio → Region / State → Client → Plant → Block / Zone → Device → Tag
```

| Level | Canonical Term | Stored As | Implementation |
|---|---|---|---|
| 1 | Portfolio | *(computed — never stored)* | n/a by design |
| 2 | Region | `regions` | SPECIFIED — build it |
| 3 | Client | `clients` | IN SCHEMA *(as `tenants`)* |
| 4 | Plant | `plants` | IN SCHEMA |
| 5 | Block | `blocks` | SPECIFIED — build it |
| 6 | Device | `devices` | IN SCHEMA |
| 7 | Tag | `tags` | IN SCHEMA *(as `tag_definitions`)* |

**SUPERSEDED and retired:** an earlier nine-level hierarchy with *Location* between Plant and Block, and *Equipment* between Block and Device. **The `locations` table is retired entirely — do not build it.** Block covers the client-defined-subdivision case Location was intended for. Equipment classification lives on `device_models` / `device_types` as Device attributes, not as a hierarchy level.

### 2.2 What a Block is, exactly

**Status: CONFIRMED.**

A Block is a **subdivision of a Plant that the Client defines for their own convenience** — "North Zone", "South Block", "Phase 2". Nothing more.

| Property | Rule |
|---|---|
| Optional | A Plant may have zero Blocks. Devices then attach directly to the Plant. |
| Client-named | Names are arbitrary and chosen by the Client. The system never interprets them. |
| Flat | A Block has **no sub-Blocks**. One level only; no self-reference. |
| Geographic, not electrical | Describes *where* equipment is, or how the Client groups it. Carries no electrical meaning and is **not** part of the Single Line Diagram. |
| Carries capacity | `blocks.capacity_kwp` is required so PR, CUF and specific yield are reportable per Block. A Client who defines zones will want zone-level performance. |
| Not an access boundary | Plant Assignment stays Plant-level per F-9. No Block-level visibility scoping. |

### 2.3 Device Type catalogue

**Status: CONFIRMED** — supplied by the client. Supersedes the provisional four-type list.

`In Power Path` determines Single Line Diagram membership. Devices outside the power path are real, monitored Devices, but electricity does not flow through them; placing them in the electrical tree would corrupt the diagram.

| Device Type | Full name | In Power Path | Variants |
|---|---|:--:|---|
| `VCB` | Vacuum Circuit Breaker | Yes | — |
| `ISOLATOR` | Isolator / Disconnector | Yes | — |
| `INVERTER` | Inverter | Yes | **`central`**, **`string`** |
| `SMB` | String Monitoring Box | Yes | — |
| `TRANSFORMER` | Transformer | Yes | **`two_winding`**, **`three_winding`** |
| `MFM` | Multi-Function Meter | Yes | — |
| `ABT_METER` | Availability Based Tariff Meter | Yes | — |
| `WMS` | Weather Monitoring Station | No | — |
| `PPC` | Power Plant Controller | No | — |
| `MODULE_TRACKER` | Module Tracker | No | — |
| `UPS` | Uninterruptible Power Supply | No | — |
| `DC_POWER_BANK` | DC Power Bank | No | — |
| `FIRE_SYSTEM` | Fire Detection / Suppression System | No | — |
| `ANNUNCIATOR` | Annunciator Panel | No | — |
| `SLDC_TELEMETRY` | SLDC Telemetry Unit | No | — |
| `MCR_SECTION` | Main Control Room Section | **OPEN-12** | — |
| `ICR_SECTION` | Inverter Control Room Section | **OPEN-12** | — |

*The client's earlier list gave transformer variants as "2 binding" and "3 binding". The correct term is **winding**, and the signal schedule of 10 Sep 2026 now says `2 WINDING/3 WINDING` — corrected at source.*

**Re-confirmed 10 September 2026.** The client's Device List reproduces these 17 Types exactly, with no additions or removals (`TAG_CATALOGUE.md` §1). Their spelling `ISOLATER` is a spreadsheet slip; the canonical term remains `ISOLATOR`.

**OPEN-12 is all but answered.** `MCR SECTION` and `ICR SECTION` appear in a *Device* List, and the schedule instantiates VCBs and MFMs against sections labelled `IC-1/OG-2` — Incomer and Outgoing feeder positions in a switchboard. They are switchgear sections carrying feeders, so they are Devices **in the power path**, with their VCBs and MFMs beneath them via `parent_device_id`. One written confirmation closes it (T-9).

**Variants belong to the Device Model, not the Device.** A given product is always one or the other — a Sungrow SG250HX is always a string inverter. The variant determines which Tags exist and which Single Line Diagram shape is valid; both are Model-level facts.

Two Device Types carry consequences elsewhere:

- **`ABT_METER` is the settlement instrument** — legally sealed, revenue-grade. `MFM` is operational monitoring. **Financial Reports must be calculated from ABT Meter Readings, never MFM Readings.** They differ in accuracy class and only one has commercial standing.
- **`PPC` is the source of curtailment data.** Tender §18 requires Curtailment as a distinct loss category. The Power Plant Controller receives grid setpoints and adjusts Inverters, so it alone knows a reduction was *commanded* rather than a fault.

---

## 3. Domain Model

### 3.1 Entity relationships

```mermaid
erDiagram
    REGION      ||--o{ PLANT        : "contains"
    CLIENT      ||--o{ PLANT        : "owns"
    PLANT       ||--o{ BLOCK        : "divided into (optional)"
    PLANT       ||--o{ DEVICE       : "contains"
    BLOCK       ||--o{ DEVICE       : "contains (optional)"
    DEVICE      ||--o{ DEVICE       : "feeds into (electrical)"
    DEVICE      ||--o{ DEVICE       : "transmits (communication)"
    DEVICE_TYPE ||--o{ DEVICE_MODEL : "categorises"
    DEVICE_MODEL||--o{ DEVICE       : "specifies"
    DEVICE_MODEL||--o{ TAG          : "defines"
    DEVICE      ||--o{ READING      : "produces"
    TAG         ||--o{ READING      : "typed by"
    DEVICE      ||--|| DEVICE_HEALTH: "has one"
    DEVICE      ||--o{ ALARM        : "raises"
    ALARM_RULE  ||--o{ ALARM        : "defines"
    CLIENT      ||--o{ USER         : "employs"
    USER        }o--o{ PLANT        : "assigned to (Employee only)"
```

### 3.2 Complete entity register

| Entity | Canonical Term | Decision | Implementation |
|---|---|---|---|
| `clients` | Client | CONFIRMED | IN SCHEMA *(as `tenants`)* |
| `users` | User | CONFIRMED | IN SCHEMA |
| `roles` | Role | CONFIRMED | IN SCHEMA |
| `permissions`, `role_permissions` | Permission | AGREED | IN SCHEMA |
| `memberships` | *(links User to Client)* | AGREED | IN SCHEMA |
| `user_plant_access` | Plant Assignment | CONFIRMED | IN SCHEMA |
| `regions` | Region | CONFIRMED | SPECIFIED — §3.6 |
| `blocks` | Block | CONFIRMED | SPECIFIED — §3.6 |
| ~~`locations`~~ | *(retired)* | SUPERSEDED | **Do not build** |
| `device_types` | Device Type | CONFIRMED | IN SCHEMA *(needs `in_power_path`, `variant_set`)* |
| `device_models` | Device Model | AGREED | IN SCHEMA *(needs `variant`)* |
| `tags` | Tag | CONFIRMED | IN SCHEMA *(as `tag_definitions`; needs `category`, `min_interval_s`)* |
| `plants` | Plant | CONFIRMED | IN SCHEMA *(needs `region_id`)* |
| `devices` | Device | CONFIRMED | IN SCHEMA *(needs `block_id`, `reports_via_device_id`)* |
| `device_tag_bindings` | Tag Binding | AGREED | IN SCHEMA |
| `readings` | Reading | CONFIRMED | IN SCHEMA *(needs `source_time`)* |
| `mqtt_raw` | Raw Payload Archive | AGREED | IN SCHEMA |
| `agg_1m` | 1-Minute Summary | AGREED | NOT BUILT |
| `agg_15m`, `agg_1h`, `agg_1d` | Summary | AGREED | IN SCHEMA |
| `device_health` | Device Health | AGREED | IN SCHEMA |
| `device_health_events` | Health Transition | AGREED | IN SCHEMA |
| `alarm_rules` | Alarm Rule | CONFIRMED | IN SCHEMA |
| `alarms` | Alarm | CONFIRMED | IN SCHEMA *(as `alarm_events`)* |
| `escalation_policies`, `escalation_steps` | Escalation | AGREED | SPECIFIED — §3.6 |
| `notification_subscriptions` | Notification Preference | AGREED | IN SCHEMA |
| `notification_log` | Notification | AGREED | SPECIFIED — §3.6 |
| `dashboards`, `user_dashboard_access` | Dashboard Assignment | AGREED | SPECIFIED — §3.6 |
| `incident_snapshots` | Incident Snapshot | PROPOSED | SPECIFIED — §3.6 |
| `report_definitions`, `report_schedules`, `report_runs` | Report | AGREED | IN SCHEMA |
| `audit_log` | Audit Record | CONFIRMED | IN SCHEMA |

### 3.3 Invariant rules

**Status: AGREED.** These must hold at all times. Violating any breaks a CONFIRMED requirement.

| # | Rule | Protects |
|---|---|---|
| I-1 | No table, column, or code path is named after a specific Client, Plant, or Device. | F-14 |
| I-2 | No Tag is ever a database column. Tags are rows in `tags`. | F-12, F-14 |
| I-3 | A Device's parent Device must belong to the same Plant. | Single Line Diagram integrity |
| I-4 | Every Client-owned table carries `client_id` and is protected by database-enforced row-level access control. | F-6, F-8, F-9, F-11 |
| I-5 | An Employee with zero Plant Assignments sees zero Plants. Absence of assignment is never full access. | F-9 |
| I-6 | A Guest may only be granted access to a Client flagged as a demonstration Client. | F-10 |
| I-7 | Data ingestion runs as a process separate from the API. | Ingestion must survive API deployment |
| I-8 | Live data streams are scoped per Client and per Plant. Broadcast to all connected users is prohibited. | F-6, F-8, F-9 |
| I-9 | A credential issued by a Client Admin may only be scoped to Plants owned by that Client. | F-15 |
| I-10 | Geographic placement, electrical connection, and communication routing are **three separate relationships**. No column may express another's meaning. | §3.4 |
| I-11 | Financial Reports are computed from ABT Meter Readings, never MFM Readings. | §2.3 |

### 3.4 The three groupings of a Device

**Status:** `block_id` CONFIRMED · `parent_device_id` CONFIRMED · `reports_via_device_id` PROPOSED (OPEN-8).

Every Device belongs to three groupings answering three unrelated questions. They are frequently *not* the same shape, and collapsing any two makes both unanswerable.

| Column | Question | Nature | Used for |
|---|---|---|---|
| `block_id` | **Where is it?** | Geographic | Zone-level KPIs, filtering, navigation |
| `parent_device_id` | **What is it wired into?** | Electrical | Single Line Diagram |
| `reports_via_device_id` | **What transmits it?** | Communication | Credential scope, collector-failure correlation |
| `collector_code` | **What enclosure is it in?** | Communication | The box drawn around it in the diagram; collector-failure correlation |

A North Zone Inverter may be wired to a Meter shared with South Zone Inverters, and transmitted by a PLC covering both zones. Three different answers for one Device.

**`collector_code` is not a fourth grouping.** It is the communication grouping's *name*, sitting beside `reports_via_device_id` rather than replacing it, because the two say different things: "relayed by that datalogger" is a Device-to-Device relationship, "in the same room as that Inverter" is not. A Device may have either, both, or neither, and the health sweep correlates on whichever is present — grouping by the transmitting Device where one is recorded, since it is the more specific claim.

**Status: CONFIRMED (client, 19 Sep 2026) · IN SCHEMA (migration 0022).** The client's statement is direct: *a Collector is a logical box that holds things, and is never a Device.* Commissioning previously registered the `{collector_code}` topic segment as an `MCR_SECTION` Device that everything beneath it pointed at, which put a *room* in the electrical diagram between the Inverters and the meter. It no longer does. A Collector-Device an operator registered deliberately is untouched; `python -m solarcms.cli collectors-from-topics` retires the ones commissioning created, dry-run by default.

**Consequence if `reports_via_device_id` is omitted:** when a Collector fails, every Device it transmits goes silent simultaneously while the equipment continues generating normally. The system then raises one Alarm per silent Device with no indication they share a cause and — more seriously — **records a communication failure as generation downtime**, corrupting the availability figures that performance guarantees are calculated from. Tender §18 lists Communication Loss and Equipment Downtime as *separate* categories; the distinction is unbuildable without this column.

### 3.5 Design rationale

**Status: AGREED.** Why the model is shaped as it is. Each of these is load-bearing.

**`readings` is narrow** — `(time, client_id, device_id, tag_id, value, quality, source_time)`, not a column per metric. Device Models expose different Tag sets: a Weather Station has no voltage, a String Box has no irradiance, a three-winding Transformer reports three windings where a two-winding reports two. A wide table would be mostly NULL and every new Device Model would require a migration. This is I-2, and it is the single decision that makes F-12 and F-14 possible.

**`client_id` is deliberately denormalised onto `readings`** — redundant with `devices → plants → clients`, but it lets row-level security and chunk pruning work without a three-table join on every historical query. The cost is a few bytes per row that compression largely erases.

**`tags` is the canonical metric registry** — every value the platform can display, alarm on, or report is a row there. Adding a metric is an `INSERT`. Each Tag carries its own `rollup_method` (`avg` for power, `last` for cumulative counters, `max` for peaks) because a continuous aggregate cannot infer that from the value alone. Averaging a cumulative energy counter is meaningless.

**`device_tag_bindings` is per-Device, not per-Model.** The Model's Tag defaults are a template; bindings record what a specific Device was *actually* wired as, because field wiring never matches the datasheet. Worked example in §5.2.

**Row-level security enforces isolation, not application code.** The argument is defensibility: a developer who forgets a `WHERE client_id = …` clause gets zero rows, not another Client's generation data. That is a claim worth being able to make to a client. ⚠ **PgBouncer must run in transaction mode** — statement mode leaks the session variable between Clients and defeats the entire model.

**Super Admin is not a Client member.** `users.platform_role = 'super_admin'` sits outside `memberships` entirely; access is granted by a policy predicate, not by rows granting membership of every Client.

**A dashboard position is a slot, not a Tag.** Plants are wired differently — one evacuates through an MCR section fed by two ICR sections, another is a rooftop array whose entire AC side is a net meter — and the dashboard is nonetheless the same screen for all of them, because what varies is not *which* figures matter but *which Device is in a position to report them*. A **slot** (`kpi.current_power`) owns an ordered list of **candidates**, each naming a Device *Type*, a Tag and an aggregation; the first the Plant is actually bound for wins. Three consequences are load-bearing. Candidates name a Type, never a Device or a Plant, so a Plant with three MFMs and a Plant with one resolve through the same row (Guardrail 2). Resolution is planned against *bindings* and only then read against *current values*, which is what separates "this Plant has no settlement meter" from "the settlement meter has gone quiet" — the same blank tile, and entirely different phone calls. And provenance travels with the value, because 6.32 MW measured by a settlement meter and 6.32 MW summed from twelve Inverters are different claims, and whoever is deciding whether to trust the number needs to know which. `PLANT_ENERGY_SOURCE_PRECEDENCE` is this idea applied to one figure by hand; the catalogue generalises it and imports those tuples rather than restating them.

**The Single Line Diagram has two projections, and both are needed.** `parent_device_id` gives the *true* electrical tree, one box per Device, which is the view that answers "which Inverter is the broken one". `device_types.sld_stage` gives the *fixed* four-stage spine — **PV Array → Inverters → Transformer → Grid**, always four, always in that order — which is the view that answers "is this Plant healthy, and how does it compare with the next one". An operator cannot compare two Plants across two differently-shaped diagrams, which is what deriving the shape from the wiring necessarily produces. Every power-path Device folds into exactly one stage by its Type; a stage with nothing in it still renders, marked not instrumented, because on a rooftop Plant that is normal and on an 8 MW Plant it means a Device nobody registered — and hiding it would conceal the second case in order to tidy up the first.

**Alarm deduplication** via a partial unique index on `(rule_id, device_id) WHERE state IN ('active','acknowledged')`. A fault persisting six hours produces one row, not thousands.

### 3.6 DDL for SPECIFIED tables

**Status: as marked per table.** None of these exist in any schema file. Names below are canonical (§1.1), not the reference sketch's.

```sql
-- ── Region (CONFIRMED) ──────────────────────────────────────────────────────

CREATE TABLE regions (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        TEXT        NOT NULL UNIQUE,        -- 'IN-UP', 'IN-HP'
    name        TEXT        NOT NULL,               -- 'Uttar Pradesh'
    country     TEXT        NOT NULL DEFAULT 'IN',
    grid_emission_factor_kg_per_kwh NUMERIC(6,4),   -- CO2-avoided; varies by grid
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE plants ADD COLUMN region_id BIGINT REFERENCES regions(id);


-- ── Block (CONFIRMED) — hangs directly off Plant. No locations level. ───────

CREATE TABLE blocks (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id    BIGINT        NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    plant_id     BIGINT        NOT NULL REFERENCES plants(id)  ON DELETE CASCADE,
    code         TEXT          NOT NULL,            -- 'NORTH-ZONE'
    name         TEXT          NOT NULL,            -- 'North Zone'
    capacity_kwp NUMERIC(10,2) NOT NULL,            -- required: enables per-Block PR/CUF
    UNIQUE (plant_id, code)
);
-- No parent_block_id. Blocks are flat (§2.2).


-- ── The three groupings + catalogue columns (§3.4, §2.3) ────────────────────

ALTER TABLE devices ADD COLUMN block_id              BIGINT REFERENCES blocks(id);
ALTER TABLE devices ADD COLUMN reports_via_device_id BIGINT REFERENCES devices(id);

ALTER TABLE devices ADD CONSTRAINT uq_device_plant UNIQUE (id, plant_id);
ALTER TABLE devices ADD CONSTRAINT fk_parent_same_plant
    FOREIGN KEY (parent_device_id, plant_id) REFERENCES devices (id, plant_id);   -- I-3

ALTER TABLE device_types  ADD COLUMN in_power_path BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE device_types  ADD COLUMN variant_set   TEXT[];
ALTER TABLE device_models ADD COLUMN variant       TEXT;

ALTER TABLE tags ADD COLUMN category TEXT NOT NULL DEFAULT 'performance'
    CHECK (category IN ('performance','electrical','diagnostic','environmental','status'));
ALTER TABLE tags ADD COLUMN min_interval_s INT NOT NULL DEFAULT 60;

ALTER TABLE readings ADD COLUMN source_time TIMESTAMPTZ;   -- device clock; tender §28
-- readings.time remains the authoritative index column = receipt time

ALTER TABLE device_health SET (                            -- hot 150-row table
    autovacuum_vacuum_scale_factor = 0.0,
    autovacuum_vacuum_threshold    = 50
);


-- ── Dashboard-level access (AGREED) — tender §30 ────────────────────────────
-- Independent of user_plant_access: which dashboard TYPES a User may open at
-- all. Enforced in the API route guard, never only by hiding a nav item.

CREATE TABLE dashboards (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE,   -- 'portfolio', 'plant_overview',
    name        TEXT NOT NULL,          -- 'single_plant', 'inverter_monitoring', …
    sort_order  INT  NOT NULL DEFAULT 0
);

CREATE TABLE user_dashboard_access (
    membership_id BIGINT NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
    dashboard_id  BIGINT NOT NULL REFERENCES dashboards(id)  ON DELETE CASCADE,
    PRIMARY KEY (membership_id, dashboard_id)
);
-- No rows + role = 'admin'  → all dashboards.
-- No rows otherwise         → no dashboards. Deny by default (cf. I-5).


-- ── Escalation (AGREED) — tender §23 ────────────────────────────────────────

CREATE TABLE escalation_policies (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id    BIGINT  NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    name         TEXT    NOT NULL,
    scope_type   TEXT    NOT NULL CHECK (scope_type IN ('client','plant')),
    scope_id     BIGINT,                                 -- plant_id when scope_type='plant'
    min_severity TEXT    NOT NULL DEFAULT 'high'
                 CHECK (min_severity IN ('critical','high','medium','low')),
    enabled      BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE escalation_steps (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policy_id      BIGINT NOT NULL REFERENCES escalation_policies(id) ON DELETE CASCADE,
    level          INT    NOT NULL,        -- 1, 2, 3…
    delay_minutes  INT    NOT NULL,        -- unacknowledged time before this step fires
    notify_user_id BIGINT REFERENCES users(id),   -- preferred: a named person
    notify_role_id BIGINT REFERENCES roles(id),   -- coarse fallback
    channel        TEXT   NOT NULL CHECK (channel IN ('email','whatsapp','sms')),
    UNIQUE (policy_id, level)
);
```

⚠ **Escalation and the four-role model.** Tender §23's example escalates Operator → Plant Manager → Management — three distinct roles. The CONFIRMED role model (F-7) has only **Admin** and **Employee** on the client side, so three levels cannot be expressed by role alone. Escalation must therefore be driven primarily by `notify_user_id` (named people), with `notify_role_id` as a coarse fallback. This is a direct consequence of the four-role decision and should be raised alongside OPEN-2.

```sql
-- ── Notification history (AGREED) — tender §24 ──────────────────────────────

CREATE TABLE notification_log (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id         BIGINT      NOT NULL,
    alarm_id          BIGINT      REFERENCES alarms(id) ON DELETE SET NULL,
    report_run_id     BIGINT      REFERENCES report_runs(id) ON DELETE SET NULL,
    recipient_user_id BIGINT      REFERENCES users(id),
    channel           TEXT        NOT NULL CHECK (channel IN ('email','whatsapp','sms')),
    message           TEXT        NOT NULL,
    escalation_level  INT,                            -- NULL if not from an Escalation Step
    sent_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    delivery_status   TEXT        NOT NULL DEFAULT 'queued'
                      CHECK (delivery_status IN ('queued','sent','delivered','failed')),
    failure_reason    TEXT
);
CREATE INDEX idx_notification_log_client ON notification_log (client_id, sent_at DESC);


-- ── Incident evidence (PROPOSED — OPEN-6) ───────────────────────────────────
-- Freezes the raw Reading window around a High/Critical Alarm to object storage
-- before 30-day raw retention (§5.3) ages it out.

CREATE TABLE incident_snapshots (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id        BIGINT      NOT NULL,
    alarm_id         BIGINT      REFERENCES alarms(id) ON DELETE SET NULL,
    device_id        BIGINT      NOT NULL REFERENCES devices(id),
    window_start     TIMESTAMPTZ NOT NULL,            -- ~15 min before trigger
    window_end       TIMESTAMPTZ NOT NULL,            -- ~15 min after
    devices_included BIGINT[]    NOT NULL,            -- faulted + siblings + parent + WMS
    artifact_url     TEXT,
    row_count        INT,
    state            TEXT        NOT NULL DEFAULT 'queued'
                     CHECK (state IN ('queued','captured','failed')),
    captured_at      TIMESTAMPTZ
);
```

### 3.7 Dropped from consideration

**`data_source_connections`** — proposed while REST and SQL Server ingestion were in scope, to decouple "how does this Device's data arrive" from the Device row. **Dropped** once F-3 confirmed MQTT-only: `devices.source_address` already *is* that mapping (the MQTT topic), leaving the abstraction nothing to do.

**`locations`** — see §2.1. Retired; Block covers the case.

**A drag-and-drop dashboard builder** — the shape the incumbent product takes, and the obvious answer to "every Plant is different". **Dropped.** A canvas makes each Plant a bespoke artefact that somebody has to build before the Plant is usable and that nobody can compare against another; two Plants laid out by two engineers answer the same question in two places, and a Portfolio view over them is not possible at all. It also moves the decision about *what a number means* to whoever last dragged a tile. Replaced by slot resolution (§3.5): the layout is fixed in code, the sources are configuration, and per-Plant deviation is a row in `plant_dashboard_slot_overrides` carrying a `note` saying why — expected to be empty for almost every Plant. That it is usually empty is precisely what distinguishes it from a per-Plant dashboard, which Guardrail 2 forbids.

---

## 4. Roles and Access

### 4.1 Role definitions

**Status: CONFIRMED** (F-7, F-10, F-11).

| Role | Belongs To | Plant Visibility | Set By |
|---|---|---|---|
| **Super Admin** | The platform operator, not a Client | Every Plant of every Client | Platform |
| **Admin** | One or more Clients | Every Plant owned by that Client, automatically | Super Admin |
| **Employee** | Exactly one Client | Only explicitly assigned Plants. Zero assignments means zero Plants. | Client Admin |
| **Guest** | A demonstration Client only | Only demonstration Plants. Never real Client data. | Super Admin |

**SUPERSEDED:** an earlier role set of *Administrator, Operator, Management, Read-Only*. **See OPEN-2** — the tender names that five-role set, which conflicts with F-7.

### 4.2 The four independent access dimensions

**Status: AGREED.** Four separate questions. A User must pass all four.

| # | Dimension | Question | Mechanism |
|---|---|---|---|
| A-1 | Client | Which Client's data may this User reach at all? | `memberships` |
| A-2 | Plant | Within that Client, which Plants? | Role = Admin → all. Otherwise `user_plant_access` |
| A-3 | Dashboard | Which dashboards may this User open? | `user_dashboard_access` |
| A-4 | Action | What may this User do with what they can see? | `roles` → `role_permissions` → `permissions` |

All four are enforced at the API **and** database layers. Hiding a menu item is not an access control and satisfies none of them.

### 4.3 Action permissions

**Status: AGREED.** `role_permissions` composes any role from these freely — a custom role is not a schema change.

| Permission | Grants |
|---|---|
| `dashboard.view` | Open an assigned dashboard |
| `alarm.acknowledge` | Acknowledge or clear an Alarm |
| `data.export` | Export data as CSV or Excel |
| `report.generate` | Run or schedule a Report |
| `config.modify` | Change Plant, Device, or Tag configuration |
| `user.manage` | Create and edit Users, assign Roles |
| `plant.manage` | Onboard, edit, or decommission a Plant (held by Client Admin per F-15) |
| `system.admin` | Platform-level administration |

---

## 5. Data Lifecycle

### 5.1 Ingestion contract

**Status: PROPOSED.** Implementation: **NOT BUILT.** This is an interface contract with field hardware — once Devices are commissioned and publishing, changing it means revisiting every site. Settle before the first Plant goes live.

**Topic format**

```
scms/v1/{client_code}/{plant_code}/{collector_code}/{device_code}
```

Example: `scms/v1/vardhman/plant-015/plc-01/INV-01`

The topic is the **sole** means of identifying origin. The payload is never inspected to determine Client, Plant, Collector, or Device.

**The `collector_code` segment is deliberate.** It makes the communication path *self-declaring* — every message states which Collector transmitted it, so `reports_via_device_id` (§3.4) populates from the data stream rather than a hand-maintained spreadsheet, and can never drift. Where a Device publishes directly with no intermediate Collector, `collector_code` equals its own `device_code`; no special handling needed.

§9.3 shows the client's Tag names already begin `PLC1.`, so Collector identity exists in their system today. **Requires confirmation that `PLCn` denotes physical hardware rather than a naming convention — OPEN-8.**

**Credential model**

| Rule | Detail |
|---|---|
| Credential unit | One per **publishing endpoint** — whatever physically opens the broker connection. Usually a Collector transmitting for many Devices; occasionally a single Device. |
| Issued by | The CMS, automatically, when the endpoint is registered. Never created by hand in the broker. |
| Authority | The broker authenticates **against the CMS**. It holds no independent user list. Registering an endpoint creates access; decommissioning revokes it. |
| Scope | Constrained to the address space of the Plant or Client it belongs to, per I-9. |
| Disclosure | Shown once at creation, stored irreversibly. Lost credentials are regenerated, never retrieved. |

Maintaining a separate user list inside the broker guarantees drift within weeks — credentials that can publish but aren't registered, and registered Devices whose credentials were never created.

**Unknown topic handling**

A message on a topic absent from the Device register is **quarantined to `mqtt_raw` and raises an Alarm**. It is never attributed to a Client by inference. A wrong inference silently merges one Client's data into another's history.

### 5.2 Path of one Reading

**Status: AGREED.** Implementation: **NOT BUILT.**

```mermaid
flowchart LR
    D["Device"] -->|MQTT QoS 1| B["Broker"]
    B --> W["Ingestion Service"]
    W -->|"decode via<br/>tag bindings"| W2["Scaled Reading"]
    W2 --> R["Redis<br/>current value"]
    W2 --> T["TimescaleDB<br/>readings"]
    W2 --> A["Alarm Engine"]
    W2 --> Q["mqtt_raw<br/>archive"]
    R --> WS["Live stream<br/>Client + Plant scoped"]
    T --> API["History API"]
    A --> N["Notification"]
```

Three independent consumers, none blocking another. **The Alarm Engine reads the stream, not the database**, so Alarm latency is unaffected by write batching.

**Worked decoding example.** A payload arrives for `INV-01` containing `pa: 1985`. That Device's binding resolves `pa → AC_ACTIVE_POWER` at scale `0.1`, giving **198.5 kW**. `INV-02` — same Model, same Plant, newer firmware — binds the *same* Tag to source key `P_ac` at scale `1.0`. Both are correct, because the binding is per-Device. This is why §3.5 insists bindings are not Model-level.

### 5.3 Retention

**Status: AGREED.** Implementation: **NOT BUILT** — the reference sketch specifies 90-day raw and no 1-minute tier.

| Tier | Resolution | Retention | Serves |
|---|---|---|---|
| `readings` | Native (1–5 s) | **30 days** | Fault investigation, warranty evidence |
| `agg_1m` | 1 minute | 1 year | Recent trends, Plant view. Compressed after 2 days since v4.1 (0038); one year kept — at launch size compression alone is enough (`CAPACITY_AND_DEPLOYMENT.md` §8). |
| `agg_15m` | 15 minutes | 3 years | Week and month views |
| `agg_1h` | 1 hour | **10 years** | Year view, Reports |
| `agg_1d` | 1 day | **10 years** | Portfolio trends |
| `mqtt_raw` | Native | 90 days | Replay after a binding correction |

Each aggregate stores `avg_value`, `min_value`, `max_value`, `last_value`, `sample_count`. A continuous aggregate cannot branch on `tags.rollup_method`, so all four are stored and the read path selects.

**Sizing.** At 5-second publishing across 150 Devices, 30 days of raw is roughly 2.3 billion rows — about **10 GB compressed**. Full fidelity exactly where anyone would query it, with F-13's 10-year mandate carried entirely by the hourly and daily tiers.

**The gap this creates:** raw detail for an event older than 30 days is gone. **Mitigation (PROPOSED, OPEN-6):** on any High or Critical Alarm, or a Device Health transition to `offline`/`degraded`, capture the ±15-minute raw window for the faulted Device plus its siblings, parent, and local Weather Station, and freeze it to object storage before retention removes it. Severity-gated, so Low and Medium Alarms trigger nothing — keeping the cost to a few GB per year.

**`mqtt_raw` is the only path back to correct history** if a binding scale factor is later found wrong.

### 5.4 What is discoverable from the broker, and what is not

**Status: AGREED.** Recorded because "we will find that out from the data" is right for some questions and dangerously wrong for others.

| Discoverable by observing the stream | Requires the client to tell us |
|---|---|
| Whether a Tag climbs monotonically (counter) or fluctuates (instantaneous) | The **scaling factor** of each Tag. *(Units were supplied on 10 Sep 2026 — `TAG_CATALOGUE.md`. Scaling was not, and remains the dangerous half: a unit says what `11.37` means, a scale says whether the register holds `11.37`, `1137` or `11370`.)* |
| Which Devices publish, and how often | The **rollover maximum** of a counter, and whether resets are planned |
| Whether a value resets at midnight | Whether a reset is a **rollover or a meter replacement** — identical in data, opposite in meaning |
| Approximate magnitude and plausible range | Which meter's register is **commercially binding** (ABT Meter vs MFM) |
| Which Collector transmitted a Device, once `collector_code` is in the topic | Whether `PLCn` denotes **physical hardware** |
| That two Tags correlate | The client's **formula** for PR, CUF, or Availability |

**Observation reveals the _shape_ of the data. It cannot reveal _meaning_, and it cannot reveal _edge cases that have not yet occurred_.**

1. **Observation is retrospective.** It needs data already flowing, so it cannot inform decisions taken before the first Plant publishes. Everything in the right column is a blocker, not a discovery task.
2. **Edge cases surface once, in production, months later.** A mishandled counter rollover produces a single enormous negative energy value on the day it happens. There is no earlier signal.

Both are cheap to defend against — detect counter-versus-instantaneous automatically, treat any negative energy delta as suspect rather than data — but neither substitutes for the answers.

---

## 6. Workflows

**Status: AGREED.** All **NOT BUILT**.

### 6.1 Telemetry ingestion

```mermaid
sequenceDiagram
    participant C as Collector (PLC)
    participant B as Broker (ours)
    participant W as Ingest Worker
    participant R as Redis
    participant T as TimescaleDB
    participant S as Live Stream

    C->>B: publish (QoS 1, per-Device topic)
    B->>W: deliver
    W->>W: parse topic → resolve Device (cached)
    W->>W: apply tag bindings: scale, offset,<br/>quality, min_interval_s throttle
    W->>R: update live:device:{id}
    W->>W: buffer rows (2 s / 5000 rows)
    W->>T: COPY batch → readings + mqtt_raw
    W->>B: ACK only after commit
    R-->>S: ws:fanout pub/sub
    S-->>S: deliver to Client+Plant room only
```

Acknowledging only after commit means a crash causes redelivery rather than loss — which is why the batch window is 2 seconds, not 2 minutes.

### 6.2 Rollup cascade

```mermaid
flowchart LR
    R["readings<br/>native"] -->|continuous aggregate| M1["agg_1m"]
    M1 --> M15["agg_15m"]
    M15 --> H1["agg_1h"]
    H1 --> D1["agg_1d"]
    R -.30 days.-> X1["dropped"]
    M1 -.1 year.-> X2["dropped"]
    M15 -.3 years.-> X3["dropped"]
    H1 & D1 -.10 years.-> K["retained"]
```

### 6.3 Device Health detection

```mermaid
flowchart TD
    S["Periodic sweep (60 s)"] -->|last_seen_at vs<br/>expected_interval_s| H["device_health"]
    H -->|status change| E["device_health_events"]
    E -->|time-weighted| A["Availability %"]
    E -->|several Devices sharing<br/>reports_via_device_id| C["ONE Collector Alarm<br/>classified: communication loss"]
    E -->|offline / degraded| SN["incident_snapshots<br/>(PROPOSED)"]
```

A Device that stops transmitting generates no message and therefore triggers nothing. **The sweep is the only mechanism that detects a silent Device.** `frozen_tag_count` catches the opposite failure: a Device reporting on schedule with a value that has not changed — a stuck sensor, which every other check reads as healthy.

### 6.4 Alarm lifecycle

```mermaid
flowchart LR
    Ev["Rule evaluation<br/>on ingest stream"] -->|breach held for<br/>duration_s| Op["alarms: active"]
    Op -->|High/Critical| Sn["incident_snapshots<br/>±15 min"]
    Op -->|unacknowledged,<br/>delay elapsed| E1["Escalation L1"]
    E1 -->|still unacknowledged| E2["L2"]
    E2 -->|still unacknowledged| E3["L3"]
    E1 & E2 & E3 --> Lg["notification_log"]
    Op -->|User acknowledges| Ak["acknowledged"]
    Ak -->|condition clears,<br/>hysteresis| Rs["resolved"]
```

| Stage | Trigger | State |
|---|---|---|
| Raise | Alarm Rule breached beyond its debounce period | `active` |
| Notify | Immediately on raise | One `notification_log` row per recipient per channel |
| Escalate | Unacknowledged past a configured delay | Next Escalation Step fires |
| Acknowledge | A User with `alarm.acknowledge` acts | `acknowledged` |
| Resolve | Condition clears past hysteresis | `resolved` |

One Alarm Rule breaching continuously on one Device produces **exactly one** Alarm, not one per Reading. Escalation is gated by `min_severity`; a Low-severity Alarm never escalates.

**Which Alarm Rule applies to a Device.** AGREED (development team, 25 Sep 2026) / BUILT. A rule has an **owner** — the platform (`client_id` NULL, inherited by every Client) or one Client (reaches that Client's Devices only) — and a **scope**: `device`, `plant`, `device_type`, `client` or `global`. Among the rules that reach a Device, one wins per rule code: **the narrowest scope wins** (device → plant → device_type → client → global), and **at the same scope a Client's own rule beats the platform default**. Ownership never outranks scope, so a Client rule wider than the default it meant to replace does not replace it. Rules with different codes all apply. The same precedence governs the per-Reading rules and the absence rules (`COMM_LOST` and its siblings). An open Alarm belongs to the **code**, not to the rule that raised it: when a Client's rule takes over from the default, an Alarm already open stays the one Alarm for that fault and closes when the fault clears (v3.5).

### 6.5 Client and Plant onboarding

```mermaid
flowchart TD
    A["Super Admin creates Client<br/>status: onboarding"] --> B["Assign Region,<br/>create Plant — status: draft"]
    B --> C["Optional: define Blocks"]
    C --> D["Import Devices; record<br/>parent_device_id and Collector"]
    D --> E["Configure tag bindings<br/>per Device"]
    E --> F["status: commissioning<br/>validate live data"]
    F -->|checks pass| G["status: active<br/>counts toward Portfolio"]
    G --> H["Client Admin invites Employees,<br/>assigns Plants"]
```

| Step | Result |
|---|---|
| 1 | Client status `onboarding` |
| 2 | Plant status `draft` |
| 3 | Blocks defined, or skipped entirely (§2.2) |
| 4 | Single Line Diagram becomes renderable |
| 5 | Readings become decodable |
| 6 | Plant `commissioning` — **excluded from Portfolio totals** |
| 7 | Plant `active` — included |
| 8 | Employees gain scoped access per I-5 |

A Plant in `draft` or `commissioning` is excluded from Portfolio aggregates, so a half-mapped Plant never drags fleet PR down.

### 6.6 Reporting

```mermaid
flowchart LR
    D["report_definitions<br/>template + query spec"] --> S["report_schedules<br/>cron + recipients"]
    S -->|fires| R["report_runs<br/>queued → running"]
    R -->|query agg_1h / agg_1d| Rn["render PDF / XLSX"]
    Rn --> O["object storage"]
    O --> Ds["distribute:<br/>email / WhatsApp"]
    Ds --> L["notification_log"]
```

Reports render from aggregate tiers, **never raw `readings`** — a monthly all-Plant Report is a query over `agg_1d`, not a scan of billions of rows. Financial Reports use ABT Meter Readings only (I-11).

### 6.7 Request-time isolation

```mermaid
flowchart LR
    Q["API request"] -->|verify JWT| C["extract client_id, role,<br/>user_id, platform_admin"]
    C -->|SET LOCAL app.*| P["PgBouncer<br/>TRANSACTION mode"]
    P --> DB[("PostgreSQL")]
    DB -->|RLS on every table| Rw["Client- and Plant-scoped rows"]
```

---

## 7. Requirements Traceability

Against the tender. Clause numbers are the tender's own.

| Clause | Requirement | Status |
|---|---|---|
| §5 | Plant hierarchy | **Covered** — seven levels CONFIRMED (§2.1); `regions` and `blocks` SPECIFIED (§3.6) |
| §6 | Config-driven architecture, no per-Plant dashboards | **Covered** — `device_models` / `tags` / `parent_device_id`; enforced by I-1, I-2 |
| §7 | Dashboard set (Portfolio / Overview / List / Single Plant / SLD) | **Covered** — all five BUILT as distinct screens. ⚠ The tender does not define Overview against List; the split is PROPOSED (OPEN-23) |
| §8 | Per-Inverter monitoring, comparison and ranking | **Covered** — unblocked by F-18. ⚠ Ranking is only valid within an Inverter variant (OPEN-13). A period ranking — generation, availability, PR, downtime, loss — is PROPOSED / BUILT (v4.2) |
| §9–§11 | MFM / SMB / WMS monitoring | **Covered** — data entry against `tags`, no schema change |
| MQTT | Broker, pub/sub, QoS, TLS, reconnect | **Covered** — §5.1; we operate the broker (F-17) |
| REST API / SQL Server ingestion | — | **Out of scope** — F-3, F-16. See OPEN-7 |
| §13 | Common acquisition layer: mapping, normalisation, scaling | **Covered** — `device_tag_bindings`; MQTT-only simplifies fully |
| §14 | Max 1-minute interval, configurable polling, retry, timeout | **Covered** — `devices.expected_interval_s`, `tags.min_interval_s` |
| §15 | Good / Bad / Uncertain data quality | Partial — `readings.quality` specified; in-band `LINK_STS` (§9.7) not yet mapped |
| §17 | 10-year retention, fast retrieval, aggregation | **Covered** — §5.3 tier cascade |
| §18 | PR / CUF / Availability / losses, formulas documented | **Blocked** — OPEN-16. Inputs exist; formulas are the client's to supply |
| §18 | Curtailment as a distinct loss category | **Covered** — `PPC` is the source (§2.3) |
| §18 | Communication Loss vs Equipment Downtime as separate categories | **Depends on OPEN-8** — requires `reports_via_device_id` (§3.4) |
| §18 | CO₂ avoided | **Covered** — `regions.grid_emission_factor_kg_per_kwh` (§3.6) |
| §22 | Notification config: channel, recipient, template, priority | Partial — `notification_subscriptions` needs `priority` and `message_template` |
| §23 | Alarm escalation, configurable delay / recipient / method | SPECIFIED (§3.6). ⚠ Three levels cannot be expressed by role under the four-role model |
| §24 | Notification delivery history | SPECIFIED — `notification_log` (§3.6) |
| §25 | Full Report catalogue | **Covered by design** — `report_definitions` is generic |
| §26–§27 | Export formats, scheduling, distribution | **Covered** — `report_runs`, `report_schedules` |
| §28 | Source timestamp retained, NTP, `DD-MM-YYYY` display | **Covered** — `readings.source_time` vs `time` (§3.6); display is frontend |
| §29 | Multi-user, roles, custom roles | **Covered** — `roles` is a table, not an enum. ⚠ Conflicts with tender's five-role list: OPEN-2 |
| §30 | Per-User dashboard access, API-enforced | SPECIFIED — `dashboards` / `user_dashboard_access` (§3.6), A-3 |
| §32 | Action-level permission | **Covered** — §4.3 |
| §33 | Audit trail including login / logout / failed login | Partial — `audit_log` exists; login events need the auth flow (§8.2) |
| — | Search, filter, sort, export | **Covered by design** — falls out of existing indexes |

---

## 8. Open Items

### 8.1 Open decisions — require a client answer

**No work may proceed on any of these until resolved.**

| # | Question | Blocks | Recommendation |
|---|---|---|---|
| **OPEN-15** | What unit and scaling factor applies to each Tag? | Every displayed value, Alarm threshold, and Report | **Half answered (10 Sep 2026).** Units supplied for 7 of 17 Device Types in `TAG_CATALOGUE.md`; **scaling factors and valid ranges were not** — the sheet's Range column is blank throughout. Still blocking: a unit says what `11.37` means, a scale says whether the register holds `11.37` or `11370`. Four supplied units are also self-evidently wrong (T-4 to T-7) |
| **OPEN-16** | The client's exact formulas for PR, CUF, Availability | Tender §18; whether our figures reconcile with the client's existing reports | **PR answered (16 Sep 2026)**, in the third revision's FORMULA column: `(TODAY_ENERGY/(CUMMULATIVE GHI * DC CAPACITY)) * 100.0`. Verified against their own published figure. Built as a derived Tag. **CUF is still open** — marked "Need to Calculate" with a blank formula cell (T-16) — and **Availability is untouched**. Our IEC 61724 PR is retained beside theirs rather than replaced, so a divergence is visible instead of silent |
| **OPEN-22** | Is the `DASHBOARD` row in the Device List a physical panel that publishes these figures, or the values the client expects *us* to compute? | Whether `PLANT_KPI` Devices are computed or bound to a topic | **Built as computed** (`services/plant_kpi.py`), because the figures are derivable from Devices the Plant already has and a panel we cannot see cannot be relied on. If it is a real publisher, it becomes an ordinary Device with bindings and the computation stands down for that Plant — a binding change, not a rework (T-18) |
| **OPEN-23** | Tender §7 lists **Plant Overview** and **Plant List** as separate dashboards but never says how they differ. What does the client expect of each? | Which screen a User granted one code and not the other sees; whether the two codes stay distinct | ⚠ PROPOSED and BUILT (17 Sep 2026): three altitudes. `portfolio` answers *how is the fleet doing* (totals, no per-Plant rows); `plant_overview` answers *which Plant needs me now* — one card per Plant, ordered by open-Alarm severity then offline Devices, never by a KPI (an undefined PR is every Plant's normal night-time state); `plant_list` answers *work through the Plants* — the sortable, filterable, exportable table. Both draw the same data (`usePlantFleet`), so no figure appears on one that the other lacks and OPEN-14/15/16 are untouched. Until this landed the two codes rendered one component with different headings — two menu entries opening the same screen. If the client meant something else by Overview, one component changes and the codes stand |
| **OPEN-24** | PV strings: (a) do the Inverters publish per-string values, and under which exact payload keys (the schedule says `PV1 CURRENT`; the broker uses short keys like `PAC`, and none has been observed)? (b) How many strings does each Inverter have, and is `PVn` one string or an MPPT input with several in parallel? (c) Units and scaling of `PVn` current, voltage and power (V here against kV for the aggregate, T-6)? (d) What makes a string *weak* — threshold, compared against what (same Inverter, same MPPT, an SMB, or expected current from irradiance), minimum light, and for how long? (e) What current counts as *none* (CT offset)? (f) Which strings must not be compared because they differ by design (orientation, module count or type)? (g) Should a weak or dead string raise an Alarm, per string or per Inverter? | String Analysis verdicts; `STRING_CURRENT_DEVIATION` evaluation; `devices.string_count` on the client's Plant | ⚠ PROPOSED and BUILT (30 Sep 2026, v3.7): the schedule's key names, *low* = more than `STRING_DEVIATION_FRACTION` (20%) below the median of the same Inverter's producing strings, judged while generating and once that median is ≥ `STRING_LOW_MIN_MEDIAN_A` (2 A); *no current* = exactly zero while generating; no Alarm raised. Every answer is a constant in `assumptions.py` or a binding, not a rework. Related: OPEN-13 (central Inverters would put strings on SMBs), OPEN-17 (the SMB signal list). **(a) observed 6 Oct 2026 (v3.9):** per-string figures arrive on separate topics (`…_STRING16`/`…_STRING28`) under `I{n}`/`P{n}`, bound to the Inverter's `PVn_CURRENT`/`PVn_ACTIVE_POWER`; still to be confirmed by the client, and (b)–(g) stand |
| **OPEN-14** | Energy as cumulative counters or instantaneous power? If counters: rollover maximum, planned resets, and which register is commercially binding? | Daily/monthly energy, Financial Reports, invoice reconciliation | Partly discoverable; rollover maximum, resets, and ABT-vs-MFM precedence are **not** (§5.4) |
| **OPEN-2** | Tender names five roles; client confirmed four. Which governs? | §4.1, all access control, §3.6 escalation design | Client's four-role model is CONFIRMED and more recent. Needs **written** confirmation that it overrides the tender text |
| **OPEN-8** | Does `PLCn` denote physical hardware, or only a naming convention? | §3.4, §5.1 `collector_code`, tender §18 loss categories | Narrowed — the topic segment makes the mapping self-declaring. One confirmation needed: that `PLC1` is a real box |
| **OPEN-12** | Are `MCR_SECTION` and `ICR_SECTION` Devices, or rooms? | §2.3 | **All but answered (10 Sep 2026).** They appear in the client's *Device* List, and VCBs and MFMs are scheduled against `IC-1/OG-2` feeder positions within them — so they are switchgear sections, Devices in the power path. Awaiting written confirmation only (T-9) |
| **OPEN-13** | Central Inverters, string Inverters, or both? | Single Line Diagram shape, Tag sets, Inverter ranking | Central Inverters have String Boxes beneath them; string Inverters usually none. Ranking is only valid within a variant |
| **OPEN-10** | Is hydro generation in scope? | Device Type catalogue, Tag definitions, product naming | §9 shows the client monitors hydro alongside solar. The design absorbs it without code changes, but "SolarCMS" would be the wrong name |
| **OPEN-11** | Is `HP_S_SLDC` a Region, a Client, or a regulatory reporting group? | §2.1 hierarchy mapping | Partly answered — `SLDC_TELEMETRY` being a Device Type suggests a regulatory reporting group, matching none of our seven levels |
| **OPEN-1** | Canonical term: **Tag** or **Parameter**? | §1.1, §1.4, all schema naming | **Tag.** The client's application, SQL Server table, column headings, and engineers all say Tag (§9.3). Adopted throughout v2.0; confirm to close |
| **OPEN-4** | Must a Guest be restricted to a demonstration Client, enforced by the database? | I-6, §4.1 | Yes, enforced. Granting a Guest real Client access exposes generation and financial data to a third party |
| **OPEN-5** | Are the §1.4 renames approved? | Every subsequent schema change | Approve now. Zero cost today; permanent after go-live |
| **OPEN-6** | Is `incident_snapshots` adopted? | Warranty evidence beyond 30 days | Adopt. Without it, raw evidence for any fault older than 30 days is unrecoverable |
| **OPEN-7** | Do the tender's REST API and SQL Server clauses need a written "not applicable" response? | Tender submission only, not the build | Confirm with the tender owner. F-3 and F-16 make them out of scope technically |

| **OPEN-17** | Signal lists for the Device Types not yet supplied — **`SMB` first**; also `DC_POWER_BANK`, `ANNUNCIATOR` (blank rows), the rest of `SLDC_TELEMETRY`. *Narrowed 11 Sep: `ABT_METER` supplied — identical to MFM (`TAG_CATALOGUE.md` §2.12).* | Tender §10 (String Box monitoring), tender §8 | Partly answered. Financial Reports are unblocked on the signal side (the ABT Meter carries EXPORT/IMPORT kWh); `SMB` still carries the string currents the String Current Deviation rule compares, and remains blocking |
| **OPEN-18** | ~~Do `TRANSFORMER` and `VCB` expose any analogue value?~~ **Transformer: yes** — `OTI TEMP`, `WTI-1 TEMP`, `WTI-2 TEMP` in °C (second sheet revision, 11 Sep). **VCB: entirely DI.** Remaining: the Transformer's alarm / trip **setting**, so a threshold rule matches its protection. | §12.3 Alarm seeds, alarm engine design | Partly answered. The DI `ALARM` / `TRIP` contacts remain the authoritative Transformer rule (they fire at the protection setting); an analogue threshold on `OTI_TEMPERATURE` is now *possible* but its value is unknown — see `TAG_CATALOGUE.md` §5.2 |
| **OPEN-19** | Is `BATTERY CHARGER` a Device Type, a Device Model, or a sub-assembly of `UPS` / `DC_POWER_BANK`? | Device Type catalogue | It appears as a signal group but not in the Device List. F-12 makes adding a Type cheap; the signals simply cannot be bound until it is placed |
| **OPEN-20** | Which commercial fields does a Client record actually need, and which are mandatory? GSTIN, client account number, billing contact and contract validity are **PROPOSED** (operator request, 12 Sep) and built as optional. Also: what should happen when a contract lapses — is it a `status` transition, a warning, or nothing? | `clients` schema (migration 0019), onboarding form | Built permissively: every field NULLABLE, nothing reads them in a formula, and expiry has no behaviour attached. If the client's onboarding sheet names different fields this is additive, not a rework |
| **OPEN-21** | Is the *planned* Device count per Plant a figure the client supplies, and does it come per Device Type or as a single "number of inverters"? **PROPOSED**, built as `plant_device_counts` rows keyed on Device Type (migration 0019). | Onboarding, commissioning progress | Rows not columns, so a new Device Type needs no migration. The planned figure is deliberately separate from `count(*)` on `devices`: the gap between them is what remains to be commissioned |

**Resolved:** OPEN-3 (hierarchy — §2.1), OPEN-9 (per-Device Readings — F-18).

### 8.2 Not yet designed — engineering work, no client input needed

| Item | Note |
|---|---|
| **Auth flow** | JWT issuance, refresh, and resolving `platform_role` / `memberships` into RLS session variables. Specified in `BACKEND_SPEC.md` §8.1; tender §33's login/logout/failed-login audit events depend on it |
| **Formulas methodology document** | Tender §18 requires the calculation methodology be documented — a written deliverable separate from any table. Blocked on OPEN-16 |
| **Incident snapshot worker** | If OPEN-6 is adopted, the worker that queries the raw window and writes to object storage |
| **Escalation scheduler** | Periodic job comparing `alarms.opened_at` (still `active`) against each Step's `delay_minutes` |
| **Collector-failure correlation** | The rule that turns several simultaneous silences sharing a `reports_via_device_id` into one Alarm classified as communication loss (§6.3) |
| **WhatsApp provider** | Business API requires an approved provider and per-template review, with weeks of lead time. Client has deferred the choice |

---

## 9. Evidence

Observations from client screenshots dated 6 September 2026. **These record the client's existing systems. They are not decisions.** They inform OPEN-8 and OPEN-10 through OPEN-16.

### 9.1 Source

Two photographs of a Windows application titled **"OPC to API Execution Monitor"** — a Tag Management tab, and an execution status panel showing a live request payload.

### 9.2 The client's existing pipeline

```
PLC (OPC) → Ability_PLC.dbo.ItemMaster (SQL Server) → JSON POST → data collection endpoint
```

Visible figures: 1,548 Tags · 156,531 executions · 2 failures · 441 ms cycle duration.

Per F-16 this pipeline is **upstream of our boundary** and remains the client's responsibility.

### 9.3 Tag naming structure

```
PLC1 . Application . HP_S_SLDC . Martand_Green_Energy_Solar_1MW . TOTAL_ACTIVE_POWER
 │         │             │                     │                          │
 PLC    CODESYS       Grouping               Plant                       Tag
                    (OPEN-11)
```

| Segment | Observed | Maps to |
|---|---|---|
| Grouping | `HP_S_SLDC`, `HP_Hydro` | Unresolved — OPEN-11 |
| Plant | `Martand_Green_Energy_Solar_1MW`, `SARASWATI_SOLAR_1MW`, `HYSRUND_SHEP` | Plant |
| Tag | `TOTAL_ACTIVE_POWER`, `M1_ACT_PWR` | Tag |

Their Tag Management screen labels the composite `HP_Hydro.HYSRUND_SHEP` as **"Company Name"** — grouping plus Plant. That composite is their current segregation key. Their consistent use of "Tag" is the evidence behind OPEN-1.

### 9.4 Device identity is embedded in the Tag name

Hydro Tags read `M1_ACT_PWR`, `M2_ACT_PWR`, `M1_VCB` — `M1` and `M2` being separate machines, i.e. separate Devices. **Device identity is a naming convention inside the Tag string, not a field.** Extracting it requires parsing, and any Plant naming things differently breaks the parser. This is precisely what the §5.1 topic format eliminates.

Solar Tags in the sample carried no Device segment at all — only `{Plant}.{Tag}`. F-18 confirms this changes.

### 9.5 Data quality problems in a single payload

| Tag | Value | Problem |
|---|---|---|
| `TOTAL_REACTIVE_POWER` | `3.29151E-41` | Denormalised float — wrong register offset or uninitialised memory |
| `VOLTAGE_RY` / `YB` / `BR` | `10.92`, `10.99`, `10.88` | Almost certainly kV, not V. **No unit is declared anywhere in the payload** |
| `WIND_SPEED`, `WIND_DIRECTION`, `AMBIENT_TEMPERATURE` | `0`, `0`, `0` | Dead sensors or unconnected defaults |
| all values | `"336"`, `"339.5432"` | Transmitted as strings, not numbers |

This validates `readings.quality` and the `valid_min` / `valid_max` bounds on Tags — `3.29151E-41` is exactly what they exist to catch — and it is the concrete basis for OPEN-15.

### 9.6 Batches span multiple Plants

A single POST contained Tags for both `Martand_Green_Energy_Solar_1MW` and `SARASWATI_SOLAR_1MW`. Segregation therefore depends entirely on parsing the Tag string correctly — materially more fragile than §5.1's topic-based segregation, where the broker enforces separation before the payload is read.

### 9.7 Continuity with the prototype

`VOLTAGE_RY`, `VOLTAGE_YB`, `VOLTAGE_BR`, `TOTAL_ACTIVE_POWER`, `TOTAL_APPARENT_POWER` match the field names in the existing prototype's `App.jsx` — its simulator was modelled on this payload shape.

`LINK_FAIL` and `LINK_STS` are communication-health Tags arriving **in band**. Device Health therefore has a data source in addition to staleness detection (tender §15).

---

## 10. Change Log

| Version | Date | Change |
|---|---|---|
| **4.24** | 27 Dec 2026 | **v4.22 and v4.23 corrected after an independent review, before merge.** BUILT. Ten defects found and confirmed by reviewing agents, each fixed with a test. **Wrong values prevented:** (1) a cut-off message is read only when what follows its last finished reading is *one unfinished reading and nothing else* — `{"CE": 370,091.0, …}` had parsed up to its first comma as `CE = 370`; a message with its closing brace, a trailing comma or a bad token is malformed and is quarantined whole, as before v4.23; (2) a cut-off message works its calculated Tags out from its own values or not at all, and withdraws any current value nothing has refreshed in fifteen minutes — an older value had stood in for the reading it did not finish (a three-phase average stored as 534.8 V, good, from two phases at 800 V and last night's 0 V); (3) a custom report's energy-today column keeps what the day had reached *before the table's first row* through a refused step, where it read 0.00. **Alarms:** (4) with the throttle cut on the clock two kept readings fall a little short of whole windows, so a debounce equal to the throttle opened one window late about half the time; the debounce now allows the shortfall *observed* (`alarm_logic.window_shortfall`, from the Tag's window carried on each alarm-stream entry) — only across different windows, nothing at half a window or more, never on one reading. ⚠ PROPOSED. (A second review the same day found the first form of this — a whole registered sending interval — left the seeded 30 s rules on 60 s Tags with no debounce at all, and corrected six more of these fixes: a formula withdrawn on a cut message that carried every input; a rejected value also sent as withdrawn; every stopped reading hidden for a Device with ten cut messages a day, where only the switch-off should be withheld; a table starting inside a quarter-hour bucket; an envelope cut inside its readings told it was malformed. It also found, older than this work, that a bare `NaN` in a payload is refused by `jsonb` and fails the batch — now written as text.) **Honesty of the marks:** (5) a marked report figure is described as what it is — worked out from everything that arrived in a row that held a rejected reading — and a period holding an unreadable reading is never shown; (6) the preview asks for the marks (`?marks=true`) and a screen that does not is sent no rejected value to show unmarked. **Data Issues:** (7) a Device whose messages arrive cut off is no longer also offered "stop expecting" the readings the cut removes; (8) messages unreadable but not cut are not blamed on a length limit. Also: (9) a long cut-off message is salvaged whole, not up to the 4,000 characters a raw row keeps; (10) a test that failed for fifteen minutes around UTC midnight. No migration. |
| **4.23** | 27 Dec 2026 | **A message that arrives cut off keeps the readings it finished, an unreadable one keeps its text, and both are named on Data Issues.** AGREED (the user, 27 Dec 2026) / BUILT. MEASURED on production the same day: three Plants' Inverters (MAHAVIR_SPINNING_MILLS_880KW on 26 Dec — about 94% of its daytime Inverter messages; AURO_WEAVING_MILLS_550KW and ARIHANT_UNIT3_1540KW on 27 Dec) sent messages that ended at character 247–255, in daylight only: at night every value is "0.0" and the message fits, generating it runs past 255 characters (⚠ the limit is INFERRED from the error positions and one whole message's length — no cut message was kept to read; a 255-character text field in the gateway is the likely cause, CONFIRMED by nobody). Such a message is not JSON, so it was quarantined whole, with an empty `{}` in place of its text: the Inverter read as silent for up to 3.5 hours while sending every 30 s, and nothing could be recovered. Now (`domain/decoding.salvage_cut_off`): a *flat* message cut before its end keeps every reading **followed by a comma** — the only proof a value was finished, since a number cut short is valid JSON and a wrong value — and is stored as a normal message whose raw row carries the reason `message cut off at N characters: K complete values kept; it ends …`; an envelope, or anything that still does not parse, is quarantined as before, with its text kept under `_payload` (4,000 characters; a NUL, which Postgres refuses in `text` and `jsonb` and which would fail the whole batch, written as U+FFFD) and attributed to the Device its topic names (Guardrail 5 — the topic arrived whole). Data Issues gains `messages_cut_off` (data_lost, per Device, over a day, from ten such messages; `DATA_ISSUE_CUT_OFF_*`), with the latest message's own account as evidence and no fix offered: the limit is at the site. ⚠ Readings at a cut message's end are still lost on every message until the gateway is changed; nothing is inferred about them. ⚠ Messages quarantined before this were stored without their text and cannot be replayed. No migration. |
| **4.22** | 27 Dec 2026 | **A custom report leaves no cell empty where something can be said, and a reading is kept once per clock minute.** AGREED (the user, 27 Dec 2026 — the client was being told by its own client that the platform was losing data it had been sent; the user chose a hold of five times the Device's interval) / BUILT. Three causes, three rules. **(1) The storage throttle is cut on the clock** (`domain/decoding.inside_throttle`): a Tag is stored at most once per `min_interval_s` *window*, so with 60 s the first reading of every clock minute is kept. It was "60 s since the last one kept", which on a Device sending every 49 s kept every second message — one reading per 98 s (ARISHT UNIT1: 887 stored a day against 1,440 minutes; 88 s on UNIT2, 81 s on MAHAVIR) — so a third of a one-minute report's rows were empty, and coverage, which expects one reading per `min_interval_s`, read about 60% on Plants sending everything. The bound on storage is unchanged (one row per Tag per window); it takes effect on data stored after deployment. **(2) A reading's latest value is repeated in the rows after it** (`domain/custom_reports.hold_latest`) for up to `REPORT_HOLD_MULTIPLIER` (5, ⚠ the user's choice) times how often that reading is stored — the slower of its Device's interval and its own throttle — and no longer: a Device silent past that was not measured, and the empty cell is the evidence (Guardrail 23 still holds for every chart). A register held through a gap changes by nothing, and the row after is handed what accrued. Custom reports only; no figure is worked out from a held value, and the report states how many values are repeated. **(3) A value that arrived and was rejected is shown, marked `*`, where its row has nothing accepted** — on screen, and as text in CSV, Excel and PDF so no spreadsheet adds it up — the rule already chosen for the dashboard on 22 Oct 2026 (shown, marked, never used). A meter's energy today (v4.21) keeps its **running total** through a row whose only step was refused, and under "Change" that row shows the refused step's own size, marked: on 24 Dec 2026 ARISHT UNIT2's gateway began sending `EXP` ten times bigger at 10:14 (128,857.4 → 1,288,580.0), the 15-minute report's 10:15 row was that one refused step and was empty beside a filled 5-minute report. ⚠ PROPOSED as rules (OPEN-14, OPEN-15). No migration. |
| **4.21** | 22 Dec 2026 | **A meter's energy today is a reading in a custom report.** AGREED (the user, 22 Dec 2026, for a client asking for "today generation (MFM Section) in report"; the user chose a custom-report reading over a Daily Plant Report column or a new MFM report) / BUILT. The client's MFMs send only lifetime registers (`EXP`/`IMP`), so the builder offered nothing that was an MFM's energy today. A meter (MFM, ABT Meter) bound to `ENERGY_EXPORT_TOTAL`/`ENERGY_IMPORT_TOTAL` but not to `ENERGY_EXPORT_TODAY`/`ENERGY_IMPORT_TODAY` is offered the latter in the catalogue (`domain/custom_reports.today_source`) — no new Tag, column or request field — and a saved or pinned report names it like any reading. ⚠ PROPOSED (OPEN-14): **worked out from the lifetime register as the dashboard's `counter_today` works it out** ("Energy Exported"/"Energy Imported", `_meter_today`): each Plant-local day read on its own from its first reading after midnight and integrated by `domain/counters`, backwards steps and impossible jumps refused and named in a note (`since_midnight`). A day's figure is therefore its latest reading less its first after midnight whatever tier the report reads — verified on the fabricated fleet, 16–19 Nov 2026: the 15-minute tier equal to the dashboard's minute-tier `device_advances` to 0.1 kWh. A register the meter sends is always read as sent (a published value beats a computed one). A row shows the day's total at its last reading, or with "Change" the energy counted in it — a row after a silence is empty rather than handed the silence's energy; a row with no step is empty, never 0; a period starting mid-day still counts the morning. Offered on every meter the reader picks, including one not marked as measuring the solar output — its column is that meter's own figure (`services/energy.read_register_buckets`, `generation_only=False`; `read_counter_series` is unchanged and now reads through it). No migration. |
| **4.20** | 15 Dec 2026 | **PR falls back to the tilted sensor where a Plant has no horizontal one.** AGREED (the user, 15 Dec 2026) · PROPOSED as a rule (OPEN-16) · BUILT. AURO_TEXTIELS1_100KW and AURO_TEXTIELS2_125KW send `GHI` and `AGHI` as 0 all day and a real `GTI` (peaks 360–660 W/m², 15 Dec), so neither had a PR. Where no station of a Plant reads any GHI while a tilted sensor reads the sun, the Plant's live GTI, integrated, is its sunlight (`domain/irradiation.live_for_pr`); all of one plane or all of the other, never a mean of both, and a Plant with any horizontal reading keeps it. That PR carries the variant `poa_uncorrected` and every PR screen and Report says the sunlight is GTI: it is plane-of-array, reads lower than a GHI PR, and is not comparable with one. Not applied to the Weather report's GHI column nor to the scheduler's `PLANT_KPI` PR (the client's formula). |
| **4.19** | 4 Dec 2026 | **String Analysis draws one Inverter's strings over time, on one graph.** AGREED (the user, 4 Dec 2026: "one graph per inverter which can be selected from the existing drop down, so all the strings of one inverter in one graph") / BUILT. Under the string tiles, chosen by the same Inverter switcher: each string's current (`PVn_CURRENT`) over Today, Yesterday, 7 or 30 days on one scale, every string ticked, with the one-graph screens' menu, layouts, zoom, table and tooltip. Only the strings the heatmap draws (up to the Inverter's recorded string count — bound PV inputs are not a count); with no count recorded, the reason is given instead of an empty chart. Beyond eight strings its lines go dashed and then dotted, so up to 24 stay distinguishable on the eight-colour palette — on this graph only, since elsewhere a dashed line means "expected" or "commanded". A presentation of stored readings: no rule or threshold is added. |
| **4.18** | 4 Dec 2026 | **Plant start and stop are readings in a custom report.** AGREED (the user, 4 Dec 2026, for a client who wants each day's start and stop in their reports "like the rest of the fields") / BUILT. Offered on each Plant's `PLANT_KPI` Device in the builder's catalogue (`PLANT_START_TIME`, `PLANT_STOP_TIME`), so a saved or pinned report names them as it names any reading — no new Tag, column or request field. ⚠ PROPOSED: each value is **worked out per day from the Inverters' history by the Plant Status card's rule** (`services/operating.operating_days`, the same fold and pinning to the second as `GET /plants/{id}/operating-status`), never the scheduler's stored `PLANT_KPI` copy (minute-precise, a 23:55 day, only as good as the scheduler's uptime) — so a report and the card cannot disagree. A time is placed in the row whose interval holds it (`domain/custom_reports.place_transitions`), shown on the first Plant's clock as `HH:MM:SS` text — "by 13:55:00" where it fell in a silence, empty where a day did not start or was still generating at its last reading, and no start on a day a run carried over midnight. An interval longer than a day is refused (one start a day), as is a period past `agg_1m`'s year or too long to read minute by minute (`MAX_SOURCE_ROWS` across a Plant's Inverters). Seconds come from raw readings within 30 days; older days keep the minute. The rule's 0.5 kW / 0 kW thresholds remain PROPOSED (v3.2). |
| **4.17** | 23 Nov 2026 | **A Device's nameplate is editable, and a Transformer is rated in kVA.** AGREED (the user, 23 Nov 2026, on being shown that the Device inspector's Serial and Installed read "—" with no way to fill them, and that a Transformer's rating would land in a kW column) / BUILT in migration 0049. (1) **Serial number and installation date** are edited in Tag Mapping → Device settings through `PATCH /devices/{id}`, audited before and after; they, and `rated_capacity_kw`, can now be cleared (`clear`) — the route wrote them with `coalesce`, so an emptied box was accepted and the old value came back. (2) **`devices.rated_apparent_power_kva`** (nullable, ≥ 0) holds a nameplate in kVA, offered on a Transformer in place of "Rated capacity (kW)": a Transformer must carry reactive power as well, so its kW depends on the load's power factor and it has no fixed kW rating. ⚠ PROPOSED: kVA and kW are **never converted** into each other (they differ by the power factor), and nothing computes from the kVA yet — it is the nameplate, shown as one ("1,250 kVA" in the inspector). Every figure that reads a rating (Inverter downtime loss, availability weighting, the counter-jump ceiling, Specific Yield) still reads `rated_capacity_kw` from Inverters only. Inverters, whose datasheets give both, are not offered kVA until something needs it. (3) The inspector's Strings row shows only on an Inverter or SMB, or where a count is recorded. |
| **4.16** | 13 Nov 2026 | **Quick reports: up to five saved custom reports one click away, and a "last N days" period.** AGREED (the user, 13 Nov 2026: "make slots to save some custom formats so that every time we don't have to do the same selection … lets say 5"; per-User pins, a cap of five, one-click download, chosen from the options offered) / BUILT. (1) **Quick reports** — each User pins up to five saved custom reports (`custom_report_pins`, migration 0048: per User under RLS, CASCADE from the report; the cap `CUSTOM_REPORT_PIN_LIMIT` in the API, not the schema). They sit as cards at the top of Reports, each downloading CSV, Excel or PDF in one click from its saved definition — computed afresh on the server, its period resolved now — or opening in the builder. `GET /reports/custom/saved` carries the caller's `pin_position`; `PUT /reports/custom/pins` replaces the caller's whole row in one audited write (pin, unpin, replace when full, reorder), refusing over the cap and any report the caller cannot see. Saved reports stay shared within the Client (8 Oct 2026, unchanged); a pin changes nobody else's row. (2) **"Last N days"** — any `last_N_days`, N 1–366, is a period name like `last_7_days` (`domain/periods.last_days`): today and the N−1 days before it on the Plant's calendar, so a saved or pinned report keeps reading the latest days, where a custom range is fixed dates (the card says "fixed dates"). Offered on both Reports pickers; the Inverter ranking keeps its own 31-day limit and does not offer it. |
| **4.15** | 1 Nov 2026 | **A Revenue screen: exported energy times the Plant's tariff.** CONFIRMED as a requirement (the client's requirement sheet, 1 Nov 2026: generated, exported, imported, tariff, revenue, daily/monthly/yearly revenue, expected revenue, revenue loss, Plant-wise revenue, trend); every rule ⚠ PROPOSED / BUILT in migration 0047 (tab `revenue`, given to nobody until ticked, as 0046 decided) with `domain/revenue.py`, `services/revenue.py`, `REVENUE_*` in `assumptions.py`, `GET /plants/{id}/revenue`, `/plants/{id}/revenue/trend`, `/revenue/plants` (each needs `dashboard.view` and the tab). (1) **Export** is the ABT Meter's export register, else — the user's choice — the MFM's, every such figure labelled an *estimate*, not settlement; never the Inverters'. I-11 still governs Financial Reports, with no fallback. (2) **Generated** is the Inverters' energy registers, else the meter's export, said. (3) **Revenue** is export times `plants.energy_tariff_inr_per_kwh`; no tariff is "—" with the reason, never ₹0; history is priced at today's tariff (its history is not recorded). (4) **Yearly** is the Indian financial year, April to March (`REVENUE_YEAR_START_MONTH`); the KPI year stays the calendar year. (5) **Expected** (the user's choice) is revenue so far plus the Plant's own forecast for the rest of today and its typical day (last 14 days) for each day left, times tariff. (6) **Loss** (the user's choice) is the Inverter ranking's downtime loss — rated AC kW times hours down times tariff — today and this month; not for the year. (7) Energy is counted as the Reports count it; each day and month is read on its own, so energy across an outage spanning a boundary belongs to no period. Still the client's: which meter is commercially binding (OPEN-14), net or gross export, tariff history, an expected-generation basis, and underperformance loss. |
| **4.14** | 1 Nov 2026 | **Every tab — screens and admin pages — is ticked per User, a Client Admin included.** AGREED (the user, 1 Nov 2026: "Yes, and new tabs need ticking too"; "Screen tabs and admin pages") / BUILT in migration 0046. Supersedes A-3's "no rows plus role admin means every dashboard": only a platform administrator now sees every tab unticked. Admin pages join the `dashboards` catalogue (`kind = 'admin'`, with the role `permission` each also needs — a tick never grants a permission). A platform administrator gives anything; a Client Admin gives an Employee or Guest only tabs they hold and never sets a Client Admin's; a Client always keeps a Client Admin who can open Users. Enforced by `require_page` on every single-page route and on the writes of shared admin routes (`api/pages.py`); reads stay permission-gated. Existing Client Admins were given every row; a tab added later is given to nobody until ticked. |
| **4.13** | 1 Nov 2026 | **An Inverter's energy lost is its rating times its downtime.** AGREED (the user's formula, 1 Nov 2026: "Estimated Energy Loss (kWh) = Inverter rating × Downtime (hours)") / BUILT, no schema change (`domain/inverter_ranking.fold`; supersedes v4.2's median producing neighbour per kWp × DC size). Uses `devices.rated_capacity_kw` (AC), never estimated: an Inverter down with none recorded has no loss figure, and the ranking's totals then show a floor ("≥") or "—" rather than a sum of the Inverters that never stopped — which had read 0.0 kWh beside 6.9 h of downtime. ⚠ A ceiling: full rated output is assumed for every down minute. The rating is edited in Sizes & tariff. |
| **4.12** | 1 Nov 2026 | **Grid, Plant and Inverter availability, shown separately; the old figure is Data availability.** The definitions are CONFIRMED as the client's (1 Nov 2026: Grid — voltage and frequency within limits; Plant — able to generate under prevailing conditions; Inverter — healthy and ready); the tile layout AGREED (the user chose option "B" from a rendered mockup); every rule and number ⚠ PROPOSED pending OPEN-16 / BUILT, no schema change (`domain/availability.py`, `services/availability.py`, `AVAILABILITY_*` in `assumptions.py`; `/kpis` → `availability_levels`). Judged as a chain over daylight minutes (station GHI ≥ 50 W/m², else sun elevation ≥ 10°): Grid from an HV meter's frequency (47.5–52.5 Hz) and voltage presence; Plant given a grid (some Inverter producing, not every breaker open); Inverter given both, capacity-weighted. No data is never downtime; stops under 10 min, planned work and curtailment to zero are not counted; an open breaker with no grid reading is reported as unattributed. A flagged reading at zero counts as the grid absent — the one exception to "a refused reading is never used", because a 0 Hz outage is stored flagged. Completed days are folded once at one-minute resolution and their tallies summed. The previous `availability` (Devices reporting) is unchanged and renamed Data availability on every screen. Still the client's: voltage and frequency limits, the daylight rule, whose a breaker trip is, which Inverter status codes mean "ready". Also: Peak Load (Today) shows its time. |
| **4.11** | 1 Nov 2026 | **A figure nothing at the Plant measures reads "Not Available", and a reading that never moves is asked about.** CONFIRMED as a requirement (the client, 1 Nov 2026: Plant Status showed Cloud Cover 0.00 % at a Plant with no cloud cover sensor) / the method ⚠ PROPOSED / BUILT, no schema change. (1) **Display.** Where nothing at the Plant could answer a figure — no Device of a Type that measures it, or none bound to its Tag (`undefined_reason = no_source`, or a slot the server hides for that reason), or no breaker for Grid Status — screens say **Not Available**; a source that is bound and silent (`no_value`) keeps the dash, since that one needs somebody now. On Plant Status, Energy Summary, every slot tile and row, and — where the session can read bindings — the Weather, MFM / Grid and equipment screens' tiles. (2) **Marking.** "No sensor fitted" is the binding switched off (`device_tag_bindings.enabled = FALSE`, existing, audited through `PATCH /devices/{id}/bindings/{binding_id}`): ingest stops reading the key, the slot becomes `no_source`, the key still counts as mapped. (3) **Detection, never inference.** A fixed register map sends 0 for an input with nothing wired to it, and a cloudless week is also 0 %, so the platform never decides; Data Issues lists `reading_constant` (data_wrong) — an enabled binding whose good hourly readings held one value (within 1e-9) for 7 days, judged after 72 good hours, on a Device whose other readings moved — with **Not installed** (switches the mapping off) or acknowledge. Contacts, codes, setpoints (category `status`), registers (cumulative or `last` roll-up) and PV inputs are not judged. Constants `DATA_ISSUE_CONSTANT_*` in `assumptions.py`. |
| **4.10** | 22 Oct 2026 | **A refused reading is shown, marked, and never used; Today's Energy reads the meter first.** OBSERVED on production, 22 Oct 2026: UNIT1's Inverter sends an efficiency of −1 for "not available" while making ~500 kW; the reading was stored flagged (§6.4) and then shown as −1.00 % and used by the DC Power formula, which put −49,410 kW on the schematic; and the same Inverter's daily energy register reads 0 all day, so Today's Energy read 0.00 kWh beside a CUF worked out from the meter's ~2,000 kWh. (1) **Only an accepted reading is a Tag's current value** — CONFIRMED (Guardrail 33; the user's choice of "shown, marked" over a plain dash) / BUILT, no schema change. A refused one is kept beside the current values with what arrived, its payload key and the range it was judged against, takes the Tag's value away rather than leaving the last accepted one standing, and is listed on each dashboard figure that would have used it (`rejected`); a total leaves its Device out and says so. Every reading is still stored and flagged as before. (2) **A calculated Tag is never worked out from a refused input**, nor from that input's value before the refusal; it names the input instead, and one that is simply undefined (efficiency 0 at night) no longer keeps its last value. (3) **Data Issues reports a value at zero just outside its range as the cause when the Device was producing meanwhile** (above 0.5 kW, `INVERTER_PRODUCING_ABOVE_KW`); idle equipment's zeros are still not issues. (4) **Today's Energy is the meter's daily register, else its lifetime register's advance since midnight, before the Inverters'** — ⚠ PROPOSED (the user's decision, 22 Oct 2026; OPEN-14) / BUILT in the slot catalogue (applied by `cli seed`); the meter order is "Energy Exported"'s and the reports'. The forecast reads a lifetime register's days as their advance. (5) The Availability footnote says what the figure measures — the share of time the Plant's Devices were reporting, offline counting as down — where it said comms loss was not counted; the figure is unchanged (OPEN-16). (6) A Tag Mapping save is audited by what it changed per payload key, not a count: the ×10 GHI scale saved on SPINNING_AND_GENERAL_MILLS's two stations on 20 Oct 2026, which put irradiance at 5,030 W/m² and PR at 4%, could not be traced. |
| **4.9** | 21 Oct 2026 | **PR counts only the periods both its energy and its sunlight were measured in, over sunlight the Plant's output allows.** ⚠ PROPOSED (the user's request, 21 Oct 2026, after PR read 264.3% on SPINNING_AND_GENERAL_MILLS and 177.2% on UNIT1 when an 8-hour outage removed the stations' afternoon but not the meters', and 1.02E+42% on OASIS_2MW, whose station sends 9.75E-42 for zero; the client has supplied no rule) / BUILT, no schema change (`domain/pr_matching.py`). (1) The period is cut into 15-minute periods; one counts only when every energy Device (for the whole window) and at least one weather station covered it whole, and is otherwise left out of both the energy and the sunlight. A register step up to 2 hours is shared by time; a longer one (an outage) only as a whole, and a daily register that restarted inside one is unknown. Energy for PR is read no coarser than hourly. (2) In each period a station whose sunlight would put PR above 200% is set aside for it — called dead only when it read no daylight, since reading some sun, too little, looks exactly like a DC capacity or meter on record that is wrong; energy above what the DC capacity makes at 1.5 kW/m² is a counter jump and is left out, never blamed on a station. Sunlight is never set aside for being too much. (3) PR stays a value — never withheld or clamped (the user: "we prefer values"); above 100% it is flagged as before (Guardrail 33). (4) The KPI response carries `pr_basis` (matched energy and sunlight, the share of energy PR stands on, the stretches left out); every PR screen says when it stands on part of the period; a station set aside is a Data Issue (`sunlight_too_low`). Applies to the dashboard and its comparison, the Inverter ranking, the Monthly Plant report and Client Reports; not to the Plant KPI panel's PR (the client's formula). (5) A station's live GHI is held between readings across the empty time twice its own spacing leaves — never across a missing bucket on a coarse tier: minutes empty by design were counted as dark. (6) Sunlight under 10 Wh/m² over a period is none; a calculated Tag's divisor under 1e-9 is float noise; a percentage never prints an exponent. Measured on a copy of the development database: KULAR_GREEN 8 Oct 2026 4,670.1% → 73.6%, 9 Oct 100.1% → 83.5%. |
| **4.8** | 19 Oct 2026 | **The schematic's PV Array and Grid boxes fill in on every Plant, and calculated Tags reach the dashboard.** ⚠ PROPOSED (the user's request) / BUILT, no schema change. (1) **PV Array** DC Power, DC Voltage and DC Current fall back from a string box (SMB) or DC board to the **Inverters' DC side** (power and current summed, voltage averaged): an Inverter's DC input is the array's output at the other end of the same cable. Stages still resolve against their own Devices, with one stated exception (`domain/sld_stages.STAGE_ALSO_READS`: PV Array may read the Inverters); the Grid box still never reads them, and every stage's Devices, counts and health are unchanged. (2) **Grid Voltage** falls back from the meters' HV average (kV) to their **LT average** (V), a new calculated Tag `AC_VOLTAGE_AVG` = (RY + YB + BR) / 3 — the client's AVG VOLTAGE formula applied to the LT Tags, ours, ⚠ PROPOSED. (3) **A calculated (device-scope) Tag now answers a slot** wherever the Device reports all its inputs and any capacity it divides by is recorded (`domain/derived.derivable`, the rule ingest already applies). Derived Tags are never bound, and slot planning read bindings only, so every slot built on one — Grid and AC Voltage from three phases, DC Power, Specific Yield, AC Current total — had never filled from a calculation; they now do. A missing input stays undefined, never 0.0. |
| **4.7** | 19 Oct 2026 | **A Plant's solar MFMs are added on the dashboard.** ⚠ PROPOSED (the user's decision, 19 Oct 2026; the client said a future Plant may have one MFM per MCR) / BUILT, no schema change (`domain/dashboard_spec._METERED_AGGREGATE`). Every MFM candidate for a quantity that adds — active and reactive power, current, today's, month's and lifetime energy, energy exported and imported, the Grid stage's export power — is the **sum** of the Plant's MFMs that measure the solar output; voltage, frequency and power factor remain one meter's reading; the ABT Meter remains `first` (I-8). Supersedes the `first` default, which read one meter to avoid double-counting while PR, the reports and the Plant KPI panel already summed — so the tiles disagreed with PR on a Plant with parallel meters. A meter repeating the others' total is marked as not measuring the solar output (v4.6); unmarked, it is counted twice everywhere. Applied by `cli seed`. |
| **4.6** | 19 Oct 2026 | **A meter on another line than the solar output is left out of every Plant figure.** CONFIRMED (the user, 19 Oct 2026, answering BROKER_OBSERVATIONS B-16: VARDHMAN_GROUP's `MFM` is the solar output, `MAIN_MFM` the plant's own) / BUILT in migration 0043. Every meter-derived Plant figure took every Device of a meter Type — summed for energy, first by code for one reading — so `MAIN_MFM` (~660 kW at noon) was added to `MFM` (~200 kW, matching the four Inverters) in PR and energy and won Current Power and the Grid stage outright by sorting first. `devices.measures_generation` (default TRUE, FALSE allowed on ABT_METER and MFM only, set in Tag Mapping, audited) leaves such a meter out of slot resolution, every energy register read (KPIs, PR, Daily/Monthly Plant reports, Client Reports), the reports' power statistics, the scheduler's Plant KPI inputs and operating status; the browser's trends and the MFM / Grid screen's default meter follow. Its own readings, screens and Alarms are unchanged. Nothing is set FALSE by the migration (Guardrail 2): it is set per meter on the live system. B-16's other half — `P` 10.11× √3·V·I·PF on `MAIN_MFM` — stays open. |
| **4.5** | 19 Oct 2026 | **PR's sunlight: which weather stations are measuring; the Irradiance tile falls back from a dead GTI.** ⚠ PROPOSED (the user's request, 15 Oct 2026, rebuilt 19 Oct; the client has supplied no rule) / BUILT, no schema change (`domain/irradiation.py`, constants in BACKEND_SPEC §12.2's note). OBSERVED on the live broker, 15 Oct 2026 (BROKER_OBSERVATIONS §8.5): VARDHMAN_GROUP's two stations send their daily total (`AGHI`) as 0 while their live GHI reads the sun, so the Plant had no PR; and both send `GTI` as 0 (653 and 658 W/m² of GHI at 12:05 IST, 19 Oct 2026), so `env.irradiance`, which prefers GTI, read 0 at noon. (1) **A station's daily register first; where it reads next to nothing while the same station's live GHI sees the sun, that live GHI integrated over the period** (mean W/m² × time per aggregate bucket, never coarser than hourly) — the same sensor, so the PR variant (`ghi_uncorrected`) is unchanged; every PR screen and Report says when it was used. (2) **A station reading under 10% of the brightest, once that has reached 0.2 kWh/m², is left out of the mean and named** — averaged in, one dead station halves the sun and doubles PR, plausibly. (3) **Stations used that differ by over 10% of their mean are flagged, never resolved.** The same rules per day and month in Reports, and at a moment for the dashboard and the Plant KPI formula's inputs: a live sun reading (GHI, GTI, plane-of-array) under 10% of the brightest, in daylight, is withheld, so the Irradiance tile falls back from a dead GTI to GHI and says why; a daily total is judged at a moment only against other stations'. Applies to the KPIs, the Inverter ranking, the Monthly Plant and Weather reports and the scheduler's Client Reports. Replaced by the client's rule when supplied (OPEN-16, B-19). |
| **4.4** | 14 Oct 2026 | **An edit shows at once, wherever it is on screen.** ⚠ PROPOSED (the user's request) / BUILT in migration 0042; no figure, formula or rule changes, only when a figure is re-read. (1) **The browser re-reads after every write it makes** (`solarcms-frontend/src/api/afterWrite.ts`): every successful POST/PUT/PATCH/DELETE refreshes what is on screen and marks the rest out of date, and re-reads `/auth/me`, so the Plant picker and menu follow too. Recorded readings and report tables are left alone, and the catalogue is refreshed only by a catalogue write. Each button used to refresh only its own list, and the rest waited for a page reload. (2) **An edit sets the Plant's stored figures aside** (`plant_snapshots.plant_edited_at`, refining 4.1 (4)): a copy is served only if the scheduler began it after the Plant's last edit to itself, its Devices, their bindings, its wiring or its maintenance windows, so the read after a save computes afresh rather than serving figures from the old settings for up to 150 s. A Tag catalogue edit does not, since it would set every Plant aside at once. (3) **Somebody else's edit is at most a minute behind**: configuration and `/auth/me` are re-asked once a minute while the tab is shown and on returning to it. Edits are not pushed between browsers. |
| **4.3** | 14 Oct 2026 | **PR names the sensor it divides by; energy counters are stored every minute.** AGREED (the user) / BUILT; no schema change, no figure changes. (1) PR has divided by the horizontal GHI sensor (`PLANT_IRRADIATION_SOURCE` = `GHI_CUMULATIVE`) since 23 Sep 2026 while its variant, `poa_uncorrected`, and every footnote under it said plane-of-array; the variant is now `ghi_uncorrected` and the footnote says horizontal. OBSERVED on KULAR_GREEN's live broker, 14 Oct 2026: the tilted sensor read 15% above the flat one over the day (5.305 against 4.601 kWh/m²), so the dial's 100.0% is 86.7% by IEC 61724's plane-of-array definition. The client's own PR formula (`TAG_CATALOGUE.md` §2.15) names GHI, so which sensor PR should use stays with OPEN-16. (2) Cumulative Tags are stored every 60 s, not 300 s (BACKEND_SPEC §12.4, ⚠ ASSUMED): a "today" figure is a counter's latest stored value, and at 300 s the Inverters' summed `ENERGY_TODAY` and the meter's advance since midnight were each up to five minutes old on their own schedules, so they swapped places on screen and PR wobbled. Takes effect when `cli seed` runs; coverage over a period reaching back before it reads slightly low for those Tags, since the history of throttles is not kept. |
| **4.2** | 9 Oct 2026 | **An Inverter ranking over a period, and two facts it needs.** ⚠ PROPOSED (the user's reference and choices from rendered options; the client has supplied no definition of downtime, Inverter availability or loss) / BUILT in migration 0040. Inverter Monitoring gains a panel ranking every Inverter of a Plant, **within its variant only** (OPEN-13 unchanged), over today, yesterday, 7 or 30 days or a custom span of at most 31 days: generation (each Inverter's `ENERGY_TOTAL`, counted as the Inverter Report counts it), PR (that over the Plant's irradiation and the Inverter's own DC size), availability, downtime, no-data time and loss in rupees. **Downtime** is a minute in which the Inverter reported at or below 0.5 kW while more than half of the other reporting Inverters produced, in stops of at least 10 minutes; a minute it sent nothing is **no data** and never downtime (tender §18's separation; Guardrail 16); planned maintenance is set aside. **Energy lost** is counted only while down: the median producing neighbour's output per kWp times this Inverter's kWp. **Loss** prices it at the Plant's tariff. New columns, both nullable and both **never estimated**: `devices.dc_capacity_kwp` (the panels behind one Inverter, distinct from its AC `rated_capacity_kw`) and `plants.energy_tariff_inr_per_kwh` (per Plant, each selling under its own agreement); where either is missing the figure is undefined with its reason. Every figure is read against how much of the period any Inverter was heard (Guardrail 18). To be replaced by the client's own definitions when supplied (OPEN-16). |
| **4.1** | 9 Oct 2026 | **Built to carry ~50 Plants: the load test's checklist, as code.** ⚠ PROPOSED (`docs/CAPACITY_AND_DEPLOYMENT.md`, the collaborator's 50-Plant load test of 8 Oct 2026; the user asked for every change it lists) / BUILT in migrations 0037–0039. No figure, formula or rule changes; only how and how often the work is done. (1) **Telemetry reads pass the Plant's Device and Tag ids into the views** (`services/scope.py`), so one Plant's request no longer reads the whole fleet's rows (§4.9: 31 s → 0.04 s for one statement). (2) **The health sweep is bounded** — `max(time)` over two hours, the day's count from `agg_15m` — and keeps one pass per minute; it no longer grows with history (§4.2). (3) **All four aggregate tiers are compressed** past their refresh windows, `readings` after 1 day (0038, §4.3). (4) **Each Plant's KPIs and dashboard are worked out by the scheduler** — dashboard every 15 s, KPIs once a minute (the user's choice) — with the same code the API used, and **stored** (`plant_snapshots`, 0039), which refines "Portfolio: computed, never stored" (§1); the Portfolio is one request (`GET /plants/snapshots`), the Plant screen refetches at most every 15 s; a stopped scheduler makes screens slower, never wrong. (5) **Ingest makes ~1 round trip per message**, not ~15: no database session for a cached topic, per-Device state in memory, one Redis pipeline per message (§4.5). (6) **One active copy of each worker, any number of standbys** (Postgres advisory locks, §4.6); heartbeats per instance (§4.7); a periodic job slower than its interval is `degraded` (§4.10); `GET /health/metrics` exports process health for a monitoring agent (§6.6). (7) Fleet-wide Data Issues counts cached and computed in parallel (§4.11). (8) Deployment-ready, every default the laptop's: S3 report files, CORS origins, pooler-safe statement caches, TLS to Postgres, several API workers, forwarded client IPs, container images and a migration step, and the fabricated-fleet scripts refuse `ENVIRONMENT=production` (§5). Also found: back-filled rows never reached the aggregate tiers — `backfill-device` now rebuilds the span it replays, and `cli refresh-aggregates` repairs a past window within raw retention. F-2's ceiling flagged for revision. |
| **4.0** | 8 Oct 2026 | **What survives a failure.** AGREED (the user) / BUILT in migrations 0035–0036. Ingest acknowledges QoS 1 messages only after their batch commits and waits out database and Redis failures (CLAUDE.md said this was so; it was not); a failed Alarm write is retried, never forgotten; notifications are queued with their Alarm and delivered by the scheduler with retries (0035); a Redis restart is recovered by the alarm worker and the live relay; one slow browser cannot stall others; reports no longer delay escalations. Tag edits reach Devices still on the Tag's old range or scale and survive `cli seed` (`tags.edited_fields`, 0036). `DEVICE_STATUS` range 0–65535 (0034). |
| **3.9** | 6 Oct 2026 | **A Device may be fed by more than one topic; the broker's per-string data, two new Clients, and commissioning that cannot clobber.** OBSERVED (live broker, 6 Oct 2026; BROKER_OBSERVATIONS §8) / BUILT in migration 0030. The client's broker now publishes every Device every ~30 s (was 86 s), publishes each Inverter's PV strings on topics of their own (`…/INVERTER_1_STRING16` = `I1..I16`/`P1..P16`, `…_STRING28` = 17..28; an SMB known only by `SMB1_STRING16/24`), and carries two unregistered Clients, `ISPL` (Plant `UNIT1`) and `VARDHMAN_GROUP` (Plant `SPINNING_AND_GENERAL_MILLS`). The strings are the Inverter's own inputs — INVERTER_1's `I1..I28` summed to exactly its `PVI`, and after ingest all 17 KULAR_GREEN Inverters' stored PV currents summed exactly to their own `DC_CURRENT` — so they are recorded as **extra topics of that Device** (`device_topics`), never as Devices: §3.7's "`source_address` is the data-source mapping" now reads "the primary one". The resolver matches an extra topic exactly, as it does the primary; `registered_topics` (a `security_invoker` view) is the one answer to "which Device owns this topic" for the sweep, discovery, topic migrations, backfill and pruning. Guardrail 5 is untouched: origin is still the topic's alone. `I{n}`/`P{n}` alias to `PVn_CURRENT`/`PVn_ACTIVE_POWER` on INVERTER and SMB only (⚠ ASSUMED, OPEN-24 (a)/(c)). `commission-from-broker` no longer re-upserts a registered Device — which reset its name, Block, reports-via and every binding's scale on a re-run — but refreshes only its measured interval and adds bindings for new keys; it attaches string topics to their owner, matches a Type as a whole token (`MAIN_MFM`, `ICOG_MFM` → MFM), refuses a code already registered on another topic (a rename is a person's call), and with `--create-missing` creates the Client and Plant a topic names (`onboarding`/`commissioning`, provisional names, no capacity). Per-Device unit corrections are data with their evidence (`docs/binding_corrections/`, `cli apply-binding-corrections`, audited): ICOG_MFM voltages are volts (×0.001 to kV), ISPL `AGHI`/`AGTI` are Wh/m² (×0.001), and VARDHMAN_GROUP's two meters are LT and bind to `AC_VOLTAGE_*` — each ⚠ ASSUMED (OPEN-15). `devices.string_count` is still never inferred. Added B-15 to B-18 (BROKER_OBSERVATIONS §5). |
| **3.8** | 30 Sep 2026 | **The platform says whether it is working, and restarts what crashes.** AGREED (the user) / BUILT; no schema change, platform operations only — nothing about any Plant's figures. Each worker writes a heartbeat to Redis (alive; last completed unit of work; last write; last error), `domain/system_health.py` judges it (thresholds ⚠ ASSUMED in `assumptions.py`, section *Platform health*), `GET /health/processes` returns the verdicts and the broker as ingest sees it, and a **System Health** page and a header pill (Super Admin, only when something is wrong) show them. `python -m solarcms.supervisor` starts the API and the four workers, restarts any that exits with backoff, and refuses to start a second set. `/health/system` gains `alarm_backlog`: the stream's length had been read as the backlog and showed 21,033 on a caught-up worker. Ingest's time-based flush no longer dies on one failed flush: it is logged, recorded and retried, the batch cleared only by a flush that committed. |
| **3.7** | 30 Sep 2026 | **String Analysis: every PV string of every Inverter, with a verdict.** ⚠ PROPOSED (the client has supplied no rule for string health) / BUILT; no schema change. Dashboard code `string_analysis` (seeded, sort 61; a Client Admin sees it at once, anyone else once granted), after the client's reference screen: an Inverter × string heatmap and one Inverter's strings in detail. `GET /plants/{id}/strings` returns each string's latest good `PVn_CURRENT` (one-minute tier, last 30 minutes) and one of five states from `domain/strings.py`: **no current** (zero while the Inverter is generating, by the same rule and the same `services/operating` state as the Inverter view), **low** (more than `STRING_DEVIATION_FRACTION` = 20% below the median of the same Inverter's *producing* strings — the fraction already assumed for `STRING_CURRENT_DEVIATION`), **normal**, **idle** (zero while not generating) and **no reading** (unbound, silent, older than the Inverter's own hold, or only flagged readings — each said, never drawn as zero). New ASSUMED constant `STRING_LOW_MIN_MEDIAN_A` = 2.0 A: below that median no string is called low, since in weak light a 20% gap is a fraction of an amp. Compared within one Inverter, never across Inverters and never against a fixed figure. ⚠ Strings on differently oriented MPPTs of one Inverter would read low against a south-facing median; the client's rule, when supplied, replaces this. The `STRING_CURRENT_DEVIATION` Alarm itself remains unevaluated. No Device on the client's broker publishes a per-string key yet (the schedule names them `PVn CURRENT` etc.; the real keys are unconfirmed). The fabricated fleet's simulator publishes them for SF_NORTH and WH1, with one dead and one shaded string, so the screen can be exercised. Strings are drawn only up to `string_count`, never up to the number of bound PV inputs: a fixed register map publishes all 28, and an unused input would be drawn as a dead string. The same day: a Device's **Model can be changed to another of the same Device Type** (`PATCH /devices/{id}` `device_model_id`, from Tag Mapping) — how a broker-registered Inverter, whose placeholder Model has no variant, is recorded as String or Central so Inverter Monitoring can rank it (OPEN-13); a different Type is refused, because the Type decides how every key decodes. BUILT; no schema change. Added OPEN-24. |
| **3.6** | 29 Sep 2026 | **PR and CUF are compared with the previous period to the same point; Availability becomes a meter.** AGREED (the user, choosing from rendered options) / BUILT; no schema change, no formula touched (OPEN-16 unaffected). `GET /plants/{id}/kpis?compare=true` adds `previous`: PR and CUF over the previous period cut at the point the current one has reached (yesterday to this time of day, last month to this date, last year to this date; none for lifetime or for a Plant that had not reported by then), computed by the same counters, precedence and formulas as the current figures and carrying its own coverage (Guardrail 18). ⚠ Never the whole previous period — at 09:00 today's CUF has three hours of daylight in nine and would read as a collapse every morning — and never the Plant KPI panel's YESTERDAY Tags, which the scheduler computes by a different formula (GHI, and CUF over 24 hours). Opt-in because the Portfolio fans the endpoint out across every Plant. The single-Plant PR and CUF tiles draw a scaled instrument dial with the previous figure as a tick and the change in points; Availability, which lives in the top few percent where a ring cannot show a change, is a figure over a straight meter. The 80/60 colour thresholds are unchanged and remain presentation, not a client-confirmed judgement; good news is now the chart colour rather than green. |
| **3.5** | 25 Sep 2026 | **No threshold or Digital Input Alarm had ever been raised.** Found while testing v3.4, BUILT; no schema change. The alarm worker notified subscribers in the same transaction as the raise, under a database role with no access to `notification_subscriptions`, so every raise failed and rolled back: the table held 370 absence Alarms and none from any threshold or contact rule — no over-temperature, no VCB trip, no Buchholz trip. Alarm evaluation was therefore not in service for per-Reading rules at any point before this date; any report or availability figure that relied on those Alarms had nothing to rely on. The worker now writes under the scheduler role, as the health sweep already did. Two further defects fixed in the same place: a worker restart forgot every open Alarm, leaving it active after its fault had cleared; and a Client rule replacing a platform default raised a second Alarm for the same fault while the first never closed. One Alarm is now held per rule code per Device (§6.4), whichever rule with that code raised it. |
| **3.4** | 25 Sep 2026 | **Alarm Rule precedence: scope first, then the owner.** AGREED (development team) / BUILT; no schema change. Where two rules with the same code reach a Device at the **same scope**, the Client's own rule now beats the platform default (§6.4). The tie previously went to whichever row the database returned first — the worker's query had no `ORDER BY` — and because `cli seed` rewrites every platform default, re-seeding could silently reverse which threshold was in force. It also means a Client replaces a Type-scoped default for all of its Plants, including future ones, with one rule at that Type, where before only a rule per Plant was reliable. Scope still decides first, so a Client rule wider than the default does not replace it; the Alarm Rules screen says so on the rule. The health sweep's absence rules now follow the same precedence (they previously read the platform row only, so a Client's `COMM_LOST` was stored and never consulted). `POST /alarm-rules` takes the owner explicitly from a platform administrator — a Client, or null for a platform default — where it used to follow the session, so a Super Admin with no Client selected created a rule for every Client without being asked; a rule scoped to a Plant, Device or Client of a different owner, or to one that does not exist, is refused because it could never apply. `GET /alarm-rules` shows a platform administrator every Client's rules, with the owner and the scope's target named. |
| **3.3** | 24 Sep 2026 | **Expected power, as a ceiling; power against radiation on locked axes; one Inverter in full.** ⚠ PROPOSED (the client has supplied no expected-power basis) / BUILT, frontend only, no schema change. *Exp Power (DC)* = plane-of-array irradiance × DC nameplate ÷ 1,000 W/m² (IEC 61724 reference power, the PR denominator); *Exp Power (AC)* = the DC reference × the Inverters' measured efficiency (median while generating), limited to the AC nameplate — below DC by the conversion loss, as on a real Plant. Lossless and not temperature-corrected — ceilings, not forecasts; replaced when the client names their basis. The single-Plant power trend overlays WMS `DIRECT_RADIATION` (new slot `env.direct_radiation`) on a second y-axis **derived from the first through the DC nameplate**, the one exception to Guardrail 22 and only with a DC capacity recorded. `GET /devices/{id}/operating-status` applies the v3.2 start/stop rule to one Device; the Inverter view shows it beside the Inverter's `DEVICE_STATUS` code, untranslated, since no meaning has been supplied for its values. |
| **3.2** | 24 Sep 2026 | **Plant start and stop are judged on the Inverters, with hysteresis, and derived from history.** ⚠ PROPOSED by the project — it **supersedes the client's supplied rule** (`TAG_CATALOGUE.md` §2.15.4: one 0.1 MW threshold on "the active power") and wants the client's confirmation — / BUILT. The Plant starts at the first minute its Inverters' summed `AC_ACTIVE_POWER` rises above **0.5 kW** and stops at the minute it falls back to **0 kW**; a restart the same day takes the stop back, so the day's last fall stands (the T-17 reading). Constants `PLANT_OPERATING_SOURCE`, `PLANT_START_ABOVE_KW`, `PLANT_STOP_AT_OR_BELOW_KW` replace `PLANT_RUNNING_THRESHOLD_KW` in `assumptions.py`; the rule is `domain/operating.py`. `GET /plants/{id}/operating-status` folds it over one-minute history on every request (a restart forgets nothing; yesterday needs no copy), marks a transition that happened inside a silence as unobserved rather than printing it as exact, and reports `unknown` — never `running` — for Inverters that went quiet while generating. The scheduler's `PLANT_START_TIME`/`PLANT_STOP_TIME` now use the same rule, which also ends a defect: the stop time was rewritten on every tick after sunset and read ~23:54 by the rollover. Peak load is the maximum of whatever the Current Power slot resolves to. **Grid status** is read from the VCB's `VCB_ON_FEEDBACK` contact — ⚠ ASSUMED, an interpretation; a Plant with no VCB has no grid status, never an assumed "connected". Slot `env.cloud_cover` added (WMS `CLOUD_COVER`); `/kpis` returns `specific_yield`. No migration. |
| **3.1** | 19 Sep 2026 | **Onboarding reads the broker instead of asking.** BUILT; no schema change. Engineers publish before we onboard, so Client codes, Plant codes, Collectors, Device codes and payload keys are observable facts before any form is filled in — a blank form was asking people to reproduce them from memory, and one wrong character produced a Device that looked correctly registered and silently decoded nothing. New `/discovery/{clients,plants,topic}` turn registration into confirmation: the topic supplies the code, the Collector is read from it, `expected_interval_s` is the **measured** gap between messages rather than the assumed 60 s, and the Tag mapping is the payload keys actually arriving matched against the catalogue with anything unmatched shown rather than hidden. ⚠ Reads `mqtt_raw_v`, **never MQTT** — Guardrail 3 forbids ingestion in the API process — so it reflects what ingest has *received*, and is empty when ingest is down. ⚠ **Super Admin only**: an unregistered topic is quarantined with `client_id = NULL` because attributing it by reading the topic is the inference Guardrail 5 forbids at ingest, so `mqtt_raw_v` shows those rows to a platform administrator alone. Discovery only proposes; registration stays deliberate. **`POST /clients` now creates the Client and its first User in one transaction** — a Client nobody can sign into looks finished on every screen — defaulting to `admin`, because `app_can_see_plant` grants an admin every Plant of their own Client and any other role would start with zero Plants (Guardrail 7). **`DELETE /devices/{id}` added**, refusing a Device with stored Readings unless forced: `readings` carries no foreign key, so a delete would strand its history under an id that resolves to nothing. **Planned Device counts are no longer an input** (OPEN-21 superseded in practice): a figure typed before any Device existed drifted from the moment one was registered, and the count that matters — `count(*)` over registered Devices by Type — is derived and shown when editing. The table and API field remain unused rather than dropped. |
| **3.0** | 19 Sep 2026 | **A Collector owns one outward edge, the boundary becomes a rule, and the diagram draws Devices that carry no current.** CONFIRMED (client, 19 Sep 2026) / BUILT in migration 0024. §1.1 and §3.4 stand: a Collector is an enclosure and **still never a Device** — no Model, no Type, no Tags, no topic, no Readings, and `devices` gains no foreign key to it. What it gains is a row (`plant_collectors`: plant, code, `parent_device_id`, note) so that *what the room feeds into* is stated once, on the box, instead of being repeated on all seventeen Inverters inside it and left for the reader to notice is identical. **Membership is unchanged and stays `devices.collector_code`**, because it comes from the topic and the topic is the sole authority for origin (Guardrail 5); a Collector needs no row to exist, so the table is expected to be sparse and every join to it is LEFT. With the box owning an edge, **a Device inside a Collector may no longer be wired to one outside it** — `domain/sld.crosses_collector_boundary`, enforced in the API rather than by a constraint because a CHECK cannot see the parent row and a composite foreign key is satisfied vacuously whenever either `collector_code` is NULL (MATCH SIMPLE). Hierarchy *within* a Collector is explicitly still allowed. Kular Green's existing wiring was migrated: 17 per-Inverter parents pointing at the MFM became one `MCR → MFM` edge. **Separately, `excluded_not_in_power_path` is now rendered** — dashed, labelled "no current", placed inside its Collector's box — so a Weather Station in the MCR is visible as being in the MCR. ⚠ `build_sld` is **unchanged** and the electrical tree still contains power-path Devices only: the model excludes them, the picture shows them, and conflating those two is what §2.3 warns against. Two new Guardrails (13 in BACKEND_SPEC §14): never wire across a Collector wall, and never draw a wire from a Collector to its own members. |
| **2.9** | 19 Sep 2026 | **Every dashboard figure was hours stale, for two unrelated reasons, neither of which raised anything.** Found by inspection after the operator reported delayed numbers; BUILT, behaviour only, no stored figure changed and no formula touched (OPEN-14/15/16 unaffected). **(1) Real-time aggregation had never been on.** `create_continuous_aggregate` takes `real_time=True` and 0005 always used it, but the helper only ever *wrote* the flag in the `False` branch and let the `True` case fall to TimescaleDB's default — which flipped in 2.13 from `materialized_only = false` to `true`. On 2.30 every tier was therefore created the opposite of what was asked for. Because the cascade is hierarchical, the lag compounded (`agg_1m` ~2 min → `agg_15m` ~32 min → `agg_1h` ~2.5 h → `agg_1d` ~4.5 h); measured at 20:09 UTC, `agg_1h`'s newest bucket was 17:00. Migration 0023 sets `materialized_only = false` on all four and the helper now writes the flag in both directions, since intent expressed by omission cannot survive a default changing underneath it. Cost measured at 5–10 ms per day-range query. **(2) `GET /plants/{id}/kpis` hardcoded the hourly tier** for every period, making *today* — the figure watched minute to minute — the worst-served on the platform. It now calls `domain/tiering.select_tier`, the same function the readings read path uses, which returns `agg_1m` for a day range; the tier is reported back as `source_tier` so "why does this number look old" is answerable from the response. **(3) On the frontend, the per-Plant KPI fan-out existed twice** — in `usePlantFleet` and again in `PortfolioDashboard` — both with `staleTime` and neither with `refetchInterval`, which is not a slow refresh but no refresh: every Portfolio, Plant Overview and Plant List figure was fixed at page load. Unified into one `usePlantKpiFanout` on a 10 s cadence, with `refetchOnWindowFocus` enabled for live figures only (a throttled background tab cannot be trusted to keep its own timer). `/plants/{id}/dashboard`, which already resolved against the Redis values ingest writes per message, moved from 30 s to 5 s. Measured after: Portfolio and Plant List re-ask every ~11 s, Single Plant's slots every ~6 s, against zero requests before. |
| **2.8** | 19 Sep 2026 | **A Collector is an enclosure, not a Device**, and the topic may omit it. CONFIRMED by the client 19 Sep 2026; IN SCHEMA in migration 0022. `devices.collector_code` records the `{collector_code}` segment as a *name*; commissioning-from-broker no longer registers a Device for it, and `python -m solarcms.cli collectors-from-topics --apply --retire-devices` repairs Plants commissioned under the old behaviour (re-pointing children at the retired Device's own parent first, so the chain closes over the gap). The Single Line Diagram, the plant schematic and the hierarchy editor draw a Collector as a **dashed outline around** the Devices sharing its name, never as a node — an outline may never enclose a Device that is not in it, so `build_sld` keeps same-Collector siblings adjacent and the renderer splits a group into several outlines rather than swallowing a stranger. `correlate_collector_failures` now groups on either form (`CollectorKey = int | str`), which is what keeps a failed MCR one Alarm rather than twenty, now that the MCR is not a Device. **Two new `topic_patterns` rows** for the five-segment shape `scms/v1/{client_code}/{plant_code}/{device_code}` (and its uppercase twin): equipment that sits in no enclosure publishes directly under the Plant, and `collector_code` NULL is the correct record of that, not a gap. **A Plant is filed under a Client before it exists:** `POST /plants` accepts `client_id`, **required** for a Super Admin (who is a member of no Client, and whose Plants previously landed under whichever Client the session had been switched into) and **ignored** for a Client Admin (I-9 unchanged — their Client comes from the session and nothing else). `GET /plants` returns `client_id`/`client_code`/`client_name` per row and takes an optional `client_id` filter, which ANDs with the policy and can therefore never widen what a Client Admin sees. The onboarding wizard makes the Client an explicit first step rather than a session switch. No units, formulas or thresholds are introduced; OPEN-14, OPEN-15 and OPEN-16 are unaffected. |
| **2.7** | 17 Sep 2026 | **Plant Overview separated from Plant List.** Both dashboard codes had rendered one component with different headings, so a User granted both saw two menu entries opening the same table, and tender §7 looked covered when it was one screen wearing two names. ⚠ PROPOSED (the tender names both without defining either): `plant_overview` is now a per-Plant card grid ordered by need for attention — open-Alarm severity, then offline Devices, never a KPI — and `plant_list` stays the table. Presentation only: the shared `usePlantFleet` hook fetches once for both, no new figure is shown, and OPEN-14/15/16 are unaffected. A map was deliberately not added — `latitude`/`longitude` are on the Plant detail response, not the list projection, and would need a backend change first. Added OPEN-23; §7 traceability row for tender §7 updated to Covered. |
| **2.6** | 17 Sep 2026 | **The client's broker migrated topic shape and fleet size, and nothing was ingested for 27 hours.** Observed, not reported: the publisher moved from the flat `KULAR_GREEN/{category}` shape to the canonical six-level contract, **uppercased** — `SCMS/V1/KULAR_GREEN/KULAR_GREEN/MCR/INVERTER_1` — and grew from 3 Devices to 20 (17 Inverters, an MFM, a PPC and a WMS, all behind collector `MCR`). Our subscription filter was still `KULAR_GREEN/#`, which is level-anchored and matched nothing, so not even `mqtt_raw` recorded the loss. Three fixes, all data rather than code: the filter, a second `topic_patterns` row for the uppercase shape (MQTT levels are case-sensitive and `TopicPattern.match` compares literals exactly — **not** case-folded in code, because folding would merge two Clients whose codes differ only by case, against Guardrail 5), and `devices.source_address` set to the exact topic, which is the resolver's first path and immune to both. The three legacy Devices are `decommissioned`, not deleted. **⚠ A payload key's meaning depends on the Device Type.** `VRY` reads 11.037 from the MFM (an 11 kV feeder, `HV_VOLTAGE_RY`, correct) and 799.9 from an Inverter (an 800 V LT bus) — resolving both through the flat `SOURCE_KEY_ALIASES` would have stored "799.9 kV", and only one of the three phases happened to breach the range check while `VYB` 795.5 and `VBR` 794.8 passed silently. New `SOURCE_KEY_ALIASES_BY_DEVICE_TYPE` and `alias_for()` resolve Type-first; `bind_tags` now takes the Type. `AC_VOLTAGE_*` valid_max raised 500 → 1500 V (the 500 V ceiling was ours and assumed a 415 V LT system) and `AC_VOLTAGE_AVG` added; `FREQUENCY_SETPOINT` valid_min lowered 45 → 0 (0 is the client's "not commanded" sentinel, published on every message while the control-enable contact is off). 30 short payload keys mapped — all ⚠ ASSUMED per §5.4, but corroborated by arithmetic that closes three ways: sqrt(3)·800 V·40 A = 55.4 kW vs `PAC` 55.097; 1089 V·52.1 A → 97.1% vs `EFF` 98.45; 17 Inverters ≈ 850 kW vs MFM `P` 879.78. New operator command `python -m solarcms.cli commission-from-broker` observes the broker, prints a plan, and writes only with `--apply` — a commissioning-time proposal a human accepts, never runtime attribution. |
| **2.5** | 17 Sep 2026 | **Dashboard slots and the four-stage Single Line Diagram** — how one fixed screen serves Plants that are wired differently. ⚠ PROPOSED (an engineering answer to F-14, not a client statement); SPECIFIED and BUILT in migration 0021. A **slot** is a position on the dashboard (`kpi.current_power`), not a Tag; it owns an ordered list of **candidates**, each naming a Device *Type*, a Tag and an aggregation, and the first candidate the Plant is actually bound for wins. `PLANT_ENERGY_SOURCE_PRECEDENCE` / `PLANT_POWER_SOURCE_PRECEDENCE` (§ assumptions) are this idea applied to two figures by hand and are now *imported* by the catalogue rather than restated. Every resolution carries provenance — which Device Type answered, how many Devices, whether it was measured or summed — because 6.32 MW off a settlement meter and 6.32 MW summed from twelve Inverters are different claims. Three ways of being undefined are distinguished and never collapsed to 0.0: `no_source` (a commissioning gap), `no_value` (an instrument that has gone quiet) and `unconfigured`. The SLD gains a second projection: `device_types.sld_stage` folds every power-path Device Type into exactly one of **PV Array → Inverters → Transformer → Grid**, always four, always in that order, so two Plants can be compared across the same diagram shape; `domain/sld.py`'s true `parent_device_id` tree is unchanged and remains the view for finding *which* Inverter. Per-Plant deviation lives in `plant_dashboard_slot_overrides` (Client-owned, RLS, expected empty — that it is usually empty is what distinguishes it from a per-Plant dashboard, which Guardrail 2 forbids). `device_table_columns` holds the curated columns of a per-Device summary table by Type. **No units, thresholds or formulas are introduced**: a slot says where a number comes from, never what it means, which is why this lands while OPEN-14, OPEN-15 and OPEN-16 remain open. Deliberately *not* a drag-and-drop canvas — see §3.7. |
| **2.4** | 16 Sep 2026 | **Third revision of the client's signal sheet, and calculated Tags** (`TAG_CATALOGUE.md` v1.2 §2.15). The sheet's new `FORMULA` column supplies the arithmetic for every "Need to Calculate" row: AVG VOLTAGE, TOTAL CURRENT, DC POWER, SPECIFIC YIELD and **PR**. **OPEN-16 is answered for PR** — and their formula, fed their own observed inputs, reproduces the 87.105 their broker publishes. It is *not* the IEC 61724 PR already implemented (theirs divides by GHI, not POA, and returns a percentage); both are kept so the two can be reconciled rather than conflated. CUF remains unspecified (T-16). SPECIFIED and BUILT: `tags.formula` + `derived_scope` hold the expression as **data**, evaluated by `domain/derived.py` against a parse whitelist, so a calculated metric is an INSERT exactly as a measured one is (I-2) and no Plant or Device name can reach a code path through it (Guardrail 2). Day-boundary rollover (23:55 **Plant-local**) and the 0.1 MW plant start/stop rule are SUPPLIED and built in `services/plant_kpi.py`. Inverter split into String and Central variants carrying **PV1–PV28** per-string inputs, held as a repeating group whose size is `devices.string_count` — a property of the unit, not the Model. The sheet's `DASHBOARD` Device is seeded as Device Type **`PLANT_KPI`**, renamed because "dashboard" already names a UI concept (§1.4); every Plant gets one and its Tags are computed, never published to. Migration 0020. Added OPEN-22; T-12 closed, T-15 to T-19 raised. |
| **2.3** | 12 Sep 2026 | **Commercial identity on a Client, and planned Device counts on a Plant** — both ⚠ PROPOSED (operator request, not client-confirmed), both SPECIFIED and BUILT in migration 0019. `clients` gains `client_number` (uniquely indexed where present), `gst_number` (GSTIN shape CHECK, checksum not verified), `contact_email` (a commercial contact, **not** a login), `contract_start_date` and `contract_valid_till`. The onboarding form asks for a contract *duration in days* because that is how the contract reads; the API resolves it to a date once, since a stored day count is stale the day after it is written. New table `plant_device_counts` records the planned Device count per Device Type — rows keyed on `device_types`, not columns on `plants`, for the reason guardrail 1 gives for metrics: a column per Type would need a migration every time the catalogue grows. Visibility inherits from `plants` in the manner 0012 established for `escalation_steps`. `POST /clients` moved from query parameters to a JSON body (a GSTIN in a query string lands in every access log). Added OPEN-20, OPEN-21. Not a client statement: if the real onboarding sheet differs, all of this is additive. |
| **2.2** | 11 Sep 2026 | **Second revision of the client's signal sheet** (`TAG_CATALOGUE.md` v1.1). Signal lists now cover 13 of 17 Device Types: ISOLATOR, FIRE SYSTEM, UPS, ABT METER, MODULE TRACKER added; PPC extended to five setpoint/enable pairs. OPEN-17 narrowed to `SMB` (ABT Meter list received, identical to MFM). OPEN-18 partly answered: the Transformer publishes OTI / WTI-1 / WTI-2 in °C, the VCB remains entirely DI. WMS `Range` column supplied — the only client-stated bounds. Inverter `AVG CURRENT` corrected to A. Reference Device Models (one per Type, carrying the client's signal list) recorded as the seed's placeholder until manufacturers and model numbers are named. Regions: `GET/POST/PATCH /regions` added (BACKEND_SPEC endpoint table). |
| **2.1** | 10 Sep 2026 | **Client signal schedule received.** New subordinate document `TAG_CATALOGUE.md` (rank 3) records it; `BROKER_OBSERVATIONS.md` added at rank 4. 17 Device Types re-confirmed by the client's own Device List. OPEN-15 narrowed to scaling and ranges — units now supplied for 7 of 17 Types. OPEN-12 all but answered: `IC-1/OG-2` feeder positions make MCR/ICR switchboard sections, hence Devices in the power path. Added OPEN-17 (10 missing signal lists, ABT Meter and SMB blocking), OPEN-18 (Transformer and VCB appear entirely Digital Input, invalidating an assumed threshold rule), OPEN-19 (`BATTERY CHARGER` unplaced). Recorded that roughly 30 of ~75 signals are DI, which the Tag model absorbs unchanged but which must not be throttled. |
| **2.0** | 10 Sep 2026 | **Merged `SINGLE_SOURCE_OF_TRUTH.md` v1.4 with `PLATFORM_ARCHITECTURE.md`.** Absorbed from the latter, with every superseded name corrected: DDL for all SPECIFIED tables (§3.6), design rationale (§3.5), workflow diagrams (§6), requirements traceability (§7), and the engineering not-yet-designed register (§8.2). Corrections applied during merge: `tenants`→`clients`, `tag_definitions`→`tags`, `alarm_events`→`alarms`, `locations` removed, `blocks` re-parented to Plant, four-role model replacing the five-role set, 17 Device Types replacing four. New findings: I-11 (ABT Meter for Financial Reports), and the observation that tender §23's three escalation levels cannot be expressed by role under the four-role model. Added Collector to §1.1. Fixed the §8 numbering gap. |
| 1.4 | 10 Sep 2026 | Hierarchy CONFIRMED, OPEN-3 resolved. Block defined as optional, flat, Client-named, geographic, capacity-bearing. `locations` retired. §3.4 reframed as three groupings. |
| 1.3 | 10 Sep 2026 | F-17 (we operate the broker), F-18 (per-Device Readings), F-19 (no history migration). OPEN-9 resolved. `collector_code` added to the topic format. §5.4 added. |
| 1.2 | 10 Sep 2026 | Device Type catalogue — 17 types. `in_power_path`, Model-level `variant`. ABT Meter and PPC consequences recorded. |
| 1.1 | 10 Sep 2026 | F-15, F-16. F-3 upheld against evidence. I-9, I-10, §3.4. Ingestion contract. OPEN-1 revised to Tag. Evidence section added. |
| 1.0 | 10 Sep 2026 | Initial consolidation: ubiquitous language, confirmed facts, open decisions. |
