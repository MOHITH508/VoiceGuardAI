import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { ErrorState, LoadingState, StatusBadge } from "../components/StatusViews";

export default function SystemHealthPage() {
  const [health, setHealth] = useState(null);
  const [invariants, setInvariants] = useState(null);
  const [policies, setPolicies] = useState([]);
  const [metricsPreview, setMetricsPreview] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, inv, pol, met] = await Promise.all([
        api.getHealth(),
        api.getInvariantsStatus(),
        api.getPolicies(),
        api.getMetricsText(),
      ]);
      setHealth(h);
      setInvariants(inv);
      setPolicies(pol);
      setMetricsPreview(
        met
          .split("\n")
          .filter((l) => l.startsWith("voiceguard_"))
          .slice(0, 30)
          .join("\n")
      );
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState message="Checking system health, invariants, and metrics..." />;
  if (error) return <ErrorState error={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">System Health &amp; Invariants</h1>
          <p className="mt-1 text-sm text-slate-400">
            Live readiness, 10-invariant verification status, active policy versions, and Prometheus telemetry.
          </p>
        </div>
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Re-verify Now
        </button>
      </div>

      {/* Health Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">API Status</div>
          <div className="mt-2"><StatusBadge status={health.status} /></div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Database Connectivity</div>
          <div className="mt-2 font-mono text-sm font-semibold text-emerald-400">{health.database.toUpperCase()}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">Active Policy Version</div>
          <div className="mt-2 font-mono text-sm font-semibold text-indigo-300">v{health.active_policy_version}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <div className="text-xs text-slate-400">LLM Adapter Mode</div>
          <div className="mt-2 font-mono text-sm font-semibold text-slate-200">{health.llm_provider}</div>
        </div>
      </div>

      {/* 10 Invariants */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">10-Invariant Verification Matrix</h2>
          <StatusBadge status={invariants.all_passed ? "passed" : "failed"} />
        </div>
        <div className="grid gap-2 md:grid-cols-2">
          {invariants.checks.map((c) => (
            <div
              key={c.invariant_id}
              className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
            >
              <div>
                <span className="font-mono font-semibold text-indigo-300">{c.invariant_id}</span>{" "}
                <span className="text-slate-200">{c.name}</span>
              </div>
              <span className={c.passed ? "font-semibold text-emerald-400" : "font-semibold text-rose-400"}>
                {c.passed ? "PASS" : `FAIL (${c.violations_found})`}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Active Policies & Prometheus Metrics */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="mb-3 text-sm font-semibold text-white">Configured Policies ({policies.length})</h2>
          <div className="max-h-72 space-y-2 overflow-y-auto pr-1 text-xs">
            {policies.map((p) => (
              <div key={p.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-indigo-300">
                    {p.policy_id} (v{p.version})
                  </span>
                  <span className="uppercase text-slate-400">{p.severity}</span>
                </div>
                <div className="mt-1 font-medium text-slate-200">{p.name}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h2 className="mb-3 text-sm font-semibold text-white">Live Prometheus Metrics (/metrics)</h2>
          <pre className="max-h-72 overflow-auto rounded-lg bg-slate-950 p-3 font-mono text-[11px] text-emerald-300">
            {metricsPreview || "No voiceguard_ metrics emitted yet."}
          </pre>
        </div>
      </div>
    </div>
  );
}
