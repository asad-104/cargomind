import { PAIRS } from "../../tokens/pairs";
import { tokenContrast } from "../../tokens/parse";
import css from "../../tokens/tokens.css?raw";
import { COLOR_TOKENS, SPACE_STEPS, TEXT_SIZES } from "../../tokens/tokens";
import { useTheme } from "../../theme/theme";
import { Group, Section, State } from "../parts";
import styles from "./foundations.module.css";

/** Live token values; re-read on every render (the theme switch re-renders this section). */
function computed(names: readonly string[]): Record<string, string> {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(names.map((n) => [n, style.getPropertyValue(`--${n}`).trim()]));
}

export function Colors() {
  const { resolved } = useTheme();
  const values = computed(COLOR_TOKENS);
  const shown = COLOR_TOKENS.filter((n) => resolved === "dark" || n !== "n-15");
  return (
    <Section
      id="colors"
      title="Colour"
      lede="Roles, not raw colours. Neutrals are black (light) or white (dark) at fixed opacities; one calm blue accent for primary actions, selection and focus (with a darker accent ink for text); one light-blue brand for fills; translucent materials for chrome; pastel fills each with an accessible ink. Values below are read live from the CSS."
    >
      <div className={styles.swatches}>
        {shown.map((n) => (
          <div key={n} className={styles.swatch}>
            <span
              className={styles.chip}
              style={{ background: `var(--${n})` }}
              aria-hidden="true"
            />
            <span className={styles.name}>--{n}</span>
            <span className={styles.value}>{values[n] ?? ""}</span>
          </div>
        ))}
      </div>
      <Group title="Measured contrast (WCAG 2.1 AA), computed from tokens.css" wide>
        <table className={styles.contrast} style={{ gridColumn: "1 / -1" }}>
          <thead>
            <tr>
              <th>Foreground</th>
              <th>Background</th>
              <th>Use</th>
              <th>Sample</th>
              <th className={styles.n}>Light</th>
              <th className={styles.n}>Dark</th>
              <th className={styles.n}>Minimum</th>
            </tr>
          </thead>
          <tbody>
            {PAIRS.map((p) => {
              const light = tokenContrast(css, "light", p.fg, p.bg, p.base);
              const dark = tokenContrast(css, "dark", p.fg, p.bg, p.base);
              const ok = light >= p.min && dark >= p.min;
              return (
                <tr key={`${p.fg}${p.bg}`}>
                  <td>{p.fg}</td>
                  <td>{p.bg}</td>
                  <td>{p.use}</td>
                  <td>
                    <span
                      className={styles.sample}
                      style={{ color: `var(${p.fg})`, background: `var(${p.bg})` }}
                    >
                      Aa
                    </span>
                  </td>
                  <td className={styles.n}>{light.toFixed(2)}</td>
                  <td className={styles.n}>{dark.toFixed(2)}</td>
                  <td className={styles.n}>
                    {p.min} {ok ? "✓ pass" : "✗ fail"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Group>
    </Section>
  );
}

export function Type() {
  return (
    <Section
      id="type"
      title="Type"
      lede="The system font on Apple devices, self-hosted Inter elsewhere. Eight sizes in rem, two weights. Display sizes track tighter (−0.01em at 24–32px, −0.02em at 48px and above). Numbers in data use tabular figures."
    >
      <div>
        {[...TEXT_SIZES].reverse().map((n) => (
          <div key={n} className={styles.typeRow}>
            <span className={styles.typeMeta}>
              {n} / {n / 16}rem
            </span>
            <span
              className={styles.typeSample}
              style={{
                fontSize: `var(--text-${String(n)})`,
                lineHeight: `var(--leading-${String(n)})`,
                fontWeight: n >= 24 ? "var(--weight-semibold)" : "var(--weight-regular)",
                letterSpacing:
                  n >= 48 ? "var(--tracking-tight)" : n >= 24 ? "var(--tracking-snug)" : "normal",
              }}
            >
              Shipment 12,480.5 kg
            </span>
          </div>
        ))}
      </div>
      <Group title="Weights and figures">
        <State label="Regular 400">
          <span style={{ whiteSpace: "nowrap" }}>Gross weight 12,480.5 kg</span>
        </State>
        <State label="Semibold 600">
          <span style={{ fontWeight: "var(--weight-semibold)", whiteSpace: "nowrap" }}>
            Gross weight 12,480.5 kg
          </span>
        </State>
        <State label="Tabular figures (aligned)">
          <span className="num" style={{ display: "grid", justifyItems: "end" }}>
            <span>1,111.10</span>
            <span>88,000.95</span>
          </span>
        </State>
      </Group>
    </Section>
  );
}

export function Space() {
  return (
    <Section
      id="space"
      title="Space, radius, elevation"
      lede="A 4px grid for every gap and size; small radii for controls, about 20px for cards; three elevation levels of 2–3 faint layered shadows (in dark, surfaces lighten as they rise); hairline separators; translucent materials for chrome."
    >
      <div style={{ display: "grid", gap: "var(--space-2)" }}>
        {SPACE_STEPS.filter((s) => s > 0).map((s) => (
          <div key={s} className={styles.spaceRow}>
            <span>
              --space-{s} · {s * 4}px
            </span>
            <span className={styles.bar} style={{ width: `var(--space-${String(s)})` }} />
          </div>
        ))}
      </div>
      <Group title="Radii">
        {["xs", "sm", "md", "lg", "xl", "2xl", "pill"].map((r) => (
          <State key={r} label={`--radius-${r}`}>
            <span className={styles.radius} style={{ borderRadius: `var(--radius-${r})` }}>
              {r}
            </span>
          </State>
        ))}
      </Group>
      <Group title="Elevation">
        {[1, 2, 3].map((n) => (
          <State key={n} label={`--shadow-${String(n)}`}>
            <span className={styles.elevation} style={{ boxShadow: `var(--shadow-${String(n)})` }}>
              level {n}
            </span>
          </State>
        ))}
      </Group>
      <Group title="Hairline and materials">
        <State label="--hairline separator">
          <span className={styles.hairlineDemo}>
            <span>Above</span>
            <span>Below</span>
          </span>
        </State>
        <State label="--material (chrome)">
          <span className={styles.materialDemo}>
            <span className={styles.materialBehind} aria-hidden="true" />
            <span className={styles.materialPane}>Sidebar, top bar</span>
          </span>
        </State>
        <State label="--material-strong (menus)">
          <span className={styles.materialDemo}>
            <span className={styles.materialBehind} aria-hidden="true" />
            <span className={[styles.materialPane, styles.materialStrong].join(" ")}>
              Menu, palette, toast
            </span>
          </span>
        </State>
      </Group>
    </Section>
  );
}
