"use client";

import { useState, useEffect } from "react";
import { ShieldCheck, RefreshCw, AlertTriangle, AlertCircle, CheckCircle } from "lucide-react";

interface Violation {
  rule_id: string;
  severity: string;
  message: string;
  affected: string;
}

interface Warning {
  rule_id: string;
  severity: string;
  message: string;
  affected: string;
}

interface CrossCheckData {
  passed: boolean;
  violations: Violation[];
  warnings: Warning[];
  summary: {
    total_rules: number;
    violations: number;
    warnings: number;
  };
}

export default function AnalysisView() {
  const [data, setData] = useState<CrossCheckData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchCrossCheck = async () => {
    setLoading(true);
    setError(null);
    try {
      const API_URL = (process.env.NEXT_PUBLIC_API_ORIGIN || "").replace(/\/+$/, "");
      const response = await fetch(`${API_URL}/api/cross-check`);
      if (!response.ok) {
        const errData = await response.json();
        throw new Error(errData.detail || "Failed to run cross-check");
      }
      const json = await response.json();
      setData(json.data);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchCrossCheck();
  }, []);

  const severityBadgeClass = (severity: string) => {
    switch (severity?.toLowerCase()) {
      case "critical":
      case "error":
        return "bg-red-900/40 text-red-400 border border-red-500/40";
      case "warning":
      case "warn":
        return "bg-amber-900/40 text-amber-400 border border-amber-500/40";
      default:
        return "bg-gray-800 text-gray-400 border border-gray-600/40";
    }
  };

  const ruleIdBadgeClass = "bg-logihub-panel border border-logihub-border text-logihub-neon/80 font-mono";

  return (
    <div className="flex-1 bg-logihub-panel border border-logihub-border shadow-sm flex flex-col overflow-hidden">
      {/* Header */}
      <div className="px-6 py-5 border-b border-logihub-border bg-[#0a0a0a] flex items-center justify-between">
        <div>
          <h2 className="text-lg font-bold text-white uppercase tracking-widest flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-logihub-neon" />
            Cross-Logic Validation
          </h2>
          <p className="text-xs text-gray-400 font-medium mt-1">Automated rule-based consistency checks across the loaded dataset and scenarios.</p>
        </div>
        <button
          onClick={fetchCrossCheck}
          disabled={loading}
          className="flex items-center gap-2 px-4 py-2 text-xs font-bold uppercase tracking-wider border border-logihub-neon/30 text-logihub-neon bg-logihub-neon/5 rounded-lg hover:bg-logihub-neon/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Re-run Check
        </button>
      </div>

      <div className="p-6 flex flex-col gap-6 overflow-y-auto">
        {/* Loading state */}
        {loading && !data && (
          <div className="flex items-center justify-center h-48">
            <div className="flex flex-col items-center gap-3">
              <RefreshCw className="w-8 h-8 text-logihub-neon animate-spin" />
              <p className="text-sm text-gray-400 font-mono">Running validation rules...</p>
            </div>
          </div>
        )}

        {/* Error state */}
        {error && (
          <div className="p-4 bg-red-900/20 border border-red-500/30 text-red-400 rounded-lg flex items-start gap-3 text-sm font-mono">
            <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
            <p>{error}</p>
          </div>
        )}

        {/* Results */}
        {data && (
          <>
            {/* Summary Bar */}
            <div className="flex items-center gap-4 p-4 bg-black/30 border border-logihub-border rounded-xl">
              <div className={`flex items-center gap-2 px-4 py-2 rounded-lg font-bold text-sm ${data.passed ? "bg-emerald-900/30 border border-emerald-500/30 text-emerald-400" : "bg-red-900/30 border border-red-500/30 text-red-400"}`}>
                {data.passed ? <CheckCircle className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
                {data.passed ? "All Rules Passed" : "Issues Found"}
              </div>

              <div className="flex items-center gap-1 text-sm font-mono">
                <span className="text-logihub-neon font-bold">
                  {data.summary.total_rules - data.summary.violations}
                </span>
                <span className="text-gray-400"> / {data.summary.total_rules} rules passed</span>
              </div>

              {data.summary.violations > 0 && (
                <div className="px-3 py-1 bg-red-900/30 border border-red-500/30 text-red-400 rounded-full text-xs font-bold">
                  {data.summary.violations} violation{data.summary.violations !== 1 ? "s" : ""}
                </div>
              )}
              {data.summary.warnings > 0 && (
                <div className="px-3 py-1 bg-amber-900/30 border border-amber-500/30 text-amber-400 rounded-full text-xs font-bold">
                  {data.summary.warnings} warning{data.summary.warnings !== 1 ? "s" : ""}
                </div>
              )}
            </div>

            {/* Two-column layout */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Violations column */}
              <div className="flex flex-col gap-3">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-red-400">
                  <AlertCircle className="w-4 h-4" />
                  Violations
                  {data.violations.length > 0 && (
                    <span className="ml-1 px-2 py-0.5 bg-red-900/40 border border-red-500/30 rounded-full text-[10px]">
                      {data.violations.length}
                    </span>
                  )}
                </div>
                {data.violations.length === 0 ? (
                  <div className="p-4 border border-dashed border-logihub-border rounded-lg text-center text-gray-500 text-sm font-mono">
                    No violations
                  </div>
                ) : (
                  data.violations.map((v, i) => (
                    <div key={i} className="p-4 bg-red-900/10 border border-red-500/20 rounded-lg flex flex-col gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`px-2 py-0.5 text-[10px] font-mono rounded ${ruleIdBadgeClass}`}>
                          {v.rule_id}
                        </span>
                        <span className={`px-2 py-0.5 text-[10px] font-bold uppercase rounded ${severityBadgeClass(v.severity)}`}>
                          {v.severity}
                        </span>
                      </div>
                      <p className="text-sm text-gray-200">{v.message}</p>
                      {v.affected && (
                        <span className="self-start px-2 py-0.5 bg-black/40 border border-logihub-border text-gray-400 text-[10px] font-mono rounded">
                          {v.affected}
                        </span>
                      )}
                    </div>
                  ))
                )}
              </div>

              {/* Warnings column */}
              <div className="flex flex-col gap-3">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-amber-400">
                  <AlertTriangle className="w-4 h-4" />
                  Warnings
                  {data.warnings.length > 0 && (
                    <span className="ml-1 px-2 py-0.5 bg-amber-900/40 border border-amber-500/30 rounded-full text-[10px]">
                      {data.warnings.length}
                    </span>
                  )}
                </div>
                {data.warnings.length === 0 ? (
                  <div className="p-4 border border-dashed border-logihub-border rounded-lg text-center text-gray-500 text-sm font-mono">
                    No warnings
                  </div>
                ) : (
                  data.warnings.map((w, i) => (
                    <div key={i} className="p-4 bg-amber-900/10 border border-amber-500/20 rounded-lg flex flex-col gap-2">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`px-2 py-0.5 text-[10px] font-mono rounded ${ruleIdBadgeClass}`}>
                          {w.rule_id}
                        </span>
                        <span className={`px-2 py-0.5 text-[10px] font-bold uppercase rounded ${severityBadgeClass(w.severity)}`}>
                          {w.severity}
                        </span>
                      </div>
                      <p className="text-sm text-gray-200">{w.message}</p>
                      {w.affected && (
                        <span className="self-start px-2 py-0.5 bg-black/40 border border-logihub-border text-gray-400 text-[10px] font-mono rounded">
                          {w.affected}
                        </span>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
