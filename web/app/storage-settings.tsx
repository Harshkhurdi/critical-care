"use client";

import { useEffect, useState } from "react";
import { Database, Download, HardDrive } from "lucide-react";
import { Panel } from "./dashboard-ui";
import "./storage-settings.css";

type Settings = {
  temporary_days: number; backup_retention: number; backup_interval_hours: 0 | 24 | 168;
  temporary_budget_bytes?: number; original_budget_bytes?: number; logs_cache_budget_bytes?: number;
  disposable_days?: number; log_retention_days?: number;
};
type Original = { digest: string; kind: string; bytes: number; pinned: boolean; filename: string | null; reference_count: number };
type Originals = { total: number; documents: Original[] };
type Budget = { used_bytes: number; limit_bytes: number; over_budget_bytes: number };
type StorageSample = { observed_at: string; postgres_bytes: number; protected_bytes: number; temporary_bytes: number; logs_cache_bytes: number };
type Backup = { id: string; kind: "database" | "complete"; filename: string; created_at: string; bytes: number; sha256?: string | null };
type PostgresDiagnostics = {
  autovacuum_enabled: boolean;
  tables: { name: string; table_bytes: number; index_bytes: number; last_autovacuum: string | null }[];
  indexes: { name: string; table_name: string; bytes: number }[];
  wal: { generated_bytes_since_reset: number | null; stats_reset_at: string | null; retained_bytes: number | null };
  observation_payloads: { sampled_rows: number; has_older_rows: boolean; repeated_payload_rows: number };
};
type Storage = {
  disk_free: number; disk_total: number; low_disk_threshold: number;
  postgres_bytes: number; temporary_bytes: number; browser_bytes: number; log_bytes: number;
  protected_documents: { bytes: number; count: number; pinned_count?: number }; backups: Backup[]; settings: Settings;
  budgets?: { temporary: Budget; originals: Budget; logs_cache: Budget }; warnings?: string[]; daily_samples?: StorageSample[];
  postgres_diagnostics?: PostgresDiagnostics;
  activity: { at: string; kind: string; detail: string; bytes: number }[];
  last_reset?: { completed_at: string; steps: string[]; file_bytes_removed: number; backup_file?: string } | null;
};

