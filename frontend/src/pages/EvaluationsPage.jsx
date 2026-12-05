import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  RiskScorePill,
  StatusBadge,
} from "../components/StatusViews";

export default function EvaluationsPage() {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getEvaluations({ status: statusFilter, limit: 100 });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Evaluation History</h1>
          <p className="mt-1 text-sm text-slate-400">
            Immutable audit trail of {total} policy evaluation runs with full provenance and latency.
          </p>
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Outcomes</option>
          <option value="passed">Passed</option>
          <option value="flagged">Flagged</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-3">Eval ID</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Risk Score</th>
                <th className="px-4 py-3">Findings</th>
                <th className="px-4 py-3">Policy Ver</th>
                <th className="px-4 py-3">Evaluator</th>
                <th className="px-4 py-3">Latency</th>
                <th className="px-4 py-3">Invariants</th>
                <th className="px-4 py-3 text-right">Call</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {items.map((ev) => (
                <tr key={ev.id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono text-slate-300">{ev.id.slice(0, 10)}...</td>
                  <td className="px-4 py-3"><StatusBadge status={ev.status} /></td>
                  <td className="px-4 py-3"><RiskScorePill score={ev.risk_score} category={ev.risk_category} /></td>
                  <td className="px-4 py-3 font-mono text-slate-200">{ev.violations?.length || 0}</td>
                  <td className="px-4 py-3 font-mono text-slate-300">{ev.policy_version}</td>
                  <td className="px-4 py-3 text-slate-300">{ev.evaluator_type}</td>
                  <td className="px-4 py-3 font-mono text-sky-300">{ev.latency_ms.toFixed(2)} ms</td>
                  <td className="px-4 py-3">
                    <span className={ev.invariant_checks_passed ? "text-emerald-400" : "text-rose-400"}>
                      {ev.invariant_checks_passed ? "Verified" : "Failed"}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/conversations/${ev.conversation_id}`}
                      className="font-medium text-indigo-400 hover:text-indigo-300"
                    >
                      Inspect &rarr;
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
