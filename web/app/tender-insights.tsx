import { useEffect, useState } from "react";
import { Empty, Panel, TextLink, count } from "./dashboard-ui";

type SourceInsight = {
  key: string;
  name: string;
  newly_discovered: number;
  verified_active: number;
  planned_pages: number;
  completed_pages: number;
  failed_pages: number;
  captcha_pages: number;
  last_completed_at: string | null;
};

type Snapshot = {
  days: number;
  since: string;
  as_of: string;
  sources: SourceInsight[];
  verification: { awaiting: number; without_documents: number; queued_or_running: number; needs_attention: number };
  document_activity?: { official_originals: number; completed_document_checks: number;
    document_checks_needing_attention: number; recorded_amendments: number; recorded_extensions: number };
  buyers: { buyer: string; newly_discovered: number }[];
  tenders_with_buyer: number;
  buyer_count: number;
  weekly_activity?: { week: string; discoveries: number; completed_pages: number; failed_pages: number;
    jobs_finished: number; jobs_complete: number; retry_jobs_finished: number; retry_jobs_complete: number;
    official_original_bytes: number; original_checks: number; original_checks_complete: number;
    job_seconds: number; terminal_notices: number }[];
  processing_stages?: { stage: string; first_measured_at: string; last_measured_at: string;
    calls: number; failures: number; retried_calls: number; duration_us: number; byte_length: number | null }[];
};

type Result = { key: string; snapshot: Snapshot } | { key: string; error: string };

const dateFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" });
const dateTimeFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

