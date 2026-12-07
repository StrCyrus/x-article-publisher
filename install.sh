#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="$REPO_ROOT/skills/x-publisher"

TARGETS=(
  "$HOME/.agents/skills"
  "$HOME/.gemini/config/skills"
)
for extra in ".codex/skills" ".claude/skills"; do
  if [ -d "$HOME/$(dirname "$extra")" ]; then
    TARGETS+=("$HOME/$extra")
  fi
done

for root in "${TARGETS[@]}"; do
  mkdir -p "$root"
  dest="$root/x-publisher"
  if [ -L "$dest" ]; then
    rm -f "$dest"
  elif [ -e "$dest" ]; then
    mv "$dest" "${dest}.bak_$(date +%Y%m%d%H%M%S)"
  fi
  ln -s "$SKILL_SRC" "$dest"
  echo "[LINKED] x-publisher -> $dest"
done

echo "Installed x-publisher skill successfully!"
