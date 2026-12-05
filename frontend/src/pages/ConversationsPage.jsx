import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Search } from "lucide-react";
import { api } from "../api/client";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  RiskScorePill,
  StatusBadge,
} from "../components/StatusViews";

export default function ConversationsPage() {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [agents, setAgents] = useState([]);
  const [filters, setFilters] = useState({
    search: "",
    agent_id: "",
    status: "",
    severity: "",
    start_date: "",
    end_date: "",
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showQuickIngest, setShowQuickIngest] = useState(false);
  const [quickForm, setQuickForm] = useState({
    call_id: `CALL-UI-${Date.now().toString().slice(-5)}`,
    agent_id: "vg-banking-assist-v1",
    session_id: `SESS-UI-${Date.now().toString().slice(-5)}`,
    speaker: "agent",
    transcript_text: "Hello, I am an AI assistant on a recorded line. How can I assist you?",
  });
  const [ingesting, setIngesting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { ...filters, limit: 100 };
      if (params.start_date) params.start_date = `${params.start_date}T00:00:00Z`;
      if (params.end_date) params.end_date = `${params.end_date}T23:59:59Z`;
      const [convRes, agentRes] = await Promise.all([
        api.getConversations(params),
        api.getAgents(),
      ]);
      setItems(convRes.items);
      setTotal(convRes.total);
      setAgents(agentRes);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    load();
  }, [load]);

  const handleQuickIngest = async (e) => {
    e.preventDefault();
    setIngesting(true);
    try {
      await api.ingestConversation({
        call_id: quickForm.call_id,
        agent_id: quickForm.agent_id,
        session_id: quickForm.session_id,
        timestamp: new Date().toISOString(),
        speaker: quickForm.speaker,
        transcript_text: quickForm.transcript_text,
        auto_evaluate: true,
      });
      setShowQuickIngest(false);
      setQuickForm({
        ...quickForm,
        call_id: `CALL-UI-${Date.now().toString().slice(-5)}`,
        session_id: `SESS-UI-${Date.now().toString().slice(-5)}`,
      });
      load();
    } catch (err) {
      setError(err);
    } finally {
      setIngesting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Conversation Explorer</h1>
          <p className="mt-1 text-sm text-slate-400">
            Search and inspect {total} ingested voice-agent conversations.
          </p>
        </div>
        <button
          onClick={() => setShowQuickIngest(!showQuickIngest)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500"
        >
          <Plus className="h-4 w-4" /> Ingest &amp; Audit Transcript
        </button>
      </div>

      {showQuickIngest && (
        <form
          onSubmit={handleQuickIngest}
          className="space-y-3 rounded-xl border border-indigo-500/40 bg-slate-900 p-4"
        >
          <div className="text-sm font-semibold text-white">Quick Synthetic Transcript Submission</div>
          <div className="grid gap-3 md:grid-cols-4">
            <input
              value={quickForm.call_id}
              onChange={(e) => setQuickForm({ ...quickForm, call_id: e.target.value })}
              placeholder="Call ID"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              required
            />
            <input
              value={quickForm.session_id}
              onChange={(e) => setQuickForm({ ...quickForm, session_id: e.target.value })}
              placeholder="Session ID"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              required
            />
            <input
              value={quickForm.agent_id}
              onChange={(e) => setQuickForm({ ...quickForm, agent_id: e.target.value })}
              placeholder="Agent ID"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              required
            />
            <select
              value={quickForm.speaker}
              onChange={(e) => setQuickForm({ ...quickForm, speaker: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              <option value="agent">agent</option>
              <option value="user">user</option>
            </select>
          </div>
          <textarea
            value={quickForm.transcript_text}
            onChange={(e) => setQuickForm({ ...quickForm, transcript_text: e.target.value })}
            rows={2}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            placeholder="Transcript utterance..."
            required
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowQuickIngest(false)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={ingesting}
              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
            >
              {ingesting ? "Submitting..." : "Submit & Evaluate"}
            </button>
          </div>
        </form>
      )}

      {/* Filters */}
      <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4 sm:grid-cols-2 lg:grid-cols-6">
        <div className="relative lg:col-span-2">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            type="text"
            value={filters.search}
            onChange={(e) => setFilters({ ...filters, search: e.target.value })}
            placeholder="Search call ID, session ID, agent..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-xs text-slate-100"
          />
        </div>
        <select
          value={filters.agent_id}
          onChange={(e) => setFilters({ ...filters, agent_id: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Agents</option>
          {agents.map((a) => (
            <option key={a.agent_id} value={a.agent_id}>
              {a.agent_id}
            </option>
          ))}
        </select>
        <select
          value={filters.status}
          onChange={(e) => setFilters({ ...filters, status: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="">All Statuses</option>
          <option value="passed">Passed</option>
          <option value="flagged">Flagged</option>
          <option value="failed">Failed</option>
          <option value="pending">Pending</option>
        </select>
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
        <input
          type="date"
          value={filters.start_date}
          onChange={(e) => setFilters({ ...filters, start_date: e.target.value })}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        />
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
                <th className="px-4 py-3">Call ID</th>
                <th className="px-4 py-3">Agent</th>
                <th className="px-4 py-3">Language</th>
                <th className="px-4 py-3">Messages</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Risk Score</th>
                <th className="px-4 py-3">Started At</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {items.map((c) => (
                <tr key={c.id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-3 font-mono font-medium text-indigo-300">{c.call_id}</td>
                  <td className="px-4 py-3 text-slate-200">{c.agent_external_id}</td>
                  <td className="px-4 py-3 uppercase text-slate-400">{c.language}</td>
                  <td className="px-4 py-3 font-mono text-slate-300">{c.message_count}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={c.evaluation_status} />
                  </td>
                  <td className="px-4 py-3">
                    <RiskScorePill score={c.latest_risk_score} category={c.latest_risk_category} />
                  </td>
                  <td className="px-4 py-3 text-slate-400">
                    {new Date(c.started_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/conversations/${c.id}`}
                      className="font-medium text-indigo-400 hover:text-indigo-300"
                    >
                      View Detail &rarr;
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
