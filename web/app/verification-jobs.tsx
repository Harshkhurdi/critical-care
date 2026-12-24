import { useEffect, useRef, useState } from "react";
import { Badge, count, labelOf, type Tone } from "./dashboard-ui";

const labels = {
  verify: "Verify Tender",
  verify_eligible: "Verify All Eligible Candidates",
  retry_incomplete: "Retry Incomplete Verification",
  recheck_status: "Recheck Official Status",
  recheck_corrigenda: "Recheck Corrigenda",
  retry_failures: "Retry Eligible Failures",
  resume_incomplete: "Resume Incomplete Verification",
  verify_closest: "Verify Closest Candidates",
  reprocess_saved: "Reprocess Saved Documents",
  reprocess_originals: "Reprocess Saved Originals",
  refresh_stale: "Refresh Stale Open Tenders",
} as const;
type Action = keyof typeof labels;
const singleActions = ["verify", "recheck_status", "recheck_corrigenda"] as const;
const batchActions = ["verify_eligible", "verify_closest", "retry_failures", "resume_incomplete", "refresh_stale", "reprocess_originals"] as const;
const states = ["queued", "running", "complete", "partial", "blocked", "failed"] as const;
type State = (typeof states)[number];
export const stageLabels = {
  document: "Original tender document",
  related: "Linked notice or amendment",
  bilaspur_listing: "AIIMS Bilaspur listing",
  rishikesh_listing: "AIIMS Rishikesh listing",
  gem_status: "GeM ongoing status and corrigenda",
  gte_status: "Global tender status",
  gem_cancellation: "GeM cancellation",
  ra_status: "Reverse auction status",
  chamba_submission: "Chamba submission window",
  hll_listing: "HLL listing",
  jammu_listing: "AIIMS Jammu institutional listing",
  skims_listing: "SKIMS listing",
  hmscl_listing: "HMSCL listing",
  amritsar_listing: "GMC Amritsar listing",
  garhwal_listing: "GMC Srinagar Garhwal listing",
  gmsh_listing: "GMSH Sector 16 listing",
  nerchowk_listing: "SLBSGMCH Nerchowk listing",
} as const;
type StageState = State | "excluded" | "not_reached";
type Stage = { kind: keyof typeof stageLabels; state: StageState; code: string | null; detail: string };
type RecoveryStage = {
  step_id: number | null; kind: keyof typeof stageLabels; source_key: string; host: string | null;
  retry_eligible: boolean; reason: string; required_action: string; alternative_hosts: string[];
  transient_attempts: number; next_allowed: string | null;
};
type Job = {
  id: number; tender_id: string; action: Action; state: State; reason: string | null;
  created_at: string; started_at?: string | null; finished_at?: string | null;
  steps?: Stage[]; steps_truncated?: boolean; lease_expired?: boolean;
};
type Snapshot = {
  jobs: Job[];
  counts: Partial<Record<State, number>>;
  summary?: { eligible: number; pending: number; running: number };
  recovery_stages?: RecoveryStage[];
};
const recoveryLabels = {
  retryable_stage: "Eligible for an unfinished-stage retry",
  saved_original_needs_evidence: "Saved original with evidence gaps",
  requires_review: "Needs human review",
  needs_original: "Needs an official original",
  needs_official_status_or_amendment: "Needs status or amendment evidence",
  in_progress: "Queued or running",
  verified_active: "Verified active",
  outside_regions: "Confirmed outside target regions",
  closed_or_expired: "Closed, cancelled, withdrawn, or expired",
  excluded: "Excluded records",
} as const;
type RecoveryCounts = Partial<Record<keyof typeof recoveryLabels, number>>;
const statusTone: Record<State, Tone> = { queued: "neutral", running: "ok", complete: "ok", partial: "warn", blocked: "warn", failed: "bad" };
const stageTone: Record<StageState, Tone> = { ...statusTone, excluded: "warn", not_reached: "neutral" };
const timeFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

function isPending(state: State) {
  return state === "queued" || state === "running";
}

async function jobResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) {
    throw new Error(typeof body?.detail === "string" ? body.detail : `The verification API returned HTTP ${response.status}.`);
  }
  return body as T;
}

