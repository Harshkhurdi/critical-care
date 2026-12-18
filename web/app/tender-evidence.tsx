import { ArrowUpRight, Download } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { labelOf, safeSource } from "./dashboard-ui";
import { TenderVerificationForm, type PendingManualAmendment, type Verification, type VerificationRegion } from "./tender-verification";
import { VerificationJobs } from "./verification-jobs";
import "./tender-workflow.css";

type EquipmentItem = {
  id: string; confirmable: boolean; description: string; category: string | null;
  classification: string; evidence: string | null; evidence_url: string | null;
};
type RegionalQuantity = {
  item: string; total_quantity: number | null; unit: string | null;
  verified_target_quantity: number | null; outside_quantity: number | null; unallocated_quantity: number | null;
  by_region: Record<string, number>; source_url: string | null; document_hash: string;
  destinations: { address: string; consignee: string | null; location: string; quantity: number;
    region_key: string | null; geography: "target" | "outside" | "unknown" }[];
};

type TenderEvidenceData = {
  regional_quantities?: RegionalQuantity[];
  lots?: { source_key?: string; lot_key: string; lot_label: string | null; deadline_date: string | null;
    deadline_at: string | null; legal_status: string | null; official_url: string | null; observed_at: string }[];
  items: EquipmentItem[];
  regions: { region: string; evidence: string; evidence_url: string }[];
  observations: {
    observed_at: string; listing_url: string; notice_url: string | null; linked_notices: { label: string; url: string }[];
    listed_dates?: Record<string, string>;
  }[];
  documents?: {
    id: string; filename: string; source_url: string | null; imported_at: string; status: string;
    findings: {
      items: { description: string; category: string; location: string; quantity: number | string | null }[];
      fields: Record<string, { value: string | number; location: string }>;
      notes: string[];
    };
  }[];
  review_decisions?: { decision: string; note: string; created_at: string }[];
  pending_manual_amendments?: PendingManualAmendment[];
  verifications?: (Verification & { checked_at: string })[];
  listing_checks?: {
    status: "unchanged" | "changed" | "not_on_page"; checked_at: string; listing_url: string;
    previous_dates: Record<string, string>; observed_dates: Record<string, string>;
  }[];
  automatic_evidence?: {
    field: string; value: unknown; location: string | null; excerpt: string | null; source_url: string | null;
    document_hash: string | null; parser_version: string | null; observed_at: string;
  }[];
};

type EvidenceState = { status: "loading" | "unavailable" } | { status: "ready"; data: TenderEvidenceData };

const observedDate = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});

function EvidenceLink({ label, url }: { label: string; url: string | null }) {
  const href = safeSource(url);
  return href ? <a className="text-link" href={href} target="_blank" rel="noreferrer">{label}<ArrowUpRight size={14} aria-hidden /></a> : null;
}

function EvidenceTime({ value }: { value: string }) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : <time dateTime={value}>{observedDate.format(date)} IST</time>;
}

const maxDocumentBytes = 16 * 1024 * 1024;
const permittedDocuments = /\.(pdf|html?|csv|xlsx?)$/i;

function documentError(file: File, source: string) {
  if (!file.size || !permittedDocuments.test(file.name)) return "Choose a PDF, HTML, CSV, XLS or XLSX file.";
  if (file.size > maxDocumentBytes) return "The file exceeds the 16 MiB upload limit.";
  if (source && !safeSource(source)) return "Enter an HTTP or HTTPS official source URL.";
  return null;
}

function documentUpload(file: File, source: string) {
  return {
    headers: {
      "Content-Type": "application/octet-stream",
      "X-Document-Name": encodeURIComponent(file.name),
      ...(source ? { "X-Official-Source": encodeURIComponent(source) } : {}),
    },
    body: file,
  };
}

async function evidenceMutation(tenderId: string, path: string, init: RequestInit) {
  const response = await fetch(`/backend/tenders/${encodeURIComponent(tenderId)}/${path}`, {
    ...init, method: "POST", signal: AbortSignal.timeout(30_000),
  });
  if (response.ok) return;
  const data = await response.json().catch(() => null);
  throw new Error(typeof data?.detail === "string" ? data.detail : `The local API returned HTTP ${response.status}.`);
}

