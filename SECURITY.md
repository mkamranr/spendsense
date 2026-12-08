# SpendSense security

SpendSense holds credit card statements, which are among the most sensitive documents a person has. This page covers what it protects against, how, what the Phase 7 security review found, and what's still up to whoever runs it.

## What it protects against

| Threat | Main defenses |
|---|---|
| Another user on the same server reading your data | User identity comes only from the signed access token, and every query filters by it. **PostgreSQL row-level security** is a second layer: the app connects as a role that can't see other users' rows even if a query forgets to filter |
| Someone on the network | HTTPS behind a TLS proxy (DEPLOY.md §6), `Secure`/`HttpOnly`/`SameSite=Strict` refresh cookie, access token kept in memory only, and a web UI that listens on 127.0.0.1 by default |
| Password guessing | Argon2id hashes. Login is limited per IP and email in the app, and nginx throttles login, registration and statement-unlock requests per IP |
| A malicious statement file | The real type is detected from the bytes, not the extension. Size, page, row and unpacked-size limits apply; zip-slip names are rejected; OCR renders within a fixed pixel budget. Parsing runs in a worker with time, memory and process limits |
| Transaction descriptions written to manipulate an AI (prompt injection) | Descriptions are passed to the model as data, the model has no tools, output is validated against allow-lists, and the assistant can only run fixed analytics functions (never SQL) |
| Leaking data to an AI provider | AI is off by default with "never send data". Data is anonymized by default, cloud use needs explicit consent, and a preview shows exactly what would be sent. Metadata and internal addresses are refused as provider URLs |
| Leaked secrets | AI API keys are Fernet-encrypted at rest and write-only through the API. Logs redact credential fields and never contain statement content. Statement passwords are never stored at all (below) |
| A browser rendering a stored file as a web page | Original files are served with `nosniff`, an exact content type and `Content-Security-Policy: sandbox`. The app sets a strict CSP with no third-party origins |
| Cached financial data | API responses carry `Cache-Control: no-store` |
| Lost data | Daily backups (optional service) with checksums, a test-restore command, and a restore that works on a fresh server |

## Password-protected statements

Banks usually email statements as password-protected PDFs, and sometimes Excel files.

1. On upload, SpendSense checks whether the file needs a password. If it does, the file is stored exactly as received (still encrypted) with the status **Password needed**, and nothing is read from it.
2. The web app asks for the password right away, or later from the statement list. The password goes to `POST /api/v1/statements/{id}/unlock`, is used once in memory to decrypt the file, and is then discarded.
3. The unlocked copy **replaces** the encrypted file and processing starts. You aren't asked again, for example when re-processing.
4. Files protected only against printing or copying (an "owner password") open without asking, and are stored as a clean copy.

The password is never written to the database, the audit log, application logs, files, the task queue or browser storage. Validation errors don't echo it back. A test searches every table, every stored file and all log output for the password after an unlock. Wrong passwords are limited to 10 per statement per 10 minutes. A protected upload that's never unlocked is deleted after 7 days.

**Trade-off:** the stored copy is no longer password-protected, which is what lets SpendSense re-process it without asking you again. If you'd rather not keep it, set **Settings → General → Original statement files** to *Delete right after import*. The extracted transactions are kept either way. Use disk encryption on the server (below).

## Row-level security

Migration `0008` creates the `spendsense_app` role. It can read and write data but can't change the schema, truncate tables or bypass security policies. The owner role is used only for migrations, and `app.db_roles` gives `spendsense_app` its password and grants each time the API starts. Every table that holds user data has a policy:

```sql
USING (app_scope_allows(user_id)) WITH CHECK (app_scope_allows(user_id))
```

Each database transaction carries `app.user_id`, set from the signed-in user. Login, registration, background jobs and housekeeping use the explicit value `system`. **With no value set, nothing per-user is visible**, so a code path that forgets to scope fails safely instead of leaking. Built-in merchants are readable by everyone, but only `system` can change them. The whole test suite runs as `spendsense_app`.

What this does not do: if an attacker could run arbitrary SQL as the app role, they could also set `app.user_id`. RLS protects against application mistakes. SQL injection is prevented separately: all queries use bound parameters through SQLAlchemy, and the assistant never writes SQL.

## Data retention and deletion (spec §17.4)

