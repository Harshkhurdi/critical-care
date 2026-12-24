"use client";

import { useEffect, useState } from "react";
import { Badge, Panel, TextLink, labelOf, safeSource } from "./dashboard-ui";
import {
  coverageState, coverageStates, discoveryAccessNotes, hasCoverageGap, hasDiscoveryGap, listingStatus,
  mirrorRoutes, pdfRetrieval, sharedRoutes, type CoverageSource, type PublicationRoute,
} from "./coverage-state";
import { CanaryMonitor } from "./canary-monitor";

type Cell = {
  region: string; region_key: string; equipment: string; equipment_key: string;
  configured_sources: string[]; implemented_sources: string[]; checked_sources: string[]; access_limits: string[];
  executed_regional_queries: number; outstanding_regional_queries: number;
  regional_pages_processed: number; regional_pages_remaining: number;
  candidates: number; confirmed_equipment: number; verified_delivery: number; verified_active: number;
  result?: string; last_verified_status?: string | null;
};
type Matrix = { scope_scan: { status: string; started_at: string } | null; rows: Cell[]; basis: string };
type RequiredSource = Omit<CoverageSource, "capabilities"> & {
  key: string; name: string; group: string; url: string | null; registered: boolean;
  classification: string; shared_with: string | null;
  manual_check_date: string | null; unresolved_tasks: number;
  scan_scope: string | null; scan_started_at: string | null;
  expected_pages: number; completed_pages: number; remaining_pages: number; can_resume: boolean;
  candidates: number; confirmed_equipment: number; verified_active: number;
  last_error: string | null; last_error_code?: string | null; next_action: string | null;
  discovery_methods: string[]; pagination_observed: boolean; document_route: boolean;
  primary_source_originals_saved: boolean; corrigendum_route: boolean; captcha_observed: boolean;
  last_successful_validation: string | null; limits: string[];
  capabilities?: {
    coverage_mode?: string;
    direct_opt_in?: boolean;
    direct_enabled?: boolean;
    archive_only?: boolean;
    search_configured: boolean;
    buyer_scope_configured: boolean;
    listing_state: string;
    current_restriction: string | null;
    archive_pages_completed: number;
    routes: (PublicationRoute & {
      parent: string | null;
      scope?: "geographic_proxy" | "related_buyer" | "exact_buyer";
      last_successful_check: string | null; matches: number | null; listing_pages: number; limit: string;
    })[];
    tenders_with_evidence: Record<string, number>;
  };
  method_checks: { method: string; last_successful_validation: string; pages_in_last_successful_scan: number }[];
};
type SourceMatrix = { rows: RequiredSource[]; basis: string; totals: Record<string, number> };
const scopeLabels = { geographic_proxy: "Geographic discovery scope", related_buyer: "Wider publishing authority", exact_buyer: "Named buyer search" };
const scanDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const detailCellStyle = { whiteSpace: "normal", minWidth: 210, maxWidth: 320 } as const;

export function CoverageMatrix() {
  const [matrix, setMatrix] = useState<Matrix | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void fetch("/backend/coverage/matrix", { cache: "no-store", signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Coverage is unavailable");
        return response.json() as Promise<Matrix>;
      }).then(setMatrix).catch(() => {
        if (!controller.signal.aborted) setLoadFailed(true);
      });
    return () => controller.abort();
  }, []);

  return <Panel title="Regional equipment coverage">
    {loadFailed ? <p role="alert">Coverage could not be loaded.</p> : null}
    {!matrix && !loadFailed ? <p>Loading regional coverage…</p> : null}
    {matrix ? <>
      <p>{matrix.basis}</p>
      <p>{matrix.scope_scan ? `Scan started ${scanDate.format(new Date(matrix.scope_scan.started_at))} IST (${matrix.scope_scan.status}).` : "No scan has run yet."}</p>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Regional equipment coverage table">
        <table aria-label="Regional equipment coverage">
          <thead><tr><th scope="col">Region</th><th scope="col">Equipment</th><th scope="col">Candidates</th>
            <th scope="col">Confirmed equipment</th><th scope="col">Verified delivery</th><th scope="col">Verified active</th>
            <th scope="col">Regional discovery</th></tr></thead>
          <tbody>{matrix.rows.map((row) => <tr key={`${row.region_key}:${row.equipment_key}`}>
            <th scope="row">{row.region}</th><td>{row.equipment}</td><td>{row.candidates}</td>
            <td>{row.confirmed_equipment}</td><td>{row.verified_delivery}</td><td>{row.verified_active}</td>
            <td><details><summary>{row.regional_pages_processed} pages checked · {row.regional_pages_remaining} remaining</summary>
              {row.result ? <p>{row.result}</p> : null}
              {row.last_verified_status ? <p>Last verified status {scanDate.format(new Date(row.last_verified_status))} IST</p> : null}
              <p>{row.executed_regional_queries} queries checked · {row.outstanding_regional_queries} outstanding</p>
              <dl>
                <dt>Configured sources</dt><dd>{row.configured_sources.join(", ") || "None"}</dd>
                <dt>Implemented sources</dt><dd>{row.implemented_sources.join(", ") || "None"}</dd>
                <dt>Checked sources</dt><dd>{row.checked_sources.join(", ") || "None"}</dd>
              </dl>
              {row.access_limits.length ? <ul>{row.access_limits.map((limit) => <li key={limit}>{limit}</li>)}</ul> : null}
            </details></td>
          </tr>)}</tbody>
        </table>
      </div>
    </> : null}
  </Panel>;
}

