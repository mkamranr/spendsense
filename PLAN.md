# SpendSense — Implementation Plan

Source of truth: *Project Specification: SpendWise* (renamed **SpendSense**) and the SpendSense UI design (dashboard, upload, review & categorize, insights/settings screens).

## Guiding decisions

| Decision | Choice | Why |
|---|---|---|
| Shape | Modular monolith (FastAPI) + SPA (React) | Spec §26: no microservices |
| DB | PostgreSQL 16, NUMERIC(14,2) money, UUID PKs | §15, decimal arithmetic |
| Auth | Argon2id + short-lived JWT access token (memory) + rotating refresh token (HTTP-only cookie, hashed in DB, reuse detection) | §17.1 |
| Tenancy | `user_id` always from the security context, every repository query scoped by a `current_user` dependency | §17.3 |
| Jobs | Dramatiq + Redis (lighter than Celery, typed actors) | §14.1 |
| LLM | Provider interface → `OpenAICompatibleProvider` only; Ollama/vLLM/OpenRouter/OpenAI are presets | §9.1, "never hardcode a model" |
| Frontend | React 18 + Vite + TS + Tailwind + shadcn-style primitives, Recharts, TanStack Query/Table | §14.1 |
| Deploy | `docker compose up -d` → nginx :8080 serving SPA + `/api` proxy; ollama under an optional `ai` profile | §20 |

## Design system (from the mockups)

- Sidebar: deep indigo `#2A2A5C` → `#25254F`, white logo mark (3 rising bars), active item filled `#5B4FE0` with rounded 10px corners; light/dark toggle pinned at the bottom.
- Canvas: `#F6F7FB`, white cards, 16px radius, 1px `#ECEEF5` border, soft shadow.
- Primary: violet `#5B4FE0`; summary tiles use tinted backgrounds (lavender, mint, peach, sky).
- Category palette: Restaurants `#E5484D`, Groceries `#F59E3D`, Fuel `#F5C542`, Shopping `#6E56CF`, Bills & Utilities `#5B4FE0`, Entertainment `#3E63DD`, Others `#8B8D98`.
- Typography: Inter, 600–700 headings, tabular numerals for money.
- Pages in design: Dashboard, Upload Statement, Transactions (review table with "Suggested Category" + "Your Category" select), Analytics, Settings (tabs: Insights · LLM Settings · General Settings), Help.
- Spec adds: Credit Cards, Categories, Merchants, Reports — these slot into the same sidebar.

## Phases (each gated by its acceptance criteria — spec §23)

### Phase 1 — Core application ✅ *(done)*
- Backend skeleton: config, DB session, structured logging, error envelope, Alembic.
- Auth: register / login / refresh (rotation + reuse revocation) / logout / me; login rate limiting.
- Credit cards CRUD (last-4 only, never full PAN), per-user isolation.
- Categories: system hierarchy seeded (Food, Transportation, Shopping, …, 37 leaves from §4.1) + user custom categories: create, rename, disable, delete, merge.
- Dashboard shell matching the design, with real empty states (no fake numbers) and `/analytics/overview` returning zeroes until transactions exist.
- Docker Compose: frontend build → nginx, backend, worker, postgres, redis.
- Tests: auth flow, refresh rotation, cross-user isolation on cards/categories, category merge.

### Phase 2 — Statement processing ✅ *(done — plus multi-currency: ISO 4217 registry, per-currency analytics)*
- `parsers/` with a `BaseParser` contract → `CsvParser`, `ExcelParser`, `PdfTextParser` (pdfplumber tables + PyMuPDF text), `OcrParser` (Tesseract via PyMuPDF rasterize + OpenCV deskew).
- `bank_detector.py`: header heuristics + per-bank YAML profiles (ADCB, ENBD, FAB, Mashreq, Chase, generic).
- Upload: magic-byte validation, size cap, SHA-256 duplicate check, private volume storage, Dramatiq pipeline with status transitions (§7.4).
- Normalization to `TransactionDraft`, validation + reconciliation vs. statement totals, confidence flags.
- Review screen (design screen 3) with per-row edit, exclude, mark duplicate, approve all.
- Duplicate detection (primary/secondary keys, never auto-delete).

### Phase 3 — Categorization engine ✅ *(done — 232 built-in merchants, rules, learning, Merchants page)*
- Merchant normalizer (strip refs/terminal IDs, alias table, rapidfuzz fuzzy match).
- Ordered classifier chain (§8.1) each returning `(category_id, source, confidence)`.
- Rule types: exact/contains/starts/ends/regex/merchant/country/amount-range.
- Correction dialog: "this transaction / future from merchant / all matching" → creates user rule; categorization history table.

### Phase 4 — Analytics ✅ *(done — filters, 9 analytics endpoints, Analytics page, deployable build with setup/smoke/backup scripts)*
- SQL aggregation service (purchases minus refunds; payments excluded; per-currency totals — never mixed).
- Dashboard tiles, category donut (click-through), trend line (3/6/12/24m), top merchants, daily, per-card, MoM comparison; global filter bar.
- Financial-accuracy fixture statements with known totals.

### Phase 5 — LLM integration ✅ *(done — providers + presets, encrypted keys, privacy gate, AI step 6, insights, payload preview, activity log)*
- `ai_providers` with Fernet-encrypted keys, test-connection endpoint, presets.
- Privacy levels (§9.6) enforced in one `PayloadPolicy` before any provider call.
- Categorization step 6 with JSON-schema validated output against category IDs; failures fall back silently.
- Insights from aggregates only; prompt-injection hardening (descriptions passed as data, no tools).

### Phase 6 — Advanced ✅ *(done — subscriptions & bills, alerts, 7 report types in PDF/Excel/CSV, full export, Ask assistant, merchant detail)*
- Recurring detection (interval clustering + amount tolerance), subscriptions page with annual cost.
- Reports (CSV/XLSX via openpyxl, PDF via reportlab, so no system libraries are needed), full data export.
- In-app notifications with thresholds. NL assistant → whitelisted analytics functions only.

### Phase 7 — Hardening ✅ *(done — password-protected statements, RLS + least-privilege role, retention controls, security review (SECURITY.md), verified backups, offline bundle, release automation)*
- Postgres RLS policies, backup/restore scripts, retention jobs, air-gapped bundle (`docker save` + vendored fonts, no CDN), docs.
- Added during the phase: cards are recognised from the statement and added to the card list when new (last four digits only).
- Added during the phase: password-protected statements. The upload asks for the password, which is used once and never stored, and only the unlocked copy is kept.

## Repository layout

```
spendsense/
  backend/   app/{core,api/v1,models,schemas,services,parsers,categorization,llm,workers,utils}  migrations/  tests/
  frontend/  src/{app,components/{layout,charts,cards,ui},pages,features,lib,styles}
  deploy/    nginx.conf
  docker-compose.yml  .env.example  PLAN.md  README.md
```
