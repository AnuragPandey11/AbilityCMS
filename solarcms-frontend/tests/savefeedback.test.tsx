/**
 * Every save ends in a notice: a tick and "Saved", or a cross and the reason.
 *
 * Before this nothing said whether a save worked — a save the server accepted
 * and one it refused looked the same until the page was reloaded.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import {
  request,
  setWriteFeedbackHandler,
  UNREACHABLE_MESSAGE,
  type WriteFeedback,
} from "@/api/client";
import { deleteDevice } from "@/api/endpoints/devices";
import { changePlantStatus } from "@/api/endpoints/plants";
import { Drawer } from "@/components/ui/Drawer";
import { setTokens } from "@/api/tokens";
import {
  BATCH_SETTLE_MS,
  begin,
  EMPTY_BATCH,
  FAILED_VISIBLE_MS,
  finish,
  PENDING_DELAY_MS,
  resetSaveFeedback,
  SAVED_VISIBLE_MS,
  summarise,
  useSaveFeedback,
} from "@/state/saveFeedback";
import { SaveFeedback } from "@/components/ui/SaveFeedback";

const TOKENS = {
  access_token: "a", refresh_token: "r", token_type: "bearer", expires_at: "2099-01-01T00:00:00Z",
};

function respond(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("what a finished batch says", () => {
  it("one accepted write is Saved", () => {
    expect(summarise({ ...EMPTY_BATCH, saved: 1 })).toEqual({ kind: "saved", text: "Saved" });
  });

  it("several accepted writes from one press are one notice", () => {
    expect(summarise({ ...EMPTY_BATCH, saved: 3 })).toEqual({
      kind: "saved", text: "Saved 3 changes",
    });
  });

  it("a lone refusal is the server's own sentence", () => {
    expect(summarise({ ...EMPTY_BATCH, failures: ["string count above 28"] })).toEqual({
      kind: "failed", text: "string count above 28",
    });
  });

  it("a refusal is never hidden behind the ticks around it", () => {
    const summary = summarise({ inFlight: 0, saved: 2, failures: ["first", "second"] });
    expect(summary?.kind).toBe("failed");
    expect(summary?.text).toBe("2 of 4 changes were not saved: first (and 1 more)");
  });

  it("only quiet endings say nothing", () => {
    expect(summarise(EMPTY_BATCH)).toBeNull();
  });

  it("counts writes in and out", () => {
    let batch = begin(begin(null));
    expect(batch.inFlight).toBe(2);
    batch = finish(batch, { kind: "saved" });
    batch = finish(batch, { kind: "quiet" });
    expect(batch).toEqual({ inFlight: 0, saved: 1, failures: [] });
  });
});

describe("how the client reports each write", () => {
  const events: WriteFeedback[] = [];
  const outcomes = () =>
    events.flatMap((event) => (event.phase === "end" ? [event.outcome] : []));

  beforeEach(() => {
    events.length = 0;
    setTokens(TOKENS);
    setWriteFeedbackHandler((event) => events.push(event));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(String(input), "http://localhost");
        const path = url.pathname.replace(/^\/api/, "");
        if (path === "/offline") throw new TypeError("Failed to fetch");
        if (path === "/aborted") throw new DOMException("aborted", "AbortError");
        if (path === "/refused") {
          return respond({ title: "Conflict", status: 409, detail: "That key is already bound." }, 409);
        }
        if (path === "/broken") return respond({ title: "Error", status: 500, detail: "SQL…" }, 500);
        if (path === "/plants/3/status") {
          const { force } = JSON.parse(String(init?.body)) as { force: boolean };
          return force
            ? respond({ id: 3, status: "active", changed: true })
            : respond({ title: "Conflict", status: 409, detail: "2 blocking issue(s)" }, 409);
        }
        if (path === "/devices/7") {
          return url.searchParams.get("force") === "true"
            ? respond({ deleted: 7, code: "X", readings_deleted: 3 })
            : respond({ title: "Conflict", status: 409, detail: "has 3 stored Readings" }, 409);
        }
        return init?.method === "DELETE" ? respond(null, 204) : respond({ ok: true });
      }),
    );
  });

  afterEach(() => {
    setWriteFeedbackHandler(() => {});
    setTokens(null);
    vi.unstubAllGlobals();
  });

  it("an accepted write starts and ends saved, a 204 included", async () => {
    await request("/plants/1", { method: "PATCH", body: {} });
    await request("/blocks/2", { method: "DELETE" });
    expect(events.map((event) => event.phase)).toEqual(["start", "end", "start", "end"]);
    expect(outcomes()).toEqual([{ kind: "saved" }, { kind: "saved" }]);
  });

  it("a refusal carries the sentence a person may read", async () => {
    await expect(request("/refused", { method: "POST" })).rejects.toThrow();
    expect(outcomes()).toEqual([{ kind: "failed", message: "That key is already bound." }]);
  });

  it("a server error never shows the server's own text", async () => {
    await expect(request("/broken", { method: "PUT" })).rejects.toThrow();
    const [outcome] = outcomes();
    expect(outcome.kind).toBe("failed");
    expect(outcome.kind === "failed" && outcome.message).not.toContain("SQL");
  });

  it("no answer at all is a failure that says so", async () => {
    await expect(request("/offline", { method: "POST" })).rejects.toThrow();
    expect(outcomes()).toEqual([{ kind: "failed", message: UNREACHABLE_MESSAGE }]);
  });

  it("a cancelled write is quiet", async () => {
    await expect(request("/aborted", { method: "POST" })).rejects.toThrow();
    expect(outcomes()).toEqual([{ kind: "quiet" }]);
  });

  it("a refusal the screen expects is quiet, and the confirmed retry is saved", async () => {
    await expect(deleteDevice(7)).rejects.toThrow();
    await deleteDevice(7, true);
    expect(outcomes()).toEqual([{ kind: "quiet" }, { kind: "saved" }]);
  });

  it("the readiness gate's 409 is quiet, and activating anyway is saved", async () => {
    await expect(changePlantStatus(3, "active")).rejects.toThrow();
    await changePlantStatus(3, "active", { force: true });
    expect(outcomes()).toEqual([{ kind: "quiet" }, { kind: "saved" }]);
  });

  it("reads, read-only POSTs and signing in report nothing", async () => {
    await request("/plants");
    await request("/reports/custom/x", { method: "POST", body: {}, read: true });
    await request("/auth/logout", { method: "POST" });
    expect(events).toEqual([]);
  });
});

describe("the notice", () => {
  const { receive } = useSaveFeedback.getState();
  const start = (id: number) => act(() => receive({ id, phase: "start" }));
  const end = (id: number, outcome: Parameters<typeof finish>[1]) =>
    act(() => receive({ id, phase: "end", outcome }));
  const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms));
  const notice = () => useSaveFeedback.getState().notice;

  beforeEach(() => {
    vi.useFakeTimers();
    resetSaveFeedback();
  });

  afterEach(() => {
    resetSaveFeedback();
    vi.useRealTimers();
  });

  it("a quick save shows no spinner, then a tick that goes away", () => {
    start(1);
    advance(100);
    end(1, { kind: "saved" });
    expect(notice()).toBeNull();
    advance(BATCH_SETTLE_MS);
    expect(notice()).toMatchObject({ kind: "saved", text: "Saved" });
    advance(SAVED_VISIBLE_MS);
    expect(notice()).toBeNull();
  });

  it("a slow save says Saving… until it ends", () => {
    start(1);
    advance(PENDING_DELAY_MS);
    expect(notice()?.kind).toBe("pending");
    end(1, { kind: "saved" });
    advance(BATCH_SETTLE_MS);
    expect(notice()?.kind).toBe("saved");
  });

  it("writes one after another are one notice", () => {
    for (const id of [1, 2, 3]) {
      start(id);
      end(id, { kind: "saved" });
      advance(BATCH_SETTLE_MS - 50);
    }
    expect(notice()).toBeNull();
    advance(50);
    expect(notice()).toMatchObject({ kind: "saved", text: "Saved 3 changes" });
  });

  it("a refusal stays longer than a tick", () => {
    start(1);
    end(1, { kind: "failed", message: "No." });
    advance(BATCH_SETTLE_MS + SAVED_VISIBLE_MS);
    expect(notice()).toMatchObject({ kind: "failed", text: "No." });
    advance(FAILED_VISIBLE_MS);
    expect(notice()).toBeNull();
  });

  it("a quiet ending takes the spinner away and says nothing", () => {
    start(1);
    advance(PENDING_DELAY_MS);
    end(1, { kind: "quiet" });
    advance(BATCH_SETTLE_MS);
    expect(notice()).toBeNull();
  });

  it("an earlier notice's timer never hides a later one", () => {
    start(1);
    end(1, { kind: "saved" });
    advance(BATCH_SETTLE_MS);
    advance(SAVED_VISIBLE_MS - 100);
    start(2);
    end(2, { kind: "failed", message: "Later." });
    advance(BATCH_SETTLE_MS);
    advance(200);
    expect(notice()).toMatchObject({ kind: "failed", text: "Later." });
  });
});

describe("on screen", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetSaveFeedback();
  });

  afterEach(() => {
    cleanup();
    resetSaveFeedback();
    vi.useRealTimers();
  });

  it("shows the tick, and says it to a screen reader", () => {
    render(<SaveFeedback />);
    act(() => {
      useSaveFeedback.getState().receive({ id: 1, phase: "start" });
      useSaveFeedback.getState().receive({ id: 1, phase: "end", outcome: { kind: "saved" } });
      vi.advanceTimersByTime(BATCH_SETTLE_MS);
    });
    expect(screen.getByTestId("save-feedback").dataset.kind).toBe("saved");
    expect(screen.getByRole("status").textContent).toBe("Saved");
  });

  it("is fed by the client once mounted", async () => {
    vi.useRealTimers();
    setTokens(TOKENS);
    vi.stubGlobal("fetch", vi.fn(async () => respond({ ok: true })));
    render(<SaveFeedback />);
    await act(async () => {
      await request("/plants/1", { method: "PATCH", body: {} });
      await new Promise((resolve) => setTimeout(resolve, BATCH_SETTLE_MS + 50));
    });
    expect(screen.getByRole("status").textContent).toBe("Saved");
    vi.unstubAllGlobals();
    setTokens(null);
  });

  const save = (id: number, outcome: Parameters<typeof finish>[1]) =>
    act(() => {
      useSaveFeedback.getState().receive({ id, phase: "start" });
      useSaveFeedback.getState().receive({ id, phase: "end", outcome });
      vi.advanceTimersByTime(BATCH_SETTLE_MS);
    });

  it("a refusal is announced as an alert, and never takes a click", () => {
    render(<SaveFeedback />);
    save(1, { kind: "failed", message: "Refused." });
    expect(screen.getByRole("alert").textContent).toBe("Refused.");
    expect(screen.getByTestId("save-feedback").closest(".pointer-events-none")).not.toBeNull();
  });

  it("a second Saved is a new node, so it is announced again", () => {
    render(<SaveFeedback />);
    save(1, { kind: "saved" });
    const first = screen.getByRole("status").firstElementChild;
    save(2, { kind: "saved" });
    const second = screen.getByRole("status").firstElementChild;
    expect(second?.textContent).toBe("Saved");
    expect(second).not.toBe(first);
  });

  it("while a drawer is open the words are spoken from inside it", () => {
    const { rerender } = render(
      <>
        <SaveFeedback />
        <Drawer open title="Sizes" onClose={() => {}}>body</Drawer>
      </>,
    );
    save(1, { kind: "saved" });
    const dialog = screen.getByRole("dialog");
    const speaking = screen.getAllByRole("status").filter((region) => region.textContent);
    expect(speaking).toHaveLength(1);
    expect(dialog.contains(speaking[0])).toBe(true);

    rerender(
      <>
        <SaveFeedback />
        <Drawer open={false} title="Sizes" onClose={() => {}}>body</Drawer>
      </>,
    );
    save(2, { kind: "saved" });
    expect(screen.getAllByRole("status").filter((region) => region.textContent)).toHaveLength(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
