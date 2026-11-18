import { startTransition, useEffect, useId, useState, ViewTransition } from "react";
import { AppShell } from "../../components/AppShell/AppShell";
import { Button } from "../../components/Button/Button";
import { Dialog } from "../../components/Dialog/Dialog";
import { Drawer } from "../../components/Drawer/Drawer";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Sheet } from "../../components/Sheet/Sheet";
import { Tabs } from "../../components/Tabs/Tabs";
import { useToast } from "../../components/Toast/Toast";
import { Toggle } from "../../components/Toggle/Toggle";
import {
  DEFAULT_MOTION,
  ms,
  overshoot,
  settleTime,
  springPoints,
  tokensText,
} from "../../tokens/spring";
import type { DurationName, MotionValues, Spring, SpringName } from "../../tokens/spring";
import { DemoLabel, Group, Section } from "../parts";
import { loadMotion, saveMotion } from "../tunerStore";
import styles from "./tuner.module.css";

const SPRING_LABELS: Record<SpringName, string> = {
  "ease-spring": "Data spring — lists, counts, press (critically damped)",
  "ease-spring-soft": "Panel spring — panels, sheets, selection pill, indicators, routes",
  "ease-spring-bounce": "Bounce spring — drawer, toast, toggle knob only",
};
const DURATION_LABELS: Record<DurationName, string> = {
  "duration-fast": "Micro-interactions (--duration-fast)",
  "duration-base": "Base (--duration-base)",
  "duration-panel": "Panels and sheets (--duration-panel)",
  "duration-route": "Route change (--duration-route)",
};
const DURATION_RANGE: Record<DurationName, [number, number]> = {
  "duration-fast": [60, 240],
  "duration-base": [100, 360],
  "duration-panel": [160, 520],
  "duration-route": [120, 520],
};

function Slider({
  label,
  value,
  min,
  max,
  step,
  format,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  format: (v: number) => string;
  onChange: (v: number) => void;
}) {
  const id = useId();
  return (
    <div className={styles.slider}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => {
          onChange(Number(e.target.value));
        }}
      />
      <output htmlFor={id} className={styles.value}>
        {format(value)}
      </output>
    </div>
  );
}

