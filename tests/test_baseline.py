"""Sample projects run through the real program; each states the exact report it expects.

Intent source: AGS-21's approved part 1 spec (check, apply, doctor, scan, size, no-command state, README sync).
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
        self.assertEqual(len([l for l in lines if re.match(r"(PASS|GAP|WARNING|NOT YET)\s+\d+ ", l)]), 13)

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
        agents.write_text(agents.read_text().replace("baseline:start v1", "baseline:start v0"))
        run(work, "git", "commit", "-qam", "chore: age the block")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " one-rule-file " in l][0]
        self.assertEqual(line, "WARNING   1 one-rule-file    baseline block is v0, current is v1")

    def test_rule_file_over_200_lines_warns(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        agents = work / "AGENTS.md"
        agents.write_text(agents.read_text() + "filler line\n" * 200)
        run(work, "git", "commit", "-qam", "chore: grow the file")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " rule-file-small " in l][0]
        self.assertTrue(line.startswith("WARNING   2 rule-file-small  AGENTS.md has 22"), line)

    def test_github_read_uses_the_named_command(self):
        work = make(self.tmp, "docs")
        run(work, "git", "remote", "set-url", "origin", "https://github.com/example/app.git")
        stub = self.tmp / "gh"
        stub.write_text("#!/bin/sh\necho '{\"delete_branch_on_merge\": false}'\n")
        stub.chmod(0o755)
        result = baseline(work, "check", "--github", env={"BASELINE_GITHUB_COMMAND": str(stub)})
        line = [l for l in result.stdout.splitlines() if " github-settings " in l][0]
        self.assertEqual(line, "GAP       9 github-settings  delete merged branches is off; turn it on only after your click")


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
        result = baseline(work, "apply")
        self.assertEqual(result.returncode, 0)
        gate = (work / ".no-mistakes.yaml").read_text()
        self.assertIn('lint: "swiftlint && baseline size . && baseline scan ."', gate)
        self.assertIn('test: "swift test"', gate)
        self.assertEqual(run(work, "git", "show", "--stat", "--format=", "HEAD").stdout.count(".baseline/profile.json"), 1)

    def test_existing_gate_keeps_its_commands_and_gains_the_steps(self):
        work = make(self.tmp, "purity-armor")
        baseline(work, "apply")
        self.assertEqual((work / ".no-mistakes.yaml").read_text(),
                         'commands:\n  lint: "swiftlint && baseline size . && baseline scan ."\n  test: "swift test"\nreview:\n  conversation: true\nno_ci: true\n')

    def test_long_files_are_listed_and_may_shrink_but_not_grow(self):
        work = make(self.tmp, "go")
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1100)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: big file")
        baseline(work, "apply")
        self.assertEqual((work / ".baseline-long-files").read_text().splitlines()[2:], ["big.go\t1101"])
        self.assertEqual(baseline(work, "size").returncode, 0)
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1200)
        grew = baseline(work, "size")
        self.assertEqual(grew.returncode, 1)
        self.assertIn("fail: big.go grew from 1101 to 1201 lines", grew.stdout)
        (work / "big.go").write_text("package main\n" + "var x = 1\n" * 1050)
        shrunk = baseline(work, "size")
        self.assertEqual(shrunk.returncode, 0)
        self.assertIn("note: big.go shrank from 1101 to 1051 lines; update the list", shrunk.stdout)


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
        self.assertEqual(baseline(work, "size").stdout.splitlines()[-1], "size: 0 files over 1000 lines, 0 problems")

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

    def test_a_suspected_secret_is_a_gap_in_the_check(self):
        work = make(self.tmp, "docs")
        baseline(work, "apply")
        (work / "k.txt").write_text("token = '%s'\n" % ("ghp_" + "a" * 36))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: add")
        line = [l for l in baseline(work, "check").stdout.splitlines() if " no-secrets " in l][0]
        self.assertEqual(line, "GAP       6 no-secrets       1 suspected secrets; run baseline scan")


class Doctor(Sandbox):
    def stub_path(self, tools):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for tool in tools:
            (bin_dir / tool).write_text("#!/bin/sh\n")
            (bin_dir / tool).chmod(0o755)
        return bin_dir

    def test_lists_ten_tools_and_pieces_and_installs_nothing(self):
        home = self.tmp / "home"
        home.mkdir()
        stubs = self.stub_path(["no-mistakes", "gh-axi", "git", "python3"])
        before = sorted(p.name for p in self.tmp.rglob("*"))
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(BASELINE), "doctor"], capture_output=True, text=True,
            stdin=subprocess.DEVNULL,
            env={"HOME": str(home), "PATH": str(stubs), "BASELINE_HOME": str(home / ".baseline")})
        lines = result.stdout.splitlines()
        tools = [l.split()[:2] for l in lines[:10]]
        self.assertEqual(tools, [
            ["present", "no-mistakes"], ["missing", "backpass"], ["missing", "kun"], ["missing", "lavish-axi"],
            ["missing", "quota-axi"], ["missing", "chrome-devtools-axi"], ["present", "gh-axi"],
            ["missing", "vision"], ["missing", "treehouse"], ["missing", "tasks-axi"]])
        self.assertEqual([l.split()[0] for l in lines[10:16]], ["missing", "missing", "missing", "missing", "missing", "present"])
        self.assertEqual(lines[-1], "next: add the 13 missing items through your dotfiles project")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sorted(p.name for p in self.tmp.rglob("*")), before)


class NoCommand(Sandbox):
    def test_state_summary_and_link_without_reading_stdin(self):
        work = make(self.tmp, "purity-armor")
        result = subprocess.run(["python3", "-I", "-B", str(BASELINE)], cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=20)
        self.assertEqual(result.stdout, (EXPECTED / "no-command.txt").read_text())
        self.assertEqual(result.returncode, 0)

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
        self.assertEqual(len(re.findall(r"(?m)^\d+\. \*\*", hard)), 10)
        self.assertEqual(len(re.findall(r"(?m)^### \d+\. ", self.skill)), 8)
        self.assertEqual(len(re.findall(r"(?m)^Checklist before ", self.skill)), 2)

    def test_repeats_no_command_options(self):
        self.assertIsNone(re.search(r"(?<![\w-])--[a-z]", self.skill))

    def test_starter_template_matches_the_programs_template(self):
        template = (ROOT / "templates" / "AGENTS.starter.md").read_text()
        shown = self.skill.split("```\n# <Project name>")[1].split("```")[0]
        for line in template.splitlines():
            if line != "{block}":
                self.assertIn(line, "# <Project name>" + shown)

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
