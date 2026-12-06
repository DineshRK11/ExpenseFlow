# ExpenseFlow — Multi-Tenant AI Expense Claim & Approval App

A full-stack multi-tenant expense management application built with **FastAPI**, **React (TypeScript)**, and **PostgreSQL**. Employees upload receipt images, a vision-capable LLM extracts structured fields with per-field confidence flags, and claims route through concurrency-safe approval workflows with strict tenant isolation.

---

## Quick Start (One Command)

1. Copy `.env.example` to `.env` (optional: add `GEMINI_API_KEY` or `OPENAI_API_KEY`; works out of the box with an offline deterministic parser if omitted):
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL, FastAPI backend, and React frontend:
   ```bash
   docker compose up --build
   ```
3. Open **http://localhost:5173** in your browser.

4. Add expenses through the backend/bills

### Seeded Companies & Users (Password: `password123`)

| Company        | Role           | Email             | Password      |
| :------------- | :------------- | :---------------- | :------------ |
| **Acme Corp**  | Employee       | `emp@acme.com`    | `password123` |
| **Acme Corp**  | Manager        | `mgr@acme.com`    | `password123` |
| **Acme Corp**  | Senior Manager | `smgr@acme.com`   | `password123` |
| **Acme Corp**  | Finance        | `fin@acme.com`    | `password123` |
| **Globex Ltd** | Employee       | `emp@globex.com`  | `password123` |
| **Globex Ltd** | Manager        | `mgr@globex.com`  | `password123` |
| **Globex Ltd** | Senior Manager | `smgr@globex.com` | `password123` |
| **Globex Ltd** | Finance        | `fin@globex.com`  | `password123` |

### Running the Automated Test & AI Evaluation Tool

Run the full 14-case `pytest` compliance suite and 10-receipt AI extraction benchmark:

```bash
# Using the local .venv (offline deterministic CI mode)
.\.venv\Scripts\python.exe backend\scripts\run_ai_test_suite.py --mode offline

# Run with live Vision LLM calls against Gemini (requires GEMINI_API_KEY in .env)
.\.venv\Scripts\python.exe backend\scripts\run_ai_test_suite.py --mode live

# Or run pytest directly inside Docker Compose
docker compose exec backend pytest -v
```

---

## Architecture & Security Guarantees

### 1. Multi-Tenant Data Isolation

- **Session-derived Tenant Context**: `POST /api/auth/login` issues a signed JWT containing the user's `sub` (user ID). On every request, `get_current_user` loads the user record from PostgreSQL and derives `current_user.company_id` server-side. Request bodies and query parameters never accept a `company_id`.
- **Cross-Tenant `403 Forbidden`**: `_get_claim_with_tenant_check()` verifies `claim.company_id == current_user.company_id` before returning claim details, serving the receipt image (`GET /api/claims/{id}/receipt`), or processing approval actions (`POST /api/claims/{id}/decision`). Any cross-company access immediately returns `403 Forbidden`.

### 2. Receipt Reading & Schema Validation

- Uploaded images are parsed via Gemini (`gemini-2.5-flash`) or OpenAI (`gpt-4o-mini`) with structured JSON output enforced against `ReceiptExtractionSchema` (Pydantic).
- Each field (`amount`, `date`, `vendor`, `category`) returns `{ "value": ..., "confidence": 0.0..1.0 }`.
- Fields with `confidence < 0.80` or invalid/missing values are flagged in `ai_low_confidence_fields` and highlighted with a warning border in the UI (`⚠ Unsure`) so the employee reviews and corrects them prior to submission.
- Malformed or failed LLM responses gracefully degrade to `ai_status = "FAILED"` with an editable blank draft rather than crashing the upload.

### 3. Approval State Machine

```
                      +-------------------+
                      |       DRAFT       |
                      | (AI Pre-populated)|
                      +---------+---------+
                                |
                       Employee submits
                                |
                                v
                      +-------------------+
            +-------- |  PENDING_MANAGER  | --------+
            |         +---------+---------+         |
     Manager rejects            |            Manager approves
     (reason required)   Manager approves    (amount >= ₹5,000)
            |            (amount < ₹5,000)          |
            v                   |                   v
    +---------------+           |         +-------------------+
    |   REJECTED    |           |         |  PENDING_FINANCE  |
    +---------------+           |         +----+---------+----+
            ^                   |              |         |
            |                   |   Finance    |         | Finance
            +-------------------+---rejects----+         | approves
                                |   (reason)             |
                                v                        v
                      +-------------------------------------+
                      |              APPROVED               |
                      +-------------------------------------+
```

- **Threshold Rule**: Claims `< ₹5,000` transition directly from `PENDING_MANAGER` to `APPROVED` upon Manager or Senior Manager approval. Claims `≥ ₹5,000` transition to `PENDING_FINANCE` and require secondary Finance approval.
- **Role Restrictions**: `SENIOR_MANAGER` can approve/reject manager-level (`PENDING_MANAGER`) claims and is blocked (`403 Forbidden`) from uploading receipts or submitting claims.
- **No Self-Approval**: `decide_claim` explicitly checks `claim.submitter_id == current_user.id` and returns `403 Forbidden`.
- **Concurrency Protection**: `decide_claim` acquires a database row-level lock (`SELECT ... FOR UPDATE` on PostgreSQL) and performs an atomic compare-and-set `UPDATE ... WHERE id = :id AND status = :expected_status` check before committing. If two approvers click Approve simultaneously, the first commits the state transition (`200 OK`) and the second sees `0` updated rows / updated state and receives `409 Conflict`.
- **Immutable Audit Trail**: Every transition (`RECEIPT_UPLOADED`, `CLAIM_SUBMITTED`, `MANAGER_APPROVED_*`, `FINANCE_APPROVED_*`, `*_REJECTED`) writes an `AuditLog` row recording actor ID, role, timestamp, previous state, new state, and details.

