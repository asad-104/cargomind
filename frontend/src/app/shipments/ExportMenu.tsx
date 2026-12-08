import { Download } from "lucide-react";
import { useState } from "react";
import { download, errorCode } from "../../api/client";
import { useApprovalState } from "../../api/queries";
import { Menu } from "../../components/Menu/Menu";
import { useToast } from "../../components/Toast/Toast";
import { plural } from "../home/format";
import styles from "./Shipments.module.css";

/** The export schema the API writes (docs/schemas/export-v1.schema.json). */
export const EXPORT_SCHEMA_VERSION = "export-v1";

type ExportApproval = { approved: boolean; open_exception_count: number; statement: string };

/** What the export says about review state, in plain words. Never implies approval. */
export function approvalNote(approved: boolean, openExceptions: number): string {
  const open =
    openExceptions === 0
      ? "no open exceptions"
      : `${String(openExceptions)} open ${plural(openExceptions, "exception")} included`;
  return approved
    ? `Approved at export time; ${open}. An export is a data extract, not an approval.`
    : `Not approved; ${open}. An export is a data extract, not an approval.`;
}

function save(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 0);
}

/**
 * Export in the shipment header: JSON or CSV (schema export-v1) as a download. The toast
 * states the schema version and the approval state the export itself records (JSON), or the
 * shipment's approval state at that moment (CSV); open exceptions are always included.
 */
export function ExportMenu({ shipmentId, disabled }: { shipmentId: string; disabled: boolean }) {
  const toast = useToast();
  const approval = useApprovalState(shipmentId);
  const [busy, setBusy] = useState(false);

  const run = async (format: "json" | "csv") => {
    if (busy) return; // one export at a time
    setBusy(true);
    try {
      const file = await download(`/shipments/${shipmentId}/export?format=${format}`);
      let note: string;
      let version = EXPORT_SCHEMA_VERSION;
      if (format === "json") {
        const body = JSON.parse(await file.blob.text()) as {
          export_schema_version?: string;
          approval?: ExportApproval;
        };
        version = body.export_schema_version ?? version;
        note = body.approval
          ? approvalNote(body.approval.approved, body.approval.open_exception_count)
          : "An export is a data extract, not an approval.";
      } else {
        const a = approval.data;
        note = a
          ? approvalNote(
              a.approved,
              a.blockers.find((b) => b.code === "open_exceptions")?.items.length ?? 0,
            )
          : "Open exceptions are included. An export is a data extract, not an approval.";
      }
      save(file.blob, file.filename);
      toast.show({
        tone: "success",
        title: `Exported ${format.toUpperCase()} (${version})`,
        text: `${file.filename}. ${note}`,
      });
    } catch (error) {
      toast.show({
        tone: "error",
        title: "Export failed",
        text: `${error instanceof Error ? error.message : "The export could not be made."}${
          errorCode(error) ? ` (${errorCode(error) ?? ""})` : ""
        }`,
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className={styles.exportMenu} title={`Schema ${EXPORT_SCHEMA_VERSION}; not an approval`}>
      <Menu
        label="Export"
        text="Export"
        icon={<Download />}
        // Not disabled while busy: disabling the focused button would drop keyboard focus.
        disabled={disabled}
        items={[
          {
            label: `JSON (${EXPORT_SCHEMA_VERSION})`,
            onSelect: () => {
              void run("json");
            },
          },
          {
            label: `CSV (${EXPORT_SCHEMA_VERSION})`,
            onSelect: () => {
              void run("csv");
            },
          },
        ]}
      />
    </span>
  );
}
