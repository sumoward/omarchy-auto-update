#!/bin/bash
set -euo pipefail

root=$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")
config=${XDG_CONFIG_HOME:-$HOME/.config}
state=${XDG_STATE_HOME:-$HOME/.local/state}/omarchy-auto-update
bin=$HOME/.local/bin/omarchy-auto-update
program=$HOME/.local/share/omarchy-auto-update/omarchy-auto-update
plugin=sumoward.auto-update
mode=${1:-auto}

if [[ $mode == auto ]]; then
  if command -v omarchy-plugin-add >/dev/null || command -v omarchy >/dev/null; then
    mode=native
  else
    mode=cli
  fi
fi

if [[ $# -gt 1 || ( $mode != native && $mode != cli ) ]]; then
  echo 'Usage: ./install.sh [native|cli]' >&2
  exit 2
fi

if [[ ( -e $bin || -L $bin ) && $(readlink -- "$bin" || true) != "$program" ]]; then
  printf 'Refusing to overwrite %s\n' "$bin" >&2
  exit 1
fi

if [[ ( -e $program || -L $program ) && ! -L $bin ]]; then
  printf 'Refusing to overwrite %s\n' "$program" >&2
  exit 1
fi

mkdir -p -- "${bin%/*}" "${program%/*}" "$state" "$config/omarchy"
staged_program=$(mktemp -- "${program%/*}/.omarchy-auto-update.XXXXXX")
trap 'rm -f -- "$staged_program"' EXIT
install -m 0755 -- "$root/omarchy-auto-update" "$staged_program"
mv -fT -- "$staged_program" "$program"
trap - EXIT
if [[ ! -L $bin ]]; then
  ln -s -- "$program" "$bin"
fi

if [[ $mode == native ]]; then
  if [[ -e $HOME/.config/omarchy/plugins/$plugin ]]; then
    omarchy plugin enable "$plugin"
  else
    omarchy plugin add "$root" --enable --yes
  fi
fi

printf 'Installed Omarchy Auto Update (%s). Run %s --help for commands.\n' "$mode" "$bin"
printf 'To enable scheduled checks, run: %s timer install --enable\n' "$bin"
