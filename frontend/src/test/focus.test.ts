import { afterEach, describe, expect, it, vi } from "vitest";
import { focusWhenVisible } from "../lib/focus";

describe("focusWhenVisible", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("keeps trying on each frame until the element can take focus", () => {
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
    vi.stubGlobal("cancelAnimationFrame", () => undefined);
    const input = document.createElement("input");
    let shown = false;
    focusWhenVisible(() => (shown ? input : null));
    // Not there yet (a hidden panel): nothing to focus, and no retry without an element.
    expect(document.activeElement).not.toBe(input);
    shown = true;
    document.body.append(input);
    input.disabled = true; // cannot take focus yet
    focusWhenVisible(() => input);
    expect(frames.length).toBe(1);
    input.disabled = false; // the panel is shown
    frames.shift()?.(0);
    expect(document.activeElement).toBe(input);
  });

  it("gives up after the given number of frames", () => {
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => frames.push(cb));
    const input = document.createElement("input");
    input.disabled = true;
    document.body.append(input);
    focusWhenVisible(() => input, 3);
    let runs = 0;
    while (frames.length) {
      frames.shift()?.(0);
      runs++;
    }
    expect(runs).toBe(3);
  });
});
