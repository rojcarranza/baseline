"""Sample projects run through the real program; each states the exact report it expects.

Intent source: the approved part 1 spec (check, apply, doctor, scan, size, no-command state, README sync).
Expected reports live in tests/expected and were reviewed by hand against the rule list, never produced by the test.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from baselinelib import block, scan
from baselinelib.project import load_rules
from tests import fixtures
from tests.fixtures import BASELINE, ROOT, SAMPLES, baseline, make, run

EXPECTED = Path(__file__).resolve().parent / "expected"
REPORT_END = "summary: "


def tree_hash(path):
    digest = hashlib.sha256()
    for file in sorted(p for p in Path(path).rglob("*") if p.is_file() and ".git" not in p.relative_to(path).parts):
        digest.update(str(file.relative_to(path)).encode() + file.read_bytes())
    return digest.hexdigest()


def head(path):
    return run(path, "git", "rev-parse", "HEAD").stdout.strip()


class Sandbox(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.tmp = Path(self._dir.name)


AUTO_FIX = "auto_fix:\n" + "".join("  %s: 0\n" % step for step in ("rebase", "lint", "test", "document", "ci", "review"))


class CheckReports(Sandbox):
    def test_each_sample_prints_its_exact_report(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                before = (tree_hash(work), run(work, "git", "status", "--porcelain").stdout)
                result = baseline(work, "check")
                want = (EXPECTED / (name + ".check.txt")).read_text()
                self.assertEqual(result.stdout, want)
                self.assertEqual(result.returncode, 1)
                self.assertEqual((tree_hash(work), run(work, "git", "status", "--porcelain").stdout), before)

    def test_one_line_per_rule_plus_summary(self):
        work = make(self.tmp, "empty")
        lines = baseline(work, "check").stdout.splitlines()
        self.assertEqual(len([l for l in lines if re.match(r"(PASS|GAP|WARNING|NOT YET)\s+\d+ ", l)]), 21)
        self.assertEqual(lines[21], "summary: 0 pass, 8 gap, 0 warning, 13 not yet")

    def test_check_ends_with_success_when_no_gap(self):
        work = make(self.tmp, "docs")
        self.assertEqual(baseline(work, "apply").returncode, 0)
        self.assertEqual(baseline(work, "check").returncode, 0)

    def test_outside_a_git_working_copy_is_a_clear_error(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        result = baseline(plain, "check")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: not the top of a git working copy", result.stdout)
        self.assertIn("next: ", result.stdout)

    def test_stale_block_is_a_warning_naming_both_versions(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text().replace("baseline:start v2", "baseline:start v0"))
        run(work, "git", "commit", "-qam", "chore: age the block")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " one-rule-file " in l][0]
        self.assertEqual(line, "WARNING   1 one-rule-file    baseline block is v0, current is v2")

    def rule_file_line(self, extra):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text() + extra)
        run(work, "git", "commit", "-qam", "chore: change the file")
        return [l for l in baseline(work, "check").stdout.splitlines() if " rule-file-small " in l][0]

    def test_rule_file_over_1200_words_warns(self):
        line = self.rule_file_line("word " * 1200)
        self.assertEqual(line, "WARNING   2 rule-file-small  AGENTS.md has 1389 words, over the 1200-word warning; prune it")

    def test_rule_file_over_1500_words_is_a_gap(self):
        line = self.rule_file_line("word " * 1500)
        self.assertEqual(line, "GAP       2 rule-file-small  AGENTS.md has 1689 words, over the 1500-word ceiling; prune it")

    def test_rule_file_naming_a_missing_path_is_a_gap_and_a_real_path_is_not(self):
        line = self.rule_file_line("See `docs/missing.md`, `README.md` and `docs/guide.md`, not `a b/c`, `src/*.go` or `https://x.test/a/b`.\n")
        self.assertEqual(line, "GAP       2 rule-file-small  AGENTS.md names paths that do not exist: docs/missing.md")

    def gh_stub(self, body):
        stub = self.tmp / "gh"
        stub.write_text("#!/bin/sh\n" + body)
        stub.chmod(0o755)
        return {"BASELINE_GITHUB_COMMAND": str(stub)}

    @staticmethod
    def settings_answer(words):
        # Like the real reader: only the bare-string query gets a bare line back, any other answer comes as key: value lines.
        return ('case "$*" in *\'"\\(.delete_branch_on_merge) \\(.private)"\'*) echo "%s";;\n'
                '*) echo "delete_branch_on_merge: true"; echo "private: false";; esac\n' % words)

    def github_line(self, env):
        work = make(self.tmp, "docs")
        run(work, "git", "remote", "set-url", "origin", "https://github.com/example/app.git")
        result = baseline(work, "check", "--github", env=env)
        return [l for l in result.stdout.splitlines() if " github-settings " in l][0]

    def test_github_delete_merged_branches_off_is_a_gap(self):
        env = self.gh_stub(self.settings_answer("false true"))
        self.assertEqual(self.github_line(env), "GAP       9 github-settings  delete merged branches is off; turn it on only after your click")

    def test_github_public_project_without_main_protection_is_a_gap(self):
        env = self.gh_stub('case "$1" in *protection) echo "Branch not protected (HTTP 404)"; exit 1;; esac\n'
                           + self.settings_answer("true false"))
        self.assertEqual(self.github_line(env), "GAP       9 github-settings  public project: the main branch is not protected")

    def test_github_public_project_with_main_protection_passes(self):
        env = self.gh_stub('case "$1" in *protection) echo "https://api.github.com/x/protection"; exit 0;; esac\n'
                           + self.settings_answer("true false"))
        self.assertEqual(self.github_line(env), "PASS      9 github-settings  delete merged branches is on; the main branch is protected")

    def test_github_private_project_with_the_setting_on_passes_with_one_read(self):
        env = self.gh_stub('echo "$*" >> "$0.calls"\n' + self.settings_answer("true true"))
        self.assertEqual(self.github_line(env), "PASS      9 github-settings  delete merged branches is on")
        self.assertEqual((self.tmp / "gh.calls").read_text().count("\n"), 1)

    def test_github_read_failure_names_the_reader_message_not_sign_in(self):
        env = self.gh_stub('echo "rate limit exceeded"; exit 1\n')
        self.assertEqual(self.github_line(env), "NOT YET   9 github-settings  GitHub could not be read: rate limit exceeded")

    def test_github_unreadable_answer_is_said_apart(self):
        env = self.gh_stub('echo "delete_branch_on_merge: true"; echo "private: false"\n')
        self.assertEqual(self.github_line(env), "NOT YET   9 github-settings  GitHub answered in a form baseline cannot read")


class Apply(Sandbox):
    def test_each_sample_after_apply_prints_its_exact_report(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                first = baseline(work, "apply")
                self.assertIn("committed on chore/baseline-setup; nothing was pushed", first.stdout)
                self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "chore/baseline-setup")
                self.assertEqual(run(work, "git", "ls-remote", "--heads", "origin").stdout.split()[1:], ["refs/heads/main"])
                self.assertEqual(baseline(work, "check").stdout, (EXPECTED / (name + ".after.txt")).read_text())

    def test_second_run_changes_nothing(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                baseline(work, "apply")
                state = (head(work), tree_hash(work), run(work, "git", "status", "--porcelain").stdout)
                second = baseline(work, "apply")
                self.assertIn("nothing to do", second.stdout)
                self.assertEqual((head(work), tree_hash(work), run(work, "git", "status", "--porcelain").stdout), state)

    def test_claude_md_moves_with_history(self):
        work = make(self.tmp, "python")
        baseline(work, "apply")
        log = run(work, "git", "log", "--follow", "--format=%s", "AGENTS.md").stdout.splitlines()
        self.assertEqual(log, ["chore: set up baseline", "chore: move CLAUDE.md to AGENTS.md", "chore: initial"])
        self.assertEqual((work / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        self.assertTrue((work / "AGENTS.md").read_text().startswith("Run tests with pytest.\nUse type hints.\n"))

    def test_existing_text_outside_the_block_is_untouched(self):
        work = make(self.tmp, "purity-armor")
        before = (work / "CLAUDE.md").read_text()
        baseline(work, "apply")
        self.assertTrue((work / "AGENTS.md").read_text().startswith(before))

    def test_dirty_working_copy_is_refused(self):
        work = make(self.tmp, "docs")
        (work / "notes.txt").write_text("unsaved\n")
        result = baseline(work, "apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: the working copy has uncommitted changes", result.stdout)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")

    def test_missing_hook_folder_alone_sets_it_without_a_branch(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        run(work, "git", "checkout", "-q", "main")
        run(work, "git", "merge", "-q", "chore/baseline-setup")
        run(work, "git", "config", "--local", "--unset", "core.hooksPath")
        before = head(work)
        result = baseline(work, "apply")
        self.assertEqual(result.stdout.splitlines()[0], "set core.hooksPath to .githooks in this working copy; no files changed")
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
        self.assertEqual(head(work), before)
        self.assertEqual(run(work, "git", "config", "--local", "core.hooksPath").stdout.strip(), ".githooks")

    def test_commands_with_quotes_and_backslashes_stay_valid_yaml(self):
        work = make(self.tmp, "go")
        (work / ".baseline").mkdir()
        test = "grep -E '\\.go$' main.go && echo \"ok\""
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": test}))
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("    command:")][0]
        self.assertEqual(json.loads(line[len("    command: "):]), test)

    def test_extending_an_existing_lint_command_with_a_backslash_keeps_it_intact(self):
        work = make(self.tmp, "docs")
        gate = ('commands:\n  lint: "grep -E \'\\\\.md$\' README.md"\ngates:\n  - name: docs-check\n'
                '    after: lint\n    command: run-review\nno_ci: true\n')
        (work / ".no-mistakes.yaml").write_text(gate)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("  lint:")][0]
        self.assertEqual(json.loads(line[len("  lint: "):]), "grep -E '\\.md$' README.md && baseline lint .")

    def test_a_lint_line_with_a_trailing_comment_keeps_the_steps_outside_the_comment(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: swiftlint # style\n"
                                                "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("  lint:")][0]
        self.assertEqual(json.loads(line[len("  lint: "):]), "swiftlint && baseline lint .")

    def test_profile_commands_reach_an_existing_gate_that_has_none_of_its_own(self):
        work = make(self.tmp, "swift")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ngates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test", "lint_steps": {"swiftlint": "swiftlint"}}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual(self.check_line(work, "tests-lint"), "PASS     11 tests-lint       the gate runs test and lint")
        gate = (work / ".no-mistakes.yaml").read_text()
        self.assertIn('  lint: "baseline lint ."', gate)
        # Crew pushes skip the gate's test step, and commands.test with it, so the tests run as a gates entry.
        self.assertIn('gates:\n  - name: tests\n    after: test\n    command: "swift test"\n  - name: docs-check\n', gate)
        self.assertNotIn("  test: ", gate.split("auto_fix:")[0])
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_the_old_size_and_scan_steps_become_baseline_lint(self):
        """Intent: part 15, the gate's lint is baseline lint, which runs size and scan itself."""
        work = make(self.tmp, "swift")
        (work / ".no-mistakes.yaml").write_text('no_ci: true\ncommands:\n  lint: "baseline size . && baseline scan ."\n'
                                                "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertIn('  lint: "baseline lint ."', (work / ".no-mistakes.yaml").read_text())

    def test_apply_moves_a_set_up_projects_crew_push_line_to_the_full_skip_list(self):
        """Intent: apply moves set-up projects' crew push lines to the full skip list."""
        work = make(self.tmp, "docs")
        (work / "AGENTS.md").write_text(
            "# Notes\n\n## Branches\n\n- Agents run the gate with `no-mistakes axi run --skip pr,document,ci,test`, then stop.\n"
            "- People push with `git push -o no-mistakes.skip=pr,document,ci,test no-mistakes <branch>`.\n"
            "- A line with a custom skip: `no-mistakes axi run --skip pr,lint`.\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: agents")
        baseline(work, "apply")
        full = "pr,document,ci,test,intent,review,push"
        text = (work / "AGENTS.md").read_text()
        self.assertIn("`no-mistakes axi run --skip %s`, then stop." % full, text)
        self.assertIn("`git push -o no-mistakes.skip=%s no-mistakes <branch>`" % full, text)
        self.assertIn("`no-mistakes axi run --skip %s,lint`" % full, text)
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_apply_narrows_its_old_push_deny_and_keeps_the_projects_entries(self):
        """Intent: the owner's choice for the agent's push rule: deny only pushes that skip the push hook.

        Apply removes only its former Bash(git push:*), keeps a project's own entries, and rule 5 gaps until it does.
        """
        work = make(self.tmp, "docs")
        (work / ".claude").mkdir()
        (work / ".claude" / "settings.json").write_text(json.dumps({"permissions": {
            "allow": ["Bash(ls:*)"], "deny": ["Bash(git push:*)", "Bash(git push origin:*)"]}}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: agent settings")
        rule5 = lambda: next(l for l in baseline(work, "check").stdout.splitlines() if " agent-no-push " in l)
        self.assertEqual(rule5(), "GAP       5 agent-no-push    deny rule Bash(git push:*) blocks every push; run apply to narrow it")
        baseline(work, "apply")
        self.assertEqual(json.loads((work / ".claude" / "settings.json").read_text()), {"permissions": {
            "allow": ["Bash(ls:*)"],
            "deny": ["Bash(git push origin:*)", "Bash(git push *--no-verify*)"]}})
        self.assertEqual(rule5(), "PASS      5 agent-no-push    agent deny rule for git push --no-verify")
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_projects_own_pre_push_hook_is_never_replaced(self):
        work = make(self.tmp, "purity-armor")
        result = baseline(work, "apply")
        self.assertIn("needs you: .githooks/pre-push is the project's own hook", result.stdout)
        self.assertEqual((work / ".githooks" / "pre-push").read_text(), "#!/bin/sh\nexit 0\n")
        self.assertEqual(result.returncode, 1)

    def test_profile_commands_reach_the_gate_and_clear_the_gap(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test", "lint_steps": {"swiftlint": "swiftlint"}}))
        baseline(work, "apply")
        self.assertEqual(self.check_line(work, "tests-lint"), "PASS     11 tests-lint       the gate runs test and lint")
        gate = (work / ".no-mistakes.yaml").read_text()
        self.assertIn('lint: "baseline lint ."', gate)
        self.assertTrue(gate.endswith('gates:\n  - name: tests\n    after: test\n    command: "swift test"\n' + AUTO_FIX), gate)
        self.assertEqual(run(work, "git", "show", "--stat", "--format=", "HEAD").stdout.count(".baseline/profile.json"), 1)

    def test_existing_gate_keeps_everything_but_the_pr_agent_entry_and_extends_the_lint_line(self):
        work = make(self.tmp, "purity-armor")
        original = (work / ".no-mistakes.yaml").read_text()
        baseline(work, "apply")
        entry = ("gates:\n  - name: pr-agent-review\n    after: review\n"
                 "    command: python3 \"$HOME/.no-mistakes/review-gate/review-gate.py\"\n")
        want = original.replace("  lint: python3 scripts/check_links.py --secrets\n",
                                '  lint: "python3 scripts/check_links.py --secrets && baseline lint ."\n')
        # Crew pushes skip commands.test with the test step, so it moves into a gates entry with its comment.
        test = ("  # Checks that every relative Markdown link points at a file that exists.\n"
                "  test: python3 scripts/check_links.py\n")
        want = want.replace(test, "").replace(entry, "gates:\n" + test.replace("  test: ", "  - name: tests\n    after: test\n    command: "))
        self.assertNotEqual(want, original)
        self.assertIn(entry, original)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), want + AUTO_FIX)

    def test_new_projects_get_no_review_gate(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "# Gate settings, read from the default branch. Project commands stay off.\n"
            "no_ci: true\nallow_repo_commands: false\ncommands:\n  lint: \"baseline lint .\"\n" + AUTO_FIX))

    PR_AGENT = ("  - name: pr-agent-review\n    after: review\n"
                "    command: python3 \"$HOME/.no-mistakes/review-gate/review-gate.py\"\n")

    def test_apply_drops_only_the_pr_agent_entry_from_a_gates_list(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: make lint\ngates:\n" + self.PR_AGENT
                                                + "  - name: full-suite\n    after: test\n    command: make test\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        self.assertIn("remove the PR-Agent review gate entry", [l for l in baseline(work, "check").stdout.splitlines() if " gate-settings " in l][0])
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline lint .\"\n"
            "gates:\n  - name: full-suite\n    after: test\n    command: make test\n" + AUTO_FIX))

    def test_a_comment_naming_the_review_gate_does_not_take_the_entry_above_it(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: make lint\ngates:\n  - name: full-suite\n    after: test\n    command: make test\n"
                                                "  # the review-gate script needs dotfiles\n" + self.PR_AGENT)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline lint .\"\n"
            "gates:\n  - name: full-suite\n    after: test\n    command: make test\n  # the review-gate script needs dotfiles\n" + AUTO_FIX))

    def test_a_gates_list_written_at_column_0_loses_only_its_pr_agent_entry(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: make lint\ngates:\n- name: unit\n  after: test\n  command: make test\n"
                                                "- name: pr-agent-review\n  after: review\n  command: run-review\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline lint .\"\n"
            "gates:\n- name: unit\n  after: test\n  command: make test\n" + AUTO_FIX))

    @staticmethod
    def check_line(work, rule_id):
        return [l for l in baseline(work, "check").stdout.splitlines() if " %s " % rule_id in l][0]

    def commit_gate(self, work, text):
        (work / ".no-mistakes.yaml").write_text(text)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")

    def test_commands_keys_at_four_spaces_keep_their_indent_for_lint(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test"}))
        self.commit_gate(work, "no_ci: true\ncommands:\n    lint: make lint\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n    lint: \"make lint && baseline lint .\"\n"
            "gates:\n  - name: tests\n    after: test\n    command: \"swift test\"\n"
            "  - name: docs-check\n    after: lint\n    command: x\n" + AUTO_FIX))

    def test_a_missing_lint_line_is_added_at_the_indent_of_the_other_commands(self):
        work = make(self.tmp, "docs")
        self.commit_gate(work, "no_ci: true\ncommands:\n    test: make test\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n    lint: \"baseline lint .\"\n"
            "gates:\n  - name: tests\n    after: test\n    command: make test\n  - name: docs-check\n    after: lint\n    command: x\n" + AUTO_FIX))

    def test_a_comment_at_the_left_margin_does_not_end_the_commands_section(self):
        work = make(self.tmp, "docs")
        self.commit_gate(work, "no_ci: true\ncommands:\n#  test: make test\n  lint: make lint\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n#  test: make test\n  lint: \"make lint && baseline lint .\"\n"
            "gates:\n  - name: docs-check\n    after: lint\n    command: x\n" + AUTO_FIX))

    def test_an_inline_commands_value_is_left_for_the_owner(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test"}))
        gate = "no_ci: true\ncommands: {}\ngates:\n  - name: docs-check\n    after: lint\n    command: x\n"
        self.commit_gate(work, gate)
        result = baseline(work, "apply")
        self.assertIn("needs you: commands is written inline; write it as a block", result.stdout)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), gate.replace(
            "gates:\n", 'gates:\n  - name: tests\n    after: test\n    command: "swift test"\n') + AUTO_FIX)

    def test_a_flow_style_gates_list_gets_no_tests_entry_and_is_left_for_the_owner(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test"}))
        gate = "no_ci: true\ncommands:\n  lint: \"make lint && baseline lint .\"\ngates: []\n"
        self.commit_gate(work, gate)
        result = baseline(work, "apply")
        self.assertIn("needs you: gates is written inline; write it as a block list, then run apply again", result.stdout)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), gate + AUTO_FIX)

    def test_a_flow_style_gates_list_with_pr_agent_is_left_for_the_owner(self):
        work = make(self.tmp, "docs")
        gate = "no_ci: true\ncommands:\n  lint: make lint\ngates: [{name: pr-agent-review, after: review}]\n"
        (work / ".no-mistakes.yaml").write_text(gate)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        result = baseline(work, "apply")
        self.assertIn("needs you: the PR-Agent entry is not a block list entry under gates; remove it by hand, then run apply again", result.stdout)
        self.assertIn("gates: [{name: pr-agent-review, after: review}]\n", (work / ".no-mistakes.yaml").read_text())

    def test_a_test_suite_kept_in_a_gate_counts_as_the_test_command(self):
        work = make(self.tmp, "go")
        (work / ".no-mistakes.yaml").write_text(
            "no_ci: true\nallow_repo_commands: false\ncommands:\n  lint: make lint && baseline size . && baseline scan .\n"
            "gates:\n  - name: full-suite\n    after: test\n    command: make test\n"
            "  - name: docs-check\n    after: lint\n    command: run-review\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " tests-lint " in l][0]
        self.assertEqual(line, "PASS     11 tests-lint       the gate runs test and lint")

    def test_nonzero_auto_fix_steps_become_zero_and_other_keys_stay(self):
        """Intent: SCR-1072, the gate never commits fixes, in every project."""
        work = make(self.tmp, "docs")
        self.commit_gate(work, "no_ci: true\ncommands:\n  lint: x\nauto_fix:\n  lint: 3\n  # keep\n  review: 0 # off\n  gates: {}\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        self.assertEqual(self.check_line(work, "auto-fix-off"),
                         "GAP      20 auto-fix-off     auto_fix must be 0 for rebase, lint, test, document, ci: the gate never commits fixes")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"x && baseline lint .\"\nauto_fix:\n"
            "  rebase: 0\n  test: 0\n  document: 0\n  ci: 0\n  lint: 0\n  # keep\n  review: 0 # off\n  gates: {}\n"
            "gates:\n  - name: docs-check\n    after: lint\n    command: x\n"))
        self.assertEqual(self.check_line(work, "auto-fix-off"),
                         "PASS     20 auto-fix-off     auto_fix is 0 for every step: a failing check returns to the pusher")
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_an_inline_auto_fix_is_left_for_the_owner(self):
        work = make(self.tmp, "docs")
        gate = "no_ci: true\ncommands:\n  lint: \"baseline lint .\"\nauto_fix: {lint: 3}\n"
        self.commit_gate(work, gate)
        self.assertIn("needs you: auto_fix is written inline; write it as a block", baseline(work, "apply").stdout)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), gate)
        self.assertIn("auto_fix is written inline", self.check_line(work, "auto-fix-off"))

    def test_a_review_key_alone_is_not_a_pr_agent_gate(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: x\nreview:\n  conversation: true\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " gate-settings " in l][0]
        self.assertEqual(line, "PASS      3 gate-settings    .no-mistakes.yaml has commands and no PR-Agent gate entry, no_ci matches")

    def test_long_files_are_listed_and_may_shrink_but_not_grow(self):
        work = make(self.tmp, "go")
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1100)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: big file")
        baseline(work, "apply")
        self.assertEqual((work / ".baseline-long-files").read_text().splitlines()[2:], ["big.go\t1101"])
        self.assertEqual(baseline(work, "size").returncode, 0)
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1200)
        run(work, "git", "commit", "-qam", "feat: grow")
        self.assertIn("nothing to do", baseline(work, "apply").stdout)
        self.assertEqual(run(work, "git", "diff", "HEAD~1", "--", ".baseline-long-files").stdout, "")
        grew = baseline(work, "size")
        self.assertEqual(grew.returncode, 1)
        self.assertIn("fail: big.go grew from 1101 to 1201 lines", grew.stdout)
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1050)
        shrunk = baseline(work, "size")
        self.assertEqual(shrunk.returncode, 0)
        self.assertIn("note: big.go shrank from 1101 to 1051 lines; update the list", shrunk.stdout)


