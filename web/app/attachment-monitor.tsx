"use client";

import { useEffect, useState } from "react";
import { Panel, TextLink, count, labelOf, safeSource } from "./dashboard-ui";

type Attachment = {
  id: string; url: string; host: string; kind: string | null; role: string | null;
  reference: string | null; source_key: string | null; parent_url: string | null;
  priority: number; state: string; outcome: string | null; retrieval_state: string | null;
  extraction_state: string | null; verification_state: string | null; attempts: number;
  digest: string | null; local_copy: boolean; retry_eligible: boolean;
  last_error: string | null; detail: string | null;
  duplicate_of?: string | null;
  review_reason?: string | null; next_review_action?: string | null;
};
type FoundItem = { description: string; quantity?: number | null; location?: string };
type Findings = { items?: FoundItem[]; notes?: string[]; ocr_review?: { items?: FoundItem[] } };
type AttachmentDetail = Attachment & { findings?: Findings | null;
  parents?: { document_id: string; official_id: string; page_number: number; source_key: string; url: string }[];
  page_recovery?: { page_number: number; status: string; reason: string | null; text: string | null }[];
  review_decisions?: { action: string; note: string; reviewed_at: string }[] };
type Snapshot = { summary: Record<string, number>; items: Attachment[]; total: number;
  review_breakdown?: Record<string, number> };
const pageSize = 25;
const totals = [
  ["total", "Linked files"], ["legacy", "From the evidence audit"], ["pending", "Awaiting inspection"],
  ["queued", "Queued"], ["running", "Running"], ["downloaded", "Downloaded"],
  ["local", "Available locally"], ["duplicate", "Duplicates"], ["extracted", "Extracted"],
  ["ocr_required", "Needs OCR review"], ["relevant", "Relevant documents"], ["irrelevant", "Unrelated documents"],
  ["candidate_created", "Tenders discovered"], ["tender_updated", "Tenders updated"], ["evidence_recovered", "Evidence recovered"],
  ["failed", "Failed"], ["captcha", "CAPTCHA"], ["blocked", "Access restricted"], ["manual", "Manual review"],
  ["eligible", "Eligible to process"],
] as const;
const actions = [
  ["inventory", "Refresh Linked File Inventory"], ["inventory_additional", "Find Links in Saved Originals"],
  ["process", "Process Eligible Attachments"],
  ["resume", "Resume Remaining Attachments"], ["retry_failed", "Retry Failed Attachments"],
  ["recover_supported", "Recover Supported Attachments"],
  ["run_local_ocr", "Run Local OCR on Manual PDFs"],
  ["reprocess_extracted_manual", "Reprocess Extracted Manual Attachments"],
  ["deduplicate", "Consolidate Exact Duplicate Reviews"],
] as const;
type Action = (typeof actions)[number][0];

async function attachmentRequest<T>(path = "", options?: RequestInit): Promise<T> {
  const response = await fetch(`/backend/attachments${path}`, { cache: "no-store", ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "The attachment service is unavailable.");
  }
  return response.json();
}

