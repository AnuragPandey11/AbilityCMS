/**
 * The single fetch wrapper. Every request in the application goes through it.
 *
 * Two behaviours are load-bearing:
 *
 * 1. **Refresh once, then give up** (§3.2). A 401 triggers exactly one refresh
 *    attempt; concurrent 401s share it rather than each firing their own, which
 *    would rotate the refresh token out from under one another.
 * 2. **Every error becomes an `ApiError`.** Callers never see a bare Response,
 *    so the problem+json contract is honoured in one place instead of at every
 *    call site.
 * 3. **Every successful write is announced** (`setWriteHandler`), so what is on
 *    screen is re-read after a change wherever the change was made. It is here
 *    rather than at each button because half the application's writes are not
 *    `useMutation`s, and each that was refreshed only the list it belonged to:
 *    the rest of the screen, and the Plant picker, waited for a page reload.
 * 4. **Every write reports how it ended** (`setWriteFeedbackHandler`), so the
 *    person who pressed Save sees a tick or the reason it was refused
 *    (`state/saveFeedback`, `components/ui/SaveFeedback`). Nothing said either
 *    before: a save that worked and one that silently did nothing looked the
 *    same until the page was reloaded.
 */

import { ApiError, toProblem } from "./problem";
import { getTokens, setTokens, type TokenPair } from "./tokens";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "/api";

/** Called when the session is unrecoverable; AuthProvider routes to login. */
let onSessionLost: () => void = () => {};
export function setSessionLostHandler(fn: () => void): void {
  onSessionLost = fn;
}

/** Called after every write the server accepted; `api/afterWrite` refreshes. */
let onWrite: (path: string) => void = () => {};
export function setWriteHandler(fn: (path: string) => void): void {
  onWrite = fn;
}

/** How one write ended, for the save notice. */
export type WriteOutcome =
  | { kind: "saved" }
  | { kind: "failed"; message: string }
  /**
   * Nothing for the notice to say: cancelled, the session ended (the sign-in
   * screen takes over), or a refusal the screen itself expects and explains
   * (`RequestOptions.quietStatuses`).
   */
  | { kind: "quiet" };

export type WriteFeedback =
  | { id: number; phase: "start" }
  | { id: number; phase: "end"; outcome: WriteOutcome };

let onWriteFeedback: (event: WriteFeedback) => void = () => {};
/** Told when every write starts and how it ends; `state/saveFeedback` listens. */
export function setWriteFeedbackHandler(fn: (event: WriteFeedback) => void): void {
  onWriteFeedback = fn;
}

let nextWriteId = 0;

/** What a person is told when the request never got an answer. */
export const UNREACHABLE_MESSAGE =
  "Couldn't reach the server, so the change may not have been saved. Check the connection and try again.";

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/**
 * Whether a request changed something on the server.
 *
 * `/auth/*` is excluded: signing in, refreshing a token and switching Client
 * already clear the whole cache (`AuthProvider.resetEverything`), and the
 * token refresh happens *inside* other requests.
 */
function isWrite(path: string, options: RequestOptions): boolean {
  const method = (options.method ?? "GET").toUpperCase();
  if (method === "GET" || method === "HEAD" || options.read) return false;
  return !path.startsWith("/auth/");
}

export type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue | QueryValue[]>;