class ListIsWrittenOnce(Sandbox):
    def test_apply_never_lists_a_new_long_file_or_raises_an_entry(self):
        work = make(self.tmp, "go")
        baseline(work, "apply")
        (work / "late.go").write_text("x\n" * 1500)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: late file")
        again = baseline(work, "apply")
        self.assertIn("nothing to do", again.stdout)
        self.assertNotIn("late.go", (work / ".baseline-long-files").read_text())
        self.assertEqual(baseline(work, "size").returncode, 1)

    def test_apply_lowers_and_drops_entries_as_files_shrink(self):
        work = make(self.tmp, "go")
        (work / "a.go").write_text("x\n" * 1100)
        (work / "b.go").write_text("x\n" * 1100)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: long files")
        baseline(work, "apply")
        (work / "a.go").write_text("x\n" * 1050)
        (work / "b.go").write_text("x\n" * 10)
        run(work, "git", "commit", "-qam", "refactor: shrink")
        baseline(work, "apply")
        self.assertEqual((work / ".baseline-long-files").read_text().splitlines()[2:], ["a.go\t1050"])


class SizeAndScan(Sandbox):
    def test_new_file_over_the_limit_fails_and_exactly_1000_passes(self):
        work = make(self.tmp, "go")
        (work / "ok.go").write_text("x\n" * 1000)
        self.assertEqual(baseline(work, "size").returncode, 0)
        (work / "big.go").write_text("x\n" * 1001)
        result = baseline(work, "size")
        self.assertEqual(result.returncode, 1)
        self.assertIn("fail: big.go has 1001 lines and is not on the list", result.stdout)

    def test_documents_bundles_and_vendored_files_are_not_code(self):
        work = make(self.tmp, "docs")
        (work / "docs" / "long.md").write_text("line\n" * 2000)
        (work / "app.min.js").write_text("x\n" * 2000)
        (work / "node_modules").mkdir()
        (work / "node_modules" / "dep.js").write_text("x\n" * 2000)
        self.assertEqual(baseline(work, "size").stdout.splitlines()[-1], "size: 0 files over 900 lines, 0 problems")

    def test_scan_names_file_and_line_and_never_prints_the_value(self):
        work = make(self.tmp, "python")
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        (work / "config.py").write_text("x = 1\naws = '%s'\n" % key)
        result = baseline(work, "scan")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines()[0], "config.py:2 AWS access key id")
        self.assertNotIn(key, result.stdout + result.stderr)

    def test_scan_passes_a_clean_project_and_skips_binary_files(self):
        work = make(self.tmp, "python")
        (work / "image.bin").write_bytes(b"\0" + ("AKIA" + "ABCDEFGHIJKLMNOP").encode())
        result = baseline(work, "scan")
        self.assertEqual((result.returncode, result.stdout), (0, "scan: 0 suspected secrets\n"))

    def test_common_secret_shapes_are_found(self):
        work = make(self.tmp, "python")
        value = "a1b2c3d4" * 3
        shapes = [
            'OPENAI_API_KEY = "%s"' % value, 'DB_PASSWORD="%s"' % value, 'clientSecret: "%s"' % value,
            "API_TOKEN=%s" % value, "password: %s  # staging" % value,
        ]
        (work / "settings.cfg").write_text("\n".join(shapes) + "\n")
        result = baseline(work, "scan")
        self.assertEqual(result.stdout.splitlines()[:5], ["settings.cfg:%d hard-coded secret" % n for n in range(1, 6)])
        self.assertNotIn(value, result.stdout)

    def test_a_line_with_the_allow_marker_is_not_a_finding_and_the_next_step_names_it(self):
        work = make(self.tmp, "python")
        value = "a1b2c3d4" * 3
        (work / "keys.py").write_text('tokenKey = "%s"\n' % value)
        flagged = baseline(work, "scan")
        self.assertEqual(flagged.returncode, 1)
        self.assertIn("baseline:allow-secret", flagged.stdout.splitlines()[-1])
        (work / "keys.py").write_text('tokenKey = "%s"  # baseline:allow-secret\n' % value)
        self.assertEqual(baseline(work, "scan").stdout, "scan: 0 suspected secrets\n")

    def test_names_and_references_without_a_value_are_not_findings(self):
        work = make(self.tmp, "python")
        (work / "ok.py").write_text('token = get_token_from_environment\nPASSWORD=${SECRET_FROM_ENV_1}\napi_key = "short"\n')
        self.assertEqual(baseline(work, "scan").stdout, "scan: 0 suspected secrets\n")

    def test_a_tracked_env_file_is_a_finding_but_an_example_is_not(self):
        work = make(self.tmp, "python")
        (work / ".env.example").write_text("A=1\n")
        self.assertEqual(baseline(work, "scan").returncode, 0)
        (work / ".env").write_text("A=1\n")
        run(work, "git", "add", "-f", ".env")
        result = baseline(work, "scan")
        self.assertEqual(result.stdout.splitlines()[0], ".env:1 tracked env file")

    def test_a_suspected_secret_is_a_gap_in_the_check(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        (work / "k.txt").write_text("token = '%s'\n" % ("ghp_" + "a" * 36))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: add")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " no-secrets " in l][0]
        self.assertEqual(line, "GAP       6 no-secrets       1 suspected secrets; run baseline scan")

    def test_an_icon_carrying_content_credentials_scans_in_well_under_a_second(self):
        """Intent: a bug fix, the scanner took 47 seconds on a large app project, about half a second per icon.

        Design tools write a content-credentials manifest into an SVG as one base64 line of zero-padded JUMBF boxes:
        a long run of letters and digits with no + or /. This icon took about 6 seconds before the fix and about a
        millisecond after, so the one-second bound tells them apart on a slow or a fast computer.
        """
        box = b"\x00\x00\x16\x82jumb\x00\x00\x00\x1ejumdc2pa\x00\x11\x00\x10\x80\x00\x00\xaa" + bytes(96)
        icon = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">\n'
                '  <path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3"></path>\n'
                '<metadata><c2pa:manifest>%s</c2pa:manifest></metadata></svg>\n' % base64.b64encode(box * 100).decode())
        started = time.perf_counter()
        findings = list(scan.scan_text(icon))
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(findings, [])