function size(bytes: number) {
  if (bytes === 0) return "0 B";
  const exponent = Math.min(3, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(bytes / 1024 ** exponent)} ${["B", "KiB", "MiB", "GiB"][exponent]}`;
}

function PostgresStorage({ diagnostics }: { diagnostics: PostgresDiagnostics }) {
  const { wal, observation_payloads: payloads } = diagnostics;
  return <details>
    <summary>PostgreSQL storage detail</summary>
    <dl className="storage-readouts">
      <div><dt>Autovacuum</dt><dd>{diagnostics.autovacuum_enabled ? "Enabled" : "Disabled"}</dd></div>
      <div><dt>Cluster WAL retained</dt><dd>{wal.retained_bytes == null ? "Unavailable" : size(wal.retained_bytes)}</dd></div>
      <div><dt>Cluster WAL generated since statistics reset</dt><dd>{wal.generated_bytes_since_reset == null ? "Unavailable" : size(wal.generated_bytes_since_reset)}</dd></div>
      <div><dt>Repeated raw payloads {payloads.has_older_rows ? "in recent sample" : "in observations"}</dt><dd>{payloads.repeated_payload_rows} of {payloads.sampled_rows}</dd></div>
    </dl>
    {wal.stats_reset_at ? <p>WAL statistics since {date.format(new Date(wal.stats_reset_at))} IST.</p> : null}
    <ul className="checks" aria-label="PostgreSQL table sizes">
      {diagnostics.tables.map((table) => <li key={table.name}>
        <div><strong>{table.name}</strong><p>{size(table.table_bytes)} table · {size(table.index_bytes)} indexes</p></div>
        {table.last_autovacuum ? <time dateTime={table.last_autovacuum}>Last autovacuum {date.format(new Date(table.last_autovacuum))} IST</time> : null}
      </li>)}
    </ul>
    <details><summary>Individual index sizes</summary><ul className="checks">
      {diagnostics.indexes.map((index) => <li key={`${index.table_name}:${index.name}`}><div><strong>{index.name}</strong><p>{index.table_name}</p></div><span>{size(index.bytes)}</span></li>)}
    </ul></details>
  </details>;
}

const date = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

async function api<T>(path = "", options?: RequestInit): Promise<T> {
  const response = await fetch(`/backend/storage${path}`, { cache: "no-store", ...options });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(typeof problem?.detail === "string" ? problem.detail : "The local storage operation failed.");
  }
  return response.json();
}

function send(method: string, data: object): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

const originalsPerPage = 25;
const mib = 1024 ** 2;
const budgetFields = [
  ["temporary", "temporary_budget_bytes", "Temporary downloads and PDFs"],
  ["originals", "original_budget_bytes", "Protected originals"],
  ["logs_cache", "logs_cache_budget_bytes", "Logs and browser cache"],
] as const;

function ProtectedOriginals({ pinnedCount, refreshStorage }: { pinnedCount: number; refreshStorage: () => Promise<void> }) {
  const [originals, setOriginals] = useState<Originals | null>(null);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function update(next: number, document?: Original) {
    setBusy(true);
    setError("");
    try {
      if (document) await api(`/documents/${document.digest}/pin`, send("PUT", { pinned: !document.pinned }));
      const page = api<Originals>(`/documents?offset=${next}&limit=${originalsPerPage}`);
      if (document) {
        const [updated] = await Promise.all([page, refreshStorage()]);
        setOriginals(updated);
      } else {
        setOriginals(await page);
      }
      setOffset(next);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Protected originals are unavailable.");
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => {
    if (event.currentTarget.open && !originals && !busy) void update(0);
  }}>
    <summary>Protected originals · {pinnedCount} pinned</summary>
    {error ? <p role="alert">{error}</p> : null}
    {busy ? <p role="status">Updating protected originals…</p> : null}
    {originals ? <>
      {originals.total ? <p>Showing {offset + 1}–{offset + originals.documents.length} of {originals.total}</p> : <p>No protected originals have been saved.</p>}
      <ul className="checks">{originals.documents.map((document) => <li key={document.digest}>
        <div><strong>{document.filename || document.digest}</strong><p>{size(document.bytes)} · {document.reference_count} tender references</p></div>
        <button className="button" disabled={busy} aria-label={`${document.pinned ? "Unpin" : "Pin"} ${document.filename || document.digest}`}
          onClick={() => void update(offset, document)}>{document.pinned ? "Unpin" : "Pin"}</button>
      </li>)}</ul>
      <div className="storage-actions">
        <button className="button" disabled={busy || offset === 0} onClick={() => void update(offset - originalsPerPage)}>Previous originals</button>
        <button className="button" disabled={busy || offset + originalsPerPage >= originals.total} onClick={() => void update(offset + originalsPerPage)}>Next originals</button>
      </div>
    </> : null}
  </details>;
}

export function StorageSettings() {
  const [storage, setStorage] = useState<Storage | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [confirmHistory, setConfirmHistory] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void api<Storage>("", { signal: controller.signal }).then((report) => {
      setStorage(report);
      setSettings(report.settings);
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Storage is unavailable.");
    });
    return () => controller.abort();
  }, []);

  async function run<T>(action: () => Promise<T>, success: string | ((result: T) => string)) {
    setPending(true);
    setError("");
    setMessage("");
    try {
      const result = await action();
      const report = await api<Storage>();
      setStorage(report);
      setSettings(report.settings);
      setMessage(typeof success === "string" ? success : success(result));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Storage is unavailable.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Panel title="Storage and backups" subtitle="Manage the database and files on this Mac.">
      {error ? <p role="alert">{error}</p> : null}
      {message ? <p role="status">{message}</p> : null}
      {!storage || !settings ? <p>{error ? "Storage information could not be loaded." : "Checking local storage…"}</p> : <>
        {storage.disk_free < storage.low_disk_threshold ? <p role="alert">Disk space is below the automatic download and backup threshold.</p> : null}
        <dl className="storage-readouts">
          {[
            ["Available disk", `${size(storage.disk_free)} of ${size(storage.disk_total)}`],
            ["PostgreSQL", size(storage.postgres_bytes)],
            ["Protected originals", `${size(storage.protected_documents.bytes)} · ${storage.protected_documents.count}`],
            ["Temporary and browser data", size(storage.temporary_bytes + storage.browser_bytes)],
            ["Service logs", size(storage.log_bytes)],
            ["Backups", size(storage.backups.reduce((sum, backup) => sum + backup.bytes, 0))],
          ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
        {storage.warnings?.map((warning) => <p key={warning} role="status">{warning}</p>)}
        {storage.budgets ? <dl className="storage-readouts">
          {budgetFields.map(([kind, , label]) => {
            const budget = storage.budgets![kind];
            return <div key={kind}><dt>{label} budget</dt><dd>{size(budget.used_bytes)} of {size(budget.limit_bytes)}</dd></div>;
          })}
        </dl> : null}
        {storage.protected_documents.pinned_count !== undefined ? <ProtectedOriginals pinnedCount={storage.protected_documents.pinned_count}
          refreshStorage={async () => setStorage(await api<Storage>())} /> : null}
        {storage.postgres_diagnostics ? <PostgresStorage diagnostics={storage.postgres_diagnostics} /> : null}
        {storage.daily_samples?.length ? <details><summary>Daily storage measurements</summary><ul className="checks">
          {storage.daily_samples.map((sample) => <li key={sample.observed_at}><div>
            <strong>{date.format(new Date(sample.observed_at))} IST</strong>
            <p>{size(sample.postgres_bytes)} database · {size(sample.protected_bytes)} originals · {size(sample.temporary_bytes)} temporary · {size(sample.logs_cache_bytes)} logs and cache</p>
          </div></li>)}
        </ul></details> : null}
        <form className="storage-form" onSubmit={(event) => {
          event.preventDefault();
          void run(() => api("/settings", send("PUT", settings)), "Storage settings saved.");
        }}>
          <label>Keep temporary files (days)<input type="number" min={1} max={30} required value={settings.temporary_days}
            onChange={(event) => setSettings({ ...settings, temporary_days: Number(event.target.value) })} /></label>
          <label>Backups to retain<input type="number" min={1} max={30} required value={settings.backup_retention}
            onChange={(event) => setSettings({ ...settings, backup_retention: Number(event.target.value) })} /></label>
          <label>Database backup schedule<select value={settings.backup_interval_hours}
            onChange={(event) => setSettings({ ...settings, backup_interval_hours: Number(event.target.value) as Settings["backup_interval_hours"] })}>
            <option value={0}>Off</option><option value={24}>Daily while running</option><option value={168}>Weekly while running</option>
          </select></label>
          {budgetFields.map(([kind, setting, label]) => settings[setting] === undefined ? null :
            <label key={kind}>{label} budget (MiB)<input type="number" min={1} max={Math.floor((2 ** 53 - 1) / mib)} step="any" required
              value={settings[setting] / mib} onChange={(event) => setSettings({ ...settings, [setting]: Math.round(Number(event.target.value) * mib) })} /></label>)}
          {settings.disposable_days === undefined ? null : <label>Disposable PDF retention (days)
            <input type="number" min={1} max={365} required value={settings.disposable_days}
              onChange={(event) => setSettings({ ...settings, disposable_days: Number(event.target.value) })} /></label>}
          {settings.log_retention_days === undefined ? null : <label>Archived log retention (days)
            <input type="number" min={1} max={365} required value={settings.log_retention_days}
              onChange={(event) => setSettings({ ...settings, log_retention_days: Number(event.target.value) })} /></label>}
          <button className="button" disabled={pending}>Save settings</button>
        </form>
        <div className="storage-actions">
          <button className="button" type="button" disabled={pending} onClick={() => void run(
            () => api<{ reclaimed_bytes: number; files_removed: number }>("/cleanup", send("POST", {})),
            (result) => `Safe cleanup reclaimed ${size(result.reclaimed_bytes)} across ${result.files_removed} files.`,
          )}>
            <HardDrive size={16} /> Run Safe Cleanup
          </button>
          <button className="button" type="button" disabled={pending} onClick={() => void run(() => api("/backups", send("POST", { kind: "database" })), "Database backup created and checked.")}>
            <Database size={16} /> Back Up Database
          </button>
          <button className="button" type="button" disabled={pending} onClick={() => void run(() => api("/backups", send("POST", { kind: "complete" })), "Complete backup created and checked.")}>
            <Download size={16} /> Back Up Database and Documents
          </button>
          <button className="button" type="button" disabled={pending} onClick={() => setConfirmHistory(true)}>
            Clear Operational Scan History
          </button>
        </div>
        {confirmHistory ? <div role="group" aria-label="Confirm history cleanup">
          <p>Remove activity events from scans that finished more than 30 days ago. Tender records and page checkpoints are kept.</p>
          <div className="storage-actions">
            <button className="button" type="button" onClick={() => setConfirmHistory(false)}>Keep history</button>
            <button className="button" type="button" disabled={pending} onClick={() => {
              setConfirmHistory(false);
              void run(() => api("/clear-old-scan-history", send("POST", {})), "Old scan events cleared.");
            }}>Confirm cleanup</button>
          </div>
        </div> : null}
        {pending ? <p role="status">Local storage operation in progress…</p> : null}
        {storage.backups.length ? <ul className="checks">
          {storage.backups.map((backup) => <li key={backup.id}>
            <div><strong>{backup.kind === "complete" ? "Database and documents" : "Database"}</strong><p>{date.format(new Date(backup.created_at))} · {size(backup.bytes)}</p>
              {backup.sha256 ? <details><summary>Backup checksum</summary><p>Keep this SHA-256 separately for recovery on another Mac.</p><code className="storage-digest">{backup.sha256}</code></details> : null}</div>
            <a className="text-link" href={`/backend/storage/backups/${backup.id}`}>Download backup</a>
          </li>)}
        </ul> : <p>No backups have been recorded.</p>}
        {storage.activity.length ? <details><summary>Storage activity</summary><ul className="checks">
          {storage.activity.map((entry, index) => <li key={`${entry.at}-${index}`}>
            <div><strong>{entry.detail}</strong><p>{date.format(new Date(entry.at))} · {size(entry.bytes)}</p></div>
          </li>)}
        </ul></details> : null}
        <details className="storage-reset">
          <summary>Reset Collected Tender Data</summary>
          <p>This removes all saved tenders, evidence, document originals, scan records and browser sessions. Settings, source definitions and existing backups are kept.</p>
          <ol>
            <li>Open <code>reset_collected.command</code> in the CriticalCare project folder in Finder.</li>
            <li>Choose whether to create a complete backup. Type <code>RESET COLLECTED TENDER DATA</code> when prompted.</li>
            <li>The command stops the local services and shows each cleanup step. If interrupted, reopen it to resume. After verification, reopen <code>start.command</code>.</li>
          </ol>
          {storage.last_reset ? <div role="status"><strong>Last verified reset</strong>
            <p>{date.format(new Date(storage.last_reset.completed_at))} · {size(storage.last_reset.file_bytes_removed)} of managed files removed</p>
            <ul>{storage.last_reset.steps.map((step) => <li key={step}>{step}</li>)}</ul>
            {storage.last_reset.backup_file ? <p>Backup saved as {storage.last_reset.backup_file}</p> : null}
          </div> : null}
        </details>
      </>}
    </Panel>
  );
}
