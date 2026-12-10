import { expect, type APIRequestContext } from "@playwright/test";

/** The test-only reset helper started by playwright.config.ts (loopback only). */
const RESET_URL = "http://127.0.0.1:8797/reset";

/**
 * Put both test backends back to the state they had right after seeding (seeded backend)
 * or migration (empty backend). Called before every test that uses a backend, so each test
 * sees only the seed plus its own writes, whatever ran before it.
 */
export async function resetBackends(request: APIRequestContext): Promise<void> {
  const response = await request.post(RESET_URL);
  expect(response.status(), "backend reset helper").toBe(204);
}
