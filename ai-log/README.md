# AI Usage Log (`ai-log/`)

This directory contains the chronological record of AI prompts, exported chats, and engineering iterations used to build, debug, test, and refine **ExpenseFlow**.

## Chronological Order

1. **[01-gemini-web-chat-history.md](./01-gemini-web-chat-history.md)**
   - **Tool**: Google Gemini Web App (`https://gemini.google.com/app/93a0634638db8aff`, exported PDF dated `12/6/26, 9:51 PM`, covering work from Dec 4–6, 2026)
   - **Scope**: Initial full-stack scaffolding (`expense-claim-app.zip`), `.env` & Docker startup troubleshooting, `passlib`/`bcrypt==4.0.1` crash fix, sample receipt image generation, Vision API key debugging, duplicate receipt blocking (`SHA-256` + `aHash` perceptual fingerprint) + Draft deletion, login reload flicker fix (`authChecking`), and generating 10 test receipt images.

2. **[02-antigravity-prompts-and-session-log.md](./02-antigravity-prompts-and-session-log.md)**
   - **Tool**: Google Antigravity IDE (Dec 6, 2026, `16:29–21:57 IST`)
   - **Scope**: Project import & audit, building the 14-case `pytest` & 10-receipt AI accuracy evaluator (`offline` + live `gemini-2.5-flash`), fixing SQLite concurrent double-approval (`[200, 200]` → `[200, 409]`), adding day-first `DD/MM/YYYY` prompt guidance after live `R06` failure, fixing frontend TypeScript declarations & strict types (`vite-env.d.ts`, `tsconfig.json`, `types.ts`, `api.ts`, `App.tsx`, `main.tsx`), adding the `SENIOR_MANAGER` role (manager-level approval + `403` on receipt upload), and documenting `AI_USAGE.md` & `ai-log/`.

See [../AI_USAGE.md](../AI_USAGE.md) for the summary of tools used and specific AI outputs that were changed or rejected.
