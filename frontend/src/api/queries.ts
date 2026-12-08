import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { RECORDED } from "../recorded/mode";
import { api, uploadFile } from "./client";
import type {
  ActivityPage,
  ApprovalState,
  DocumentRows,
  ReviewQueue,
  QueueKind,
  AuditPage,
  ExceptionDetail,
  ExceptionRow,
  ExceptionRows,
  ExceptionStatus,
  ReconciliationMatrix,
  DocumentDetail,
  DocumentPages,
  Field,
  FieldEvidence,
  FieldHistoryEntry,
  PageText,
  ReconciliationResult,
  ValidationResult,
  ShipmentQueue,
  ShipmentStatus,
  ShipmentSummary,
  ShipmentSummaryPage,
  Health,
  Job,
  Overview,
  Queue,
  Shipment,
  ShipmentDocument,
  Usage,
} from "./types";

/** Live counts refresh while the page is visible; values change only when the data does. */
// Recorded data never changes: no polling in the recorded demo (ADR 0042).
const LIVE = RECORDED ? false : 10_000;

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), refetchInterval: LIVE });
export const useUsage = () =>
  useQuery({ queryKey: ["usage"], queryFn: () => api<Usage>("/usage"), refetchInterval: LIVE });
export const useOverview = () =>
  useQuery({
    queryKey: ["overview"],
    queryFn: () => api<Overview>("/overview"),
    refetchInterval: LIVE,
  });
export const useQueue = () =>
  useQuery({ queryKey: ["queue"], queryFn: () => api<Queue>("/queue"), refetchInterval: LIVE });
export const useFailedJobs = () =>
  useQuery({
    queryKey: ["jobs", "failed"],
    queryFn: () => api<Job[]>("/jobs?status=failed&limit=3"),
    refetchInterval: LIVE,
  });
export const useRecentShipments = (limit = 5) =>
  useQuery({
    queryKey: ["shipments", { limit }],
    queryFn: () => api<Shipment[]>(`/shipments?limit=${String(limit)}`),
    refetchInterval: LIVE,
  });
export const useShipment = (id: string | null) =>
  useQuery({
    queryKey: ["shipment", id],
    queryFn: () => api<Shipment>(`/shipments/${id ?? ""}`),
    enabled: id !== null,
  });
export const useRecentAudit = (limit = 8) =>
  useQuery({
    queryKey: ["audit", { limit }],
    queryFn: () => api<AuditPage>(`/audit?limit=${String(limit)}`),
    refetchInterval: LIVE,
  });

export function useCreateShipment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; reference?: string; notes?: string }) =>
      api<Shipment>("/shipments", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => {
      void client.invalidateQueries();
    },
  });
}

/** Details (with documents) for a few shipments, e.g. the five on Home. */
export const useShipmentDetails = (ids: string[]) =>
  useQueries({
    queries: ids.map((id) => ({
      queryKey: ["shipment", id],
      queryFn: () => api<Shipment>(`/shipments/${id}`),
      refetchInterval: LIVE,
    })),
  });

export const useQueuedJobs = () =>
  useQuery({
    queryKey: ["jobs", "queued"],
    queryFn: () => api<Job[]>("/jobs?status=queued&limit=6"),
    refetchInterval: LIVE,
  });

export const useDocuments = (ids: string[]) =>
  useQueries({
    queries: ids.map((id) => ({
      queryKey: ["document", id],
      queryFn: () => api<ShipmentDocument>(`/documents/${id}`),
      refetchInterval: LIVE,
    })),
  });

// --- Shipments screens (AC-89, AC-90) --------------------------------------------------

/** While any document is moving, the queue is polled faster; values change only when the
 * API reports a change (no client-side progress). */
const ACTIVE_POLL = RECORDED ? false : 2_000;
const ACTIVE_STATES = new Set(["uploaded", "queued", "processing", "paused"]);

export type SummaryFilter = { status?: ShipmentStatus | undefined; q?: string | undefined };

export const useShipmentSummaries = (filter: SummaryFilter) =>
  useQuery({
    queryKey: ["shipment-summaries", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: "200" });
      if (filter.status) params.set("status", filter.status);
      if (filter.q?.trim()) params.set("q", filter.q.trim());
      return api<ShipmentSummaryPage>(`/shipment-summaries?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: LIVE,
  });

export const useShipmentSummary = (id: string) =>
  useQuery({
    queryKey: ["shipment-summary", id],
    queryFn: () => api<ShipmentSummary>(`/shipments/${id}/summary`),
    refetchInterval: LIVE,
  });

const isActive = (q: ShipmentQueue | undefined) =>
  q?.documents.some((d) => ACTIVE_STATES.has(d.document_status)) ?? false;

export const useShipmentQueue = (id: string) =>
  useQuery({
    queryKey: ["shipment-queue", id],
    queryFn: () => api<ShipmentQueue>(`/shipments/${id}/queue`),
    refetchInterval: (query) => (isActive(query.state.data) ? ACTIVE_POLL : LIVE),
  });

export const useShipmentDocuments = (id: string, active: boolean) =>
  useQuery({
    queryKey: ["shipment", id],
    queryFn: () => api<Shipment>(`/shipments/${id}`),
    refetchInterval: active ? ACTIVE_POLL : LIVE,
  });

export function useUpdateShipment(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { name?: string; reference?: string | null; notes?: string | null }) =>
      api<Shipment>(`/shipments/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      void client.invalidateQueries();
    },
  });
}

