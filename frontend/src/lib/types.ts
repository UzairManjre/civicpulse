/**
 * Types mirroring backend/app/api/v1/schemas.py.
 *
 * Hand-written rather than generated so they stay readable, but they are a
 * MIRROR: if a field here disagrees with the OpenAPI document at
 * docs/openapi.json, the document is right and this file is stale.
 *
 * No CRM vocabulary reaches the UI. A citizen files a Report; staff work an
 * Issue, which is one real-world problem evidenced by one or more Reports.
 */

export type Severity = "low" | "medium" | "high" | "critical";

export type IssueStatus =
  | "submitted"
  | "acknowledged"
  | "assigned"
  | "in_progress"
  | "resolved"
  | "verified"
  | "reopened";

export type SlaState = "ok" | "due_soon" | "breached" | "not_applicable";

export type NodeType =
  | "junction"
  | "road_segment"
  | "drain"
  | "water_main"
  | "power_feeder"
  | "transit_stop"
  | "streetlight"
  | "facility";

export type NodeHealth = "ok" | "degraded" | "faulted";

export type RootCauseVerdict = "pending" | "confirmed" | "rejected" | "edited";

export type Channel = "web" | "app" | "whatsapp" | "ivr" | "field";

export type ClassifiedBy = "llm" | "rules" | "human";

export interface Point {
  lat: number;
  lng: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface IssueRow {
  id: string;
  reference: string;
  title: string;
  category: string;
  status: IssueStatus;
  severity: Severity;
  report_count: number;
  upvote_count: number;
  priority_score: number;
  blast_radius: number;
  people_affected: number;
  downstream_nodes: number;
  priority_reason: string | null;
  sla_deadline: string | null;
  sla_state: SlaState;
  is_recurring: boolean;
  accountability_flag: boolean;
  node_name: string | null;
  ward_name: string | null;
  department_name: string | null;
  location: Point | null;
  first_seen_at: string | null;
}

/** One contributing term of the priority score, so it can be shown as
 *  arithmetic rather than as a number to be trusted. */
export interface PriorityTerm {
  key: string;
  label: string;
  value: number;
  weight: number;
  contribution: number;
}

export interface RootCause {
  summary: string | null;
  explanation: string | null;
  confidence: number | null;
  verdict: RootCauseVerdict;
  is_uncertain: boolean;
  implicated_node_id: string | null;
  implicated_node_name: string | null;
  reviewed_by: string | null;
  model: string | null;
}

export interface Report {
  id: string;
  reference: string;
  issue_id: string;
  description: string;
  category: string | null;
  severity: Severity | null;
  channel: Channel;
  photo_url: string | null;
  location: Point | null;
  location_label: string | null;
  upvote_count: number;
  classified_by: ClassifiedBy;
  ai_reasoning: string | null;
  photo_mismatch: boolean;
  created_at: string;
  issue_status: IssueStatus | null;
  issue_reference: string | null;
}

export interface TimelineEvent {
  id: string;
  verb: string;
  summary: string | null;
  actor_type: "user" | "system" | "ai";
  actor_name: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WorkOrder {
  id: string;
  reference: string;
  issue_id: string;
  issue_title: string | null;
  status: "open" | "in_progress" | "done" | "cancelled";
  instructions: string | null;
  drafted_by_ai: boolean;
  assignee_name: string | null;
  due_at: string | null;
  resolution_note: string | null;
  resolution_photo_url: string | null;
  resolved_at: string | null;
  location: Point | null;
}

export interface IssueDetail extends IssueRow {
  root_cause: RootCause | null;
  priority_terms: PriorityTerm[];
  reports: Report[];
  timeline: TimelineEvent[];
  work_orders: WorkOrder[];
  co_department_names: string[];
  assignee_name: string | null;
  resolved_at: string | null;
  verified_at: string | null;
}

export interface InfraNode {
  id: string;
  name: string;
  type: NodeType;
  criticality: number;
  population_served: number;
  ward_name: string | null;
  /** GeoJSON: Point for assets, LineString/MultiLineString for road runs. */
  geometry: GeoJSON.Geometry | Record<string, never>;
  open_issue_count: number;
  health: NodeHealth;
}

export interface Node360 extends InfraNode {
  attributes: Record<string, unknown>;
  open_issues: IssueRow[];
  resolved_issue_count: number;
  recurrence_count: number;
  is_recurring: boolean;
  blast_radius: number;
  people_affected: number;
  upstream: InfraNode[];
  downstream: InfraNode[];
  timeline: TimelineEvent[];
}

export interface GraphEdge {
  source_id: string;
  target_id: string;
  dependency_type: string;
  weight: number;
  note: string | null;
  /** Cumulative weight from the faulted node - drives line opacity. */
  propagated_weight: number | null;
  hop: number | null;
}

export interface Subgraph {
  origin_node_id: string;
  nodes: InfraNode[];
  edges: GraphEdge[];
  blast_radius: number;
  people_affected: number;
  downstream_nodes: number;
  explanation: string;
}

export interface WhatIfResult {
  baseline_score: number;
  projected_score: number;
  reduction: number;
  reduction_pct: number;
  issues_cleared: number;
  people_relieved: number;
  explanation: string;
}

export interface CategoryDef {
  key: string;
  label: string;
  department: string;
}

export interface StatusDef {
  key: IssueStatus;
  label: string;
  is_open: boolean;
}

/** The UI reads every user-facing label from here. Hardcoding a label breaks
 *  the urban_ward <-> campus switch, which is a demo feature. */
export interface DomainProfile {
  key: string;
  name: string;
  terminology: Record<string, string>;
  categories: CategoryDef[];
  statuses: StatusDef[];
  node_types: Array<{ key: string; label: string; criticality: number }>;
  available_profiles: string[];
}

export interface Health {
  status: string;
  database: { ok: boolean; detail: Record<string, unknown> | string };
  ollama: {
    ok: boolean;
    enabled: boolean;
    chat_model: string;
    chat_model_present: boolean;
    embed_model: string;
    embed_model_present: boolean;
    classification_mode: string;
  };
  domain_profile: string;
}

export interface IssueFilters {
  status?: IssueStatus[];
  category?: string[];
  severity?: Severity[];
  is_recurring?: boolean;
  q?: string;
  sort?: "priority" | "newest" | "oldest" | "sla";
  open_only?: boolean;
  limit?: number;
  offset?: number;
}
