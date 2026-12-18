# Sourced by the hook scripts. The Composio CLI owns the hook logic, so a hook runs
# `composio internal hook <event>` and prints what it prints. COMPOSIO_HOOK_TRANSPORT=plugin tells
# the CLI that this plugin runs it, so the CLI answers even while the plugin is enabled and prints
# {} when it has nothing to add. It is an environment variable because older CLIs exit non-zero on
# a flag they do not know. A CLI that prints nothing (an older one stands by while this plugin is
# enabled), fails, outlives the deadline, or is missing leaves the hook to answer on its own.
#
# The host drops a hook's output once the hook outlives its time limit, so every CLI call a hook
# makes, its fallback's included, stops at one deadline. Each hook sets cli_deadline, a value of
# $SECONDS, early enough to print its own answer before the host's limit.

# cli_run <command...>: runs the command until it exits or the deadline passes. Prints its output
# and succeeds if it exits 0 in time, or prints nothing and fails. The command runs in its own
# process group, so stopping it at the deadline also stops what it started.
cli_run() (
  limit=$((cli_deadline - SECONDS))
  [ "$limit" -gt 0 ] || exit 1
  out="$(mktemp "${TMPDIR:-/tmp}/composio-hook.XXXXXX" 2>/dev/null)" || exit 1
  # The command's errors go to fd 3. Bash's notices about the jobs stopped here go nowhere.
  exec 3>&2 2>/dev/null
  set -m
  "$@" <&0 >"$out" 2>&3 3>&- &
  pid=$!
  { sleep "$limit"; kill -9 -- "-$pid"; } >/dev/null 3>&- </dev/null &
  watchdog=$!
  set +m
  wait "$pid"
  status=$?
  # A group kill can miss a process forked at that moment, so each group the deadline stops gets
  # a second kill once its leader is gone.
  kill -9 -- "-$watchdog"
  wait "$watchdog"
  kill -9 -- "-$watchdog"
  [ "$status" -gt 128 ] && kill -9 -- "-$pid"
  [ "$status" -eq 0 ] && cat "$out"
  rm -f "$out"
  [ "$status" -eq 0 ]
)

# cli_answer <event> <payload>: prints the CLI's answer and succeeds, or prints nothing and fails.
cli_answer() {
  local answer
  command -v composio >/dev/null 2>&1 || return 1
  answer="$(COMPOSIO_HOOK_TRANSPORT=plugin cli_run composio internal hook "$1" --host codex \
    <<<"$2" 2>/dev/null)" || return 1
  [ -n "$answer" ] || return 1
  printf '%s\n' "$answer"
}
