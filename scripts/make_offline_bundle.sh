#!/usr/bin/env bash
# Build an installation bundle for a machine with no internet access (spec §20.2, Mode D).
#   ./scripts/make_offline_bundle.sh                         # SpendSense, PostgreSQL, Redis
#   ./scripts/make_offline_bundle.sh --with-ollama           # + the Ollama image for local AI
#   ./scripts/make_offline_bundle.sh --model qwen2.5:7b      # + Ollama and that model's weights
# Run it on a connected machine with Docker. Output: dist/spendsense-offline-<version>.tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."

say() { printf '\033[1;35m▸\033[0m %s\n' "$*"; }
with_ollama=false; model=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-ollama) with_ollama=true ;;
    --model) model="${2:?--model needs a name, e.g. qwen2.5:7b}"; with_ollama=true; shift ;;
    *) echo "usage: make_offline_bundle.sh [--with-ollama] [--model NAME]" >&2; exit 2 ;;
  esac
  shift
done

version=$(git describe --tags --always 2>/dev/null || date +%Y%m%d)
name="spendsense-offline-$version"
out="dist/$name"
rm -rf "$out" && mkdir -p "$out"

say "Building SpendSense images"
docker compose build
images=(spendsense-backend:local spendsense-web:local postgres:16-alpine redis:7-alpine)
docker pull -q postgres:16-alpine && docker pull -q redis:7-alpine
if $with_ollama; then docker pull -q ollama/ollama:latest; images+=(ollama/ollama:latest); fi

say "Saving images (${images[*]})"
docker save "${images[@]}" | gzip > "$out/images.tar.gz"

if [[ -n "$model" ]]; then
  say "Downloading model $model (models are large; this can take a while)"
  mkdir -p "$out/.ollama"
  docker rm -f spendsense-bundle-ollama >/dev/null 2>&1 || true
  docker run -d --name spendsense-bundle-ollama -v "$(pwd)/$out/.ollama:/root/.ollama" ollama/ollama:latest >/dev/null
  sleep 3
  docker exec spendsense-bundle-ollama ollama pull "$model"
  docker rm -f spendsense-bundle-ollama >/dev/null
  tar -czf "$out/ollama-models.tar.gz" -C "$out/.ollama" .
  rm -rf "$out/.ollama"
  echo "$model" > "$out/MODEL"
fi

say "Copying the project (source included: nothing is fetched at install time)"
tar -cf - --exclude=node_modules --exclude=.venv --exclude=dist --exclude=__pycache__ --exclude=.pytest_cache \
  --exclude=data --exclude=backups --exclude=.env --exclude=.git . | tar -xf - -C "$out"
cp scripts/install_offline.sh "$out/install.sh"
(cd "$out" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)

say "Packing"
tar -czf "dist/$name.tar.gz" -C dist "$name"
rm -rf "$out"
printf '\033[1;32m✓ dist/%s.tar.gz (%s)\033[0m\n' "$name" "$(du -h "dist/$name.tar.gz" | cut -f1)"
echo "On the offline machine:  tar -xzf $name.tar.gz && cd $name && ./install.sh"
