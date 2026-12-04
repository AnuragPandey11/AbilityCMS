/**
 * The notice every save ends in: a tick that draws itself and "Saved", or a
 * cross and the reason the server gave.
 *
 * One for the whole application, fed by `api/client` through
 * `state/saveFeedback`, so no button has to remember to say anything — most
 * never did.
 *
 * **Top centre, above every drawer (`z-[70]`, drawers are 50), and never takes
 * a click.** The saves people make most are in a drawer, whose Save button is
 * at the bottom right — on a phone the drawer is the whole width — so a notice
 * at the bottom sat on the very button somebody retries after a refusal. At
 * the top it covers at most a title. It has no dismiss button for the same
 * reason: a tick goes in 2.4 s, a refusal in 9 s, and the next save replaces
 * either.
 *
 * Design rules it keeps: the tick is `ok` green and the card stays plain — a
 * frame lights up only for bad news, so a refusal gets the `bad` frame and a
 * success does not. Motion stops under `prefers-reduced-motion` (index.css).
 */

import { useEffect } from "react";
import {
  connectSaveFeedback,
  ROOT_HOST,
  speaksFrom,
  useSaveFeedback,
  type Notice,
} from "@/state/saveFeedback";

export function SaveFeedback(): JSX.Element {
  useEffect(() => connectSaveFeedback(), []);
  const notice = useSaveFeedback((state) => state.notice);

  return (
    <>
      <SaveAnnouncer host={ROOT_HOST} />
      <div
        aria-hidden
        className="pointer-events-none fixed inset-x-0 top-4 z-[70] flex justify-center px-4"
      >
        {notice ? <Toast key={notice.seq} notice={notice} /> : null}
      </div>
    </>
  );
}

/**
 * The notice in words, for a screen reader.
 *
 * Mounted at the root and inside every `Drawer`; only the topmost open dialog's
 * copy — or the root's, when none is open — holds the words (`speaksFrom`),
 * because a live region outside an `aria-modal` dialog is not announced. The
 * regions themselves are always mounted, since one added at the moment it
 * speaks is not reliably announced either, and the words are keyed on the
 * notice so a second "Saved" is a new node and is announced again.
 */
export function SaveAnnouncer({ host }: { host: string }): JSX.Element {
  const notice = useSaveFeedback((state) => state.notice);
  const speaks = useSaveFeedback((state) => speaksFrom(host, state.hosts));
  const said = speaks ? notice : null;
  const words = said === null ? null : said.kind === "pending" ? "Saving" : said.text;

  return (
    <>
      <div role="status" aria-live="polite" className="sr-only">
        {said !== null && said.kind !== "failed" ? <span key={said.seq}>{words}</span> : null}
      </div>
      <div role="alert" aria-live="assertive" className="sr-only">
        {said?.kind === "failed" ? <span key={said.seq}>{words}</span> : null}
      </div>
    </>
  );
}

/** Register a dialog as where the words are spoken while it is open. */
export function useSaveAnnouncerHost(host: string, open: boolean): void {
  useEffect(() => {
    if (!open) return;
    const { openHost, closeHost } = useSaveFeedback.getState();
    openHost(host);
    return () => closeHost(host);
  }, [host, open]);
}

function Toast({ notice }: { notice: Notice }): JSX.Element {
  const failed = notice.kind === "failed";
  return (
    <div
      data-testid="save-feedback"
      data-kind={notice.kind}
      className={
        "save-toast-in surface-card flex max-w-md items-center gap-3 rounded-card border py-2.5 pl-3 pr-4 " +
        (failed ? "border-bad/60" : "border-line")
      }
    >
      <Mark kind={notice.kind} />
      <p className="min-w-0 text-sm text-ink">
        {notice.kind === "pending" ? "Saving…" : notice.text}
      </p>
    </div>
  );
}

/** A tick drawn in, a cross drawn in, or a turning arc while the save is out. */
function Mark({ kind }: { kind: Notice["kind"] }): JSX.Element {
  if (kind === "pending") {
    return (
      <svg
        width="22" height="22" viewBox="0 0 24 24"
        className="save-mark-pending shrink-0 animate-spin text-accent"
      >
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeOpacity="0.2" strokeWidth="2.2" />
        <path d="M21 12a9 9 0 0 0-9-9" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      </svg>
    );
  }
  const tone = kind === "saved" ? "text-ok" : "text-bad";
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" className={`save-mark shrink-0 ${tone}`}>
      <circle
        className="save-mark-ring"
        cx="12" cy="12" r="10"
        fill="none" stroke="currentColor" strokeWidth="2" pathLength={1}
      />
      <path
        className="save-mark-stroke"
        d={kind === "saved" ? "M7.2 12.4 10.6 15.8 16.9 8.9" : "M8.4 8.4 15.6 15.6M15.6 8.4 8.4 15.6"}
        fill="none" stroke="currentColor" strokeWidth="2.4"
        strokeLinecap="round" strokeLinejoin="round" pathLength={1}
      />
    </svg>
  );
}