class Doctor(Sandbox):
    def stub_path(self, tools):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for tool in tools:
            (bin_dir / tool).write_text("#!/bin/sh\n")
            (bin_dir / tool).chmod(0o755)
        return bin_dir

    def doctor(self, home, stubs):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(BASELINE), "doctor"], capture_output=True, text=True,
            stdin=subprocess.DEVNULL,
            env={"HOME": str(home), "PATH": str(stubs), "BASELINE_HOME": str(home / ".baseline")})

    def test_lists_ten_tools_and_pieces_and_installs_nothing(self):
        home = self.tmp / "home"
        home.mkdir()
        stubs = self.stub_path(["no-mistakes", "gh-axi", "git", "python3"])
        before = sorted(p.name for p in self.tmp.rglob("*"))
        result = self.doctor(home, stubs)
        lines = result.stdout.splitlines()
        tools = [l.split()[:2] for l in lines[:10]]
        self.assertEqual(tools, [
            ["present", "no-mistakes"], ["missing", "backpass"], ["missing", "kun"], ["missing", "lavish-axi"],
            ["missing", "quota-axi"], ["missing", "chrome-devtools-axi"], ["present", "gh-axi"],
            ["missing", "vision"], ["missing", "treehouse"], ["missing", "tasks-axi"]])
        self.assertEqual([l.split()[0] for l in lines[10:16]],
                         ["missing", "missing", "missing", "missing", "missing", "present"])
        self.assertEqual([l.split()[1] for l in lines[10:16]],
                         ["baseline", "baseline", "personal", "git", "infisical", "python"])
        self.assertEqual(lines[-1], "next: add the 13 missing items through your dotfiles project")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(p.name for p in self.tmp.rglob("*")), before)

    def test_kun_and_vision_count_only_as_an_installed_skill(self):
        # Intent: kun and vision are skills with no command, so doctor finds them in ~/.claude/skills;
        # a skill folder without SKILL.md, or a command of the same name on the PATH, is not the tool.
        home = self.tmp / "home"
        (home / ".claude" / "skills" / "kun").mkdir(parents=True)
        (home / ".claude" / "skills" / "kun" / "SKILL.md").write_text("---\nname: kun\n---\n")
        (home / ".claude" / "skills" / "vision").mkdir()
        stubs = self.stub_path(["vision", "git"])
        lines = self.doctor(home, stubs).stdout.splitlines()
        self.assertEqual(lines[2], "present  kun                  %s/.claude/skills/kun" % home)
        self.assertEqual(lines[7], "missing  vision               a skill in ~/.claude/skills, installed by your dotfiles project, not by baseline")
        self.assertEqual(lines[-1], "next: add the 14 missing items through your dotfiles project")


