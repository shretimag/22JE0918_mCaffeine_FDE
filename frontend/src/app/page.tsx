"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, ApiError, POSummary, User } from "@/lib/api";
import { formatIsoDateToDDMMYYYY, formatPaiseToINR, formatTimestampIST } from "@/lib/format";

const TEST_USERS = [
  { username: "creator1", role: "Creator (Ops Executive)" },
  { username: "creator2", role: "Creator (Ops Executive)" },
  { username: "approver1", role: "Approver (Finance Manager)" },
  { username: "lead1", role: "Creator + Approver (Team Lead)" },
];

const STATUS_STYLES: Record<string, string> = {
  DRAFT: "bg-slate-100 text-slate-700 border-slate-300",
  SUBMITTED: "bg-amber-100 text-amber-900 border-amber-300",
  APPROVED: "bg-emerald-100 text-emerald-900 border-emerald-300",
  REJECTED: "bg-rose-100 text-rose-900 border-rose-300",
};

export default function HomePage() {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [user, setUser] = useState<User | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  // Login form state
  const [username, setUsername] = useState("creator1");
  const [password, setPassword] = useState("Password@123");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  // Dashboard state
  const [pos, setPos] = useState<POSummary[]>([]);
  const [loadingPos, setLoadingPos] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [creatingManual, setCreatingManual] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [filter, setFilter] = useState<"ALL" | "SUBMITTED" | "DRAFT" | "APPROVED" | "REJECTED">("ALL");

  async function loadSessionAndData() {
    try {
      const me = await api.me();
      setUser(me);
      if (me.is_approver && !me.is_creator) {
        setFilter("SUBMITTED");
      }
      setLoadingPos(true);
      const list = await api.listPOs();
      setPos(list);
    } catch {
      setUser(null);
    } finally {
      setAuthChecked(true);
      setLoadingPos(false);
    }
  }

  useEffect(() => {
    loadSessionAndData();
  }, []);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setLoggingIn(true);
    try {
      const me = await api.login(username.trim(), password);
      setUser(me);
      setFilter(me.is_approver && !me.is_creator ? "SUBMITTED" : "ALL");
      setLoadingPos(true);
      const list = await api.listPOs();
      setPos(list);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setLoggingIn(false);
      setLoadingPos(false);
    }
  }

  async function handleLogout() {
    await api.logout().catch(() => {});
    setUser(null);
    setPos([]);
  }

  async function handleFileSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setActionError(null);
    if (file.size > 5 * 1024 * 1024) {
      setActionError("PDF file exceeds the 5 MB limit.");
      e.target.value = "";
      return;
    }
    setUploading(true);
    try {
      const created = await api.uploadPO(file);
      router.push(`/pos/${created.id}`);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to upload PDF.");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleDeleteRow(poId: string) {
    setActionError(null);
    setDeletingId(poId);
    try {
      await api.deletePO(poId);
      setPos((prev) => prev.filter((item) => item.id !== poId));
      setConfirmDeleteId(null);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to delete Purchase Order.");
    } finally {
      setDeletingId(null);
    }
  }

  async function handleCreateManual() {
    setActionError(null);
    setCreatingManual(true);
    try {
      const created = await api.createManualPO();
      router.push(`/pos/${created.id}`);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to create draft PO.");
    } finally {
      setCreatingManual(false);
    }
  }

  if (!authChecked) {
    return (
      <main className="mx-auto flex min-h-screen max-w-5xl items-center justify-center p-6">
        <p className="text-sm font-medium text-slate-600">Loading PEP Brands PO Portal...</p>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
        <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <p className="text-xs font-bold uppercase tracking-wider text-amber-800">
            PEP Brands • mCaffeine &amp; HYPHEN
          </p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">Purchase Order Portal</h1>
          <p className="mt-1 text-sm text-slate-600">
            Sign in to upload, verify, or approve Purchase Orders.
          </p>

          <form onSubmit={handleLogin} className="mt-6 space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700">Username</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
                placeholder="e.g. creator1"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-slate-700">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
              />
            </div>

            {loginError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
                {loginError}
              </div>
            )}

            <button
              type="submit"
              disabled={loggingIn}
              className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {loggingIn ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <div className="mt-6 border-t border-slate-100 pt-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Quick-Fill Test Logins (Password: Password@123)
            </p>
            <div className="mt-2 grid grid-cols-2 gap-2">
              {TEST_USERS.map((tu) => (
                <button
                  key={tu.username}
                  type="button"
                  onClick={() => {
                    setUsername(tu.username);
                    setPassword("Password@123");
                    setLoginError(null);
                  }}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-left hover:border-slate-400"
                >
                  <div className="text-xs font-bold text-slate-900">{tu.username}</div>
                  <div className="text-[11px] text-slate-500">{tu.role}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </main>
    );
  }

  const roleLabel =
    user.is_creator && user.is_approver
      ? "Creator + Approver"
      : user.is_approver
      ? "Approver"
      : "Creator";

  const filteredPOs = pos.filter((item) => {
    if (filter === "ALL") return true;
    return item.status === filter;
  });

  const pendingCount = pos.filter((p) => p.status === "SUBMITTED").length;

  return (
    <div className="min-h-screen">
      {/* Top Navbar */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-amber-800">
              PEP Brands Internal Ops
            </span>
            <h1 className="text-lg font-bold text-slate-900">Purchase Order Automation</h1>
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="text-sm font-semibold text-slate-900">{user.username}</div>
              <div className="text-xs text-slate-500">{roleLabel}</div>
            </div>
            <button
              onClick={handleLogout}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              Sign Out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-8">
        {/* Creator Action Bar */}
        {user.is_creator && (
          <section className="mb-8 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">Raise a New Purchase Order</h2>
                <p className="mt-0.5 text-sm text-slate-600">
                  Upload a vendor PO PDF (max 5 MB) to auto-extract fields and validate totals, or create a manual draft.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={handleFileSelected}
                  className="hidden"
                />
                <button
                  type="button"
                  disabled={uploading}
                  onClick={() => fileInputRef.current?.click()}
                  className="rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {uploading ? "Reading PDF..." : "Upload PO PDF"}
                </button>
                <button
                  type="button"
                  disabled={creatingManual}
                  onClick={handleCreateManual}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  {creatingManual ? "Creating..." : "+ Manual Entry"}
                </button>
              </div>
            </div>

            {actionError && (
              <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">
                {actionError}
              </div>
            )}
          </section>
        )}

        {/* Filter Tabs */}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {(
              [
                { key: "ALL", label: `All Visible (${pos.length})` },
                { key: "SUBMITTED", label: `Awaiting Approval (${pendingCount})` },
                { key: "DRAFT", label: "Drafts" },
                { key: "APPROVED", label: "Approved" },
                { key: "REJECTED", label: "Rejected" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                onClick={() => setFilter(tab.key)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                  filter === tab.key
                    ? "bg-slate-900 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <button
            onClick={loadSessionAndData}
            className="text-xs font-semibold text-slate-600 hover:text-slate-900"
          >
            Refresh List
          </button>
        </div>

        {/* PO Table */}
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          {loadingPos ? (
            <div className="p-8 text-center text-sm text-slate-500">Loading Purchase Orders...</div>
          ) : filteredPOs.length === 0 ? (
            <div className="p-10 text-center">
              <p className="text-sm font-medium text-slate-700">No Purchase Orders in this view.</p>
              <p className="mt-1 text-xs text-slate-500">
                {user.is_creator
                  ? "Upload a PO PDF or click + Manual Entry above to get started."
                  : "Submitted POs from creators will appear here automatically."}
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                    <th className="px-4 py-3">PO Number</th>
                    <th className="px-4 py-3">PO Date</th>
                    <th className="px-4 py-3">Vendor</th>
                    <th className="px-4 py-3 text-right">PO Total</th>
                    <th className="px-4 py-3">Source</th>
                    <th className="px-4 py-3">Created By</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredPOs.map((po) => {
                    const needsDecision =
                      user.is_approver &&
                      po.status === "SUBMITTED" &&
                      po.created_by !== user.id;
                    const canDeleteRow = po.created_by === user.id && po.status === "DRAFT";

                    return (
                      <tr key={po.id} className="hover:bg-slate-50">
                        <td className="px-4 py-3 font-semibold text-slate-900">
                          {po.po_number || (
                            <span className="italic text-slate-400">Unassigned Draft</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-slate-700">
                          {formatIsoDateToDDMMYYYY(po.po_date)}
                        </td>
                        <td className="px-4 py-3 text-slate-700">{po.vendor_name || "—"}</td>
                        <td className="px-4 py-3 text-right font-mono font-medium text-slate-900">
                          {formatPaiseToINR(po.document_total_paise)}
                        </td>
                        <td className="px-4 py-3">
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                            {po.extraction_method}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-slate-600">
                          {po.creator_username}
                          <div className="text-[11px] text-slate-400">
                            {formatTimestampIST(po.updated_at)}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                              STATUS_STYLES[po.status] || "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {po.status}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center justify-end gap-2">
                            <Link
                              href={`/pos/${po.id}`}
                              className={`inline-block rounded-lg px-3 py-1.5 text-xs font-semibold ${
                                needsDecision
                                  ? "bg-amber-600 text-white hover:bg-amber-700"
                                  : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
                              }`}
                            >
                              {needsDecision ? "Review & Decide" : "Open"}
                            </Link>
                            {canDeleteRow && confirmDeleteId !== po.id && (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(po.id)}
                                className="rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                              >
                                Delete
                              </button>
                            )}
                            {canDeleteRow && confirmDeleteId === po.id && (
                              <span className="inline-flex items-center gap-1">
                                <button
                                  type="button"
                                  disabled={deletingId === po.id}
                                  onClick={() => handleDeleteRow(po.id)}
                                  className="rounded bg-rose-700 px-2 py-1 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                                >
                                  {deletingId === po.id ? "..." : "Confirm"}
                                </button>
                                <button
                                  type="button"
                                  disabled={deletingId === po.id}
                                  onClick={() => setConfirmDeleteId(null)}
                                  className="rounded border border-slate-200 px-2 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                                >
                                  Cancel
                                </button>
                              </span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
