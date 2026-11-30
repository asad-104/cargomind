import { ChevronDown, ChevronUp, Eye } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { usePageText } from "../../api/queries";
import type { EvidenceBox, PageInfo } from "../../api/types";
import { IconButton } from "../../components/IconButton/IconButton";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { Thumbnail } from "../../components/Thumbnail/Thumbnail";
import { prefersReducedMotion } from "../../motion/motion";
import { apiUrl } from "../../api/client";
import { RECORDED } from "../../recorded/mode";
import { recordedImageUrl } from "../../recorded/source";
import styles from "./Inspection.module.css";

/** Widths the API renders pages at (GET /documents/{id}/pages/{n}/image). */
const WIDTHS = [800, 1200, 1600, 2400] as const;
const LETTER = { width: 816, height: 1056 };

export function pageSrc(documentId: string, page: number, cssWidth: number): string {
  const need = cssWidth * (typeof window === "undefined" ? 1 : window.devicePixelRatio || 1);
  // The recorded demo holds fewer widths; it takes the nearest one it has.
  if (RECORDED) return recordedImageUrl(documentId, page, WIDTHS)(need) ?? "";
  const width = WIDTHS.find((w) => w >= need) ?? 2400;
  return apiUrl(`/documents/${documentId}/pages/${String(page)}/image?width=${String(width)}`);
}

export type Zoom = "fit" | "100" | "200";
export type Highlight = {
  page: number;
  occurrences: EvidenceBox[][];
  /** Changes on every selection, so the pulse plays again. */
  key: string;
} | null;
/** `mark`: only a verified excerpt is marked in the text (never a near-match). */
export type TextFocus = { page: number; excerpt: string; reason: string; mark: boolean } | null;

/** Highlight the excerpt in page text: same normalization idea as the API (case, and any
 * whitespace between words). Returns null if it is not in the text. */
export function locateInText(text: string, excerpt: string): [number, number] | null {
  const words = excerpt.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const pattern = new RegExp(
    words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s*"),
    "i",
  );
  const m = pattern.exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}

function PageText({ documentId, focus }: { documentId: string; focus: NonNullable<TextFocus> }) {
  const text = usePageText(documentId, focus.page, true);
  const body = text.data?.text ?? "";
  const at = text.data && focus.mark ? locateInText(body, focus.excerpt) : null;
  return (
    <div className={styles.textView} data-testid="page-text-view">
      <p className={styles.textNotice}>{focus.reason}</p>
      {text.isPending ? (
        <Skeleton shape="block" height="var(--size-frame)" label="Loading page text" />
      ) : !body.trim() ? (
        <p className={styles.muted}>This page has no stored text.</p>
      ) : (
        <pre className={styles.pageText}>
          {at ? (
            <>
              {body.slice(0, at[0])}
              <mark className={styles.textMark}>{body.slice(at[0], at[1])}</mark>
              {body.slice(at[1])}
            </>
          ) : (
            body
          )}
        </pre>
      )}
    </div>
  );
}

