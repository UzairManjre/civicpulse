/**
 * The single place this app talks to the server.
 *
 * Dev goes through Vite's proxy, so requests are same-origin and there is no
 * base URL to thread through every call.
 *
 * Unimplemented endpoints return 501 with the owning track named. That is
 * deliberate: during parallel development a missing handler should read as a
 * missing handler, so `ApiError.notImplemented` is exposed and screens can
 * show "not built yet" instead of a generic failure.
 */

import type {
  DomainProfile,
  Health,
  IssueDetail,
  IssueFilters,
  IssueRow,
  InfraNode,
  Node360,
  Page,
  Report,
  Subgraph,
  WhatIfResult,
  WorkOrder,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {
    super(detail);
    this.name = "ApiError";
  }

  /** The handler is not written yet, and says which track owns it. */
  get notImplemented(): boolean {
    return this.status === 501;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* a non-JSON error body is still an error */
    }
    throw new ApiError(response.status, detail);
  }

  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

function query(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      // FastAPI reads repeated keys as a list.
      for (const item of value) search.append(key, String(item));
    } else {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  health: () => request<Health>("/health"),

  profile: {
    get: () => request<DomainProfile>("/api/v1/config/profile"),
    switch: (key: string) =>
      request<DomainProfile>("/api/v1/config/profile", {
        method: "POST",
        body: JSON.stringify({ key }),
      }),
  },

  issues: {
    list: (filters: IssueFilters = {}) =>
      request<Page<IssueRow>>(`/api/v1/issues${query(filters as Record<string, unknown>)}`),
    get: (id: string) => request<IssueDetail>(`/api/v1/issues/${id}`),
    rootCauseVerdict: (id: string, verdict: "confirmed" | "rejected" | "edited", note?: string) =>
      request<IssueDetail>(`/api/v1/issues/${id}/root-cause`, {
        method: "POST",
        body: JSON.stringify({ verdict, note }),
      }),
  },

  nodes: {
    list: (params: { bbox?: string; type?: string; limit?: number } = {}) =>
      request<InfraNode[]>(`/api/v1/nodes${query(params)}`),
    get: (id: string) => request<Node360>(`/api/v1/nodes/${id}`),
    subgraph: (id: string, maxHops = 4) =>
      request<Subgraph>(`/api/v1/nodes/${id}/subgraph${query({ max_hops: maxHops })}`),
    whatIf: (nodeIds: string[]) =>
      request<WhatIfResult>("/api/v1/nodes/what-if", {
        method: "POST",
        body: JSON.stringify({ node_ids: nodeIds }),
      }),
  },

  reports: {
    mine: () => request<Report[]>("/api/v1/reports/mine"),
    precheck: (payload: { description: string; lat: number; lng: number }) =>
      request<import("./types").Report extends never ? never : PrecheckResult>(
        "/api/v1/reports/precheck",
        { method: "POST", body: JSON.stringify(payload) },
      ),
  },

  workOrders: {
    list: () => request<WorkOrder[]>("/api/v1/work-orders"),
  },
};

/** Both intake intercepts, returned before anything is filed. */
export interface PrecheckResult {
  project_match: {
    id: string;
    name: string;
    type: string;
    status: string;
    department_name: string | null;
    expected_completion: string | null;
    message: string;
  } | null;
  nearby_reports: Array<{
    id: string;
    reference: string;
    description: string;
    category: string | null;
    distance_m: number;
    age_hours: number;
    upvote_count: number;
    photo_url: string | null;
    similarity: number | null;
  }>;
  suggested_category: string | null;
  suggested_severity: string | null;
  classified_by: string | null;
}