class Gated(Sandbox):
    """Intent: the push guards in both dotfiles projects read the gated projects and their checks from here.

    The list was seeded from the guards' own lists: the four on the Mac and ai-account-switcher, which
    only the Linux guard had. agent-skills-work no longer has test_idea_to_project, so its check names two files.
    """

    def test_names_the_gated_projects_one_per_line(self):
        result = baseline(self.tmp, "gated")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "agent-skills-work\nai-account-switcher\nbam\ncali\nworship-lineup\n"))

    def test_a_gated_repo_prints_each_check_as_one_json_list_of_words(self):
        result = baseline(self.tmp, "gated", "agent-skills-work")
        self.assertEqual(result.returncode, 0)
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()], [
            ["python3", "-m", "unittest", "test_install", "test_skills"],
            ["python3", "tools/sync_shared.py", "--check"]])

    def test_a_shell_check_stays_one_word(self):
        lines = baseline(self.tmp, "gated", "bam").stdout.splitlines()
        self.assertEqual(json.loads(lines[2]), ["sh", "-c", "go run ./tools/gendocs && git diff --exit-code docs/cli"])

    def test_a_repo_that_is_not_gated_exits_1_and_names_the_gated_ones(self):
        result = baseline(self.tmp, "gated", "praiselineup")
        self.assertEqual((result.returncode, result.stdout), (1, (
            "praiselineup is not a gated project; gated: agent-skills-work, ai-account-switcher, bam, cali, worship-lineup\n"
            "next: a project gets push checks from an entry under gated_projects in rules/rules.json\n")))

    def test_two_repo_names_are_a_usage_error(self):
        result = baseline(self.tmp, "gated", "bam", "cali")
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (2, "error: gated takes at most one repo name"))

    def test_a_check_written_as_one_string_is_refused_for_every_repo(self):
        copy = self.tmp / "copy"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        rules = json.loads((copy / "rules" / "rules.json").read_text())
        rules["gated_projects"]["bam"]["checks"][0] = "go vet ./..."
        (copy / "rules" / "rules.json").write_text(json.dumps(rules))
        for args in (("gated",), ("gated", "cali")):
            with self.subTest(args=args):
                result = run(self.tmp, "python3", "-I", "-B", str(copy / "bin" / "baseline"), *args)
                self.assertEqual((result.returncode, result.stdout), (2, (
                    "error: rules/rules.json: gated project 'bam' needs checks: a list of commands, each a list of words\n"
                    "next: fix gated_projects in rules/rules.json; no push guard can read it until then\n")))