export function ManualTenderImport({ onImported }: { onImported: () => void }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const file = data.get("document");
    const source = String(data.get("official-url") ?? "").trim();
    if (!(file instanceof File)) {
      setMessage({ text: "Choose a document to import.", error: true });
      return;
    }
    const error = documentError(file, source);
    if (error) {
      setMessage({ text: error, error: true });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const response = await fetch("/backend/tenders/import", {
        ...documentUpload(file, source), method: "POST", signal: AbortSignal.timeout(30_000),
      });
      const result = await response.json().catch(() => null);
      if (!response.ok || typeof result?.tender_id !== "string") {
        throw new Error(typeof result?.detail === "string" ? result.detail : `The import API returned HTTP ${response.status}.`);
      }
      form.reset();
      setMessage({ text: result.created ? "Document imported and a review candidate was created." : "Document attached to the existing tender record." });
      onImported();
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "The tender document could not be imported.", error: true });
    } finally {
      setBusy(false);
    }
  }

  return <details className="manual-tender-import">
    <summary>Import a tender document</summary>
    <form className="evidence-form" onSubmit={upload}>
      <p>Use a downloaded PDF, HTML, CSV, XLS or XLSX file up to 16 MiB. Include the official notice URL when available.</p>
      <label>Document<input type="file" name="document" accept=".pdf,.html,.htm,.csv,.xls,.xlsx" required /></label>
      <label>Official notice URL (optional)<input type="url" name="official-url" maxLength={1600} /></label>
      <button className="button" type="submit" disabled={busy}>{busy ? "Importing…" : "Import Document"}</button>
      {message ? <p role={message.error ? "alert" : "status"}>{message.text}</p> : null}
    </form>
  </details>;
}

function TenderManualControls({ tenderId, confirmableItems, onChanged }: {
  tenderId: string; confirmableItems: EquipmentItem[]; onChanged: () => void;
}) {
  const [pending, setPending] = useState<"upload" | "review" | null>(null);
  const [uploadStatus, setUploadStatus] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [decision, setDecision] = useState("review");

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const file = data.get("document");
    const source = String(data.get("official-url") ?? "").trim();
    if (!(file instanceof File)) {
      setUploadStatus("Choose a PDF, HTML, CSV, XLS or XLSX file.");
      return;
    }
    const error = documentError(file, source);
    if (error) {
      setUploadStatus(error);
      return;
    }
    setPending("upload");
    setUploadStatus("");
    try {
      await evidenceMutation(tenderId, "documents", documentUpload(file, source));
      form.reset();
      setUploadStatus("Document imported.");
      onChanged();
    } catch (error) {
      setUploadStatus(error instanceof Error ? error.message : "Document import could not be confirmed.");
    } finally {
      setPending(null);
    }
  }

  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const note = String(data.get("note") ?? "").trim();
    const itemIds = decision === "confirm" ? data.getAll("item-id").map(String) : [];
    if (decision !== "review" && !note) {
      setReviewStatus("Enter a note explaining the decision.");
      return;
    }
    if (decision === "confirm" && (!itemIds.length || itemIds.length > 100)) {
      setReviewStatus("Select 1–100 extracted equipment lines to confirm.");
      return;
    }
    setPending("review");
    setReviewStatus("");
    try {
      await evidenceMutation(tenderId, "review", {
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision, note, item_ids: itemIds }),
      });
      form.reset();
      setDecision("review");
      setReviewStatus("Manual decision saved.");
      onChanged();
    } catch (error) {
      setReviewStatus(error instanceof Error ? error.message : "The decision could not be confirmed.");
    } finally {
      setPending(null);
    }
  }

  return (
    <>
      <details>
        <summary>Import a downloaded procurement document</summary>
        <form className="evidence-form" onSubmit={upload}>
          <p>PDF, HTML, CSV, XLS and XLSX files up to 16 MiB.</p>
          <label>Document<input type="file" name="document" accept=".pdf,.html,.htm,.csv,.xls,.xlsx" required /></label>
          <label>Official source URL (optional)<input type="url" name="official-url" /></label>
          <button className="button" type="submit" disabled={Boolean(pending)}>{pending === "upload" ? "Importing…" : "Import Document"}</button>
          <p role="status">{uploadStatus}</p>
        </form>
      </details>
      <details>
        <summary>Record a manual review decision</summary>
        <form className="evidence-form" onSubmit={review}>
          <p>Manual decisions record equipment review. Deadline verification requires official evidence.</p>
          {!confirmableItems.length ? <p>Import a document with extracted equipment evidence to enable confirmation.</p> : null}
          <label>Decision
            <select value={decision} onChange={(event) => setDecision(event.target.value)}>
              <option value="review">Keep unresolved</option>
              <option value="confirm" disabled={!confirmableItems.length}>Confirm equipment</option>
              <option value="exclude">Exclude</option>
            </select>
          </label>
          {decision === "confirm" ? <fieldset className="evidence-items">
            <legend>Extracted equipment lines to confirm</legend>
            {confirmableItems.map((item) => <label key={item.id}>
              <input type="checkbox" name="item-id" value={item.id} />
              <span>{item.description}{item.evidence ? <small>{item.evidence}</small> : null}</span>
            </label>)}
          </fieldset> : null}
          <label>Review note<textarea name="note" rows={3} maxLength={1500} required={decision !== "review"} /></label>
          <button className="button" type="submit" disabled={Boolean(pending)}>{pending === "review" ? "Saving…" : "Save Manual Decision"}</button>
          <p role="status">{reviewStatus}</p>
        </form>
      </details>
    </>
  );
}