function Plot({ spring }: { spring: Spring }) {
  const ys = springPoints(spring, 81);
  const w = 240;
  const h = 96;
  const y = (v: number) => h - v * h * 0.75 - h * 0.12;
  const d = ys
    .map((v, i) => `${i ? "L" : "M"}${((i / (ys.length - 1)) * w).toFixed(1)},${y(v).toFixed(1)}`)
    .join(" ");
  return (
    <svg
      className={styles.plot}
      viewBox={`0 0 ${String(w)} ${String(h)}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <line
        className={styles.axis}
        x1="0"
        x2={w}
        y1={y(1)}
        y2={y(1)}
        strokeDasharray="4 4"
        vectorEffect="non-scaling-stroke"
      />
      <line
        className={styles.axis}
        x1="0"
        x2={w}
        y1={y(0)}
        y2={y(0)}
        vectorEffect="non-scaling-stroke"
      />
      <path
        d={d}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

const NAV_TARGETS = ["/", "/shipments", "/documents", "/exceptions", "/review"];
const ROUTES = ["Shipments", "Documents", "Exceptions"] as const;

/**
 * Dev-only Motion tuner: live spring and duration controls applied to the real components
 * below. Values apply to the whole app in this browser (remembered locally) until reset;
 * "Copy as tokens" gives the tokens.css lines with their parameters.
 */
export function MotionTuner() {
  const toast = useToast();
  const [values, setValues] = useState<MotionValues>(() => loadMotion() ?? DEFAULT_MOTION);
  const [reduced, setReduced] = useState(
    () => document.documentElement.dataset.motion === "reduced",
  );
  const [navIndex, setNavIndex] = useState(1);
  const [tab, setTab] = useState("documents");
  const [segment, setSegment] = useState("all");
  const [toggle, setToggle] = useState(false);
  const [overlay, setOverlay] = useState<"dialog" | "drawer" | "sheet" | null>(null);
  const [route, setRoute] = useState(0);
  const [listKey, setListKey] = useState(0);

  useEffect(() => {
    const tuned = JSON.stringify(values) !== JSON.stringify(DEFAULT_MOTION);
    saveMotion(tuned ? values : null);
  }, [values]);

  const setSpring = (name: SpringName, part: keyof Spring, v: number) => {
    setValues((all) => ({
      ...all,
      springs: { ...all.springs, [name]: { ...all.springs[name], [part]: v } },
    }));
  };
  const setDuration = (name: DurationName, v: number) => {
    setValues((all) => ({ ...all, durations: { ...all.durations, [name]: v } }));
  };
  const toggleReduced = (next: boolean) => {
    if (next) document.documentElement.dataset.motion = "reduced";
    else delete document.documentElement.dataset.motion;
    setReduced(next);
  };
  const text = tokensText(values);

  return (
    <Section
      id="tuner"
      title="Motion tuner"
      lede="Live controls for the spring curves and durations, applied to the real components below and to the whole app in this browser until reset. Reduced motion always wins. Copy the result as tokens.css lines."
    >
      <div className={styles.layout}>
        <div className={styles.controls}>
          {(Object.keys(values.springs) as SpringName[]).map((name) => {
            const s = values.springs[name];
            return (
              <Group key={name} title={SPRING_LABELS[name]} wide>
                <div className={styles.spring}>
                  <Plot spring={s} />
                  <Slider
                    label="Damping (1 = no overshoot)"
                    value={s.damping}
                    min={0.5}
                    max={1}
                    step={0.01}
                    format={(v) => v.toFixed(2)}
                    onChange={(v) => {
                      setSpring(name, "damping", v);
                    }}
                  />
                  <Slider
                    label="Response (higher = faster start)"
                    value={s.response}
                    min={4}
                    max={16}
                    step={0.5}
                    format={(v) => v.toFixed(1)}
                    onChange={(v) => {
                      setSpring(name, "response", v);
                    }}
                  />
                  <p className={styles.readout}>
                    Overshoot {(overshoot(s) * 100).toFixed(1)}% · settles within 1% at{" "}
                    {Math.round(settleTime(s) * 100)}% of the duration
                  </p>
                </div>
              </Group>
            );
          })}
          <Group title="Durations" wide>
            <div className={styles.spring}>
              {(Object.keys(values.durations) as DurationName[]).map((name) => (
                <Slider
                  key={name}
                  label={DURATION_LABELS[name]}
                  value={values.durations[name]}
                  min={DURATION_RANGE[name][0]}
                  max={DURATION_RANGE[name][1]}
                  step={10}
                  format={ms}
                  onChange={(v) => {
                    setDuration(name, v);
                  }}
                />
              ))}
            </div>
          </Group>
          <div className={styles.actions}>
            <Toggle label="Reduced-motion preview" checked={reduced} onChange={toggleReduced} />
            <Button
              variant="secondary"
              onClick={() => {
                setValues(DEFAULT_MOTION);
              }}
            >
              Reset to defaults
            </Button>
          </div>
          <Group title="Copy as tokens" wide>
            <div className={styles.copy}>
              <textarea
                className={styles.output}
                readOnly
                value={text}
                aria-label="Current motion values as tokens.css lines"
                rows={8}
              />
              <Button
                onClick={() => {
                  void navigator.clipboard.writeText(text).then(
                    () => {
                      toast.show({ tone: "success", title: "Motion tokens copied" });
                    },
                    () => {
                      toast.show({
                        tone: "error",
                        title: "Could not copy",
                        text: "Select the text and copy it instead.",
                      });
                    },
                  );
                }}
              >
                Copy
              </Button>
            </div>
          </Group>
        </div>

        <div className={styles.previews}>
          <Group title="Sidebar selection pill (real app shell)" wide>
            <div className={styles.shell}>
              <AppShell
                framed
                title="Shipments"
                preview={{
                  path: NAV_TARGETS[navIndex] ?? "/",
                  onNavigate: (to) => {
                    setNavIndex(Math.max(NAV_TARGETS.indexOf(to), 0));
                  },
                }}
              >
                <div className={styles.shellBody}>
                  <DemoLabel>Preview — no data</DemoLabel>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      setNavIndex((i) => (i + 1) % NAV_TARGETS.length);
                    }}
                  >
                    Move selection
                  </Button>
                </div>
              </AppShell>
            </div>
          </Group>
          <Group title="Indicators" wide>
            <div className={styles.stack}>
              <Tabs
                label="Preview tabs"
                value={tab}
                onChange={setTab}
                items={[
                  {
                    id: "documents",
                    label: "Documents",
                    content: <span className={styles.readout}>Documents panel</span>,
                  },
                  {
                    id: "reconciliation",
                    label: "Reconciliation",
                    content: <span className={styles.readout}>Reconciliation panel</span>,
                  },
                  {
                    id: "exceptions",
                    label: "Exceptions",
                    content: <span className={styles.readout}>Exceptions panel</span>,
                  },
                  {
                    id: "audit",
                    label: "Audit",
                    content: <span className={styles.readout}>Audit panel</span>,
                  },
                ]}
              />
              <SegmentedControl
                label="Preview filter"
                value={segment}
                onChange={setSegment}
                items={[
                  { id: "all", label: "All" },
                  { id: "open", label: "Open" },
                  { id: "review", label: "Needs review" },
                  { id: "approved", label: "Approved" },
                ]}
              />
              <Toggle label="Toggle knob" checked={toggle} onChange={setToggle} />
            </div>
          </Group>
          <Group title="Sheet, dialog, drawer, toast" wide>
            <div className={styles.row}>
              <Button
                variant="secondary"
                onClick={() => {
                  setOverlay("sheet");
                }}
              >
                Sheet
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  setOverlay("dialog");
                }}
              >
                Dialog
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  setOverlay("drawer");
                }}
              >
                Drawer
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  toast.show({ tone: "info", title: "Toast preview", text: "No action taken." });
                }}
              >
                Toast
              </Button>
            </div>
          </Group>
          <Group title="Route change" wide>
            <div className={styles.stack}>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  startTransition(() => {
                    setRoute((r) => (r + 1) % ROUTES.length);
                  });
                }}
              >
                Next route
              </Button>
              <div className={styles.routeFrame}>
                <ViewTransition default="route">
                  <div key={route} className={styles.routePage}>
                    <strong>{ROUTES[route]}</strong>
                    <span className={styles.readout}>Preview page {route + 1} of 3</span>
                  </div>
                </ViewTransition>
              </div>
            </div>
          </Group>
          <Group title="List entrance (first load only)" wide>
            <div className={styles.stack}>
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setListKey((k) => k + 1);
                }}
              >
                Replay
              </Button>
              <ul key={listKey} className={styles.list}>
                {Array.from({ length: 8 }, (_, i) => (
                  <li key={i} className={styles.item} style={{ ["--i" as string]: i }}>
                    Row {i + 1}
                  </li>
                ))}
              </ul>
            </div>
          </Group>
        </div>
      </div>

      <Sheet
        open={overlay === "sheet"}
        onClose={() => {
          setOverlay(null);
        }}
        title="Sheet preview"
        description="Drops from under the toolbar on the panel spring."
        footer={
          <Button
            onClick={() => {
              setOverlay(null);
            }}
          >
            Done
          </Button>
        }
      />
      <Dialog
        open={overlay === "dialog"}
        onClose={() => {
          setOverlay(null);
        }}
        title="Dialog preview"
        description="Scales in on the panel spring."
      />
      <Drawer
        open={overlay === "drawer"}
        onClose={() => {
          setOverlay(null);
        }}
        title="Drawer preview"
        description="Slides in on the bounce spring and mirrors out."
      />
    </Section>
  );
}
