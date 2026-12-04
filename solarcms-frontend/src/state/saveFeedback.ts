/**
 * What the save notice says, worked out from the writes `api/client` reports.
 *
 * Nothing on screen used to say whether a save worked. Some buttons wrote a
 * sentence somewhere below the fold, most wrote nothing, and a save the server
 * accepted looked exactly like one it refused until the page was reloaded. Now
 * every write the application makes ends in a notice: a tick and "Saved", or a
 * cross and the server's own reason.
 *
 * Writes that follow one another are one change to the person who pressed the
 * button — a Data Issues fix is a PATCH then a POST, Sizes & tariff saves every
 * Inverter and then the Plant — so they are gathered into one **batch** and
 * judged once, after the last has ended and nothing new began within
 * `BATCH_SETTLE_MS`. One notice per request would flash a dozen ticks for one
 * press.
 *
 * The rules (`begin`, `finish`, `summarise`) are pure; the store holds the
 * timers.
 */

import { create } from "zustand";
import { setWriteFeedbackHandler, type WriteFeedback, type WriteOutcome } from "@/api/client";
import { WRITE_SETTLE_MS } from "@/api/afterWrite";

/** "Saving…" appears only for a save slow enough to be wondered about. */
export const PENDING_DELAY_MS = 350;
/** How long a batch waits, once nothing is in flight, for the next write of the same press. */
export const BATCH_SETTLE_MS = WRITE_SETTLE_MS;
/** A tick is read in a glance. */
export const SAVED_VISIBLE_MS = 2_400;
/** A refusal has a sentence to read. */
export const FAILED_VISIBLE_MS = 9_000;

export interface Batch {
  /** Writes started and not yet ended. */
  inFlight: number;
  saved: number;
  /** The reason for each refusal, in the order they ended. */
  failures: string[];
}

export type Notice =
  | { kind: "pending"; seq: number }
  | { kind: "saved"; seq: number; text: string }
  | { kind: "failed"; seq: number; text: string };

export const EMPTY_BATCH: Batch = { inFlight: 0, saved: 0, failures: [] };

export function begin(batch: Batch | null): Batch {
  const held = batch ?? EMPTY_BATCH;
  return { ...held, inFlight: held.inFlight + 1 };
}

export function finish(batch: Batch | null, outcome: WriteOutcome): Batch {
  const held = batch ?? EMPTY_BATCH;
  const inFlight = Math.max(0, held.inFlight - 1);
  if (outcome.kind === "saved") return { ...held, inFlight, saved: held.saved + 1 };
  if (outcome.kind === "failed") {
    return { ...held, inFlight, failures: [...held.failures, outcome.message] };
  }
  return { ...held, inFlight };
}

/**
 * What a finished batch tells the person, or nothing.
 *
 * A refusal always wins over the ticks around it — "Saved" over a half-applied
 * change is the one message this must never give — and says how much of the
 * change it was, because the rest *was* saved.
 */
export function summarise(batch: Batch): { kind: "saved" | "failed"; text: string } | null {
  const { saved, failures } = batch;
  if (failures.length > 0) {
    const reason = failures[0];
    const total = saved + failures.length;
    if (total === 1) return { kind: "failed", text: reason };
    const others = failures.length > 1 ? ` (and ${failures.length - 1} more)` : "";
    return {
      kind: "failed",
      text: `${failures.length} of ${total} changes were not saved: ${reason}${others}`,
    };
  }
  if (saved === 0) return null;
  return { kind: "saved", text: saved === 1 ? "Saved" : `Saved ${saved} changes` };
}

/** Where the words are spoken when no dialog is open. */
export const ROOT_HOST = "root";

interface SaveFeedbackState {
  notice: Notice | null;
  /**
   * Open modal dialogs, oldest first. A screen reader treats everything outside
   * an `aria-modal` dialog as absent — VoiceOver does not announce a live
   * region there — and most saves are made in a drawer, so the words are
   * spoken from inside the topmost one (`SaveAnnouncer`), and from the root
   * only when none is open.
   */
  hosts: string[];
  openHost: (id: string) => void;
  closeHost: (id: string) => void;
  /** Feed one event from `api/client`. Exported for tests. */
  receive: (event: WriteFeedback) => void;
}

let batch: Batch | null = null;
let seq = 0;
let pendingTimer: ReturnType<typeof setTimeout> | undefined;
let settleTimer: ReturnType<typeof setTimeout> | undefined;
let hideTimer: ReturnType<typeof setTimeout> | undefined;

function clearTimers(): void {
  clearTimeout(pendingTimer);
  clearTimeout(settleTimer);
  clearTimeout(hideTimer);
  pendingTimer = settleTimer = hideTimer = undefined;
}

export const useSaveFeedback = create<SaveFeedbackState>((set, get) => {
  const show = (notice: Notice | null): void => {
    clearTimeout(hideTimer);
    hideTimer = undefined;
    set({ notice });
    if (notice === null || notice.kind === "pending") return;
    const shown = notice.seq;
    hideTimer = setTimeout(
      () => {
        if (get().notice?.seq === shown) set({ notice: null });
      },
      notice.kind === "saved" ? SAVED_VISIBLE_MS : FAILED_VISIBLE_MS,
    );
  };

  const close = (): void => {
    const done = batch;
    batch = null;
    clearTimeout(pendingTimer);
    pendingTimer = undefined;
    const summary = done ? summarise(done) : null;
    if (summary !== null) {
      show({ ...summary, seq: ++seq });
    } else if (get().notice?.kind === "pending") {
      // Only quiet endings — cancelled, or a refusal the screen explains.
      show(null);
    }
  };

  return {
    notice: null,
    hosts: [],
    openHost: (id) => set((state) => ({ hosts: [...state.hosts.filter((h) => h !== id), id] })),
    closeHost: (id) => set((state) => ({ hosts: state.hosts.filter((h) => h !== id) })),
    receive: (event) => {
      if (event.phase === "start") {
        clearTimeout(settleTimer);
        settleTimer = undefined;
        const fresh = batch === null;
        batch = begin(batch);
        if (fresh) {
          clearTimeout(pendingTimer);
          pendingTimer = setTimeout(() => {
            if (batch !== null && batch.inFlight > 0) show({ kind: "pending", seq: ++seq });
          }, PENDING_DELAY_MS);
        }
        return;
      }
      batch = finish(batch, event.outcome);
      if (batch.inFlight === 0) {
        clearTimeout(settleTimer);
        settleTimer = setTimeout(close, BATCH_SETTLE_MS);
      }
    },
  };
});

/** Listen to `api/client`. Called once, when the application starts. */
export function connectSaveFeedback(): () => void {
  setWriteFeedbackHandler((event) => useSaveFeedback.getState().receive(event));
  return () => {
    setWriteFeedbackHandler(() => {});
    resetSaveFeedback();
  };
}

/** Forget the batch and the notice — for tests, and when the listener is disconnected. */
export function resetSaveFeedback(): void {
  clearTimers();
  batch = null;
  useSaveFeedback.setState({ notice: null });
}

/** Whether `host` is where the words are spoken now. */
export function speaksFrom(host: string, hosts: readonly string[]): boolean {
  return hosts.length === 0 ? host === ROOT_HOST : hosts[hosts.length - 1] === host;
}