function JobStages({ job }: { job: Job }) {
  if (!job.steps?.length) {
    if (!job.steps) return null;
    return <p>{isPending(job.state) ? "Stage results will appear as the worker starts checking sources." : "This job has no recorded stages."}</p>;
  }

  return <details>
    <summary>Verification stages ({job.steps.length}{job.steps_truncated ? "+" : ""})</summary>
    <dl>
      {job.steps.map((stage, index) => <div key={index}>
        <dt>{stageLabels[stage.kind] ?? labelOf(stage.kind)} <Badge tone={stageTone[stage.state]}>{labelOf(stage.state)}</Badge></dt>
        <dd><p>{stage.detail}{stage.code ? <> <code>{stage.code}</code></> : null}</p></dd>
      </div>)}
    </dl>
    {job.steps_truncated ? <p>Showing the first {job.steps.length} stages.</p> : null}
  </details>;
}

function RecoveryStages({ stages }: { stages: RecoveryStage[] }) {
  const eligible = stages.filter((stage) => stage.retry_eligible).length;
  return <details>
    <summary>Unfinished checks ({stages.length}) · {eligible} eligible</summary>
    <ul className="verification-job-list">{stages.map((stage, index) => <li key={stage.step_id ?? `new-${index}`}>
      <div>
        <strong>{stageLabels[stage.kind] ?? labelOf(stage.kind)}</strong>
        <p>{stage.host ?? labelOf(stage.source_key)} · {labelOf(stage.reason)}</p>
        <p>{stage.required_action}</p>
        {stage.transient_attempts ? <p>Temporary failures recorded · {stage.transient_attempts}</p> : null}
        {stage.next_allowed ? <p>Request interval ends {timeFormat.format(new Date(stage.next_allowed))} IST</p> : null}
        {stage.alternative_hosts.length ? <p>Other published sources · {stage.alternative_hosts.join(", ")}</p> : null}
      </div>
      <Badge tone={stage.retry_eligible ? "ok" : "neutral"}>{stage.retry_eligible ? "Eligible" : "Deferred"}</Badge>
    </li>)}</ul>
  </details>;
}

function RecoverySummary({ revision }: { revision: number }) {
  const [open, setOpen] = useState(false);
  const [counts, setCounts] = useState<RecoveryCounts | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void fetch("/backend/verification/gaps", { cache: "no-store", signal: controller.signal })
      .then((response) => jobResponse<{ recovery_counts: RecoveryCounts }>(response))
      .then((report) => { setCounts(report.recovery_counts); setError(""); })
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [open, revision]);
  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Current verification work</summary>
    {error ? <p role="alert">{error}</p> : counts ? <>
      <p>Each stored record appears once. Job totals below include repeated attempts.</p>
      <dl className="verification-job-counts">{Object.entries(recoveryLabels).map(([key, label]) =>
        <div key={key}><dt>{label}</dt><dd>{count(counts[key as keyof RecoveryCounts] ?? 0)}</dd></div>)}</dl>
    </> : <p role="status">Loading current verification work…</p>}
  </details>;
}