function AttachmentInspection({ file, onChanged }: { file: Attachment; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<AttachmentDetail | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [parentDocument, setParentDocument] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void attachmentRequest<AttachmentDetail>(`/${encodeURIComponent(file.id)}`, { signal: controller.signal })
      .then((loaded) => { setDetail(loaded); setError(""); })
      .catch((problem: Error) => { if (!controller.signal.aborted) setError(problem.message); });
    return () => controller.abort();
  }, [open, file.id, file.state]);

  const parent = safeSource(file.parent_url);
  const original = detail?.local_copy ?? file.local_copy;
  const reviewing = ["manual", "blocked", "failed"].includes(file.state);
  const parentDocuments = [...new Map((detail?.parents || []).map((entry) => [entry.document_id, entry])).values()];

  async function review(action: string) {
    setSaving(true);
    setError("");
    try {
      await attachmentRequest(`/${encodeURIComponent(file.id)}/review`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, note, parent_document_id: parentDocument || null }),
      });
      setNote("");
      setDetail(await attachmentRequest<AttachmentDetail>(`/${encodeURIComponent(file.id)}`));
      onChanged();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not save the attachment decision.");
    } finally {
      setSaving(false);
    }
  }

  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Inspect document{file.last_error ? " and error details" : ""}</summary>
    {error ? <p role="alert">{error}</p> : null}
    {file.detail ? <p>{file.detail}</p> : null}
    {detail?.duplicate_of ? <p>Primary attachment review {detail.duplicate_of}</p> : null}
    {file.next_review_action ? <p>{file.next_review_action}</p> : null}
    {file.last_error ? <p>{labelOf(file.last_error)} · {count(file.attempts)} attempts</p> : null}
    <dl className="scan-facts">
      <div><dt>Retrieval</dt><dd>{labelOf(file.retrieval_state || "pending")}</dd></div>
      <div><dt>Extraction</dt><dd>{labelOf(file.extraction_state || "pending")}</dd></div>
      <div><dt>Verification</dt><dd>{labelOf(file.verification_state || "pending")}</dd></div>
    </dl>
    {detail?.findings?.items?.length ? <ul>{detail.findings.items.map((item, index) =>
      <li key={index}>{item.description}{item.quantity == null ? "" : ` · ${count(item.quantity)}`}</li>)}</ul> : null}
    {detail?.findings?.notes?.length ? <ul>{detail.findings.notes.map((note, index) => <li key={index}>{note}</li>)}</ul> : null}
    {detail?.parents?.length ? <ul>{detail.parents.map((entry) => <li key={`${entry.document_id}:${entry.page_number}`}>
      {entry.official_id} · {labelOf(entry.source_key)} · Parent page {entry.page_number}
    </li>)}</ul> : null}
    {detail?.findings?.ocr_review?.items?.length ? <details><summary>OCR findings for review</summary><ul>
      {detail.findings.ocr_review.items.map((item, index) => <li key={index}>{item.description} · {item.location || "Location unknown"}</li>)}
    </ul></details> : null}
    {detail?.page_recovery?.length ? <details><summary>Page recovery evidence</summary><ol>
      {detail.page_recovery.map((entry) => <li key={entry.page_number}>
        <strong>Page {entry.page_number} · {labelOf(entry.status)}</strong>
        {entry.reason ? <p>{entry.reason}</p> : null}
        {entry.text ? <p>{entry.text}</p> : null}
      </li>)}
    </ol></details> : null}
    <div className="scan-actions">
      {original ? <a className="button" href={`/backend/attachments/${encodeURIComponent(file.id)}/original`}>Download protected original</a> : null}
      {parent ? <a className="text-link" href={parent} target="_blank" rel="noreferrer">Open parent notice</a> : null}
      {file.review_reason && !original ? <TextLink to="review-queue">Import official document</TextLink> : null}
      {file.role?.startsWith("boq") && detail?.findings?.items?.length ? <TextLink to="review-queue">Confirm purchased item in Tender Review</TextLink> : null}
    </div>
    {reviewing && detail ? <fieldset disabled={saving}>
      <legend>Attachment review</legend>
      <label>Review note<textarea value={note} onChange={(event) => setNote(event.target.value)} maxLength={1000} /></label>
      {original && parentDocuments.length ? <label>Official parent notice
        <select value={parentDocument} onChange={(event) => setParentDocument(event.target.value)}>
          <option value="">Choose a parent</option>
          {parentDocuments.map((entry) => <option key={entry.document_id} value={entry.document_id}>
            {entry.official_id} · {labelOf(entry.source_key)} · Page {entry.page_number}
          </option>)}
        </select>
      </label> : null}
      <div className="scan-actions">
        {original && parentDocuments.length ? <button type="button" className="button" disabled={!note.trim() || !parentDocument}
          onClick={() => void review("confirm_match")}>Confirm document match</button> : null}
        {original ? <button type="button" className="button" disabled={!note.trim()} onClick={() => void review("mark_duplicate")}>Mark duplicate</button> : null}
        {original ? <button type="button" className="button" disabled={!note.trim()} onClick={() => void review("mark_irrelevant")}>Mark irrelevant</button> : null}
        <button type="button" className="button" disabled={!note.trim()} onClick={() => void review("keep_unresolved")}>Keep unresolved</button>
        {file.extraction_state === "ocr_required" ? <button type="button" className="button"
          onClick={() => void review("reprocess_unread")}>Reprocess unread content</button> : null}
        {file.retry_eligible && !original ? <button type="button" className="button"
          onClick={() => void review("retry_retrieval")}>Retry eligible retrieval</button> : null}
      </div>
    </fieldset> : null}
    {detail?.review_decisions?.length ? <ul>{detail.review_decisions.map((entry) => <li key={`${entry.reviewed_at}:${entry.action}`}>
      {labelOf(entry.action)} · {entry.note}
    </li>)}</ul> : null}
  </details>;
}

