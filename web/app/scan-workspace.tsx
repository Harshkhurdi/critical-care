import { Activity, ArrowUpRight, Copy, Download, Layers3, Pause, Play, Radar, RefreshCw, Square, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Badge, Empty, Panel, TextLink, count, labelOf, safeSource, statusTone, type Source } from "./dashboard-ui";
import { coverageState, coverageStates, hasCoverageGap, mirrorRoutes, type CoverageSource } from "./coverage-state";

type ChangedReference = { key: string; reference: string };
type PageDrift = {
  previous_scan_id: string; previous_count: number; current_count: number;
  added: ChangedReference[]; absent: ChangedReference[]; changed: ChangedReference[]; reordered: ChangedReference[];
  check_previous_boundary: boolean; check_next_boundary: boolean;
};
type ScanPage = {
  number: number; key: string; url: string; status: string; attempts: number;
  candidates: number; completed_at: string | null; error_code: string | null; detail: string | null;
  http_status: number | null; retry_at: string | null; can_retry: boolean;
  drift?: PageDrift | null;
  reported_results?: number | null;
  scope_limit?: string | null;
};

type ScanSource = {
  key: string; name: string; url: string | null; status: string; detail: string | null;
  pages_total: number; pages_completed: number; pages_remaining: number; next_page: number | null;
  candidates: number; can_resume: boolean; can_retry: boolean; error_code: string | null; retry_at: string | null;
  pages?: ScanPage[]; retryable_pages?: number; last_checkpoint?: number | null;
  can_reconcile?: boolean; reconciliation_pages?: { key: string; number: number; url: string }[];
  can_rescan?: boolean; rescan_pages?: number;
  moved_references?: (ChangedReference & { from_page: number; to_page: number })[];
};

type ScanEvent = {
  at: string; source_key: string | null; kind: string; detail: string; page_number?: number | null;
};

type Scan = {
  id: string; mode: string; status: string; started_at: string; finished_at: string | null;
  reconciles_scan_id?: string | null;
  pages_total: number; pages_completed: number; pages_remaining: number; sources: ScanSource[];
  events: ScanEvent[]; can_pause: boolean; can_resume: boolean; can_cancel: boolean; can_retry: boolean;
  retryable_pages?: number;
};

type ScanAction = "pause" | "resume" | "cancel" | "retry_failed" | "resume_source" | "retry_source" | "reconcile_source" | "rescan_source";
type ModeKey = "quick" | "deep" | "comprehensive" | "verify";
type Mode = { key: ModeKey; available: boolean; detail: string };
type ScanResponse = { scan: Scan | null; modes?: Mode[] };
type PlanQuery = {
  key: string; form: string; applicable_regions: string[]; institution: string | null;
  parent_organization: string | null; buyer_scope: string | null; buyer_state: string | null;
  consignee_scope: string | null; equipment_scope: string; publication_route: string;
  search_limitations: string; exact_value: string;
  windows: { from: string; through: string; checkpoint: string }[];
};
type PlannedSource = {
  key: string; name: string; region: string | null; scope: string | null; starting_pages: number;
  page_scopes: { key: string; title: string; url: string; buyers: string[] }[];
  queries: PlanQuery[];
  holds: { host: string; block_code: string | null; next_allowed: string | null; checkpoints: string[] }[];
  revalidated_checkpoints: { checkpoint: string; host: string }[];
  completed_checkpoints: { page_key: string; page_number: number; completed_at: string; scan_id: string }[];
};
type ScanPlan = {
  mode: ModeKey; regions: string[]; plan_key: string; starting_pages: number; estimate_note: string;
  sources: PlannedSource[]; excluded: { key: string; name: string; reason: string }[];
  active_scan: { id: string; mode: string; status: string } | null;
};
type HistoryEntry = Pick<Scan, "id" | "mode" | "status" | "started_at" | "finished_at" | "pages_total" | "pages_completed" | "reconciles_scan_id">;
type ScanReport = {
  scan: Scan;
  metrics: {
    unique_candidate_ids: number; observations: number; downloaded_bytes: number;
    planned_sources: number; unavailable_sources: number;
  };
};

const timestamp = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "medium", timeZone: "Asia/Kolkata",
});
const activeScanStatuses = ["queued", "running", "paused", "retrying", "pausing", "cancelling"];
const defaultModes: Mode[] = [
  { key: "quick", available: true, detail: "Checks the supported official listings." },
  { key: "deep", available: false, detail: "A supported deep scan plan is unavailable." },
  { key: "comprehensive", available: false, detail: "A supported comprehensive scan plan is unavailable." },
  { key: "verify", available: false, detail: "A supported verification plan is unavailable." },
];
const scanRegions = [
  ["punjab", "Punjab"],
  ["chandigarh", "Chandigarh"],
  ["himachal-pradesh", "Himachal Pradesh"],
  ["jammu-and-kashmir", "Jammu and Kashmir"],
  ["haryana", "Haryana"],
  ["uttarakhand", "Uttarakhand"],
] as const;

function regionName(region: string) {
  return scanRegions.find(([key]) => key === region)?.[1] ?? labelOf(region);
}

export function scanMode(mode: string) {
  if (mode === "quick") return "Quick Scan";
  if (mode === "deep") return "Standard Deep Scan";
  if (mode === "comprehensive") return "Comprehensive Deep Scan";
  if (mode === "verify" || mode === "verify_existing") return "Verify Existing";
  if (mode === "reconcile") return "Targeted reconciliation";
  return labelOf(mode);
}

function dateTime(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : `${timestamp.format(date)} IST`;
}