export function DocumentPane({
  documentId,
  title,
  pages,
  loading,
  highlight,
  textFocus,
  onQuickLook,
  initialPage = null,
}: {
  documentId: string;
  title: string;
  pages: PageInfo[] | undefined;
  loading: boolean;
  highlight: Highlight;
  textFocus: TextFocus;
  onQuickLook: (page: number) => void;
  /** A link to a page (?page=N, e.g. from the review queue) lands on it once. */
  initialPage?: number | null;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const pageEls = useRef(new Map<number, HTMLDivElement>());
  const [fitWidth, setFitWidth] = useState(0);
  const [zoom, setZoom] = useState<Zoom>("fit");
  const [current, setCurrent] = useState(1);
  const count = pages?.length ?? 0;

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const measure = () => {
      const cs = getComputedStyle(el);
      const padding = Number.parseFloat(cs.paddingLeft) + Number.parseFloat(cs.paddingRight);
      setFitWidth(Math.max(el.clientWidth - padding, 120));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => {
      ro.disconnect();
    };
  }, [loading]);

  const sizes = useMemo(
    () =>
      (pages ?? []).map((p) => {
        const natural = p.width && p.height ? { width: p.width, height: p.height } : LETTER;
        const width = zoom === "fit" ? fitWidth : natural.width * (zoom === "100" ? 1 : 2);
        return { width, height: (width * natural.height) / natural.width };
      }),
    [pages, zoom, fitWidth],
  );

  // The current page is the one covering the middle of the viewport.
  useEffect(() => {
    const el = scroller.current;
    if (!el || !count) return;
    const onScroll = () => {
      const middle = el.scrollTop + el.clientHeight / 2;
      let page = 1;
      for (const [n, node] of pageEls.current) {
        if (node.offsetTop <= middle) page = Math.max(page, n);
      }
      setCurrent((c) => (c === page ? c : page));
    };
    onScroll();
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      el.removeEventListener("scroll", onScroll);
    };
  }, [count, sizes]);

  const scrollToPage = useCallback((page: number) => {
    const el = scroller.current;
    const node = pageEls.current.get(page);
    if (!el || !node) return;
    el.scrollTo({
      top: node.offsetTop - Number.parseFloat(getComputedStyle(el).paddingTop),
      behavior: prefersReducedMotion() ? "instant" : "smooth",
    });
  }, []);

  // A linked page is scrolled to once, when the page boxes have their size.
  const linkedPage = useRef(initialPage);
  useEffect(() => {
    const page = linkedPage.current;
    if (!page || !pages || fitWidth === 0 || !pageEls.current.has(page)) return;
    linkedPage.current = null;
    const el = scroller.current;
    const node = pageEls.current.get(page);
    if (el && node) {
      el.scrollTo({
        top: node.offsetTop - Number.parseFloat(getComputedStyle(el).paddingTop),
        behavior: "instant",
      });
    }
  }, [pages, fitWidth]);

  // Selecting a field scrolls the page so its excerpt is centred.
  useEffect(() => {
    const el = scroller.current;
    const box = highlight?.occurrences[0]?.[0];
    if (!el || !highlight || !box) return;
    const node = pageEls.current.get(highlight.page);
    const size = sizes[highlight.page - 1];
    if (!node || !size) return;
    const top = node.offsetTop + (box.y + box.h / 2) * size.height - el.clientHeight / 2;
    const left = node.offsetLeft + (box.x + box.w / 2) * size.width - el.clientWidth / 2;
    el.scrollTo({
      top: Math.max(top, 0),
      left: Math.max(left, 0),
      behavior: prefersReducedMotion() ? "instant" : "smooth",
    });
  }, [highlight, sizes]);

  const onPaneKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === " " && e.target === e.currentTarget) {
      e.preventDefault();
      onQuickLook(current);
    }
  };

  return (
    <section className={styles.docPane} aria-label="Document pages">
      <div className={styles.paneBar}>
        <span className={styles.pageCount} aria-live="polite">
          {count ? `Page ${String(current)} of ${String(count)}` : "Pages"}
        </span>
        <span className={styles.pageNav}>
          <IconButton
            size="sm"
            label="Previous page"
            icon={<ChevronUp />}
            disabled={current <= 1}
            onClick={() => {
              scrollToPage(current - 1);
            }}
          />
          <IconButton
            size="sm"
            label="Next page"
            icon={<ChevronDown />}
            disabled={current >= count}
            onClick={() => {
              scrollToPage(current + 1);
            }}
          />
        </span>
        <span className={styles.barSpacer} />
        <SegmentedControl
          label="Zoom"
          size="sm"
          value={zoom}
          onChange={(z) => {
            setZoom(z as Zoom);
          }}
          items={[
            { id: "fit", label: "Fit" },
            { id: "100", label: "100%" },
            { id: "200", label: "200%" },
          ]}
        />
        <IconButton
          size="sm"
          label="Quick Look (Space)"
          icon={<Eye />}
          disabled={!count}
          onClick={() => {
            onQuickLook(current);
          }}
        />
      </div>
      <div className={styles.docBody}>
        <nav className={styles.thumbs} aria-label="Pages">
          {loading || !pages
            ? [1].map((n) => (
                // Same box as a real thumbnail button: frame plus its number line.
                <div key={n} className={styles.thumb} aria-hidden="true">
                  <Skeleton width="var(--size-thumb-md)" height="var(--size-col-pages)" />
                  <span className={styles.thumbLabel}>&nbsp;</span>
                </div>
              ))
            : pages.map((p) => (
                <button
                  key={p.page}
                  type="button"
                  className={styles.thumb}
                  aria-current={p.page === current ? "page" : undefined}
                  aria-label={`Page ${String(p.page)}${p.failure ? ", not read" : ""}`}
                  onClick={() => {
                    scrollToPage(p.page);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === " ") {
                      e.preventDefault();
                      onQuickLook(p.page);
                    }
                  }}
                >
                  <Thumbnail size="md" documentId={documentId} page={p.page} label="" />
                  <span className={styles.thumbLabel}>{p.page}</span>
                </button>
              ))}
        </nav>
        {textFocus ? (
          <PageText documentId={documentId} focus={textFocus} />
        ) : (
          <div
            ref={scroller}
            className={styles.pages}
            tabIndex={0}
            role="region"
            aria-label={`${title}, page images. Press Space for Quick Look.`}
            onKeyDown={onPaneKey}
            data-testid="page-scroller"
          >
            {loading || !pages ? (
              // Shaped like the first page will be (fit width, letter proportions).
              <div
                className={styles.page}
                style={{
                  width: `${String(fitWidth)}px`,
                  height: `${String((fitWidth * LETTER.height) / LETTER.width)}px`,
                }}
              >
                <Skeleton shape="block" height="100%" label="Loading pages" />
              </div>
            ) : (
              pages.map((p, i) => {
                const size = sizes[i] ?? { width: fitWidth, height: fitWidth * 1.3 };
                const boxes = highlight?.page === p.page ? highlight.occurrences : [];
                return (
                  <div
                    key={p.page}
                    ref={(node) => {
                      if (node) pageEls.current.set(p.page, node);
                      else pageEls.current.delete(p.page);
                    }}
                    className={styles.page}
                    style={{ width: `${String(size.width)}px`, height: `${String(size.height)}px` }}
                    data-page={p.page}
                  >
                    {size.width > 0 ? (
                      <img
                        className={styles.pageImage}
                        src={pageSrc(documentId, p.page, size.width)}
                        alt={`Page ${String(p.page)} of ${title}`}
                        loading={i < 2 ? "eager" : "lazy"}
                        decoding="async"
                        draggable={false}
                      />
                    ) : null}
                    {boxes.map((occurrence, o) =>
                      occurrence.map((b, j) => (
                        <span
                          key={`${highlight?.key ?? ""}-${String(o)}-${String(j)}`}
                          className={o === 0 ? styles.box : `${styles.box} ${styles.boxOther}`}
                          data-testid="evidence-box"
                          style={{
                            left: `${String(b.x * 100)}%`,
                            top: `${String(b.y * 100)}%`,
                            width: `${String(b.w * 100)}%`,
                            height: `${String(b.h * 100)}%`,
                          }}
                        />
                      )),
                    )}
                    {p.failure ? (
                      <div className={styles.pageFailed} role="note">
                        Not read — extraction failed on page {p.page}
                      </div>
                    ) : null}
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>
    </section>
  );
}
