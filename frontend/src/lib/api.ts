export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export interface User {
  id: string;
  username: string;
  is_creator: boolean;
  is_approver: boolean;
}

export interface LineItem {
  id?: string;
  line_order?: number;
  sku: string | null;
  description: string | null;
  quantity: string | number;
  unit_price_paise: number;
  line_total_paise: number;
}

export interface ValidationIssue {
  field: string;
  code: string;
  message: string;
}

export interface ValidationReport {
  is_valid: boolean;
  errors: ValidationIssue[];
  line_items_status: "checked" | "not_checked";
  calculated_total_paise: number;
  totals_match: boolean;
}

export interface AuditLog {
  id: string;
  actor_id: string;
  actor_username: string;
  action: "CREATED" | "SUBMITTED" | "APPROVED" | "REJECTED" | "RESUBMITTED";
  remark: string | null;
  created_at: string;
}

export interface POSummary {
  id: string;
  po_number: string;
  po_date: string | null;
  vendor_name: string | null;
  document_total_paise: number | null;
  calculated_total_paise: number;
  status: "DRAFT" | "SUBMITTED" | "APPROVED" | "REJECTED";
  extraction_method: string;
  created_by: string;
  creator_username: string;
  created_at: string;
  updated_at: string;
}

export interface PODetail extends POSummary {
  has_pdf: boolean;
  extraction_warning: string | null;
  line_items: LineItem[];
  audit_logs: AuditLog[];
  validation: ValidationReport;
}

export class ApiError extends Error {
  status: number;
  issues: ValidationIssue[];

  constructor(status: number, message: string, issues: ValidationIssue[] = []) {
    super(message);
    this.status = status;
    this.issues = issues;
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach backend at ${API_BASE}. Check that NEXT_PUBLIC_API_URL is set in Vercel and Render is awake.`
    );
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let issues: ValidationIssue[] = [];
    try {
      const errBody = await res.json();
      if (typeof errBody?.detail === "string") {
        message = errBody.detail;
      } else if (errBody?.detail && typeof errBody.detail === "object") {
        message = errBody.detail.message || message;
        if (Array.isArray(errBody.detail.errors)) {
          issues = errBody.detail.errors;
        }
      }
    } catch {
      // keep fallback status message
    }
    throw new ApiError(res.status, message, issues);
  }

  return res.json() as Promise<T>;
}

export const api = {
  login: (username: string, password: string) =>
    apiFetch<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),

  logout: () =>
    apiFetch<{ status: string }>("/api/auth/logout", {
      method: "POST",
    }),

  me: () => apiFetch<User>("/api/auth/me"),

  listPOs: () => apiFetch<POSummary[]>("/api/pos"),

  getPO: (id: string) => apiFetch<PODetail>(`/api/pos/${id}`),

  createManualPO: () =>
    apiFetch<PODetail>("/api/pos/manual", {
      method: "POST",
    }),

  uploadPO: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiFetch<PODetail>("/api/pos/upload", {
      method: "POST",
      body: formData,
    });
  },

  updatePO: (
    id: string,
    payload: {
      po_number: string;
      po_date: string | null;
      vendor_name: string | null;
      document_total_paise: number | null;
      line_items: Array<{
        sku: string | null;
        description: string | null;
        quantity: number;
        unit_price_paise: number;
        line_total_paise: number;
      }>;
    }
  ) =>
    apiFetch<PODetail>(`/api/pos/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  submitPO: (id: string) =>
    apiFetch<PODetail>(`/api/pos/${id}/submit`, {
      method: "POST",
    }),

  approvePO: (id: string) =>
    apiFetch<PODetail>(`/api/pos/${id}/approve`, {
      method: "POST",
    }),

  rejectPO: (id: string, remark: string) =>
    apiFetch<PODetail>(`/api/pos/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ remark }),
    }),

  deletePO: (id: string) =>
    apiFetch<{ status: string; id: string }>(`/api/pos/${id}`, {
      method: "DELETE",
    }),

  getSignedPdfUrl: (id: string) =>
    apiFetch<{ url: string; expires_in_seconds: number }>(`/api/pos/${id}/pdf-url`),
};
