import { Package, Pencil } from "lucide-react";
import { useNavigate, useParams } from "react-router";
import { ApiError, errorCode } from "../../api/client";
import { useApprovalState, useShipmentSummary } from "../../api/queries";
import { Button } from "../../components/Button/Button";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Tabs } from "../../components/Tabs/Tabs";
import { Page } from "../Page";
import { ApprovalLine, ApproveButton } from "../review/Approval";
import { ExceptionsView } from "../review/ExceptionsView";
import { ReconciliationTab } from "../review/ReconciliationTab";
import { mirrorParam, useMirroredParam } from "../review/useMirroredParam";
import { ActivityView } from "../worklists/ActivityView";
import { DocumentsTab } from "./DocumentsTab";
import { ExportMenu } from "./ExportMenu";
import { shipmentBadge } from "./labels";
import { ShipmentSheet } from "./ShipmentSheet";
import { useSheetState } from "./useSheetState";
import { titleTransition } from "./ShipmentsList";
import styles from "./Shipments.module.css";
import { SimulatedFailureTag, SyntheticTag } from "./SyntheticTag";

const TABS = ["documents", "reconciliation", "exceptions", "audit"];

export function ShipmentDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const summary = useShipmentSummary(id);
  const [tabParam, setTabParam] = useMirroredParam("tab");
  const tab = TABS.includes(tabParam ?? "") ? (tabParam ?? "documents") : "documents";
  const setTab = (next: string) => {
    // A selection belongs to its tab: leaving the tab drops it from the URL.
    mirrorParam("field", null);
    mirrorParam("exception", null);
    setTabParam(next === "documents" ? null : next);
  };
  const approval = useApprovalState(id);
  const sheet = useSheetState();
  const s = summary.data;

  if (summary.isError) {
    const missing = summary.error instanceof ApiError && summary.error.status === 404;
    return (
      <Page title={missing ? "Shipment not found" : "Shipment"}>
        {missing ? (
          <EmptyState
            icon={<Package />}
            title="This shipment does not exist"
            text="It may have been deleted. The shipments list shows every shipment in this workspace."
            action={
              <Button
                variant="secondary"
                onClick={() => {
                  void navigate("/shipments");
                }}
              >
                Go to Shipments
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="The shipment could not be loaded"
            text="The CargoMind API did not answer. Your data is unchanged."
            code={errorCode(summary.error)}
            onRetry={() => {
              void summary.refetch();
            }}
            retrying={summary.isFetching}
          />
        )}
      </Page>
    );
  }

  const badge = s ? shipmentBadge(s.status) : null;
  // The whole line appears at once, when the summary and the approval state have both
  // loaded (or approval failed to load), so nothing in it moves afterwards.
  const subtitle =
    s && !approval.isPending ? (
      <>
        {badge ? <StatusBadge status={badge.tone} label={badge.label} dot /> : null}
        <span className={styles.approval}>
          <ApprovalLine state={approval.data} />
        </span>
        {s.reference ? <span>Ref. {s.reference}</span> : null}
        {s.synthetic_example ? <SyntheticTag /> : null}
        {s.simulated_failure_fixture ? <SimulatedFailureTag /> : null}
      </>
    ) : (
      <Skeleton shape="text" width="var(--size-search)" label="Loading shipment" />
    );

  const exceptions = s?.exceptions_open ?? 0;

  return (
    <Page
      title={s?.name ?? "Shipment"}
      transitionName={titleTransition(id)}
      subtitle={subtitle}
      actions={
        <>
          {/* Approve comes first: it appears once the approval state loads, and the actions
              are right-aligned, so Edit never moves (no layout shift). */}
          <ApproveButton shipmentId={id} />
          <ExportMenu shipmentId={id} disabled={!s} />
          <Button
            variant="secondary"
            icon={<Pencil />}
            disabled={!s}
            onClick={() => {
              sheet.show();
            }}
          >
            Edit
          </Button>
        </>
      }
    >
      {s?.notes ? <p className={styles.notesText}>{s.notes}</p> : null}
      {s ? (
        <Tabs
          label="Shipment sections"
          value={tab}
          onChange={setTab}
          items={[
            {
              id: "documents",
              label: "Documents",
              count: s.documents_total,
              content: <DocumentsTab shipmentId={id} />,
            },
            {
              id: "reconciliation",
              label: "Reconciliation",
              content: <ReconciliationTab shipmentId={id} />,
            },
            {
              id: "exceptions",
              label: "Exceptions",
              count: exceptions,
              content: <ExceptionsView shipmentId={id} />,
            },
            {
              id: "audit",
              label: "Audit",
              content: <ActivityView shipmentId={id} />,
            },
          ]}
        />
      ) : (
        <div className={styles.tabsPlaceholder} aria-hidden="true" />
      )}
      {s ? (
        <ShipmentSheet key={sheet.key} open={sheet.open} shipment={s} onClose={sheet.hide} />
      ) : null}
    </Page>
  );
}
