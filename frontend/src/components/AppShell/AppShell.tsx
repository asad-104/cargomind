import { Boxes, Moon, PanelLeft, PanelRight, Search, Sun } from "lucide-react";
import { useId, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { NavLink } from "react-router";
import { navSections } from "../../app/nav";
import { withViewTransition } from "../../motion/motion";
import { useTheme } from "../../theme/theme";
import { Breadcrumb } from "../Breadcrumb/Breadcrumb";
import type { Crumb } from "../Breadcrumb/Breadcrumb";
import { CommandPalette } from "../CommandPalette/CommandPalette";
import { IconButton } from "../IconButton/IconButton";
import { Kbd } from "../Kbd/Kbd";
import { Tooltip } from "../Tooltip/Tooltip";
import styles from "./AppShell.module.css";

type Props = {
  crumbs: Crumb[];
  children: ReactNode;
  panelTitle?: string;
  panel?: ReactNode;
  footer?: ReactNode;
  /** Gallery only: fixed-height frame instead of the full viewport. */
  framed?: boolean;
  initialCollapsed?: boolean;
};

export function AppShell({
  crumbs,
  children,
  panelTitle = "Evidence and exceptions",
  panel,
  footer,
  framed = false,
  initialCollapsed = false,
}: Props) {
  const { resolved, setMode } = useTheme();
  const [collapsed, setCollapsed] = useState(initialCollapsed);
  const [panelOpen, setPanelOpen] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);
  // View-transition names must be unique on the page (the gallery shows two shells).
  const vt = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const vtNames = {
    "--vt-sidebar": `shell-sidebar-${vt}`,
    "--vt-main": `shell-main-${vt}`,
    "--vt-panel": `shell-panel-${vt}`,
  } as CSSProperties;
  const sections = navSections();
  const targets = sections.flatMap((s) =>
    s.items.map((i) => ({
      label: i.label,
      to: i.to,
      group: s.title,
      icon: i.icon,
      ...(i.keys ? { keys: i.keys } : {}),
    })),
  );
  const classes = [
    styles.container,
    collapsed ? styles.sidebarCollapsed : "",
    panelOpen ? "" : styles.panelClosed,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={[styles.page, framed ? styles.framed : ""].filter(Boolean).join(" ")}>
      <div className={classes} style={vtNames}>
        <aside
          className={[styles.sidebar, collapsed ? styles.collapsed : ""].filter(Boolean).join(" ")}
          aria-label="Sidebar"
        >
          <div className={styles.brand}>
            <span className={styles.mark} aria-hidden="true">
              <Boxes />
            </span>
            <span className={styles.label}>CargoMind</span>
          </div>
          <nav className={styles.nav} aria-label="Main">
            {sections.map((s) => (
              <div key={s.title} className={styles.section}>
                <div className={styles.sectionTitle}>
                  <span>{s.title}</span>
                </div>
                {s.items.map((item) => {
                  const link = (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      className={styles.link ?? ""}

                      aria-label={collapsed ? item.label : undefined}
                    >
                      <span aria-hidden="true" style={{ display: "contents" }}>
                        {item.icon}
                      </span>
                      <span className={styles.label}>{item.label}</span>
                    </NavLink>
                  );
                  return collapsed ? (
                    <Tooltip key={item.to} content={item.label}>
                      {link}
                    </Tooltip>
                  ) : (
                    link
                  );
                })}
              </div>
            ))}
          </nav>
          <div className={styles.sidebarFoot}>
            <span className={styles.label}>Local workspace</span>
          </div>
        </aside>

        <div className={styles.main}>
          <header className={styles.topbar}>
            <IconButton
              label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              icon={<PanelLeft />}
              aria-pressed={collapsed}
              onClick={() => {
                withViewTransition(() => {
                  setCollapsed((c) => !c);
                });
              }}
            />
            <div className={styles.crumbs}>
              <Breadcrumb items={crumbs} />
            </div>
            <button
              type="button"
              className={styles.searchPill}
              aria-label="Search and go to (Command K)"
              onClick={() => {
                setPaletteOpen(true);
              }}
            >
              <Search aria-hidden="true" />
              <span className={styles.searchLabel}>Search</span>
              <Kbd keys={["⌘", "K"]} />
            </button>
            <IconButton
              label={resolved === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              icon={resolved === "dark" ? <Sun /> : <Moon />}
              onClick={() => {
                setMode(resolved === "dark" ? "light" : "dark");
              }}
            />
            <IconButton
              label={panelOpen ? "Hide evidence panel" : "Show evidence panel"}
              icon={<PanelRight />}
              aria-pressed={panelOpen}
              onClick={() => {
                withViewTransition(() => {
                  setPanelOpen((o) => !o);
                });
              }}
            />
          </header>
          <main className={styles.content}>{children}</main>
          <footer className={styles.footer}>
            {footer ?? (
              <>
                <span>CargoMind · local workspace</span>
                <span className="num">v0.1.0</span>
              </>
            )}
          </footer>
        </div>

        <aside className={styles.panel} aria-label={panelTitle} inert={!panelOpen}>
          <div className={styles.panelHead}>{panelTitle}</div>
          <div className={styles.panelBody}>{panel}</div>
        </aside>
      </div>
      {framed ? null : (
        <CommandPalette targets={targets} open={paletteOpen} onOpenChange={setPaletteOpen} />
      )}
    </div>
  );
}
