#!/bin/bash
set -euo pipefail

bin=$HOME/.local/bin/omarchy-auto-update
program=$HOME/.local/share/omarchy-auto-update/omarchy-auto-update
plugin=sumoward.auto-update

if [[ -x $program ]]; then
  "$program" timer uninstall || true
fi

if [[ -L $bin && $(readlink -- "$bin") == "$program" ]]; then
  rm -f -- "$bin" "$program"
  rmdir -- "${program%/*}" 2>/dev/null || true
fi

if [[ -e $HOME/.config/omarchy/plugins/$plugin ]]; then
  omarchy plugin remove "$plugin" --yes
fi

printf 'Removed Omarchy Auto Update. Config (~/.config/omarchy/auto-update.json) and run logs (~/.local/state/omarchy-auto-update/history.jsonl) were preserved.\n'
