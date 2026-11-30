#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

MSG="${1:-sync: atualizacao sysbrief $(date '+%Y-%m-%d %H:%M')}"

if [ -z "$(git status --porcelain)" ]; then
  echo "Nenhuma alteracao pendente para commitar."
  git push -u origin main
  exit 0
fi

git add -A
git commit -m "$MSG"
git push -u origin main