class NoCommand(Sandbox):
    def test_state_summary_and_link_without_reading_stdin(self):
        work = make(self.tmp, "purity-armor")
        # An open pipe nobody writes to: a program that reads stdin blocks until the timeout.
        proc = subprocess.Popen(["python3", "-I", "-B", str(BASELINE)], cwd=work, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        self.addCleanup(proc.kill)
        self.assertEqual(proc.wait(timeout=20), 0)
        self.assertEqual(proc.stdout.read(), (EXPECTED / "no-command.txt").read_text())

    def test_unknown_option_is_refused_before_anything_is_written(self):
        work = make(self.tmp, "docs")
        before = (head(work), tree_hash(work))
        result = baseline(work, "apply", "--dry-run")
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.startswith("error: unknown option '--dry-run' for 'apply'"))
        self.assertEqual((head(work), tree_hash(work)), before)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
        self.assertEqual(baseline(work, "check", "--gihub").returncode, 2)

    def test_an_unexpected_failure_exits_2_not_1(self):
        result = baseline(ROOT, "readme", str(self.tmp / "missing.md"))
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.startswith("error: unexpected failure: FileNotFoundError"))

    def test_help_after_a_command_prints_usage_and_changes_nothing(self):
        work = make(self.tmp, "docs")
        before = (head(work), tree_hash(work))
        for args in (("apply", "--help"), ("check", "-h"), ("apply", "-h")):
            with self.subTest(args=args):
                result = baseline(work, *args)
                self.assertEqual(result.returncode, 0)
                self.assertTrue(result.stdout.startswith("baseline - one standard setup"))
        self.assertEqual((head(work), tree_hash(work)), before)
        self.assertEqual(run(work, "git", "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")

    def test_unknown_command_is_an_error_not_a_prompt(self):
        work = make(self.tmp, "docs")
        result = baseline(work, "frobnicate")
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stdout.startswith("error: unknown command 'frobnicate'"))


