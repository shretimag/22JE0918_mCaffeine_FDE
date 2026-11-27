# PEP Brands — Internal Purchase Order (PO) Automation Portal

* **Candidate Name:** Shretima Garg
* **Admission Number:** 22JE0918
* **Repository:** `22JE0918_mCaffeine_FDE`

---

## 1. Live Deployment & Test Logins

* **Live Frontend URL:** https://22-je-0918-m-caffeine-fde-vfkv.vercel.app
* **Live Backend API & Health Check:** https://two2je0918-mcaffeine-fde.onrender.com/health

> **Free-Tier Cold Start & Pause Note:** The FastAPI backend runs on Render's free tier and PostgreSQL runs on Neon's free tier. When idle, the first login or `/health` request may take 30–60 seconds while the container and database compute wake up. Supabase free storage projects also pause after 7 days of inactivity and can be resumed in one click from the Supabase project dashboard.

| Username | Password | Role Flags | Purpose |
| :--- | :--- | :--- | :--- |
| `creator1` | `Password@123` | `is_creator=true`, `is_approver=false` | Raises POs, uploads PDFs, edits/deletes own `DRAFT` POs, edits `REJECTED` POs, submits for approval |
| `creator2` | `Password@123` | `is_creator=true`, `is_approver=false` | Verifies cross-creator isolation (cannot list, view, edit, or delete `creator1`'s POs) |
| `approver1` | `Password@123` | `is_creator=false`, `is_approver=true` | Reviews all `SUBMITTED` POs, inspects signed PDFs, approves or rejects with reason |
| `lead1` | `Password@123` | `is_creator=true`, `is_approver=true` | Verifies dual-role separation of duties (cannot approve/reject own POs) |

---

## 2. Part 1 Scope Implemented (PDF Reading & Validation)

Both **Level 1** and **Level 2** are implemented, along with optional **Tesseract OCR fallback** for `sample_4_garbled.pdf`:

* **Level 1 (Header Extraction & Review Form):** Uploads digital PDFs (max 5 MB, `%PDF-` magic-byte verified), extracts `PO Number` (`PO Number`, `P.O. #`, `Purchase Order No.`), `PO Date` (`DD-MM-YYYY`, `DD/MM/YYYY`, `DD.MM.YYYY`, `DD Mon YYYY` stored as ISO `YYYY-MM-DD` and rendered as `DD-MM-YYYY`), `Vendor Name`, and `Printed PO Total` into an editable draft review form, and persists `extraction_method` (`text_layer`, `ocr`, `unreadable`, or `manual`).
* **Level 2 (Line Item Table Extraction):** Extracts `SKU`, wrapped multi-line `Description`, `Quantity`, `Unit Price`, and `Line Total` across standard layouts (`sample_1`–`sample_3`) and boxed layouts with `Sr.` columns and `INR`/`Rs.` prefixes (`sample_4`).
* **Server-Side Validation Engine (`backend/app/services/validator.py`):** Runs on every save and re-runs on `POST /api/pos/{id}/submit` (with matching live UI highlighting and submit-button blocking):
  1. **Required Fields:** Blocks submission if PO Number, Date, Vendor Name, or PO Total is missing.
  2. **Positive Numbers & Indian Currency Normalization (`normalizers.py`):** Normalizes `₹1,24,500.00`, `Rs. 124500`, `INR 1,24,500`, and `124,500` into exact integer paise (`BIGINT`)—zero floating-point arithmetic.
  3. **Line Maths:** Verifies `quantity x unit_price == line_total` within ₹1 (`100` paise) on every row.
  4. **PO Maths & Empty-Line Guard:** Verifies `sum(line_totals) == document_total` within ₹1. If a PO has 0 line items, it flags `"Line items not checked"` and blocks submission rather than passing silently.
  5. **Duplicate PO Prevention:** Enforced at both the application layer (case-insensitive check across all statuses and creators) and the PostgreSQL `UNIQUE(po_number)` constraint. Error messages state `"PO number already exists."` without leaking who created the existing PO.

---

## 3. Architecture & Request Journey

```text
+-------------------+       HTTPS + HttpOnly JWT Cookie       +------------------------+
|  Next.js 15 UI    | --------------------------------------> |   FastAPI Backend      |
|  (Vercel)         | <-------------------------------------- |   (Render Docker)      |
+-------------------+      JSON DTOs + Validation Errors      +------------------------+
                                                                   |              |
                                        HTTPS REST (Service Key)   |              | asyncpg (TLS)
                                                                   v              v
                                                       +----------------+   +------------------+
                                                       | Supabase       |   | Neon PostgreSQL  |
                                                       | Private Bucket |   | (Relational DB)  |
                                                       | (po_documents) |   +------------------+
                                                       +----------------+
```

### Upload Request Journey (`POST /api/pos/upload`)
1. **Browser -> Backend:** Creator selects a PDF (`<= 5 MB`) on the dashboard. The browser sends `multipart/form-data` with the `HttpOnly` JWT session cookie (`credentials: "include"`) to `POST /api/pos/upload`.
2. **Auth & File Guard:** `require_creator` validates the JWT cookie and `is_creator` flag. The endpoint checks file size (`<= 5 MB`) and verifies the `%PDF-` file signature.
3. **Backend -> Object Storage:** `upload_pdf_to_storage()` uploads the raw PDF bytes to the private Supabase Storage bucket (`po_documents`) under a random UUID key (`pos/<uuid>.pdf`) and returns the storage path.
4. **PDF Extraction & Normalization:** `extract_po_from_pdf()` reads the text layer via `pdfplumber`, runs the readability gate (`is_text_layer_readable()`), falls back to `pypdfium2` + `pytesseract` if unreadable and `ENABLE_OCR=true`, and normalizes Indian currency strings into integer paise and dates into ISO `YYYY-MM-DD`.
5. **Backend -> Database:** FastAPI inserts a `DRAFT` row into `purchase_orders`, child rows into `po_line_items`, and an initial `CREATED` entry into `po_audit_logs`, then runs `validate_po_data()`.
6. **Backend -> Browser:** Returns `201 Created` with the structured `PODetailOut` payload (including any validation flags or unreadable-PDF notice). The frontend redirects to `/pos/[id]`, highlighting any errors for the creator to review before clicking **Validate & Submit**. When viewing the original PDF later, `GET /api/pos/{id}/pdf-url` generates a 5-minute signed URL from Supabase.

---

## 4. Readable vs. Unreadable PDF Detection & OCR Strategy

* **How Unreadable / Garbled PDFs Are Detected (`is_text_layer_readable` in `backend/app/services/pdf_extractor.py`):**
  Checking `len(text) > 0` alone fails on PDFs with corrupted font encodings (such as `sample_4_garbled.pdf`, which contains hundreds of printable symbols like `×¸÷ ¿«°×¦¶` that are humanly unreadable). Our readability gate requires:
  1. At least 40 non-whitespace characters,
  2. An ASCII alphanumeric character ratio of at least **50%**, and
  3. At least **2 procurement domain keywords** (`purchase order`, `po number`, `order date`, `vendor`, `supplier`, `qty`, `unit price`, `rate`, `amount`, `total`).
* **OCR Handling & Failure Modes:**
  * When `ENABLE_OCR=false`, unreadable PDFs immediately return `extraction_method="unreadable"` with a clear alert so the creator enters values manually without garbage pre-filled.
  * When `ENABLE_OCR=true` (supported in our Docker image via `tesseract-ocr` and `pypdfium2`), unreadable PDFs are rendered at 250 DPI and passed through Tesseract OCR, then validated by the exact same parser and 5 server-side checks.
  * **Where OCR Can Fail:** Low-resolution phone photos, skewed scans, handwritten notes, or visually similar characters (`8` vs `B`, `1` vs `l`, `0` vs `O`). Every OCR-extracted field remains editable and must pass line-item and PO-total math checks before submission.

---

## 5. Server-Side RBAC & Status Code Design (`401` / `403` / `404` / `409`)

All authorization rules are enforced in FastAPI dependencies and service functions—never solely by hiding buttons in the UI:

| Status Code | Meaning & Design Rationale | Where Enforced in Code |
| :--- | :--- | :--- |
| **`401 Unauthorized`** | Missing, tampered, or expired JWT session cookie. | `get_current_user()` in `backend/app/security.py` |
| **`403 Forbidden`** | Authenticated user lacks the required role (`require_creator`, `require_approver`) or attempts **self-approval** (`po.created_by == user.id`, e.g., `lead1` approving their own PO). | `require_creator()`, `require_approver()`, and `assert_can_decide_po()` in `backend/app/security.py` |
| **`404 Not Found`** | Returned when `creator2` requests `creator1`'s PO by UUID (`GET /api/pos/{id}`, `PUT`, `DELETE`, `POST /submit`, `GET /pdf-url`). Returning `404` instead of `403` prevents resource-existence enumeration across creators. | `_assert_can_view_po()`, `update_po()`, `delete_po()`, `submit_po()` in `backend/app/routers/pos.py` |
| **`409 Conflict`** | Returned when editing/deleting a locked PO (only `DRAFT` POs can be deleted; only `DRAFT`/`REJECTED` POs can be edited), saving a duplicate `po_number`, or clicking **Approve/Reject** concurrently on an already-decided PO. Approval uses an atomic SQL conditional update (`UPDATE purchase_orders SET status='APPROVED' WHERE id=:id AND status='SUBMITTED' AND created_by != :user_id`). | `transition_approve_po()` & `transition_reject_po()` in `backend/app/services/workflow.py`; `update_po()` & `delete_po()` in `backend/app/routers/pos.py` |

---

## 6. How to Run Locally

### Prerequisites
* Python 3.9+ (3.12 recommended), Node.js 20+, and a PostgreSQL database URL (Neon or local Postgres).

### 1. Backend Setup
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```
Open `http://localhost:3000` and sign in with any of the four seeded accounts (`Password@123`).

### 3. Run Automated Tests
```bash
cd backend && source .venv/bin/activate
pytest -v
```

---

## 7. Key Technical Decisions & Libraries

* **No Starter Template Used:** Built from scratch using official **FastAPI** and **Next.js 15 (App Router + Tailwind CSS)** scaffolds.
* **Key Libraries:** `FastAPI`, `SQLAlchemy 2.0 (async)` + `asyncpg`, `Alembic`, `PyJWT` + `argon2-cffi` (Argon2id password hashing), `pdfplumber`, `pypdfium2` + `pytesseract`, `httpx` (Supabase Storage REST API), and `pytest` + `pytest-asyncio`.
* **Integer Paise Storage (`BIGINT`):** All monetary columns (`document_total_paise`, `calculated_total_paise`, `unit_price_paise`, `line_total_paise`) store exact paise (`₹120.00` = `12000`) to prevent binary floating-point drift.
* **Append-Only Audit Log (`po_audit_logs`):** Exposes no `PUT` or `DELETE` endpoints; every `CREATED`, `SUBMITTED`, `REJECTED`, `RESUBMITTED`, and `APPROVED` transition inserts an immutable row with actor, timestamp, and remark. Only unsubmitted `DRAFT` POs can be deleted by their creator.

---

## 8. Known Limitations & What I Would Do Next

1. **Multi-Page & Complex Tax-Row PDFs:** The current parser handles single- and multi-page line tables with `Qty`, `Unit Price`, and `Amount`, but does not yet separate CGST/SGST/IGST tax summary rows or discount columns on complex vendor invoices. Next step: add tax-row reconciliation (`subtotal + GST == grand_total`).
2. **OCR Deskew & Preprocessing:** `pytesseract` runs directly on 250 DPI rendered pages; tilted or low-contrast mobile scans would benefit from OpenCV/Pillow grayscale thresholding and deskewing prior to OCR.
3. **Email / Webhook Notifications & Vendor Master:** Next step would add automated email alerts to Finance when a PO is submitted (and to Creators on rejection), plus a Vendor Master table to validate GSTIN and approved SKU rate cards.