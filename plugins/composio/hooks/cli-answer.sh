# Sourced by the hook scripts. The Composio CLI owns the hook logic, so a hook runs
# `composio internal hook <event>` and prints what it prints. COMPOSIO_HOOK_TRANSPORT=plugin tells
# the CLI that this plugin runs it, so the CLI answers even while the plugin is enabled and prints
# {} when it has nothing to add. It is an environment variable because older CLIs exit non-zero on
# a flag they do not know. A CLI that prints nothing (an older one stands by while this plugin is
# enabled), fails, outlives the time limit, or is missing leaves the hook to answer on its own.

# cli_answer <event> <seconds> <payload>: prints the CLI's answer and succeeds, or prints nothing
# and fails.
cli_answer() {
  local out pid watchdog status
  command -v composio >/dev/null 2>&1 || return 1
  out="$(mktemp "${TMPDIR:-/tmp}/composio-hook.XXXXXX" 2>/dev/null)" || return 1
  COMPOSIO_HOOK_TRANSPORT=plugin composio internal hook "$1" --host codex \
    <<<"$3" >"$out" 2>/dev/null &
  pid=$!
  ( sleep "$2"; kill -9 "$pid" ) >/dev/null 2>&1 </dev/null &
  watchdog=$!
  wait "$pid"
  status=$?
  kill "$watchdog" 2>/dev/null
  if [ "$status" -eq 0 ] && [ -s "$out" ]; then
    cat "$out"
    rm -f "$out"
    return 0
  fi
  rm -f "$out"
  return 1
}
