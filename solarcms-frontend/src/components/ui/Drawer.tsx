/**
 * A slide-over detail panel.
 *
 * ── Why detail opens beside the page rather than inside it ──────────────────
 * The dashboard's constraint is that it fits one screen. An expander that grows
 * in place satisfies the first click and destroys the property: the section
 * below it moves, the screen becomes a scrolling document again, and closing
 * the expander leaves the reader somewhere they did not choose to be. A drawer
 * leaves the summary exactly where it was, so the answer to "what was I
 * looking at" is still on screen behind it, and closing returns to an unchanged
 * page.
 *
 * It is also the right shape for the content. These panels hold the *full* list
 * behind a summary — every slot in a panel, every Device in a stage — which is
 * a tall, narrow thing. A tall narrow thing in a wide page pushes everything
 * down; in a right-hand drawer it simply scrolls.
 *
 * ── Accessibility, which a div with an onClick does not get for free ────────
 * Escape closes it, the backdrop closes it, focus moves into the panel on open
 * and back to whatever opened it on close, and the page behind it does not
 * scroll while it is up. `role="dialog"` + `aria-modal` + a labelled heading,
 * so a screen reader announces it as a panel rather than reading it as more
 * page.
 */

import { useEffect, useId, useRef, type ReactNode } from "react";
import { IconClose } from "@/components/icons";
import { SaveAnnouncer, useSaveAnnouncerHost } from "@/components/ui/SaveFeedback";

/**
 * Page-scroll locking, counted rather than remembered per drawer.
 *
 * ⚠ The obvious implementation — each drawer stores `document.body.style
 * .overflow` on open and writes it back on close — is wrong the moment two
 * drawers hand over to each other, which is exactly what a stage list opening
 * a Device does. The second drawer mounts while the first still has the body
 * locked, captures `"hidden"` as the value to restore, and puts it back when
 * it closes. The page is then locked with no drawer on screen and **cannot be
 * scrolled again for the rest of the session** — silent, and impossible to
 * attribute to the drawer that caused it.
 *
 * A count fixes it: the first drawer to open locks, the last to close
 * restores, and a handover never touches the lock at all.
 */
let openDrawers = 0;
let overflowBeforeLock = "";

function lockPageScroll(): () => void {
  if (openDrawers === 0) {
    overflowBeforeLock = document.body.style.overflow;
    document.body.style.overflow = "hidden";
  }
  openDrawers += 1;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    openDrawers = Math.max(0, openDrawers - 1);
    if (openDrawers === 0) document.body.style.overflow = overflowBeforeLock;
  };
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
  size = "narrow",
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  /**
   * `narrow` for a list behind a summary — the usual case. `wide` for a view
   * that is a whole screen of its own, such as one Inverter in full: still a
   * drawer, so the page behind is unchanged and Escape returns to it, but with
   * the width a grid of figures and charts needs. Its body is the sunken tray,
   * because what sits in it is cards.
   */
  size?: "narrow" | "wide";
}): JSX.Element | null {
  const panelRef = useRef<HTMLDivElement>(null);
  // Labelled by its own heading, so a title made of markup — a code beside a
  // name — still names the dialog for a screen reader.
  const headingId = useId();
  // Whatever had focus when this opened, so it can be given back on close. A
  // drawer that drops focus to <body> sends a keyboard user back to the top of
  // the document for every glance at a detail panel.
  const returnFocusTo = useRef<HTMLElement | null>(null);
  // While open, a save's "Saved" is spoken from inside this dialog: outside an
  // aria-modal dialog a live region is not announced (`SaveAnnouncer`).
  const announcerHost = useId();
  useSaveAnnouncerHost(announcerHost, open);

  useEffect(() => {
    if (!open) return;
    returnFocusTo.current = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);

    // The page behind must not scroll under the drawer — on a trackpad the
    // scroll otherwise passes through and the reader loses their place.
    const releaseScroll = lockPageScroll();

    return () => {
      document.removeEventListener("keydown", onKey);
      releaseScroll();
      returnFocusTo.current?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button
        type="button"
        aria-label="Close the detail panel"
        onClick={onClose}
        className="absolute inset-0 bg-black/45 backdrop-blur-[1px]"
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={headingId}
        tabIndex={-1}
        className={`relative flex h-full w-full ${
          size === "wide" ? "max-w-[min(78rem,100vw)]" : "max-w-[min(30rem,100vw)]"
        } flex-col border-l border-line bg-surface-raised shadow-card outline-none`}
      >
        <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <h2 id={headingId} className={`${size === "wide" ? "text-xl" : "text-sm"} font-semibold text-ink`}>
              {title}
            </h2>
            {subtitle ? (
              <div
                className={`mt-0.5 leading-snug text-ink-muted ${size === "wide" ? "text-sm" : "text-[11px]"}`}
              >
                {subtitle}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="shrink-0 rounded-control border border-line p-1.5 text-ink-muted transition hover:text-ink"
          >
            <IconClose size={15} />
          </button>
        </header>

        <div
          className={`min-h-0 flex-1 overflow-y-auto ${
            size === "wide" ? "bg-surface-sunken/80 p-4 sm:p-5" : "px-4 py-3"
          }`}
        >
          {children}
        </div>
        <SaveAnnouncer host={announcerHost} />

        {footer ? (
          <footer className="shrink-0 border-t border-line px-4 py-2.5">{footer}</footer>
        ) : null}
      </div>
    </div>
  );
}
