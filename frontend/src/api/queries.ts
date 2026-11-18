import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, uploadFile } from "./client";
import type {
  AuditPage,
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
const LIVE = 10_000;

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
const ACTIVE_POLL = 2_000;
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
    },
  });
}
