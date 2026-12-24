"use client";

import { Activity, ArrowUpRight, Building2, CalendarClock, CircleCheck, CircleHelp, ClipboardCheck, FileSearch, FileText, Gauge, HeartPulse, Layers3, LayoutGrid, MapPin, Menu, Monitor, Moon, Radar, RefreshCw, ScanLine, Search, Settings2, ShieldCheck, Sun, Syringe, TriangleAlert, X, Zap, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Badge, Empty, Panel, TextLink, count, keyOf, labelOf, safeSource, statusTone, type Source, type Tone } from "./dashboard-ui";
import { ScanMonitor, ScanTimeline, SourceRecovery, scanMode, useScanWorkspace } from "./scan-workspace";

import { ScanAssistance } from "./scan-assistance";
import { StorageSettings } from "./storage-settings";
import { TenderInsights } from "./tender-insights";
import { CoverageMatrix, SourceRequirements } from "./coverage-matrix";
import { AttachmentMonitor } from "./attachment-monitor";
import { ScanSchedule } from "./scan-schedule";
import { VerificationJobs } from "./verification-jobs";
import { defaultTenderSelection, readTenderSelection, tenderHref } from "./tender-visibility";

import type { Health, Dimension, Tender, Scan, Overview } from "./dashboard-types";
import { TenderTable, formattedDate, submissionTime, reviewStatuses, type RegisterState } from "./tender-register";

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

const timeFormat = new Intl.DateTimeFormat("en-IN", { timeStyle: "medium", timeZone: "Asia/Kolkata" });
const EMPTY_TENDERS: Tender[] = [];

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
