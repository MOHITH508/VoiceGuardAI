const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = body.detail || JSON.stringify(body);
    } catch {
      const text = await response.text();
      if (text) message = text;
    }
    throw new Error(message);
  }
  return response.json();
}

function toQuery(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      qs.set(k, String(v));
    }
  });
  const str = qs.toString();
  return str ? `?${str}` : "";
}

export const api = {
  getHealth: () => request("/health"),
  getOverview: (params) => request(`/api/v1/analytics/overview${toQuery(params)}`),
  getTrends: (params) => request(`/api/v1/analytics/trends${toQuery(params)}`),
  getConversations: (params) => request(`/api/v1/conversations${toQuery(params)}`),
  getConversationDetail: (id) => request(`/api/v1/conversations/${id}`),
  triggerEvaluation: (convId, body = {}) =>
    request(`/api/v1/evaluations/${convId}`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  ingestConversation: (payload) =>
    request("/api/v1/conversations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getEvaluations: (params) => request(`/api/v1/evaluations${toQuery(params)}`),
  getViolations: (params) => request(`/api/v1/violations${toQuery(params)}`),
  getAgents: () => request("/api/v1/agents"),
  getPolicies: (params) => request(`/api/v1/policies${toQuery(params)}`),
  getInvariantsStatus: () => request("/api/v1/invariants/status"),
  getAuditLogs: (limit = 50) => request(`/api/v1/audit-logs?limit=${limit}`),
  getBenchmarksLatest: () => request("/api/v1/benchmarks/latest"),
  getMetricsText: async () => {
    const res = await fetch(`${API_BASE}/metrics`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.text();
  },
  getExportUrl: (format = "json", params = {}) =>
    `${API_BASE}/api/v1/reports/export${toQuery({ format, ...params })}`,
};
