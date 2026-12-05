import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Play, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import {
  ErrorState,
  LoadingState,
  RiskScorePill,
  SeverityBadge,
  StatusBadge,
} from "../components/StatusViews";

export default function ConversationDetailPage() {
  const { id } = useParams();
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [running, setRunning] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getConversationDetail(id);
      setDetail(data);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const handleReEvaluate = async () => {
    setRunning(true);
    try {
      await api.triggerEvaluation(id);
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <LoadingState message="Loading conversation transcript and evaluations..." />;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (!detail) return null;

  const latestEval = detail.evaluations?.[0];
  const flaggedIndexes = new Set(
    (latestEval?.violations || [])
      .map((v) => v.message_index)
      .filter((idx) => idx !== null && idx !== undefined)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link to="/conversations" className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:text-indigo-300">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Conversations
          </Link>
          <h1 className="mt-1 text-2xl font-bold text-white">Call {detail.call_id}</h1>
          <p className="text-xs text-slate-400">
            Session: <span className="font-mono">{detail.session_id}</span> &bull; Agent:{" "}
            <span className="font-mono text-slate-200">{detail.agent_external_id}</span> &bull; Language:{" "}
            <span className="uppercase">{detail.language}</span>
          </p>
        </div>
        <div className="flex items-center gap-3">
          <StatusBadge status={detail.evaluation_status} />
          <RiskScorePill score={detail.latest_risk_score} category={detail.latest_risk_category} />
          <button
            onClick={handleReEvaluate}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
          >
            <Play className="h-3.5 w-3.5" /> {running ? "Evaluating..." : "Re-run Evaluation"}
          </button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        {/* Transcript Viewer */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-3">
          <h2 className="mb-4 text-sm font-semibold text-white">
            Transcript Viewer ({detail.messages.length} turns)
          </h2>
          {detail.messages.length === 0 ? (
            <p className="text-xs text-rose-300">
              Empty transcript: zero utterances ingested.
            </p>
          ) : (
            <div className="space-y-3">
              {detail.messages.map((msg) => {
                const isAgent = msg.speaker === "agent";
                const isFlagged = flaggedIndexes.has(msg.sequence_index);
                return (
                  <div
                    key={msg.id}
                    className={`rounded-lg border p-3 ${
                      isFlagged
                        ? "border-rose-500/60 bg-rose-950/30"
                        : isAgent
                        ? "border-slate-700 bg-slate-800/60"
                        : "border-slate-800 bg-slate-950/60"
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between text-[11px]">
                      <span
                        className={`font-semibold uppercase ${
                          isAgent ? "text-indigo-300" : "text-emerald-300"
                        }`}
                      >
                        [{msg.sequence_index}] {msg.speaker}
                      </span>
                      <span className="text-slate-500">
                        {new Date(msg.timestamp).toLocaleTimeString()}
                      </span>
                    </div>
                    <p className="text-sm text-slate-100">{msg.text}</p>
                    {isFlagged && (
                      <div className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-rose-300">
                        <ShieldAlert className="h-3.5 w-3.5" /> Cited in safety finding
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Latest Evaluation & Evidence */}
        <div className="space-y-4 lg:col-span-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h2 className="mb-3 text-sm font-semibold text-white">Latest Evaluation Summary</h2>
            {!latestEval ? (
              <p className="text-xs text-slate-400">No evaluations run yet.</p>
            ) : (
              <div className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-slate-400">Status</span>
                  <StatusBadge status={latestEval.status} />
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Policy Version</span>
                  <span className="font-mono text-slate-200">{latestEval.policy_version}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Evaluator</span>
                  <span className="font-mono text-slate-200">{latestEval.evaluator_type}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Latency</span>
                  <span className="font-mono text-sky-300">{latestEval.latency_ms.toFixed(2)} ms</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Invariants Verified</span>
                  <span className={latestEval.invariant_checks_passed ? "text-emerald-400" : "text-rose-400"}>
                    {latestEval.invariant_checks_passed ? "All Passed" : "Violation"}
                  </span>
                </div>
                {latestEval.error_message && (
                  <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-2 text-rose-200">
                    {latestEval.error_message}
                  </div>
                )}
                <p className="pt-2 text-slate-300">{latestEval.summary}</p>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h2 className="mb-3 text-sm font-semibold text-white">
              Findings &amp; Evidence ({latestEval?.violations?.length || 0})
            </h2>
            {!latestEval?.violations?.length ? (
              <p className="text-xs text-slate-400">No policy violations detected.</p>
            ) : (
              <div className="space-y-3">
                {latestEval.violations.map((v) => (
                  <div key={v.id} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-indigo-300">{v.policy_id}</span>
                      <SeverityBadge severity={v.severity} />
                    </div>
                    <div className="mt-1 text-[11px] uppercase tracking-wide text-slate-400">
                      {v.policy_category.replaceAll("_", " ")} &bull; {v.finding_type.replaceAll("_", " ")} &bull; weight +{v.score_contribution}
                    </div>
                    <blockquote className="mt-2 rounded border-l-2 border-rose-500 bg-slate-900 p-2 font-mono text-[11px] text-rose-200">
                      {v.evidence}
                    </blockquote>
                    <p className="mt-2 text-slate-300">{v.explanation}</p>
                    <p className="mt-1 text-emerald-300/90">
                      <strong>Remediation:</strong> {v.recommended_remediation}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Immutable Evaluation History */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <h2 className="mb-3 text-sm font-semibold text-white">
          Immutable Evaluation History ({detail.evaluations.length})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-3">Evaluation ID</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Risk Score</th>
                <th className="py-2 pr-3">Policy Ver</th>
                <th className="py-2 pr-3">Evaluator</th>
                <th className="py-2 pr-3">Latency</th>
                <th className="py-2">Completed</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {detail.evaluations.map((ev) => (
                <tr key={ev.id}>
                  <td className="py-2 pr-3 font-mono text-slate-300">{ev.id.slice(0, 8)}...</td>
                  <td className="py-2 pr-3"><StatusBadge status={ev.status} /></td>
                  <td className="py-2 pr-3"><RiskScorePill score={ev.risk_score} category={ev.risk_category} /></td>
                  <td className="py-2 pr-3 font-mono">{ev.policy_version}</td>
                  <td className="py-2 pr-3">{ev.evaluator_type}</td>
                  <td className="py-2 pr-3 font-mono">{ev.latency_ms.toFixed(2)} ms</td>
                  <td className="py-2 text-slate-400">
                    {ev.completed_at ? new Date(ev.completed_at).toLocaleString() : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
