import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { prefersReducedMotion } from "./motion";

/**
 * Scroll reveal, once only: content below the fold fades and rises 16px the first time it
 * enters the viewport, then stays put. Content already visible on load, reduced motion and
 * browsers without IntersectionObserver show it immediately. CSS scroll-driven animations
 * are not used because they replay in reverse when scrolling back (not once only).
 */
export function Reveal({
  children,
  className,
  as: Tag = "div",
}: {
  children: ReactNode;
  className?: string | undefined;
  as?: "div" | "section";
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || prefersReducedMotion() || typeof IntersectionObserver === "undefined") return;
    if (el.getBoundingClientRect().top < window.innerHeight) return; // visible on load
    el.dataset.reveal = "hidden";
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          el.dataset.reveal = "shown";
          observer.disconnect();
        }
      },
      { rootMargin: "0% 0% -8% 0%" },
    );
    observer.observe(el);
    return () => {
      observer.disconnect();
    };
  }, []);
  return (
    <Tag ref={ref} className={className}>
      {children}
    </Tag>
  );
}
