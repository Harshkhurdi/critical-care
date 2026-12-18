"use client";

import {
  Activity, ArrowDown, ArrowUp, ArrowUpRight, Building2, CalendarClock,
  CircleCheck, CircleHelp, ClipboardCheck, Download, FileSearch, FileText,
  Gauge, HeartPulse, Layers3, LayoutGrid, MapPin, Menu, Monitor,
  Moon, Radar, RefreshCw, ScanLine, Search, Settings2, ShieldCheck, Sun, Syringe, TriangleAlert,
  X, Zap, type LucideIcon,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Badge, Empty, Panel, TextLink, count, keyOf, labelOf, numberFormat, safeSource, statusTone, type Source, type Tone } from "./dashboard-ui";
import { ScanMonitor, ScanTimeline, SourceRecovery, scanMode, useScanWorkspace } from "./scan-workspace";
import { ManualTenderImport, TenderEvidence } from "./tender-evidence";
import { ScanAssistance } from "./scan-assistance";
import { StorageSettings } from "./storage-settings";
import { TenderInsights } from "./tender-insights";
import { CoverageMatrix, SourceRequirements } from "./coverage-matrix";
import { AttachmentMonitor } from "./attachment-monitor";
import { ScanSchedule } from "./scan-schedule";
import { VerificationJobs } from "./verification-jobs";
import { TenderLifecycle, TenderReasons, TenderStatusTabs, defaultTenderSelection, readTenderSelection, tenderHref, tenderScopeLabel, verificationLabel, type TenderCounts, type TenderSelection } from "./tender-visibility";

