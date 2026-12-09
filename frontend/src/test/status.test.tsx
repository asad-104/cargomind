/**
 * Status is never colour alone (AC-55): every status value renders a text label next to its
 * dot or icon, in both forms.
 */
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { STATUS_META, StatusBadge } from "../components/StatusBadge/StatusBadge";
import type { Status } from "../tokens/tokens";

const STATUSES = Object.keys(STATUS_META) as Status[];

describe("StatusBadge", () => {
  it("covers every status value", () => {
    expect(STATUSES.length).toBeGreaterThanOrEqual(8);
  });

  for (const status of STATUSES) {
    for (const dot of [false, true]) {
      it(`${status} (${dot ? "dot" : "icon"}) shows text, not only colour`, () => {
        const { container } = render(<StatusBadge status={status} dot={dot} />);
        const badge = container.firstElementChild as HTMLElement;
        expect(badge.textContent.trim()).toBe(STATUS_META[status].label);
        const marker = badge.querySelector('[aria-hidden="true"]');
        expect(marker).not.toBeNull(); // the dot or icon is decorative; the text carries it
      });
    }
  }

  it("a custom label replaces the default text, never removes it", () => {
    const { container } = render(<StatusBadge status="failed" label="Page 2 failed" />);
    expect(container.textContent).toBe("Page 2 failed");
  });
});
