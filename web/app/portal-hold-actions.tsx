import { useEffect, useState } from "react";

export type HoldTarget = { scan_id: string; source_key: string; page_key: string };
export type HoldActionResult = { message: string; failed: boolean };
type AssistedSession = {
  session_id: string;
  state: "starting" | "waiting" | "validated" | "failed" | "expired";
  detail: string;
};
type ProbeResult = { validated: boolean; detail: string; error_code: string | null };

class HoldRequestError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

export async function holdRequest<T>(path: string, options: RequestInit): Promise<T> {
  const response = await fetch(`/backend/portal-holds/${path}`, {
    cache: "no-store", signal: AbortSignal.timeout(45_000), ...options,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new HoldRequestError(response.status, typeof result?.detail === "string" ? result.detail : `The local portal service returned HTTP ${response.status}.`);
  }
  return result;
}

function ongoing(session: AssistedSession) {
  return session.state === "starting" || session.state === "waiting";
}

export function RouteHoldActions({ host, target, test, assist, cooldown, onResult }: {
  host: string;
  target: HoldTarget;
  test: boolean;
  assist: boolean;
  cooldown: boolean;
  onResult: (result: HoldActionResult | null) => void;
}) {
  const [busy, setBusy] = useState<"test" | "launch" | "complete" | null>(null);
  const [session, setSession] = useState<AssistedSession | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [statusError, setStatusError] = useState("");
  const basePath = encodeURIComponent(host);
  const sessionPath = session ? `${basePath}/assisted-session/${encodeURIComponent(session.session_id)}` : null;

  useEffect(() => {
    if (!sessionPath || busy) return;
    const controller = new AbortController();
    let timer: number;
    async function checkStatus(path: string) {
      try {
        const result = await holdRequest<AssistedSession>(path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        });
        if (controller.signal.aborted) return;
        setStatusError("");
        if (!ongoing(result)) {
          setSession(null);
          onResult({ message: result.detail, failed: result.state !== "validated" });
          return;
        }
        setSession(result);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof HoldRequestError && error.status === 404) {
          setSession(null);
          setStatusError("");
          onResult({ message: error.message, failed: true });
          return;
        }
        setStatusError("The assisted browser status could not be refreshed. Checking again…");
      }
      timer = window.setTimeout(() => void checkStatus(path), 2500);
    }
    timer = window.setTimeout(() => void checkStatus(sessionPath), 2500);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [sessionPath, busy, onResult]);

  async function act(action: NonNullable<typeof busy>) {
    if (busy || (action === "complete" ? confirmed || session?.state !== "waiting" : cooldown || session)) return;
    const path = action === "complete" ? sessionPath : `${basePath}/${action === "launch" ? "assisted-session" : "test-and-clear"}`;
    if (!path) return;
    onResult(null);
    setStatusError("");
    setBusy(action);
    const postTarget = {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scan_id: target.scan_id, source_key: target.source_key, page_key: target.page_key }),
    };
    try {
      if (action === "test") {
        const result = await holdRequest<ProbeResult>(path, postTarget);
        onResult({ message: [result.error_code, result.detail].filter(Boolean).join(" · "), failed: !result.validated });
      } else {
        const result = await holdRequest<AssistedSession>(path, action === "launch" ? postTarget : { method: "POST" });
        if (ongoing(result)) {
          setConfirmed(action === "complete");
          setSession(result);
        } else {
          setSession(null);
          onResult({ message: result.detail, failed: result.state !== "validated" });
        }
      }
    } catch (error) {
      onResult({ message: error instanceof Error ? error.message : "The portal action could not be confirmed.", failed: true });
    } finally {
      setBusy(null);
    }
  }

  return <>
    <div className="scan-actions">
      {test ? <button type="button" className="button" disabled={Boolean(busy || session || cooldown)} onClick={() => void act("test")}>
        {busy === "test" ? "Checking saved listing…" : "Test & Clear"}
      </button> : null}
      {assist ? <button type="button" className="button" disabled={Boolean(busy || session || cooldown)} onClick={() => void act("launch")}>
        {busy === "launch" ? "Launching browser…" : "Launch Assisted Browser Session"}
      </button> : null}
    </div>
    {cooldown && !session ? <p>Route actions are on cooldown. Refresh holds after the next allowed time.</p> : null}
    {session ? <div className="scan-confirm">
      <p role="status">{session.detail}</p>
      {!confirmed ? <p>Complete human verification in the assisted browser window. Enter only the CAPTCHA response, leave account fields blank, and keep the official listing open.</p> : null}
      <button type="button" className="button" disabled={Boolean(busy || confirmed || session.state !== "waiting")} onClick={() => void act("complete")}>
        {busy === "complete" || confirmed ? "Checking assisted listing…" : "Confirm Assisted Session"}
      </button>
    </div> : null}
    {statusError ? <p role="status">{statusError}</p> : null}
  </>;
}
