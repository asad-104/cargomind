import { Moon, PanelLeft, Search, Sun, X } from "lucide-react";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent, PointerEvent, ReactNode } from "react";
import { NavLink, useLocation } from "react-router";
import { navSections } from "../../app/nav";
import { withViewTransition } from "../../motion/motion";
import { useTheme } from "../../theme/theme";
import { CommandPalette } from "../CommandPalette/CommandPalette";
import { IconButton } from "../IconButton/IconButton";
import { Kbd } from "../Kbd/Kbd";
import { LogoMark } from "../Logo/Logo";
import { ShellContext } from "./shellContext";
import type { InspectorRequest, ShellApi } from "./shellContext";
import styles from "./AppShell.module.css";

export const INSPECTOR_WIDTH_KEY = "cargomind.inspector.width";
const REM = 16;
const INSPECTOR = { min: 17.5 * REM, max: 32.5 * REM, initial: 20 * REM, step: REM };

function readWidth(): number {
  try {
    const n = Number(window.localStorage.getItem(INSPECTOR_WIDTH_KEY));
    if (Number.isFinite(n) && n >= INSPECTOR.min && n <= INSPECTOR.max) return n;
  } catch {
    // storage blocked: use the default
  }
  return INSPECTOR.initial;
}

function storeWidth(n: number): void {
  try {
    window.localStorage.setItem(INSPECTOR_WIDTH_KEY, String(Math.round(n)));
  } catch {
    // not remembered when storage is blocked
  }
}

type Props = {
  children: ReactNode;
  /** Shown at the start of the toolbar's end group on every screen (the recorded label). */
  toolbarBadge?: ReactNode;
  /** The sidebar's last line (default "Local workspace"). */
  footer?: ReactNode;
  /** Toolbar title (also set by pages through the shell context). */
  title?: string;
  /** Gallery only: a fixed-height frame instead of the full window. */
  framed?: boolean;
  initialSidebarHidden?: boolean;
  /** Gallery only: inspector driven by props instead of a page's <Inspector>. */
  inspector?: { open: boolean; title: string; body: ReactNode; onClose: () => void };
  /** Gallery only (Motion tuner): the selected item comes from here, and clicks report the
   * target instead of navigating, so the real selection pill can be tuned in place. */
  preview?: { path: string; onNavigate: (to: string) => void };
  /** Live counts after sidebar items, by route (e.g. the review queue); 0 shows nothing. */
  counts?: Record<string, number | undefined>;
};

/**
 * macOS-proportioned app shell: full-height translucent sidebar (28px rows, 13px labels,
 * accent icons, a selection pill that glides), a 52px toolbar whose material and hairline
 * appear only once content scrolls under it, a large in-content title that collapses into
 * the toolbar, and a right inspector that is hidden until something is selected.
 */