export function VerificationJobs({ tenderId, tenderLabels, onFinished }: {
  tenderId?: string; tenderLabels?: ReadonlyMap<string, string>; onFinished: () => void;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [readError, setReadError] = useState("");
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = useState<Action | null>(null);
  const [revision, setRevision] = useState(0);
  const previousJobs = useRef<Map<number, State> | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number;
    let request: AbortController;
    const parameters = new URLSearchParams({ limit: "50" });
    if (tenderId) parameters.set("tender_id", tenderId);

    async function load() {
      request = new AbortController();
      const timeout = window.setTimeout(() => request.abort(), 7500);
      let pollDelay = 15_000;
      try {
        const response = await fetch(`/backend/verification/jobs?${parameters}`, { cache: "no-store", signal: request.signal });
        const next = await jobResponse<Snapshot>(response);
        if (cancelled) return;
        const previous = previousJobs.current;
        previousJobs.current = new Map(next.jobs.map((job) => [job.id, job.state]));
        if (previous && next.jobs.some((job) => !isPending(job.state) && previous.get(job.id) !== job.state)) onFinished();
        setSnapshot(next);
        setReadError("");
        if ((next.counts.queued ?? 0) || (next.counts.running ?? 0)) pollDelay = 2500;
      } catch (error) {
        if (!cancelled) setReadError(error instanceof Error ? error.message : "Verification progress could not be loaded.");
      } finally {
        window.clearTimeout(timeout);
        if (!cancelled) timer = window.setTimeout(load, pollDelay);
      }
    }

    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      request?.abort();
    };
  }, [tenderId, revision, onFinished]);

  async function enqueue(action: Action) {
    if (busy) return;
    setBusy(action);
    setMessage(null);
    try {
      const response = await fetch("/backend/verification/jobs", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(15_000),
        body: JSON.stringify({ action, ...(["verify_closest", "refresh_stale", "reprocess_originals"].includes(action) ? { limit: 20 } : {}), ...(tenderId ? { tender_id: tenderId } : {}) }),
      });
      const { queued, eligible } = await jobResponse<{ queued: number; eligible: number }>(response);
      const jobText = queued === 1 ? "job" : "jobs";
      setMessage({ text: queued ? `${count(queued)} verification ${jobText} queued.` : eligible ? "Eligible work is already queued or running." : "No records are eligible for this action." });
      setRevision((value) => value + 1);
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "The verification request could not be recorded.", error: true });
    } finally {
      setBusy(null);
    }
  }

  return <div className="verification-jobs">
    <div className="verification-job-actions">
      {(tenderId ? singleActions : batchActions).map((action) => <button key={action} className="button" type="button"
        disabled={Boolean(busy)} onClick={() => void enqueue(action)}>{busy === action ? "Queuing…" : labels[action]}</button>)}
      {!tenderId ? <a className="text-link" href="/backend/verification/gaps?include_inventory=true"
        download="criticalcare-verification-gaps.json">Verification gap report</a> : null}
      {tenderId && snapshot?.summary?.eligible ? <button className="button" type="button"
        disabled={Boolean(busy)} onClick={() => void enqueue("verify_eligible")}>Run eligible checks</button> : null}
    </div>
    {message ? <p className="verification-job-message" role={message.error ? "alert" : "status"}>{message.text}</p> : null}
    {readError ? <div className="verification-job-message" role="status">
      <p>{readError}{snapshot ? " Showing the last successful update." : ""}</p>
      <button className="button" type="button" onClick={() => setRevision((value) => value + 1)}>Retry progress</button>
    </div> : null}
    {!tenderId ? <RecoverySummary revision={revision} /> : null}
    {tenderId && snapshot?.recovery_stages?.length ? <RecoveryStages stages={snapshot.recovery_stages} /> : null}
    {!tenderId && snapshot?.summary ? (
      <dl className="verification-job-counts" aria-label="Current verification queue">
        <div><dt>Eligible to queue</dt><dd>{count(snapshot.summary.eligible)}</dd></div>
        <div><dt>Queued</dt><dd>{count(snapshot.summary.pending)}</dd></div>
        <div><dt>Running</dt><dd>{count(snapshot.summary.running)}</dd></div>
      </dl>
    ) : null}
    {snapshot && !tenderId ? <dl className="verification-job-counts" aria-label="Verification attempts">
      {states.filter((state) => !snapshot.summary || !isPending(state)).map((state) => (
        <div key={state}><dt>{labelOf(state)}</dt><dd>{count(snapshot.counts[state] ?? 0)}</dd></div>
      ))}
    </dl> : null}
    {snapshot?.jobs.length ? <details open={!tenderId}>
      <summary>Recent verification jobs ({snapshot.jobs.length})</summary>
      <ul className="verification-job-list">{snapshot.jobs.map((job) => {
        const time = job.finished_at ?? job.started_at ?? job.created_at;
        const formatted = Number.isNaN(Date.parse(time)) ? null : timeFormat.format(new Date(time));
        return <li key={job.id}>
          <div><strong>{labels[job.action] ?? labelOf(job.action)}</strong>{!tenderId ? <p>{tenderLabels?.get(job.tender_id) ?? job.tender_id}</p> : null}
            {job.lease_expired ? <p>The worker lease expired. Waiting for a worker to resume this job.</p> : job.reason ? <p>{job.reason}</p> : null}
            {formatted ? <time dateTime={time}>{formatted} IST</time> : null}
            <JobStages job={job} />
          </div>
          <Badge tone={job.lease_expired ? "warn" : statusTone[job.state]}>{job.lease_expired ? "Awaiting worker" : labelOf(job.state)}</Badge>
        </li>;
      })}</ul>
    </details> : snapshot ? <p className="verification-job-message">No verification jobs have been recorded.</p> : !readError ? <p className="verification-job-message" role="status">Loading verification progress…</p> : null}
  </div>;
}
