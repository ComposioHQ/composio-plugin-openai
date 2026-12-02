"""The SessionStart hook records agent compactions for the Composio CLI.

The file contract is "Agent compaction state" in the CLI README
(ComposioHQ/composio, ts/packages/cli/README.md).
"""
import json
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "composio" / "hooks" / "session-start.sh"

SESSION_ID = "113a59a3-036e-453b-91c0-7462d7e1019e"
OUTER_ID = "0b6c0ad6-5a51-4a1e-9b0e-1f0f6c0e2d11"
TOOLS = ("bash", "cat", "tr", "sed", "head", "date", "mkdir", "touch", "find", "rm", "dirname", "grep", "sort", "tail")


def _env(home, path, extra=None):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("COMPOSIO_AGENT_", "CLAUDE_", "CODEX_"))
    }
    env.update(HOME=str(home), TMPDIR=str(home), PATH=path)
    env.update(extra or {})
    return env


def _bin_without(home, excluded=()):
    """A PATH with only the tools the hook needs, so neither composio nor the
    host CLI runs, and jq only when asked."""
    bindir = pathlib.Path(home) / "toolbin"
    bindir.mkdir(exist_ok=True)
    for tool in TOOLS + ("jq",):
        target = shutil.which(tool)
        if tool in excluded or target is None or (bindir / tool).exists():
            continue
        (bindir / tool).symlink_to(target)
    return str(bindir)


def _compaction_file(home, session_id=SESSION_ID, host="codex"):
    return pathlib.Path(home) / ".composio" / "agent-compactions" / host / session_id


def _run(home, source, session_id=SESSION_ID, extra_env=None, excluded=()):
    env = _env(home, _bin_without(home, excluded), extra_env)
    payload = {"hook_event_name": "SessionStart", "source": source, "session_id": session_id}
    proc = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    # stdout stays the hook's JSON and nothing else.
    assert json.loads(proc.stdout)["hookSpecificOutput"]["hookEventName"] == "SessionStart"


class AgentCompactionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _subtest_home(self, excluded):
        """A home per subtest, so a tool linked for one run is not on PATH for
        the next, and no run sees files an earlier run created."""
        home = self.home / ("nojq" if "jq" in excluded else "jq")
        home.mkdir()
        return home

    def test_startup_creates_an_empty_owner_only_file(self):
        for excluded in ((), ("jq",)):
            with self.subTest(excluded=excluded):
                home = self._subtest_home(excluded)
                _run(home, "startup", excluded=excluded)
                file = _compaction_file(home)
                self.assertEqual("", file.read_text())
                self.assertEqual(0o700, stat.S_IMODE(file.parent.stat().st_mode))

    def test_each_compaction_appends_one_line_and_resume_keeps_them(self):
        for excluded in ((), ("jq",)):
            with self.subTest(excluded=excluded):
                home = self._subtest_home(excluded)
                for source in ("startup", "compact", "resume", "compact"):
                    _run(home, source, excluded=excluded)
                lines = _compaction_file(home).read_text().splitlines()
                self.assertEqual(2, len(lines))

    def test_an_inherited_pair_from_an_outer_claude_chat_wins(self):
        _run(
            self.home,
            "compact",
            extra_env={"COMPOSIO_AGENT_HOST": "claude", "COMPOSIO_AGENT_SESSION_ID": OUTER_ID},
        )
        outer = _compaction_file(self.home, OUTER_ID, host="claude")
        self.assertEqual(1, len(outer.read_text().splitlines()))
        self.assertFalse(_compaction_file(self.home).exists())

    def test_an_unsafe_session_id_records_nothing(self):
        for session_id in ("", "../escape", "a/b", "x" * 129, "abc\ndef"):
            with self.subTest(session_id=session_id):
                _run(self.home, "startup", session_id=session_id)
                root = self.home / ".composio" / "agent-compactions"
                self.assertFalse(root.exists() and any(p.is_file() for p in root.rglob("*")))

    def test_an_unknown_inherited_host_records_nothing(self):
        _run(
            self.home,
            "startup",
            extra_env={"COMPOSIO_AGENT_HOST": "../x", "COMPOSIO_AGENT_SESSION_ID": OUTER_ID},
        )
        self.assertFalse((self.home / ".composio" / "agent-compactions").exists())

    def test_startup_forgets_tasks_untouched_for_90_days(self):
        old = _compaction_file(self.home, "old-task")
        recent = _compaction_file(self.home, "recent-task")
        old.parent.mkdir(parents=True)
        old.write_text("")
        recent.write_text("")
        long_ago = time.time() - 100 * 86400
        os.utime(old, (long_ago, long_ago))
        _run(self.home, "startup")
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(_compaction_file(self.home).exists())

    def test_a_symlink_at_the_file_name_is_not_followed(self):
        target = self.home / "target"
        target.write_text("keep\n")
        file = _compaction_file(self.home)
        file.parent.mkdir(parents=True)
        file.symlink_to(target)
        _run(self.home, "compact")
        self.assertEqual("keep\n", target.read_text())

    def test_the_hook_exports_nothing(self):
        env_file = self.home / "claude-env"
        _run(self.home, "startup", extra_env={"CLAUDE_ENV_FILE": str(env_file)})
        self.assertFalse(env_file.exists())


if __name__ == "__main__":
    unittest.main()
