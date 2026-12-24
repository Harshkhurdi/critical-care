"use client";

import { useEffect, useState } from "react";
import { Badge, Panel, labelOf, safeSource } from "./dashboard-ui";

type CanarySource = {
  key: string; name: string; state: string; detail: string; scope: string;
  last_checked_at: string | null; recovered: boolean; mirrors: { label: string; url: string }[];
};
type CanaryReport = {
  sources: CanarySource[]; alerts: { key: string; message: string; kind: string; at: string; scan_id: string }[];
  automatic_enabled: boolean; next_due_at: string | null;
};
const time = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

export function CanaryMonitor() {
  const [report, setReport] = useState<CanaryReport | null>(null);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/backend/coverage/canaries", { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error();
      const data = await response.json() as CanaryReport;
      if (!Array.isArray(data.sources) || !Array.isArray(data.alerts)) throw new Error();
      setReport(data);
      setError("");
    }).catch(() => { if (!controller.signal.aborted) setError("Canary status is unavailable."); });
    return () => controller.abort();
  }, [revision]);
  async function check() {
    if (busy) return;
    setBusy(true); setMessage(""); setError("");
    try {
      const response = await fetch("/backend/coverage/canaries/check", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "No eligible check could be queued.");
      setMessage(`Queued ${result.sources.length} reviewed listing checks. Monitor their progress in Scan Monitor.`);
      setRevision((value) => value + 1);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Canary checks are unavailable."); }
    finally { setBusy(false); }
  }
  const eligible = report?.sources.some((source) => ["eligible", "reachable", "checked_empty", "failed"].includes(source.state));
  return <Panel title="Publisher recovery checks" subtitle="Bounded checks use the normal scanner. Restricted or unreviewed routes are never probed."
    action={<button type="button" className="button" disabled={busy || !eligible} onClick={() => void check()}>{busy ? "Queueing…" : "Check reviewed portals now"}</button>}>
    {report ? <>
      <p>{report.automatic_enabled ? `Weekly checks enabled${report.next_due_at ? ` · Next ${time.format(new Date(report.next_due_at))} IST` : ""}` : "Weekly checks are off until a local scan schedule is enabled."}</p>
      {report.alerts.map((alert) => <p role="status" key={`${alert.key}:${alert.kind}:${alert.scan_id}`}><strong>{labelOf(alert.kind)}:</strong> {alert.message}</p>)}
      <details><summary>{report.sources.length} monitored authorities</summary>
        <ul className="checks">{report.sources.map((source) => <li key={source.key}><div>
          <strong>{source.name || labelOf(source.key)}</strong><p>{source.scope} · {source.detail}</p>
          <small>{source.last_checked_at ? `${time.format(new Date(source.last_checked_at))} IST` : "No measured check"}</small>
          {source.mirrors?.length ? <ul>{source.mirrors.map((mirror) => { const href = safeSource(mirror.url); return <li key={`${mirror.label}:${mirror.url}`}>{href ? <a href={href} target="_blank" rel="noreferrer">{mirror.label}</a> : mirror.label}</li>; })}</ul> : null}
        </div><Badge tone={source.recovered || source.state === "reachable" ? "ok" : source.state === "failed" ? "warn" : "neutral"}>{labelOf(source.state)}</Badge></li>)}</ul>
      </details>
    </> : null}
    {message ? <p role="status">{message}</p> : null}{error ? <p role="alert">{error}</p> : null}
    <button type="button" className="button" onClick={() => setRevision((value) => value + 1)}>Refresh recovery checks</button>
  </Panel>;
}
