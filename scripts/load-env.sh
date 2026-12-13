#!/usr/bin/env bash
# Safe .env loader. Source it, then call: load_env /path/to/.env
# Reads KEY=VALUE lines literally: no shell evaluation, so spaces, <placeholders>, $ and ; are plain data.
# Rules: one assignment per line; comments only on their own line (an inline "# ..." stays in the value);
# matching surrounding quotes are stripped; variables already set in the environment are not overridden
# (same behaviour as fastcall_common.load_env in Python).
load_env() {
  local file="$1" line key val
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*|[[:space:]]*'#'*) continue ;; esac
    if [[ ! "$line" =~ ^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      echo "load_env: ignoring malformed line in $file" >&2
      continue
    fi
    key="${BASH_REMATCH[2]}"
    val="${BASH_REMATCH[3]}"
    if [[ "$val" =~ ^\"(.*)\"$ ]] || [[ "$val" =~ ^\'(.*)\'$ ]]; then val="${BASH_REMATCH[1]}"; fi
    [ -n "${!key+x}" ] && continue
    export "$key=$val"
  done < "$file"
}