function duration(start: string, end?: string | null) {
  if (!end) return "—";
  const seconds = Math.floor((Date.parse(end) - Date.parse(start)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  return [hours ? `${hours}h` : "", minutes || hours ? `${minutes}m` : "", `${seconds % 60}s`].filter(Boolean).join(" ");
}

function ScanStatus({ status }: { status: string }) {
  const tone = ["blocked_captcha", "partial", "deferred", "paused", "retrying"].includes(status) ? "warn" : statusTone[status];
  return <Badge tone={tone}>{status === "blocked_captcha" ? "CAPTCHA required" : labelOf(status)}</Badge>;
}

async function scanRequest<T>(path: string, signal: AbortSignal, body?: object): Promise<T> {
  const response = await fetch(`/backend/scans${path}`, {
    cache: "no-store", signal,
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });

  if (!response.ok) {
    const result = await response.json().catch(() => null);
    if (response.status < 500 && typeof result?.detail === "string") throw new Error(result.detail);
    throw new Error(`The scan API returned HTTP ${response.status}.`);
  }
  return (await response.json()) as T;
}

export function useScanWorkspace(live: boolean) {
  const [scan, setScan] = useState<Scan | null | undefined>(undefined);
  const [modes, setModes] = useState(defaultModes);
  const [observedAt, setObservedAt] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const reading = useRef<AbortController | null>(null);
  const writing = useRef(false);

  const update = useCallback((snapshot: ScanResponse) => {
    setScan(snapshot.scan);
    if (snapshot.modes) setModes(snapshot.modes);
    setObservedAt(new Date().toISOString());
    setLoadError(null);
  }, []);

  const refresh = useCallback(async () => {
    if (writing.current || reading.current) return;
    const controller = new AbortController();
    reading.current = controller;
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    try {
      const snapshot = await scanRequest<ScanResponse>("/latest", controller.signal);
      if (reading.current === controller) update(snapshot);
    } catch (error) {
      if (reading.current === controller) {
        setLoadError(error instanceof Error ? error.message : "The local scan service did not respond.");
      }
    } finally {
      window.clearTimeout(timeout);
      if (reading.current === controller) reading.current = null;
    }
  }, [update]);

  useEffect(() => {
    void refresh();
    const pollWhenVisible = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    const interval = window.setInterval(pollWhenVisible, live ? 2500 : 15_000);
    document.addEventListener("visibilitychange", pollWhenVisible);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", pollWhenVisible);
      reading.current?.abort();
      reading.current = null;
    };
  }, [refresh, live]);

  async function submit(path: string, body: object) {
    if (writing.current || loadError) return false;
    writing.current = true;
    reading.current?.abort();
    reading.current = null;
    setBusy(true);
    setActionError(null);
    try {
      update(await scanRequest<ScanResponse>(path, AbortSignal.timeout(10_000), body));
      return true;
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "The scan action could not be confirmed.");
      return false;
    } finally {
      writing.current = false;
      setBusy(false);
      void refresh();
    }
  }

  return {
    scan, modes, observedAt, loadError, actionError, busy, refresh,
    start: (mode: ModeKey, regions: string[] = [], planKey?: string) => submit("", {
      mode,
      ...(regions.length ? { regions } : {}),
      ...(planKey ? { plan_key: planKey } : {}),
    }),
    act: (action: ScanAction, sourceKey?: string) => scan
      ? submit(`/${encodeURIComponent(scan.id)}/actions`, { action, ...(sourceKey ? { source_key: sourceKey } : {}) })
      : Promise.resolve(false),
  };
}

type Workspace = ReturnType<typeof useScanWorkspace>;

function ScanMessages({ workspace }: { workspace: Workspace }) {
  if (!workspace.loadError && !workspace.actionError) return null;
  return (
    <div className="readiness-alert scan-alert" role="status">
      <span className="alert-icon"><TriangleAlert size={19} aria-hidden /></span>
      <div>
        {workspace.loadError ? <><strong>Scan data could not be refreshed</strong>
          <p>{workspace.loadError}{workspace.scan ? " Showing the latest snapshot received." : ""}</p></> : null}
        {workspace.actionError ? <><strong>Scan action could not be confirmed</strong><p>{workspace.actionError}</p></> : null}
      </div>
    </div>
  );
}

