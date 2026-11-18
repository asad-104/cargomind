import { useState } from "react";
import { Button } from "../../components/Button/Button";
import { Toggle } from "../../components/Toggle/Toggle";
import { Group, Section, galleryStyles } from "../parts";
import styles from "./motion.module.css";

const DURATIONS = ["instant", "fast", "base", "panel", "emphasized"] as const;
const EASINGS = [
  { name: "ease-standard", text: "cubic-bezier(0.2, 0, 0, 1) — state changes, fades" },
  { name: "ease-spring", text: "critically damped spring (linear()) — data, lists, counts, press" },
  {
    name: "ease-spring-soft",
    text: "soft spring, ~1% overshoot — panels, sheets, selection pill, indicators, routes",
  },
  { name: "ease-spring-bounce", text: "gentle bounce, ~4.6% overshoot — drawers and toasts only" },
] as const;

function bezier(x1: number, y1: number, x2: number, y2: number, x: number): number {
  let t = x;
  for (let i = 0; i < 8; i++) {
    const cx = 3 * x1 * t * (1 - t) ** 2 + 3 * x2 * t * t * (1 - t) + t ** 3 - x;
    const dx = 3 * x1 * (1 - t) ** 2 + 6 * (x2 - x1) * t * (1 - t) + 3 * (1 - x2) * t * t;
    if (Math.abs(dx) < 1e-6) break;
    t -= cx / dx;
  }
  return 3 * y1 * t * (1 - t) ** 2 + 3 * y2 * t * t * (1 - t) + t ** 3;
}

function points(name: string, value: string): number[] {
  if (name === "ease-standard")
    return Array.from({ length: 41 }, (_, i) => bezier(0.2, 0, 0, 1, i / 40));
  const inner = /linear\(([^)]*)\)/.exec(value)?.[1] ?? "0, 1";
  return inner.split(",").map((v) => Number.parseFloat(v));
}

function Curve({ name, text, playing }: { name: string; text: string; playing: boolean }) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`);
  const ys = points(name, value);
  const w = 200;
  const h = 120;
  const d = ys
    .map(
      (y, i) =>
        `${i === 0 ? "M" : "L"}${((i / (ys.length - 1)) * w).toFixed(1)},${(h - y * h * 0.8 - h * 0.1).toFixed(1)}`,
    )
    .join(" ");
  return (
    <div className={styles.curve}>
      <svg
        className={styles.plot}
        viewBox={`0 0 ${String(w)} ${String(h)}`}
        role="img"
        aria-label={`${name} curve`}
      >
        <line
          className={styles.axis}
          x1="0"
          y1={h * 0.1}
          x2={w}
          y2={h * 0.1}
          strokeDasharray="4 4"
        />
        <line className={styles.axis} x1="0" y1={h * 0.9} x2={w} y2={h * 0.9} />
        <path d={d} fill="none" stroke="currentColor" strokeWidth="2" />
      </svg>
      <div className={`${styles.track} ${playing ? styles.on : ""}`}>
        <span
          className={styles.dot}
          style={{
            transitionDuration: "var(--duration-emphasized)",
            transitionTimingFunction: `var(--${name})`,
          }}
        />
      </div>
      <strong>--{name}</strong>
      <span className={styles.caption}>{text}</span>
    </div>
  );
}

export function Motion() {
  const [playing, setPlaying] = useState(false);
  const [reduced, setReduced] = useState(
    () => document.documentElement.dataset.motion === "reduced",
  );
  const [listKey, setListKey] = useState(0);
  const toggleReduced = (next: boolean) => {
    if (next) document.documentElement.dataset.motion = "reduced";
    else delete document.documentElement.dataset.motion;
    setReduced(next);
  };
  return (
    <Section
      id="motion"
      title="Motion"
      lede="Springy, interruptible, continuous, restrained. State changes are CSS transitions, so pressing Play again mid-way reverses smoothly from the current position. Only transform and opacity animate. Reduced motion makes every change instant."
    >
      <div className={galleryStyles.row}>
        <Button
          onClick={() => {
            setPlaying((p) => !p);
          }}
        >
          {playing ? "Reverse" : "Play"}
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setListKey((k) => k + 1);
          }}
        >
          Replay list entrance
        </Button>
        <Toggle label="Reduced motion" checked={reduced} onChange={toggleReduced} />
      </div>
      <Group title="Durations" wide>
        <div className={styles.rows} style={{ gridColumn: "1 / -1" }}>
          {DURATIONS.map((d) => (
            <div key={d} className={styles.row}>
              <span>--duration-{d}</span>
              <div className={`${styles.track} ${playing ? styles.on : ""}`}>
                <span
                  className={styles.dot}
                  style={{
                    transitionDuration: `var(--duration-${d})`,
                    transitionTimingFunction: "var(--ease-standard)",
                  }}
                />
              </div>
              <span>
                {d === "emphasized"
                  ? "large transitions only"
                  : d === "panel"
                    ? "drawers, panels, dialogs"
                    : d === "base"
                      ? "most state changes"
                      : d === "fast"
                        ? "hover, press, focus"
                        : "no motion"}
              </span>
            </div>
          ))}
        </div>
      </Group>
      <Group title="Easing curves" wide>
        <div className={styles.curves} style={{ gridColumn: "1 / -1" }}>
          {EASINGS.map((e) => (
            <Curve key={e.name} name={e.name} text={e.text} playing={playing} />
          ))}
        </div>
      </Group>
      <Group title="List entrance: 30ms stagger, at most 8 items, first load only">
        <ul key={listKey} className={styles.list}>
          {Array.from({ length: 8 }, (_, i) => (
            <li key={i} className={styles.item} style={{ ["--i" as string]: i }}>
              Row {i + 1}
            </li>
          ))}
        </ul>
      </Group>
    </Section>
  );
}
