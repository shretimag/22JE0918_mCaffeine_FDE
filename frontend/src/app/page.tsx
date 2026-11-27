"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, RefreshCw, Server } from "lucide-react";
import { API_BASE_URL, checkBackendHealth, HealthResponse } from "@/lib/api";

export default function SystemBootstrapPage() {
  const [loading, setLoading] = useState(true);
  const [ok, setOk] = useState(false);
  const [httpStatus, setHttpStatus] = useState<number>(0);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | undefined>();

  const runCheck = async () => {
    setLoading(true);
    const result = await checkBackendHealth();
    setOk(result.ok);
    setHttpStatus(result.httpStatus);
    setHealth(result.data);
    setError(result.error);
    setLoading(false);
  };

  useEffect(() => {
    runCheck();
  }, []);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col items-center justify-center px-6">
      <div className="w-full rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-4 flex items-center gap-3">
          <div className="rounded-lg bg-amber-100 p-2.5 text-amber-800">
            <Server className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-semibold text-slate-900">
              PEP Brands — PO Automation Portal
            </h1>
            <p className="text-sm text-slate-500">
              Step 1 Infrastructure & Health Check
            </p>
          </div>
        </div>

        <div className="my-6 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-medium text-slate-600">API Endpoint:</span>
            <code className="rounded bg-slate-200 px-2 py-0.5 text-xs text-slate-800">
              {API_BASE_URL}/health
            </code>
          </div>

          <div className="flex items-center justify-between">
            <span className="font-medium text-slate-600">System Status:</span>
            {loading ? (
              <span className="inline-flex items-center gap-1.5 text-slate-600">
                <RefreshCw className="h-4 w-4 animate-spin" /> Checking (cold start may take ~30s)...
              </span>
            ) : ok ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700">
                <CheckCircle2 className="h-4 w-4" /> Connected (HTTP {httpStatus})
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 font-medium text-red-600">
                <XCircle className="h-4 w-4" /> Unreachable (HTTP {httpStatus || "ERR"})
              </span>
            )}
          </div>

          {health && (
            <pre className="mt-3 overflow-x-auto rounded bg-slate-900 p-3 text-xs text-emerald-300">
              {JSON.stringify(health, null, 2)}
            </pre>
          )}

          {error && (
            <p className="mt-3 rounded bg-red-50 p-2.5 text-xs text-red-700">
              {error}
            </p>
          )}
        </div>

        <button
          onClick={runCheck}
          disabled={loading}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Re-test Live Connectivity
        </button>
      </div>
    </main>
  );
}