function exportReport(report: ScanReport) {
  const scope = "This report covers the listing pages queued for this run. Registry sources and tenders beyond the queued scope may remain unobserved.";
  const url = URL.createObjectURL(new Blob([JSON.stringify({ ...report, scope }, null, 2)], { type: "application/json" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `criticalcare-scan-${report.scan.id}.json`;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ScanSummary({ scan, observedAt }: { scan: Scan; observedAt: string | null }) {
  const planned = scan.sources.filter((source) => source.pages_total > 0);
  const completed = planned.filter((source) => source.status === "completed").length;
  const incomplete = planned.length - completed;
  const blocked = planned.filter((source) => source.status === "blocked_captcha").length;
  const cooldown = planned.filter((source) => source.status === "rate_limited").length;
  const candidates = scan.sources.reduce((total, source) => total + source.candidates, 0);
  const pageRows = planned.every((source) => source.pages) ? planned.flatMap((source) => source.pages ?? []) : null;

  return (
    <div className="scan-summary">
      <div className="scan-summary-top">
        <div><strong>{scanMode(scan.mode)}</strong><p>Started {dateTime(scan.started_at)}</p></div>
        <div><span>{scan.finished_at ? "Duration" : "Elapsed at last update"}</span><strong>{duration(scan.started_at, scan.finished_at ?? observedAt)}</strong></div>
      </div>
      {scan.reconciles_scan_id ? <p>Reconciles scan <code>{scan.reconciles_scan_id}</code></p> : null}
      <div className="scan-progress">
        <div><strong>{count(scan.pages_completed)} / {count(scan.pages_total)} planned pages completed</strong><span>{count(scan.pages_remaining)} remaining</span></div>
        {scan.pages_total > 0 ? <progress aria-label="Planned listing pages completed" value={scan.pages_completed} max={scan.pages_total} /> : null}
        <p>Progress covers queued listing pages. Check the source registry for access and coverage limits.</p>
      </div>
      <dl className="scan-facts scan-summary-facts">
        <div><dt>Sources completed</dt><dd>{count(completed)}</dd></div>
        <div><dt>Sources incomplete</dt><dd>{count(incomplete)}</dd></div>
        <div><dt>Sources outside this plan</dt><dd>{count(scan.sources.length - planned.length)}</dd></div>
        <div><dt>CAPTCHA-blocked sources</dt><dd>{count(blocked)}</dd></div>
        <div><dt>Rate-limited sources</dt><dd>{count(cooldown)}</dd></div>
        <div><dt>Candidate observations</dt><dd>{count(candidates)}</dd></div>
        {pageRows ? ["pending", "running", "paused", "failed", "deferred"].map((status) => (
          <div key={status}><dt>{labelOf(status)} page jobs</dt><dd>{count(pageRows.filter((page) => page.status === status).length)}</dd></div>
        )) : null}
        {scan.retryable_pages != null ? <div><dt>Retry-eligible pages</dt><dd>{count(scan.retryable_pages)}</dd></div> : null}
      </dl>
    </div>
  );
}

function RetryPreview({ workspace, onClose }: { workspace: Workspace; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const eligible = workspace.scan?.sources.filter((source) => source.can_retry) ?? [];
  const blocked = workspace.busy || Boolean(workspace.loadError) || !workspace.scan?.can_retry || !eligible.length;
  return (
    <dialog ref={dialog} className="tender-dialog scan-dialog" onCancel={onClose} aria-labelledby="scan-retry-title">
      <h2 id="scan-retry-title">Retry eligible incomplete sources</h2>
      <p>Only eligible failed pages are queued. Completed checkpoints are kept.</p>
      {eligible.length ? <ul className="checks">
        {eligible.map((source) => <li key={source.key}>
          <div><strong>{source.name}</strong><p>{source.detail}</p></div>
          <span>{source.retryable_pages != null ? `${count(source.retryable_pages)} eligible` : "Eligible"}</span>
        </li>)}
      </ul> : <p>No pages are currently eligible for retry.</p>}
      {workspace.actionError ? <p role="alert">{workspace.actionError}</p> : null}
      {workspace.loadError ? <p role="status">Retry eligibility could not be refreshed.</p> : null}
      <div className="scan-actions">
        <button type="button" className="button" onClick={onClose}>Close</button>
        <button type="button" className="button scan-primary" disabled={blocked} onClick={async () => {
          if (await workspace.act("retry_failed")) onClose();
        }}>Retry eligible pages</button>
      </div>
    </dialog>
  );
}

function RetrySources({ workspace, label }: { workspace: Workspace; label: string }) {
  const [preview, setPreview] = useState(false);
  return (
    <>
      <button type="button" className="button" disabled={workspace.busy || Boolean(workspace.loadError) || !workspace.scan?.can_retry} onClick={() => setPreview(true)}>
        <RefreshCw size={15} aria-hidden />{label}
      </button>
      {preview ? <RetryPreview workspace={workspace} onClose={() => setPreview(false)} /> : null}
    </>
  );
}

function Time({ value }: { value: string }) {
  return <time dateTime={value}>{dateTime(value)}</time>;
}

export function ScanTimeline({ scan }: { scan: Workspace["scan"] }) {
  const sources = new Map(scan?.sources.map((source) => [source.key, source.name]));
  return (
    <Panel title="Scan activity" subtitle="Events recorded by the local scanner for its latest run.">
      {scan?.events.length ? <ol className="scan-timeline">
        {[...scan.events].sort((left, right) => Date.parse(right.at) - Date.parse(left.at)).map((event, index) => (
          <li key={`${event.at}:${event.source_key}:${event.page_number}:${event.kind}:${index}`}>
            <span className="row-icon"><Activity size={15} aria-hidden /></span>
            <div>
              <strong>{labelOf(event.kind)}</strong>
              <p>{event.source_key ? sources.get(event.source_key) ?? event.source_key : "Scan"}{event.page_number != null ? ` · Page ${event.page_number}` : ""}</p>
              {event.detail ? <p>{event.detail}</p> : null}
            </div>
            <Time value={event.at} />
          </li>
        ))}
      </ol> : <Empty icon={Activity} title="No scan events available">The timeline populates as the local scanner records events.</Empty>}
    </Panel>
  );
}

function ScanOperations({ scan }: { scan: Scan }) {
  const operations = scan.sources.flatMap((source) =>
    source.pages?.filter((page) => page.status === "running").map((page) => ({ source, page })) ?? [],
  );
  const activeSources = scan.sources.filter((source) => source.status === "running");
  if (!operations.length && !activeSources.length) return null;
  return (
    <Panel title="Current operations">
      <ul className="checks">
        {operations.length ? operations.map(({ source, page }) => (
          <li key={`${source.key}:${page.key}`}><div><strong>{source.name}</strong><p>Retrieving listing page {page.number}</p></div></li>
        )) : activeSources.map((source) => (
          <li key={source.key}><div><strong>{source.name}</strong><p>{source.detail}</p></div></li>
        ))}
      </ul>
    </Panel>
  );
}

function DownloadScanReport({ scanId }: { scanId: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function download() {
    setBusy(true);
    setError("");
    try {
      exportReport(await scanRequest<ScanReport>(`/${encodeURIComponent(scanId)}/report`, AbortSignal.timeout(10_000)));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The report could not be downloaded.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button className="button" type="button" disabled={busy} onClick={() => void download()}>
        <Download size={15} aria-hidden />{busy ? "Preparing report…" : "Export Scan Report"}
      </button>
      {error ? <small role="alert">{error}</small> : null}
    </>
  );
}

function ScanReportDialog({ scanId, onClose }: { scanId: string; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [report, setReport] = useState<ScanReport | null>(null);
  const [error, setError] = useState("");
  const [resuming, setResuming] = useState(false);
  const [reconcilingSource, setReconcilingSource] = useState<string | null>(null);
  useEffect(() => {
    ref.current?.showModal();
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    scanRequest<ScanReport>(`/${encodeURIComponent(scanId)}/report`, controller.signal).then(
      (result) => { if (active) setReport(result); },
      (failure: Error) => { if (active) setError(failure.message || "The scan report could not be loaded."); },
    ).finally(() => window.clearTimeout(timeout));
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, [scanId]);

  async function actOnSource(action: "resume_source" | "reconcile_source", source: string) {
    setResuming(true);
    setError("");
    try {
      await scanRequest<ScanResponse>(`/${encodeURIComponent(scanId)}/actions`, AbortSignal.timeout(10_000),
        { action, source_key: source });
      onClose();
      if (action === "reconcile_source") window.location.hash = "scan-monitor";
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The requested listing pages could not be queued.");
    } finally {
      setResuming(false);
    }
  }

  return (
    <dialog className="tender-dialog scan-dialog scan-history-dialog" ref={ref} onCancel={onClose} aria-labelledby="scan-report-title">
      <header><h2 id="scan-report-title">Scan report</h2><button className="icon-button" type="button" aria-label="Close scan report" onClick={onClose}><X size={18} aria-hidden /></button></header>
      {report ? <>
        <ScanSummary scan={report.scan} observedAt={null} />
        {error ? <p role="alert">{error}</p> : null}
        <dl className="scan-facts scan-report-facts">
          <div><dt>Unique candidate IDs</dt><dd>{count(report.metrics.unique_candidate_ids)}</dd></div>
          <div><dt>Persisted observations</dt><dd>{count(report.metrics.observations)}</dd></div>
          <div><dt>Downloaded listing bytes</dt><dd>{count(report.metrics.downloaded_bytes)}</dd></div>
          <div><dt>Sources with planned work</dt><dd>{count(report.metrics.planned_sources)}</dd></div>
          <div><dt>Unavailable sources</dt><dd>{count(report.metrics.unavailable_sources)}</dd></div>
        </dl>
        <details className="scan-report-sources">
          <summary>Source results ({count(report.scan.sources.length)})</summary>
          <ul className="checks">
            {report.scan.sources.map((source) => <li key={source.key}>
              <div><strong>{source.name}</strong><p>{source.pages_total ? `${count(source.pages_completed)} / ${count(source.pages_total)} pages completed` : "Outside this scan plan"}{source.detail ? ` · ${source.detail}` : ""}</p></div>
              <ScanStatus status={source.status} />
              {source.can_resume && ["partial", "failed"].includes(report.scan.status) ? <button className="button" type="button"
                disabled={resuming} onClick={() => void actOnSource("resume_source", source.key)}>Resume unfinished pages<span className="visually-hidden"> for {source.name}</span></button> : null}
              {source.can_reconcile && source.reconciliation_pages?.length && source.key !== reconcilingSource ? <button className="button" type="button"
                disabled={resuming} onClick={() => setReconcilingSource(source.key)}>Reconcile Changed Results<span className="visually-hidden"> for {source.name}</span></button> : null}
              {source.can_reconcile && source.reconciliation_pages?.length && source.key === reconcilingSource ? <ReconciliationPreview
                source={source} parent={report.scan} busy={resuming} onClose={() => setReconcilingSource(null)}
                onStart={() => void actOnSource("reconcile_source", source.key)} /> : null}
            </li>)}
          </ul>
        </details>
        <div className="scan-actions">
          <button className="button" type="button" onClick={() => exportReport(report)}><Download size={15} aria-hidden />Export Scan Report</button>
        </div>
      </> : <p role="status">{error || "Loading saved scan report…"}</p>}
    </dialog>
  );
}

function ScanHistory({ latestScanId, latestStatus }: { latestScanId?: string; latestStatus?: string }) {
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    scanRequest<{ scans: HistoryEntry[] }>("/history?limit=25", controller.signal).then(
      (result) => { if (active) { setEntries(result.scans); setError(""); } },
      (failure: Error) => { if (active) setError(failure.message || "Scan history could not be loaded."); },
    ).finally(() => window.clearTimeout(timeout));
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, [open, latestScanId, latestStatus]);

  return (
    <Panel title="Scan history" action={
      <button className="button" type="button" aria-expanded={open} aria-controls="scan-history-results" onClick={() => setOpen(!open)}>
        {open ? "Hide Scan History" : "View Scan History"}
      </button>
    }>
      <div id="scan-history-results" hidden={!open}>
        {error ? <p className="scan-history-message" role="alert">{error}</p> : null}
        {entries?.length ? <ul className="checks scan-history-list">
          {entries.map((entry) => <li key={entry.id}>
            <div><strong>{scanMode(entry.mode)}</strong><p>{dateTime(entry.started_at)} · {count(entry.pages_completed)} / {count(entry.pages_total)} pages completed</p>
              {entry.reconciles_scan_id ? <p>Reconciles scan <code>{entry.reconciles_scan_id}</code></p> : null}</div>
            <ScanStatus status={entry.status} />
            <button className="button" type="button" onClick={() => setSelectedId(entry.id)}>View report<span className="visually-hidden"> from {dateTime(entry.started_at)}</span></button>
          </li>)}
        </ul> : !error ? <p className="scan-history-message" role="status">{entries ? "No scans have been saved." : "Loading recent scans…"}</p> : null}
      </div>
      {selectedId ? <ScanReportDialog key={selectedId} scanId={selectedId} onClose={() => setSelectedId(null)} /> : null}
    </Panel>
  );
}

function PageCheckpoints({ pages }: { pages: ScanPage[] }) {
  if (!pages.length) return null;
  return (
    <details className="scan-checkpoints">
      <summary>Listing page checkpoints ({count(pages.length)})</summary>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Listing page checkpoints">
        <table>
          <thead><tr>{["Page", "Status", "Attempts", "Candidates", "Completed", "Error", "Next retry"].map((field) => <th key={field} scope="col">{field}</th>)}</tr></thead>
          <tbody>{pages.map((page) => (
            <tr key={page.key}>
              <td>{page.key.startsWith("deep:") ? `${page.key.split(":")[1]} · Page ${page.key.split(":").at(-1)}` : page.number}
                {page.reported_results != null ? <p>{count(page.reported_results)} results reported</p> : null}
                {page.scope_limit ? <p>{page.scope_limit}</p> : null}</td>
              <td><ScanStatus status={page.status} /></td><td>{count(page.attempts)}</td>
              <td>{count(page.candidates)}</td><td>{dateTime(page.completed_at)}</td>
              <td className="scan-page-error">{[page.error_code, page.http_status ? `HTTP ${page.http_status}` : null, page.detail].filter(Boolean).join(" · ") || "—"}</td>
              <td>{dateTime(page.retry_at)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {pages.map((page) => page.drift ? (
        <details key={page.key} className="scan-page-drift">
          <summary>Listing changes on page {page.number}</summary>
          <div className="scan-body">
            <p>References on the page changed from {count(page.drift.previous_count)} to {count(page.drift.current_count)}.</p>
            {([
              ["Added", page.drift.added], ["Missing from this page", page.drift.absent],
              ["Details changed", page.drift.changed], ["Position changed", page.drift.reordered],
            ] as const).filter(([, entries]) => entries.length).map(([label, entries]) => (
              <p key={label}><strong>{label}</strong> · {entries.map((entry) => entry.reference).join(", ")}</p>
            ))}
            {page.drift.check_previous_boundary || page.drift.check_next_boundary ? <p>Look for moved references on neighboring pages in the reconciliation preview.</p> : null}
          </div>
        </details>
      ) : null)}
    </details>
  );
}

function ReconciliationPreview({ source, parent, busy, onClose, onStart }: {
  source: ScanSource; parent: Scan; busy: boolean; onClose: () => void; onStart: () => void;
}) {
  const restartsHites = source.key === "hites" && source.pages?.some((page) =>
    page.status === "failed" && page.error_code === "RESULT_SET_CHANGED",
  );
  return <div className="scan-confirm">
    <p>{restartsHites ? "Check the current official HITES listing and discover its follow-up pages." : "Start a bounded check of the listing pages below."}</p>
    <p>Parent scan · {dateTime(parent.started_at)} · <code>{parent.id}</code></p>
    <ul>
      {source.reconciliation_pages?.map((page) => {
        const href = safeSource(page.url);
        const label = restartsHites ? labelOf(page.key) : `Page ${page.number}`;
        return <li key={page.key}>{href ? <a className="text-link" href={href} target="_blank" rel="noreferrer">{label}<ArrowUpRight size={13} aria-hidden /></a> : label}</li>;
      })}
    </ul>
    <div className="scan-actions">
      <button type="button" className="button" onClick={onClose}>Close preview</button>
      <button type="button" className="button scan-primary" disabled={busy} onClick={onStart}>Start targeted reconciliation</button>
    </div>
  </div>;
}

function SourceRecoveryRow({ source, registry, coverage, workspace }: { source?: ScanSource; registry?: Source; coverage?: CoverageSource; workspace: Workspace }) {
  const [copyStatus, setCopyStatus] = useState("");
  const [reconcileScanId, setReconcileScanId] = useState<string | null>(null);
  const name = source?.name ?? registry?.name;
  const url = safeSource(source?.url ?? registry?.url ?? null);
  const planned = Boolean(source && source.pages_total > 0);
  const status = planned ? source?.status : registry?.status ?? source?.status;
  if (!name || !status) return null;
  const connectorState = coverage ? coverageState(coverage) : planned ? "direct" : null;
  const canAct = !workspace.busy && !workspace.loadError;
  const previewOpen = Boolean(reconcileScanId && reconcileScanId === workspace.scan?.id);
  const lastSuccess = source?.pages?.flatMap((page) => page.completed_at ? [page.completed_at] : [])
    .sort((left, right) => Date.parse(right) - Date.parse(left))[0];

  async function copyDiagnostic() {
    const scan = workspace.scan;
    if (!scan || !source) return;
    const portal = url ? new URL(url) : null;
    const report = {
      scan_id: scan.id,
      started_at: scan.started_at,
      source: source.name,
      official_portal: portal ? `${portal.origin}${portal.pathname}` : null,
      status: source.status,
      error_code: source.error_code,
      detail: source.detail,
      pages_completed: source.pages_completed,
      pages_remaining: source.pages_remaining,
      next_unfinished_page: source.next_page,
      last_checkpoint: source.last_checkpoint,
      retry_at: source.retry_at,
      last_success: lastSuccess,
      failed_pages: source.pages?.filter((page) => page.error_code).map((page) => ({
        number: page.number, status: page.status, error_code: page.error_code, detail: page.detail,
        attempts: page.attempts, http_status: page.http_status, retry_at: page.retry_at,
      })),
      latest_event_at: scan.events.find((event) => event.source_key === source.key)?.at,
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(report, null, 2));
      setCopyStatus("Diagnostic report copied.");
    } catch {
      setCopyStatus("Clipboard access was unavailable.");
    }
  }

  return (
    <li className="scan-source-row">
      <details>
        <summary>
          <span className="scan-source-name"><strong>{name}</strong>
            <small>{source && planned ? `${count(source.pages_completed)} / ${count(source.pages_total)} pages completed · ${count(source.pages_remaining)} pages remaining` : "Outside the latest scan plan"}</small>
          </span>
          <span>{connectorState ? <Badge tone={coverage && hasCoverageGap(coverage) ? "warn" : "neutral"}>{coverageStates[connectorState]}</Badge> : null} <ScanStatus status={status} /></span>
        </summary>
        <div className="scan-source-content">
          {registry?.region ? <p>{registry.region}</p> : null}
          <p>{planned ? source?.detail : registry?.detail ?? source?.detail}</p>
          {source && planned ? <>
            <dl className="scan-facts">
              <div><dt>Next unfinished page</dt><dd>{count(source.next_page)}</dd></div>
              <div><dt>Last completed checkpoint</dt><dd>{count(source.last_checkpoint)}</dd></div>
              <div><dt>Candidate observations</dt><dd>{count(source.candidates)}</dd></div>
              <div><dt>Last scan started</dt><dd>{dateTime(workspace.scan?.started_at)}</dd></div>
              <div><dt>Last success in this run</dt><dd>{dateTime(lastSuccess)}</dd></div>
              {source.error_code ? <div><dt>Error code</dt><dd>{source.error_code}</dd></div> : null}
              {source.retry_at ? <div><dt>Next retry time</dt><dd>{dateTime(source.retry_at)}</dd></div> : null}
            </dl>
            {source.pages ? <PageCheckpoints pages={source.pages} /> : null}
            {source.moved_references?.length ? <details className="scan-checkpoints">
              <summary>References found on another page ({count(source.moved_references.length)})</summary>
              <ul className="checks">
                {source.moved_references.map((entry) => <li key={entry.key}>
                  <div><strong>{entry.reference}</strong><p>Page {entry.from_page} → Page {entry.to_page}</p></div>
                </li>)}
              </ul>
            </details> : null}
            {status === "blocked_captcha" ? <p>Check CAPTCHA Tasks for assisted access on the affected route and the manual retrieval options.</p> : null}
          </> : null}
          <div className="scan-actions">
            {source?.can_resume ? <button className="button" type="button" disabled={!canAct} onClick={() => void workspace.act("resume_source", source.key)}>Resume Remaining Pages</button> : null}
            {source?.can_retry ? <button className="button" type="button" disabled={!canAct} onClick={() => void workspace.act("retry_source", source.key)}>Retry Failed Pages</button> : null}
            {source?.can_rescan ? <button className="button" type="button" disabled={!canAct} onClick={async () => {
              if (!window.confirm(`Run a new scan of ${count(source.rescan_pages)} supported pages for ${source.name}? Prior checkpoints are kept.`)) return;
              if (await workspace.act("rescan_source", source.key)) window.location.hash = "scan-monitor";
            }}>Rescan Supported Pages</button> : null}
            {source?.can_reconcile && source.reconciliation_pages?.length && !previewOpen ? <button className="button" type="button" disabled={!canAct} onClick={() => setReconcileScanId(workspace.scan?.id ?? null)}>Reconcile Changed Results</button> : null}
            {planned ? <button className="button" type="button" onClick={() => void copyDiagnostic()}><Copy size={15} aria-hidden />Copy Diagnostic Report</button> : null}
            {coverage && connectorState === "mirror" ? mirrorRoutes(coverage).map((route) => {
              const href = safeSource(route.url);
              return href ? <a className="button" key={`${route.publisher}:${route.query}`} href={href} target="_blank" rel="noreferrer">{labelOf(route.publisher)} · {route.query}<ArrowUpRight size={15} aria-hidden /></a> : null;
            }) : url ? <a className="button" href={url} target="_blank" rel="noreferrer">Open Official Portal<ArrowUpRight size={15} aria-hidden /></a> : null}
            {status === "blocked_captcha" ? <TextLink to="assistance">Review CAPTCHA Tasks</TextLink> : null}
            <small role="status">{copyStatus}</small>
          </div>
          {previewOpen && workspace.scan && source?.can_reconcile && source.reconciliation_pages?.length ? <ReconciliationPreview
            source={source} parent={workspace.scan} busy={!canAct} onClose={() => setReconcileScanId(null)} onStart={async () => {
              if (await workspace.act("reconcile_source", source.key)) {
                setReconcileScanId(null);
                window.location.hash = "scan-monitor";
              }
            }} /> : null}
        </div>
      </details>
    </li>
  );
}

function ScanSources({ workspace, registry = [] }: { workspace: Workspace; registry?: Source[] }) {
  const [coverage, setCoverage] = useState<CoverageSource[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/backend/coverage/sources", { cache: "no-store", signal: controller.signal })
      .then(async (response) => { if (response.ok) { const data = await response.json(); if (Array.isArray(data.rows)) setCoverage(data.rows); } })
      .catch(() => { /* Listing checkpoints remain available independently of coverage. */ });
    return () => controller.abort();
  }, []);
  const coverageRegistry = new Map(coverage.map((source) => [source.key, source]));
  const planned = workspace.scan?.sources ?? [];
  const sourceRegistry = new Map(registry.map((source) => [source.key, source]));
  const scanned = new Set(planned.map((source) => source.key));
  return (
    <ul className="scan-source-list">
      {planned.map((source) => <SourceRecoveryRow key={source.key} source={source} registry={sourceRegistry.get(source.key)} coverage={coverageRegistry.get(source.key)} workspace={workspace} />)}
      {registry.filter((source) => !scanned.has(source.key)).map((source) => <SourceRecoveryRow key={source.key} registry={source} coverage={coverageRegistry.get(source.key)} workspace={workspace} />)}
    </ul>
  );
}

export function SourceRecovery({ workspace, sources, observedSources }: {
  workspace: Workspace; sources: Source[]; observedSources: number | null;
}) {
  return (
    <>
      <ScanMessages workspace={workspace} />
      <Panel title="Source Health & Recovery" subtitle="Resume unfinished listing pages or retry eligible failures in the latest run.">
        <div className="scan-body">
          <div className="scan-actions">
            <RetrySources workspace={workspace} label="Retry All Eligible Incomplete Sources" />
            <TextLink to="scan-monitor">Scan Monitor</TextLink>
            <TextLink to="assistance">Review CAPTCHA Tasks</TextLink>
          </div>
          {workspace.scan && !workspace.scan.can_retry ? <p>No failed pages are eligible to retry now. Source details show any cooldown or CAPTCHA requirement.</p> : null}
          <p>Recovery controls reflect the checkpoints and portal access recorded for each source in the latest run.</p>
        </div>
      </Panel>
      <Panel title="Official source registry" subtitle={sources.length ? `${sources.length} cataloged${observedSources == null ? "" : ` · ${count(observedSources)} observed`}` : "Registered sources and their latest reported access."}>
        {sources.length || workspace.scan?.sources.length ? <ScanSources workspace={workspace} registry={sources} /> :
          <Empty icon={Layers3} title="Source registry unavailable">Registry entries appear when the local backend returns them.</Empty>}
      </Panel>
      <ScanHistory latestScanId={workspace.scan?.id} latestStatus={workspace.scan?.status} />
    </>
  );
}

function QueryScope({ query }: { query: PlanQuery }) {
  const title = query.buyer_scope ?? query.consignee_scope ?? query.exact_value;
  return <details className="scan-checkpoints">
    <summary>{title}</summary>
    <div className="scan-body">
      <dl className="scan-facts">
        {query.institution ? <div><dt>Institution</dt><dd>{query.institution}</dd></div> : null}
        {query.parent_organization ? <div><dt>Ministry</dt><dd>{query.parent_organization}</dd></div> : null}
        {query.buyer_state ? <div><dt>Exact buyer state</dt><dd>{query.buyer_state}</dd></div> : null}
        {query.consignee_scope ? <div><dt>Exact consignee state and city</dt><dd>{query.consignee_scope}</dd></div> : null}
        <div><dt>Applicable regions</dt><dd>{query.applicable_regions.length ? query.applicable_regions.map(regionName).join(", ") : "Nationwide"}</dd></div>
        <div><dt>Equipment scope</dt><dd>{query.equipment_scope}</dd></div>
        <div><dt>Official publication</dt><dd>{query.publication_route}</dd></div>
      </dl>
      <p>{query.search_limitations}</p>
      {query.windows.length ? <ul aria-label="GeM closing windows">
        {query.windows.map((window) => <li key={window.checkpoint}>{window.from} through {window.through} IST</li>)}
      </ul> : null}
    </div>
  </details>;
}

function PlannedSourceScope({ source }: { source: PlannedSource }) {
  const held = source.holds.reduce((total, hold) => total + hold.checkpoints.length, 0);
  return <details className="scan-checkpoints">
    <summary>{source.name} · {count(source.starting_pages)} starting checkpoints
      {held ? ` · ${count(held)} held` : ""}
      {source.completed_checkpoints.length ? ` · ${count(source.completed_checkpoints.length)} previously completed` : ""}
    </summary>
    <div className="scan-source-content">
      {source.scope ? <p>{source.scope}</p> : null}
      {source.holds.map((hold) => <div key={`${hold.host}:${hold.block_code ?? "cooldown"}`}>
        <p><strong>{hold.host}</strong> · {hold.block_code ? labelOf(hold.block_code) : "Cooldown"}
          {hold.next_allowed ? ` · Next eligible ${dateTime(hold.next_allowed)}` : ""}</p>
        <ul>{hold.checkpoints.map((checkpoint) => <li key={checkpoint}>{checkpoint}</li>)}</ul>
      </div>)}
      {source.revalidated_checkpoints.length ? <details className="scan-checkpoints">
        <summary>Revalidated routes ({count(source.revalidated_checkpoints.length)})</summary>
        <ul>{source.revalidated_checkpoints.map((item) => <li key={item.checkpoint}>{item.checkpoint} · {item.host}</li>)}</ul>
      </details> : null}
      {source.queries.length ? source.queries.map((query) => <QueryScope key={query.key} query={query} />) :
        <ul>{source.page_scopes.map((page) => <li key={page.key}>{page.title}
          {page.buyers.length ? <ul>{page.buyers.map((buyer) => <li key={buyer}>{buyer}</li>)}</ul> : null}
        </li>)}</ul>}
      {source.completed_checkpoints.length ? <details className="scan-checkpoints">
        <summary>Matching saved checkpoints</summary>
        <ul>{source.completed_checkpoints.map((item) => <li key={item.page_key}>{item.page_key} · {dateTime(item.completed_at)}</li>)}</ul>
      </details> : null}
    </div>
  </details>;
}

function ScanPlanPreview({ plan, disabled, confirm }: { plan: ScanPlan; disabled: boolean; confirm: () => void }) {
  return <Panel title="Scan plan preview" subtitle={scanMode(plan.mode)}>
    <div className="scan-body">
      <dl className="scan-facts">
        <div><dt>Selected regions</dt><dd>{plan.regions.length ? plan.regions.map(regionName).join(", ") : "All configured sources"}</dd></div>
        <div><dt>Included sources</dt><dd>{count(plan.sources.length)}</dd></div>
        <div><dt>Starting checkpoints</dt><dd>{count(plan.starting_pages)}</dd></div>
      </dl>
      <p>{plan.estimate_note}</p>
      {plan.active_scan ? <p>A {scanMode(plan.active_scan.mode)} is {labelOf(plan.active_scan.status).toLowerCase()}. Use the controls below to continue it.</p> : null}
      {plan.sources.map((source) => <PlannedSourceScope key={source.key} source={source} />)}
      {plan.excluded.length ? <details className="scan-checkpoints">
        <summary>Excluded routes ({count(plan.excluded.length)})</summary>
        <ul>{plan.excluded.map((route) => <li key={route.key}><strong>{route.name}</strong> · {route.reason}</li>)}</ul>
      </details> : null}
      {plan.sources.some((source) => source.completed_checkpoints.length) ?
        <p>Starting a new scan checks these pages again. To continue a saved run, use its recovery controls in Scan History.</p> : null}
      <button type="button" className="button scan-primary"
        disabled={disabled || Boolean(plan.active_scan) || !plan.starting_pages} onClick={confirm}>
        <Play size={15} aria-hidden />Start {scanMode(plan.mode)}
      </button>
    </div>
  </Panel>;
}

export function ScanMonitor({ workspace, sources }: { workspace: Workspace; sources: Source[] }) {
  const { scan } = workspace;
  const disabled = workspace.busy || Boolean(workspace.loadError);
  const inProgress = Boolean(scan && activeScanStatuses.includes(scan.status));
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [regions, setRegions] = useState<string[]>([]);
  const [plan, setPlan] = useState<ScanPlan | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);

  function selectRegion(key: string) {
    setRegions((selected) => selected.includes(key) ? selected.filter((value) => value !== key) : [...selected, key]);
    setPlan(null);
    setPlanError(null);
  }

  async function reviewPlan() {
    setReviewing(true);
    setPlan(null);
    setPlanError(null);
    const search = new URLSearchParams({ mode: "comprehensive" });
    for (const region of regions) search.append("regions", region);
    try {
      setPlan(await scanRequest<ScanPlan>(`/plan?${search}`, AbortSignal.timeout(10_000)));
    } catch (error) {
      setPlanError(error instanceof Error ? error.message : "The scan plan could not be read.");
    } finally {
      setReviewing(false);
    }
  }

  async function start(mode: ModeKey, preview?: ScanPlan) {
    setConfirmCancel(false);
    if (await workspace.start(mode, preview?.regions, preview?.plan_key)) setPlan(null);
  }

  return (
    <>
      <ScanMessages workspace={workspace} />
      <Panel title="Scan controls">
        <div className="scan-body">
          <ul className="scan-mode-grid">
            {workspace.modes.map((mode) => (
              <li key={mode.key}>
                <button type="button" className={mode.key === "quick" ? "button scan-primary" : "button"}
                  disabled={disabled || reviewing || scan === undefined || inProgress || !mode.available}
                  aria-describedby={`scan-mode-${mode.key}`}
                  onClick={() => mode.key === "comprehensive" ? void reviewPlan() : void start(mode.key)}>
                  {mode.key === "quick" ? <Play size={15} aria-hidden /> : null}
                  {mode.key === "verify" ? scanMode(mode.key) : `${mode.key === "comprehensive" ? "Review" : "Start"} ${scanMode(mode.key)}`}
                </button>
                <p id={`scan-mode-${mode.key}`}>{mode.detail}</p>
                {mode.key === "comprehensive" ? <fieldset disabled={disabled || inProgress || reviewing}>
                  <legend>Comprehensive scan regions</legend>
                  {scanRegions.map(([key, name]) => <div key={key}><label>
                    <input type="checkbox" checked={regions.includes(key)} onChange={() => selectRegion(key)} /> {name}
                  </label></div>)}
                  {regions.length === 0 ? <p>All configured sources selected.</p> : null}
                </fieldset> : null}
              </li>
            ))}
          </ul>
          {reviewing ? <p role="status">Reading the scan plan…</p> : null}
          {planError ? <p role="alert">{planError}</p> : null}
          {inProgress ? <p>Finish or cancel the current scan before starting another.</p> : null}
        </div>
      </Panel>

      {plan ? <ScanPlanPreview plan={plan} disabled={disabled || inProgress}
        confirm={() => void start("comprehensive", plan)} /> : null}

      <Panel title="Latest scan" action={scan ? <ScanStatus status={scan.status} /> : null}>
        {scan ? <>
          <ScanSummary scan={scan} observedAt={workspace.observedAt} />
          <div className="scan-body scan-run-actions">
            <div className="scan-actions">
              {scan.can_pause ? <button className="button" type="button" disabled={disabled} onClick={() => void workspace.act("pause")}><Pause size={15} aria-hidden />Pause</button> : null}
              {scan.can_resume ? <button className="button" type="button" disabled={disabled} onClick={() => void workspace.act("resume")}><Play size={15} aria-hidden />Resume</button> : null}
              {scan.can_cancel ? <button className="button" type="button" disabled={disabled} onClick={() => setConfirmCancel(true)}><Square size={15} aria-hidden />Cancel scan</button> : null}
              <RetrySources workspace={workspace} label="Retry Failed Jobs" />
              <DownloadScanReport scanId={scan.id} key={scan.id} />
              <TextLink to="tenders">View Results</TextLink>
              <TextLink to="assistance">Review CAPTCHA Tasks</TextLink>
            </div>
            {confirmCancel && scan.can_cancel ? <div className="scan-confirm">
              <p>Cancel this scan? Completed page checkpoints and saved results are kept.</p>
              <div className="scan-actions">
                <button className="button" type="button" onClick={() => setConfirmCancel(false)}>Keep scan</button>
                <button className="button" type="button" disabled={disabled} onClick={async () => {
                  if (await workspace.act("cancel")) setConfirmCancel(false);
                }}>Confirm cancellation</button>
              </div>
            </div> : null}
          </div>
        </> : <Empty icon={Radar} title={workspace.loadError ? "Scan service unavailable" : scan === undefined ? "Loading scan history" : "No scan has been recorded"}>
          {workspace.loadError ? "Check local service readiness and refresh." : scan === undefined ? "Reading the latest scan from the local database." : "Start a Quick Scan to queue listing pages and monitor their checkpoints here."}
        </Empty>}
      </Panel>

      {scan ? <>
        <ScanOperations scan={scan} />
        <Panel title="Source progress" subtitle="Listing checkpoints and registry sources outside the latest run." action={<TextLink to="coverage">Source health and recovery</TextLink>}>
          {scan.sources.length || sources.length ? <ScanSources workspace={workspace} registry={sources} /> :
            <Empty icon={Layers3} title="No sources in this scan">Check the registry for current source access and coverage.</Empty>}
        </Panel>
        <ScanTimeline scan={scan} />
      </> : null}
      <ScanHistory latestScanId={scan?.id} latestStatus={scan?.status} />
    </>
  );
}
