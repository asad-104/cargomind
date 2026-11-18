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

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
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
  if (!response.ok) {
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
    throw new ApiError(response.status, code, message, requestId);
  }
  return (await response.json()) as T;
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
