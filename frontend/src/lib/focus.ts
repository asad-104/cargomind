/**
 * Focus an element as soon as it can take focus. Right after a panel opens it may still be
 * hidden for a frame (the inspector is shown after its row is selected), and focusing inside
 * a hidden element does nothing. Tries on each animation frame until the element has focus,
 * for at most `frames` frames. Returns a cancel function (for effect cleanup).
 */
export function focusWhenVisible(get: () => HTMLElement | null, frames = 30): () => void {
  let left = frames;
  let handle = 0;
  const attempt = () => {
    const el = get();
    el?.focus();
    if (el && document.activeElement !== el && left-- > 0) {
      handle = requestAnimationFrame(attempt);
    }
  };
  attempt();
  return () => {
    cancelAnimationFrame(handle);
  };
}
