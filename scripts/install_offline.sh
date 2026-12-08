#!/usr/bin/env bash
# Install from an offline bundle (made by scripts/make_offline_bundle.sh). No internet needed.
#   ./install.sh            # or ./install.sh --demo to load sample statements
set -euo pipefail
cd "$(dirname "$0")"
say() { printf '\033[1;35m▸\033[0m %s\n' "$*"; }

say "Checking the bundle"
sha256sum -c --quiet SHA256SUMS
say "Loading images"
gunzip -c images.tar.gz | docker load
if [[ -f ollama-models.tar.gz ]]; then
  say "Installing model $(cat MODEL 2>/dev/null) for local AI"
  docker volume create spendsense_ollama >/dev/null
  docker run --rm --entrypoint tar -v spendsense_ollama:/root/.ollama -v "$(pwd):/bundle:ro" ollama/ollama:latest \
    -xzf /bundle/ollama-models.tar.gz -C /root/.ollama
fi
chmod +x scripts/*.sh
./scripts/setup.sh --no-build "$@"
if docker image inspect ollama/ollama:latest >/dev/null 2>&1; then
  echo "Local AI: docker compose --profile ai up -d   then Settings → LLM Settings → Ollama (http://ollama:11434/v1)"
fi