export function useUploadDocument(shipmentId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      uploadFile<DocumentDetail>(`/shipments/${shipmentId}/documents`, file),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["shipment", shipmentId] });
      void client.invalidateQueries({ queryKey: ["shipment-queue", shipmentId] });
      void client.invalidateQueries({ queryKey: ["shipment-summary", shipmentId] });
      void client.invalidateQueries({ queryKey: ["shipment-summaries"] });
      // A new document changes what blocks approval (it is not processed yet).
      void client.invalidateQueries({ queryKey: ["approval", shipmentId] });
    },
  });
}

// --- Document Inspection (AC-91 to AC-93) ------------------------------------------------

export const useDocument = (id: string) =>
  useQuery({
    queryKey: ["document", id],
    queryFn: () => api<DocumentDetail>(`/documents/${id}`),
    refetchInterval: (q) =>
      q.state.data && ["queued", "processing", "paused", "uploaded"].includes(q.state.data.status)
        ? 2_000
        : false,
  });

export const useDocumentPages = (id: string) =>
  useQuery({
    queryKey: ["document-pages", id],
    queryFn: () => api<DocumentPages>(`/documents/${id}/pages`),
  });

export const useDocumentFields = (id: string) =>
  useQuery({
    queryKey: ["document-fields", id],
    queryFn: () => api<Field[]>(`/documents/${id}/fields`),
  });

export const useShipmentValidations = (id: string) =>
  useQuery({
    queryKey: ["shipment-validations", id],
    queryFn: () => api<ValidationResult[]>(`/shipments/${id}/validations`),
  });

export const useShipmentReconciliation = (id: string) =>
  useQuery({
    queryKey: ["shipment-reconciliation", id],
    queryFn: () => api<ReconciliationResult[]>(`/shipments/${id}/reconciliation`),
  });

export const useFieldEvidence = (fieldId: string | null) =>
  useQuery({
    queryKey: ["field-evidence", fieldId],
    queryFn: () => api<FieldEvidence>(`/fields/${fieldId ?? ""}/evidence`),
    enabled: fieldId !== null,
    staleTime: Infinity,
  });

export const useFieldHistory = (fieldId: string | null) =>
  useQuery({
    queryKey: ["field-history", fieldId],
    queryFn: () => api<FieldHistoryEntry[]>(`/fields/${fieldId ?? ""}/history`),
    enabled: fieldId !== null,
  });

export const usePageText = (documentId: string, page: number, enabled: boolean) =>
  useQuery({
    queryKey: ["page-text", documentId, page],
    queryFn: () => api<PageText>(`/documents/${documentId}/pages/${String(page)}/text`),
    enabled,
    staleTime: Infinity,
  });

export type ReviewBody = {
  reviewer: string;
  action: "confirm" | "correct";
  value?: string;
  note?: string;
};

export function useReviewField(documentId: string, shipmentId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId, body }: { fieldId: string; body: ReviewBody }) =>
      api<Field>(`/fields/${fieldId}/review`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (field) => {
      client.setQueryData<Field[]>(["document-fields", documentId], (all) =>
        all?.map((f) => (f.id === field.id ? field : f)),
      );
      void client.invalidateQueries({ queryKey: ["field-history", field.id] });
      void client.invalidateQueries({ queryKey: ["shipment-summary", shipmentId] });
      // A reviewed field leaves the review queue; the review is in the activity trail.
      void client.invalidateQueries({ queryKey: ["review-queue"] });
      void client.invalidateQueries({ queryKey: ["activity"] });
      void client.invalidateQueries({ queryKey: ["document-rows"] });
    },
  });
}

// --- Review triage (AC-94 to AC-96) ------------------------------------------------------

export const useReconciliationMatrix = (shipmentId: string) =>
  useQuery({
    queryKey: ["reconciliation-matrix", shipmentId],
    queryFn: () => api<ReconciliationMatrix>(`/shipments/${shipmentId}/reconciliation-matrix`),
    refetchInterval: LIVE,
  });

export type ExceptionFilter = {
  shipmentId?: string | undefined;
  status?: ExceptionStatus[] | undefined;
  severity?: string | undefined;
  q?: string | undefined;
};

