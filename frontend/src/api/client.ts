/** Thin fetch wrapper for `/api/v1`. Errors keep the API's code, message and request ID. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const BASE = "/api/v1";

/** A rate-limited read is retried this many times, quietly, before the error state shows. */
export const RATE_LIMIT_RETRIES = 3;
/** Never wait longer than the API's own limit window for one retry. */
const MAX_WAIT_MS = 60_000;

/** Wait from a `Retry-After` header (delta-seconds or an HTTP date); 1 s if absent. */
export function retryAfterMs(header: string | null, now = Date.now()): number {
  if (header) {
    const seconds = Number(header);
    if (header.trim() !== "" && Number.isFinite(seconds) && seconds >= 0) {
      return Math.min(seconds * 1000, MAX_WAIT_MS);
    }
    const date = Date.parse(header);
    if (Number.isFinite(date)) return Math.min(Math.max(date - now, 0), MAX_WAIT_MS);
  }
  return 1000;
}

const wait = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  // Only reads are retried on HTTP 429; a write is never repeated automatically.
  const isRead = (init?.method ?? "GET").toUpperCase() === "GET";
  let response: Response;
  for (let attempt = 0; ; attempt++) {
    try {
      const headers = new Headers(init?.headers);
      headers.set("Accept", "application/json");
      if (init?.body && !(init.body instanceof FormData)) {
        headers.set("Content-Type", "application/json");
      }
      response = await fetch(`${BASE}${path}`, { ...init, headers });
    } catch {
      throw new ApiError(0, "network_error", "The CargoMind API could not be reached.");
    }
    if (response.status !== 429 || !isRead || attempt >= RATE_LIMIT_RETRIES) break;
    await wait(retryAfterMs(response.headers.get("Retry-After")));
  }
  if (!response.ok) throw await toError(response);
  return (await response.json()) as T;
}

/** The API's error shape (code, message, request ID), or the HTTP status if not JSON. */
async function toError(response: Response): Promise<ApiError> {
  let code = `http_${String(response.status)}`;
  let message = response.statusText || "Request failed";
  let requestId: string | undefined;
  try {
    const body = (await response.json()) as {
      error?: { code?: string; message?: string; request_id?: string };
    };
    if (body.error?.code) code = body.error.code;
    if (body.error?.message) message = body.error.message;
    requestId = body.error?.request_id;
  } catch {
    // Not JSON (e.g. the dev proxy's own error page): keep the HTTP status.
  }
  return new ApiError(response.status, code, message, requestId);
}

/** A file from the API (e.g. an export): its bytes and the server's filename. */
export async function download(path: string): Promise<{ blob: Blob; filename: string }> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`);
  } catch {
    throw new ApiError(0, "network_error", "The CargoMind API could not be reached.");
  }
  if (!response.ok) throw await toError(response);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "export";
  return { blob: await response.blob(), filename };
}

/**
 * React Query's retry rule for reads: one more try for a failed read, except HTTP 429,
 * because `api` has already waited out Retry-After RATE_LIMIT_RETRIES times.
 */
export function queryRetry(failures: number, error: unknown): boolean {
  return failures < 1 && !(error instanceof ApiError && error.status === 429);
}

/** "HTTP 503 · service_unavailable" — shown with every error state. */
export function errorCode(error: unknown): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  return error.status === 0 ? error.code : `HTTP ${String(error.status)} · ${error.code}`;
}

/** Multipart upload of one file (the browser sets the boundary); same error shape as `api`. */
export async function uploadFile<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file, file.name);
  return api<T>(path, { method: "POST", body, headers: { Accept: "application/json" } });
}
