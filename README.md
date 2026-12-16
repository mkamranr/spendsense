<p align="center">
  <img src="docs/images/banner.jpg" alt="SpendSense: privacy-first, self-hosted credit card statement analyzer" width="100%">
</p>

<p align="center">
  <a href="https://github.com/mkamranr/spendsense/actions/workflows/ci.yml"><img src="https://github.com/mkamranr/spendsense/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/mkamranr/spendsense/actions/workflows/cd.yml"><img src="https://github.com/mkamranr/spendsense/actions/workflows/cd.yml/badge.svg" alt="CD"></a>
  <a href="https://github.com/mkamranr/spendsense/pkgs/container/spendsense-backend"><img src="https://img.shields.io/badge/ghcr.io-images-2496ED?logo=docker&logoColor=white" alt="Docker images"></a>
  <a href="https://github.com/mkamranr/spendsense/actions/workflows/release.yml"><img src="https://github.com/mkamranr/spendsense/actions/workflows/release.yml/badge.svg" alt="Release"></a>
  <a href="https://github.com/mkamranr/spendsense/releases/latest"><img src="https://img.shields.io/github/v/release/mkamranr/spendsense?color=5B4FE0" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-5B4FE0" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white" alt="Python 3.13">
  <img src="https://img.shields.io/badge/react-19-149ECA?logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/postgresql-16-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
  <img src="https://img.shields.io/badge/AI-optional-2A2A5C" alt="AI optional">
</p>

<p align="center">
  <b>Understand where your money goes without handing your bank statements to anyone.</b>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#privacy-and-security">Privacy</a> ·
  <a href="#optional-ai">Optional AI</a> ·
  <a href="#documentation">Docs</a>
</p>

---

SpendSense reads your credit card statements (PDF, scanned PDF, password-protected PDF, CSV or Excel), turns them into clean, categorized transactions, and shows you where your money goes: dashboards, trends, subscriptions, alerts and reports.

It runs entirely on your own machine or server with one command. It works fully **without AI**. If you choose to, you can connect a local model (Ollama, LM Studio, vLLM) or a cloud API, and you decide exactly what may be sent.

<p align="center">
  <img src="docs/images/dashboard.png" alt="SpendSense dashboard" width="100%">
</p>

## Why SpendSense

- **Your data stays yours.** No third-party analytics, trackers, CDNs or bank connections. Statements are processed on your server, and nothing leaves it unless you allow it.
- **No bank integration needed.** Use the statements your bank already emails you, including password-protected ones.
- **Accurate by design.** Money is handled as exact decimals, currencies are never mixed, and printed totals are reconciled. You review every transaction before it's imported.
- **Smart without AI.** A built-in merchant database, your own rules and learning from your corrections categorize most transactions with no model at all.

## Features

