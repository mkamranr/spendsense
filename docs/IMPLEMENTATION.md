# Implementation notes

A detailed, phase-by-phase account of what SpendSense does and how. For an overview, see the [README](../README.md). The original phased plan is in [PLAN.md](../PLAN.md).

## Phase 1: core application

| Area | Details |
|---|---|
| Auth | Argon2id password hashing. 15-minute JWT access token kept in memory. Rotating refresh token in an HTTP-only, SameSite=Strict cookie, stored hashed; replaying a rotated token revokes the whole session family. Login rate limiting, and constant-time handling of unknown emails. |
| Tenancy | The user is always taken from the token, never from the request body. Every query is scoped by `user_id`. Cross-user access returns 404. |
| Credit cards | Full CRUD. Stores the last four digits only, enforced by both the API and a DB check constraint. Network, currency, colour, closing and due days, active flag, notes. |
| Categories | Each new user gets the §4.1 default set in a two-level hierarchy, as their own copy: 9 groups and 37 subcategories. Users can create, rename, recolour, hide and merge categories, and delete their custom ones. "Other" is protected as the fallback. Names are unique per parent, case-insensitive. |
| Privacy | Full account deletion with cascading removal. The audit log stores no sensitive values. The JSON logger redacts secrets. No CDN: the font is bundled, so the app is air-gap friendly. Strict CSP in nginx. |
| UI | Matches the SpendSense design: indigo sidebar, tinted stat tiles, donut and trend cards. Light and dark themes, responsive down to phone width. Pages that aren't built yet are labelled honestly instead of being faked. |
| Tests | 181 API tests, all run as the least-privilege database role under row-level security, on real Postgres (fixture statements in every format, categorization accuracy, analytics with hand-computed totals, 20k-row performance, and 20 AI tests against a recording mock provider), the deployment smoke test, and browser end-to-end runs. |

## Phase 2: statement processing

| Area | Details |
|---|---|
| Formats | CSV (any delimiter or encoding), XLSX, XLS, text PDF, and scanned PDF via Tesseract OCR (300 dpi, with word confidence). |
| Upload safety | File type identified from its bytes, not its extension. 10 MB cap. Zip-bomb and path checks on XLSX. Password-protected and oversized PDFs refused with a clear message. Per-user SHA-256 duplicate detection. Files stored privately (`0600`) under server-generated names only. |
| Pipeline | Runs in the Dramatiq worker: Queued → Reading → Extracting → Categorizing → Awaiting review, with progress the UI polls. Failures are recorded on the statement with an actionable message. |
| Extraction | Finds the header row and maps columns (date, posting date, description, amount or debit/credit, currency, original amount and currency, reference). PDF lines are read with one or two dates, foreign-currency amounts and CR/DR markers. Detects the bank, the statement period and printed totals. |
| Normalization | Decimal-comma vs decimal-point detection. Date-format voting, with a warning for day/month ambiguity. Infers the year when statements omit it. Sign polarity worked out per statement, anchored on payment rows. Transaction types: purchase, refund, reversal, payment, fee, interest, cash advance, adjustment. |
| Validation | Reconciles extracted totals with the printed totals and the opening/closing balance. Each row gets a confidence score and issues. Rows missing a date or amount block import until they're fixed or excluded. |
| Duplicates | Rows matching another statement on date, amount, direction and description are flagged and excluded by default, never deleted. Near matches (±2 days, similar text or the same reference) get a warning. Repeats within one statement are treated as legitimate. |
| Review UI | The design's Review & Categorize screen. Edit the date, description (the original is preserved), amount, type and category, or exclude a row. Filter by "needs attention". Change the card or currency (which re-reads the file). View the original file. |
| After import | Transactions page with search, filters, pagination, inline and bulk categorization. Statements can be deleted with their transactions, or just the original file deleted while the transactions are kept. |
| Dashboard | Real totals: net spend = purchases + fees + interest + cash advances − refunds/reversals. Card payments are never counted. Also: change vs last month, daily average, top category, category donut and 4-month trend. |

## Phase 3: categorization engine

