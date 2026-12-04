/**
 * One Inverter's PV strings over time, every string on one graph — the client's
 * request (4 Dec 2026): the heatmap says which string is weak *now*, this says
 * since when, and whether it was always so.
 *
 * Built as every other one-graph screen is (`LanedTrendChart`, a "Select
 * readings" menu, only the ticked Tags fetched — `useDeviceTrends`): each
 * string is its `PVn_CURRENT`, all in one unit, so they overlay on one scale
 * in real amperes and a string that falls away from its neighbours is a line
 * apart from them.
 *
 * ── Which strings ───────────────────────────────────────────────────────────
 * Exactly the strings the heatmap draws for this Inverter — the server's list,
 * up to its recorded `string_count` — never "every PV input it is bound to": a
 * Device commissioned from the broker is bound to all 28 and an unused input
 * reads zero (CLAUDE.md, String Analysis). With no count recorded there are no
 * strings, and the panel says why rather than drawing an empty chart
 * (Guardrail 26).
 *
 * ── Twenty-four lines ───────────────────────────────────────────────────────
 * The palette has eight validated colours; past eight strings the lines go
 * dashed, then dotted (`trendLanes.dashFor`, switched on here alone by
 * `distinguishBeyondPalette`), and the tooltip lists every string by name. One point budget is spent across every ticked string, so
 * with more than about twelve ticked "Today" is read at 15-minute buckets —
 * the tier badge says so, and unticking strings sharpens it.
 */

import { useMemo, useState } from "react";
import { useTags } from "@/api/hooks";
import type { DeviceListItem, InverterStrings, Tag } from "@/api/schemas";
import type { TrendWindow } from "@/api/trendWindow";
import { LanedTrendChart } from "@/components/charts/LanedTrendChart";
import { useTrendSelection } from "@/components/charts/useTrendSelection";
import { TREND_WINDOWS, useDeviceTrends } from "@/components/devices/useDeviceTrends";
import { deviceTrendOption } from "@/components/devices/trendOption";
import { ErrorState } from "@/components/state";
import { Panel, SegmentedControl } from "@/components/ui";

/** The catalogue code of string `n`'s current. */
export function stringCurrentCode(n: number): string {
  return `PV${n}_CURRENT`;
}

export function StringTrends({
  inverter,
  device,
  timezone,
}: {
  inverter: InverterStrings;
  /** The Inverter's Device row; null while the Plant's Devices load. */
  device: DeviceListItem | null;
  timezone: string;
}): JSX.Element {
  const [trendWindow, setTrendWindow] = useState<TrendWindow>("today");
  const tagsQuery = useTags();
  const tagsByCode = useMemo(
    () => new Map((tagsQuery.data ?? []).map((tag) => [tag.code, tag] as [string, Tag])),
    [tagsQuery.data],
  );
  const tagsById = useMemo(
    () => new Map((tagsQuery.data ?? []).map((tag) => [tag.id, tag] as [number, Tag])),
    [tagsQuery.data],
  );

  const strings = useMemo(
    () =>
      [...inverter.strings]
        .sort((a, b) => a.n - b.n)
        .map((string) => ({
          key: `pv${string.n}`,
          label: `PV${string.n}`,
          tag: tagsByCode.get(stringCurrentCode(string.n)),
        })),
    [inverter.strings, tagsByCode],
  );

  // Every string ticked to start: "all the strings of one inverter in one graph".
  const selection = useTrendSelection(
    strings.map((entry) => ({
      key: entry.key,
      unavailableReason: entry.tag ? null : "The catalogue has no current reading for this string.",
    })),
    strings.map((entry) => entry.key),
  );
  const trends = useDeviceTrends(
    device,
    strings.filter((entry) => selection.selected.has(entry.key)).map((entry) => entry.tag),
    trendWindow,
    timezone,
    tagsById,
  );
  const range = trends.range;
  const options = strings.map((entry) =>
    deviceTrendOption({
      key: entry.key,
      label: entry.label,
      tag: entry.tag,
      reason: entry.tag ? null : "The catalogue has no current reading for this string.",
      trends,
    }),
  );

  return (
    <Panel
      title={
        <span className="text-base">
          Strings over time · <span className="font-mono">{inverter.code}</span>
        </span>
      }
      subtitle={
        <span className="text-sm">
          Every string's current on one scale, so a string that falls away from the others shows as a line
          apart. A break in a line is a stretch with no reading — not a zero, and never drawn as one.
        </span>
      }
      actions={
        strings.length > 0 ? (
          <SegmentedControl
            label="String trend window"
            value={trendWindow}
            onChange={setTrendWindow}
            options={TREND_WINDOWS}
          />
        ) : undefined
      }
      padding="p-4"
    >
      {strings.length === 0 ? (
        <p className="text-sm leading-snug text-ink-muted">
          {inverter.undefined_reason ?? "This Inverter reports no PV strings, so there is nothing to draw."}
        </p>
      ) : trends.isError ? (
        <ErrorState error={trends.error} retry={trends.refetch} />
      ) : (
        <LanedTrendChart
          options={options}
          selected={selection.selected}
          onSelectedChange={selection.setSelected}
          from={range ? Date.parse(range.from) : 0}
          to={range ? Date.parse(range.to) : 0}
          day={range?.day ?? null}
          timezone={timezone}
          isLoading={trends.isLoading || range === null || device === null || tagsQuery.isLoading}
          menuLabel="Select strings"
          emptyHint="Pick at least one string from the list to draw it."
          distinguishBeyondPalette
        />
      )}
    </Panel>
  );
}