| Feature | What it does |
|---|---|
| **Statement import** | PDF (text and scanned, read with OCR), CSV, XLS and XLSX. Password-protected files ask for the password once and never store it. Detects the bank, statement period, currency and card. Totals are reconciled with what the statement prints, and duplicates are flagged across statements |
| **Review before import** | Every row shows its suggested category, the reason and a confidence level. You can edit, exclude, mark duplicates, then import |
| **Categorization** | Over 230 built-in merchants across the UAE, Pakistan, Saudi Arabia, India and global brands. Your own rules (contains, regex, merchant, amount range…) and learning from your corrections. AI never overrides a category you set |
| **Cards** | Cards are recognised from the statement (last four digits only) and added automatically. You can compare spending per card |
| **Dashboard and analytics** | Category breakdown, monthly trends, top merchants, daily spending with unusual days highlighted, month-over-month and year-over-year comparisons, and weekday vs weekend patterns. Filters stay in the URL so views can be bookmarked |
| **Subscriptions and bills** | Recurring payments are detected (weekly to yearly) and shown with yearly cost and next due date. Price changes are tracked, and payments that look cancelled are flagged |
| **Alerts** | In-app notifications: statement ready, spending up, a category spike, a large transaction, a new subscription. Each has its own threshold |
| **Reports and export** | Monthly, annual, category, merchant, card and subscription reports as PDF, Excel or CSV. A full data export (CSV and JSON) is available at any time |
| **Ask** | Plain-language questions such as *"How much did I spend on groceries last month?"*. Answers are computed from your data, with no AI needed |
| **Multi-currency** | Around 150 ISO currencies with their correct decimal places. Each card and statement has its own currency, and amounts are never summed across currencies |
| **Data controls** | Original files can be deleted automatically after import. You can delete all financial data or your account at any time |
| **Light and dark** | A responsive interface with an accessible, color-blind-safe chart palette and table views for every chart |

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/images/review.png" alt="Review and categorize transactions"><br><sub><b>Review and categorize:</b> suggestions with their source and confidence</sub></td>
    <td width="50%"><img src="docs/images/unlock.png" alt="Password-protected statement"><br><sub><b>Password-protected statements:</b> the password is used once and never saved</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/transactions.png" alt="Transactions"><br><sub><b>Transactions:</b> search, filter and recategorize across all cards</sub></td>
    <td><img src="docs/images/analytics.png" alt="Analytics"><br><sub><b>Analytics:</b> comparisons, trends, merchants and patterns</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/insights.png" alt="Insights"><br><sub><b>Insights:</b> key figures and plain-language observations</sub></td>
    <td><img src="docs/images/ask.png" alt="Ask about your spending"><br><sub><b>Ask:</b> plain questions, exact answers from your own data</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/reports.png" alt="Reports"><br><sub><b>Reports:</b> PDF, Excel or CSV, plus a full data export</sub></td>
    <td><img src="docs/images/llm-settings.png" alt="LLM settings"><br><sub><b>Optional AI:</b> off by default, with privacy levels you control</sub></td>
  </tr>
  <tr>
    <td><img src="docs/images/dashboard-dark.png" alt="Dark mode"><br><sub><b>Dark mode</b></sub></td>
    <td><img src="docs/images/cards.png" alt="Credit cards"><br><sub><b>Cards:</b> added automatically from your statements</sub></td>
  </tr>
</table>

## Quick start

You need **Docker Engine 24+** with **Docker Compose v2**, and about 2 CPU cores, 2 GB of RAM and 5 GB of disk.

```bash
# in the cloned repository
./scripts/setup.sh --demo
```

The script generates every secret into `.env`, builds and starts the containers, waits until they're healthy, and loads a demo account with sample statements. Then open **http://localhost:8080**:

| Email | Password |
|---|---|
| `demo@example.com` | `spendsense-demo-2025` |

Leave out `--demo` to start with an empty instance and create your own account. To try the password-protected sample in `sample-statements/`, use the password `demo1234`.

```bash
make smoke    # end-to-end check of the running instance
make update   # after pulling a new version: keeps .env, migrates, restarts
make backup   # database and files to ./backups
```

HTTPS, backups, offline (air-gapped) installs and troubleshooting are covered in **[DEPLOY.md](DEPLOY.md)**.

### Prebuilt images

Every push to `main` and every release publishes multi-arch (amd64/arm64) images to GitHub Container Registry, so you can skip the local build:

