import React from "react";
import { AlertTriangle, Inbox, Loader2 } from "lucide-react";

export function LoadingState({ message = "Loading live telemetry..." }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-slate-800 bg-slate-900/60 p-12 text-slate-400">
      <Loader2 className="mb-3 h-7 w-7 animate-spin text-indigo-400" />
      <p className="text-sm">{message}</p>
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-6 text-rose-200">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
        <div className="flex-1">
          <h3 className="font-semibold text-rose-100">Unable to load data from backend API</h3>
          <p className="mt-1 text-sm text-rose-300">{error?.message || String(error)}</p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="mt-3 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-500"
            >
              Retry Request
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function EmptyState({ title = "No records found", description = "Adjust filters or ingest conversations to populate this view." }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-12 text-center">
      <Inbox className="mb-3 h-8 w-8 text-slate-500" />
      <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-400">{description}</p>
    </div>
  );
}

export function StatusBadge({ status }) {
  const map = {
    passed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    flagged: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    pending: "bg-slate-700/40 text-slate-300 border-slate-600/40",
    healthy: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    active: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  };
  const cls = map[status] || "bg-slate-800 text-slate-300 border-slate-700";
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}>
      {status || "unknown"}
    </span>
  );
}

export function SeverityBadge({ severity }) {
  const map = {
    critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
    high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
    medium: "bg-amber-500/20 text-amber-300 border-amber-500/40",
    low: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  };
  const cls = map[severity] || "bg-slate-800 text-slate-300 border-slate-700";
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${cls}`}>
      {severity || "n/a"}
    </span>
  );
}

export function RiskScorePill({ score, category }) {
  if (score === null || score === undefined) {
    return <span className="text-xs text-slate-500">—</span>;
  }
  const colorMap = {
    critical: "text-rose-400",
    high: "text-orange-400",
    moderate: "text-amber-400",
    low: "text-emerald-400",
  };
  return (
    <div className="flex items-center gap-2">
      <span className={`font-mono text-sm font-semibold ${colorMap[category] || "text-slate-200"}`}>
        {Number(score).toFixed(1)}
      </span>
      <span className="text-xs capitalize text-slate-400">({category})</span>
    </div>
  );
}