All of these are in **Settings → General → Data & privacy**. Deleting data or the account asks for your password.

| You can | What happens |
|---|---|
| Delete a statement's original file | The file goes; extracted transactions stay |
| Delete a statement | The file and all its transactions go |
| Set automatic retention | Original files are deleted right after import, or after 7, 30, 90, 180 or 365 days. This applies to existing statements immediately |
| Delete all financial data | Statements, files, transactions, cards, subscriptions, alerts, reports, AI insights and learned merchant names go. Your account, categories, rules and settings stay |
| Delete your account | Everything, including every stored file |

Housekeeping runs hourly inside the API, protected by a lock so only one run happens at a time. It applies retention, deletes protected uploads that were never unlocked (after 7 days) and generated reports (after 30 days), and prunes old login tokens. To run it from cron instead, set `SPENDSENSE_MAINTENANCE_INTERVAL_MINUTES=0` and run `docker compose exec backend python -m app.maintenance`.

## Phase 7 security review: findings and fixes

| # | Finding | Fix |
|---|---|---|
| 1 | The app connected to PostgreSQL as the owner (a superuser in the Docker image), so a missing `user_id` filter would have exposed other users' data | Least-privilege role plus row-level security on every user table, with a test that fails if a new user table has no policy |
| 2 | Deleting an account removed the database rows but left the statement files on disk | Account deletion and "delete all financial data" remove the user's storage folder, and tests check the disk |
| 3 | Account deletion needed only an access token | Deleting data or the account now requires your current password |
| 4 | Password-protected statements couldn't be imported at all | The unlock flow above, with tests that the password is never stored |
| 5 | OCR rendered every page at 300 dpi, so a PDF with a huge page size could use gigabytes of memory | The pixel budget is capped at 12 MP per page, and the worker has a memory limit |
| 6 | API responses could be cached by browsers and proxies | `Cache-Control: no-store` and `nosniff` on every API response |
| 7 | Original files are shown inline in the browser, so a crafted file could in principle run as active content | `Content-Security-Policy: sandbox` on file responses |
| 8 | Containers ran with Docker's default capabilities and no resource limits | `no-new-privileges`, all capabilities dropped for the backend and worker, and memory and process limits |
| 9 | A backup restored onto a fresh server would have lost the database role's grants | The restore skips ownership and privileges, and the API re-applies the role and grants on start. `backup.sh --verify` test-restores a backup, and CI runs backup → verify → restore |
| 10 | Credential endpoints relied only on the in-process rate limiter | nginx throttling per IP as well |

Covered by `tests/test_security.py` (every route requires auth, no route reaches another user's records, RLS isolation at the SQL level, privilege limits, malicious uploads, filename traversal, SQL injection, cache headers), `tests/test_protected.py` and `tests/test_retention.py`.

## Known limitations

- **Encryption at rest.** The database and stored files aren't encrypted by SpendSense itself. Use full-disk encryption on the server (LUKS, FileVault, BitLocker) and keep backups encrypted. For example: `gpg -c --cipher-algo AES256 backup.tar`.
- **Backups contain everything.** Keep `backups/` and `.env` private and off shared drives. Without `SPENDSENSE_ENCRYPTION_KEY`, stored AI keys can't be decrypted.
- **One API instance.** The login and unlock limiters live in memory. That's correct for the single-server deployment, but they would need Redis if the API were ever scaled out.
- **No multi-factor authentication yet.** The spec lists it for a future release.
- **Open registration.** Anyone who can reach the server can create an account. Keep it on localhost or a private network, or behind your proxy's authentication.

## Operator checklist

- [ ] Serve over HTTPS and set `SPENDSENSE_COOKIE_SECURE=true` (DEPLOY.md §6)
- [ ] Keep `SPENDSENSE_BIND=127.0.0.1` unless other devices need access, and then firewall it to your LAN
- [ ] Use full-disk encryption on the server
- [ ] Turn on daily backups (`docker compose --profile backup up -d`), store them encrypted, and run `make verify-backup` now and then
- [ ] Back up `.env` separately and securely
- [ ] Update regularly (`make update`)

## Reporting a vulnerability

Please report security issues privately, through the repository's **Security → Report a vulnerability** page (GitHub private vulnerability reporting), rather than in a public issue. Include steps to reproduce, and avoid real statements or personal data in the report.