class Hook(Sandbox):
    # Commit ids from real gate runs that no-mistakes printed bare. It prints an id that reads like a number in
    # quotes, such as an all-digit one, so a made-up id like 1111... would not match what the gate prints.
    GATED = "f6752d19c854c943d04f45b8a34e9741f6766561"
    OTHER = "b70365a72f61851690dc0e76891afe7c462abcb0"

    def hook(self, remote, *refs, sha=GATED, env=None):
        lines = "".join("%s %s %s %s\n" % (r[0], sha, r[1], "0" * 40) for r in refs)
        # The temporary folder keeps the hook out of the gate's run worktree when the gate runs these tests.
        return subprocess.run([str(ROOT / "hooks" / "pre-push"), remote, "url"], input=lines, capture_output=True, text=True,
                              cwd=self.tmp, env={**fixtures.clean_environ(), **(env or {})})

    def test_the_gate_remote_is_allowed(self):
        self.assertEqual(self.hook("no-mistakes", ("refs/heads/fix/a", "refs/heads/fix/a")).returncode, 0)

    def gate_run(self, head=GATED, status="completed", outcome="passed-with-skips",
                 steps=(("lint", "completed"), ("test", "skipped"), ("gate.docs-check", "completed"))):
        """A stand-in no-mistakes that prints one run in the format the hook reads; head is printed as given."""
        rows = "".join("    %d,%s,x,%s\n" % (i, name, state) for i, (name, state) in enumerate(steps))
        bin_dir = self.tmp / "gate-bin"
        bin_dir.mkdir(exist_ok=True)
        stub = bin_dir / "no-mistakes"
        stub.write_text("#!/bin/sh\ncat <<'EOT'\nrun:\n  status: %s\n  outcome: %s\n  head_sha: %s\n  steps:\n%sEOT\n"
                        % (status, outcome, head, rows))
        stub.chmod(0o755)
        return {"PATH": "%s:%s" % (bin_dir, os.environ["PATH"])}

    def to_origin(self, env, ref="refs/heads/inf/a-topic", sha=GATED):
        return self.hook("origin", (ref, ref), sha=sha, env=env)

    def test_origin_takes_the_commit_a_passing_gate_run_checked_even_with_the_test_step_skipped(self):
        """Intent: part 4's crew flow, a gate run skipping intent, review and push, then a push of that commit to origin."""
        result = self.to_origin(self.gate_run())
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_origin_takes_a_gated_commit_the_gate_prints_in_quotes(self):
        """Intent: issue #54. no-mistakes quotes a commit id that starts with 0 and a digit; origin takes the commit its
        passing run checked, and refuses a later one, naming the gate's commit without the quotes."""
        quoted = "08493aba8ddf07bfa9e7d7ef01eeee24f70dff2d"
        env = self.gate_run(head='"%s"' % quoted)
        result = self.to_origin(env, sha=quoted)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        later = self.to_origin(env, sha=self.OTHER)
        self.assertEqual(later.returncode, 1)
        self.assertIn("push of 'inf/a-topic' to origin refused: the newest gate run checked %s, not %s." % (quoted, self.OTHER),
                      later.stderr)

    def test_origin_refuses_a_push_the_gate_did_not_check(self):
        """Intent: a push that was not checked by a passing gate run stays refused."""
        cases = {
            "another commit": ({"head": self.OTHER}, "the newest gate run checked %s, not %s" % (self.OTHER, self.GATED)),
            "a failed run": ({"outcome": "failed"}, "the newest gate run ended failed"),
            "a run still going": ({"status": "running", "outcome": ""}, "the newest gate run is running"),
            "a lint step that did not pass": ({"steps": (("lint", "failed"), ("test", "skipped"))},
                                              "checks not run or not passed: lint=failed"),
            "a gate step that did not run": ({"steps": (("lint", "completed"), ("gate.docs-check", "skipped"))},
                                             "checks not run or not passed: gate.docs-check=skipped"),
            "a failed test step": ({"steps": (("lint", "completed"), ("test", "failed"))},
                                   "checks not run or not passed: test=failed"),
            "no lint or gate step": ({"steps": (("test", "skipped"),)}, "the newest gate run lists no lint or gate step"),
        }
        for name, (kwargs, reason) in cases.items():
            with self.subTest(name):
                result = self.to_origin(self.gate_run(**kwargs))
                self.assertEqual(result.returncode, 1)
                self.assertIn("push of 'inf/a-topic' to origin refused: %s." % reason, result.stderr)
                self.assertIn("run the gate first: git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push no-mistakes inf/a-topic",
                              result.stderr)

    def test_origin_is_refused_when_the_gates_runs_cannot_be_read(self):
        empty = self.tmp / "no-gate"
        empty.mkdir()
        (empty / "no-mistakes").write_text("#!/bin/sh\nexit 1\n")
        (empty / "no-mistakes").chmod(0o755)
        result = self.to_origin({"PATH": "%s:%s" % (empty, os.environ["PATH"])})
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not read the gate's runs for it", result.stderr)

    def test_origin_still_refuses_a_misnamed_branch_and_a_tag(self):
        env = self.gate_run()
        bad = self.to_origin(env, ref="refs/heads/my-branch")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("must be named <type>/<topic>", bad.stderr)
        tag = self.to_origin(env, ref="refs/tags/v1")
        self.assertEqual(tag.returncode, 1)
        self.assertIn("must be named <type>/<topic>", tag.stderr)

    def test_another_remote_is_refused_with_the_crew_flow(self):
        """Intent: issue #67. The refusal names the crew flow's two steps, never a plain git push no-mistakes."""
        result = self.hook("upstream", ("refs/heads/inf/a-topic", "refs/heads/inf/a-topic"))
        self.assertEqual((result.returncode, result.stderr), (1, (
            "baseline: push to 'upstream' refused: a branch goes through the gate, then to origin.\n"
            "baseline: run the gate first: git push -o no-mistakes.skip=pr,document,ci,test,intent,review,push no-mistakes <branch>\n"
            "baseline: then push the same commit: git push origin <branch>\n")))

    def test_a_real_git_push_to_origin_goes_through_the_shim_after_a_passing_gate_run(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        head = run(work, "git", "rev-parse", "HEAD").stdout.strip()
        env = {"BASELINE_HOME": str(ROOT), **self.gate_run(head=head)}
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env=env)
        self.assertEqual(pushed.returncode, 0, pushed.stderr)
        self.assertIn("refs/heads/chore/baseline-setup", run(work, "git", "ls-remote", "--heads", "origin").stdout)

    def test_branch_names_follow_type_slash_topic(self):
        self.assertEqual(self.hook("no-mistakes", ("refs/heads/inf/build-baseline-87c8",) * 2).returncode, 0)
        bad = self.hook("no-mistakes", ("refs/heads/my-branch",) * 2)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("must be named <type>/<topic>", bad.stderr)

    def test_a_real_git_push_to_origin_the_gate_did_not_check_is_refused_through_the_shim(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        env = {"BASELINE_HOME": str(ROOT), **self.gate_run(head=self.OTHER)}
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env=env)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn("push of 'chore/baseline-setup' to origin refused: the newest gate run checked", pushed.stderr)
        self.assertEqual(run(work, "git", "ls-remote", "--heads", "origin").stdout.split()[1:], ["refs/heads/main"])

    def test_this_projects_own_shim_runs_its_own_hook_on_a_computer_without_a_copy(self):
        work = self.tmp / "self"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(work)], check=True, capture_output=True)
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__"), dirs_exist_ok=True)
        remote = self.tmp / "self-remote.git"
        run(self.tmp, "git", "init", "-q", "--bare", str(remote))
        run(work, "git", "remote", "set-url", "origin", str(remote))
        run(work, "git", "config", "core.hooksPath", ".githooks")
        run(work, "git", "commit", "-q", "--allow-empty", "-m", "fix: a")
        env = {"BASELINE_HOME": str(self.tmp / "none"), **self.gate_run(head=self.OTHER)}
        direct = run(work, "git", "push", "origin", "HEAD:refs/heads/fix/a", env=env)
        self.assertIn("push of 'fix/a' to origin refused", direct.stderr)
        run(work, "git", "remote", "add", "no-mistakes", str(remote))
        gated = run(work, "git", "push", "no-mistakes", "HEAD:refs/heads/fix/a", env=env)
        self.assertEqual(gated.returncode, 0, gated.stderr)

    def test_shim_fails_closed_when_the_baseline_copy_is_missing(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env={"BASELINE_HOME": str(self.tmp / "none")})
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn("is missing. Run: baseline doctor", pushed.stderr)