export function AttachmentMonitor() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [offset, setOffset] = useState(0);
  const [reviewOnly, setReviewOnly] = useState(false);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ message: string; failed?: boolean } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    async function refresh() {
      try {
        const result = await attachmentRequest<Snapshot>(
          `?limit=${pageSize}&offset=${offset}&review_only=${reviewOnly}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setSnapshot(result);
        setError("");
        if (result.summary.running || result.summary.queued) timer = window.setTimeout(refresh, 3000);
      } catch (problem) {
        if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "Could not check attachment progress.");
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [offset, reviewOnly, revision]);

  async function act(action: Action) {
    setBusy(true);
    setNotice(null);
    try {
      const result = await attachmentRequest<{ added: number; queued: number; inspected?: number; resolved?: number }>("/actions", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }),
        signal: AbortSignal.timeout(30_000),
      });
      if (result.resolved !== undefined) {
        setNotice({ message: `${count(result.resolved)} exact duplicate reviews consolidated.` });
      } else if (result.inspected !== undefined) {
        setNotice({ message: `${count(result.inspected)} saved originals checked. ${count(result.added)} linked files added.` });
      } else if (action === "run_local_ocr") {
        setNotice({ message: result.queued ? `${count(result.queued)} saved PDFs queued for English and Hindi OCR.` : "No saved PDFs are eligible for this OCR batch." });
      } else if (action === "reprocess_extracted_manual") {
        setNotice({ message: `${count(result.queued)} extracted attachments queued for reprocessing.` });
      } else {
        setNotice({ message: action === "inventory" ? `${count(result.added)} linked files added.` : `${count(result.queued)} attachment checks queued.` });
      }
      setRevision((value) => value + 1);
    } catch (problem) {
      setNotice({ message: problem instanceof Error ? problem.message : "The attachment action failed.", failed: true });
    } finally {
      setBusy(false);
    }
  }

  return <Panel title="Linked procurement files">
    <div className="scan-actions">{actions.map(([action, label]) => <button key={action} className="button" type="button"
      disabled={busy || !snapshot} onClick={() => void act(action)}>{label}</button>)}
      {error ? <button className="button" type="button" onClick={() => setRevision((value) => value + 1)}>Refresh status</button> : null}</div>
    {error ? <p role="alert">{error}</p> : null}
    {notice ? <p role={notice.failed ? "alert" : "status"}>{notice.message}</p> : null}
    {snapshot ? <>
      <dl className="scan-facts">{totals.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{count(snapshot.summary[key])}</dd></div>)}</dl>
      <label>
        <input type="checkbox" checked={reviewOnly} onChange={(event) => {
          setReviewOnly(event.target.checked);
          setOffset(0);
        }} /> Show only manual reviews
      </label>
      {snapshot.review_breakdown && Object.keys(snapshot.review_breakdown).length > 0 ? <details>
        <summary>Manual review reasons</summary>
        <dl className="scan-facts">{Object.entries(snapshot.review_breakdown)
          .sort(([a], [b]) => a.localeCompare(b)).map(([reason, total]) =>
            <div key={reason}><dt>{labelOf(reason)}</dt><dd>{count(total)}</dd></div>)}</dl>
      </details> : null}
      {snapshot.total ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Linked procurement files">
          <table aria-label="Attachment queue"><thead><tr><th scope="col">Document</th><th scope="col">Outcome</th><th scope="col">Evidence</th></tr></thead>
            <tbody>{snapshot.items.map((file) => {
              const url = safeSource(file.url);
              return <tr key={file.id}><th scope="row">{file.reference || file.host}<div>{labelOf(file.role || file.kind || "document")}</div>
                {url ? <a href={url} target="_blank" rel="noreferrer">Open official source</a> : null}</th>
                <td>{labelOf(file.outcome || file.state)}{file.review_reason ? <div>{labelOf(file.review_reason)}</div> : null}
                  {file.retry_eligible ? <div>Eligible for retry</div> : null}</td>
                <td><AttachmentInspection file={file} onChanged={() => setRevision((value) => value + 1)} /></td></tr>;
            })}</tbody>
          </table>
        </div>
        <div className="scan-actions">
          <button className="button" type="button" disabled={offset === 0} onClick={() => setOffset((value) => value - pageSize)}>Previous files</button>
          <span>{offset + 1}–{offset + snapshot.items.length} of {count(snapshot.total)}</span>
          <button className="button" type="button" disabled={offset + pageSize >= snapshot.total} onClick={() => setOffset((value) => value + pageSize)}>Next files</button>
        </div>
      </> : <p>{reviewOnly ? "No files awaiting manual review." : "No linked files inventoried."}</p>}
    </> : !error ? <p>Reading attachment queue…</p> : null}
  </Panel>;
}