| Area | Details |
|---|---|
| Classification order | 1. a category you set by hand (never overwritten) → 2. your rules, lowest priority number first → 3. learned: you corrected the same merchant to the same category twice → 4. built-in merchant database → 5. keyword and transaction-type patterns (fees and interest → Bank Charges, ATM → Cash Withdrawal) → 6. LLM hook, empty until Phase 5 → 7. uncategorized. Card payments are never categorized: they aren't spending. |
| Merchant normalization | Strips terminal numbers, references, masked card numbers, store numbers, dates, payment-processor prefixes (`PAYPAL *`, `SQ *`…) and branch locations. "ADNOC 1234 ABU DHABI", "ADNOC SERVICE STATION 45" and "POS PURCHASE ADNOC*FUEL" all resolve to ADNOC. Unknown merchants are created per user with a clean name, and branches are unified with fuzzy matching (RapidFuzz ≥ 90). The original description is always kept. |
| Built-in merchant database | 232 merchants and 338 aliases across the UAE, Pakistan, KSA, India and global brands: fuel, grocery, delivery, telecom, utilities, government, subscriptions, travel and more. Synced into the database at startup. Longer aliases win, so "UBER EATS" beats "UBER" and "AMAZON PRIME" beats "AMAZON". |
| Learning from corrections | Changing a category asks: *only this transaction*, *all future from this merchant* (creates a rule and updates rows still in review), or *all transactions from this merchant* (also updates imported ones). Every change is stored in `categorization_events` with its source, confidence and rule. |
| Rules | Match types: contains, starts with, ends with, exact, regex (length-limited, nested quantifiers refused), merchant, or merchant country. Each can be combined with an optional amount range. Rules have a priority and can be switched on or off. The form shows a live preview of the transactions a rule would match, and there is a "re-run on existing" action. |
| Review screen | The design's **Suggested Category** column, showing the source (known merchant, your rule, learned, keyword) and a High/Medium/Low confidence, next to **Your Category**. The merchant name is shown under each description. |
| Merchants page | Every merchant in your statements, with transaction counts, last seen and default category. You can set your own category for a merchant (stored as a rule, optionally applied to existing transactions), rename it (built-in names change only for you), add another bank spelling (existing transactions are re-matched), or merge duplicates. |
| Accuracy check | A 28-row mixed UAE fixture is categorized 100% as expected, without AI. |

## Phase 4: analytics

| Area | Details |
|---|---|
| Filters | Period (any month, last 3/6/12 months, this year, custom range), card, category (a group includes its subcategories), merchant, transaction type, and currency. They're kept in the URL, so a view can be bookmarked, and every chart on the page responds. |
| Summary cards | Net spend with change vs the previous period, average per day, top category, largest transaction, last month, transaction count, average transaction, refunds, active cards, uncategorized (links to those rows). |
| Dashboard charts | Category donut, monthly trend (3/6/12/24 months), top 10 merchants, daily spending with unusually high days flagged, category comparison vs the previous period, spending by card. Each has hover tooltips and a table view. Clicking a category, merchant or day opens the matching transactions. |
| Analytics page | **Comparisons**: previous month, same month last year, and 3/6/12-month averages (counting only months that have data), plus plain-language highlights. **Category trends**: sparkline, total, share, monthly average, highest and lowest month, direction. **Merchants**: highest spending, most frequent, new, and "gone quiet". **Patterns**: weekday vs weekend (Fri–Sat or Sat–Sun depending on time zone), by day of week, large purchases, frequent small purchases, biggest category moves. All descriptive, not advice. |
| Correctness | Net spend = purchases + cash advances + fees + interest − refunds and reversals. Card payments and excluded rows never count. Every figure is per currency. 9 tests on a hand-computed 3-month, 2-card dataset. |
| Performance | All aggregation runs in PostgreSQL. With 20,000 transactions, all 8 analytics endpoints together take well under the 500 ms dashboard target. |
| Charts and colors | Category colors are a categorical palette checked with a color-vision-deficiency validator, with separate dark-mode shades. Unusual days use a reserved status color with an icon and a label. Series identity never relies on color alone (legend labels plus table view). Existing users' default colors are migrated; colors they set themselves are kept. |
| Deployable build | `scripts/setup.sh` (secrets, build, health wait), `docker-entrypoint.sh` (api/worker roles, migrations on start), compose healthchecks, nginx with gzip and security headers, `scripts/smoke_test.py` (standard library only), sample statements, backup/restore scripts, Makefile, and a CI workflow that builds the images and runs the smoke test. |

## Phase 5: optional AI

