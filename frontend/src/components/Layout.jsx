import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bot,
  FileWarning,
  Gauge,
  History,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  ShieldCheck,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/conversations", label: "Conversations", icon: MessageSquareText },
  { to: "/violations", label: "Policy Violations", icon: FileWarning },
  { to: "/agents", label: "Agent Performance", icon: Bot },
  { to: "/evaluations", label: "Evaluation History", icon: History },
  { to: "/benchmarks", label: "Benchmark Results", icon: Gauge },
  { to: "/health", label: "System Health", icon: Activity },
];

export default function Layout({ children }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 lg:flex">
      {/* Mobile Header */}
      <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900 px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-6 w-6 text-indigo-400" />
          <span className="font-bold tracking-tight">VoiceGuard AI</span>
        </div>
        <button
          onClick={() => setMobileOpen(!mobileOpen)}
          className="rounded-lg border border-slate-700 p-1.5 text-slate-300"
          aria-label="Toggle Menu"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Sidebar */}
      <aside
        className={`${
          mobileOpen ? "block" : "hidden"
        } w-full shrink-0 border-b border-slate-800 bg-slate-900/95 p-4 lg:block lg:w-64 lg:border-b-0 lg:border-r`}
      >
        <div className="mb-6 hidden items-center gap-2.5 px-2 lg:flex">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">VoiceGuard AI</div>
            <div className="text-[11px] text-slate-400">Safety & Invariant Auditor</div>
          </div>
        </div>

        <nav className="space-y-1">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                    : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-100"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="mt-8 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-400">
          <div className="flex items-center gap-1.5 font-semibold text-slate-300">
            <BarChart3 className="h-3.5 w-3.5 text-indigo-400" />
            Live API Telemetry
          </div>
          <p className="mt-1 leading-relaxed">
            All metrics, findings, and invariant statuses are fetched directly from the FastAPI backend.
          </p>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-x-hidden p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
