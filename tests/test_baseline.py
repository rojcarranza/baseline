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
from tests.fixtures import (
    BASELINE,
    ROOT,
    SAMPLES,
    SYSTEM_ENV,
    baseline,
    fix_lines,
    make,
    run,
)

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
        self.assertEqual(len([l for l in lines if re.match(r"(PASS|GAP|WARNING|NOT YET)\s+\d+ ", l)]), 21)
        self.assertEqual(lines[21], "summary: 2 pass, 5 gap, 0 warning, 14 not yet")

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
        agents.write_text(agents.read_text().replace("baseline:start v3", "baseline:start v0"))
        run(work, "git", "commit", "-qam", "chore: age the block")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " one-rule-file " in l][0]
        self.assertEqual(line, "WARNING   1 one-rule-file    baseline block is v0, current is v3; starter placeholders remain in AGENTS.md: rewrite the baseline block to v3; replace each starter placeholder in AGENTS.md with the project's own text")

    def rule_file_line(self, extra):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text() + extra)
        self.work = work
        run(work, "git", "commit", "-qam", "chore: change the file")
        return [l for l in baseline(work, "check").stdout.splitlines() if " rule-file-small " in l][0]

    def test_rule_file_over_1200_words_warns(self):
        line = self.rule_file_line("word " * 1200)
        self.assertEqual(line, "WARNING   2 rule-file-small  AGENTS.md has 1373 words, over the 1200-word warning: prune AGENTS.md to 1200 words or fewer: keep what almost every session needs")
        self.assertEqual(fix_lines(self.work, "rule-file-small"), ["you: prune AGENTS.md to 1200 words or fewer: keep what almost every session needs"])

    def test_rule_file_over_1500_words_is_a_gap(self):
        line = self.rule_file_line("word " * 1500)
        self.assertEqual(line, "GAP       2 rule-file-small  AGENTS.md has 1673 words, over the 1500-word ceiling: prune AGENTS.md to 1200 words or fewer: keep what almost every session needs")
        self.assertEqual(fix_lines(self.work, "rule-file-small"), ["you: prune AGENTS.md to 1200 words or fewer: keep what almost every session needs"])

    def test_rule_file_naming_a_missing_path_is_a_gap_and_a_real_path_is_not(self):
        line = self.rule_file_line("See `docs/missing.md`, `README.md` and `docs/guide.md`, not `a b/c`, `src/*.go` or `https://x.test/a/b`.\n")
        self.assertEqual(line, "GAP       2 rule-file-small  AGENTS.md names paths that do not exist: docs/missing.md: correct or remove each path AGENTS.md names that does not exist")

    def gh_stub(self, body):
        stub = self.tmp / "gh"
        stub.write_bytes(("#!/bin/sh\n" + body).encode())
        # The reader is started as a program, which Windows cannot do with a script: sh runs it, by a path sh can read.
        return {"BASELINE_GITHUB_COMMAND": "sh " + stub.as_posix()}

    @staticmethod
    def settings_answer(words):
        # Like the real reader: only the bare-string query gets a bare line back, any other answer comes as key: value lines.
        return ('case "$*" in *\'"\\(.delete_branch_on_merge) \\(.private)"\'*) echo "%s";;\n'
                '*) echo "delete_branch_on_merge: true"; echo "private: false";; esac\n' % words)

    def github_line(self, env, fixes=False):
        work = make(self.tmp, "docs")
        run(work, "git", "remote", "set-url", "origin", "https://github.com/example/app.git")
        result = baseline(work, "check", "--github", env=env)
        if fixes:
            self.github_fixes = fix_lines(work, "github-settings", "--github", env=env)
        return [l for l in result.stdout.splitlines() if " github-settings " in l][0]

    def test_github_delete_merged_branches_off_is_a_gap(self):
        env = self.gh_stub(self.settings_answer("false true"))
        self.assertEqual(self.github_line(env, fixes=True), "GAP       8 github-settings  delete merged branches is off: turn on delete merged branches in the GitHub project settings; only after your click")
        self.assertEqual(self.github_fixes, ["you: turn on delete merged branches in the GitHub project settings; only after your click"])

    def no_classic_protection(self, rules_answer):
        # Classic protection answers 404 as GitHub does for a branch without it; the rules read gets the given lines and exit status.
        return self.gh_stub('case "$1" in *protection) echo "Branch not protected (HTTP 404)"; exit 1;;\n'
                            '*/rules/branches/main) %s;; esac\n' % rules_answer + self.settings_answer("true false"))

    def test_github_public_project_without_main_protection_is_a_gap(self):
        # An empty rule list, as GitHub answers for a public project with no ruleset on main.
        env = self.no_classic_protection('echo "rules:"; exit 0')
        self.assertEqual(self.github_line(env), "GAP       8 github-settings  public project: the main branch is not protected: protect the main branch in the GitHub project settings; only after your click")

    def test_github_public_project_with_main_protection_passes_without_reading_rulesets(self):
        env = self.gh_stub('echo "$1" >> "$0.calls"\n'
                           'case "$1" in *protection) echo "https://api.github.com/x/protection"; exit 0;; esac\n'
                           + self.settings_answer("true false"))
        self.assertEqual(self.github_line(env), "PASS      8 github-settings  delete merged branches is on; the main branch is protected")
        self.assertEqual((self.tmp / "gh.calls").read_text(), "repos/example/app\nrepos/example/app/branches/main/protection\n")

    def test_github_public_project_with_a_main_ruleset_passes(self):
        # Intent: a bug fix; a main branch guarded only by a ruleset read as unprotected. The rules are those a real project's ruleset held.
        env = self.no_classic_protection('echo "rules: deletion non_fast_forward pull_request"; exit 0')
        self.assertEqual(self.github_line(env), "PASS      8 github-settings  delete merged branches is on; a ruleset protects the main branch")

    def test_github_main_ruleset_with_neither_guard_is_a_gap_naming_both(self):
        # A Copilot code review ruleset alone applies a rule to main but guards nothing.
        env = self.no_classic_protection('echo "rules: copilot_code_review"; exit 0')
        self.assertEqual(self.github_line(env), "GAP       8 github-settings  public project: the rules on the main branch"
                                                " do not restrict deletions or block force pushes: in the GitHub project settings,"
                                                " make the main branch's rules restrict deletions and block force pushes; only after your click")

    def test_github_main_ruleset_that_allows_force_pushes_is_a_gap_naming_it(self):
        env = self.no_classic_protection('echo "rules: deletion pull_request"; exit 0')
        self.assertEqual(self.github_line(env), "GAP       8 github-settings  public project: the rules on the main branch do not block force pushes: in the GitHub project settings, "
                                                "make the main branch's rules block force pushes; only after your click")

    def test_github_rules_read_failure_names_the_reader_message(self):
        env = self.no_classic_protection('echo "No server is currently available to service your request. (HTTP 503)"; exit 1')
        self.assertEqual(self.github_line(env), "NOT YET   8 github-settings  GitHub could not be read: "
                                                "No server is currently available to service your request. (HTTP 503)")

    def test_github_rules_answer_in_another_form_is_said_apart(self):
        # gh-axi's own form for the rule list when it is asked for no bare string.
        env = self.no_classic_protection('echo "[1]{type,ruleset_source_type,ruleset_source,ruleset_id}:"; '
                                         'echo "  deletion,Repository,example/app,23649784"; exit 0')
        self.assertEqual(self.github_line(env), "NOT YET   8 github-settings  GitHub answered in a form baseline cannot read")

    def test_github_private_project_with_the_setting_on_passes_with_one_read(self):
        env = self.gh_stub('echo "$*" >> "$0.calls"\n' + self.settings_answer("true true"))
        self.assertEqual(self.github_line(env), "PASS      8 github-settings  delete merged branches is on")
        self.assertEqual((self.tmp / "gh.calls").read_text().count("\n"), 1)

    def test_github_read_failure_names_the_reader_message_not_sign_in(self):
        env = self.gh_stub('echo "rate limit exceeded"; exit 1\n')
        self.assertEqual(self.github_line(env), "NOT YET   8 github-settings  GitHub could not be read: rate limit exceeded")

    def test_github_unreadable_answer_is_said_apart(self):
        env = self.gh_stub('echo "delete_branch_on_merge: true"; echo "private: false"\n')
        self.assertEqual(self.github_line(env), "NOT YET   8 github-settings  GitHub answered in a form baseline cannot read")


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

    def test_apply_commits_a_hand_written_profile_with_the_setup(self):
        work = make(self.tmp, "swift")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps({"test_command": "swift test", "lint_steps": {"swiftlint": "swiftlint"}}))
        baseline(work, "apply")
        self.assertEqual(run(work, "git", "show", "--stat", "--format=", "HEAD").stdout.count(".baseline/profile.json"), 1)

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

    def test_apply_moves_a_set_up_projects_old_crew_push_lines_to_baseline_gate(self):
        """Intent: BASE-46 part one-gate, apply rewrites set-up projects' crew push lines to run baseline gate."""
        work = make(self.tmp, "docs")
        (work / "AGENTS.md").write_text(
            "# Notes\n\n## Branches\n\n- Agents run the gate with `no-mistakes axi run --skip pr,document,ci,test`, then stop.\n"
            "- People push with `git push -o no-mistakes.skip=pr,document,ci,test no-mistakes <branch>`.\n"
            "- Run `no-mistakes axi run --intent-file <file> --skip pr,document,ci,test,intent,review,push`, then `git push origin <branch>`.\n"
            "- If it conflicts, run git rebase --skip to drop it.\n")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "docs: agents")
        baseline(work, "apply")
        text = (work / "AGENTS.md").read_text()
        self.assertEqual(text.split("<!-- baseline:start")[0], (
            "# Notes\n\n## Branches\n\n- Agents run the gate with `baseline gate`, then stop.\n"
            "- People push with `baseline gate`.\n"
            "- Run `baseline gate`, then `git push origin <branch>`.\n"
            "- If it conflicts, run git rebase --skip to drop it.\n"))
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_apply_narrows_its_old_push_deny_and_keeps_the_projects_entries(self):
        """Intent: the owner's choice for the agent's push rule: deny only pushes that skip the push hook.

        Apply removes only its former Bash(git push:*), keeps a project's own entries, and the agent-no-push rule gaps until it does.
        """
        work = make(self.tmp, "docs")
        (work / ".claude").mkdir()
        (work / ".claude" / "settings.json").write_text(json.dumps({"permissions": {
            "allow": ["Bash(ls:*)"], "deny": ["Bash(git push:*)", "Bash(git push origin:*)"]}}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: agent settings")
        agent_no_push = lambda: next(l for l in baseline(work, "check").stdout.splitlines() if " agent-no-push " in l)
        self.assertEqual(agent_no_push(), "GAP       4 agent-no-push    deny rule Bash(git push:*) blocks every push: narrow the deny rule to Bash(git push *--no-v*)")
        self.assertEqual(fix_lines(work, "agent-no-push"), ["apply: narrow the deny rule to Bash(git push *--no-v*)"])
        baseline(work, "apply")
        self.assertEqual(json.loads((work / ".claude" / "settings.json").read_text()), {"permissions": {
            "allow": ["Bash(ls:*)"],
            "deny": ["Bash(git push origin:*)", "Bash(git push *--no-v*)"]}})
        self.assertEqual(agent_no_push(), "PASS      4 agent-no-push    agent deny rule for git push --no-verify")
        self.assertEqual(baseline(work, "apply").stdout.splitlines()[0], "nothing to do: every piece apply writes is already in place")

    def test_apply_replaces_the_full_word_push_deny_that_let_shortened_flags_through(self):
        """Intent: the captain asked that the deny rule also refuse git's shortened forms such as --no-veri.

        An earlier apply wrote Bash(git push *--no-verify*); git accepts --no-veri, which that entry does not match.
        """
        work = make(self.tmp, "docs")
        (work / ".claude").mkdir()
        (work / ".claude" / "settings.json").write_text(json.dumps({"permissions": {
            "deny": ["Bash(git push *--no-verify*)", "Bash(git push origin:*)"]}}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: agent settings")
        agent_no_push = lambda: next(l for l in baseline(work, "check").stdout.splitlines() if " agent-no-push " in l)
        self.assertEqual(agent_no_push(), "GAP       4 agent-no-push    deny rule Bash(git push *--no-verify*) lets git's shortened forms such as --no-veri through: replace it with Bash(git push *--no-v*)")
        baseline(work, "apply")
        self.assertEqual(json.loads((work / ".claude" / "settings.json").read_text()), {"permissions": {
            "deny": ["Bash(git push origin:*)", "Bash(git push *--no-v*)"]}})
        self.assertTrue(agent_no_push().startswith("PASS"))

    def test_projects_own_pre_push_hook_is_never_replaced(self):
        work = make(self.tmp, "purity-armor")
        result = baseline(work, "apply")
        self.assertIn("needs you: .githooks/pre-push is the project's own hook", result.stdout)
        self.assertEqual((work / ".githooks" / "pre-push").read_text(), "#!/bin/sh\nexit 0\n")
        self.assertEqual(result.returncode, 1)

    @staticmethod
    def check_line(work, rule_id):
        return [l for l in baseline(work, "check").stdout.splitlines() if " %s " % rule_id in l][0]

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
        self.assertEqual(line, "GAP       5 no-secrets       1 suspected secrets: run baseline scan to list them; remove and rotate each secret and keep it in Infisical; a line that is not a secret takes baseline:allow-secret, which is the owner's call")
        self.assertEqual(fix_lines(work, "no-secrets"), [
            ("you: run baseline scan to list them; remove and rotate each secret and keep it in Infisical; "
             "a line that is not a secret takes baseline:allow-secret, which is the owner's call")])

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
            # Windows finds a program by its extension, and a .cmd file counts as one.
            stub = bin_dir / (tool + (".cmd" if os.name == "nt" else ""))
            stub.write_bytes(b"#!/bin/sh\n")
            stub.chmod(0o755)
        return bin_dir

    def doctor(self, home, stubs):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(BASELINE), "doctor"], capture_output=True, text=True,
            stdin=subprocess.DEVNULL,
            env={"HOME": str(home), "USERPROFILE": str(home), "PATH": str(stubs), "BASELINE_HOME": str(home / ".baseline"),
                 **SYSTEM_ENV})

    def test_lists_ten_tools_and_pieces_and_installs_nothing(self):
        home = self.tmp / "home"
        home.mkdir()
        stubs = self.stub_path(["gh-axi", "git", "python3"])
        before = sorted(p.name for p in self.tmp.rglob("*"))
        result = self.doctor(home, stubs)
        lines = result.stdout.splitlines()
        tools = [l.split()[:2] for l in lines[:10]]
        self.assertEqual(tools, [
            ["missing", "backpass"], ["missing", "kun"], ["missing", "lavish-axi"],
            ["missing", "quota-axi"], ["missing", "chrome-devtools-axi"], ["present", "gh-axi"],
            ["missing", "vision"], ["missing", "treehouse"], ["missing", "tasks-axi"], ["missing", "cargo-llvm-cov"]])
        self.assertEqual([l.split()[0] for l in lines[10:16]],
                         ["missing", "missing", "missing", "missing", "missing", "present"])
        self.assertEqual([l.split()[1] for l in lines[10:16]],
                         ["baseline", "baseline", "personal", "git", "infisical", "python"])
        # Intent: baseline installs without the owner's dotfiles, so doctor sends a missing copy or command
        # to the project's own install script and claims no other tool.
        self.assertEqual(lines[10], "missing  baseline copy        run install.sh from the baseline project's README")
        self.assertEqual(lines[11], "missing  baseline on PATH     run install.sh from the baseline project's README")
        self.assertEqual(lines[0], "missing  backpass             not installed by baseline")
        self.assertEqual(lines[-1], "next: add the 14 missing items")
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
        self.assertEqual(lines[1], "present  kun                  %s" % (home / ".claude" / "skills" / "kun"))
        self.assertEqual(lines[6], "missing  vision               a skill in ~/.claude/skills, not installed by baseline")
        self.assertEqual(lines[-1], "next: add the 14 missing items")


class Gated(Sandbox):
    """Intent: the push guards read the gated projects and their checks from baseline, and the public rules name no project.

    The list lives in gated.json in the baseline config folder of each computer, beside the watch list; these projects are made-up names.
    """

    def setUp(self):
        super().setUp()
        self.gated_projects = {
            "alpha": {"checks": [["python3", "-m", "unittest", "test_one"], ["python3", "tools/sync.py", "--check"]]},
            "beta": {"checks": [["go", "vet", "./..."], ["sh", "-c", "go run ./tools/gendocs && git diff --exit-code docs"]]},
            "gamma": {"checks": [["make", "lint", "test"]]},
        }
        self.config = self.tmp / "config"
        self.home = self.config / "baseline"
        self.home.mkdir(parents=True)
        self.write(self.gated_projects)

    def write(self, data):
        (self.home / "gated.json").write_text(data if isinstance(data, str) else json.dumps(data))

    def gated(self, *args):
        return baseline(self.tmp, "gated", *args, env={"XDG_CONFIG_HOME": str(self.config)})

    def test_the_public_rules_name_no_gated_project(self):
        self.assertNotIn("gated_projects", load_rules())

    def test_names_the_gated_projects_one_per_line(self):
        result = self.gated()
        self.assertEqual((result.returncode, result.stdout), (0, "alpha\nbeta\ngamma\n"))

    def test_a_gated_repo_prints_each_check_as_one_json_list_of_words(self):
        result = self.gated("alpha")
        self.assertEqual(result.returncode, 0)
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()], [
            ["python3", "-m", "unittest", "test_one"],
            ["python3", "tools/sync.py", "--check"]])

    def test_a_shell_check_stays_one_word(self):
        lines = self.gated("beta").stdout.splitlines()
        self.assertEqual(json.loads(lines[1]), ["sh", "-c", "go run ./tools/gendocs && git diff --exit-code docs"])

    def test_a_repo_that_is_not_gated_exits_1_and_names_the_gated_ones(self):
        result = self.gated("delta")
        self.assertEqual((result.returncode, result.stdout), (1, (
            "delta is not a gated project; gated: alpha, beta, gamma\n"
            "next: a project gets push checks from an entry in %s\n" % (self.home / "gated.json"))))

    def test_two_repo_names_are_a_usage_error(self):
        result = self.gated("alpha", "beta")
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (2, "error: gated takes at most one repo name"))

    def test_a_check_written_as_one_string_is_refused_for_every_repo(self):
        self.write({**self.gated_projects, "beta": {"checks": ["go vet ./..."]}})
        for args in ((), ("gamma",)):
            with self.subTest(args=args):
                result = self.gated(*args)
                self.assertEqual((result.returncode, result.stdout), (2, (
                    "error: gated.json: gated project 'beta' needs checks: a list of commands, each a list of words\n"
                    "next: fix gated.json in %s; no push guard can read it until then\n" % self.home)))

    def test_a_computer_with_no_gated_json_exits_2_with_the_file_to_write(self):
        (self.home / "gated.json").unlink()
        result = self.gated()
        self.assertEqual((result.returncode, result.stdout), (2, (
            "error: gated.json: no gated projects are listed\n"
            "next: fix gated.json in %s; no push guard can read it until then\n" % self.home)))


