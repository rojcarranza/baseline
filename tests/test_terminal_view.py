"""baseline check in a terminal: rows grouped by status, long messages wrapped under their row, the summary and next step set apart.

Intent source: issue #85, the owner's ask to make the check's terminal display organized and easy to read, from a
screenshot where a long crew-push message ran past the window into the next rows.
The sample has that screenshot's shape: the hook folder is not set, and an old gate push line and a profile
gate_command give crew-push a long message that wraps, as in the screenshot.
Piped output, which agents and the tests read, stays one line per rule; the exact reports in test_baseline.py own it.
"""
import os
import re
from unittest import mock

from baselinelib import report
from tests import test_baseline as base
from tests.fixtures import baseline, baseline_on_terminal, make, run

EXPECTED = base.EXPECTED / "terminal.check.txt"
COMPLIANCE = base.EXPECTED / "terminal.compliance.txt"
ESCAPE = re.compile("\x1b\\[[0-9;]*m")


class TerminalView(base.Sandbox):
    def sample(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        with open(work / "AGENTS.md", "a", newline="\n") as rules:
            rules.write("Push with `git push no-mistakes <branch>`, then open the pull request.\n")
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_bytes(b'{"gate_command": "no-mistakes"}\n')
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: push line")
        run(work, "git", "config", "--local", "--unset", "core.hooksPath")
        return work

    def test_rows_group_by_status_and_long_messages_wrap_under_their_row(self):
        work = self.sample()
        for env in ({"NO_COLOR": "1", "TERM": "xterm-256color"}, {"TERM": "dumb"}):
            with self.subTest(env=env):
                shown, status = baseline_on_terminal(work, "check", columns=80, env=env)
                self.assertEqual(shown, EXPECTED.read_text())
                self.assertEqual(status, 1)

    def test_compliance_shows_each_fix_under_its_row_and_the_figure_before_the_summary(self):
        shown, status = baseline_on_terminal(self.sample(), "compliance", columns=80, env={"NO_COLOR": "1", "TERM": "xterm-256color"})
        self.assertEqual(shown, COMPLIANCE.read_text())
        self.assertEqual(status, 1)

    def test_a_window_of_one_column_still_prints_the_report_and_breaks_the_next_step_at_words(self):
        """Intent: review finding F20, a window that reports no width must not make the view raise."""
        results = [(1, "one-rule-file", "gap", "AGENTS.md missing", [("apply", "write AGENTS.md")])]
        lines = report.grouped(results, "run baseline apply . to write what it can, then run baseline compliance . again", 1, False, True)
        self.assertEqual(lines[lines.index("summary: 0 pass, 1 gap, 0 warning, 0 not yet") + 1:], [
            "next: run baseline", "      apply . to", "      write what it", "      can, then run", "      baseline",
            "      compliance .", "      again"])

    def test_a_color_terminal_colors_each_group_and_sets_the_summary_and_next_step_apart(self):
        shown, status = baseline_on_terminal(self.sample(), "check", columns=80, env={"TERM": "xterm-256color"})
        self.assertEqual(ESCAPE.sub("", shown), EXPECTED.read_text())
        if os.name == "nt":  # a Windows console prints color codes as text, so baseline sends none there
            self.assertEqual(shown, EXPECTED.read_text())
            return
        self.assertEqual([line for line in shown.splitlines() if "\x1b" in line], [
            "\x1b[1;32mPASS (5)\x1b[0m",
            "\x1b[1;36mNOT YET (12)\x1b[0m",
            "\x1b[1;33mWARNING (1)\x1b[0m",
            "\x1b[1;31mGAP (3)\x1b[0m",
            "\x1b[1msummary:\x1b[0m \x1b[32m5 pass\x1b[0m, \x1b[31m3 gap\x1b[0m, \x1b[33m1 warning\x1b[0m, \x1b[36m12 not yet\x1b[0m",
            "\x1b[1mnext: run baseline apply . to write the missing pieces\x1b[0m",
        ])
        self.assertEqual(status, 1)


class WindowsColor(base.Sandbox):
    """Intent: a Windows console prints color codes as text, so baseline sends none there; the console harness
    shows a screen, which hides codes, so this owns the fact on every system."""

    def test_windows_gets_no_color_whatever_the_terminal_says(self):
        with mock.patch.object(report.os, "name", "nt"):
            self.assertFalse(report.takes_color({"TERM": "xterm-256color"}))
        with mock.patch.object(report.os, "name", "posix"):
            self.assertTrue(report.takes_color({"TERM": "xterm-256color"}))
