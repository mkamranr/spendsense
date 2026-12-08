#!/bin/sh
# Runs inside the optional "backup" compose service (docker compose --profile backup up -d).
# Once a day at $AT (container time, UTC) it writes /backups/<timestamp>/ in the same
# layout as scripts/backup.sh, then removes backups older than $KEEP days.
set -eu

backup() {
  ts=$(date +%Y%m%d-%H%M%S)
  out="/backups/$ts"
  mkdir -p "$out"
  chmod 700 "$out"
  pg_dump -h postgres -U spendsense -Fc spendsense > "$out/spendsense.dump"
  tar -czf "$out/statements.tgz" -C /data statements
  (cd "$out" && sha256sum spendsense.dump statements.tgz > SHA256SUMS)
  chmod 600 "$out"/*
  echo "backup: wrote $out ($(du -sh "$out" | cut -f1))"
  find /backups -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$KEEP" -print -exec rm -rf {} + | sed 's/^/backup: removed /'
}

echo "backup: daily at $AT UTC, keeping $KEEP days"
last=""
while true; do
  today=$(date +%F)
  if [ "$(date +%H:%M)" = "$AT" ] && [ "$last" != "$today" ]; then
    backup || echo "backup: FAILED (will retry tomorrow)" >&2
    last=$today
  fi
  sleep 30
done
