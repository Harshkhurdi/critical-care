import { useState, type FormEvent } from "react";
import { labelOf } from "./dashboard-ui";

export type Verification = {
  status: string; source_url: string; notes: string; region_key?: string | null; consignee: string | null;
  buyer: string | null; official_reference: string | null; deadline_date: string | null; deadline_time: string | null;
  reviewed_document_id?: string | null;
};
export type VerificationRegion = { key: string; label: string };
export type PendingManualAmendment = {
  document_id: string; filename: string; source_url: string | null; observed_at: string;
};

const statuses = ["unknown", "open", "closed", "cancelled", "withdrawn"];
const KEEP_REGION = "keep-saved-region";

export function TenderVerificationForm({ regions, amendments, onSave }: {
  regions: VerificationRegion[];
  amendments: PendingManualAmendment[];
  onSave: (verification: Verification) => Promise<void>;
}) {
  const [status, setStatus] = useState("unknown");
  const [region, setRegion] = useState(KEEP_REGION);
  const namedRegion = region !== KEEP_REGION && region !== "";
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const field = (name: string) => String(fields.get(name) ?? "").trim();
    const sourceUrl = field("source");
    const notes = field("notes");
    const consignee = field("consignee");
    const date = field("date");
    const time = field("time");
    if (!sourceUrl.startsWith("https://") || !notes) {
      setMessage("Enter an official HTTPS source and a verification note.");
      return;
    }
    if (namedRegion && !consignee) {
      setMessage("Enter the consignee for the selected delivery region.");
      return;
    }
    if ((status === "open" || time) && !date) {
      setMessage("Enter the deadline date recorded by the official source.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await onSave({
        status, source_url: sourceUrl, notes,
        ...(region === KEEP_REGION ? {} : { region_key: region || null }),
        consignee: region === KEEP_REGION ? null : consignee || null,
        buyer: field("buyer") || null, official_reference: field("reference") || null,
        deadline_date: date || null, deadline_time: time || null,
        ...(field("amendment") ? { reviewed_document_id: field("amendment") } : {}),
      });
      form.reset();
      setStatus("unknown");
      setRegion(KEEP_REGION);
      setMessage("Official source check recorded.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The official source check could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details>
      <summary>Record an official source check</summary>
      <form className="evidence-form" onSubmit={save}>
        <p>Check procurement status and dates against the official notice or latest corrigendum. Record the dates and times as published in India Standard Time.</p>
        <label>Official source URL<input name="source" type="url" placeholder="https://" required maxLength={1600} /></label>
        {amendments.length ? <label>Imported amendment reviewed
          <select name="amendment">
            <option value="">General source check</option>
            {amendments.map((amendment, index) => <option key={amendment.document_id} value={amendment.document_id}>
              {index + 1}. {amendment.filename}
            </option>)}
          </select>
        </label> : null}
        <div className="verification-fields">
          <label>Procurement status
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              {statuses.map((option) => <option key={option} value={option}>{labelOf(option)}</option>)}
            </select>
          </label>
          <label>Official tender reference (optional)<input name="reference" /></label>
          <label>Submission deadline date (IST)<input name="date" type="date" required={status === "open"} /></label>
          <label>Submission deadline time (IST)<input name="time" type="time" /></label>
          <label>Delivery region (optional)
            <select value={region} onChange={(event) => setRegion(event.target.value)}>
              <option value={KEEP_REGION}>Keep saved delivery evidence</option>
              <option value="">Unknown or outside supported regions</option>
              {regions.map((entry) => <option key={entry.key} value={entry.key}>{entry.label}</option>)}
            </select>
          </label>
          <label>Consignee<input name="consignee" disabled={region === KEEP_REGION} required={namedRegion} /></label>
          <label>Buyer (optional)<input name="buyer" /></label>
        </div>
        <p>A date recorded without a time remains date-only. Active classification requires an exact deadline and verified delivery location.</p>
        <label>Verification note<textarea name="notes" rows={3} maxLength={1500} required /></label>
        <button className="button" type="submit" disabled={busy}>{busy ? "Saving…" : "Save Official Source Check"}</button>
        <p role="status">{message}</p>
      </form>
    </details>
  );
}
