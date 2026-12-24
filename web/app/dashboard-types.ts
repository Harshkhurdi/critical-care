import type { Source } from "./dashboard-ui";
import type { TenderCounts } from "./tender-visibility";

export type Check = { name: string; status: string; detail: string };
export type Health = {
  status: "ready" | "degraded"; checks: Check[]; data_available?: boolean;
  worker_readiness?: "ready" | "unavailable"; scanning_readiness?: "ready" | "partial" | "unavailable";
  scheduler_ready?: boolean; scheduler_enabled?: boolean;
  source_access?: { registered: number; implemented: number; held_hosts: number; held_routes?: number; early_availability_known: boolean };
};
export type Dimension = {
  key: string; label: string; active?: number | null; candidates?: number | null;
  confirmed?: number | null; target_region_confirmed?: number | null;
};
export type Tender = {
  key?: string; id: string; title: string; source: string; published: string | null; deadline: string | null;
  url: string | null; region: string | null; category: string | null; status: string;
  buyer?: string | null; institution?: string | null; quantity?: number | null; checked?: string | null;
  listing_reference_only?: boolean; synthesized_title?: boolean; deadline_date?: string | null;
  reported_deadline_date?: string | null; buckets: string[]; verification_reasons: string[];
  submission_opens_at?: string | null; submission_closes_at?: string | null;
  submission_window_checked_at?: string | null; submission_window_url?: string | null;
  procurement_stage?: string | null;
  effective_procurement_status?: string; evaluated_at?: string; snapshot_token?: string;
  official_status?: string; official_status_observed_at?: string | null;
  primary_disposition?: string; active_gaps?: string[];
  status_freshness?: string; legal_holds?: string[]; recorded_region?: string | null;
  gte_reported_closing?: string | null;
  original_closing_under_review?: string | null;
  review_under?: string | null;
  equipment_verification: string; geography_verification: string; deadline_verification: string;
  confirmed_relevant?: boolean; recently_discovered?: boolean; recently_extended?: boolean;
  target_region_confirmed?: boolean;
  candidate_category_keys?: string[]; confirmed_category_keys?: string[]; region_keys?: string[];
  verified_equipment_regions?: Record<string, string[]>;
  regional_quantities?: { category_key: string; item: string; unit: string | null; by_region: Record<string, number> }[];
  material_review?: boolean; closing_24h?: boolean; closing_3?: boolean; closing_7?: boolean; closing_14?: boolean;
};
export type Counts = Partial<Record<"active" | "closing_24h" | "closing_3" | "closing_7" | "closing_14" | "review" |
  "newly_discovered" | "recently_extended" | "source_failures" | "captcha_required", number | null>>;
export type Scan = { status: string; detail?: string; updated_at?: string };
export type Overview = {
  counts: Counts; categories: Dimension[]; regions: Dimension[]; sources: Source[]; tenders?: Tender[];
  buckets: TenderCounts; confirmed_relevant?: number | null; target_region_confirmed?: number | null;
  scan?: Scan | null; scan_status?: string | null; status?: string; detail?: string;
  coverage?: {
    observed_sources: number; source_failures: number; captcha_required: number;
    newly_discovered: number; recently_extended: number;
    material_review?: number; last_successful_scan?: string | null; last_official_verification?: string | null;
    scan_schedule?: string;
  };
};
