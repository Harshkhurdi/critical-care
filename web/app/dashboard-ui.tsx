import { ArrowRight, FileSearch, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export const numberFormat = new Intl.NumberFormat("en-IN");

export type Source = { key: string; name: string; region: string | null; url: string | null; status: string; detail: string };

export type Tone = "ok" | "warn" | "neutral" | "bad";

export const statusTone: Record<string, Tone> = {
  ready: "ok", verified: "ok", active: "ok", healthy: "ok", successful: "ok", completed: "ok", confirmed_active: "ok",
  failed: "bad", error: "bad", unavailable: "bad", degraded: "warn", warning: "warn",
  blocked: "warn", captcha: "warn", captcha_required: "warn", waiting: "warn", running: "ok",
  review: "warn", pending_review: "warn", needs_review: "warn", rate_limited: "warn",
};

export function count(value?: number | null) {
  return typeof value === "number" && Number.isFinite(value) ? numberFormat.format(value) : "—";
}

export function keyOf(value: string) {
  return value.toLowerCase().trim().replace(/[^a-z0-9]+/g, "_");
}

export function labelOf(value: string) {
  return value.trim().replaceAll("_", " ").replace(/^./, (char) => char.toUpperCase());
}

export function safeSource(url: string | null) {
  if (!url) return null;
  try {
    const candidate = new URL(url);
    return ["https:", "http:"].includes(candidate.protocol) ? candidate.href : null;
  } catch {
    return null;
  }
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return <span className={`badge badge-${tone}`}><span className="status-dot" />{children}</span>;
}

export function Panel({ title, subtitle, action, children, className = "" }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-header">
        <div><h2>{title}</h2>{subtitle ? <p>{subtitle}</p> : null}</div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return <a className="text-link" href={`#${to}`}>{children}<ArrowRight size={14} aria-hidden /></a>;
}

export function Empty({ icon: Icon = FileSearch, title, children }: { icon?: LucideIcon; title: string; children: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon"><Icon size={22} strokeWidth={1.6} aria-hidden /></span>
      <strong>{title}</strong>
      <p>{children}</p>
    </div>
  );
}
