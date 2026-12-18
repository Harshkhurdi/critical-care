import type { KeyboardEvent } from "react";
import { Badge, count, labelOf, type Tone } from "./dashboard-ui";
import "./tender-visibility.css";

export const tenderBuckets = [
  ["discovered", "All Discovered"],
  ["verified_active", "Verified Active"],
  ["verified_upcoming", "Verified Upcoming"],
  ["published_upcoming", "Published Upcoming"],
  ["likely_active", "Likely Active"],
  ["awaiting_verification", "Awaiting Verification"],
  ["human_review", "Human Review"],
  ["buyer_clarification", "Buyer Clarification"],
  ["external_blocked", "External Block"],
  ["historical_unverified", "Historical Status Unconfirmed"],
  ["outside_target", "Outside Target Regions"],
  ["non_qualifying", "Non-qualifying Equipment"],
  ["reverse_auction", "Reverse Auction"],
  ["deadline_unknown", "Deadline Unknown"],
  ["expired", "Expired"],
  ["submission_closed", "Submission Closed"],
  ["under_evaluation", "Under Evaluation"],
  ["awarded", "Awarded"],
  ["retendered", "Retendered"],
  ["cancelled", "Cancelled / Withdrawn"],
  ["excluded", "Excluded"],
] as const;

type TenderBucket = (typeof tenderBuckets)[number][0];
export type TenderCounts = Partial<Record<TenderBucket, number | null>>;
const scopes = ["confirmed", "target_region_confirmed", "recently_discovered", "recently_extended", "material_review", "closing_24h", "closing_3", "closing_7", "closing_14"] as const;
type Scope = (typeof scopes)[number];
export type TenderSelection = { bucket: TenderBucket; category?: string; region?: string; scope?: Scope };
export const defaultTenderSelection: TenderSelection = { bucket: "discovered" };

export function readTenderSelection(query: string): TenderSelection {
  const params = new URLSearchParams(query);
  const bucket = tenderBuckets.find(([key]) => key === params.get("bucket"))?.[0] ?? "discovered";
  const scope = scopes.find((key) => key === params.get("scope"));
  return { bucket, scope, category: params.get("category") || undefined, region: params.get("region") || undefined };
}

export function tenderHref({ bucket, category, region, scope }: TenderSelection) {
  const params = new URLSearchParams();
  if (bucket !== "discovered") params.set("bucket", bucket);
  if (scope) params.set("scope", scope);
  if (category) params.set("category", category);
  if (region) params.set("region", region);
  return params.size ? `#tenders?${params}` : "#tenders";
}

const scopeLabel: Record<Scope, string> = {
  confirmed: "Confirmed relevant equipment",
  target_region_confirmed: "Confirmed equipment and target delivery",
  recently_discovered: "Discovered in the past 7 days",
  recently_extended: "Deadline extensions recorded in the past 7 days",
  material_review: "Amendments awaiting review",
  closing_24h: "Closing within 24 hours",
  closing_3: "Closing within 3 days",
  closing_7: "Closing within 7 days",
  closing_14: "Closing within 14 days",
};

export function tenderScopeLabel(selection: TenderSelection, category?: string, region?: string) {
  return [selection.scope ? scopeLabel[selection.scope] : null, category, region].filter(Boolean).join(" · ");
}

const statusPresentation: [TenderBucket, Tone][] = [
  ["verified_active", "ok"], ["verified_upcoming", "ok"], ["published_upcoming", "neutral"],
  ["cancelled", "bad"], ["expired", "neutral"], ["excluded", "neutral"],
  ["submission_closed", "neutral"], ["under_evaluation", "neutral"],
  ["awarded", "neutral"], ["retendered", "neutral"],
  ["likely_active", "warn"], ["awaiting_verification", "warn"], ["human_review", "warn"],
  ["buyer_clarification", "warn"], ["external_blocked", "warn"],
  ["historical_unverified", "neutral"], ["outside_target", "neutral"],
  ["non_qualifying", "neutral"], ["reverse_auction", "neutral"], ["deadline_unknown", "warn"],
];

export function TenderLifecycle({ buckets, effective }: { buckets: string[]; effective?: string }) {
  const relevant = statusPresentation.filter(([bucket]) => buckets.includes(bucket));
  return <div className="tender-lifecycle">
    {effective && !buckets.includes(effective) && effective !== "withdrawn" ?
      <Badge>{labelOf(effective)}</Badge> : null}
    {relevant.length ? relevant.map(([bucket, tone]) => (
      <Badge key={bucket} tone={tone}>{bucket === "cancelled" && effective ?
        labelOf(effective) : tenderBuckets.find(([key]) => key === bucket)?.[1]}</Badge>
    )) : <Badge>Discovered candidate</Badge>}
  </div>;
}

export function TenderReasons({ reasons, compact = false }: { reasons: string[]; compact?: boolean }) {
  if (!reasons.length) return null;
  const list = <ul className="tender-reasons">{(compact ? reasons.slice(1) : reasons).map((reason) => <li key={reason}>{reason}</li>)}</ul>;
  if (!compact) return <section className="tender-reasons-section"><h3>Verification requirements</h3>{list}</section>;
  if (reasons.length === 1) return <p className="tender-context tender-single-reason">{reasons[0]}</p>;
  return <details className="tender-reasons-disclosure">
    <summary>{reasons[0]} <span>+{reasons.length - 1} more</span></summary>
    {list}
  </details>;
}

export function verificationLabel(value: string | undefined) {
  return value ? labelOf(value) : "Pending verification";
}

export function TenderStatusTabs({ selection, counts }: { selection: TenderSelection; counts: TenderCounts }) {
  function handleKey(event: KeyboardEvent<HTMLAnchorElement>, index: number) {
    let next = index;
    if (event.key === "ArrowLeft") next = (index + tenderBuckets.length - 1) % tenderBuckets.length;
    else if (event.key === "ArrowRight") next = (index + 1) % tenderBuckets.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tenderBuckets.length - 1;
    else if (event.key === " ") {
      event.preventDefault();
      event.currentTarget.click();
      return;
    } else return;
    event.preventDefault();
    const target = document.getElementById(`tender-tab-${tenderBuckets[next][0]}`);
    target?.focus();
    target?.click();
  }

  return <nav className="tender-status-tabs" role="tablist" aria-label="Tender status">
    {tenderBuckets.map(([key, label], index) => (
      <a key={key} id={`tender-tab-${key}`} href={tenderHref({ bucket: key })} role="tab"
        aria-selected={selection.bucket === key} aria-controls="tender-tab-results"
        tabIndex={selection.bucket === key ? 0 : -1} onKeyDown={(event) => handleKey(event, index)}>
        <span>{label}</span><strong aria-label={counts[key] == null ? "Count unavailable" : undefined}>{count(counts[key])}</strong>
      </a>
    ))}
  </nav>;
}