---

## Receipt Extraction Accuracy Benchmark (10 Receipts)

We evaluated extraction accuracy on **10 receipts** (5 retail/food receipts modeled on SROIE formatting + 5 Indian GST travel/lodging/SaaS invoices with `₹` symbols, CGST/SGST breakdowns, and mixed date formats).

### Ground Truth Dataset

| ID  | Vendor               | Date       | Amount (₹) | Category              |
| :-- | :------------------- | :--------- | ---------: | :-------------------- |
| R01 | Starbucks Coffee     | 2026-01-12 |     645.00 | Meals & Entertainment |
| R02 | Uber India           | 2026-01-14 |     420.50 | Travel & Transit      |
| R03 | IndiGo Airlines      | 2026-01-18 |   6,890.00 | Travel & Transit      |
| R04 | Taj Krishna          | 2026-01-22 |  11,450.00 | Lodging               |
| R05 | Staples Office       | 2026-02-02 |   1,890.00 | Office Supplies       |
| R06 | Third Wave Coffee    | 2026-02-05 |     530.00 | Meals & Entertainment |
| R07 | AWS India            | 2026-02-10 |   4,950.00 | Software & SaaS       |
| R08 | Ola Cabs             | 2026-02-14 |     310.00 | Travel & Transit      |
| R09 | Marriott Suites      | 2026-02-19 |   8,200.00 | Lodging               |
| R10 | Crossword Bookstores | 2026-02-25 |   1,120.00 | Office Supplies       |

### Iteration & Accuracy Improvement

- **Baseline (v1)**: Simple zero-shot JSON prompt asking for `amount`, `date`, `vendor`, and `category` without tax/subtotal guidance, day-first date instructions, or date post-processing.
  - _Failure modes observed_: On Indian GST invoices (R03, R04), the model extracted pre-GST subtotals instead of the final Grand Total; `DD/MM/YYYY` / `DD-MM-YY` dates (R01, R03, R06, R09) failed strict `YYYY-MM-DD` matching (and in live Gemini evaluation before our day-first hint, `05/02/2026` on R06 was misparsed as `2026-05-02`); legal entity names (`TATA STARBUCKS PVT LTD`, `InterGlobe Aviation`, `ANI Technologies`) differed from consumer brand names.
- **Change Made (v2)**:
  1. Updated `EXTRACTION_PROMPT` to target the **final Grand Total payable** (ignoring pre-tax subtotals/CGST/SGST lines), normalize legal entities to consumer brand names, and treat `DD/MM/YYYY` dates on Indian/INR receipts as **day-first** (`05/02/2026` -> `2026-02-05`).
  2. Added deterministic multi-format date normalization (`normalize_date_str` supporting `DD/MM/YYYY`, `DD-MM-YY`, `DD Mon YYYY` -> `YYYY-MM-DD`).

### Accuracy Results (Before vs. After)

**Offline Deterministic Pipeline (`evaluate_accuracy.py --mode offline`, 10 receipt images `R01.png`–`R10.png`)**:

| Field        | Baseline (v1) |   Improved (v2)    |  Delta   |
| :----------- | :-----------: | :----------------: | :------: |
| **Amount**   | 8 / 10 (80%)  | **10 / 10 (100%)** | **+20%** |
| **Date**     | 6 / 10 (60%)  | **10 / 10 (100%)** | **+40%** |
| **Vendor**   | 6 / 10 (60%)  |  **9 / 10 (90%)**  | **+30%** |
| **Category** | 8 / 10 (80%)  | **10 / 10 (100%)** | **+20%** |

**Live Vision LLM Verification (`evaluate_accuracy.py --mode live`, `gemini-2.5-flash` on `R01.png`–`R10.png`)**:

- Prior to the day-first `DD/MM/YYYY` prompt rule, `v2` scored **9 / 10 (90%)** on Date (misreading `05/02/2026` on `R06` as `2026-05-02`) and **10 / 10 (100%)** on Amount, Vendor, and Category.
- After adding the day-first `DD/MM/YYYY` guidance to `EXTRACTION_PROMPT`, `v2` scored **10 / 10 (100%)** across **Amount**, **Date**, **Vendor**, and **Category** (`10/10` schema-valid responses).

_(Reproducible dataset in `backend/benchmark/ground_truth.json` & `backend/benchmark/receipts/`; benchmark script at `backend/scripts/evaluate_accuracy.py`; unified test runner at `backend/scripts/run_ai_test_suite.py`.)_

---

## Scope Trade-offs (What Was Cut)

To prioritize multi-tenant correctness, concurrency locking, schema validation, and automated tests:

- **Object Storage (S3/GCS)**: Receipts are stored on a local Docker volume (`/app/uploads`) and served via an authenticated FastAPI endpoint (`GET /api/claims/{id}/receipt`) rather than pre-signed S3 URLs.
- **Email/Slack Notifications**: Approvers see pending items in their "Needs Your Attention" dashboard queue rather than receiving outbound webhook/email alerts.
- **Pagination & Filtering**: The claims table loads all claims for the user's company in reverse chronological order without server-side cursor pagination.
