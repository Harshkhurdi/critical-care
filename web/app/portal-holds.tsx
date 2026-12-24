import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Badge, Empty, Panel, labelOf, safeSource } from "./dashboard-ui";
import { coverageStates } from "./coverage-state";
import { holdRequest, RouteHoldActions, type HoldActionResult, type HoldTarget } from "./portal-hold-actions";

type HeldRoute = HoldTarget & {
  url: string;
  method?: string;
  probe_after?: string | null;
  error_code: string | null;
  detail: string | null;
  assistance_status: string | null;
  supports_revalidation: boolean;
  supports_assisted_session?: boolean;
  allowed: boolean;
  last_review_state: string | null;
  authorization_expires: string | null;
  review_detail: string | null;
};

type PortalHold = {
  host: string;
  block_code: string;
  restriction_scope: "host" | "route";
  source_key?: string;
  page_key?: string;
  method?: string;
  url?: string;
  lease_until?: string | null;
  first_recorded_failure: string | null;
  last_success: string | null;
  last_revalidated: string | null;
  last_attempted: string | null;
  next_allowed: string | null;
  probe_after?: string | null;
  required_action: string;
  routes: HeldRoute[];
};

type NicRoute = {
  host: string;
  source_key: string;
  page_key: string;
  method: string;
  hold_reason: string | null;
  next_allowed: string | null;
  assisted_at: string | null;
  cleared_at: string | null;
};

function NicRoutes({ routes }: { routes: NicRoute[] }) {
  const hosts = [...new Set(routes.map((route) => route.host))];
  const held = routes.filter((route) => route.hold_reason).length;
  return <details>
    <summary>NIC checkpoints across {hosts.length} hosts · {held} held · {routes.length - held} without a recorded hold</summary>
    <p>These are current entry routes. Every request still requires publisher checks and host pacing.
      A human capture saves one listing and leaves automated access unchanged.</p>
    {hosts.map((host) => <details key={host}>
      <summary>{host}</summary>
      <ul>{routes.filter((route) => route.host === host).map((route) =>
        <li key={route.source_key + "/" + route.page_key}>
          <strong>{route.source_key} · {route.page_key}</strong> · {route.method} ·{" "}
          <Badge tone={route.hold_reason ? "warn" : "neutral"}>
            {route.hold_reason ? "Held · " + labelOf(route.hold_reason) : "No recorded hold"}
          </Badge>
          {isCoolingDown(route.next_allowed) && <div>Host pacing until {timeLabel(route.next_allowed)}</div>}
          {route.cleared_at && <div>Last successful route check {timeLabel(route.cleared_at)}</div>}
          {route.assisted_at && <div>Last human capture {timeLabel(route.assisted_at)}</div>}
        </li>)}</ul>
    </details>)}
  </details>;
}

const indiaTime = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});

function timeLabel(value: string | null) {
  return value ? `${indiaTime.format(new Date(value))} IST` : "No saved result";
}

function routeKey(route: HeldRoute) {
  return JSON.stringify([route.scan_id, route.source_key, route.page_key, route.url, route.method]);
}

function isCoolingDown(value?: string | null) {
  return Boolean(value && Date.parse(value) > Date.now());
}