| Area | Details |
|---|---|
| Providers | Any OpenAI-compatible chat-completions endpoint. Presets for Ollama, vLLM, LM Studio, LocalAI, OpenAI, OpenRouter, or custom. No model is hard-coded. Configurable temperature, max tokens, timeout, retries and TLS verification. "Save & test" lists the server's models and does a round trip that sends no personal data. One active provider at a time. |
| Keys | API keys are Fernet-encrypted at rest, write-only through the API (only the last 4 characters are shown), and never logged. |
| Privacy (§9.6) | Master switch (off by default). Where data may go: never (default), local only, or cloud (explicit consent, withdrawn when you leave cloud). Description sharing: anonymized (cleaned merchant words) or full (numbers and emails still masked). A separate switch for sending aggregates for insights. "Local" is verified from the URL, so a mislabelled hosted API counts as cloud. Metadata IPs and SpendSense's own containers are refused as provider URLs. |
| AI categorization | Step 6 of the engine: only for rows the rules, learning, merchant database and keywords couldn't place, batched 20 at a time. The model can only pick from category codes it was given (no new categories). Index, code and confidence are validated; confidence is capped at 0.80 and anything under 0.40 is dropped. The model's reason is shown in review. Never overrides manual categories. Any failure falls back to the non-AI result. Optional clean merchant names for merchants SpendSense created itself. |
| Prompt-injection safety | Descriptions go in as JSON data under a fixed system prompt that says so. No tools or functions are offered, nothing the model returns is executed, all output is validated against allow-lists, and redirects are not followed (so the key can't leak to another host). |
| Insights (§9.4) | Design screen 4: key-insight cards, category donut, and observations that work without AI. With AI: a written summary from aggregates only (no descriptions or single transactions), validated, cached per view and data version, and labelled "descriptive, not financial advice". |
| Transparency | "See exactly what's sent" shows the real payload, built by the same code. An activity log records feature, destination, counts, latency and success, never content. |
| Testing aids | `scripts/mock_llm_server.py` (a stdlib stand-in, not a model), `smoke_test.py --ai-url`, and `make smoke-ai MODEL=…` for a real Ollama. |

## Phase 6: subscriptions, alerts, reports and the assistant

| Area | Details |
|---|---|
| Subscriptions & bills | Recurring payments are detected per merchant and currency: weekly, monthly, quarterly or yearly, from the gaps between charges (with tolerance) and amount consistency. Price changes (Netflix AED 45 → 50) are still recognised, and utilities and telecoms may vary by up to 40%. Shows monthly and yearly cost, the next expected date on the calendar, and flags "possibly cancelled" when a payment is overdue. You can confirm, dismiss ("not recurring") or restore detections, and mark any transaction as recurring by hand. Your decisions survive re-scans. |
| Alerts | In-app notifications (the bell): statement ready for review, uncategorized transactions, month-over-month increase, category increase, large transaction, new recurring payment. Each has its own on/off switch and threshold (Settings → General). Duplicates are suppressed. Monthly comparisons use the latest *complete* month, never a month still in progress. |
| Reports | Monthly, annual, category, merchant, card comparison, recurring payments, and transaction details, as PDF (reportlab, with bar charts), Excel (summary sheet, number formats, native charts) or CSV (UTF-8 BOM for Excel). They're generated by the worker, filtered by period, currency, card and category, and never mix currencies. |
| Full export | A ZIP of everything SpendSense holds about you in CSV and JSON, optionally with the original statement files. Password hashes and API keys are never included. |
| Ask (§9.5) | Plain-language questions: totals, comparisons (defaulting to the period just before), top merchants and categories, biggest category change, transaction lists with amount limits, subscriptions, monthly averages. Common wording is understood by rules with no AI. If allowed in LLM Settings, AI only turns the question into a validated plan from a fixed list of functions. It sees the question and category names only, never data, and never writes SQL. Every number is computed from your database, with a link to the matching transactions. |
| Merchant detail | Click a merchant for lifetime spend, visits, typical gap, this month vs previous, share of its category, and a 12-month trend. |

## Phase 7: production hardening

| Area | Details |
|---|---|
| Password-protected statements | Banks usually send protected PDFs, sometimes Excel. On upload SpendSense detects the protection and asks for the password straight away. One password can be tried on several locked files at once. The password is used once in memory and **never saved**: not in the database, logs, audit trail, task queue or browser storage, and a test checks all of them. The unlocked copy replaces the encrypted file. Owner-only ("no printing") protection opens without asking. Wrong passwords are limited, and a locked upload nobody unlocks is deleted after 7 days |
| Cards from statements | The card's last four digits are read from the statement header (`4512 XXXX XXXX 1234`, `************1234`, "card ending 1234"), along with the network and product name. The statement is linked to your matching card, or the card is added (marked "Added from a statement") and you're notified. A card you choose at upload wins, with a warning if the statement shows different digits. Supplementary cards are noted. Only the last four digits are ever stored |
| Data retention (§17.4) | Original files can be deleted right after import or after 7–365 days (applied immediately and hourly), with transactions kept. You can also delete all financial data while keeping your account, categories and rules, or delete the account with every stored file. Both deletions ask for your password |
| Row-level security (§17.3) | The app connects as `spendsense_app`, a role with data access only and no schema changes, and PostgreSQL policies on every user table. Each transaction is scoped to the signed-in user. Unscoped code sees nothing, so mistakes fail closed |
| Security review | Ten findings fixed (../SECURITY.md): leftover files after account deletion, a superuser database connection, the OCR memory bound, `no-store` and sandbox headers, container capabilities and limits, nginx throttling of credential endpoints, and restores onto fresh servers. A security test suite covers auth on every route, cross-user access on every route, RLS at the SQL level, malicious uploads, traversal and injection |
| Performance | With RLS on and 20,000 transactions, every dashboard and analytics endpoint answers in 7–41 ms (median; spec: under 500 ms) and transaction pages in 31–36 ms (spec: under 300 ms). All indexes the spec lists are in place |
| Backups | Daily backup service (`--profile backup`) with rotation and checksums, `make verify-backup` to test-restore into a scratch database, and restores that work on a fresh install. CI runs backup → verify → restore |
| Air-gapped install (Mode D) | `make bundle` builds one archive with every image, optionally Ollama and a model. `./install.sh` installs with no network access. CI checks the web app loads nothing from the internet |
| Deployment automation | `make update` keeps `.env`, adds new secrets, rebuilds, migrates and waits. CI validates nginx, installs with the setup script and runs the smoke test, RLS and backup checks. Tagged releases test the offline bundle on a clean Docker host and publish it |

## Multi-currency

- Users choose their **default currency** at sign-up, and can change it in Settings, from all ~150 ISO 4217 currencies (AED, USD, PKR, INR, SAR, EUR, …). Codes are validated against the registry.
- Each card and each statement has its own currency. A statement's currency comes from (in order): the user's override, the document (a currency column, an amount header such as "Amount (PKR)", or a "Currency:" label), the card, and finally the user's default. The review screen shows which source was used and lets the user change it.
- Every transaction keeps its own currency. Foreign purchases also keep their original amount, original currency and the implied exchange rate.
- **Currencies are never summed together.** Analytics are computed per currency. The dashboard shows the default currency first, with a switch for each other currency that has activity.
- Amounts use each currency's real precision: JPY 0 decimals, AED/PKR/USD 2, KWD/BHD/OMR 3. This holds both in the database and on screen, where the browser's rounding conventions would otherwise round PKR to whole units.

## Deliberate deviations from the specification

- **Categories are per-user copies** rather than shared `user_id = NULL` system rows. Renaming or hiding a default then never leaks between users. A stable `system_key` keeps defaults addressable for the categorization engine.
- **Top-level groups follow the design's legend** (Food & Dining, Transportation, Shopping, Bills & Utilities, …). Every §4.1 category still exists as a subcategory.
- **Fourth dashboard tile** is "Active Cards" instead of the mock's "Savings Potential". The spec asks for descriptive rather than advisory figures (§10.5), and "Active Cards" is one of its §5.2 summary cards.
- **Dramatiq** is used for background jobs (the spec allows "Celery or Dramatiq"). Set `SPENDSENSE_PROCESS_INLINE=true` to process inside the API when running without Redis in development.
- **Hidden categories are never suggested.** Hiding a category means "don't use this", so the engine falls through to the next layer instead.
- **"Previously confirmed merchant categorization" (§8.1 step 3)** means two consistent manual corrections of the same merchant. A single "only this transaction" correction stays local, as the choice says.
- **Amounts are stored positive with a `direction`** (debit/credit) rather than signed, so a refund can never be summed as spending by accident.
- **Statement period and the dashboard's analytics endpoints** (`/analytics/categories`, `/analytics/monthly`) arrived early, because the dashboard would otherwise look broken after the first import. The full analytics module is still Phase 4.
