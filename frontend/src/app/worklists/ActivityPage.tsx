import { Page } from "../Page";
import { ActivityView } from "./ActivityView";
import styles from "./Worklists.module.css";

/** The global Activity page (sidebar): the audit trail across every shipment. */
export function ActivityPage() {
  return (
    <Page
      title="Activity"
      subtitle={
        <span className={styles.subtitle}>
          Every upload, processing step and review action, across all shipments
        </span>
      }
    >
      <ActivityView />
    </Page>
  );
}