function RevalidateRoute({ hold, onResult }: { hold: PortalHold; onResult: (result: HoldActionResult | null) => void }) {
  const [selected, setSelected] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const choices = hold.routes.filter((route) => route.supports_revalidation);
  const route = choices.find((item) => routeKey(item) === selected);
  const coolDown = isCoolingDown(hold.next_allowed) || isCoolingDown(hold.lease_until)
    || Boolean(hold.last_attempted && Date.parse(hold.last_attempted) + 600_000 > Date.now());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!route || busy || !confirmed || coolDown) return;
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    onResult(null);
    try {
      const value = await holdRequest<{ detail: string; validated: boolean }>(`${encodeURIComponent(hold.host)}/revalidate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scan_id: route.scan_id, source_key: route.source_key, page_key: route.page_key,
          permission_url: fields.get("permission_url"), permission_summary: fields.get("permission_summary"),
          publisher_permission_confirmed: true,
        }),
      });
      onResult({ message: value.detail, failed: !value.validated });
    } catch (error) {
      onResult({ message: error instanceof Error ? error.message : "The local request did not return a result.", failed: true });
    } finally {
      setBusy(false);
    }
  }

  if (!choices.length) return null;
  return <details>
    <summary>Revalidate a publisher-authorized route</summary>
    <form className="scan-confirm" onSubmit={submit}>
      <p>A successful check permits only this exact public listing for up to 24 hours. Use Scan Monitor to resume the eligible page.</p>
      <label>Saved route
        <select value={selected} onChange={(event) => setSelected(event.currentTarget.value)} required disabled={busy}>
          <option value="">Choose a route</option>
          {choices.map((item) => <option key={routeKey(item)} value={routeKey(item)}>{item.source_key} · {item.page_key}</option>)}
        </select>
      </label>
      <label>Publisher authorization URL <input name="permission_url" type="url" required maxLength={900} disabled={busy} /></label>
      <label>Approved scope <textarea name="permission_summary" required minLength={20} maxLength={750} disabled={busy} /></label>
      <label><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.currentTarget.checked)} disabled={busy} />
        The publisher authorizes unattended access to this exact public route.</label>
      <button type="submit" className="button scan-primary" disabled={!route || !confirmed || busy || coolDown}>
        {busy ? "Checking approved route…" : "Run one listing check"}
      </button>
      {coolDown ? <p>Revalidation is on cooldown. Refresh this section before retrying.</p> : null}
    </form>
  </details>;
}

export function PortalHolds({ onActionSuccess }: { onActionSuccess: () => void }) {
  const [holds, setHolds] = useState<PortalHold[] | null>(null);
  const [nicRoutes, setNicRoutes] = useState<NicRoute[]>([]);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<HoldActionResult | null>(null);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  const recordResult = useCallback((next: HoldActionResult | null) => {
    setResult(next);
    if (next) {
      refresh();
      if (!next.failed) onActionSuccess();
    }
  }, [onActionSuccess, refresh]);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort("timeout"), 8000);
    let current = true;
    async function loadHolds() {
      try {
        const response = await fetch("/backend/portal-holds", { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const report = await response.json() as { holds: PortalHold[]; nic_routes?: NicRoute[] };
        if (!Array.isArray(report.holds)) throw new Error();
        if (current) { setHolds(report.holds); setNicRoutes(report.nic_routes ?? []); setError(""); }
      } catch {
        if (current) setError("Portal holds could not be refreshed.");
      } finally {
        window.clearTimeout(timeout);
      }
    }
    void loadHolds();
    return () => { current = false; window.clearTimeout(timeout); controller.abort(); };
  }, [revision]);

  return <Panel title="Portal access holds" subtitle="Find affected official routes and their saved access evidence."
    action={<button className="button" type="button" onClick={refresh}>Refresh holds</button>}>
    {error ? <p role="alert">{error}</p> : null}
    {result ? <p role={result.failed ? "alert" : "status"}>{result.message}</p> : null}
    {nicRoutes.length && !error ? <NicRoutes routes={nicRoutes} /> : null}
    {!holds?.length ? <Empty title={error ? "Access diagnostics unavailable" : holds ? "No recorded portal holds" : "Loading portal holds"}>
      Portal restrictions and authorized route checks appear here.
    </Empty> : <ul className="scan-assistance-list">
      {holds.map((hold) => {
        const routeOnly = hold.restriction_scope === "route";
        const affectedRoute = routeOnly ? hold.routes[0] : undefined;
        const url = safeSource(affectedRoute?.url ?? hold.url ?? null);
        return <li key={JSON.stringify([hold.host, hold.restriction_scope, hold.source_key ?? affectedRoute?.source_key,
          hold.page_key ?? affectedRoute?.page_key, hold.url ?? affectedRoute?.url, hold.method ?? affectedRoute?.method])}>
        <div className="scan-assistance-header"><strong>{hold.host}</strong><span>
          <Badge tone="warn">{coverageStates[hold.routes.some((route) => route.supports_assisted_session || route.supports_revalidation) ? "interactive" : "manual"]}</Badge>{" "}<Badge tone="warn">{labelOf(hold.block_code)}</Badge>
        </span></div>
        <dl className="scan-facts">
          <div><dt>Restriction</dt><dd>{routeOnly ? "Listing route" : "Host-wide"}</dd></div>
          {routeOnly ? <div><dt>Affected route</dt><dd>{affectedRoute?.source_key ?? hold.source_key} · {affectedRoute?.page_key ?? hold.page_key}</dd></div> : null}
          {routeOnly && (affectedRoute?.method || hold.method) ? <div><dt>Request method</dt><dd>{affectedRoute?.method ?? hold.method}</dd></div> : null}
          <div><dt>First recorded failure</dt><dd>{timeLabel(hold.first_recorded_failure)}</dd></div>
          <div><dt>Last successful listing</dt><dd>{timeLabel(hold.last_success)}</dd></div>
          <div><dt>Last revalidation</dt><dd>{timeLabel(hold.last_revalidated)}</dd></div>
          {hold.next_allowed ? <div><dt>{routeOnly ? "Scheduled retry eligibility" : "Next allowed check"}</dt><dd>{timeLabel(hold.next_allowed)}</dd></div> : null}
          {routeOnly && (hold.probe_after || affectedRoute?.probe_after) ? <div><dt>Next allowed check</dt><dd>{timeLabel(hold.probe_after ?? affectedRoute?.probe_after ?? null)}</dd></div> : null}
        </dl>
        <p>{hold.required_action}</p>
        {routeOnly && url ? <a href={url} target="_blank" rel="noreferrer">Open official route</a> : null}
        {affectedRoute && (affectedRoute.supports_revalidation || affectedRoute.supports_assisted_session) ? <RouteHoldActions
          host={hold.host} target={affectedRoute} test={affectedRoute.supports_revalidation} assist={Boolean(affectedRoute.supports_assisted_session)}
          cooldown={isCoolingDown(hold.probe_after) || isCoolingDown(affectedRoute.probe_after) || isCoolingDown(hold.lease_until)}
          onResult={recordResult} /> : null}
        {hold.routes.length ? <details>
          <summary>{hold.routes.length} recorded listing routes</summary>
          <ul>
            {hold.routes.map((route) => {
              const url = safeSource(route.url);
              return <li key={routeKey(route)}>
                <strong>{route.source_key} · {route.page_key}</strong>{route.method ? ` · ${route.method}` : null}{url && !routeOnly ? <> <a href={url} target="_blank" rel="noreferrer">Open official route</a></> : null}
                <div>{route.detail || labelOf(route.error_code || "held")}</div>
                {route.assistance_status ? <div>Assistance task {labelOf(route.assistance_status)}</div> : null}
                {route.last_review_state ? <div>{labelOf(route.last_review_state)} · {route.review_detail}</div> : null}
                {route.allowed ? <div>Authorized through {timeLabel(route.authorization_expires)}</div> : null}
              </li>;
            })}
          </ul>
        </details> : null}
        {!routeOnly ? <RevalidateRoute hold={hold} onResult={recordResult} /> : null}
      </li>;
      })}
    </ul>}
  </Panel>;
}
