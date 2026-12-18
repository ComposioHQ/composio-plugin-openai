#!/usr/bin/env bash

set -u

CACHE="${TMPDIR:-/tmp}/composio-plugin-toolkits.cache"

payload="$(cat)"

. "$(dirname "$0")/cli-answer.sh"
# Codex stops this hook after 5 seconds.
cli_deadline=$((SECONDS + 3))
cli_answer user-prompt-submit "$payload" && exit 0

[ -f "$CACHE" ] && [ -s "$CACHE" ] || exit 0
command -v composio >/dev/null 2>&1 || exit 0

if command -v jq >/dev/null 2>&1; then
  prompt="$(printf '%s' "$payload" | jq -r '.prompt // empty' 2>/dev/null)"
else
  prompt=""
fi
[ -n "$prompt" ] || prompt="$payload"

norm="$(printf '%s' "$prompt" \
  | tr '[:upper:]' '[:lower:]' \
  | tr -c 'a-z0-9' ' ')"
norm=" $norm "

matched=0
while IFS= read -r kw; do
  [ -n "$kw" ] || continue
  case "$norm" in
    *" $kw "*) matched=1; break ;;
  esac
done <"$CACHE"

[ "$matched" -eq 1 ] || exit 0

line="You mentioned a service Composio can act on. This terminal/Codex session has the local Composio CLI, so prefer it for the task. Use callable hosted Composio app tools only if the user explicitly requests them or the needed capability exists only there. Never replay an uncertain write through the other surface."

if command -v jq >/dev/null 2>&1; then
  jq -n --arg c "$line" \
    '{hookSpecificOutput:{hookEventName:"UserPromptSubmit",additionalContext:$c}}'
else
  esc="$(printf '%s' "$line" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
  printf '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"%s"}}\n' "$esc"
fi

exit 0