export function AppShell({
  children,
  title: titleProp = "",
  framed = false,
  initialSidebarHidden = false,
  inspector: inspectorProp,
  preview,
  counts,
  toolbarBadge,
  footer = "Local workspace",
}: Props) {
  const { resolved, setMode } = useTheme();
  const { pathname } = useLocation();
  const [sidebarHidden, setSidebarHidden] = useState(initialSidebarHidden);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [pageTitle, setPageTitle] = useState("");
  const title = titleProp || pageTitle;

  // --- scroll-linked toolbar and collapsing title ---
  const [scroller, setScroller] = useState<HTMLElement | null>(null);
  const [scrolled, setScrolled] = useState(false);
  // The compact toolbar title shows when the page has no large title, or it scrolled away.
  const [largeTitleHidden, setLargeTitleHidden] = useState(false);
  const [largeTitle, setLargeTitle] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (!scroller) return;
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        setScrolled(scroller.scrollTop > 0);
      });
    };
    onScroll();
    scroller.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      scroller.removeEventListener("scroll", onScroll);
    };
  }, [scroller]);
  useEffect(() => {
    if (!scroller || !largeTitle || typeof IntersectionObserver === "undefined") return;
    const toolbar = Number.parseFloat(getComputedStyle(scroller).paddingTop) || 0;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry) setLargeTitleHidden(!entry.isIntersecting);
      },
      { root: scroller, rootMargin: `-${String(toolbar)}px 0px 0px 0px`, threshold: 0 },
    );
    observer.observe(largeTitle);
    return () => {
      observer.disconnect();
    };
  }, [scroller, largeTitle]);

  // --- inspector: shown state follows `open` through a View Transition (springs in/out) ---
  const compactTitle =
    !largeTitle || typeof IntersectionObserver === "undefined" || largeTitleHidden;
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [requested, setRequested] = useState<InspectorRequest>({
    open: false,
    title: "",
    onClose: null,
  });
  const wantOpen = inspectorProp ? inspectorProp.open : requested.open;
  const inspectorTitle = inspectorProp ? inspectorProp.title : requested.title;
  const [shown, setShown] = useState(wantOpen);
  useLayoutEffect(() => {
    if (wantOpen === shown) return;
    withViewTransition(
      () => {
        setShown(wantOpen);
      },
      { kind: "shell" },
    );
  }, [wantOpen, shown]);
  const [width, setWidth] = useState(readWidth);
  const drag = useRef<{ x: number; w: number } | null>(null);
  const closeInspector = () => {
    if (inspectorProp) inspectorProp.onClose();
    else requested.onClose?.();
  };

  const api = useMemo<ShellApi>(
    () => ({
      setTitle: setPageTitle,
      observeLargeTitle: setLargeTitle,
      inspectorSlot: slot,
      setInspector: setRequested,
      scroller,
    }),
    [slot, scroller],
  );

  // --- sidebar selection pill: one element glides to the current item (spring transition) ---
  const navRef = useRef<HTMLElement>(null);
  const [pill, setPill] = useState<{ y: number; visible: boolean }>({ y: 0, visible: false });
  const [pillReady, setPillReady] = useState(false);
  const placePill = useCallback(() => {
    const current = navRef.current?.querySelector<HTMLElement>('a[aria-current="page"]');
    setPill((p) => (current ? { y: current.offsetTop, visible: true } : { ...p, visible: false }));
  }, []);
  useLayoutEffect(() => {
    placePill();
  }, [pathname, sidebarHidden, placePill, preview?.path]);
  useEffect(() => {
    // Enable the glide after the first placement, so the pill does not fly in on load.
    const frame = requestAnimationFrame(() => {
      setPillReady(true);
    });
    return () => {
      cancelAnimationFrame(frame);
    };
  }, []);

  // View-transition names must be unique on the page (the gallery shows two shells).
  const vt = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const vars = {
    "--vt-sidebar": `shell-sidebar-${vt}`,
    "--vt-main": `shell-main-${vt}`,
    "--vt-inspector": `shell-inspector-${vt}`,
    "--inspector-width": `${String(width)}px`,
  } as CSSProperties;

  const sections = navSections();
  const targets = sections.flatMap((s) =>
    s.items.map((i) => ({
      label: i.label,
      to: i.to,
      group: s.title || "CargoMind",
      icon: i.icon,
      ...(i.keys ? { keys: i.keys } : {}),
    })),
  );

  const onHandleDown = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, w: width };
  };
  const onHandleMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    const next = drag.current.w + (drag.current.x - e.clientX);
    setWidth(Math.min(INSPECTOR.max, Math.max(INSPECTOR.min, next)));
  };
  const onHandleUp = () => {
    if (!drag.current) return;
    drag.current = null;
    storeWidth(width);
  };
  const onHandleKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const delta =
      e.key === "ArrowLeft" ? INSPECTOR.step : e.key === "ArrowRight" ? -INSPECTOR.step : 0;
    if (!delta) return;
    e.preventDefault();
    const next = Math.min(INSPECTOR.max, Math.max(INSPECTOR.min, width + delta));
    setWidth(next);
    storeWidth(next);
  };

  return (
    <ShellContext.Provider value={api}>
      <div
        className={[
          styles.shell,
          framed ? styles.framed : "",
          sidebarHidden ? styles.sidebarHidden : "",
          shown ? styles.inspectorShown : "",
        ]
          .filter(Boolean)
          .join(" ")}
        style={vars}
      >
        {/* First stop for Tab on every screen: past the sidebar and toolbar to the content. */}
        <a
          href="#main-content"
          className={styles.skipLink}
          onClick={(e) => {
            e.preventDefault();
            document.getElementById("main-content")?.focus();
          }}
        >
          Skip to content
        </a>
        <aside className={styles.sidebar} aria-label="Sidebar" inert={sidebarHidden}>
          <div className={styles.brand}>
            <LogoMark />
            CargoMind
          </div>
          <nav ref={navRef} className={styles.nav} aria-label="Main">
            <span
              className={styles.pill}
              data-ready={pillReady || undefined}
              data-visible={pill.visible || undefined}
              aria-hidden="true"
              style={{ transform: `translateY(${String(pill.y)}px)` }}
            />
            {sections.map((s, i) => (
              <div key={s.title || i} className={styles.section}>
                {s.title ? <div className={styles.sectionTitle}>{s.title}</div> : null}
                {s.items.map((item) => {
                  const inner = (
                    <>
                      <span className={styles.icon} aria-hidden="true">
                        {item.icon}
                      </span>
                      <span className={styles.label}>{item.label}</span>
                      {counts?.[item.to] ? (
                        <span className={styles.count}>
                          <span aria-hidden="true">{counts[item.to]}</span>
                          <span className="visually-hidden">, {counts[item.to]} to review</span>
                        </span>
                      ) : null}
                    </>
                  );
                  return preview ? (
                    <a
                      key={item.to}
                      href={item.to}
                      className={styles.link}
                      aria-current={preview.path === item.to ? "page" : undefined}
                      onClick={(e) => {
                        e.preventDefault();
                        preview.onNavigate(item.to);
                      }}
                    >
                      {inner}
                    </a>
                  ) : (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === "/"}
                      className={styles.link ?? ""}
                    >
                      {inner}
                    </NavLink>
                  );
                })}
              </div>
            ))}
          </nav>
          <div className={styles.sidebarFoot}>{footer}</div>
        </aside>

        <div className={styles.main}>
          <header className={styles.toolbar} data-scrolled={scrolled || undefined}>
            <IconButton
              size="sm"
              label={sidebarHidden ? "Show sidebar" : "Hide sidebar"}
              icon={<PanelLeft />}
              onClick={() => {
                withViewTransition(
                  () => {
                    setSidebarHidden((h) => !h);
                  },
                  { kind: "shell" },
                );
              }}
            />
            <div className={styles.toolbarTitle} data-visible={compactTitle || undefined}>
              {title}
            </div>
            <div className={styles.toolbarEnd}>
              {toolbarBadge}
              <button
                type="button"
                className={styles.search}
                aria-keyshortcuts="Meta+K"
                title="Search and go to (⌘K)"
                onClick={() => {
                  setPaletteOpen(true);
                }}
              >
                <Search aria-hidden="true" />
                <span className={styles.searchLabel}>Search</span>
                <Kbd keys={["⌘", "K"]} decorative />
              </button>
              <IconButton
                size="sm"
                label={resolved === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                icon={resolved === "dark" ? <Sun /> : <Moon />}
                onClick={() => {
                  setMode(resolved === "dark" ? "light" : "dark");
                }}
              />
            </div>
          </header>
          <main
            ref={setScroller}
            id="main-content"
            tabIndex={-1}
            className={styles.scroller}
            data-shell-scroller=""
          >
            {children}
          </main>
        </div>

        <aside
          className={styles.inspector}
          aria-label={inspectorTitle || "Inspector"}
          hidden={!shown}
        >
          <div
            className={styles.handle}
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize inspector"
            aria-valuemin={INSPECTOR.min}
            aria-valuemax={INSPECTOR.max}
            aria-valuenow={Math.round(width)}
            tabIndex={0}
            onPointerDown={onHandleDown}
            onPointerMove={onHandleMove}
            onPointerUp={onHandleUp}
            onPointerCancel={onHandleUp}
            onKeyDown={onHandleKey}
          />
          <div className={styles.inspectorHead}>
            <h2 className={styles.inspectorTitle}>{inspectorTitle}</h2>
            <IconButton size="sm" label="Close inspector" icon={<X />} onClick={closeInspector} />
          </div>
          <div ref={setSlot} className={styles.inspectorBody}>
            {inspectorProp?.body}
          </div>
        </aside>
      </div>
      {framed ? null : (
        <CommandPalette targets={targets} open={paletteOpen} onOpenChange={setPaletteOpen} />
      )}
    </ShellContext.Provider>
  );
}
