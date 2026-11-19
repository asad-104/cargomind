import { useExceptionRows } from "../../api/queries";
import { plural } from "../home/format";
import { Page } from "../Page";
import { ExceptionsView } from "./ExceptionsView";
import styles from "./Review.module.css";

/** The global Exceptions page (sidebar): every shipment's exceptions, with search. */
export function ExceptionsPage() {
  const all = useExceptionRows({ status: ["open", "in_review"] });
  const n = all.data?.total;
  return (
    <Page
      title="Exceptions"
      subtitle={
        <span className={styles.approvalLine}>
          {n === undefined
            ? "Loading…"
            : `${String(n)} open or in review ${plural(n, "exception")} across all shipments`}
        </span>
      }
    >
      <ExceptionsView />
    </Page>
  );
}
