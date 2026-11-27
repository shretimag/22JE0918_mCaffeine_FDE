"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, ApiError, PODetail, User, ValidationIssue } from "@/lib/api";
import {
  formatIsoDateToDDMMYYYY,
  formatPaiseToINR,
  formatTimestampIST,
  paiseToInputString,
  parseINRInputToPaise,
} from "@/lib/format";

interface EditableRow {
  sku: string;
  description: string;
  quantity: string;
  unitPrice: string;
  lineTotal: string;
}

const STATUS_STYLES: Record<string, string> = {
  DRAFT: "bg-slate-100 text-slate-800 border-slate-300",
  SUBMITTED: "bg-amber-100 text-amber-900 border-amber-300",
  APPROVED: "bg-emerald-100 text-emerald-900 border-emerald-300",
  REJECTED: "bg-rose-100 text-rose-900 border-rose-300",
};

export default function PODetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const poId = params.id;

  const [user, setUser] = useState<User | null>(null);
  const [po, setPo] = useState<PODetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Editable form state
  const [poNumber, setPoNumber] = useState("");
  const [poDate, setPoDate] = useState("");
  const [vendorName, setVendorName] = useState("");
  const [docTotalInput, setDocTotalInput] = useState("");
  const [rows, setRows] = useState<EditableRow[]>([]);

  // UI feedback & workflow actions
  const [bannerMessage, setBannerMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [extraIssues, setExtraIssues] = useState<ValidationIssue[]>([]);
  const [saving, setSaving] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [rejectRemark, setRejectRemark] = useState("");
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const syncFormFromPO = useCallback((data: PODetail) => {
    setPoNumber(data.po_number || "");
    setPoDate(data.po_date || "");
    setVendorName(data.vendor_name || "");
    setDocTotalInput(paiseToInputString(data.document_total_paise));
    setRows(
      data.line_items.map((item) => ({
        sku: item.sku || "",
        description: item.description || "",
        quantity: String(item.quantity),
        unitPrice: paiseToInputString(item.unit_price_paise),
        lineTotal: paiseToInputString(item.line_total_paise),
      }))
    );
  }, []);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [me, detail] = await Promise.all([api.me(), api.getPO(poId)]);
      setUser(me);
      setPo(detail);
      syncFormFromPO(detail);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/");
        return;
      }
      setLoadError(err instanceof Error ? err.message : "Unable to load Purchase Order.");
    } finally {
      setLoading(false);
    }
  }, [poId, router, syncFormFromPO]);

  useEffect(() => {
    if (poId) {
      fetchAll();
    }
  }, [poId, fetchAll]);

  function buildUpdatePayload() {
    const parsedItems = rows.map((r) => {
      const qtyNum = Number(r.quantity.replace(/,/g, "").trim());
      const unitPaise = parseINRInputToPaise(r.unitPrice) ?? 0;
      const linePaise = parseINRInputToPaise(r.lineTotal) ?? 0;
      return {
        sku: r.sku.trim() || null,
        description: r.description.trim() || null,
        quantity: Number.isFinite(qtyNum) ? qtyNum : 0,
        unit_price_paise: unitPaise,
        line_total_paise: linePaise,
      };
    });

    return {
      po_number: poNumber.trim(),
      po_date: poDate.trim() ? poDate.trim() : null,
      vendor_name: vendorName.trim() || null,
      document_total_paise: parseINRInputToPaise(docTotalInput),
      line_items: parsedItems,
    };
  }

  async function handleSaveDraft(): Promise<PODetail | null> {
    if (!po) return null;
    setBannerMessage(null);
    setExtraIssues([]);
    setSaving(true);
    try {
      const updated = await api.updatePO(po.id, buildUpdatePayload());
      setPo(updated);
      syncFormFromPO(updated);
      setBannerMessage({ type: "success", text: "Draft saved." });
      return updated;
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409 && err.message.toLowerCase().includes("already exists")) {
          setExtraIssues([
            { field: "po_number", code: "DUPLICATE_PO", message: err.message },
          ]);
        }
        setBannerMessage({ type: "error", text: err.message });
      } else {
        setBannerMessage({ type: "error", text: "Failed to save draft." });
      }
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveAndSubmit() {
    if (!po) return;
    setBannerMessage(null);
    setExtraIssues([]);
    setSubmitting(true);
    try {
      const saved = await api.updatePO(po.id, buildUpdatePayload());
      setPo(saved);
      syncFormFromPO(saved);

      const submitted = await api.submitPO(po.id);
      setPo(submitted);
      syncFormFromPO(submitted);
      setBannerMessage({
        type: "success",
        text: "Purchase Order validated and submitted for Finance approval.",
      });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409 && err.message.toLowerCase().includes("already exists")) {
          setExtraIssues([
            { field: "po_number", code: "DUPLICATE_PO", message: err.message },
          ]);
        }
        if (err.issues.length > 0) {
          setExtraIssues(err.issues);
        }
        setBannerMessage({ type: "error", text: err.message });
      } else {
        setBannerMessage({ type: "error", text: "Submission failed." });
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApprove() {
    if (!po) return;
    setBannerMessage(null);
    setDeciding(true);
    try {
      const approved = await api.approvePO(po.id);
      setPo(approved);
      setBannerMessage({ type: "success", text: "Purchase Order Approved." });
    } catch (err) {
      setBannerMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to approve PO.",
      });
    } finally {
      setDeciding(false);
    }
  }

  async function handleReject() {
    if (!po) return;
    if (!rejectRemark.trim()) {
      setBannerMessage({ type: "error", text: "Please enter a clear rejection reason." });
      return;
    }
    setBannerMessage(null);
    setDeciding(true);
    try {
      const rejected = await api.rejectPO(po.id, rejectRemark.trim());
      setPo(rejected);
      setShowRejectBox(false);
      setRejectRemark("");
      setBannerMessage({ type: "success", text: "Purchase Order Rejected and returned to Creator." });
    } catch (err) {
      setBannerMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to reject PO.",
      });
    } finally {
      setDeciding(false);
    }
  }

  async function handleDeletePO() {
    if (!po) return;
    setBannerMessage(null);
    setDeleting(true);
    try {
      await api.deletePO(po.id);
      router.push("/");
    } catch (err) {
      setBannerMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to delete Purchase Order.",
      });
      setConfirmDelete(false);
    } finally {
      setDeleting(false);
    }
  }

  async function handleOpenPdf() {
    if (!po) return;
    try {
      const { url } = await api.getSignedPdfUrl(po.id);
      window.open(url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setBannerMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Could not generate signed PDF link.",
      });
    }
  }

  function updateRow(index: number, field: keyof EditableRow, value: string) {
    setRows((prev) =>
      prev.map((row, i) => {
        if (i !== index) return row;
        const next = { ...row, [field]: value };
        if (field === "quantity" || field === "unitPrice") {
          const q = Number(next.quantity.replace(/,/g, "").trim());
          const pPaise = parseINRInputToPaise(next.unitPrice);
          if (Number.isFinite(q) && q > 0 && pPaise !== null && pPaise > 0) {
            next.lineTotal = (Math.round(q * pPaise) / 100).toFixed(2);
          }
        }
        return next;
      })
    );
  }

  function addRow() {
    setRows((prev) => [
      ...prev,
      { sku: "", description: "", quantity: "1", unitPrice: "0.00", lineTotal: "0.00" },
    ]);
  }

  function removeRow(index: number) {
    setRows((prev) => prev.filter((_, i) => i !== index));
  }

  if (loading) {
    return (
      <main className="mx-auto flex min-h-screen max-w-5xl items-center justify-center p-6">
        <p className="text-sm font-medium text-slate-600">Loading Purchase Order...</p>
      </main>
    );
  }

  if (loadError || !po || !user) {
    return (
      <main className="mx-auto max-w-2xl px-6 py-16">
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-rose-900">
          <h1 className="text-lg font-bold">Unable to Open Purchase Order</h1>
          <p className="mt-1 text-sm">{loadError || "Purchase order not found."}</p>
          <Link
            href="/"
            className="mt-4 inline-block rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white"
          >
            Back to Dashboard
          </Link>
        </div>
      </main>
    );
  }

  const isOwner = user.id === po.created_by;
  const isEditable = isOwner && (po.status === "DRAFT" || po.status === "REJECTED");
  const canDelete = isOwner && po.status === "DRAFT";
  const canDecide = user.is_approver && po.status === "SUBMITTED" && !isOwner;
  const isSelfSubmitted = user.is_approver && po.status === "SUBMITTED" && isOwner;

  // Live preview sum of current editable rows
  const liveCalculatedPaise = isEditable
    ? rows.reduce((acc, r) => acc + (parseINRInputToPaise(r.lineTotal) ?? 0), 0)
    : po.calculated_total_paise;

  const liveDocTotalPaise = isEditable
    ? parseINRInputToPaise(docTotalInput)
    : po.document_total_paise;

  // Compute live validation issues so Validate & Submit disables immediately on any error
  // and re-enables as soon as the user fixes the highlighted fields.
  const liveIssues: ValidationIssue[] = [];
  if (isEditable) {
    const cleanPoNum = poNumber.trim();
    if (!cleanPoNum) {
      liveIssues.push({
        field: "po_number",
        code: "REQUIRED_FIELD",
        message: "PO Number is required.",
      });
    } else if (/\(DUP-[A-Z0-9]+\)$/i.test(cleanPoNum)) {
      liveIssues.push({
        field: "po_number",
        code: "DUPLICATE_PO",
        message: "Extracted PO number already exists in the system. Enter a unique PO Number.",
      });
    }

    if (!poDate.trim()) {
      liveIssues.push({
        field: "po_date",
        code: "REQUIRED_FIELD",
        message: "PO Date is required.",
      });
    }

    if (!vendorName.trim()) {
      liveIssues.push({
        field: "vendor_name",
        code: "REQUIRED_FIELD",
        message: "Vendor Name is required.",
      });
    }

    if (liveDocTotalPaise === null || liveDocTotalPaise <= 0) {
      liveIssues.push({
        field: "document_total_paise",
        code: "REQUIRED_FIELD",
        message: "Printed PO Total must be greater than ₹0.00.",
      });
    }

    if (rows.length === 0) {
      liveIssues.push({
        field: "line_items",
        code: "NO_LINE_ITEMS",
        message: "Line items not checked — add at least one line item.",
      });
    } else {
      rows.forEach((r, idx) => {
        const q = Number(r.quantity.replace(/,/g, "").trim());
        const unitPaise = parseINRInputToPaise(r.unitPrice);
        const linePaise = parseINRInputToPaise(r.lineTotal);

        if (!Number.isFinite(q) || q <= 0) {
          liveIssues.push({
            field: `line_items.${idx}.quantity`,
            code: "INVALID_QUANTITY",
            message: `Row ${idx + 1}: Quantity must be greater than 0.`,
          });
        }
        if (unitPaise === null || unitPaise <= 0) {
          liveIssues.push({
            field: `line_items.${idx}.unit_price_paise`,
            code: "INVALID_UNIT_PRICE",
            message: `Row ${idx + 1}: Unit price must be greater than ₹0.00.`,
          });
        }
        if (linePaise === null || linePaise <= 0) {
          liveIssues.push({
            field: `line_items.${idx}.line_total_paise`,
            code: "INVALID_LINE_TOTAL",
            message: `Row ${idx + 1}: Line total must be greater than ₹0.00.`,
          });
        } else if (Number.isFinite(q) && q > 0 && unitPaise !== null && unitPaise > 0) {
          const expectedPaise = Math.round(q * unitPaise);
          if (Math.abs(expectedPaise - linePaise) > 100) {
            liveIssues.push({
              field: `line_items.${idx}.line_total_paise`,
              code: "LINE_MATH_MISMATCH",
              message: `Row ${idx + 1}: Qty × Unit Price (${formatPaiseToINR(expectedPaise)}) does not match Line Total (${formatPaiseToINR(linePaise)}).`,
            });
          }
        }
      });

      if (
        liveDocTotalPaise !== null &&
        liveDocTotalPaise > 0 &&
        Math.abs(liveCalculatedPaise - liveDocTotalPaise) > 100
      ) {
        liveIssues.push({
          field: "document_total_paise",
          code: "PO_MATH_MISMATCH",
          message: `Calculated line items sum (${formatPaiseToINR(liveCalculatedPaise)}) does not match printed PO total (${formatPaiseToINR(liveDocTotalPaise)}).`,
        });
      }
    }
  } else {
    liveIssues.push(...po.validation.errors);
  }

  const allIssues: ValidationIssue[] = [...liveIssues];
  for (const extra of extraIssues) {
    if (extra.code === "DUPLICATE_PO" && poNumber.trim() !== po.po_number) {
      continue;
    }
    if (!allIssues.some((e) => e.field === extra.field && e.code === extra.code)) {
      allIssues.push(extra);
    }
  }

  const hasValidationErrors = allIssues.length > 0;

  const hasFieldError = (fieldPrefix: string) =>
    allIssues.some((issue) => issue.field === fieldPrefix || issue.field.startsWith(`${fieldPrefix}.`));

  const latestRejection = [...po.audit_logs]
    .reverse()
    .find((log) => log.action === "REJECTED" && log.remark);

  return (
    <div className="min-h-screen pb-16">
      {/* Top Bar */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              ← Dashboard
            </Link>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold text-slate-900">
                  {po.po_number || "New Purchase Order Draft"}
                </h1>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                    STATUS_STYLES[po.status] || "bg-slate-100 text-slate-800"
                  }`}
                >
                  {po.status}
                </span>
              </div>
              <p className="text-xs text-slate-500">
                Created by <span className="font-semibold text-slate-700">{po.creator_username}</span> • Extraction:{" "}
                <span className="font-mono font-semibold text-slate-700">{po.extraction_method}</span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {po.has_pdf && (
              <button
                type="button"
                onClick={handleOpenPdf}
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
              >
                View Original PDF ↗
              </button>
            )}
            {canDelete && !confirmDelete && (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="rounded-lg border border-rose-300 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50"
              >
                Delete Request
              </button>
            )}
            {canDelete && confirmDelete && (
              <div className="flex items-center gap-2 rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5">
                <span className="text-xs font-semibold text-rose-900">Delete draft?</span>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={handleDeletePO}
                  className="rounded bg-rose-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                >
                  {deleting ? "Deleting..." : "Confirm"}
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={() => setConfirmDelete(false)}
                  className="rounded px-2 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200/70"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 pt-6">
        {/* Status / Action Feedback Banner */}
        {bannerMessage && (
          <div
            className={`rounded-xl border px-4 py-3 text-sm font-medium ${
              bannerMessage.type === "success"
                ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                : "border-rose-200 bg-rose-50 text-rose-900"
            }`}
          >
            {bannerMessage.text}
          </div>
        )}

        {/* Unreadable / Scanned / Duplicate Upload Warning */}
        {po.extraction_warning && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
            <div className="font-bold">PDF Extraction Notice</div>
            <p className="mt-1">{po.extraction_warning}</p>
          </div>
        )}

        {/* Rejection Reason Banner if REJECTED */}
        {po.status === "REJECTED" && latestRejection && (
          <div className="rounded-xl border border-rose-300 bg-rose-50 p-4 text-sm text-rose-950">
            <div className="font-bold">
              Rejected by {latestRejection.actor_username} on{" "}
              {formatTimestampIST(latestRejection.created_at)}
            </div>
            <p className="mt-1">Reason: “{latestRejection.remark}”</p>
            {isOwner && (
              <p className="mt-1 text-xs text-rose-800">
                Fix the highlighted fields below and click <strong>Validate &amp; Submit</strong> to resubmit.
              </p>
            )}
          </div>
        )}

        {/* Self-Approval Guard Notice for lead1 */}
        {isSelfSubmitted && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
            <span className="font-bold">Self-Approval Blocked:</span> You created this Purchase Order. Another Approver must approve or reject it.
          </div>
        )}

        {/* Approver Decision Bar */}
        {canDecide && (
          <section className="rounded-2xl border-2 border-amber-400 bg-amber-50/70 p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">Finance Approval Decision</h2>
                <p className="text-xs text-slate-600">
                  Verify line items, totals, and the original PDF before approving or rejecting.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={deciding}
                  onClick={handleApprove}
                  className="rounded-lg bg-emerald-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                >
                  {deciding ? "Processing..." : "Approve PO"}
                </button>
                <button
                  type="button"
                  disabled={deciding}
                  onClick={() => setShowRejectBox((v) => !v)}
                  className="rounded-lg border border-rose-300 bg-white px-4 py-2.5 text-sm font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                >
                  Reject with Reason
                </button>
              </div>
            </div>

            {showRejectBox && (
              <div className="mt-4 border-t border-amber-200 pt-4">
                <label className="block text-xs font-bold uppercase tracking-wide text-slate-700">
                  Rejection Reason (Required)
                </label>
                <textarea
                  rows={2}
                  value={rejectRemark}
                  onChange={(e) => setRejectRemark(e.target.value)}
                  placeholder="e.g., Unit price for MC-001 exceeds approved vendor rate card."
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white p-2.5 text-sm focus:border-slate-900 focus:outline-none"
                />
                <div className="mt-2 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowRejectBox(false)}
                    className="rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-200/60"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={deciding}
                    onClick={handleReject}
                    className="rounded-lg bg-rose-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                  >
                    Confirm Rejection
                  </button>
                </div>
              </div>
            )}
          </section>
        )}

        {/* Server Validation Summary */}
        {allIssues.length > 0 && (
          <section className="rounded-2xl border border-rose-300 bg-rose-50 p-5">
            <h2 className="text-sm font-bold text-rose-900">
              Validation Checks Flagged ({allIssues.length}) — Fix Before Submitting
            </h2>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-rose-800">
              {allIssues.map((issue, i) => (
                <li key={`${issue.code}-${issue.field}-${i}`}>{issue.message}</li>
              ))}
            </ul>
          </section>
        )}

        {/* Header Fields Card */}
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-bold text-slate-900">Purchase Order Header</h2>
            <span className="text-xs text-slate-500">
              {isEditable ? "Editable Mode" : "Read-Only (Locked)"}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {/* PO Number */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                PO Number *
              </label>
              {isEditable ? (
                <input
                  type="text"
                  value={poNumber}
                  onChange={(e) => setPoNumber(e.target.value)}
                  placeholder="PO-2026-001"
                  className={`mt-1.5 w-full rounded-lg border px-3 py-2 text-sm font-semibold focus:outline-none ${
                    hasFieldError("po_number")
                      ? "border-rose-500 bg-rose-50 text-rose-950"
                      : "border-slate-300 bg-white text-slate-900 focus:border-slate-900"
                  }`}
                />
              ) : (
                <div className="mt-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-900">
                  {po.po_number || "—"}
                </div>
              )}
            </div>

            {/* PO Date */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                PO Date * {poDate ? `(${formatIsoDateToDDMMYYYY(poDate)})` : ""}
              </label>
              {isEditable ? (
                <input
                  type="date"
                  value={poDate}
                  onChange={(e) => setPoDate(e.target.value)}
                  className={`mt-1.5 w-full rounded-lg border px-3 py-2 text-sm focus:outline-none ${
                    hasFieldError("po_date")
                      ? "border-rose-500 bg-rose-50 text-rose-950"
                      : "border-slate-300 bg-white text-slate-900 focus:border-slate-900"
                  }`}
                />
              ) : (
                <div className="mt-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-900">
                  {formatIsoDateToDDMMYYYY(po.po_date)}
                </div>
              )}
            </div>

            {/* Vendor Name */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Vendor Name *
              </label>
              {isEditable ? (
                <input
                  type="text"
                  value={vendorName}
                  onChange={(e) => setVendorName(e.target.value)}
                  placeholder="ABC Industries"
                  className={`mt-1.5 w-full rounded-lg border px-3 py-2 text-sm focus:outline-none ${
                    hasFieldError("vendor_name")
                      ? "border-rose-500 bg-rose-50 text-rose-950"
                      : "border-slate-300 bg-white text-slate-900 focus:border-slate-900"
                  }`}
                />
              ) : (
                <div className="mt-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-900">
                  {po.vendor_name || "—"}
                </div>
              )}
            </div>

            {/* Document PO Total */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Printed PO Total (₹) *
              </label>
              {isEditable ? (
                <input
                  type="text"
                  value={docTotalInput}
                  onChange={(e) => setDocTotalInput(e.target.value)}
                  placeholder="124500.00"
                  className={`mt-1.5 w-full rounded-lg border px-3 py-2 font-mono text-sm font-semibold focus:outline-none ${
                    hasFieldError("document_total_paise")
                      ? "border-rose-500 bg-rose-50 text-rose-950"
                      : "border-slate-300 bg-white text-slate-900 focus:border-slate-900"
                  }`}
                />
              ) : (
                <div className="mt-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-sm font-semibold text-slate-900">
                  {formatPaiseToINR(po.document_total_paise)}
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Line Items Table */}
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <h2 className="text-base font-bold text-slate-900">Line Items</h2>
              {rows.length === 0 ? (
                <span className="rounded-full border border-amber-300 bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                  Line items not checked
                </span>
              ) : (
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                  {rows.length} {rows.length === 1 ? "item" : "items"}
                </span>
              )}
            </div>

            {isEditable && (
              <button
                type="button"
                onClick={addRow}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
              >
                + Add Line Item
              </button>
            )}
          </div>

          {rows.length === 0 ? (
            <div className="rounded-xl border border-dashed border-amber-300 bg-amber-50/50 p-6 text-center text-sm text-amber-900">
              Line items not checked — add at least one line item so quantities and totals can be verified.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                    <th className="px-3 py-2.5">#</th>
                    <th className="px-3 py-2.5">SKU</th>
                    <th className="px-3 py-2.5">Description</th>
                    <th className="px-3 py-2.5 text-right">Qty</th>
                    <th className="px-3 py-2.5 text-right">Unit Price (₹)</th>
                    <th className="px-3 py-2.5 text-right">Line Total (₹)</th>
                    {isEditable && <th className="px-3 py-2.5 text-right">Remove</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {rows.map((row, idx) => {
                    const rowHasError = hasFieldError(`line_items.${idx}`);
                    return (
                      <tr
                        key={idx}
                        className={rowHasError ? "bg-rose-50/80" : "hover:bg-slate-50"}
                      >
                        <td className="px-3 py-2 text-xs font-semibold text-slate-500">
                          {idx + 1}
                        </td>
                        <td className="px-3 py-2">
                          {isEditable ? (
                            <input
                              type="text"
                              value={row.sku}
                              onChange={(e) => updateRow(idx, "sku", e.target.value)}
                              placeholder="MC-001"
                              className="w-28 rounded border border-slate-300 px-2 py-1 text-xs font-medium"
                            />
                          ) : (
                            <span className="font-mono text-xs font-semibold text-slate-800">
                              {row.sku || "—"}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          {isEditable ? (
                            <input
                              type="text"
                              value={row.description}
                              onChange={(e) => updateRow(idx, "description", e.target.value)}
                              placeholder="Product description"
                              className="w-full min-w-[200px] rounded border border-slate-300 px-2 py-1 text-xs"
                            />
                          ) : (
                            <span className="text-slate-800">{row.description || "—"}</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {isEditable ? (
                            <input
                              type="text"
                              value={row.quantity}
                              onChange={(e) => updateRow(idx, "quantity", e.target.value)}
                              className={`w-24 rounded border px-2 py-1 text-right font-mono text-xs ${
                                hasFieldError(`line_items.${idx}.quantity`)
                                  ? "border-rose-500 bg-rose-100"
                                  : "border-slate-300"
                              }`}
                            />
                          ) : (
                            <span className="font-mono text-slate-800">{row.quantity}</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {isEditable ? (
                            <input
                              type="text"
                              value={row.unitPrice}
                              onChange={(e) => updateRow(idx, "unitPrice", e.target.value)}
                              className={`w-28 rounded border px-2 py-1 text-right font-mono text-xs ${
                                hasFieldError(`line_items.${idx}.unit_price_paise`)
                                  ? "border-rose-500 bg-rose-100"
                                  : "border-slate-300"
                              }`}
                            />
                          ) : (
                            <span className="font-mono text-slate-800">
                              {formatPaiseToINR(parseINRInputToPaise(row.unitPrice))}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {isEditable ? (
                            <input
                              type="text"
                              value={row.lineTotal}
                              onChange={(e) => updateRow(idx, "lineTotal", e.target.value)}
                              className={`w-32 rounded border px-2 py-1 text-right font-mono text-xs font-semibold ${
                                hasFieldError(`line_items.${idx}.line_total_paise`)
                                  ? "border-rose-500 bg-rose-100"
                                  : "border-slate-300"
                              }`}
                            />
                          ) : (
                            <span className="font-mono font-semibold text-slate-900">
                              {formatPaiseToINR(parseINRInputToPaise(row.lineTotal))}
                            </span>
                          )}
                        </td>
                        {isEditable && (
                          <td className="px-3 py-2 text-right">
                            <button
                              type="button"
                              onClick={() => removeRow(idx)}
                              className="text-xs font-semibold text-rose-600 hover:text-rose-800"
                            >
                              Delete
                            </button>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Totals Reconciliation Footer */}
          <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-4">
            <div className="flex flex-wrap gap-6 text-sm">
              <div>
                <span className="text-slate-500">Calculated Line Items Sum: </span>
                <span className="font-mono font-bold text-slate-900">
                  {formatPaiseToINR(liveCalculatedPaise)}
                </span>
              </div>
              <div>
                <span className="text-slate-500">Printed PO Total: </span>
                <span
                  className={`font-mono font-bold ${
                    liveDocTotalPaise !== null &&
                    rows.length > 0 &&
                    Math.abs(liveCalculatedPaise - liveDocTotalPaise) <= 100
                      ? "text-emerald-700"
                      : "text-rose-700"
                  }`}
                >
                  {formatPaiseToINR(liveDocTotalPaise)}
                </span>
              </div>
            </div>

            {isEditable && (
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={saving || submitting}
                  onClick={handleSaveDraft}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  {saving ? "Saving..." : "Save Draft"}
                </button>
                <button
                  type="button"
                  disabled={saving || submitting || hasValidationErrors}
                  title={
                    hasValidationErrors
                      ? "Resolve all highlighted validation errors before submitting"
                      : "Validate and submit Purchase Order for Finance approval"
                  }
                  onClick={handleSaveAndSubmit}
                  className="rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
                >
                  {submitting ? "Validating & Submitting..." : "Validate & Submit"}
                </button>
              </div>
            )}
          </div>
        </section>

        {/* Append-Only Action History */}
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-bold text-slate-900">Audit &amp; Action History</h2>
          <p className="text-xs text-slate-500">
            Immutable server log of every creation, submission, approval, and rejection.
          </p>

          <ol className="mt-4 space-y-3 border-l-2 border-slate-200 pl-4">
            {po.audit_logs.map((log) => (
              <li key={log.id} className="relative text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-slate-900 px-2 py-0.5 text-[11px] font-bold text-white">
                    {log.action}
                  </span>
                  <span className="font-semibold text-slate-900">{log.actor_username}</span>
                  <span className="text-xs text-slate-500">
                    {formatTimestampIST(log.created_at)}
                  </span>
                </div>
                {log.remark && (
                  <p className="mt-1 rounded-lg bg-slate-50 px-3 py-1.5 text-xs text-slate-700">
                    {log.remark}
                  </p>
                )}
              </li>
            ))}
          </ol>
        </section>
      </main>
    </div>
  );
}