function ImportedDocuments({ documents }: { documents: NonNullable<TenderEvidenceData["documents"]> }) {
  return (
    <details>
      <summary>Imported documents ({documents.length})</summary>
      {documents.length ? <ul>
        {documents.map((doc) => <li key={doc.id}>
          <strong>{doc.filename}</strong>
          <p>{labelOf(doc.status)} · <EvidenceTime value={doc.imported_at} /></p>
          <div className="tender-evidence-links">
            <a className="text-link" href={`/backend/documents/${encodeURIComponent(doc.id)}/download`}><Download size={14} aria-hidden />Download Original</a>
            <EvidenceLink label="Open official source" url={doc.source_url} />
          </div>
          {doc.findings.items.map((item, index) => <p key={`${item.location}:${index}`}>{[item.description, labelOf(item.category), item.quantity == null ? null : `Quantity ${item.quantity}`, item.location].filter(Boolean).join(" · ")}</p>)}
          {Object.entries(doc.findings.fields).map(([field, finding]) => <p key={field}>{labelOf(field)} · {finding.value} · {finding.location}</p>)}
          {doc.findings.notes.map((note, index) => <p key={index}>{note}</p>)}
        </li>)}
      </ul> : <p>No documents have been imported for this tender.</p>}
    </details>
  );
}

function PendingAmendments({ amendments }: { amendments: PendingManualAmendment[] }) {
  if (!amendments.length) return null;
  return <details open>
    <summary>Imported amendments awaiting review ({amendments.length})</summary>
    <p>Review the full document and any linked terms. Select the amendment when recording an official source check.</p>
    <ol>{amendments.map((amendment) => <li key={amendment.document_id}>
      <strong>{amendment.filename}</strong><p><EvidenceTime value={amendment.observed_at} /></p>
      <div className="tender-evidence-links">
        <a className="text-link" href={`/backend/documents/${encodeURIComponent(amendment.document_id)}/download`}><Download size={14} aria-hidden />Download Original</a>
        <EvidenceLink label="Open official source" url={amendment.source_url} />
      </div>
    </li>)}</ol>
  </details>;
}

function RegionalQuantities({ items }: { items: RegionalQuantity[] }) {
  if (!items.length) return null;
  return <details open>
    <summary>Equipment quantities by delivery region</summary>
    <ul>{items.map((item, index) => <li key={`${item.document_hash}:${index}`}>
      <strong>{item.item}</strong>
      <p>Total {item.total_quantity ?? "unknown"} · Verified target regions {item.verified_target_quantity ?? "unknown"}
        {item.unit ? ` · ${item.unit}` : ""}</p>
      <p>Confirmed outside {item.outside_quantity ?? "unknown"} · Unknown or unallocated {item.unallocated_quantity ?? "unknown"}</p>
      <ul>{Object.entries(item.by_region).map(([region, quantity]) => <li key={region}>{labelOf(region)} · {quantity}</li>)}</ul>
      {item.destinations.length ? <details>
        <summary>Consignee quantities and evidence</summary>
        <ul>{item.destinations.map((destination, index) => <li key={index}>
          {destination.consignee ? <strong>{destination.consignee} </strong> : null}{destination.address}
          <p>{destination.quantity} · {destination.location} · {destination.region_key ? labelOf(destination.region_key) : labelOf(destination.geography)}</p>
        </li>)}</ul>
      </details> : null}
      <EvidenceLink label="Open source document" url={item.source_url} />
    </li>)}</ul>
  </details>;
}