export function buildUrl(path: string, params?: QueryParams): string {
  const url = `${BASE}${path}`;
  if (!params) return url;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue;
    // Repeated keys, not comma-joined: `device_ids` and `tag_ids` are
    // `Query(...)` lists on the backend and only parse in repeated form.
    if (Array.isArray(value)) {
      for (const item of value) {
        if (item !== undefined && item !== null)
          search.append(key, String(item));
      }
    } else {
      search.append(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `${url}?${qs}` : url;
}

interface RequestOptions {
  method?: string;
  params?: QueryParams;
  body?: unknown;
  /** Set for the refresh call itself, which must not recurse. */
  skipRefresh?: boolean;
  signal?: AbortSignal;
  /**
   * A POST that only reads — a body too long for a query string. ⚠ Required on
   * one used as a query: announced as a write, it would refresh every query on
   * screen, itself included, which would POST again, for ever.
   */
  read?: boolean;
  /**
   * Refusals the calling screen expects as a step of its own flow and explains
   * itself, so the save notice must not call them a failure — removing a
   * Device that holds Readings is a 409 that asks for confirmation, not an
   * error. ⚠ Only for a status the screen really handles; anything else left
   * quiet is a refusal nobody is told about.
   */
  quietStatuses?: readonly number[];
}

let refreshInFlight: Promise<TokenPair | null> | null = null;

async function refreshTokens(): Promise<TokenPair | null> {
  const tokens = getTokens();
  if (!tokens?.refresh_token) return null;

  // The refresh token goes in the Authorization header — the backend reads it
  // there and checks the token *type*, so sending an access token fails cleanly.
  const response = await fetch(buildUrl("/auth/refresh"), {
    method: "POST",
    headers: { Authorization: `Bearer ${tokens.refresh_token}` },
  });
  if (!response.ok) return null;
  const next = (await response.json()) as TokenPair;
  setTokens(next);
  return next;
}

function sharedRefresh(): Promise<TokenPair | null> {
  if (refreshInFlight === null) {
    refreshInFlight = refreshTokens().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function send(path: string, options: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getTokens()?.access_token;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  return fetch(buildUrl(path, options.params), {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });
}

export async function request<T = unknown>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const write = isWrite(path, options);
  const writeId = write ? ++nextWriteId : null;
  const ended = (outcome: WriteOutcome): void => {
    if (writeId !== null) onWriteFeedback({ id: writeId, phase: "end", outcome });
  };
  if (writeId !== null) onWriteFeedback({ id: writeId, phase: "start" });

  let response: Response;
  try {
    response = await send(path, options);

    if (response.status === 401 && !options.skipRefresh) {
      const refreshed = await sharedRefresh();
      if (refreshed === null) {
        setTokens(null);
        onSessionLost();
      } else {
        response = await send(path, options);
      }
    }
  } catch (error) {
    // No answer at all — offline, DNS, a dropped connection — or cancelled.
    ended(isAbort(error) ? { kind: "quiet" } : { kind: "failed", message: UNREACHABLE_MESSAGE });
    throw error;
  }

  if (response.ok && write) onWrite(path);

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // A non-JSON error body (a proxy 502, say) still has to become an ApiError.
    }
    if (response.status === 401) {
      setTokens(null);
      onSessionLost();
    }
    const error = new ApiError(toProblem(response.status, body, path));
    ended(
      response.status === 401 || options.quietStatuses?.includes(response.status)
        ? { kind: "quiet" }
        : { kind: "failed", message: error.displayMessage },
    );
    throw error;
  }

  // Accepted: the change is made whatever the body turns out to hold.
  ended({ kind: "saved" });

  if (response.status === 204) return undefined as T;

  return (await response.json()) as T;
}

/** A CSV/binary download that still needs the bearer token attached. */
export async function requestBlob(
  path: string,
  params?: QueryParams,
): Promise<Blob> {
  return (await sendForFile(path, params)).blob();
}

/** A text document (a printable page) that still needs the bearer token. */
export async function requestText(
  path: string,
  params?: QueryParams,
): Promise<string> {
  return (await sendForFile(path, params)).text();
}

/**
 * A file made from a request body — a custom report's definition is too long
 * for a query string, so its download is a POST.
 */
export async function postForBlob(path: string, params: QueryParams, body: unknown): Promise<Blob> {
  return (await sendForFile(path, params, body)).blob();
}

/** The printable page for a POSTed definition. */
export async function postForText(path: string, params: QueryParams, body: unknown): Promise<string> {
  return (await sendForFile(path, params, body)).text();
}

async function sendForFile(path: string, params?: QueryParams, body?: unknown): Promise<Response> {
  const response = await send(path, { params, body, method: body === undefined ? "GET" : "POST" });
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      /* empty */
    }
    throw new ApiError(toProblem(response.status, body, path));
  }
  return response;
}

/**
 * A signed artifact URL is already a credential (BACKEND_SPEC — the route is
 * deliberately outside the bearer guard), so it is opened as-is. It is never
 * re-signed and never cached past its expiry (§6.7).
 */
export function artifactHref(signedPath: string): string {
  return signedPath.startsWith("http") ? signedPath : `${BASE}${signedPath}`;
}

export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
