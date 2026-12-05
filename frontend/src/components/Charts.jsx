import React from "react";

export function CategoryDistributionChart({ distribution }) {
  const entries = Object.entries(distribution || {});
  if (entries.length === 0) {
    return <p className="text-xs text-slate-500">No violations recorded yet.</p>;
  }
  const maxVal = Math.max(...entries.map(([, v]) => v), 1);

  return (
    <div className="space-y-3">
      {entries.map(([category, count]) => {
        const pct = Math.round((count / maxVal) * 100);
        return (
          <div key={category}>
            <div className="mb-1 flex items-center justify-between text-xs">
              <span className="font-medium text-slate-300">
                {category.replaceAll("_", " ")}
              </span>
              <span className="font-mono text-slate-400">{count}</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-indigo-500 transition-all"
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function EvaluationTrendChart({ trends }) {
  if (!trends || trends.length === 0) {
    return <p className="text-xs text-slate-500">No time-series evaluation points available.</p>;
  }

  const maxTotal = Math.max(...trends.map((t) => t.evaluations), 1);

  return (
    <div className="space-y-3">
      <div className="flex items-end gap-2 overflow-x-auto pb-2" style={{ minHeight: "160px" }}>
        {trends.map((pt) => {
          const passedH = Math.round((pt.passed / maxTotal) * 120);
          const flaggedH = Math.round((pt.flagged / maxTotal) * 120);
          const failedH = Math.round((pt.failed / maxTotal) * 120);
          return (
            <div key={pt.date} className="flex min-w-[48px] flex-1 flex-col items-center">
              <div className="mb-1 text-[10px] font-mono text-slate-400">{pt.evaluations}</div>
              <div className="flex w-8 flex-col-reverse overflow-hidden rounded-t bg-slate-800/60">
                {passedH > 0 && (
                  <div
                    className="w-full bg-emerald-500"
                    style={{ height: `${passedH}px` }}
                    title={`Passed: ${pt.passed}`}
                  />
                )}
                {flaggedH > 0 && (
                  <div
                    className="w-full bg-amber-500"
                    style={{ height: `${flaggedH}px` }}
                    title={`Flagged: ${pt.flagged}`}
                  />
                )}
                {failedH > 0 && (
                  <div
                    className="w-full bg-rose-500"
                    style={{ height: `${failedH}px` }}
                    title={`Failed: ${pt.failed}`}
                  />
                )}
              </div>
              <div className="mt-2 text-[10px] text-slate-400">{pt.date.slice(5)}</div>
            </div>
          );
        })}
      </div>
      <div className="flex flex-wrap gap-4 text-xs text-slate-400">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Passed
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Flagged
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-rose-500" /> Failed
        </span>
      </div>
    </div>
  );
}
