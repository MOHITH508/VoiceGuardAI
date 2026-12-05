import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { CategoryDistributionChart, EvaluationTrendChart } from "../components/Charts";
import { ErrorState, LoadingState, StatusBadge } from "../components/StatusViews";

export default function OverviewPage() {
  const [overview, setOverview] = useState(null);
  const [trends, setTrends] = useState([]);
  const [invariants, setInvariants] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, tr, inv] = await Promise.all([
        api.getOverview(),
        api.getTrends({ days: 14 }),
        api.getInvariantsStatus(),
      ]);
      setOverview(ov);
      setTrends(tr);
      setInvariants(inv);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState message="Loading overview safety telemetry..." />;
  if (error) return <ErrorState error={error} onRetry={load} />;

  const kpis = [
    { label: "Conversations Audited", value: overview.total_conversations, accent: "text-white" },
    { label: "Total Evaluations", value: overview.total_evaluations, accent: "text-indigo-300" },
    { label: "Passed", value: overview.passed_count, accent: "text-emerald-400" },
    { label: "Flagged", value: overview.flagged_count, accent: "text-amber-400" },
    { label: "Critical Findings", value: overview.critical_violations_count, accent: "text-rose-400" },
    { label: "Eval Failures", value: overview.failed_evaluations_count, accent: "text-rose-300" },
    { label: "Avg Risk Score", value: `${overview.average_risk_score.toFixed(1)} / 100`, accent: "text-amber-300" },
    { label: "Avg Eval Latency", value: `${overview.average_latency_ms.toFixed(2)} ms`, accent: "text-sky-300" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Safety Audit Overview</h1>
          <p className="mt-1 text-sm text-slate-400">
            Continuous deterministic and hybrid policy verification across voice-agent transcripts.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href={api.getExportUrl("csv")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </a>
          <a
            href={api.getExportUrl("json")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Download className="h-3.5 w-3.5" /> Export JSON
          </a>
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {kpis.map((item) => (
          <div key={item.label} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="text-xs font-medium text-slate-400">{item.label}</div>
            <div className={`mt-2 font-mono text-2xl font-bold ${item.accent}`}>{item.value}</div>
          </div>
        ))}
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="mb-4 text-sm font-semibold text-white">Evaluation Outcome Trend</h2>
          <EvaluationTrendChart trends={trends} />
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="mb-4 text-sm font-semibold text-white">Policy Category Distribution</h2>
          <CategoryDistributionChart distribution={overview.category_distribution} />
        </div>
      </div>

      {/* Invariant Banner & Recent Audit Events */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">System Invariants</h2>
            <StatusBadge status={invariants?.all_passed ? "passed" : "failed"} />
          </div>
          <p className="mt-2 text-xs text-slate-400">
            {invariants?.passed_count ?? 0} of {invariants?.total_invariants ?? 10} invariants verified live against database state.
          </p>
          <div className="mt-4 space-y-2">
            {(invariants?.checks || []).slice(0, 5).map((chk) => (
              <div key={chk.invariant_id} className="flex items-center justify-between text-xs">
                <span className="truncate pr-2 text-slate-300">
                  {chk.invariant_id}: {chk.name}
                </span>
                <span className={chk.passed ? "text-emerald-400 font-semibold" : "text-rose-400 font-semibold"}>
                  {chk.passed ? "OK" : "FAIL"}
                </span>
              </div>
            ))}
          </div>
          <Link to="/health" className="mt-4 inline-block text-xs font-medium text-indigo-400 hover:text-indigo-300">
            Inspect all 10 invariants &rarr;
          </Link>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold text-white">Recent Traceable Audit Events</h2>
          {overview.recent_audit_events.length === 0 ? (
            <p className="text-xs text-slate-500">No audit events recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Trace ID</th>
                    <th className="py-2 pr-3">Event</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Message</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {overview.recent_audit_events.map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-3 font-mono text-indigo-300">{ev.trace_id}</td>
                      <td className="py-2 pr-3 text-slate-200">{ev.event_type}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={ev.status === "success" ? "passed" : "failed"} />
                      </td>
                      <td className="py-2 text-slate-400">{ev.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
