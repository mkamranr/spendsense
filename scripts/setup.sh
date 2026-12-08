#!/usr/bin/env bash
# One-command install: generate secrets, build, start, wait until healthy.
#   ./scripts/setup.sh            # first install (or re-run safely: existing .env is kept)
#   ./scripts/setup.sh --demo     # also load sample statements into a demo account
#   ./scripts/setup.sh --no-build # use images loaded from the offline bundle (no internet)
set -euo pipefail
cd "$(dirname "$0")/.."

say()  { printf '\033[1;35m▸\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || fail "Docker is not installed: https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is required (the 'docker compose' command)."
docker info >/dev/null 2>&1 || fail "Docker is installed but not running (or you need sudo / the docker group)."

rand() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c "$1"; }
fernet() { head -c 32 /dev/urandom | base64 | tr '+/' '-_'; }

if [[ ! -f .env ]]; then
  say "Creating .env with freshly generated secrets"
  cp .env.example .env
  sed -i.bak \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 32)|" \
    -e "s|^SPENDSENSE_APP_DB_PASSWORD=.*|SPENDSENSE_APP_DB_PASSWORD=$(rand 32)|" \
    -e "s|^SPENDSENSE_JWT_SECRET=.*|SPENDSENSE_JWT_SECRET=$(rand 64)|" \
    -e "s|^SPENDSENSE_ENCRYPTION_KEY=.*|SPENDSENSE_ENCRYPTION_KEY=$(fernet)|" .env
  rm -f .env.bak
  chmod 600 .env
else
  say "Keeping existing .env"
  # Upgrades: add secrets introduced by newer versions without touching existing ones.
  if ! grep -q '^SPENDSENSE_APP_DB_PASSWORD=.' .env; then
    say "Adding a password for the least-privilege database role (new in this version)"
    sed -i.bak '/^SPENDSENSE_APP_DB_PASSWORD=/d' .env && rm -f .env.bak
    printf '\n# Least-privilege database role the app connects as (row-level security)\nSPENDSENSE_APP_DB_PASSWORD=%s\n' "$(rand 32)" >> .env
  fi
fi

# shellcheck disable=SC1091
set -a; source .env; set +a
PORT="${SPENDSENSE_PORT:-8080}"
URL="http://localhost:${PORT}"

DEMO=false; BUILD=true
for arg in "$@"; do
  case "$arg" in
    --demo) DEMO=true ;;
    --no-build) BUILD=false ;;
    *) fail "Unknown option $arg (use --demo and/or --no-build)" ;;
  esac
done

if [[ "$BUILD" == false ]]; then
  say "Starting containers from the loaded images (offline install)"
  docker compose up -d --no-build
else
  say "Building and starting containers (first build takes a few minutes)"
  docker compose up -d --build
fi

say "Waiting for SpendSense to become healthy"
for i in $(seq 1 90); do
  if curl -fsS "${URL}/api/health" >/dev/null 2>&1; then
    printf '\033[1;32m✓ SpendSense is running at %s\033[0m\n' "$URL"
    if [[ "$DEMO" == true ]]; then
      say "Loading sample statements into a demo account"
      python3 scripts/smoke_test.py --url "$URL" --keep
    fi
    exit 0
  fi
  sleep 2
done
docker compose ps
fail "Not healthy after 3 minutes. Check: docker compose logs backend"
