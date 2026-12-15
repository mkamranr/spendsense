#!/usr/bin/env bash
# Restore a backup made by backup.sh or the backup service:  ./scripts/restore.sh backups/<timestamp>
# Works on a fresh install too: the app role and its grants are re-applied on start.
set -euo pipefail
cd "$(dirname "$0")/.."
src="${1:?usage: restore.sh backups/<timestamp>}"
[[ -f "$src/spendsense.dump" ]] || { echo "No spendsense.dump in $src"; exit 1; }
if [[ -f "$src/SHA256SUMS" ]]; then
  (cd "$src" && sha256sum -c --quiet SHA256SUMS) || { echo "Checksums don't match: the backup is damaged." >&2; exit 1; }
fi
read -r -p "This REPLACES all current SpendSense data. Type RESTORE to continue: " ok
[[ "$ok" == "RESTORE" ]] || exit 1
docker compose up -d postgres
docker compose stop nginx backend worker
docker compose exec -T postgres pg_restore -U spendsense -d spendsense --clean --if-exists --no-owner --no-privileges < "$src/spendsense.dump"
if [[ -f "$src/statements.tgz" ]]; then
  # Stream through stdin: the container user (uid 10001) can't read the host's private backup files.
  docker compose run --rm --no-deps -T --entrypoint sh backend \
    -c 'rm -rf /data/statements/* && tar -xzf - -C /data' < "$src/statements.tgz"
fi
docker compose up -d   # the backend re-applies migrations, the app role and its grants
echo "Restored from $src."