type Check = { name: string; status: string; detail: string };
type Health = {
  status: "ready" | "degraded"; checks: Check[]; data_available?: boolean;
  worker_readiness?: "ready" | "unavailable"; scanning_readiness?: "ready" | "partial" | "unavailable";
  scheduler_ready?: boolean; scheduler_enabled?: boolean;
  source_access?: { registered: number; implemented: number; held_hosts: number; held_routes?: number; early_availability_known: boolean };
};
type Dimension = {
  key: string; label: string; active?: number | null; candidates?: number | null;
  confirmed?: number | null; target_region_confirmed?: number | null;
};
type Tender = {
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
type Counts = Partial<Record<"active" | "closing_24h" | "closing_3" | "closing_7" | "closing_14" | "review" |
  "newly_discovered" | "recently_extended" | "source_failures" | "captcha_required", number | null>>;
type Scan = { status: string; detail?: string; updated_at?: string };
type Overview = {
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
type NavLink = { key: string; label: string; icon: LucideIcon };
const navigation: NavLink[] = [
  { key: "overview", label: "Overview", icon: LayoutGrid },
  { key: "tenders", label: "Tenders", icon: FileText },
  { key: "scan-monitor", label: "Scan Monitor", icon: Radar },
  { key: "review-queue", label: "Review Queue", icon: ClipboardCheck },
  { key: "institutions", label: "Institutions", icon: Building2 },
  { key: "coverage", label: "Coverage & Recovery", icon: Layers3 },
  { key: "assistance", label: "Human Assistance", icon: CircleHelp },
  { key: "activity", label: "Activity", icon: Activity },
  { key: "insights", label: "Insights", icon: Gauge },
  { key: "settings", label: "Settings", icon: Settings2 },
];

const equipment = [
  { key: "ventilators", label: "Ventilators", icon: Activity },
  { key: "defibrillators", label: "Defibrillators", icon: Zap },
  { key: "patient_monitors", label: "Patient monitors", icon: Monitor },
  { key: "c_arms", label: "C-arm imaging", icon: ScanLine },
  { key: "pumps", label: "Syringe and infusion pumps", icon: Syringe },
];
const targetRegions = [
  { key: "punjab", label: "Punjab" },
  { key: "chandigarh", label: "Chandigarh" },
  { key: "himachal_pradesh", label: "Himachal Pradesh" },
  { key: "jammu_kashmir", label: "Jammu and Kashmir" },
  { key: "haryana", label: "Haryana" },
  { key: "uttarakhand", label: "Uttarakhand" },
];

const reviewStatuses = ["review", "pending_review", "needs_review", "unresolved", "unknown"];

const dateFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" });
const timeFormat = new Intl.DateTimeFormat("en-IN", { timeStyle: "medium", timeZone: "Asia/Kolkata" });
const deadlineFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const dateKeyFormat = new Intl.DateTimeFormat("sv-SE", { dateStyle: "short", timeZone: "Asia/Kolkata" });
const EMPTY_TENDERS: Tender[] = [];

function tenderStatus(value: string) {
  return reviewStatuses.includes(keyOf(value)) ? "Needs review" : labelOf(value);
}

function tenderIsListingOnly(tender: Tender) {
  return tender.listing_reference_only ?? (tender.id.startsWith("listing:") || (
    reviewStatuses.includes(keyOf(tender.status)) && tender.id.toLowerCase().endsWith(".pdf")
  ));
}

function formattedDate(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : dateFormat.format(date);
}

function deadlineDate(tender: Tender) {
  if (tender.deadline_verification === "conflicting") return null;
  if (tender.deadline_date) return tender.deadline_date;
  const close = tender.deadline ?? (tender.deadline_verification === "published_window" ? tender.submission_closes_at : null);
  if (!close) return null;
  const date = new Date(close);
  return Number.isNaN(date.getTime()) ? null : dateKeyFormat.format(date);
}

function displayedDeadline(tender: Tender) {
  if (tender.deadline_verification === "conflicting") return "Closing time under review";
  if (tender.deadline) {
    const date = new Date(tender.deadline);
    return Number.isNaN(date.getTime()) ? tender.deadline : `${deadlineFormat.format(date)} IST`;
  }
  if (tender.deadline_verification === "published_window" && tender.submission_closes_at) {
    return submissionTime(tender.submission_closes_at);
  }
  if (tender.deadline_date) return formattedDate(tender.deadline_date);
  if (tender.reported_deadline_date) return `${formattedDate(tender.reported_deadline_date)} (listed)`;
  return "Deadline unknown";
}

function submissionTime(value: string) {
  return `${deadlineFormat.format(new Date(value))} IST`;
}

function deadlineNote(tender: Tender) {
  if (tender.deadline_verification === "published_window") return "Published submission window";
  if (tender.deadline) return null;
  if (tender.deadline_date) return "Time unverified";
  if (tender.reported_deadline_date) return "Listed date pending verification";
  return null;
}

function daysRemaining(tender: Tender) {
  if (tender.effective_procurement_status && !["verified_active", "likely_active", "published_upcoming", "verified_upcoming"].includes(tender.effective_procurement_status)) return "—";
  const date = deadlineDate(tender);
  if (!date || !tender.evaluated_at) return "—";
  const days = Math.round((Date.parse(date) - Date.parse(dateKeyFormat.format(new Date(tender.evaluated_at)))) / 86_400_000);
  return Number.isNaN(days) ? "—" : String(days);
}

function Metric({ title, value, unavailable, icon: Icon, prominent = false, detail, to }: {
  title: string; value?: number | null; unavailable: string; icon: LucideIcon; prominent?: boolean; detail?: string; to: string;
}) {
  const Element = value == null ? "article" : "a";
  return (
    <Element href={value == null ? undefined : to} className={`metric ${prominent ? "metric-primary" : ""}`}>
      <div className="metric-top"><h2>{title}</h2><span className="metric-icon"><Icon size={17} strokeWidth={1.7} aria-hidden /></span></div>
      <div className="metric-value" aria-label={value == null ? unavailable : undefined}>{count(value)}</div>
      <p>{value == null ? unavailable : detail}</p>
    </Element>
  );
}

function Breakdown({ title, subtitle, rows, icon, destination, rowHref }: {
  title: string; subtitle: string; rows: (Dimension & { icon?: LucideIcon })[];
  icon?: LucideIcon; destination?: string; rowHref?: (row: Dimension) => string;
}) {
  const highest = Math.max(0, ...rows.map((row) => row.active ?? 0));
  return (
    <Panel title={title} subtitle={subtitle} action={destination ? <TextLink to={destination}>View tenders</TextLink> : null}>
      <ul className="breakdown">
        {rows.map((row) => {
          const Icon = row.icon ?? icon ?? MapPin;
          return (
            <li key={row.key}>
              <span className="row-icon"><Icon size={17} strokeWidth={1.65} aria-hidden /></span>
              <span className="dimension-label">{row.label}</span>
              {highest > 0 && row.active != null ? (
                <span className="dimension-track" aria-hidden>
                  <span style={{ width: `${100 * row.active / highest}%` }} />
                </span>
              ) : null}
              {rowHref && row.active != null ? <a className="dimension-count" href={rowHref(row)} aria-label={`${row.label}, ${count(row.active)} verified active tenders`}>{count(row.active)}</a> :
                <span className="dimension-count" aria-label={row.active == null ? "Count unavailable" : undefined}>{count(row.active)}</span>}
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function EquipmentBreakdown({ rows }: { rows: (Dimension & { icon: LucideIcon })[] }) {
  return <Panel title="Equipment groups" action={<TextLink to="tenders">View tenders</TextLink>}>
    <ul className="breakdown equipment-visibility">
      {rows.map(({ key, label, icon: Icon, candidates, confirmed, target_region_confirmed }) => <li key={key}>
        <span className="row-icon"><Icon size={17} strokeWidth={1.65} aria-hidden /></span>
        <span className="dimension-label">{label}</span>
        <div className="equipment-visibility-counts">
          {([["Candidates", candidates, undefined], ["Confirmed", confirmed, "confirmed"], ["Target delivery", target_region_confirmed, "target_region_confirmed"]] as const).map(([countLabel, value, scope]) =>
            value == null ? <span key={countLabel} aria-label={`${label} ${countLabel.toLowerCase()} count unavailable`}><strong>—</strong><small>{countLabel}</small></span> :
            <a key={countLabel} href={tenderHref({ bucket: "discovered", category: key, scope })} aria-label={`${label}, ${count(value)} ${countLabel === "Candidates" && value === 1 ? "candidate" : countLabel.toLowerCase()}`}><strong>{count(value)}</strong><small>{countLabel}</small></a>,
          )}
        </div>
      </li>)}
    </ul>
  </Panel>;
}

function SourceList({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return <Empty icon={Layers3} title="Source registry unavailable">Registry entries will appear when the local backend returns them.</Empty>;
  return (
    <ul className="source-list">
      {sources.map((source) => {
        const url = safeSource(source.url);
        return (
          <li key={source.key}>
            <span className="row-icon"><Building2 size={17} strokeWidth={1.65} aria-hidden /></span>
            <div className="source-info">
              {url ? <a href={url} target="_blank" rel="noreferrer">{source.name}<ArrowUpRight size={14} aria-hidden /></a> : <strong>{source.name}</strong>}
              {source.region ? <span>{labelOf(source.region)}</span> : null}
              {source.detail ? <p>{source.detail}</p> : null}
            </div>
            <Badge tone={statusTone[keyOf(source.status)]}>{labelOf(source.status)}</Badge>
          </li>
        );
      })}
    </ul>
  );
}

function SystemChecks({ health }: { health: Health | null }) {
  if (!health || (!health.checks.length && !health.worker_readiness)) {
    return <Empty icon={ShieldCheck} title="Readiness checks unavailable">Start the local application and select Refresh to check its services.</Empty>;
  }

  return (
    <ul className="checks">
      {health.scanning_readiness ? <li>
        <div><strong>Scanning</strong><p>{health.source_access?.early_availability_known ?
          `${count(health.source_access.implemented)} of ${count(health.source_access.registered)} sources implemented · ${count(health.source_access.held_hosts)} hosts on hold${health.source_access.held_routes == null ? "" : ` · ${count(health.source_access.held_routes)} routes on hold`}` :
          "Source availability has not been measured."}</p></div>
        <Badge tone={health.scanning_readiness === "ready" ? "ok" : "warn"}>{labelOf(health.scanning_readiness)}</Badge>
      </li> : null}
      {health.checks.map((check) => (
        <li key={check.name}>
          <div><strong>{labelOf(check.name)}</strong><p>{check.detail}</p></div>
          <Badge tone={statusTone[keyOf(check.status)]}>{labelOf(check.status)}</Badge>
        </li>
      ))}
    </ul>
  );
}

function downloadTenderExport(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function deliveryLabels(tender: Tender, categories: Dimension[], regions: Dimension[]) {
  return Object.entries(tender.verified_equipment_regions ?? {}).flatMap(([categoryKey, destinations]) => {
    const equipment = categories.find((category) => category.key === categoryKey)?.label ?? labelOf(categoryKey);
    return destinations.map((key) => {
      const region = regions.find((entry) => entry.key === key)?.label ?? labelOf(key);
      const lines = tender.regional_quantities?.filter((line) =>
        line.category_key === categoryKey && line.by_region[key] != null) ?? [];
      const quantities = lines.map((line) => `${line.by_region[key]} ${line.unit ?? ""}`.trim());
      return `${equipment} → ${region}${quantities.length ? ` (${quantities.join(", ")})` : ""}`;
    });
  });
}

function TenderDetails({ tender, categories, regions, onClose, onChanged, onOpenPrimary }: {
  tender: Tender; categories: Dimension[]; regions: Dimension[]; onClose: () => void; onChanged: () => void; onOpenPrimary?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const url = safeSource(tender.url);
  const submissionSource = safeSource(tender.submission_window_url ?? null);
  const details = [
    [tenderIsListingOnly(tender) ? "Provisional listing reference" : "Tender ID", tender.id], ["Equipment", tender.category], ["Buyer", tender.buyer],
    ["Institution", tender.institution], ["Equipment delivery", deliveryLabels(tender, categories, regions).join(" · ") || "Region unverified"],
    ...(tender.recorded_region && tender.recorded_region !== tender.region ? [["Recorded regions for all items", tender.recorded_region]] : []),
    ["Total quantity", tender.quantity ?? "Quantity unknown"],
    ["Published", tender.published ? formattedDate(tender.published) : "Publication date unknown"], ["Deadline", displayedDeadline(tender)],
    ...(tender.effective_procurement_status ? [["Procurement status", labelOf(tender.effective_procurement_status)]] : []),
    ...(tender.procurement_stage && tender.procurement_stage !== labelOf(tender.effective_procurement_status ?? "") ? [["Procurement stage", tender.procurement_stage]] : []),
    ["Verification status", tenderStatus(tender.status)],
    ["Last observed official status", tender.official_status ? labelOf(tender.official_status) : null],
    ["Official status observed", tender.official_status_observed_at ? submissionTime(tender.official_status_observed_at) : null],
    ["Status freshness", tender.status_freshness ? labelOf(tender.status_freshness) : null],
    ["Legal holds", tender.legal_holds ? tender.legal_holds.map(labelOf).join(", ") || "None recorded" : null],
    ["Evaluated at", tender.evaluated_at ? submissionTime(tender.evaluated_at) : null],
    ...(tender.gte_reported_closing ? [["GTE listing closing time", tender.gte_reported_closing]] : []),
    ...(tender.original_closing_under_review ? [["Document closing under review",
      /^\d{4}-\d{2}-\d{2}$/.test(tender.original_closing_under_review)
        ? formattedDate(tender.original_closing_under_review)
        : submissionTime(tender.original_closing_under_review)]] : []),
    ...(tender.submission_opens_at && tender.submission_closes_at ? [
      ["Published submission opens", submissionTime(tender.submission_opens_at)],
      ["Published submission closes", submissionTime(tender.submission_closes_at)],
      ["Submission window checked", tender.submission_window_checked_at ? submissionTime(tender.submission_window_checked_at) : null],
    ] : []),
    ["Equipment verification", verificationLabel(tender.equipment_verification)],
    ["Delivery region verification", verificationLabel(tender.geography_verification)],
    ["Deadline verification", verificationLabel(tender.deadline_verification)],
    ["Source", tender.source], ["Last checked", tender.checked ? formattedDate(tender.checked) : "Pending official check"],
  ];
  return (
    <dialog ref={dialog} className="tender-dialog" onCancel={onClose} aria-labelledby="tender-detail-title">
      <header><h2 id="tender-detail-title">{tender.title}</h2><button className="icon-button" type="button" aria-label="Close tender details" onClick={onClose}><X size={19} /></button></header>
      <TenderLifecycle buckets={tender.buckets} effective={tender.effective_procurement_status} />
      {tender.synthesized_title ? <p className="tender-context">Short label generated from the official listing.</p> : null}
      {deadlineNote(tender) ? <p className="tender-context">{deadlineNote(tender)}</p> : null}
      <dl>{details.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? "Unknown"}</dd></div>)}</dl>
      {submissionSource ? <a className="text-link" href={submissionSource}
        target="_blank" rel="noreferrer">Official submission window</a> : null}
      <TenderReasons reasons={tender.verification_reasons} />
      {onOpenPrimary ? <button className="button" type="button" onClick={onOpenPrimary}>Open primary review</button> : null}
      {tender.id === "GEM/2026/B/8005002" && tender.material_review && !tender.review_under ? <section className="tender-reasons-section">
        <h3>Questions awaiting buyer clarification</h3>
        <ul className="tender-reasons">
          <li>Does the revised ATC page 1 require a maximum flow of 1,200 mL/h, or must the pump also satisfy the GeM catalog values of 1,500 or 2,000 mL/h or higher? Confirm how clause 7 applies to bolus flow.</li>
          <li>Should the CAMC quote follow the revised 3–5% range in clause 16 of the ATC, including GST?</li>
        </ul>
        <a className="text-link" href="https://aiimsrishikesh.edu.in/images/upload_documents/GeM-Bidding-Corr-9856752-3.pdf" target="_blank" rel="noreferrer">Official 4 November corrigendum</a>
      </section> : null}
      {url ? <a className="text-link" href={url} target="_blank" rel="noreferrer">Open official notice <ArrowUpRight size={15} /></a> : null}
      {tender.key ? <TenderEvidence tenderId={tender.key} regions={regions} key={tender.key} onChanged={onChanged} /> : null}
    </dialog>
  );
}

const pageSize = 12;
const tableFields = [
  ["title", "Tender title"], ["category", "Equipment"], ["id", "ID / listing reference"], ["buyer", "Buyer"],
  ["institution", "Institution"], ["region", "Region"], ["quantity", "Total quantity"], ["published", "Published"],
  ["deadline", "Deadline"], ["remaining", "Days left"], ["effective_procurement_status", "Procurement status"],
  ["status", "Verification"], ["source", "Source"], ["checked", "Last checked"],
] as const;
type TableSort = (typeof tableFields)[number][0];
const tenderFilterSelects = [
  ["region", "Region"], ["source", "Source"], ["buyer", "Buyer"],
  ["institution", "Institution"], ["effective_procurement_status", "Procurement status"], ["status", "Verification status"],
] as const;
type TenderFilters = {
  query: string; exactReference: boolean; categories: string[];
  region: string; source: string; buyer: string; institution: string; status: string; effective_procurement_status: string;
  deadlineFrom: string; deadlineTo: string;
};
type TenderSort = { key: TableSort; reverse: boolean };
type SavedTenderView = { name: string; filters: TenderFilters; sort: TenderSort; tenderHash?: string };
const defaultFilters: TenderFilters = {
  query: "", exactReference: false, categories: [], region: "", source: "",
  buyer: "", institution: "", status: "", effective_procurement_status: "", deadlineFrom: "", deadlineTo: "",
};
const defaultSort: TenderSort = { key: "deadline", reverse: false };
const exportRowLimit = 10_000;

function savedViewsFromStorage(key: string): SavedTenderView[] {
  try {
    const saved: unknown = JSON.parse(window.localStorage.getItem(key) ?? "[]");
    if (!Array.isArray(saved)) return [];
    return saved.map((entry) => entry?.filters ? {
      ...entry, filters: { effective_procurement_status: "", ...entry.filters },
    } : entry).filter((entry) => typeof entry?.name === "string" && entry.name &&
      (entry.tenderHash === undefined || typeof entry.tenderHash === "string") &&
      entry.filters && Object.entries(defaultFilters).every(([field, initial]) =>
        Array.isArray(initial) ? Array.isArray(entry.filters[field]) && entry.filters[field].every((value: unknown) => typeof value === "string") :
          typeof entry.filters[field] === typeof initial) &&
      typeof entry.sort?.reverse === "boolean" && tableFields.some(([field]) => field === entry.sort.key));
  } catch {
    return [];
  }
}

function splitValues(value?: string | null) {
  return value?.split(", ").filter(Boolean) ?? [];
}

function useTenderSearch(query: string, exact: boolean) {
  const [result, setResult] = useState<{ query: string; ids: Set<string> } | null>(null);
  useEffect(() => {
    if (!query || exact) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(`/backend/tenders/search?q=${encodeURIComponent(query)}`, {
          cache: "no-store", signal: controller.signal,
        });
        if (!response.ok) return;
        const data: { ids: string[] } = await response.json();
        if (!controller.signal.aborted) setResult({ query, ids: new Set(data.ids) });
      } catch {
        // Local matching remains available while PostgreSQL search is unavailable.
      }
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query, exact]);
  return !exact && result?.query === query ? result.ids : null;
}

type RegisterState = "loading" | "unavailable" | "stale" | "ready";

function selectionMatches(tender: Tender, selection: TenderSelection) {
  if (!tender.buckets.includes(selection.bucket)) return false;
  const { category, region, scope } = selection;
  if (region || selection.bucket === "verified_active" || selection.bucket === "verified_upcoming" || scope === "target_region_confirmed") {
    if (!Object.entries(tender.verified_equipment_regions ?? {}).some(([key, destinations]) =>
      (!category || key === category) && (region ? destinations.includes(region) : destinations.length > 0))) return false;
  } else {
    if (category && !(scope === "confirmed" ? tender.confirmed_category_keys : tender.candidate_category_keys)?.includes(category)) return false;
  }
  if (scope === "confirmed") return Boolean(tender.confirmed_relevant);
  if (scope) return Boolean(tender[scope]);
  return true;
}

function RegisterEmpty({ state, filtered, reviewOnly, selection, discovered, awaiting, scanStatus, scanUnavailable, hasSourceIssues, onClear, onRefresh }: {
  state: RegisterState; filtered: boolean; reviewOnly: boolean; selection: TenderSelection; discovered?: number | null;
  awaiting?: number | null; scanStatus: string | null; scanUnavailable: boolean; hasSourceIssues: boolean;
  onClear: () => void; onRefresh: () => void;
}) {
  if (state === "loading") return <Empty title="Loading tender records">Reading the local register.</Empty>;
  if (state === "unavailable" || state === "stale") return <Empty title="Tender data unavailable">
    The local API could not return current tender records. Check the backend and database readiness.
    <span className="tender-empty-action"><button type="button" className="button" onClick={onRefresh}>Retry loading tenders</button></span>
  </Empty>;
  if (filtered) return <Empty title="No matching tenders">Change your search or clear the current filters.
    <span className="tender-empty-action"><button type="button" className="button" onClick={onClear}>Clear tender filters</button></span>
  </Empty>;
  if (reviewOnly) return <Empty title="No stored review candidates">Open the tender register to inspect all discovered candidates.
    <span className="tender-empty-action"><TextLink to="tenders">All Discovered</TextLink></span>
  </Empty>;
  if (selection.bucket === "verified_active" && (awaiting ?? 0) > 0) return <Empty title="Candidates await verification">
    No verified active tenders were found in the checked scope. Open the candidates to see which requirements remain.
    <span className="tender-empty-action"><TextLink to={tenderHref({ bucket: "awaiting_verification" }).slice(1)}>Awaiting Verification</TextLink></span>
    {hasSourceIssues ? <span className="tender-empty-action"><TextLink to="coverage">Check source access and recovery</TextLink></span> : null}
  </Empty>;
  if (scanStatus && ["queued", "running", "retrying", "pausing", "cancelling"].includes(keyOf(scanStatus))) return <Empty title="A scan is in progress">
    Candidates appear as the scanner saves results.
    <span className="tender-empty-action"><TextLink to="scan-monitor">Open Scan Monitor</TextLink></span>
  </Empty>;
  if (hasSourceIssues) return <Empty title="Some sources could not be checked">
    No tenders match this status in the available source results. Review access blocks and retryable failures.
    <span className="tender-empty-action"><TextLink to="coverage">Open Coverage &amp; Recovery</TextLink></span>
  </Empty>;
  if (!discovered && !scanStatus) return <Empty title={scanUnavailable ? "Scan status unavailable" : "No scan has been run"}>
    {scanUnavailable ? "Check the Scan Monitor for current access to scan history." : "Start a scan to discover candidates from official sources."}
    <span className="tender-empty-action"><TextLink to="scan-monitor">Open Scan Monitor</TextLink></span>
  </Empty>;
  if (selection.bucket === "verified_active") return <Empty title="No qualifying verified active tenders">
    The checked scope has no tenders with sufficient evidence of current active procurement.
    <span className="tender-empty-action"><TextLink to="tenders">All Discovered</TextLink></span>
  </Empty>;
  return <Empty title={selection.bucket === "discovered" ? "No candidates found in the checked scope" : "No tenders with this status"}>
    Inspect the latest scan to see which sources and pages were checked.
    <span className="tender-empty-action"><TextLink to="scan-monitor">Open Scan Monitor</TextLink></span>
  </Empty>;
}

function TenderTable({ tenders, categories, regions, state, counts, selection, scanStatus, scanUnavailable, hasSourceIssues, reviewOnly = false, onChanged }: {
  tenders: Tender[]; categories: Dimension[]; regions: Dimension[]; state: RegisterState;
  counts: TenderCounts; selection: TenderSelection; scanStatus: string | null; scanUnavailable: boolean; hasSourceIssues: boolean;
  reviewOnly?: boolean; onChanged: () => void;
}) {
  const [filters, setFilters] = useState(defaultFilters);
  const [sort, setSort] = useState(defaultSort);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Tender | null>(null);
  const [views, setViews] = useState<SavedTenderView[]>([]);
  const [viewName, setViewName] = useState("");
  const [selectedView, setSelectedView] = useState("");
  const [viewMessage, setViewMessage] = useState("");
  const [exporting, setExporting] = useState<"csv" | "xlsx" | null>(null);
  const [exportError, setExportError] = useState("");
  const storageKey = reviewOnly ? "criticalcare-review-views-v1" : "criticalcare-tender-views-v1";
  useEffect(() => { setViews(savedViewsFromStorage(storageKey)); }, [storageKey]);
  const currentHash = tenderHref(selection);
  useEffect(() => { setPage(0); }, [currentHash]);
  const scopeLabel = tenderScopeLabel(selection,
    selection.category && (categories.find((category) => category.key === selection.category)?.label ?? labelOf(selection.category)),
    selection.region && (regions.find((region) => region.key === selection.region)?.label ?? labelOf(selection.region)));

  const search = filters.query.toLowerCase().trim();
  const terms = search ? search.split(/\s+/) : [];
  const searchMatches = useTenderSearch(search, filters.exactReference);
  const selectedTenders = reviewOnly ? tenders : tenders.filter((tender) => selectionMatches(tender, selection));
  const optionValues = (key: (typeof tenderFilterSelects)[number][0] | "category") => {
    const chosen = key === "category" ? filters.categories : [filters[key]];
    const observed = selectedTenders.flatMap((row) => {
      if (key === "category" || key === "region") return splitValues(row[key]);
      const value = row[key];
      return value ? [value] : [];
    });
    return [...new Set([...observed, ...chosen])].filter(Boolean).sort((a, b) => a.localeCompare(b, "en-IN"));
  };
  const field = (tender: Tender, key: TableSort) => key === "remaining" || key === "deadline" ? deadlineDate(tender) : tender[key];
  const filtered = selectedTenders.filter((tender) => {
    if (filters.exactReference && search && tender.id.toLowerCase() !== search) return false;
    if (filters.categories.length && !splitValues(tender.category).some((value) => filters.categories.includes(value))) return false;
    const requiresDelivery = filters.region || selection.region || selection.scope === "target_region_confirmed" ||
      selection.bucket === "verified_active" || selection.bucket === "verified_upcoming";
    if (requiresDelivery && !Object.entries(tender.verified_equipment_regions ?? {}).some(([key, destinations]) => {
      const category = categories.find((entry) => entry.key === key);
      if (selection.category && selection.category !== key) return false;
      if (filters.categories.length && (!category || !filters.categories.includes(category.label))) return false;
      return destinations.some((regionKey) =>
        (!selection.region || selection.region === regionKey) &&
        (!filters.region || regions.some((entry) => entry.key === regionKey && entry.label === filters.region)));
    })) return false;
    if (tenderFilterSelects.some(([key]) => key !== "region" && filters[key] && filters[key] !== tender[key])) return false;
    if (filters.deadlineFrom || filters.deadlineTo) {
      const date = deadlineDate(tender);
      if (!date || (filters.deadlineFrom && date < filters.deadlineFrom) || (filters.deadlineTo && date > filters.deadlineTo)) return false;
    }
    if (filters.exactReference || !search || (tender.key && searchMatches?.has(tender.key))) return true;
    const searchable = [tender.title, tender.id, tender.source, tender.buyer, tender.institution, tender.category, tender.region].filter(Boolean).join(" ").toLowerCase();
    return terms.every((term) => searchable.includes(term));
  }).sort((left, right) => {
    const a = field(left, sort.key);
    const b = field(right, sort.key);
    if (a == null || b == null) return a == null ? (b == null ? 0 : 1) : -1;
    const direction = sort.reverse ? -1 : 1;
    return direction * String(a).localeCompare(String(b), "en-IN", { numeric: true });
  });
  const pageCount = Math.ceil(filtered.length / pageSize);
  const current = Math.min(page, Math.max(0, pageCount - 1));
  const hasAllKeys = filtered.every((tender) => Boolean(tender.key));
  const exportBlocked = filtered.length > exportRowLimit || !hasAllKeys;
  const hasFilters = Object.entries(filters).some(([name, value]) =>
    Array.isArray(value) ? value.length > 0 : value !== defaultFilters[name as keyof TenderFilters],
  );

  function clearFilters() {
    setFilters(defaultFilters);
    setSelectedView("");
    setPage(0);
    if (!reviewOnly && scopeLabel) window.location.hash = tenderHref({ bucket: selection.bucket });
  }

  function updateFilters(values: Partial<TenderFilters>) {
    setFilters((previous) => ({ ...previous, ...values }));
    setPage(0);
    setSelectedView("");
  }

  function persistViews(next: SavedTenderView[]) {
    setViews(next);
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(next));
      return true;
    } catch {
      return false;
    }
  }

  function saveView() {
    const name = viewName.trim();
    if (!name) return;
    if (views.some((entry) => entry.name.toLowerCase() === name.toLowerCase())) {
      setViewMessage("Choose a different name for this view.");
      return;
    }
    const saved = persistViews([...views, { name, filters, sort, ...(reviewOnly ? {} : { tenderHash: currentHash }) }]);
    setSelectedView(name);
    setViewName("");
    setViewMessage(saved ? "View saved." : "View saved for this page session.");
  }

  function applyView(name: string) {
    setSelectedView(name);
    setViewMessage("");
    const view = views.find((entry) => entry.name === name);
    if (!view) return;
    setFilters(view.filters);
    setSort(view.sort);
    setPage(0);
    if (!reviewOnly) window.location.hash = view.tenderHash?.startsWith("#tenders?") ? view.tenderHash : "#tenders";
  }

  async function exportRegister(format: "csv" | "xlsx") {
    if (exporting || !filtered.length || exportBlocked) return;
    setExporting(format);
    setExportError("");
    try {
      const snapshot = filtered.every((tender) => tender.snapshot_token && tender.evaluated_at) ? {
        evaluated_at: filtered[0].evaluated_at,
        snapshot_tokens: Object.fromEntries(filtered.map((tender) => [tender.key, tender.snapshot_token])),
      } : {};
      const response = await fetch("/backend/tenders/export", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: filtered.map((tender) => tender.key), format, ...snapshot }),
        signal: AbortSignal.timeout(30_000),
      });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(typeof error?.detail === "string" ? error.detail : `The export API returned HTTP ${response.status}.`);
      }
      downloadTenderExport(await response.blob(), `criticalcare-tenders.${format}`);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "The export could not be downloaded.");
    } finally {
      setExporting(null);
    }
  }

  return (
    <Panel title={reviewOnly ? "Review candidates" : "Tender register"} action={
      <div className="tender-export-actions">
        <button className="button" type="button" disabled={!filtered.length || !!exporting || exportBlocked} onClick={() => void exportRegister("csv")}><Download size={16} aria-hidden />{exporting === "csv" ? "Preparing CSV…" : "Export CSV"}</button>
        <button className="button" type="button" disabled={!filtered.length || !!exporting || exportBlocked} onClick={() => void exportRegister("xlsx")}><Download size={16} aria-hidden />{exporting === "xlsx" ? "Preparing Excel…" : "Export Excel"}</button>
      </div>
    }>
      {reviewOnly ? <ManualTenderImport onImported={onChanged} /> : null}
      {!reviewOnly ? <TenderStatusTabs selection={selection} counts={counts} /> : null}
      <div id={reviewOnly ? undefined : "tender-tab-results"} role={reviewOnly ? undefined : "tabpanel"} aria-labelledby={reviewOnly ? undefined : `tender-tab-${selection.bucket}`}>
      {!reviewOnly && scopeLabel ? <div className="tender-scope">
        <strong>{scopeLabel}</strong><TextLink to={tenderHref({ bucket: selection.bucket }).slice(1)}>Clear overview selection</TextLink>
      </div> : null}
      <div className="table-tools">
        <label className="search-field"><Search size={17} aria-hidden /> <input value={filters.query} maxLength={240} placeholder="Search tenders or IDs" aria-label="Search tenders or IDs" onChange={(event) => updateFilters({ query: event.target.value })} /></label>
        <label className="tender-filter-check"><input type="checkbox" checked={filters.exactReference} onChange={(event) => updateFilters({ exactReference: event.target.checked })} />Exact reference</label>
        <button type="button" className="button" onClick={clearFilters}>Clear filters</button>
      </div>
      <details className="tender-controls">
        <summary>Filters{filters.categories.length ? ` · ${filters.categories.length} equipment groups` : ""}</summary>
        <div className="tender-filters">
          <fieldset className="tender-category-filter"><legend>Equipment groups</legend>
            {optionValues("category").length ? optionValues("category").map((category) => (
              <label className="tender-filter-check" key={category}><input type="checkbox" checked={filters.categories.includes(category)} onChange={(event) =>
                updateFilters({ categories: event.target.checked ? [...filters.categories, category] : filters.categories.filter((value) => value !== category) })} />{labelOf(category)}</label>
            )) : <p>No equipment groups recorded.</p>}
          </fieldset>
          <div className="tender-filter-grid">
            {tenderFilterSelects.map(([key, label]) => <label key={key}>{label}
              <select value={filters[key]} onChange={(event) => updateFilters({ [key]: event.target.value })}>
                <option value="">Any</option>
                {optionValues(key).map((option) => <option key={option} value={option}>{key === "status" ? tenderStatus(option) : key === "effective_procurement_status" ? labelOf(option) : option}</option>)}
              </select>
            </label>)}
            <label>Deadline from (IST)<input type="date" value={filters.deadlineFrom} max={filters.deadlineTo || undefined} onChange={(event) => updateFilters({ deadlineFrom: event.target.value })} /></label>
            <label>Deadline to (IST)<input type="date" value={filters.deadlineTo} min={filters.deadlineFrom || undefined} onChange={(event) => updateFilters({ deadlineTo: event.target.value })} /></label>
          </div>
        </div>
      </details>
      <details className="tender-controls">
        <summary>Saved views{selectedView ? ` · ${selectedView}` : ""}</summary>
        <div className="tender-views">
          <select aria-label="Saved view" value={selectedView} onChange={(event) => applyView(event.target.value)}>
            <option value="">Choose a view</option>
            {views.map((view) => <option key={view.name} value={view.name}>{view.name}</option>)}
          </select>
          <button type="button" className="button" disabled={!selectedView} onClick={() => {
            const saved = persistViews(views.filter((entry) => entry.name !== selectedView));
            setSelectedView("");
            setViewMessage(saved ? "View removed." : "View removed for this page session.");
          }}>Remove view</button>
          <input aria-label="New view name" placeholder="New view name" maxLength={80} value={viewName} onChange={(event) => { setViewName(event.target.value); setViewMessage(""); }} />
          <button type="button" className="button" disabled={!viewName.trim()} onClick={saveView}>Save current view</button>
          {viewMessage ? <p role="status">{viewMessage}</p> : null}
        </div>
      </details>
      {exportError ? <p className="tender-table-message" role="alert">{exportError}</p> : null}
      {exportBlocked ? <p className="tender-table-message">{hasAllKeys ? "Filter to 10,000 or fewer tenders to export." : "Export requires a stored record identifier for every result."}</p> : null}
      {filtered.length === 0 ? <RegisterEmpty state={state} filtered={hasFilters || Boolean(scopeLabel && !reviewOnly)} reviewOnly={reviewOnly}
        selection={selection} discovered={counts.discovered} awaiting={counts.awaiting_verification} scanStatus={scanStatus}
        scanUnavailable={scanUnavailable} hasSourceIssues={hasSourceIssues} onClear={clearFilters} onRefresh={onChanged} /> : (
        <>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Tender table">
            <table>
              <thead><tr>{tableFields.map(([key, label]) => <th key={key} scope="col" aria-sort={sort.key === key ? (sort.reverse ? "descending" : "ascending") : "none"}>
                <button type="button" onClick={() => { setSort({ key, reverse: sort.key === key && !sort.reverse }); setSelectedView(""); setPage(0); }}>
                  {label}{sort.key === key ? (sort.reverse ? <ArrowDown size={12} /> : <ArrowUp size={12} />) : null}
                </button>
              </th>)}</tr></thead>
              <tbody>{filtered.slice(current * pageSize, (current + 1) * pageSize).map((tender) => (
                <tr key={tender.key ?? `${tender.source}:${tender.id}`}>
                  <td><button className="table-title" type="button" onClick={() => setSelected(tender)}>{tender.title}</button>
                    {tender.synthesized_title ? <small className="tender-context">Generated listing label</small> : null}</td>
                  <td>{tender.category ? labelOf(tender.category) : "Equipment unknown"}<small className="tender-context">{verificationLabel(tender.equipment_verification)}</small></td>
                  <td>{tender.id}{tenderIsListingOnly(tender) ? <small className="tender-context">Provisional listing reference</small> : null}</td><td>{tender.buyer ?? "Buyer unknown"}</td>
                  <td>{tender.institution ?? "Institution unknown"}</td><td>{deliveryLabels(tender, categories, regions).join(" · ") || "Region unknown"}<small className="tender-context">{verificationLabel(tender.geography_verification)}</small></td><td>{tender.quantity ?? "Quantity unknown"}</td>
                  <td>{tender.published ? formattedDate(tender.published) : "Publication date unknown"}</td><td>{displayedDeadline(tender)}
                    {tender.submission_opens_at && (tender.buckets.includes("verified_upcoming") || tender.buckets.includes("published_upcoming")) ?
                      <small className="tender-context">Submissions open {submissionTime(tender.submission_opens_at)}{tender.submission_closes_at ?
                        ` · Published close ${submissionTime(tender.submission_closes_at)}` : ""}</small> : null}
                    {deadlineNote(tender) ? <small className="tender-context">{deadlineNote(tender)}</small> : null}</td><td>{daysRemaining(tender)}</td>
                  <td><TenderLifecycle buckets={tender.buckets} effective={tender.effective_procurement_status} /></td>
                  <td className="tender-verification-cell">{tenderStatus(tender.status)}<TenderReasons reasons={tender.verification_reasons} compact /></td>
                  <td>{tender.source}{safeSource(tender.url) ? <a className="text-link tender-official-link" href={safeSource(tender.url) ?? undefined} target="_blank" rel="noreferrer" aria-label={`Open official notice for ${tender.id}`}>Official notice <ArrowUpRight size={13} aria-hidden /></a> : <small className="tender-context">Official URL unavailable</small>}</td>
                  <td>{tender.checked ? formattedDate(tender.checked) : "Pending official check"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <footer className="table-pagination">
            <span>{numberFormat.format(filtered.length)} results · Page {current + 1} of {pageCount}</span>
            <div><button type="button" className="button" disabled={!current} onClick={() => setPage(current - 1)}>Previous</button>
              <button type="button" className="button" disabled={current + 1 >= pageCount} onClick={() => setPage(current + 1)}>Next</button></div>
          </footer>
        </>
      )}
      </div>
      {selected ? <TenderDetails tender={(selected.key && tenders.find((tender) => tender.key === selected.key)) || selected} categories={categories} regions={regions} onClose={() => setSelected(null)} onChanged={onChanged}
        onOpenPrimary={selected.review_under ? () => {
          const primary = tenders.find((tender) => tender.key === selected.review_under);
          if (primary) setSelected(primary);
        } : undefined} /> : null}
    </Panel>
  );
}

function currentRoute(hash: string) {
  const [requested, query = ""] = hash.slice(1).split("?", 2);
  const view = navigation.some((item) => item.key === requested) ? requested : "overview";
  return { view, selection: view === "tenders" ? readTenderSelection(query) : defaultTenderSelection };
}

async function readEndpoint<T>(endpoint: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/backend/${endpoint}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`${endpoint} returned HTTP ${response.status}`);
  return await response.json() as T;
}

async function readOverview(signal: AbortSignal) {
  const overview = await readEndpoint<Overview>("overview", signal);
  if (!overview?.counts || !Array.isArray(overview.tenders) || !Array.isArray(overview.categories) ||
      !Array.isArray(overview.regions) || !Array.isArray(overview.sources) || typeof overview.buckets?.discovered !== "number" ||
      overview.tenders.some((tender) => !Array.isArray(tender?.buckets) || !Array.isArray(tender.verification_reasons))) {
    throw new Error("The local overview did not return the tender register.");
  }
  return overview;
}

function Institutions({ tenders }: { tenders: Tender[] }) {
  const [search, setSearch] = useState("");
  const institutions = new Map<string, { name: string; region: string | null; active: number }>();
  for (const tender of tenders) {
    if (!tender.institution) continue;
    const key = tender.institution.toLowerCase();
    const existing = institutions.get(key);
    const isActive = tender.buckets.includes("verified_active");
    if (existing) existing.active += Number(isActive);
    else institutions.set(key, { name: tender.institution, region: tender.region, active: Number(isActive) });
  }
  const shortlist = [...institutions.values()].filter((entry) =>
    `${entry.name} ${entry.region ?? ""}`.toLowerCase().includes(search.toLowerCase().trim()),
  );
  return (
    <Panel title="Institution directory" subtitle="Institutions identified in stored tender records.">
      <div className="table-tools"><label className="search-field"><Search size={17} aria-hidden /><input aria-label="Search institutions" placeholder="Search institutions" value={search} onChange={(event) => setSearch(event.target.value)} /></label></div>
      {shortlist.length ? <ul className="checks">{shortlist.map((entry) => (
        <li key={entry.name}><div><strong>{entry.name}</strong><p>{entry.region ? labelOf(entry.region) : "Region unavailable"}</p></div><span>{entry.active} active</span></li>
      ))}</ul> : <Empty icon={Building2} title={institutions.size ? "No matching institutions" : "No institution profiles available"}>Institution coverage depends on the buyer and delivery records collected so far.</Empty>}
    </Panel>
  );
}

function DashboardOverview({ overview, health, scan, categories, regions, observedSources, failures, captcha, unavailable }: {
  overview: Overview | null; health: Health | null; scan: Scan | null; categories: (Dimension & { icon: LucideIcon })[];
  regions: Dimension[]; observedSources: number | null; failures?: number | null; captcha?: number | null; unavailable: string;
}) {
  const counts = overview?.counts;
  const buckets = overview?.buckets;
  return (
    <>
      <div className="metric-grid">
        <Metric title="Verified active" value={buckets?.verified_active} icon={ShieldCheck} prominent unavailable={unavailable} detail="Equipment, region and active status verified" to={tenderHref({ bucket: "verified_active" })} />
        <Metric title="Confirmed target delivery" value={overview?.target_region_confirmed} icon={MapPin} unavailable={unavailable} detail="Confirmed equipment linked to a target location" to={tenderHref({ bucket: "discovered", scope: "target_region_confirmed" })} />
        <Metric title="Confirmed equipment" value={overview?.confirmed_relevant} detail="Purchase confirmed in official evidence" icon={CircleCheck} unavailable={unavailable} to={tenderHref({ bucket: "discovered", scope: "confirmed" })} />
        <Metric title="Likely active" value={buckets?.likely_active} icon={CalendarClock} unavailable={unavailable} detail="Current listing evidence, verification pending" to={tenderHref({ bucket: "likely_active" })} />
        <Metric title="Awaiting verification" value={buckets?.awaiting_verification} icon={ClipboardCheck} unavailable={unavailable} detail="Unresolved official evidence" to={tenderHref({ bucket: "awaiting_verification" })} />
        <Metric title="Deadline unknown" value={buckets?.deadline_unknown} detail="No verified closing date" icon={CircleHelp} unavailable={unavailable} to={tenderHref({ bucket: "deadline_unknown" })} />
        <Metric title="Discovered candidates" value={buckets?.discovered} icon={FileText} unavailable={unavailable} detail="Unique tender records" to={tenderHref(defaultTenderSelection)} />
        <Metric title="Recently discovered" value={overview?.coverage?.newly_discovered} icon={FileSearch} unavailable={unavailable} detail="Past seven days" to={tenderHref({ bucket: "discovered", scope: "recently_discovered" })} />
        <Metric title="Expired" value={buckets?.expired} icon={CalendarClock} unavailable={unavailable} detail="Submission window has closed" to={tenderHref({ bucket: "expired" })} />
      </div>

      <div className="scan-strip">
        <span className="scan-icon"><Radar size={20} strokeWidth={1.65} aria-hidden /></span>
        <div><strong>Current scan</strong><p>{scan?.detail ?? (scan?.updated_at ? `Updated ${formattedDate(scan.updated_at)}` : "No scan status has been reported by the backend.")}</p></div>
        <Badge tone={scan ? statusTone[keyOf(scan.status)] : "neutral"}>{scan ? labelOf(scan.status) : "No status reported"}</Badge>
        <TextLink to="scan-monitor">Scan Monitor</TextLink>
      </div>

      <div className="split-grid">
        <EquipmentBreakdown rows={categories} />
        <Breakdown title="Regional coverage" subtitle="Verified active tenders by delivery region" rows={regions} icon={MapPin}
          rowHref={(row) => tenderHref({ bucket: "verified_active", region: row.key })} />
      </div>

      <Panel title="Watchlist" subtitle="Upcoming deadlines, recent changes and source access">
        <div className="watch-grid">
          {([
            ["Closing within 24 hours", counts?.closing_24h, CalendarClock, tenderHref({ bucket: "verified_active", scope: "closing_24h" })],
            ["Closing within 3 days", counts?.closing_3, CalendarClock, tenderHref({ bucket: "verified_active", scope: "closing_3" })],
            ["Closing within 7 days", counts?.closing_7, CalendarClock, tenderHref({ bucket: "verified_active", scope: "closing_7" })],
            ["Closing within 14 days", counts?.closing_14, CalendarClock, tenderHref({ bucket: "verified_active", scope: "closing_14" })],
            ["Extensions recorded", overview?.coverage?.recently_extended, CalendarClock, tenderHref({ bucket: "discovered", scope: "recently_extended" })],
            ["Amendments awaiting review", overview?.coverage?.material_review, FileText, tenderHref({ bucket: "discovered", scope: "material_review" })],
            ["Pending review", counts?.review, ClipboardCheck, "#review-queue"],
            ["Observed source failures", failures, TriangleAlert, "#coverage"],
            ["Reported CAPTCHA tasks", captcha, CircleHelp, "#assistance"],
          ] as const).map(([label, value, Icon, href]) =>
            <div key={label}><span><Icon size={15} aria-hidden />{label}</span>
              {value == null ? <strong aria-label="Count unavailable">—</strong> : <a href={href} aria-label={`${label}, ${count(value)}`}><strong>{count(value)}</strong></a>}
            </div>,
          )}
        </div>
        {overview?.coverage ? <dl className="scan-facts">
          <div><dt>Last completed scan</dt><dd>{overview.coverage.last_successful_scan ? submissionTime(overview.coverage.last_successful_scan) : "Unavailable"}</dd></div>
          <div><dt>Latest active tender check</dt><dd>{overview.coverage.last_official_verification ? submissionTime(overview.coverage.last_official_verification) : "Unavailable"}</dd></div>
          <div><dt>Scan schedule</dt><dd>{overview.coverage.scan_schedule ? <TextLink to="settings">{labelOf(overview.coverage.scan_schedule)}</TextLink> : "Unavailable"}</dd></div>
        </dl> : null}
      </Panel>

      <div className="split-grid">
        <Panel title="System readiness" subtitle="Latest checks from the local backend" action={<TextLink to="settings">Settings</TextLink>}>
          <SystemChecks health={health} />
        </Panel>
        <Panel title="Source coverage" subtitle={overview ? `${overview.sources.length} cataloged${observedSources == null ? "" : ` · ${count(observedSources)} observed`}` : "Official procurement source registry"} action={<TextLink to="coverage">All sources</TextLink>}>
          <SourceList sources={overview?.sources.slice(0, 4) ?? []} />
        </Panel>
      </div>
    </>
  );
}

const subtitles: Record<string, string> = {
  overview: "Discovered and verified medical equipment procurement across six target regions.",
  tenders: "Find and inspect tender records stored in the local database.",
  "scan-monitor": "Run a scan and monitor saved listing checkpoints.",
  "review-queue": "Inspect records that require evidence or manual review.",
  institutions: "Explore the buyers and delivery institutions identified in tender records.",
  coverage: "Inspect official sources, observed access and recovery status.",
  assistance: "Review procurement portals that require human verification.",
  activity: "Review events recorded by the local scanner.",
  insights: "Explore verified opportunities, source yield and the verification backlog.",
  settings: "Manage your display preference and inspect local service readiness.",
};

export default function Home() {
  const [{ view, selection }, setRoute] = useState({ view: "overview", selection: defaultTenderSelection });
  const [mobile, setMobile] = useState(false);
  const [theme, setTheme] = useState("system");
  const [health, setHealth] = useState<Health | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [overviewError, setOverviewError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [lastChecked, setLastChecked] = useState<string | null>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const request = useRef<AbortController | null>(null);
  const scanWorkspace = useScanWorkspace(["scan-monitor", "coverage", "activity"].includes(view));

  const refresh = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    const result = await Promise.allSettled([
      readEndpoint<Health>("health", controller.signal),
      readOverview(controller.signal),
    ]);
    window.clearTimeout(timeout);
    if (request.current !== controller) return;
    const [healthResult, overviewResult] = result;
    if (healthResult.status === "fulfilled") setHealth(healthResult.value);
    if (overviewResult.status === "fulfilled") setOverview(overviewResult.value);
    setHealthError(healthResult.status === "rejected");
    setOverviewError(overviewResult.status === "rejected");
    if (healthResult.status === "fulfilled" || overviewResult.status === "fulfilled") {
      setLastChecked(new Date().toISOString());
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    const stored = document.documentElement.dataset.theme;
    if (stored) setTheme(stored);
    setRoute(currentRoute(window.location.hash));
    const onHashChange = (event: HashChangeEvent) => {
      const hash = window.location.hash;
      if (hash === "#main-content") return;
      const next = currentRoute(hash);
      setRoute(next);
      setMobile(false);
      if (next.view !== currentRoute(new URL(event.oldURL).hash).view) {
        mainRef.current?.focus({ preventScroll: true });
        window.scrollTo(0, 0);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    void refresh();
    const poll = window.setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 30_000);
    return () => {
      window.removeEventListener("hashchange", onHashChange);
      window.clearInterval(poll);
      request.current?.abort();
      request.current = null;
    };
  }, [refresh]);

  useEffect(() => {
    if (overview || loading) return;
    const timer = window.setTimeout(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 2500);
    return () => window.clearTimeout(timer);
  }, [overview, loading, refresh]);

  function changeTheme(value: string) {
    setTheme(value);
    if (value === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = value;
    try { window.localStorage.setItem("criticalcare-theme", value); } catch { /* The session preference still applies. */ }
  }

  const current = navigation.find((item) => item.key === view) ?? navigation[0];
  const tenders = overview?.tenders ?? EMPTY_TENDERS;
  const liveScan = scanWorkspace.scan;
  const scan = liveScan ? {
    status: liveScan.status,
    detail: `${scanMode(liveScan.mode)} · ${count(liveScan.pages_completed)} / ${count(liveScan.pages_total)} planned pages completed${scanWorkspace.loadError ? " · Last available snapshot" : ""}`,
  } : overview?.scan ?? (overview?.scan_status ? { status: overview.scan_status } : null);
  const unavailable = loading && !lastChecked ? "Loading local records" : "Count unavailable";
  const storedOnly = health?.data_available && health.scanning_readiness === "unavailable";
  const partialScan = health?.scanning_readiness === "partial";
  const status = healthError ? "Backend unreachable" : overviewError ? "Data unavailable" : storedOnly ? "Stored data available" :
    partialScan ? "Scanning limited" : health?.status === "ready" ? "Data services ready" : health ? "Setup needed" : "Checking services";
  const readinessTone: Tone = healthError || overviewError ? "bad" : storedOnly || partialScan ? "warn" :
    health?.status === "ready" ? "ok" : health ? "warn" : "neutral";
  const categories = (overview?.categories?.length ? overview.categories : equipment).map((category, index) => ({
    ...category,
    icon: equipment.find((item) => keyOf(item.key) === keyOf(category.key))?.icon ?? equipment[index]?.icon ?? Activity,
  }));
  const regions = overview?.regions?.length ? overview.regions : targetRegions;
  const sources = overview?.sources ?? [];
  const observedSources = overview?.coverage?.observed_sources ?? null;
  const failures = overview?.coverage?.source_failures ?? overview?.counts?.source_failures ?? null;
  const captcha = overview?.coverage?.captcha_required ?? overview?.counts?.captcha_required ?? null;
  const registerState: RegisterState = overviewError ? (overview ? "stale" : "unavailable") : overview ? "ready" : "loading";
  const registerProps = {
    categories, regions, state: registerState, counts: overview?.buckets ?? {}, onChanged: refresh,
    scanStatus: scan?.status ?? null, scanUnavailable: Boolean(scanWorkspace.loadError || liveScan === undefined),
    hasSourceIssues: (failures ?? 0) > 0 || (captcha ?? 0) > 0 || Boolean(liveScan?.sources.some((source) =>
      ["failed", "error", "unavailable", "blocked", "blocked_captcha", "rate_limited", "access_denied"].includes(keyOf(source.status)),
    )),
  };
  const jobs = (view === "review-queue" || view === "scan-monitor") ? <Panel title="Tender verification">
    <VerificationJobs tenderLabels={new Map(tenders.flatMap((tender) => tender.key ? [[tender.key, tender.title] as const] : []))} onFinished={refresh} />
  </Panel> : null;

  let content: ReactNode;
  switch (view) {
    case "tenders":
      content = <TenderTable {...registerProps} tenders={tenders} selection={selection} />;
      break;
    case "review-queue":
      content = <>{jobs}<TenderTable {...registerProps} tenders={tenders.filter((tender) => !tender.review_under && (reviewStatuses.includes(keyOf(tender.status)) || tender.material_review))} selection={defaultTenderSelection} reviewOnly key="review" /></>;
      break;
    case "scan-monitor":
      content = <><ScanMonitor workspace={scanWorkspace} sources={sources} />{jobs}<AttachmentMonitor /></>;
      break;
    case "institutions":
      content = <Institutions tenders={tenders.filter((tender) => tender.buckets.includes("discovered"))} />;
      break;
    case "coverage":
      content = <><CoverageMatrix /><SourceRecovery workspace={scanWorkspace} sources={sources} observedSources={observedSources} /><SourceRequirements /></>;
      break;
    case "assistance":
      content = <ScanAssistance />;
      break;
    case "activity":
      content = <ScanTimeline scan={scanWorkspace.scan} />;
      break;
    case "insights":
      content = <><div className="split-grid">
        <Breakdown title="By equipment group" subtitle="Verified active tenders" rows={categories} />
        <Breakdown title="By delivery region" subtitle="Verified active tenders" rows={regions} />
      </div><TenderInsights /></>;
      break;
    case "settings":
      content = <>
        <div className="split-grid">
          <Panel title="Appearance" subtitle="Applies to this browser"><div className="field-row">
            <label htmlFor="theme">Theme</label><select id="theme" value={theme} onChange={(event) => changeTheme(event.target.value)}>
              <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
            </select>
          </div></Panel>
          <Panel title="System readiness" subtitle="Latest local service checks"><SystemChecks health={health} /></Panel>
        </div>
        <StorageSettings />
        <ScanSchedule />
      </>;
      break;
    default:
      content = <DashboardOverview overview={overview} health={health} scan={scan} categories={categories} regions={regions} observedSources={observedSources} failures={failures} captcha={captcha} unavailable={unavailable} />;
  }

  return (
    <div className="dashboard">
      <a className="skip-link" href="#main-content" onClick={(event) => {
        event.preventDefault();
        mainRef.current?.focus();
        mainRef.current?.scrollIntoView();
      }}>Skip to content</a>
      <header className="workspace-header" onKeyDown={(event) => {
        if (mobile && event.key === "Escape") {
          setMobile(false);
          menuRef.current?.focus();
        }
      }} onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setMobile(false);
      }}>
        <div className="topbar">
          <a className="wordmark" href="#overview" onClick={() => setMobile(false)}>
            <span className="mark"><HeartPulse size={24} strokeWidth={1.8} aria-hidden /></span>
            <span><strong>CriticalCare</strong><small>Tender Intelligence</small></span>
          </a>
          <div className="topbar-actions">
            <span className="local-label"><ShieldCheck size={15} aria-hidden /> Local workspace</span>
            <Badge tone={readinessTone}>
              <span className="service-status">{status}</span>
              <span className="compact-status" title={status}>{healthError || overviewError ? "Offline" : storedOnly ? "Stored data" :
                partialScan ? "Limited" : health?.status === "ready" ? "Ready" : health ? "Setup" : "Checking"}</span>
            </Badge>
            <button type="button" className="icon-button theme-button" aria-label="Toggle light and dark theme" onClick={() => changeTheme(getComputedStyle(document.documentElement).colorScheme === "dark" ? "light" : "dark")}>
              <Moon className="moon" size={18} aria-hidden /><Sun className="sun" size={18} aria-hidden />
            </button>
            <button ref={menuRef} type="button" className="icon-button menu-button" aria-expanded={mobile} aria-controls="workspace-navigation" aria-label={mobile ? "Close navigation" : "Open navigation"} onClick={() => setMobile(!mobile)}>
              {mobile ? <X size={21} aria-hidden /> : <Menu size={21} aria-hidden />}
            </button>
          </div>
        </div>
        <nav id="workspace-navigation" className={mobile ? "navigation expanded" : "navigation"} aria-label="Workspace navigation">
          {navigation.map(({ key, label, icon: Icon }) => (
            <a key={key} href={`#${key}`} aria-current={view === key ? "page" : undefined} onClick={() => {
              setMobile(false);
              if (mobile && view === key) mainRef.current?.focus({ preventScroll: true });
            }}>
              <Icon size={16} strokeWidth={1.8} aria-hidden />{label}
            </a>
          ))}
        </nav>
      </header>
      <div className="workspace">
        <main className="workspace-content" id="main-content" tabIndex={-1} ref={mainRef}>
          <div className="page-heading">
            <div><h1>{current.label}</h1><p>{subtitles[view]}</p></div>
            <div className="page-actions">
              {lastChecked ? <span className="last-checked">Checked {timeFormat.format(new Date(lastChecked))} IST</span> : null}
              <button type="button" className="button refresh-button" disabled={loading} onClick={() => { void refresh(); void scanWorkspace.refresh(); }}>
                <RefreshCw size={16} className={loading ? "spinning" : ""} aria-hidden />{loading ? "Checking…" : "Refresh"}
              </button>
            </div>
          </div>

          {healthError || overviewError || health?.status === "degraded" || storedOnly || partialScan ? (
            <div className="readiness-alert" role="status">
              <span className="alert-icon"><TriangleAlert size={20} strokeWidth={1.7} aria-hidden /></span>
              <div><strong>{healthError ? "Local backend is unreachable" : overviewError ? "Tender data could not be refreshed" :
                storedOnly ? "Stored tenders are available. Scanning is unavailable." :
                partialScan ? "Scanning is limited for some sources" : "Some local services need attention"}</strong>
                <p>{healthError ? "Run start.command from the project folder, then refresh this page." :
                  overviewError ? "Check the local API and database readiness, then refresh." :
                  storedOnly ? (health?.worker_readiness === "unavailable" ?
                    "No recent worker heartbeat was received. You can still review and export stored records." :
                    "No source is currently available for scanning. You can still review and export stored records.") :
                  partialScan ? "Check Coverage & Recovery for affected sources and access restrictions." :
                  health?.checks.find((check) => ["failed", "warning", "waiting"].includes(check.status))?.detail ?? "Open Settings to inspect local service checks."}{(healthError || overviewError) && overview ? " Counts are from the last available response." : ""}</p>
              </div>
              {view !== "settings" ? <TextLink to="settings">Check readiness</TextLink> : null}
            </div>
          ) : null}

          <div className="page-content" id={view}>
            {overview || view === "tenders" || view === "review-queue" ? content : (
              <Panel title={loading ? "Starting CriticalCare" : "Local service readiness"}>
                <ul className="checks">
                  <li><div><strong>Next.js frontend</strong><p>This local dashboard loaded.</p></div><Badge tone="ok">Ready</Badge></li>
                </ul>
                <SystemChecks health={health} />
              </Panel>
            )}
          </div>
          <footer className="page-footer"><span><CircleCheck size={15} strokeWidth={1.7} aria-hidden /> Official-source data when verified</span><TextLink to="coverage">Coverage and recovery</TextLink></footer>
        </main>
      </div>
    </div>
  );
}