export function TenderEvidence({ tenderId, regions, onChanged }: {
  tenderId: string; regions: VerificationRegion[]; onChanged: () => void;
}) {
  const [state, setState] = useState<EvidenceState>({ status: "loading" });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort("timeout"), 7500);
    let current = true;
    async function load() {
      try {
        const response = await fetch(`/backend/tenders/${encodeURIComponent(tenderId)}/evidence`, {
          cache: "no-store", signal: controller.signal,
        });
        if (!response.ok) throw new Error("Tender evidence request failed");
        const data = await response.json() as TenderEvidenceData;
        if (current) setState({ status: "ready", data });
      } catch {
        if (current) setState({ status: "unavailable" });
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void load();
    return () => {
      current = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [tenderId, revision]);

  const refreshEvidence = useCallback(() => {
    setRevision((value) => value + 1);
    onChanged();
  }, [onChanged]);

  async function verify(verification: Verification) {
    await evidenceMutation(tenderId, "verification", {
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(verification),
    });
    refreshEvidence();
  }

  return (
    <section className="tender-evidence" aria-labelledby="saved-evidence-heading">
      <h3>Automatic verification</h3>
      <VerificationJobs tenderId={tenderId} onFinished={refreshEvidence} />
      <h3 id="saved-evidence-heading">Saved evidence</h3>
      {state.status !== "ready" ? <p role="status">{state.status === "loading" ? "Loading evidence…" : "Saved evidence could not be loaded."}</p> : (
        <>
          <details open>
            <summary>Equipment classification ({state.data.items.length})</summary>
            {state.data.items.length ? <ul>
              {state.data.items.map((item) => <li key={item.id}>
                <strong>{item.description}</strong>
                <p>{[item.category, labelOf(item.classification)].filter(Boolean).join(" · ")}</p>
                {item.evidence ? <p>{item.evidence}</p> : null}
                <EvidenceLink label="Open supporting evidence" url={item.evidence_url} />
              </li>)}
            </ul> : <p>No equipment evidence is recorded.</p>}
          </details>
          <details open>
            <summary>Regional attribution ({state.data.regions.length})</summary>
            {state.data.regions.length ? <ul>
              {state.data.regions.map((region) => <li key={region.region}>
                <strong>{region.region}</strong><p>{region.evidence}</p>
                <EvidenceLink label="Open regional evidence" url={region.evidence_url} />
              </li>)}
            </ul> : <p>No delivery-region evidence is recorded.</p>}
          </details>
          <RegionalQuantities items={state.data.regional_quantities ?? []} />
          {state.data.lots?.length ? <details open>
            <summary>Official tender lots ({state.data.lots.length})</summary>
            <ul>{state.data.lots.map((lot) => <li key={`${lot.source_key ?? lot.official_url}:${lot.lot_key}`}>
              <strong>{lot.lot_label || lot.lot_key}</strong>
              {lot.legal_status ? <p>Lot status · {labelOf(lot.legal_status)}</p> : null}
              {lot.deadline_at ? <p>Lot closing deadline · <EvidenceTime value={lot.deadline_at} /></p>
                : lot.deadline_date ? <p>Lot closing date · <time dateTime={lot.deadline_date}>{lot.deadline_date}</time></p> : null}
              <p>Observed · <EvidenceTime value={lot.observed_at} /></p>
              <EvidenceLink label="Open official lot listing" url={lot.official_url} />
            </li>)}</ul>
          </details> : null}
          <details>
            <summary>Recent listing observations ({state.data.observations.length})</summary>
            {state.data.observations.length ? <ul>
              {state.data.observations.map((observation, index) => (
                  <li key={`${observation.observed_at}:${index}`}>
                    <EvidenceTime value={observation.observed_at} />
                    {Object.entries(observation.listed_dates ?? {}).map(([key, value]) => <p key={key}>Listed {labelOf(key).toLowerCase()} · {value}</p>)}
                    <div className="tender-evidence-links">
                      <EvidenceLink label="Open official listing" url={observation.listing_url} />
                      <EvidenceLink label="Open observed notice" url={observation.notice_url} />
                      {observation.linked_notices.map((notice, linkIndex) => <EvidenceLink key={`${notice.url}:${linkIndex}`} label={notice.label || "Open linked notice"} url={notice.url} />)}
                    </div>
                  </li>
              ))}
            </ul> : <p>No listing observations are recorded.</p>}
          </details>
          <PendingAmendments amendments={state.data.pending_manual_amendments ?? []} />
          <ImportedDocuments documents={state.data.documents ?? []} />
          <details>
            <summary>Automatic verification evidence ({state.data.automatic_evidence?.length ?? 0})</summary>
            {state.data.automatic_evidence?.length ? <ul>{state.data.automatic_evidence.map((entry, index) => <li key={`${entry.field}:${entry.observed_at}:${index}`}>
              <strong>{labelOf(entry.field)}</strong>
              {entry.value == null ? null : <p>{typeof entry.value === "string" ? entry.value : JSON.stringify(entry.value)}</p>}
              {entry.excerpt ? <p>{entry.excerpt}</p> : null}
              <p>{[entry.location, entry.parser_version].filter(Boolean).join(" · ")}{entry.location || entry.parser_version ? " · " : ""}<EvidenceTime value={entry.observed_at} /></p>
              {entry.document_hash ? <p>Document SHA-256 {entry.document_hash}</p> : null}
              <EvidenceLink label="Open official evidence" url={entry.source_url} />
            </li>)}</ul> : <p>No automatic verification evidence is recorded.</p>}
          </details>
          <details>
            <summary>Automated listing checks ({state.data.listing_checks?.length ?? 0})</summary>
            {state.data.listing_checks?.length ? <ul>
              {state.data.listing_checks.map((entry, index) => <li key={`${entry.checked_at}:${index}`}>
                <strong>{entry.status === "not_on_page" ? "Missing from listing" : labelOf(entry.status)}</strong>
                <p><EvidenceTime value={entry.checked_at} /></p>
                {entry.status === "not_on_page" ? <p>Procurement status still requires an official source check.</p> : null}
                {entry.status === "changed" ? Object.entries(entry.previous_dates).map(([key, value]) => <p key={`previous-${key}`}>Previously listed {labelOf(key).toLowerCase()} · {value}</p>) : null}
                {Object.entries(entry.observed_dates).map(([key, value]) => <p key={`observed-${key}`}>Observed {labelOf(key).toLowerCase()} · {value}</p>)}
                <EvidenceLink label="Open checked listing" url={entry.listing_url} />
              </li>)}
            </ul> : <p>No automated listing checks have been recorded.</p>}
          </details>
          <details>
            <summary>Manual review history ({state.data.review_decisions?.length ?? 0})</summary>
            {state.data.review_decisions?.length ? <ul>
              {state.data.review_decisions.map((entry, index) => <li key={`${entry.created_at}:${index}`}>
                <strong>{labelOf(entry.decision)}</strong><p><EvidenceTime value={entry.created_at} /></p>
                {entry.note ? <p>{entry.note}</p> : null}
              </li>)}
            </ul> : <p>No manual decisions are recorded.</p>}
          </details>
          <details>
            <summary>Official source checks ({state.data.verifications?.length ?? 0})</summary>
            {state.data.verifications?.length ? <ul>
              {state.data.verifications.map((entry, index) => (
                <li key={`${entry.checked_at}:${index}`}>
                  <strong>{labelOf(entry.status)}</strong><p><EvidenceTime value={entry.checked_at} /></p>
                  {entry.deadline_date ? <p>Submission deadline · {entry.deadline_date}{entry.deadline_time ? ` at ${entry.deadline_time} IST` : " · Time unrecorded"}</p> : null}
                  {entry.official_reference ? <p>Official reference · {entry.official_reference}</p> : null}
                  {entry.buyer ? <p>Buyer · {entry.buyer}</p> : null}
                  {entry.consignee ? <p>Consignee · {entry.consignee}</p> : null}
                  {entry.region_key ? <p>Delivery region · {regions.find((region) => region.key === entry.region_key)?.label ?? labelOf(entry.region_key)}</p> : null}
                  {entry.reviewed_document_id ? <a className="text-link" href={`/backend/documents/${encodeURIComponent(entry.reviewed_document_id)}/download`}><Download size={14} aria-hidden />Download Reviewed Amendment</a> : null}
                  <p>{entry.notes}</p><EvidenceLink label="Open official verification source" url={entry.source_url} />
                </li>
              ))}
            </ul> : <p>No official source checks have been recorded.</p>}
          </details>
          <TenderManualControls tenderId={tenderId} confirmableItems={state.data.items.filter((item) => item.confirmable && item.id)} onChanged={refreshEvidence} />
          <TenderVerificationForm regions={regions} amendments={state.data.pending_manual_amendments ?? []} onSave={verify} />
        </>
      )}
    </section>
  );
}
