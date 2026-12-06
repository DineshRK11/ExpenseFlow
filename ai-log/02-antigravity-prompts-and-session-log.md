# Antigravity IDE Session Prompts & Engineering Log

- **Tool**: Google Antigravity IDE (Gemini 4 Hydrogen)
- **Date**: `2026-12-06` (`16:29–21:57 IST`)
- **Workspace**: `expense-claim-app`

Below are the prompts used in chronological order after importing the project from the initial Gemini build, along with the changes implemented and verified.

---

## Prompt 1 — Workspace Import & Discovery (`16:29 IST`)

**User Prompt:**
> could u import this project first

**Actions Taken:**
- Indexed workspace files across `backend/`, `frontend/`, `docker-compose.yml`, `.env`, and `README.md` and summarized the existing FastAPI + React + PostgreSQL architecture.

---

## Prompt 2 — Full 14-Case Coverage & Testing AI Tool (`17:51 IST`)

**User Prompt:**
> *(Listed Requirements A1–A3, B4–B6, C7–C11, D12–D14)*
> could u make sure all this cases are covered by adding a testing AI tool to the project

**Clarification Choices Selected:**
- Built-in `pytest` suite + AI extraction evaluator (10 receipt images, v1 vs v2 benchmark, and all API/tenant/concurrency/audit tests).
- Support both live Gemini API evaluation and an offline deterministic mode for CI/`pytest`.
- Local Python `.venv` (works standalone and inside Docker Compose).

**Actions Taken & Issues Caught:**
1. Created `.venv` and installed `backend/requirements.txt`.
2. Discovered baseline failure in `test_duplicate_or_concurrent_approval_rejected` on SQLite (`[200, 200]` instead of `[200, 409]` because `SELECT ... FOR UPDATE` is a no-op on SQLite). Fixed `decide_claim` in `backend/app/main.py` with an atomic compare-and-set `UPDATE ... WHERE status = old_status` + `rowcount == 1` check and added SQLite `timeout=30` in `database.py` / `tests/conftest.py`.
3. Created 10 benchmark PNG receipts (`backend/benchmark/receipts/R01.png`–`R10.png`), `backend/benchmark/ground_truth.json`, `backend/benchmark/generate_receipts.py`, `backend/app/ai_evaluator.py`, `backend/scripts/evaluate_accuracy.py`, and `backend/scripts/run_ai_test_suite.py` (`--mode offline` / `--mode live`).
4. Expanded `backend/tests/test_expense_rules.py` to 14 tests explicitly verifying every requirement 1–14, and rejected empty `{}` / key-less LLM responses as `FAILED` in `backend/app/llm_extractor.py`.
5. Ran live `gemini-2.5-flash` evaluation: caught a `429` burst issue (added pacing + retry in `ai_evaluator.py`) and caught `R06` (`05/02/2026`) being misread as `2026-05-02` (added day-first `DD/MM/YYYY` prompt rule to `EXTRACTION_PROMPT`, reaching `10/10` across all 4 fields live).
6. Updated `README.md` with verified offline and live benchmark results.

---

## Prompt 3 — Fix Frontend TypeScript Type & Declaration Errors (`19:49 IST`)

**User Prompt:**
> ok that's great. can u make sure the frontend ts error (type and declaration errors) and update the codes (api.ts, App.tsx and main.tsx)

**Actions Taken:**
- Installed `frontend/node_modules` via `npm install`.
- Diagnosed `TS6053` (parent `node_modules/@types` traversal) and `TS2339` (`import.meta.env` missing Vite client declarations).
- Added `frontend/src/vite-env.d.ts`, added `"typeRoots": ["./node_modules/@types"]` in `frontend/tsconfig.json`, added strict request/response interfaces in `frontend/src/types.ts`, removed `any` types in `frontend/src/api.ts` and `frontend/src/App.tsx`, added finite positive-amount validation on submit, and replaced the non-null `root!` assertion in `frontend/src/main.tsx` with an explicit null check.
- Verified `tsc --noEmit` and `npm run build` (`vite build`) exited `0`.

---

## Prompt 4 — Add `SENIOR_MANAGER` Role (`20:31 IST`)

**User Prompt:**
> add another role as senior manager, who can approve for manager level and make sure he can't upload any receipts

**Actions Taken:**
- Added `RoleEnum.SENIOR_MANAGER` to `backend/app/models.py` and seeded `smgr@acme.com` / `smgr@globex.com` in `backend/app/seed.py` (with PostgreSQL enum `ALTER TYPE` upgrade on startup in `backend/app/main.py`).
- Blocked `SENIOR_MANAGER` from `POST /api/claims/upload` and `POST /api/claims/{id}/submit` with `403 Forbidden`, and allowed `(MANAGER, SENIOR_MANAGER)` on `PENDING_MANAGER` in `decide_claim`.
- Updated `frontend/src/types.ts` and `frontend/src/App.tsx` (demo login accounts, actionable approval queue, and approval-only banner replacing the upload UI for Senior Managers).
- Added `test_senior_manager_approves_manager_level_and_cannot_upload_receipts` to `backend/tests/test_expense_rules.py`, updated `README.md`, and verified `tsc --noEmit`, `npm run build`, and `15/15` `pytest` tests passing.

---

## Prompt 5 — Document `AI_USAGE.md` & `ai-log/` (`21:57 IST`)

**User Prompt:**
> AI_USAGE.md: the tools you used and what you used each one for.
> • ai-log/: your key prompts, or exported chats, in the order you used them.
> • In AI_USAGE.md, two or three places where you changed or rejected what the AI produced, and why
> also add the gemini search history to the ai-log from the uploaded pdf

**Actions Taken:**
- Exported the full Gemini web chat history from the uploaded 38-page PDF into `ai-log/01-gemini-web-chat-history.md`.
- Logged the chronological Antigravity IDE prompts in `ai-log/02-antigravity-prompts-and-session-log.md` and indexed them in `ai-log/README.md`.
- Documented all AI tools used and concrete cases where AI-generated code was rejected or modified in `AI_USAGE.md`.
