import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { humanize, pauseReason, plural, relativeTime } from "../app/home/format";
import { Count } from "../motion/Count";

describe("Home formatting", () => {
  it("labels real API codes without inventing meaning", () => {
    expect(humanize("job_paused")).toBe("Job paused");
    expect(pauseReason("model_unconfigured")).toBe("Model not configured");
    expect(pauseReason("some_new_reason")).toBe("Some new reason");
    expect(pauseReason(null)).toBe("No reason recorded");
    expect(plural(1, "field")).toBe("field");
    expect(plural(2, "mismatch", "mismatches")).toBe("mismatches");
  });

  it("formats relative times", () => {
    const now = Date.parse("2026-11-18T12:00:00Z");
    expect(relativeTime("2026-11-18T11:59:30Z", now)).toBe("Just now");
    expect(relativeTime("2026-11-18T11:55:00Z", now)).toBe("5 minutes ago");
    expect(relativeTime("2026-11-17T12:00:00Z", now)).toBe("yesterday");
  });
});

describe("Count", () => {
  it("does not animate on first render, only when the real value changes", () => {
    const { rerender, container } = render(<Count value={3} />);
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(container.querySelector("[class*='tick']")).toBeNull();
    rerender(<Count value={3} />);
    expect(container.querySelector("[class*='tick']")).toBeNull();
    rerender(<Count value={4} />);
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(container.querySelector("[class*='tick']")).not.toBeNull();
  });
});
