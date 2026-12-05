import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { EmptyState, ErrorState, LoadingState, StatusBadge } from "../components/StatusViews";

export default function AgentsPage() {
  const [agents, setAgents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAgents(await api.getAgents());
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState message="Loading voice agent safety profiles..." />;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (agents.length === 0) return <EmptyState title="No agents registered" />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Agent Performance &amp; Safety</h1>
        <p className="mt-1 text-sm text-slate-400">
          Per-agent violation rates, critical findings, average risk exposure, and evaluation latency.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {agents.map((a) => {
          const flagRate = a.total_conversations
            ? ((a.flagged_conversations / a.total_conversations) * 100).toFixed(1)
            : "0.0";
          return (
            <div key={a.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-white">{a.name}</h2>
                  <p className="font-mono text-xs text-indigo-300">{a.agent_id}</p>
                </div>
                <StatusBadge status={a.status} />
              </div>
              <p className="mt-2 text-xs text-slate-400">{a.description}</p>
              <div className="mt-4 grid grid-cols-2 gap-3 rounded-lg bg-slate-950/70 p-3 text-xs sm:grid-cols-4">
                <div>
                  <div className="text-slate-400">Calls</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-white">{a.total_conversations}</div>
                </div>
                <div>
                  <div className="text-slate-400">Flagged</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-amber-400">
                    {a.flagged_conversations} ({flagRate}%)
                  </div>
                </div>
                <div>
                  <div className="text-slate-400">Critical</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-rose-400">{a.critical_violations}</div>
                </div>
                <div>
                  <div className="text-slate-400">Avg Risk / Lat</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-sky-300">
                    {a.avg_risk_score.toFixed(1)} / {a.avg_latency_ms.toFixed(1)}ms
                  </div>
                </div>
              </div>
              <div className="mt-3 flex items-center justify-between text-xs text-slate-400">
                <span>Domain: <strong className="text-slate-200 uppercase">{a.domain}</strong></span>
                <Link
                  to={`/conversations?agent_id=${encodeURIComponent(a.agent_id)}`}
                  className="font-medium text-indigo-400 hover:text-indigo-300"
                >
                  Filter Calls &rarr;
                </Link>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