export function TenderInsights({ refreshKey = 0 }: { refreshKey?: number }) {
  const [days, setDays] = useState("30");
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const requestKey = `${days}/${refreshKey}/${retry}`;

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10_000);
    let cancelled = false;
    async function load() {
      try {
        const response = await fetch(`/backend/insights?days=${days}`, { cache: "no-store", signal: controller.signal });
        const body = await response.json().catch(() => null);
        if (!response.ok || !body) {
          throw new Error(typeof body?.detail === "string" ? body.detail : "The local insights service is unavailable.");
        }
        if (!cancelled) setResult({ key: requestKey, snapshot: body as Snapshot });
      } catch (error) {
        if (!cancelled) setResult({ key: requestKey, error: controller.signal.aborted ? "The insights request timed out." :
          error instanceof Error ? error.message : "The local insights service is unavailable." });
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [days, requestKey]);

  const current = result?.key === requestKey ? result : null;
  const snapshot = current && "snapshot" in current ? current.snapshot : null;
  const coveredSources = snapshot?.sources.filter((source) => source.completed_pages > 0).length ?? 0;
  const discoveries = snapshot?.sources.reduce((total, source) => total + source.newly_discovered, 0) ?? 0;
  const period = snapshot ? `${dateFormat.format(new Date(snapshot.since))} to ${dateFormat.format(new Date(snapshot.as_of))} IST` : "";
  const backlog = snapshot?.verification;
  const documents = snapshot?.document_activity;

  return <>
    <Panel title="Source yield and scan outcomes" subtitle={snapshot ?
      `${period}. At least one scan page completed for ${count(coveredSources)} of ${count(snapshot.sources.length)} registered sources.` :
      "Tender discoveries and saved scan checkpoints by source."} action={
      <select aria-label="Insights period" value={days} onChange={(event) => setDays(event.target.value)}>
        <option value="7">Last 7 days</option>
        <option value="30">Last 30 days</option>
        <option value="90">Last 90 days</option>
        <option value="365">Last 365 days</option>
      </select>
    }>
      {!current ? <div role="status"><Empty title="Loading insights">Reading saved records from local PostgreSQL.</Empty></div> : null}
      {current && "error" in current ? <Empty title="Insights unavailable">
        <span role="alert">{current.error}</span>{" "}<button type="button" className="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
      </Empty> : null}
      {snapshot?.sources.length ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Source yield and scan outcome table">
          <table>
            <caption className="visually-hidden">Saved discoveries by primary source and checkpoints from scans begun in the selected period</caption>
            <thead><tr><th scope="col">Source</th><th scope="col">Newly discovered</th><th scope="col">Verified active now</th>
              <th scope="col">Pages completed / planned</th><th scope="col">Pages failed</th><th scope="col">Of those, CAPTCHA</th>
              <th scope="col">Last page completed</th></tr></thead>
            <tbody>{snapshot.sources.map((source) => <tr key={source.key}>
              <td>{source.name}</td><td>{count(source.newly_discovered)}</td><td>{count(source.verified_active)}</td>
              <td>{source.planned_pages ? `${count(source.completed_pages)} / ${count(source.planned_pages)}` : "No pages planned"}</td>
              <td>{count(source.planned_pages ? source.failed_pages : null)}</td>
              <td>{count(source.planned_pages ? source.captcha_pages : null)}</td>
              <td>{source.last_completed_at ? <time dateTime={source.last_completed_at}>
                {dateTimeFormat.format(new Date(source.last_completed_at))} IST
              </time> : "—"}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <div className="field-row"><span>Discoveries use each record’s primary source. Page counts reflect the current checkpoints for scans started in this period.</span>
          <TextLink to="coverage">Coverage &amp; recovery</TextLink></div>
      </> : snapshot ? <Empty title="No sources registered">Source yield will appear after the local source registry is set up.</Empty> : null}
    </Panel>

    {snapshot && backlog ? <div className="split-grid">
      <Panel title="Verification backlog" subtitle="Awaiting Verification records from the tender register. Counts can overlap."
        action={<TextLink to="review-queue">Review queue</TextLink>}>
        <ul className="breakdown">
          <li>Awaiting verification<strong className="dimension-count">{count(backlog.awaiting)}</strong></li>
          <li>Without a saved document<strong className="dimension-count">{count(backlog.without_documents)}</strong></li>
          <li>Verification queued or running<strong className="dimension-count">{count(backlog.queued_or_running)}</strong></li>
          <li>Latest job partial, blocked or failed<strong className="dimension-count">{count(backlog.needs_attention)}</strong></li>
        </ul>
      </Panel>
      <Panel title="Recorded buyer activity" subtitle={`${count(snapshot.tenders_with_buyer)} of ${count(discoveries)} new records have a saved buyer name.${
        snapshot.buyer_count > snapshot.buyers.length ? ` Showing ${count(snapshot.buyers.length)} of ${count(snapshot.buyer_count)} buyer names.` : ""
      }`}>
        {snapshot.buyers.length ? <ul className="breakdown">{snapshot.buyers.map((row) => <li key={row.buyer}>
          <span>{row.buyer}</span><strong className="dimension-count">{count(row.newly_discovered)}</strong>
        </li>)}</ul> : <Empty title="No buyer names recorded">Buyer names appear here when they’re saved on tenders first seen in this period.</Empty>}
      </Panel>
    </div> : null}
    {documents ? <Panel title="Official documents and amendments" subtitle={`Work recorded during ${period}`}>
      <ul className="breakdown">
        <li>Distinct official originals retrieved<strong className="dimension-count">{count(documents.official_originals)}</strong></li>
        <li>Completed document checks<strong className="dimension-count">{count(documents.completed_document_checks)}</strong></li>
        <li>Document checks needing attention<strong className="dimension-count">{count(documents.document_checks_needing_attention)}</strong></li>
        <li>Tenders with a recorded effective amendment<strong className="dimension-count">{count(documents.recorded_amendments)}</strong></li>
        <li>Tenders with a recorded automatic deadline extension<strong className="dimension-count">{count(documents.recorded_extensions)}</strong></li>
      </ul>
    </Panel> : null}
    {snapshot?.weekly_activity?.length ? <Panel title="Weekly procurement activity" subtitle="Weeks with saved activity. Completion counts use recorded attempts.">
      <div className="table-scroll" role="region" aria-label="Weekly procurement activity" tabIndex={0}>
        <table><thead><tr><th scope="col">Week of</th><th scope="col">Discoveries</th><th scope="col">Pages completed / failed</th>
          <th scope="col">Verifications completed / finished</th><th scope="col">Retries completed / finished</th>
          <th scope="col">Original checks completed / finished</th><th scope="col">New original volume</th>
          <th scope="col">Verification run time</th><th scope="col">Closed, cancelled or withdrawn</th></tr></thead>
          <tbody>{snapshot.weekly_activity.map((week) => <tr key={week.week}>
            <th scope="row"><time dateTime={week.week}>{dateFormat.format(new Date(week.week))}</time></th><td>{count(week.discoveries)}</td>
            <td>{count(week.completed_pages)} / {count(week.failed_pages)}</td><td>{count(week.jobs_complete)} / {count(week.jobs_finished)}</td>
            <td>{count(week.retry_jobs_complete)} / {count(week.retry_jobs_finished)}</td><td>{count(week.original_checks_complete)} / {count(week.original_checks)}</td>
            <td>{(week.official_original_bytes / 1024 ** 2).toLocaleString("en-IN", { maximumFractionDigits: 2 })} MiB</td>
            <td>{count(Math.round(week.job_seconds / 60))} min</td><td>{count(week.terminal_notices)}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </Panel> : null}
    {snapshot ? <Panel title="Processing times" subtitle="Measured during recorded work in the selected period. Detailed timings are retained for up to 30 days.">
      {snapshot.processing_stages?.length ? <div className="table-scroll" role="region" aria-label="Processing times" tabIndex={0}>
        <table><thead><tr><th scope="col">Stage</th><th scope="col">Measured dates (IST)</th><th scope="col">Calls</th>
          <th scope="col">Failures</th><th scope="col">Calls on retry</th><th scope="col">Mean duration</th><th scope="col">Measured volume</th></tr></thead>
          <tbody>{snapshot.processing_stages.map((stage) => <tr key={stage.stage}>
            <th scope="row">{stage.stage.replaceAll("_", " ")}</th>
            <td>{dateFormat.format(new Date(stage.first_measured_at))} – {dateFormat.format(new Date(stage.last_measured_at))}</td>
            <td>{count(stage.calls)}</td><td>{count(stage.failures)}</td><td>{count(stage.retried_calls)}</td>
            <td>{(stage.duration_us / stage.calls / 1000).toLocaleString("en-IN", { maximumFractionDigits: 2 })} ms</td>
            <td>{stage.byte_length === null ? "—" : `${(stage.byte_length / 1024).toLocaleString("en-IN", { maximumFractionDigits: 2 })} KiB`}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty title="No processing times recorded">Measurements appear as scans and document checks run.</Empty>}
    </Panel> : null}
  </>;
}