export const useExceptionRows = (filter: ExceptionFilter) =>
  useQuery({
    queryKey: ["exception-rows", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: "200" });
      if (filter.shipmentId) params.set("shipment_id", filter.shipmentId);
      for (const s of filter.status ?? []) params.append("status", s);
      if (filter.severity) params.set("severity", filter.severity);
      if (filter.q?.trim()) params.set("q", filter.q.trim());
      return api<ExceptionRows>(`/exception-rows?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: LIVE,
  });

export const useExceptionDetail = (id: string | null) =>
  useQuery({
    queryKey: ["exception-detail", id],
    queryFn: () => api<ExceptionDetail>(`/exceptions/${id ?? ""}/detail`),
    enabled: id !== null,
  });

export const useApprovalState = (shipmentId: string) =>
  useQuery({
    queryKey: ["approval", shipmentId],
    queryFn: () => api<ApprovalState>(`/shipments/${shipmentId}/approval`),
    refetchInterval: LIVE,
  });

/** Everything an exception or approval change can alter, refreshed after a write. */
function invalidateReview(client: ReturnType<typeof useQueryClient>, shipmentId: string) {
  for (const key of [
    ["exception-rows"],
    ["exception-detail"],
    ["approval", shipmentId],
    ["shipment-summary", shipmentId],
    ["shipment-summaries"],
    ["overview"],
    ["audit"],
    ["activity"],
    ["document-rows"],
    ["review-queue"],
  ]) {
    void client.invalidateQueries({ queryKey: key });
  }
}

export type ExceptionReviewBody = {
  reviewer: string;
  status: ExceptionStatus;
  note?: string;
  reason?: string;
};

/** One lifecycle step through the existing write endpoint; never retried automatically. */
/** What POST /exceptions/{id}/review answers (ExceptionOut): the stored exception, not the
 * enriched list row; only its lifecycle fields are merged into cached lists. */
type ExceptionLifecycle = Pick<ExceptionRow, "id" | "status" | "reviewer" | "status_changed_at"> & {
  resolution_note?: string | null;
  dismiss_reason?: string | null;
};

export function useReviewException() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; shipmentId: string; body: ExceptionReviewBody }) =>
      api<ExceptionLifecycle>(`/exceptions/${id}/review`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    // A list refetch already in flight (the 10 s poll) could land after this save and put
    // the old status back: cancel it; the refetch after the save brings everything current.
    onMutate: async () => {
      await client.cancelQueries({ queryKey: ["exception-rows"] });
    },
    // The API's answer is the row as it now is: put it in every cached list at once, so a
    // shortcut pressed right after (S, then R) acts on the new status, not a stale one. The
    // refetch below still brings counts and order up to date.
    onSuccess: (saved) => {
      const lifecycle = {
        status: saved.status,
        reviewer: saved.reviewer,
        status_changed_at: saved.status_changed_at,
        resolution_note: saved.resolution_note ?? null,
        dismiss_reason: saved.dismiss_reason ?? null,
      };
      client.setQueriesData<ExceptionRows>({ queryKey: ["exception-rows"] }, (old) =>
        old
          ? {
              ...old,
              items: old.items.map((r) => (r.id === saved.id ? { ...r, ...lifecycle } : r)),
            }
          : old,
      );
    },
    onSettled: (_data, _error, vars) => {
      invalidateReview(client, vars.shipmentId);
    },
  });
}

export function useApproveShipment(shipmentId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { reviewer: string; note?: string }) =>
      api<Shipment>(`/shipments/${shipmentId}/approve`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSettled: () => {
      invalidateReview(client, shipmentId);
    },
  });
}

export type ActivityFilter = {
  shipmentId?: string | undefined;
  eventType?: string;
  actor?: string;
};
export const useActivity = (filter: ActivityFilter) =>
  useQuery({
    queryKey: ["activity", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: "200" });
      if (filter.shipmentId) params.set("shipment_id", filter.shipmentId);
      if (filter.eventType) params.set("event_type", filter.eventType);
      if (filter.actor) params.set("actor", filter.actor);
      return api<ActivityPage>(`/activity?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: LIVE,
  });

export type DocumentFilter = { status?: string[]; docType?: string; q?: string };
export const useDocumentRows = (filter: DocumentFilter) =>
  useQuery({
    queryKey: ["document-rows", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: "200" });
      for (const st of filter.status ?? []) params.append("status", st);
      if (filter.docType) params.set("doc_type", filter.docType);
      if (filter.q?.trim()) params.set("q", filter.q.trim());
      return api<DocumentRows>(`/document-rows?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: LIVE,
  });

export type QueueFilter = {
  kind?: QueueKind | "";
  shipmentId?: string | undefined;
  limit?: number;
};
export const useReviewQueue = (filter: QueueFilter = {}) =>
  useQuery({
    queryKey: ["review-queue", filter],
    queryFn: () => {
      const params = new URLSearchParams({ limit: String(filter.limit ?? 200) });
      if (filter.kind) params.set("kind", filter.kind);
      if (filter.shipmentId) params.set("shipment_id", filter.shipmentId);
      return api<ReviewQueue>(`/review-queue?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: LIVE,
  });
