#!/usr/bin/env bash
# Back up the database and stored files (original statements, generated reports).
#   ./scripts/backup.sh                      # writes backups/<timestamp>/
#   ./scripts/backup.sh --keep 14            # ...and removes backups older than 14 days
#   ./scripts/backup.sh --verify backups/X   # test-restore X into a scratch database
set -euo pipefail
cd "$(dirname "$0")/.."

verify() {
  local dir="$1"
  [[ -f "$dir/spendsense.dump" ]] || { echo "No spendsense.dump in $dir" >&2; exit 1; }
  if [[ -f "$dir/SHA256SUMS" ]]; then
    (cd "$dir" && sha256sum -c --quiet SHA256SUMS) && echo "✓ checksums match"
  fi
  [[ ! -f "$dir/statements.tgz" ]] || { tar -tzf "$dir/statements.tgz" >/dev/null && echo "✓ file archive is readable ($(tar -tzf "$dir/statements.tgz" | grep -c '\.[a-z]*$' || true) files)"; }
  docker compose exec -T postgres sh -c 'dropdb -U spendsense --if-exists spendsense_verify && createdb -U spendsense spendsense_verify'
  docker compose exec -T postgres pg_restore -U spendsense -d spendsense_verify --no-owner --no-privileges --exit-on-error < "$dir/spendsense.dump"
  docker compose exec -T postgres psql -U spendsense -d spendsense_verify -Atc \
    "SELECT '✓ restored: ' || (SELECT count(*) FROM users) || ' users, ' || (SELECT count(*) FROM statements) || ' statements, ' || (SELECT count(*) FROM transactions) || ' transactions'"
  docker compose exec -T postgres dropdb -U spendsense spendsense_verify
  echo "Backup $dir restores cleanly."
}

keep=""
case "${1:-}" in
  --verify) verify "${2:?usage: backup.sh --verify backups/<timestamp>}"; exit 0 ;;
  --keep) keep="${2:?usage: backup.sh --keep <days>}" ;;
  "") ;;
  *) echo "usage: backup.sh [--keep DAYS | --verify DIR]" >&2; exit 2 ;;
esac

ts=$(date +%Y%m%d-%H%M%S)
out="backups/$ts"
mkdir -p "$out"
chmod 700 "$out"
docker compose exec -T postgres pg_dump -U spendsense -Fc spendsense > "$out/spendsense.dump"
# Stream through stdout: the container user (uid 10001) can't write into the host's private backup dir.
docker compose run --rm --no-deps -T --entrypoint tar backend -czf - -C /data statements > "$out/statements.tgz"
(cd "$out" && sha256sum spendsense.dump statements.tgz > SHA256SUMS)
chmod 600 "$out"/*
echo "Backup written to $out (contains financial data: keep it private, and keep .env with it)."
if [[ -n "$keep" ]]; then
  find backups -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$keep" -print -exec rm -rf {} +
fi