| Image | Tags |
|---|---|
| [`ghcr.io/mkamranr/spendsense-backend`](https://github.com/mkamranr/spendsense/pkgs/container/spendsense-backend) | `latest`, `1.0.1`, `1.0`, `edge`, `sha-<commit>` |
| [`ghcr.io/mkamranr/spendsense-web`](https://github.com/mkamranr/spendsense/pkgs/container/spendsense-web) | `latest`, `1.0.1`, `1.0`, `edge`, `sha-<commit>` |

```bash
docker pull ghcr.io/mkamranr/spendsense-backend:latest
docker pull ghcr.io/mkamranr/spendsense-web:latest
docker tag ghcr.io/mkamranr/spendsense-backend:latest spendsense-backend:local
docker tag ghcr.io/mkamranr/spendsense-web:latest spendsense-web:local
./scripts/setup.sh --no-build
```

## Privacy and security

- **Privacy by default.** AI is off and set to *never send data*. There are no telemetry, trackers or external requests, and the web app loads nothing from the internet.
- **Card numbers.** Only the last four digits are ever stored. Statement passwords are never stored.
- **Isolation.** Every query is scoped to the signed-in user, and **PostgreSQL row-level security** enforces it again in the database: the app connects as a least-privilege role that can't see other users' rows.
- **Hardened.** Argon2id passwords, rotating refresh tokens, rate limiting, validated uploads (type, size, zip bombs, path traversal), encrypted API keys, sandboxed file viewing, and containers without extra privileges.
- **Your data, your rules.** Original files can be deleted automatically after import, and you can delete all financial data or your account at any time. Daily backups have checksums and a test-restore command.

Read the full threat model, controls and security review in **[SECURITY.md](SECURITY.md)**.

## Optional AI

SpendSense works completely without AI. If you enable it (**Settings → LLM Settings**), you choose a provider, where data may go, and what's shared.

| Topic | Details |
|---|---|
| **Providers** | Any OpenAI-compatible endpoint: Ollama, LM Studio, vLLM, LocalAI, OpenAI, OpenRouter, or a custom one. No model is hard-coded |
| **Privacy levels** | *Never send data* (the default), *Local AI only*, or *Allow cloud AI* (explicit consent required) |
| **Categorization** | Only transactions the rules couldn't place are sent, with cleaned merchant words, amount and currency. Card numbers, dates, names and files are never sent |
| **Insights** | Written summaries from aggregated totals only, never individual transactions |
| **Ask** | Only your question is sent. The model plans the query, and SpendSense computes the answer from your database |
| **Transparency** | *See exactly what's sent* shows the real payload, and an activity log records every call without its content |

```bash
docker compose --profile ai up -d                   # bundled Ollama
docker compose exec ollama ollama pull qwen2.5:7b   # or any chat model
```

## Architecture

```mermaid
flowchart LR
    B["Browser"] -->|HTTPS| N["nginx<br/>web app + API proxy"]
    N --> A["FastAPI API"]
    A --> P[("PostgreSQL 16<br/>row-level security")]
    A --> Q[("Redis")]
    Q --> W["Dramatiq worker<br/>parsing · OCR · categorization · reports"]
    W --> P
    A --> F[("Private file storage")]
    W --> F
    W -. "optional, opt-in" .-> L["LLM<br/>local or cloud"]
    A -. "optional, opt-in" .-> L
```

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, Recharts, bundled Inter font |
| Backend | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Processing | Dramatiq + Redis, pdfplumber, PyMuPDF, Tesseract OCR, openpyxl, xlrd, msoffcrypto-tool, RapidFuzz |
| Data | PostgreSQL 16 with row-level security |
| Reports | reportlab (PDF), openpyxl (Excel), CSV |
| Deployment | Docker Compose, nginx, one-command setup, offline bundle, GitHub Actions |

## Project structure

```
backend/            FastAPI app, parsers, categorization engine, analytics, workers, migrations, tests
frontend/           React single-page app
deploy/             nginx configuration
scripts/            setup, smoke test, backup/restore, offline bundle, sample generator
sample-statements/  statements to try, including a password-protected one
docs/               implementation notes and images
```

## Development

```bash
# PostgreSQL on localhost:5432 with a spendsense/spendsense user that may create roles,
# and the databases spendsense and spendsense_test
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
SPENDSENSE_JWT_SECRET=dev-secret-at-least-32-bytes-long SPENDSENSE_PROCESS_INLINE=true \
  uvicorn app.main:app --reload          # API docs at http://localhost:8000/api/docs
pytest -q                                # backend tests, run under row-level security

cd ../frontend
npm install && npm run dev               # http://localhost:5173, proxies /api to :8000
```

Tests cover parsing for every format, categorization accuracy, analytics against hand-computed totals, 20,000-row performance, AI behaviour against a mock provider (including prompt injection), and security: authentication on every route, cross-user access, row-level security, malicious uploads and injection. CI also installs the full stack with Docker and runs an end-to-end smoke test and a backup → verify → restore cycle.

## Documentation

| Document | Contents |
|---|---|
| [DEPLOY.md](DEPLOY.md) | Install, configuration, HTTPS, optional AI, backups, updates, offline installs, troubleshooting |
| [SECURITY.md](SECURITY.md) | Threat model, controls, security review findings, operator checklist, reporting vulnerabilities |
| [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md) | Detailed notes on every part of the system, built phase by phase |
| [PLAN.md](PLAN.md) | The original design decisions and phased roadmap |
| [sample-statements/](sample-statements/README.md) | Sample files and what each one demonstrates |

## Contributing

Issues and pull requests are welcome. Please include tests with changes (`pytest -q` in `backend/`, `npm run build` in `frontend/`). Never attach real statements or personal data: the generator in `scripts/make_samples.py` creates realistic test files. Report security issues privately, as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
