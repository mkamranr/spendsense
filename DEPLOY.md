# Deploying SpendSense

SpendSense runs as six containers on one machine: **nginx** (web app and HTTPS-ready proxy), **backend** (FastAPI), **worker** (statement processing and OCR), **postgres**, **redis**, and an optional **ollama** for local AI. Nothing calls out to the internet at runtime.

## 1. Requirements

- Linux, macOS or Windows (WSL2) with **Docker Engine 24+** and **Docker Compose v2** (`docker compose version`)
- 2 CPU cores, 2 GB RAM, 5 GB disk (more if you keep many scanned PDFs)
- Python 3.10+ on the host, only for the optional smoke test and demo loader

## 2. Install (one command)

```bash
unzip spendsense.zip && cd spendsense
./scripts/setup.sh            # or: make setup
```

The script:

1. Creates `.env` with random secrets: database password, a 64-character JWT secret, and a Fernet encryption key. The file is `chmod 600`, and an existing `.env` is never overwritten.
2. Builds the images and starts everything with `docker compose up -d --build`. The first build takes 3–6 minutes.
3. Waits until the API is healthy, then prints the URL: **http://localhost:8080**.

Open the URL and create your account. Registration is open to anyone who can reach the server, so keep it on localhost or your private network (see §6).

## 3. Test it

```bash
./scripts/setup.sh --demo     # or, if it's already running:  python3 scripts/smoke_test.py --keep
```

This loads sample statements into a demo account. Sign in as **demo@example.com** / **spendsense-demo-2025**. The account gets:

- three months of statements on two cards, dated relative to today, so the dashboard has data
- a text PDF and the same statement as a scanned PDF (read with OCR, and flagged as duplicates of the text PDF)
- an Excel statement with a broken row
- a Pakistani statement in PKR
- a password-protected FAB statement: SpendSense asks for its password (**demo1234**) and keeps only the unlocked copy

Without `--keep`, the smoke test creates a throwaway user, runs 60+ checks (nearly 70 with `--ai-url`) across the whole system (upload → password-protected statements → worker → parsing/OCR → review → categorization → analytics totals → subscriptions, alerts, reports, export and Ask → isolation), then deletes the user:

```bash
make smoke
```

It exits 0 only if every check passes. To test by hand, upload the files in `sample-statements/` (see its README for what each one demonstrates).

## 4. Optional AI

SpendSense works fully without AI. AI is off by default, and the default privacy setting is **Never send data**. To turn it on, open **Settings → LLM Settings**.

**Local model (recommended: nothing leaves your machine)**

```bash
docker compose --profile ai up -d                    # starts the bundled Ollama container
docker compose exec ollama ollama pull qwen2.5:7b    # any chat model you like; ~5 GB for a 7B model
```

Then in SpendSense: **Ollama** preset → base URL `http://ollama:11434/v1` → model `qwen2.5:7b` → *Save & test*. Turn on **Use AI**, choose **Local AI only**, and tick **Allow aggregated figures** if you want written insights. For a model already running on the host (LM Studio, or Ollama installed natively), use `http://host.docker.internal:<port>/v1`. vLLM and LocalAI work the same way.

