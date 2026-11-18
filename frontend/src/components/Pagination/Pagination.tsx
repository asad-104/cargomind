import { ChevronLeft, ChevronRight } from "lucide-react";
import styles from "./Pagination.module.css";

export function Pagination({
  page,
  pages,
  total,
  onChange,
}: {
  page: number;
  pages: number;
  total: number;
  onChange: (p: number) => void;
}) {
  const numbers = Array.from({ length: pages }, (_, i) => i + 1);
  return (
    <nav className={styles.pagination} aria-label="Pagination">
      <span className="num" style={{ whiteSpace: "nowrap" }}>
        {total.toLocaleString("en-US")} rows · page {page} of {pages}
      </span>
      <div className={styles.pages}>
        <button
          type="button"
          className={styles.page}
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => {
            onChange(page - 1);
          }}
        >
          <ChevronLeft aria-hidden="true" />
        </button>
        {numbers.map((n) => (
          <button
            key={n}
            type="button"
            className={styles.page}
            aria-current={n === page ? "page" : undefined}
            aria-label={`Page ${String(n)}`}
            onClick={() => {
              onChange(n);
            }}
          >
            {n}
          </button>
        ))}
        <button
          type="button"
          className={styles.page}
          aria-label="Next page"
          disabled={page >= pages}
          onClick={() => {
            onChange(page + 1);
          }}
        >
          <ChevronRight aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