class NoCommand(Sandbox):
    def test_state_summary_and_link_without_reading_stdin(self):
        work = make(self.tmp, "purity-armor")
        # An open pipe nobody writes to: a program that reads stdin blocks until the timeout.
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(BASELINE)], cwd=work, stdin=subprocess.PIPE,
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
    def hook(self, remote, *refs, sha="f6752d19c854c943d04f45b8a34e9741f6766561"):
        lines = "".join("%s %s %s %s\n" % (r[0], sha, r[1], "0" * 40) for r in refs)
        # The temporary folder keeps the hook out of the gate's run worktree when the gate runs these tests.
        # git runs a hook through sh, so sh starts it here too: Windows cannot start a script as a program.
        return subprocess.run(["sh", str(ROOT / "hooks" / "pre-push"), remote, "url"], input=lines, capture_output=True, text=True,
                              cwd=self.tmp, env=fixtures.clean_environ())

    def test_no_second_tool_remote_is_allowed(self):
        """Intent: BASE-46 part one-gate and the owner's direction that no-mistakes is never run: its remote is any other remote."""
        result = self.hook("no-mistakes", ("refs/heads/fix/a", "refs/heads/fix/a"))
        self.assertEqual((result.returncode, result.stderr), (1, (
            "baseline: push to 'no-mistakes' refused: a branch goes through the gate, then to origin.\n"
            "baseline: run the gate first: baseline gate\n"
            "baseline: then push the same commit: git push origin <branch>\n")))

    def test_another_remote_is_refused_with_the_crew_flow(self):
        """Intent: issue #67 and BASE-46 part one-gate. The refusal names the crew flow's two steps, baseline gate and a push to origin."""
        result = self.hook("upstream", ("refs/heads/inf/a-topic", "refs/heads/inf/a-topic"))
        self.assertEqual((result.returncode, result.stderr), (1, (
            "baseline: push to 'upstream' refused: a branch goes through the gate, then to origin.\n"
            "baseline: run the gate first: baseline gate\n"
            "baseline: then push the same commit: git push origin <branch>\n")))

    def test_origin_still_refuses_a_misnamed_branch_and_a_tag(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        env = {"BASELINE_HOME": str(ROOT)}
        for ref in ("refs/heads/my-branch", "refs/tags/v1"):
            with self.subTest(ref=ref):
                pushed = run(work, "git", "push", "origin", "HEAD:" + ref, env=env)
                self.assertEqual(pushed.returncode, 1)
                self.assertIn("must be named <type>/<topic>", pushed.stderr)

    def test_this_projects_own_shim_runs_its_own_hook_on_a_computer_without_a_copy(self):
        work = self.tmp / "self"
        subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(work)], check=True, capture_output=True)
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__"), dirs_exist_ok=True)
        remote = self.tmp / "self-remote.git"
        run(self.tmp, "git", "init", "-q", "--bare", str(remote))
        run(work, "git", "remote", "set-url", "origin", str(remote))
        run(work, "git", "config", "core.hooksPath", ".githooks")
        # This project's own profile names ci, which asks the hook for no record; the copy goes back to local so
        # the hook's refusal is what runs.
        profile = work / ".baseline" / "profile.json"
        profile.write_text(json.dumps({k: v for k, v in json.loads(profile.read_text()).items() if k != "proof_owner"}))
        run(work, "git", "commit", "-q", "-a", "--allow-empty", "-m", "fix: a")
        env = {"BASELINE_HOME": str(self.tmp / "none")}
        direct = run(work, "git", "push", "origin", "HEAD:refs/heads/fix/a", env=env)
        self.assertIn("push of 'fix/a' to origin refused: no gate record for tree", direct.stderr)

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
        rendered = block.render(load_rules()).splitlines()
        marker_lines = [rendered[0], rendered[1], rendered[-1]]
        want = []
        for line in (ROOT / "templates" / "AGENTS.starter.md").read_text().splitlines():
            want += marker_lines if line == "{block}" else [line]
        self.assertEqual(shown_lines, want)

    def test_skill_uses_no_em_dash(self):
        for path in (ROOT / "skills" / "baseline" / "SKILL.md", ROOT / "README.md", ROOT / "CONTRIBUTING.md", *sorted((ROOT / "docs").glob("*.md"))):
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
