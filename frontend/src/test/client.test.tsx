import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, RATE_LIMIT_RETRIES, api, queryRetry, retryAfterMs } from "../api/client";

function reply(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

const limited = () =>
  reply(
    429,
    { error: { code: "rate_limited", message: "Too many requests" } },
    { "Retry-After": "2" },
  );

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("HTTP 429 handling", () => {
  it("retries a read after the Retry-After delay and then succeeds quietly", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(limited())
      .mockResolvedValueOnce(reply(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    const result = api<{ ok: boolean }>("/shipments");
    await vi.advanceTimersByTimeAsync(1999);
    expect(fetchMock).toHaveBeenCalledTimes(1); // still waiting out Retry-After: 2
    await vi.advanceTimersByTimeAsync(1);
    await expect(result).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("gives up after three retries with the normal error", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(limited()));
    vi.stubGlobal("fetch", fetchMock);
    const result = api("/shipments").catch((e: unknown) => e);
    await vi.advanceTimersByTimeAsync(60_000);
    const error = await result;
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(429);
    expect((error as ApiError).code).toBe("rate_limited");
    expect(fetchMock).toHaveBeenCalledTimes(1 + RATE_LIMIT_RETRIES);
  });

  it("never retries a write", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(limited()));
    vi.stubGlobal("fetch", fetchMock);
    for (const method of ["POST", "PATCH", "DELETE"]) {
      await expect(api("/shipments", { method, body: "{}" })).rejects.toMatchObject({
        status: 429,
      });
    }
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("does not retry other errors inside the client", async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply(503, { error: { code: "unavailable" } }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(api("/shipments")).rejects.toMatchObject({ status: 503 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("reads Retry-After as seconds or a date, capped at a minute", () => {
    expect(retryAfterMs("3")).toBe(3000);
    expect(retryAfterMs("0")).toBe(0);
    expect(retryAfterMs("600")).toBe(60_000);
    expect(retryAfterMs(null)).toBe(1000);
    expect(retryAfterMs("soon")).toBe(1000);
    const now = Date.parse("2026-11-19T12:00:00Z");
    expect(retryAfterMs("Thu, 19 Nov 2026 12:00:05 GMT", now)).toBe(5000);
  });

  it("stops React Query from repeating a read the client already retried", () => {
    expect(queryRetry(0, new ApiError(429, "rate_limited", "x"))).toBe(false);
    expect(queryRetry(0, new ApiError(503, "unavailable", "x"))).toBe(true);
    expect(queryRetry(1, new ApiError(503, "unavailable", "x"))).toBe(false);
  });
});
