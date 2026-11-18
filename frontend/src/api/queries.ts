import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type {
  AuditPage,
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
    mutationFn: (body: { name: string; reference?: string }) =>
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