export function SourceRequirements() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<SourceMatrix | null>(null);
  const [error, setError] = useState(false);
  const [filter, setFilter] = useState("all");
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void fetch("/backend/coverage/sources", { cache: "no-store", signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Source coverage is unavailable.");
        return response.json() as Promise<SourceMatrix>;
      }).then((matrix) => { setData(matrix); setError(false); }).catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, [open]);
  const rows = data?.rows.filter((source) => {
    if (filter === "attention") return hasCoverageGap(source);
    if (filter === "eligible") return source.can_resume;
    return filter === "all" || coverageState(source) === filter;
  }) ?? [];

  return <><CanaryMonitor /><Panel title="Required procurement sources">
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>View source-completeness matrix</summary>
      {error ? <p role="alert">Required source coverage could not be loaded.</p> : null}
      {!data && !error ? <p>Checking source coverage…</p> : null}
      {data ? <>
        <p>{data.basis}</p>
        <p><strong>Discovery summary</strong> · {data.totals.registered} registered</p>
        <div className="scan-actions" role="group" aria-label="Discovery counts">
          {Object.entries(coverageStates).map(([key, label]) => <Badge key={key}>
            {data.rows.filter((row) => coverageState(row) === key).length} {label}
          </Badge>)}
        </div>
        <p>Discovery counts include configured routes awaiting a completed listing check.</p>
        <label>Filter procurement sources{" "}<select value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="all">All sources</option><option value="attention">Requiring attention</option>
          <option value="eligible">Eligible remaining work</option>
          {Object.entries(coverageStates).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        {rows.length === 0 ? <p>No sources match this filter.</p> : null}
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Source-completeness matrix">
          <table aria-label="Required procurement sources"><thead><tr>
            <th scope="col">Source</th><th scope="col">Discovery status</th><th scope="col">Discovery scope</th>
            <th scope="col">Saved tenders</th><th scope="col">PDF retrieval</th><th scope="col">Last successful listing check</th>
          </tr></thead><tbody>{rows.map((source) => {
            const url = safeSource(source.url);
            const capabilities = source.capabilities;
            const state = coverageState(source);
            const publicationRoutes = state === "mirror" ? mirrorRoutes(source) : sharedRoutes(source);
            const manual = state === "manual" || state === "interactive";
            const pdfMode = pdfRetrieval(source);
            return <tr key={source.key} style={{ verticalAlign: "top" }}>
              <th scope="row">{url ? <a href={url} target="_blank" rel="noreferrer">{source.name}</a> : source.name}<div>{source.group}</div></th>
              <td><Badge tone={hasDiscoveryGap(source) ? "warn" : "neutral"}>{coverageStates[state]}</Badge>
                {capabilities?.direct_enabled ? <div>{listingStatus(capabilities.listing_state)}</div> : null}
                {discoveryAccessNotes(source).map((note) => <div key={note}>{note}</div>)}
                <div>{source.registered ? "Registered" : "Unregistered"}</div>
                {source.shared_with ? <div>Shared official publication · {data.rows.find((row) => row.key === source.shared_with)?.name || source.shared_with}</div> : null}</td>
              <td style={detailCellStyle}>{source.discovery_methods.join(" · ") || "No dedicated automated listing"}
                {capabilities ? <details>
                  <summary>Listing access and alternative routes</summary>
                  <p>{capabilities.archive_pages_completed} saved archive pages</p>
                  {capabilities.direct_enabled !== undefined ? <p>Direct listing {capabilities.direct_enabled ? "enabled" : "disabled"}{capabilities.coverage_mode === "opt_in" ? ` · Opt-in ${capabilities.direct_opt_in ? "on" : "off"}` : ""}</p> : null}
                  <p>{capabilities.search_configured ? "Search configured" : "Manual discovery"}{capabilities.buyer_scope_configured ? " · Reviewed buyer or consignee search" : ""}</p>
                  {capabilities.routes.length ? <ul>
                    {capabilities.routes.map((route) => {
                      const url = safeSource(route.url);
                      return <li key={JSON.stringify([route.publisher, route.method, route.query, route.parent])}>
                        <strong>{url ? <a href={url} target="_blank" rel="noreferrer">{labelOf(route.publisher)}</a> : labelOf(route.publisher)} · {route.query}</strong>
                        <div>{labelOf(route.method)} · {listingStatus(route.status)}{route.last_successful_check ? ` · ${scanDate.format(new Date(route.last_successful_check))} IST` : ""}</div>
                        {route.scope ? <div>{scopeLabels[route.scope]}</div> : route.publisher === "gem" && route.method === "consignee" ? <div>Geographic discovery scope</div> : null}
                        {route.matches !== null ? <div>{route.matches} saved exact buyer observations</div> : null}
                        <div>{route.limit}</div>
                      </li>;
                    })}
                  </ul> : null}
                </details> : null}
                {source.scan_scope && source.scan_started_at ? <div>{source.scan_scope.replaceAll("_", " ")} scan · {scanDate.format(new Date(source.scan_started_at))} IST · {source.completed_pages} of {source.expected_pages} pages checked · {source.remaining_pages} remaining</div> : null}
                <div>{source.pagination_observed ? "Pagination validated" : "No saved pagination check"}</div>
                {source.method_checks.length ? <details><summary>Checks by listing method</summary><ul>
                  {source.method_checks.map((check) => <li key={check.method}>{check.method} · {check.pages_in_last_successful_scan} pages · {scanDate.format(new Date(check.last_successful_validation))} IST</li>)}
                </ul></details> : null}
                {publicationRoutes.length ? <ul aria-label="Official publication routes">{publicationRoutes.map((route) => {
                  const href = safeSource(route.url);
                  return <li key={`${route.publisher}:${route.method}:${route.query}`}>
                    {href ? <a href={href} target="_blank" rel="noreferrer">{labelOf(route.publisher)} · {route.query}</a> : route.query}
                    {` · ${listingStatus(route.status)}`}
                  </li>;
                })}</ul> : null}
                {source.limits.length ? <details><summary>Scope and limits</summary>
                  <ul>{source.limits.map((limit) => <li key={limit}>{limit}</li>)}</ul>
                </details> : null}</td>
              <td>{source.candidates} candidates · {source.confirmed_equipment} confirmed equipment · {source.verified_active} verified active</td>
              <td style={detailCellStyle}><Badge>{pdfMode}</Badge>
                {source.document_route ? <div>Reviewed automated original route</div> : null}
                {source.primary_source_originals_saved ? <div>Official original saved on a tender attributed to this source</div>
                  : <div>No saved official original attributed to this source</div>}
                {source.corrigendum_route ? <div>Supported corrigendum checks</div> : null}
                {manual || !source.document_route ? <details><summary>{manual ? "Open portal and import tender" : "Download and import PDF"}</summary>
                  <p>Use the official tender page to save the original and any corrigenda. Import the files in the review queue.</p>
                  {manual ? <p>{source.manual_check_date ? `Manual source review ${source.manual_check_date} IST.` : "No dated manual check is recorded."} {source.unresolved_tasks} outstanding assistance tasks.</p> : null}
                  <div className="scan-actions">
                    {url ? <a className="text-link" href={url} target="_blank" rel="noreferrer">Open official portal</a> : null}
                    <TextLink to="review-queue">Import downloaded tender</TextLink>
                  </div>
                </details> : null}
                {source.capabilities && Object.keys(source.capabilities.tenders_with_evidence).length ? <details>
                  <summary>Evidence saved on attributed tenders</summary>
                  <ul>{Object.entries(source.capabilities.tenders_with_evidence).map(([field, total]) =>
                    <li key={field}>{labelOf(field)} · {total}</li>)}</ul>
                </details> : null}</td>
              <td style={detailCellStyle}>{source.last_successful_validation ? `${scanDate.format(new Date(source.last_successful_validation))} IST` : "No completed listing checkpoint"}
                {source.last_error ? <div>{source.last_error}</div> : null}
                {source.next_action && hasCoverageGap(source) ? <div>{source.next_action}</div> : null}</td>
            </tr>;
          })}</tbody></table>
        </div>
      </> : null}
    </details>
  </Panel></>;
}
