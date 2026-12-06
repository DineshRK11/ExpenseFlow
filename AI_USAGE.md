# AI Usage & Engineering Decisions

This document summarizes the AI tools used to build, debug, test, and extend **ExpenseFlow**, along with specific cases where AI-generated code or approaches were changed or rejected after testing and review.

Full chronological prompt histories and exported chats are stored in [`ai-log/`](./ai-log/README.md).

---

## 1. AI Tools Used

| Tool | What It Was Used For |
| :--- | :--- |
| **Google Gemini (Web App)** (`gemini.google.com/app/93a0634638db8aff`) | Initial full-stack scaffolding (FastAPI, React + TypeScript, PostgreSQL, Docker Compose), troubleshooting `.env` and `passlib`/`bcrypt` startup failures, generating sample receipt test images, adding duplicate receipt detection and draft deletion, and resolving login reload flicker. See [ai-log/01-gemini-web-chat-history.md](./ai-log/01-gemini-web-chat-history.md). |
| **Google Antigravity IDE** (Gemini 4 Hydrogen) | Auditing all 14 project requirements, building the unified `pytest` + 10-receipt AI accuracy evaluator (`offline` and `live` modes), fixing concurrency race conditions, diagnosing and fixing frontend TypeScript declaration/type errors, implementing the `SENIOR_MANAGER` role, and generating documentation logs. See [ai-log/02-antigravity-prompts-and-session-log.md](./ai-log/02-antigravity-prompts-and-session-log.md). |
| **Gemini 2.5 Flash Vision API** (`google-genai`) | Runtime receipt image OCR and structured JSON extraction (`amount`, `date`, `vendor`, `category`, plus per-field confidence scores) inside `backend/app/llm_extractor.py`, and live 10-receipt accuracy benchmarking via `backend/scripts/evaluate_accuracy.py --mode live`. |

---

## 2. Where AI Output Was Changed or Rejected (and Why)

### 1. Replacing `SELECT ... FOR UPDATE`-Only Concurrency Guard with Atomic Compare-and-Set
- **What the AI initially produced:** In `backend/app/main.py`, `decide_claim()` relied solely on SQLAlchemy `query.with_for_update()` before reading `claim.status` and updating it.
- **Why it was rejected / changed:** When running the automated concurrency test (`test_duplicate_or_concurrent_approval_rejected` with two simultaneous `ThreadPoolExecutor` requests) against SQLite, SQLite ignored `SELECT ... FOR UPDATE`, causing both threads to read `PENDING_MANAGER` and return `[200, 200]` instead of `[200, 409]` (double-approval).
- **What replaced it:** Kept `with_for_update()` for PostgreSQL and added an atomic conditional update (`UPDATE expense_claims SET status = :new_status WHERE id = :id AND status = :old_status`) checking `updated_rows == 1` (plus SQLite `timeout=30` in `database.py` and `tests/conftest.py`). Concurrent manager/senior-manager/finance approvals now reliably yield `[200, 409]`.

### 2. Rejecting Hardcoded Benchmark Predictions & Fixing Live `DD/MM/YYYY` Date Misreads
- **What the AI initially produced:**
  1. The first version of `backend/scripts/evaluate_accuracy.py` only compared hardcoded `V1_PREDICTIONS` and `V2_PREDICTIONS` dictionaries against `GROUND_TRUTH`, without loading receipt images or invoking `extract_receipt_data()`.
  2. `extract_receipt_data()` treated an empty JSON dict `{}` as `"PARTIAL"` instead of `"FAILED"`.
  3. During live `gemini-2.5-flash` evaluation, `EXTRACTION_PROMPT` misread `05/02/2026` on receipt `R06` as `2026-05-02` (US `MM/DD/YYYY`) instead of `2026-02-05` (`DD/MM/YYYY`), dropping live Date accuracy to `9/10`.
- **Why it was rejected / changed:** Hardcoded prediction arrays do not validate the real schema parser, image handling, or Vision LLM behavior, and empty `{}` responses indicate a failed extraction rather than partial field confidence.
- **What replaced it:** Generated 10 real receipt PNGs (`backend/benchmark/receipts/R01.png`–`R10.png`) + `ground_truth.json`, built `backend/app/ai_evaluator.py` to execute both `v1` and `v2` through `extract_receipt_data()` (supporting `--mode offline` and `--mode live` with `429` pacing/retry), rejected empty/key-less JSON objects as `"FAILED"`, and added explicit day-first `DD/MM/YYYY` guidance to `EXTRACTION_PROMPT` (raising live `gemini-2.5-flash` accuracy to `10/10` across all 4 fields).

### 3. Rejecting Initial SHA-256-Only Duplicate Check, Login Reload Flash, and Unpinned `bcrypt`
- **What the AI initially produced:**
  1. Initial `backend/requirements.txt` omitted a `bcrypt` version pin alongside `passlib[bcrypt]==1.7.4`, crashing FastAPI startup in Docker (`ValueError: password cannot be longer than 72 bytes`).
  2. Initial duplicate protection only compared `SHA-256` on newly uploaded files, which failed on legacy `NULL` rows and re-saved/re-compressed images.
  3. Initial `frontend/src/App.tsx` set `user = null` on mount, causing a visible flash of the login page on browser reload while `/api/auth/me` was still in flight.
- **Why it was rejected / changed:** Tested in Docker and browser; all three caused real runtime/UX defects.
- **What replaced it:** Pinned `bcrypt==4.0.1`, added startup `receipt_hash` backfill + combined `SHA-256:aHash` perceptual image fingerprinting + `(vendor, date, amount)` deduplication, and added `authChecking` state in `App.tsx` to show `Restoring session...` until session validation finishes.

### 4. Rejecting Loose `any` Types and Missing TypeScript Declarations in Frontend
- **What the AI initially produced:** `frontend/src/api.ts` and `frontend/src/App.tsx` used `any` across API return types and `catch (err: any)` blocks, `frontend/src/main.tsx` used a non-null `document.getElementById("root")!` assertion, and the project lacked `vite/client` declarations and local `typeRoots` (causing `TS2339` on `import.meta.env` and `TS6053` from parent `node_modules/@types` lookup).
- **Why it was rejected / changed:** `tsc --noEmit` failed under `strict: true`.
- **What replaced it:** Added `frontend/src/vite-env.d.ts`, configured `"typeRoots": ["./node_modules/@types"]` in `frontend/tsconfig.json`, defined strict payload/response interfaces in `frontend/src/types.ts`, typed `api.ts` and `App.tsx` (`unknown` error narrowing + positive finite amount check), and added an explicit null guard in `main.tsx`.

---

## 3. Chronological AI Logs

- [ai-log/README.md](./ai-log/README.md) — Chronological index
- [ai-log/01-gemini-web-chat-history.md](./ai-log/01-gemini-web-chat-history.md) — Full Gemini Web chat history exported from the 38-page PDF
- [ai-log/02-antigravity-prompts-and-session-log.md](./ai-log/02-antigravity-prompts-and-session-log.md) — Chronological Antigravity IDE prompts and engineering actions
