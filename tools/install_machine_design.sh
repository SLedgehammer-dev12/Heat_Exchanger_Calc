#!/usr/bin/env bash
# Installs the machine-design skill for Antigravity/OpenCode (.agents) and Claude Code (.claude).
# It is downloaded, not committed: upstream has no license and this repository is public.
set -euo pipefail

commit=4d889d12f011b3db8addf47a53f2d8a880239b15 # v1.0.0
root="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

git -c advice.detachedHead=false clone -q --depth 1 --branch v1.0.0 \
  https://github.com/arminkhaleghirod/machine-design "$tmp/src"
if [ "$(git -C "$tmp/src" rev-parse HEAD)" != "$commit" ]; then
  echo "v1.0.0 no longer points at the reviewed commit; nothing installed." >&2
  exit 1
fi

for dir in .agents .claude; do
  mkdir -p "$root/$dir/skills"
  rm -rf "$root/$dir/skills/machine-design"
  cp -R "$tmp/src/skills/machine-design" "$root/$dir/skills/"
  echo "installed: $dir/skills/machine-design"
done
