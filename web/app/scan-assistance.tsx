import { ArrowUpRight, CircleHelp, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, Empty, Panel, TextLink, labelOf, safeSource } from "./dashboard-ui";
import { PortalHolds } from "./portal-holds";

type AssistanceTask = {
  id: string; scan_id: string; source_key: string; name: string; url: string | null;
  page_number: number | null; page_key: string | null; reason: string; detected_at: string;
  status: "open" | "deferred" | "resolved"; last_checkpoint: number | null; session_state: "manual_only";
};
type TaskAction = "defer" | "reopen" | "resolve";
const dateTime = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "medium", timeZone: "Asia/Kolkata" });

async function fetchTasks(signal: AbortSignal, change?: { id: string; action: TaskAction }) {
  const path = change ? `/${encodeURIComponent(change.id)}/actions` : "";
  const response = await fetch(`/backend/assistance${path}`, {
    cache: "no-store", signal,
    ...(change ? {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: change.action }),
    } : {}),
  });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(typeof result?.detail === "string" ? result.detail : `The assistance API returned HTTP ${response.status}.`);
  }
  return ((await response.json()) as { tasks: AssistanceTask[] }).tasks;
}

export function ScanAssistance() {
  const [tasks, setTasks] = useState<AssistanceTask[] | null>(null);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    let current = true;
    fetchTasks(controller.signal).then(
      (result) => { if (current) { setTasks(result); setError(""); } },
      (failure: Error) => { if (current) setError(failure.message || "The assistance queue could not be loaded."); },
    ).finally(() => window.clearTimeout(timeout));
    return () => {
      current = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [revision]);

  async function act(task: AssistanceTask, action: TaskAction) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setTasks(await fetchTasks(AbortSignal.timeout(10_000), { id: task.id, action }));
      setConfirm(null);
      setNotice("Manual task updated.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The task update could not be confirmed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    <Panel title="CAPTCHA tasks" subtitle="Official portals that require human verification." action={
      <button type="button" className="button" disabled={busy} onClick={refresh}>
        <RefreshCw size={15} aria-hidden />Refresh tasks
      </button>
    }>
      <div className="scan-body">
        <p>See Portal access holds for assisted browser availability. You can also complete verification directly at the official portal and import downloaded documents from the tender detail view.</p>
        <div className="scan-actions"><TextLink to="tenders">Open tenders</TextLink><TextLink to="coverage">Source health and recovery</TextLink></div>
        {error ? <p role="alert">{error}</p> : null}
        {notice ? <p role="status">{notice}</p> : null}
      </div>
      {tasks?.length ? <ul className="scan-assistance-list">
        {tasks.map((task) => {
          const url = safeSource(task.url);
          const date = new Date(task.detected_at);
          return (
            <li key={task.id}>
              <div className="scan-assistance-header">
                <div><strong>{task.name}</strong><p>{task.reason}</p></div>
                <Badge tone={task.status === "open" ? "warn" : task.status === "resolved" ? "ok" : "neutral"}>{labelOf(task.status)}</Badge>
              </div>
              <dl className="scan-facts">
                <div><dt>Affected listing page</dt><dd>{task.page_number ?? "Unavailable"}</dd></div>
                <div><dt>Last completed checkpoint</dt><dd>{task.last_checkpoint ?? "None in this run"}</dd></div>
                <div><dt>Session</dt><dd>Manual retrieval</dd></div>
                <div><dt>Detected</dt><dd>{Number.isNaN(date.getTime()) ? "—" : <time dateTime={task.detected_at}>{dateTime.format(date)} IST</time>}</dd></div>
              </dl>
              <div className="scan-actions">
                {url ? <a className="button" href={url} target="_blank" rel="noreferrer">Open Official Portal<ArrowUpRight size={15} aria-hidden /></a> : null}
                {task.status === "open" ? <button className="button" type="button" disabled={busy} onClick={() => void act(task, "defer")}>Defer</button> : null}
                {task.status === "deferred" ? <button className="button" type="button" disabled={busy} onClick={() => void act(task, "reopen")}>Reopen task</button> : null}
                {task.status !== "resolved" && confirm !== task.id ? <button className="button" type="button" disabled={busy} onClick={() => setConfirm(task.id)}>Mark Manual Task Complete</button> : null}
              </div>
              {confirm === task.id && task.status !== "resolved" ? <div className="scan-confirm">
                <p>Record the manual task as complete. The portal restriction and scan checkpoints stay in place.</p>
                <div className="scan-actions">
                  <button type="button" className="button" onClick={() => setConfirm(null)}>Keep task open</button>
                  <button type="button" className="button scan-primary" disabled={busy} onClick={() => void act(task, "resolve")}>Record completion</button>
                </div>
              </div> : null}
            </li>
          );
        })}
      </ul> : <Empty icon={CircleHelp} title={tasks ? "No recorded CAPTCHA tasks" : error ? "Assistance queue unavailable" : "Loading assistance tasks"}>
        {tasks ? "When a scanner detects a CAPTCHA, the affected operation appears here." : error ? "Refresh tasks to try again." : "Reading recorded tasks from the local backend."}
      </Empty>}
    </Panel>
    <PortalHolds onActionSuccess={refresh} />
    </>
  );
}
