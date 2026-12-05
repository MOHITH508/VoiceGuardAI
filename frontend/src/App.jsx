import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import AgentsPage from "./pages/AgentsPage";
import BenchmarksPage from "./pages/BenchmarksPage";
import ConversationDetailPage from "./pages/ConversationDetailPage";
import ConversationsPage from "./pages/ConversationsPage";
import EvaluationsPage from "./pages/EvaluationsPage";
import OverviewPage from "./pages/OverviewPage";
import SystemHealthPage from "./pages/SystemHealthPage";
import ViolationsPage from "./pages/ViolationsPage";

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/conversations" element={<ConversationsPage />} />
          <Route path="/conversations/:id" element={<ConversationDetailPage />} />
          <Route path="/violations" element={<ViolationsPage />} />
          <Route path="/agents" element={<AgentsPage />} />
          <Route path="/evaluations" element={<EvaluationsPage />} />
          <Route path="/benchmarks" element={<BenchmarksPage />} />
          <Route path="/health" element={<SystemHealthPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
