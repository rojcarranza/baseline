"""Sample projects run through the real program; each states the exact report it expects.

Intent source: the approved part 1 spec (check, apply, doctor, scan, size, no-command state, README sync).
Expected reports live in tests/expected and were reviewed by hand against the rule list, never produced by the test.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from baselinelib import block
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
        self.assertEqual(len([l for l in lines if re.match(r"(PASS|GAP|WARNING|NOT YET)\s+\d+ ", l)]), 16)
        self.assertEqual(lines[16], "summary: 0 pass, 7 gap, 0 warning, 9 not yet")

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
        self.assertEqual(line, "WARNING   2 rule-file-small  AGENTS.md has 1367 words, over the 1200-word warning; prune it")

    def test_rule_file_over_1500_words_is_a_gap(self):
        line = self.rule_file_line("word " * 1500)
        self.assertEqual(line, "GAP       2 rule-file-small  AGENTS.md has 1667 words, over the 1500-word ceiling; prune it")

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
        lint = "grep -E '\\.go$' main.go && echo \"ok\""
        (work / ".baseline" / "profile.json").write_text(json.dumps({"lint_command": lint, "test_command": "go test ./..."}))
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("  lint:")][0]
        self.assertEqual(json.loads(line[len("  lint: "):]), lint + " && baseline size . && baseline scan .")

    def test_extending_an_existing_lint_command_with_a_backslash_keeps_it_intact(self):
        work = make(self.tmp, "docs")
        gate = ('commands:\n  lint: "grep -E \'\\\\.md$\' README.md"\ngates:\n  - name: docs-check\n'
                '    after: lint\n    command: run-review\nno_ci: true\n')
        (work / ".no-mistakes.yaml").write_text(gate)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("  lint:")][0]
        self.assertEqual(json.loads(line[len("  lint: "):]), "grep -E '\\.md$' README.md && baseline size . && baseline scan .")

    def test_a_lint_line_with_a_trailing_comment_keeps_the_steps_outside_the_comment(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: swiftlint # style\n"
                                                "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        line = [l for l in (work / ".no-mistakes.yaml").read_text().splitlines() if l.startswith("  lint:")][0]
        self.assertEqual(json.loads(line[len("  lint: "):]), "swiftlint && baseline size . && baseline scan .")

    def test_profile_commands_reach_an_existing_gate_that_has_none_of_its_own(self):
        work = make(self.tmp, "swift")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ngates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test", "lint_command": "swiftlint"}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual(self.check_line(work, "tests-lint"), "PASS     11 tests-lint       the gate runs test and lint")
        gate = (work / ".no-mistakes.yaml").read_text()
        self.assertIn('  lint: "swiftlint && baseline size . && baseline scan ."', gate)
        self.assertIn('  test: "swift test"', gate)
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_profile_lint_goes_in_front_when_the_gate_lint_holds_only_the_baseline_steps(self):
        work = make(self.tmp, "swift")
        (work / ".no-mistakes.yaml").write_text('no_ci: true\ncommands:\n  lint: "baseline size . && baseline scan ."\n'
                                                "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"lint_command": "swiftlint"}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertIn('  lint: "swiftlint && baseline size . && baseline scan ."', (work / ".no-mistakes.yaml").read_text())

    def test_projects_own_pre_push_hook_is_never_replaced(self):
        work = make(self.tmp, "purity-armor")
        result = baseline(work, "apply")
        self.assertIn("needs you: .githooks/pre-push is the project's own hook", result.stdout)
        self.assertEqual((work / ".githooks" / "pre-push").read_text(), "#!/bin/sh\nexit 0\n")
        self.assertEqual(result.returncode, 1)

    def test_profile_commands_reach_the_gate_and_clear_the_gap(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test", "lint_command": "swiftlint"}))
        baseline(work, "apply")
        self.assertEqual(self.check_line(work, "tests-lint"), "PASS     11 tests-lint       the gate runs test and lint")
        gate = (work / ".no-mistakes.yaml").read_text()
        self.assertIn('lint: "swiftlint && baseline size . && baseline scan ."', gate)
        self.assertIn('test: "swift test"', gate)
        self.assertEqual(run(work, "git", "show", "--stat", "--format=", "HEAD").stdout.count(".baseline/profile.json"), 1)

    def test_existing_gate_keeps_everything_but_the_pr_agent_entry_and_extends_the_lint_line(self):
        work = make(self.tmp, "purity-armor")
        original = (work / ".no-mistakes.yaml").read_text()
        baseline(work, "apply")
        entry = ("gates:\n  - name: pr-agent-review\n    after: review\n"
                 "    command: python3 \"$HOME/.no-mistakes/review-gate/review-gate.py\"\n")
        want = original.replace("  lint: python3 scripts/check_links.py --secrets\n",
                                '  lint: "python3 scripts/check_links.py --secrets && baseline size . && baseline scan ."\n')
        want = want.replace(entry, "")
        self.assertNotEqual(want, original)
        self.assertIn(entry, original)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), want)

    def test_new_projects_get_no_review_gate(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "# Gate settings, read from the default branch. Project commands stay off.\n"
            "no_ci: true\nallow_repo_commands: false\ncommands:\n  lint: \"baseline size . && baseline scan .\"\n"))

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
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline size . && baseline scan .\"\n"
            "gates:\n  - name: full-suite\n    after: test\n    command: make test\n"))

    def test_a_comment_naming_the_review_gate_does_not_take_the_entry_above_it(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: make lint\ngates:\n  - name: full-suite\n    after: test\n    command: make test\n"
                                                "  # the review-gate script needs dotfiles\n" + self.PR_AGENT)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline size . && baseline scan .\"\n"
            "gates:\n  - name: full-suite\n    after: test\n    command: make test\n  # the review-gate script needs dotfiles\n"))

    def test_a_gates_list_written_at_column_0_loses_only_its_pr_agent_entry(self):
        work = make(self.tmp, "docs")
        (work / ".no-mistakes.yaml").write_text("no_ci: true\ncommands:\n  lint: make lint\ngates:\n- name: unit\n  after: test\n  command: make test\n"
                                                "- name: pr-agent-review\n  after: review\n  command: run-review\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n  lint: \"make lint && baseline size . && baseline scan .\"\n"
            "gates:\n- name: unit\n  after: test\n  command: make test\n"))

    @staticmethod
    def check_line(work, rule_id):
        return [l for l in baseline(work, "check").stdout.splitlines() if " %s " % rule_id in l][0]

    def commit_gate(self, work, text):
        (work / ".no-mistakes.yaml").write_text(text)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate")

    def test_commands_keys_at_four_spaces_keep_their_indent_for_lint_and_test(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test"}))
        self.commit_gate(work, "no_ci: true\ncommands:\n    lint: make lint\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n    test: \"swift test\"\n    lint: \"make lint && baseline size . && baseline scan .\"\n"
            "gates:\n  - name: docs-check\n    after: lint\n    command: x\n"))

    def test_a_missing_lint_line_is_added_at_the_indent_of_the_other_commands(self):
        work = make(self.tmp, "docs")
        self.commit_gate(work, "no_ci: true\ncommands:\n    test: make test\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n    lint: \"baseline size . && baseline scan .\"\n    test: make test\n"
            "gates:\n  - name: docs-check\n    after: lint\n    command: x\n"))

    def test_a_comment_at_the_left_margin_does_not_end_the_commands_section(self):
        work = make(self.tmp, "docs")
        self.commit_gate(work, "no_ci: true\ncommands:\n#  test: make test\n  lint: make lint\n"
                               "gates:\n  - name: docs-check\n    after: lint\n    command: x\n")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), (
            "no_ci: true\ncommands:\n#  test: make test\n  lint: \"make lint && baseline size . && baseline scan .\"\n"
            "gates:\n  - name: docs-check\n    after: lint\n    command: x\n"))

    def test_an_inline_commands_value_is_left_for_the_owner(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test"}))
        gate = "no_ci: true\ncommands: {}\ngates:\n  - name: docs-check\n    after: lint\n    command: x\n"
        self.commit_gate(work, gate)
        result = baseline(work, "apply")
        self.assertIn("needs you: commands is written inline; write it as a block", result.stdout)
        self.assertEqual((work / ".no-mistakes.yaml").read_text(), gate)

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


class SizeWarningLine(Sandbox):
    """Intent: the approved part 13 adds a 900-line warning line; a file listed at setup may not grow past it."""

    def test_a_file_between_900_and_1000_lines_warns_and_passes(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        result = baseline(work, "size")
        self.assertEqual(result.stdout.splitlines()[0], "note: mid.go has 950 lines, past the 900-line warning line; split it before it reaches 1000")
        self.assertEqual(result.returncode, 0)

    def test_a_listed_file_past_the_warning_line_may_not_grow(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        run(work, "git", "add", "-A")
        (work / ".baseline-long-files").write_text("mid.go\t950\n")
        (work / "mid.go").write_text("x\n" * 960)
        result = baseline(work, "size")
        self.assertIn("fail: mid.go grew from 950 to 960 lines", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_apply_lists_files_over_the_warning_line(self):
        work = make(self.tmp, "go")
        (work / "mid.go").write_text("x\n" * 950)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: a long file")
        baseline(work, "apply")
        self.assertIn("mid.go\t950\n", (work / ".baseline-long-files").read_text())


class QuickCheckNightlyAndFleet(Sandbox):
    """Intent: the approved part 13 adds quick-check, test-picker and nightly-suite rules and a fleet command."""

    def profile(self, work, **values):
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_text(json.dumps(values))

    def test_quick_check_must_be_named_in_the_profile_and_in_the_rule_file(self):
        work = make(self.tmp, "go")
        baseline(work, "apply")
        self.profile(work, quick_check="make quick")
        self.assertEqual(Apply.check_line(work, "quick-check"),
                         "GAP      12 quick-check      AGENTS.md does not name the quick check: make quick")
        (work / "AGENTS.md").write_text((work / "AGENTS.md").read_text() + "Quick check: `make quick`\n")
        self.assertEqual(Apply.check_line(work, "quick-check"), "PASS     12 quick-check      quick check: make quick")

    def test_picker_and_nightly_suite_need_a_name_or_a_stated_reason_once_tests_exist(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...")
        self.assertEqual(Apply.check_line(work, "test-picker"),
                         "GAP      13 test-picker      the profile names no test picker: add test_picker to .baseline/profile.json")
        self.profile(work, test_command="go test ./...", test_picker="none: the suite takes 3 seconds",
                     nightly_suite="scripts/nightly")
        self.assertEqual(Apply.check_line(work, "test-picker"), "PASS     13 test-picker      test picker: none: the suite takes 3 seconds")
        self.assertEqual(Apply.check_line(work, "nightly-suite"), "PASS     14 nightly-suite    nightly suite: scripts/nightly")

    def test_quick_check_none_and_a_nightly_none_beside_a_real_picker_are_gaps(self):
        work = make(self.tmp, "go")
        self.profile(work, test_command="go test ./...", quick_check="none: later", test_picker="scripts/pick",
                     nightly_suite="none: later")
        self.assertEqual(Apply.check_line(work, "quick-check"), "GAP      12 quick-check      the quick check has no none: name the command")
        self.assertEqual(Apply.check_line(work, "nightly-suite"),
                         "GAP      14 nightly-suite    the test picker skips tests on each push, so the nightly suite must run the full suite: name it")

    def fleet(self, names):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        first, second = self.tmp / "fleet-a", self.tmp / "fleet-b"
        first.mkdir()
        second.mkdir()
        shutil.copytree(work, first / "alpha")
        shutil.copytree(make(self.tmp, "go"), second / "beta")
        broken = make(self.tmp, "empty")
        (broken / ".baseline").mkdir()
        (broken / ".baseline" / "profile.json").write_text("{not json")
        shutil.copytree(broken, first / "delta")
        rules = self.tmp / "rules"
        shutil.copytree(ROOT, rules, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        data = json.loads((rules / "rules" / "rules.json").read_text())
        data["fleet_projects"] = names
        (rules / "rules" / "rules.json").write_text(json.dumps(data))
        self.folders = (first, second)
        return subprocess.run([sys.executable, "-I", "-B", str(rules / "bin" / "baseline"), "fleet"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={"HOME": str(self.tmp), "PATH": os.environ["PATH"],
                                                             "BASELINE_PROJECTS": os.pathsep.join(map(str, self.folders))})

    def test_fleet_searches_each_folder_and_one_broken_project_does_not_hide_the_rest(self):
        result = self.fleet(["alpha", "beta", "delta", "gamma"])
        self.assertEqual(result.stdout, (
            "WARNING  %-22s one-rule-file\n"
            "GAP      %-22s one-rule-file, gate-settings, push-hook, agent-no-push, no-secrets, size-limit, issue-first, tests-lint, quick-check\n"
            "ERROR    %-22s UsageError: .baseline/profile.json is not valid JSON\n"
            "MISSING  %-22s no git working copy in %s, %s\n"
            "fleet: 3 of 4 projects out of step or not found\n"
            "next: start one baseline task for each project listed as GAP or ERROR; clone each MISSING one or add its folder to BASELINE_PROJECTS\n")
            % ("alpha", "beta", "delta", "gamma", *self.folders))
        self.assertEqual(result.returncode, 1)

    def test_fleet_exits_0_when_every_project_is_in_step(self):
        result = self.fleet(["alpha"])
        self.assertEqual(result.stdout.splitlines()[-2:], ["fleet: 0 of 1 projects out of step or not found", "next: nothing to fix"])
        self.assertEqual(result.returncode, 0)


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
    only the Linux guard had. agent-skills no longer has test_idea_to_project, so its check names two files.
    """

    def test_names_the_gated_projects_one_per_line(self):
        result = baseline(self.tmp, "gated")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "agent-skills\nai-account-switcher\nbam\ncali\nworship-lineup\n"))

    def test_a_gated_repo_prints_each_check_as_one_json_list_of_words(self):
        result = baseline(self.tmp, "gated", "agent-skills")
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
            "praiselineup is not a gated project; gated: agent-skills, ai-account-switcher, bam, cali, worship-lineup\n"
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
    def hook(self, remote, *refs):
        lines = "".join("%s %s %s %s\n" % (r[0], "1" * 40, r[1], "0" * 40) for r in refs)
        return subprocess.run([str(ROOT / "hooks" / "pre-push"), remote, "url"], input=lines, capture_output=True, text=True)

    def test_direct_push_is_refused_and_the_gate_remote_is_allowed(self):
        ref = ("refs/heads/fix/a", "refs/heads/fix/a")
        direct = self.hook("origin", ref)
        self.assertEqual(direct.returncode, 1)
        self.assertIn("direct push to 'origin' refused", direct.stderr)
        self.assertEqual(self.hook("no-mistakes", ref).returncode, 0)

    def test_branch_names_follow_type_slash_topic(self):
        self.assertEqual(self.hook("no-mistakes", ("refs/heads/inf/build-baseline-87c8",) * 2).returncode, 0)
        bad = self.hook("no-mistakes", ("refs/heads/my-branch",) * 2)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("must be named <type>/<topic>", bad.stderr)

    def test_a_real_git_push_to_origin_is_refused_through_the_shim(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        env = {"BASELINE_HOME": str(ROOT)}
        pushed = run(work, "git", "push", "origin", "chore/baseline-setup", env=env)
        self.assertNotEqual(pushed.returncode, 0)
        self.assertIn("direct push to 'origin' refused", pushed.stderr)
        self.assertEqual(run(work, "git", "ls-remote", "--heads", "origin").stdout.split()[1:], ["refs/heads/main"])

    def test_this_projects_own_shim_runs_its_own_hook_on_a_computer_without_a_copy(self):
        work = self.tmp / "self"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(work)], check=True, capture_output=True)
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__"), dirs_exist_ok=True)
        remote = self.tmp / "self-remote.git"
        run(self.tmp, "git", "init", "-q", "--bare", str(remote))
        run(work, "git", "remote", "set-url", "origin", str(remote))
        run(work, "git", "config", "core.hooksPath", ".githooks")
        env = {"BASELINE_HOME": str(self.tmp / "none")}
        direct = run(work, "git", "push", "origin", "HEAD:refs/heads/fix/a", env=env)
        self.assertIn("direct push to 'origin' refused", direct.stderr)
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
        shown_lines = [l for l in ("# <Project name>" + shown).splitlines() if l != "(six rules, written by the program)"]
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
