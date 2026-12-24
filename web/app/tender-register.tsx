"use client";

import { ArrowDown, ArrowUp, ArrowUpRight, Download, Monitor, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Empty, Panel, TextLink, keyOf, labelOf, numberFormat, safeSource, type Source } from "./dashboard-ui";
import { verificationGaps } from "./verification-gaps";
import { ManualTenderImport, TenderEvidence } from "./tender-evidence";
import { TenderLifecycle, TenderReasons, TenderStatusTabs, tenderHref, tenderScopeLabel, verificationLabel, type TenderCounts, type TenderSelection } from "./tender-visibility";
import type { Tender, Dimension } from "./dashboard-types";

export const reviewStatuses = ["review", "pending_review", "needs_review", "unresolved", "unknown"];

const dateFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" });
const deadlineFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const dateKeyFormat = new Intl.DateTimeFormat("sv-SE", { dateStyle: "short", timeZone: "Asia/Kolkata" });

function tenderStatus(value: string) {
  return reviewStatuses.includes(keyOf(value)) ? "Needs review" : labelOf(value);
}

function VerificationCell({ tender }: { tender: Tender }) {
  const gaps = verificationGaps(tender);
  return <td className="tender-verification-cell">
    {tenderStatus(tender.status)}
    {gaps.length ? <>
      <p className="tender-context">Why not Verified Active?</p>
      <ul className="tender-reasons">{gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul>
    </> : <TenderReasons reasons={tender.verification_reasons} compact />}
  </td>;
}

function tenderIsListingOnly(tender: Tender) {
  return tender.listing_reference_only ?? (tender.id.startsWith("listing:") || (
    reviewStatuses.includes(keyOf(tender.status)) && tender.id.toLowerCase().endsWith(".pdf")
  ));
}

export function formattedDate(value?: string | null) {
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

export function submissionTime(value: string) {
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

export type RegisterState = "loading" | "unavailable" | "stale" | "ready";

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

export function TenderTable({ tenders, categories, regions, state, counts, selection, scanStatus, scanUnavailable, hasSourceIssues, reviewOnly = false, onChanged }: {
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
                  <VerificationCell tender={tender} />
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
