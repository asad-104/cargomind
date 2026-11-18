import { Toggle } from "../components/Toggle/Toggle";
import { useTheme } from "../theme/theme";
import styles from "./Gallery.module.css";
import { Cards } from "./sections/Cards";
import { Buttons, Inputs, StatusSection } from "./sections/Controls";
import { Feedback } from "./sections/Feedback";
import { Colors, Space, Type } from "./sections/Foundations";
import { Motion } from "./sections/Motion";
import { MotionTuner } from "./sections/MotionTuner";
import { Navigation } from "./sections/Navigation";
import { Overlays } from "./sections/Overlays";
import { QueueSection } from "./sections/QueueSection";
import { InspectionSection, ShellSection } from "./sections/Shell";
import { TableSection } from "./sections/TableSection";

export const SECTIONS = [
  ["colors", "Colour"],
  ["type", "Type"],
  ["space", "Space, radius, elevation"],
  ["motion", "Motion"],
  ["tuner", "Motion tuner"],
  ["buttons", "Buttons"],
  ["inputs", "Inputs"],
  ["status", "Status and value kinds"],
  ["cards", "Cards and surfaces"],
  ["navigation", "Navigation"],
  ["table", "Table"],
  ["queue", "Live queue states"],
  ["overlays", "Overlays"],
  ["feedback", "Loading, empty, error"],
  ["shell", "App shell"],
  ["inspection", "Document inspection"],
] as const;

/** Dev-only design system gallery (/design). Not part of production builds. */
export default function Gallery() {
  const { resolved, setMode } = useTheme();
  return (
    <div className={styles.page}>
      <nav className={styles.index} aria-label="Gallery sections">
        <span className={styles.indexTitle}>CargoMind design system</span>
        {SECTIONS.map(([id, label]) => (
          <a key={id} className={styles.indexLink} href={`#${id}`}>
            {label}
          </a>
        ))}
      </nav>
      <div className={styles.main}>
        <div className={styles.toolbar}>
          <span className={styles.toolbarTitle}>
            Development build only · demo data is labelled
          </span>
          <Toggle
            label="Dark theme"
            checked={resolved === "dark"}
            onChange={(dark) => {
              setMode(dark ? "dark" : "light");
            }}
          />
        </div>
        <Colors />
        <Type />
        <Space />
        <Motion />
        <MotionTuner />
        <Buttons />
        <Inputs />
        <StatusSection />
        <Cards />
        <Navigation />
        <TableSection />
        <QueueSection />
        <Overlays />
        <Feedback />
        <ShellSection />
        <InspectionSection />
      </div>
    </div>
  );
}