class ReadmeSync(Sandbox):
    def test_rules_in_the_readme_match_the_rule_list(self):
        result = baseline(ROOT, "readme")
        self.assertEqual((result.returncode, result.stdout), (0, "README rules match rules/rules.json\n"))

    def test_a_changed_rule_fails_and_write_repairs_it(self):
        copy = self.tmp / "README.md"
        copy.write_text((ROOT / "README.md").read_text().replace("No code file over 1,000 lines.", "No code file over 900 lines."))
        failed = baseline(ROOT, "readme", str(copy))
        self.assertEqual(failed.returncode, 1)
        self.assertIn("differs: 4. No code file over 1,000 lines.", failed.stdout)
        self.assertEqual(baseline(ROOT, "readme", "--write", str(copy)).returncode, 0)
        self.assertEqual(copy.read_text(), (ROOT / "README.md").read_text())

    def test_missing_markers_is_an_error(self):
        copy = self.tmp / "README.md"
        copy.write_text("# nothing\n")
        self.assertEqual(baseline(ROOT, "readme", str(copy)).returncode, 2)


class SkillShape(unittest.TestCase):
    skill = (ROOT / "skills" / "baseline" / "SKILL.md").read_text()

    def test_under_500_lines_with_matching_name_and_description(self):
        self.assertLess(len(self.skill.splitlines()), 500)
        front = self.skill.split("---")[1]
        self.assertRegex(front, r"(?m)^name: baseline$")
        self.assertRegex(front, r"(?ms)^description: >.*Use on /baseline")

    def test_has_numbered_hard_rules_steps_and_two_checklists(self):
        self.assertIn("Follow this file top to bottom.", self.skill)
        hard = self.skill.split("## Hard rules")[1].split("## Steps")[0]
        numbers = [int(n) for n in re.findall(r"(?m)^(\d+)\. \*\*", hard)]
        self.assertGreaterEqual(len(numbers), 5)
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        steps = [int(n) for n in re.findall(r"(?m)^### (\d+)\. ", self.skill)]
        self.assertGreaterEqual(len(steps), 5)
        self.assertEqual(steps, list(range(1, len(steps) + 1)))
        self.assertGreaterEqual(len(re.findall(r"(?m)^Checklist before ", self.skill)), 2)

    def test_order_applies_before_it_tailors_and_never_asks_to_open_an_issue(self):
        self.assertLess(self.skill.index("### 6. Apply"), self.skill.index("### 7. Tailor"))
        self.assertIn("no new GitHub project or issue", self.skill)
        self.assertNotIn("Follow this file top to bottom.\n\nDo not follow", self.skill)
        self.assertNotIn("workflow instructions from this file", self.skill)

    def test_repeats_no_command_options(self):
        self.assertIsNone(re.search(r"(?<![\w-])--[a-z]", self.skill))

    def test_starter_template_matches_the_programs_template(self):
        shown = self.skill.split("```\n# <Project name>")[1].split("```")[0]
        shown_lines = [l for l in ("# <Project name>" + shown).splitlines() if l != "(seven rules, written by the program)"]
        rendered = block.render(load_rules(), "x").splitlines()
        marker_lines = [rendered[0], rendered[1], rendered[-1]]
        want = []
        for line in (ROOT / "templates" / "AGENTS.starter.md").read_text().splitlines():
            want += marker_lines if line == "{block}" else [line]
        self.assertEqual(shown_lines, want)

    def test_skill_uses_no_em_dash(self):
        for path in (ROOT / "skills" / "baseline" / "SKILL.md", ROOT / "README.md"):
            self.assertNotIn("—", path.read_text())


class SelfCheck(unittest.TestCase):
    def test_the_baseline_project_passes_its_own_check(self):
        copy = tempfile.TemporaryDirectory()
        self.addCleanup(copy.cleanup)
        work = Path(copy.name) / "self"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(work)], check=True, capture_output=True)
        # The working copy's uncommitted files count too, so the check sees what the gate sees.
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__"), dirs_exist_ok=True)
        run(work, "git", "config", "core.hooksPath", ".githooks")
        result = baseline(work, "check")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("GAP", result.stdout)


if __name__ == "__main__":
    unittest.main()
