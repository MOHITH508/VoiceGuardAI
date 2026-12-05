import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StatusViews";

export default function BenchmarksPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getBenchmarksLatest());
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) return <LoadingState message="Loading recorded benchmark artifacts..." />;
  if (error) return <ErrorState error={error} onRetry={load} />;

  if (!data?.available) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold tracking-tight text-white">Benchmark Results</h1>
        <EmptyState
          title="No benchmark results recorded yet"
          description="Run scripts/run_benchmarks.py or make benchmark to record real measured latency, throughput, and accuracy metrics."
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Empirical Benchmark Results</h1>
        <p className="mt-1 text-sm text-slate-400">
          Measured local performance and labeled-dataset accuracy artifacts (honestly scoped to test environment).
        </p>
      </div>

      <div className="space-y-4">
        {data.runs.map((run) => (
          <div key={run.filename} className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <h2 className="text-base font-semibold text-white">
                  {run.benchmark_name || run.filename}
                </h2>
                <p className="text-xs text-slate-400">
                  Recorded: {run.recorded_at || "N/A"} &bull; Artifact: <span className="font-mono">{run.filename}</span>
                </p>
              </div>
              {run.environment && (
                <span className="rounded-lg bg-slate-800 px-2.5 py-1 font-mono text-[11px] text-slate-300">
                  {run.environment.os} &bull; Python {run.environment.python_version}
                </span>
              )}
            </div>

            {run.accuracy_metrics && (
              <div className="mt-4">
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-indigo-300">
                  Labeled Dataset Accuracy ({run.accuracy_metrics.dataset_size} conversations)
                </h3>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <div className="rounded-lg bg-slate-950 p-3 text-xs">
                    <div className="text-slate-400">Precision</div>
                    <div className="mt-1 font-mono text-lg font-bold text-emerald-400">
                      {(run.accuracy_metrics.precision * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-950 p-3 text-xs">
                    <div className="text-slate-400">Recall</div>
                    <div className="mt-1 font-mono text-lg font-bold text-emerald-400">
                      {(run.accuracy_metrics.recall * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-950 p-3 text-xs">
                    <div className="text-slate-400">F1 Score</div>
                    <div className="mt-1 font-mono text-lg font-bold text-indigo-300">
                      {(run.accuracy_metrics.f1_score * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-950 p-3 text-xs">
                    <div className="text-slate-400">False Positive Rate</div>
                    <div className="mt-1 font-mono text-lg font-bold text-sky-300">
                      {(run.accuracy_metrics.false_positive_rate * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-950 p-3 text-xs">
                    <div className="text-slate-400">False Negative Rate</div>
                    <div className="mt-1 font-mono text-lg font-bold text-sky-300">
                      {(run.accuracy_metrics.false_negative_rate * 100).toFixed(1)}%
                    </div>
                  </div>
                </div>
              </div>
            )}

            {run.scenarios && (
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-2 pr-3">Scenario</th>
                      <th className="py-2 pr-3">Requests</th>
                      <th className="py-2 pr-3">RPS</th>
                      <th className="py-2 pr-3">p50 (ms)</th>
                      <th className="py-2 pr-3">p95 (ms)</th>
                      <th className="py-2 pr-3">p99 (ms)</th>
                      <th className="py-2">Error Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {run.scenarios.map((sc) => (
                      <tr key={sc.name}>
                        <td className="py-2 pr-3 font-medium text-slate-200">{sc.name}</td>
                        <td className="py-2 pr-3 font-mono">{sc.total_requests}</td>
                        <td className="py-2 pr-3 font-mono text-emerald-400">{sc.rps.toFixed(1)}</td>
                        <td className="py-2 pr-3 font-mono">{sc.p50_ms.toFixed(2)}</td>
                        <td className="py-2 pr-3 font-mono">{sc.p95_ms.toFixed(2)}</td>
                        <td className="py-2 pr-3 font-mono text-amber-300">{sc.p99_ms.toFixed(2)}</td>
                        <td className="py-2 font-mono">{(sc.error_rate * 100).toFixed(2)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {run.assumptions_note && (
              <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-950/20 p-3 text-xs text-amber-200">
                <strong>Benchmark Scope &amp; Honesty Note:</strong> {run.assumptions_note}
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