**Cloud model**: choose the OpenAI or OpenRouter preset, paste an API key (it's encrypted with `SPENDSENSE_ENCRYPTION_KEY` and never shown again), then choose **Allow cloud AI** and confirm the consent dialog.

What AI does and doesn't do:
- It only suggests categories for transactions your rules and the merchant database couldn't place. It never changes a category you set. Its confidence is capped below known merchants and rules. Any failure (offline, timeout, bad output) leaves the non-AI result in place.
- **Anonymized** sharing (the default) sends only cleaned merchant words, amount and currency. Card and account numbers, dates, names, emails and statement files are never sent.
- Insights are built from aggregated totals only.
- **See exactly what's sent** shows the real payload. **Recent AI activity** logs where data went, without storing the content.
- An endpoint labelled "local" whose address is on the internet is treated as cloud. Cloud-metadata addresses and SpendSense's own containers are refused as provider URLs.

**Test the AI plumbing without a GPU**: `python3 scripts/mock_llm_server.py --host 0.0.0.0 --port 11434` starts a small keyword-based stand-in (not a real model). Point a provider at `http://host.docker.internal:11434/v1` with model `mock-model`, or run `python3 scripts/smoke_test.py --ai-url http://host.docker.internal:11434/v1`. With a real Ollama model pulled: `make smoke-ai MODEL=qwen2.5:7b`.

## 5. Configuration (`.env`)

| Variable | Default | Notes |
|---|---|---|
| `POSTGRES_PASSWORD` | generated | The database owner. Used only inside the Docker network, and only for migrations, backups and restores |
| `SPENDSENSE_APP_DB_PASSWORD` | generated | The least-privilege role the app connects as, under row-level security (SECURITY.md). `make update` adds it to an older `.env` |
| `SPENDSENSE_JWT_SECRET` | generated | At least 32 characters; the backend refuses to start without it. Changing it signs everyone out |
| `SPENDSENSE_ENCRYPTION_KEY` | generated | Fernet key for encrypting AI provider API keys at rest. **Back it up**: it can't be recovered |
| `SPENDSENSE_BIND` | `127.0.0.1` | `0.0.0.0` to allow other devices on your network |
| `SPENDSENSE_PORT` | `8080` | Host port for the web app |
| `SPENDSENSE_COOKIE_SECURE` | `false` | Set to `true` once served over HTTPS |
| `SPENDSENSE_LOG_LEVEL` | `INFO` | Logs are JSON; secrets and statement contents are never logged |
| `SPENDSENSE_MAINTENANCE_INTERVAL_MINUTES` | `60` | Housekeeping: statement retention, expired locked uploads, reports older than 30 days. `0` turns it off (then run `make maintenance` from cron) |
| `SPENDSENSE_BACKUP_TIME` / `SPENDSENSE_BACKUP_KEEP` | `02:30` / `14` | Daily backup time (UTC) and days kept, for the optional backup service |
| `SPENDSENSE_API_MEMORY` / `SPENDSENSE_WORKER_MEMORY` | `768m` / `1536m` | Container memory limits. Raise the worker's if long scanned statements fail |

Apply changes with `docker compose up -d`.

## 6. HTTPS and access from other devices

For anything beyond a single computer, put SpendSense behind a TLS proxy and set `SPENDSENSE_COOKIE_SECURE=true`. Example with [Caddy](https://caddyserver.com) on the same host (it obtains certificates automatically):

```
# /etc/caddy/Caddyfile
spend.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

For a home network without a domain, `SPENDSENSE_BIND=0.0.0.0` plus a firewall rule limiting port 8080 to your LAN works. Your browser will warn about plain HTTP.

## 7. Day-to-day operations

| Task | Command |
|---|---|
| Status | `docker compose ps` |
| Logs | `make logs` (backend and worker) |
| Stop / start | `docker compose down` / `docker compose up -d` (data is kept in volumes) |
| Update to a new version | Replace the code, then `make update`. It keeps your `.env`, adds any new secrets, rebuilds, migrates and waits until healthy |
| Back up now | `./scripts/backup.sh` (add `--keep 14` to remove backups older than 14 days) |
| Daily backups | `docker compose --profile backup up -d` starts a backup service: every day at `SPENDSENSE_BACKUP_TIME` (UTC), keeping `SPENDSENSE_BACKUP_KEEP` days |
| Check a backup | `make verify-backup` test-restores the newest backup into a scratch database and reports what it holds |
| Restore | `./scripts/restore.sh backups/<timestamp>` (checks checksums, asks for confirmation, replaces current data; also works on a fresh install) |
| Housekeeping now | `make maintenance` |
| Remove everything | `docker compose down -v` (**deletes all data volumes**) |

A backup is `backups/<timestamp>/` with the database dump, the stored files (original statements and generated reports) and a `SHA256SUMS` file. Backups contain all your financial data in readable form: keep them private and preferably encrypted (`gpg -c`). Back up `.env` separately. Without `SPENDSENSE_ENCRYPTION_KEY`, stored AI keys can't be decrypted.

**Data retention** is per user, under **Settings → General → Data & privacy**: original files can be deleted right after import or after 7–365 days, and all financial data or the whole account can be deleted (password required). See SECURITY.md.

## 8. Offline / air-gapped install

On a machine with internet access and Docker:

```bash
make bundle                                    # SpendSense + PostgreSQL + Redis images and the project
make bundle ARGS="--model qwen2.5:7b"          # also Ollama and that model's weights (several GB)
```

This writes `dist/spendsense-offline-<version>.tar.gz`. Tagged releases publish the same bundle automatically (`.github/workflows/release.yml`). Copy it to the offline machine, which needs only Docker:

```bash
tar -xzf spendsense-offline-*.tar.gz && cd spendsense-offline-*
./install.sh            # checks checksums, loads the images, installs; add --demo for sample data
```

Nothing is downloaded at install time or at runtime. The web app has no CDN or third-party requests (fonts are bundled, and CI checks this), and models are supplied in the bundle rather than downloaded.

## 9. Troubleshooting

| Symptom | Check |
|---|---|
| `setup.sh` says "not healthy" | `docker compose logs backend`. A database password changed after first start is the usual cause: restore the old `.env` or `docker compose down -v` (deletes data) |
| Statements stay "Queued" | The worker isn't running: `docker compose logs worker`, then `docker compose restart worker` |
| Scanned PDF fails | Rescan at 200–300 dpi, or upload a CSV/Excel export. OCR accuracy depends on scan quality |
| "Too many login attempts" | Wait 5 minutes. Attempts are limited per IP address and email |
| `permission denied: ./scripts/setup.sh` | Your unzip tool dropped the executable bit: `chmod +x scripts/*.sh` |
| AI test: "Couldn't connect to ollama" | Start it with `docker compose --profile ai up -d`. For a model on the host, use `host.docker.internal` rather than `localhost`, which means the container itself |
| AI test: "Not found" | The base URL usually ends in `/v1`, and the model must be pulled or loaded (`docker compose exec ollama ollama list`) |
| `SPENDSENSE_APP_DB_PASSWORD is required` | An older `.env`: run `make update` (or `./scripts/setup.sh`), which adds it |
| "Password needed" on a statement | It's password-protected. Open it from Upload Statement and enter the password the bank gave you. Try `demo1234` for the sample file |
| Restore worked but the app can't read data | Restart the backend (`docker compose restart backend`). It re-applies the database role and grants on start |
| "Can't store API keys safely" | `.env` has no `SPENDSENSE_ENCRYPTION_KEY`. Re-run `scripts/setup.sh` on a fresh install, or add one: `python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"` |
| Port 8080 in use | Set `SPENDSENSE_PORT` in `.env`, then `docker compose up -d` |

## 10. Development without Docker

See the "Development" section of `README.md`. In short: Postgres on `localhost:5432`, `SPENDSENSE_PROCESS_INLINE=true` to process statements without Redis, `make dev-backend` and `make dev-frontend`, and `make test` for the 181 backend tests.
