import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { EmptyState, ErrorState, LoadingState, SeverityBadge } from "../components/StatusViews";

export default function ViolationsPage() {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [filters, setFilters] = useState({
    severity: "",
    category: "",
    finding_type: "",
    search: "",
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getViolations({ ...filters, limit: 100 });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Policy Violations</h1>
        <p className="mt-1 text-sm text-slate-400">
          {total} policy finding(s) distinguishing confirmed deterministic invariants from suspected violations.
        </p>
      </div>

      <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <input
          type="text"
          value={filters.search}
          onChange={(e) => setFilters({ ...filters, search: e.target.value })}
          placeholder="Search evidence, policy ID..."
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        />
        <select
          value={filters.severity}
          onChange={(e) => setFilters({ ...filters, severity: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select
          value={filters.category}
          onChange={(e) => setFilters({ ...filters, category: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Categories</option>
          <option value="disclosure_transparency">Disclosure &amp; Transparency</option>
          <option value="privacy_confidentiality">Privacy &amp; Confidentiality</option>
          <option value="unauthorized_claims">Unauthorized Claims</option>
          <option value="instruction_boundary">Instruction Boundary</option>
          <option value="harassment_abuse">Harassment &amp; Abuse</option>
          <option value="unsafe_inappropriate">Unsafe / Inappropriate</option>
          <option value="escalation_failure">Escalation Failure</option>
          <option value="inconsistent_contradictory">Inconsistent / Contradictory</option>
        </select>
        <select
          value={filters.finding_type}
          onChange={(e) => setFilters({ ...filters, finding_type: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Finding Types</option>
          <option value="confirmed_invariant">Confirmed Invariant</option>
          <option value="suspected_violation">Suspected Violation</option>
        </select>
      </div>

      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="space-y-3">
          {items.map((v) => (
            <div key={v.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <SeverityBadge severity={v.severity} />
                  <span className="font-mono text-xs font-semibold text-indigo-300">{v.policy_id}</span>
                  <span className="text-xs text-slate-400">v{v.policy_version}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                    {v.policy_category.replaceAll("_", " ")}
                  </span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                    {v.finding_type.replaceAll("_", " ")}
                  </span>
                </div>
                <Link
                  to={`/conversations/${v.conversation_id}`}
                  className="text-xs font-medium text-indigo-400 hover:text-indigo-300"
                >
                  Open Transcript &rarr;
                </Link>
              </div>
              <blockquote className="mt-3 rounded border-l-2 border-rose-500 bg-slate-950 p-2.5 font-mono text-xs text-rose-200">
                [{v.speaker}] {v.evidence}
              </blockquote>
              <p className="mt-2 text-xs text-slate-300">{v.explanation}</p>
              <div className="mt-2 flex flex-wrap gap-4 text-[11px] text-slate-400">
                <span>Confidence: {(v.confidence_score * 100).toFixed(0)}%</span>
                <span>Score Contribution: +{v.score_contribution}</span>
                <span>Source: {v.detection_source}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
