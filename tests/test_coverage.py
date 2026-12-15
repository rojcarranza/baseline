"""Rule line-coverage: the lines a change adds or edits are run by a test, deleted, or marked.

Intent source: BASE-80's approved answer, built by BASE-83. `baseline coverage` reads a real coverage file
(LCOV from coverage.py 7.18, a Go cover profile from go 1.27, JaCoCo XML from jacoco-maven-plugin 0.8.12; each
file in tests/coverage_samples is the output of a real run of the head sources beside it), counts the change's
coverable lines against the default branch, lists each untested file:line, prints totals and never gates on
them. A marker `baseline:no-cover <reason>` leaves a line or block out and is listed. The gate measures in its
full test run, a ci-proof project's workflow runs the step after the test entry, and a picker-only local gate
names coverage_command or none.
Every expected line is typed by hand from the head sources' line numbers.
"""
import json
import shlex
import shutil
import time
import unittest

from baselinelib import coverage, gate
from baselinelib.project import Project, UsageError
from tests import test_baseline as base
from tests.fixtures import ROOT, baseline, fix_lines, run

SAMPLES = ROOT / "tests" / "coverage_samples"
PYTHON_TESTS = "python3 -m unittest discover"
COPY_LCOV = "cp %s coverage.lcov" % shlex.quote(str(SAMPLES / "python" / "coverage.lcov"))
NEXT = ("next: test the intent each untested line serves, delete it when no intent needs it, or mark it "
        "baseline:no-cover <reason>; never write a test only to cover a line")
# Built in two pieces so this file holds no marker of its own: the program would read one in a string as a marker.
MARK = "# " + "baseline:no-cover"
FILES = {"python": "coverage.lcov", "go": "cover.out", "java": "jacoco.xml"}


def joined(lines):
    """Lines as the program prints them: one per line, then the closing newline."""
    return "\n".join(lines)


PYTHON_REPORT = joined([
    "coverage: 11 of 13 changed lines run by a test (84.6%), 2 left out by baseline:no-cover",
    "untested: calc.py:10",
    "untested: calc.py:16",
    "marked: calc.py:21 runs only on Windows (2 lines)",
    "total: 88.5% of 26 lines in the coverage file run; printed, never gated",
    NEXT, ""])


def place(source, work):
    """Copy a sample's sources into a working copy. The Go and Java sources are stored with a .sample suffix, so the
    baseline project's own lint does not ask for a Go and a Java linter."""
    for path in sorted(source.rglob("*")):
        if path.is_file():
            target = work / path.relative_to(source).as_posix().removesuffix(".sample")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, target)


class Change(base.Sandbox):
    def change(self, kind, profile=None, name=None):
        """A repository whose origin/main holds the sample's base sources and whose branch holds the head sources;
        the sample's real coverage file sits beside them, untracked, as a test run leaves it."""
        folder = self.tmp / (name or kind)
        work = folder / "work"
        remote = folder / "remote.git"
        remote.mkdir(parents=True)
        run(folder, "git", "init", "-q", "--bare", str(remote))
        work.mkdir()
        run(work, "git", "init", "-q", "-b", "main")
        run(work, "git", "remote", "add", "origin", str(remote))
        place(SAMPLES / kind / "base", work)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: base")
        run(work, "git", "push", "-q", "origin", "main")
        run(work, "git", "checkout", "-qb", "inf/change")
        place(SAMPLES / kind / "head", work)
        (work / ".gitignore").write_text(FILES[kind] + "\n")
        (work / ".baseline").mkdir()
        (work / ".baseline" / "profile.json").write_text(json.dumps(
            {"test_command": PYTHON_TESTS, "coverage_file": FILES[kind], **(profile or {})}))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: head")
        shutil.copy(SAMPLES / kind / FILES[kind], work / FILES[kind])
        return work


class Reports(Change):
    def test_a_python_lcov_lists_untested_lines_and_leaves_out_the_marked_block(self):
        work = self.change("python")
        result = baseline(work, "coverage")
        self.assertEqual((result.returncode, result.stdout), (0, PYTHON_REPORT))

    def test_a_go_cover_profile_lists_untested_lines_and_names_a_test_file_it_does_not_hold(self):
        work = self.change("go")
        result = baseline(work, "coverage")
        self.assertEqual((result.returncode, result.stdout), (0, joined([
            "coverage: 4 of 6 changed lines run by a test (66.7%)",
            "untested: calc.go:11",
            "untested: calc.go:18",
            "note: not in the coverage file: calc_test.go",
            "total: 71.4% of 7 lines in the coverage file run; printed, never gated",
            NEXT, ""])))

    def test_a_jacoco_report_matches_a_package_path_to_the_source_folder(self):
        work = self.change("java")
        result = baseline(work, "coverage")
        self.assertEqual((result.returncode, result.stdout), (0, joined([
            "coverage: 3 of 5 changed lines run by a test (60.0%)",
            "untested: src/main/java/app/Calc.java:10",
            "untested: src/main/java/app/Calc.java:17",
            "note: not in the coverage file: src/test/java/app/CalcTest.java",
            "total: 62.5% of 8 lines in the coverage file run; printed, never gated",
            NEXT, ""])))

    def test_a_diff_prefix_setting_does_not_hide_the_changed_lines(self):
        work = self.change("python")
        env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.noprefix", "GIT_CONFIG_VALUE_0": "true"}
        self.assertEqual(baseline(work, "coverage", env=env).stdout, PYTHON_REPORT)

    def test_the_default_branch_itself_has_no_changed_lines(self):
        work = self.change("python")
        run(work, "git", "checkout", "-q", "main")
        shutil.copy(SAMPLES / "python" / "coverage.lcov", work / "coverage.lcov")
        (work / ".baseline").mkdir(exist_ok=True)
        (work / ".baseline" / "profile.json").write_text(json.dumps({"coverage_file": "coverage.lcov"}))
        result = baseline(work, "coverage")
        self.assertEqual((result.returncode, result.stdout), (0, joined([
            "coverage: no coverable changed lines",
            "total: 88.5% of 26 lines in the coverage file run; printed, never gated", ""])))

    def test_a_marker_with_no_reason_leaves_nothing_out_and_is_listed(self):
        work = self.change("python")
        text = (work / "calc.py").read_text().replace("  " + MARK + " runs only on Windows", "  " + MARK)
        (work / "calc.py").write_text(text)
        run(work, "git", "commit", "-qam", "fix: marker without a reason")
        result = baseline(work, "coverage")
        self.assertEqual(result.stdout.splitlines()[:5], [
            "coverage: 12 of 15 changed lines run by a test (80.0%)",
            "untested: calc.py:10", "untested: calc.py:16", "untested: calc.py:22",
            "no reason: calc.py:21 baseline:no-cover needs a reason, so it leaves nothing out"])
        self.assertIn("no reason: calc.py:21 baseline:no-cover needs a reason, so it leaves nothing out\n", result.stdout)
        self.assertNotIn("marked:", result.stdout)


class Unmeasurable(Change):
    """A report that cannot be made is a note with the way to fix it, and the report form passes, as the gate does:
    the captain chose that a measuring problem never turns a project's checks red."""

    def error(self, work, *args):
        result = baseline(work, "coverage", *args)
        self.assertEqual(result.returncode, 0)
        return result.stdout.splitlines()[0]

    def test_a_profile_with_no_coverage_file_says_to_add_one(self):
        work = self.change("python", {"coverage_file": "none: the tests start no program"})
        self.assertEqual(self.error(work),
                         "note: coverage not measured: the profile names no coverage_file to read: add coverage_file to .baseline/profile.json")

    def test_no_default_branch_to_compare_with_is_named(self):
        work = self.change("python")
        run(work, "git", "remote", "remove", "origin")
        run(work, "git", "branch", "-m", "main", "trunk")
        self.assertEqual(self.error(work),
                         "note: coverage not measured: no base branch resolves (tried origin/HEAD, origin/main, origin/master, main, master)")

    def test_a_branch_sharing_no_history_with_the_default_branch_is_named(self):
        work = self.change("python")
        run(work, "git", "checkout", "-q", "--orphan", "lone")
        run(work, "git", "commit", "-qm", "chore: unrelated")
        self.assertEqual(self.error(work), "note: coverage not measured: this branch shares no history with origin/main")

    def test_an_empty_base_option_is_a_usage_error(self):
        result = baseline(self.change("python"), "coverage", "--base=")
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (2, "error: coverage takes one --base=<ref>"))

    def test_a_missing_coverage_file_is_named(self):
        work = self.change("python")
        (work / "coverage.lcov").unlink()
        self.assertEqual(self.error(work),
                         "note: coverage not measured: the coverage file coverage.lcov is not there: run the tests with coverage first")

    def test_an_unreadable_file_is_named(self):
        work = self.change("python")
        (work / "coverage.lcov").write_text("hello\n")
        self.assertEqual(self.error(work),
                         "note: coverage not measured: the coverage file is not LCOV, a Go cover profile or JaCoCo XML")

    def test_the_refuse_form_still_raises_when_it_cannot_measure(self):
        work = self.change("python")
        (work / "coverage.lcov").unlink()
        project = Project(work)
        project.rules["coverage"] = {"form": "refuse", "min_changed_percent": 100}
        with self.assertRaises(UsageError):
            coverage.run(project, None, print)

    def test_a_cover_profile_line_that_is_not_one_is_refused(self):
        with self.assertRaises(UsageError):
            coverage.read("mode: set\nnot a block\n")


class Marks(unittest.TestCase):
    def test_a_marker_on_a_brace_block_leaves_out_its_closing_brace_which_llvm_and_v8_count(self):
        text = "\n".join([
            "fn drive() {",
            "    if windows() {  " + MARK.replace("# ", "// ") + " windows only",
            "        a();",
            "    }",
            "    b();",
            "}",
            ""])
        self.assertEqual(coverage.marks(text), ({2: ("windows only", {2, 3, 4})}, []))

    def test_a_marker_alone_on_a_comment_marks_the_next_code_block_by_indent(self):
        text = joined([
            "def drive():",
            "    " + MARK + " windows only",
            "    if windows():",
            "        a = 1",
            "",
            "        b = 2",
            "    return 3",
            ""])
        self.assertEqual(coverage.marks(text), ({3: ("windows only", {3, 4, 5, 6})}, []))

    def test_a_marker_after_a_line_that_opens_no_block_marks_that_line_only(self):
        text = "x = 1  " + MARK + " unreachable here\n    y = 2\n"
        self.assertEqual(coverage.marks(text), ({1: ("unreachable here", {1})}, []))

    def test_a_marker_with_no_code_after_it_marks_nothing(self):
        self.assertEqual(coverage.marks("x = 1\n" + MARK + " nothing follows\n"), ({}, []))

    def test_text_that_only_names_the_marker_marks_nothing(self):
        self.assertEqual(coverage.marks('MARKER = "baseline:no-cover"\n'), ({}, []))


class Read(unittest.TestCase):
    def test_a_cobertura_xml_is_refused_not_read_as_an_empty_jacoco_report(self):
        with self.assertRaises(UsageError) as raised:
            coverage.read((SAMPLES / "python" / "coverage.xml").read_text())
        self.assertEqual(str(raised.exception), "the XML coverage file is coverage, not JaCoCo: write JaCoCo's jacoco.xml, or LCOV")

    def test_a_file_name_matches_exactly_before_any_deeper_file_of_the_same_name(self):
        files = {"tests/conftest.py": {1: 0}, "conftest.py": {1: 1}, "/abs/proj/conftest.py": {1: 5}}
        self.assertEqual(coverage.find(files, "conftest.py"), {1: 1})
        deeper = {"mod/cmd/x/main.go": {1: 0}, "mod/main.go": {1: 1}}
        self.assertEqual(coverage.find(deeper, "main.go"), {1: 1})
        self.assertEqual(coverage.find({"lib.rs": {1: 1}, "a/lib.rs": {1: 2}}, "crates/a/lib.rs"), {1: 2})


    def test_a_jacoco_file_is_named_by_package_and_source(self):
        files = coverage.read((SAMPLES / "java" / "jacoco.xml").read_text())
        self.assertEqual(files, {"app/Calc.java": {3: 0, 5: 4, 9: 2, 10: 0, 12: 4, 16: 2, 17: 0, 19: 2}})

    def test_a_go_profile_counts_the_lines_of_each_block_but_not_a_line_it_ends_before(self):
        files = coverage.read((SAMPLES / "go" / "cover.out").read_text())
        self.assertEqual(files, {"example.invalid/app/calc.go": {6: 1, 10: 1, 11: 0, 13: 1, 17: 1, 18: 0, 20: 1}})


class Refuse(Change):
    def test_a_rule_form_of_refuse_fails_a_change_under_its_minimum(self):
        work = self.change("python")
        project = Project(work)
        project.rules["coverage"] = {"form": "refuse", "min_changed_percent": 90}
        lines = []
        self.assertEqual(coverage.run(project, None, lines.append), 1)
        self.assertEqual(lines[0], "coverage: 11 of 13 changed lines run by a test (84.6%), 2 left out by baseline:no-cover")
        project.rules["coverage"]["min_changed_percent"] = 80
        self.assertEqual(coverage.run(project, None, lines.append), 0)

    def test_the_shipped_rule_form_reports_and_never_refuses(self):
        self.assertEqual(Project(ROOT).rules["coverage"]["form"], "report")

    def test_a_file_that_cannot_be_read_raises_a_usage_error(self):
        with self.assertRaises(UsageError):
            coverage.read("<report><package name='a'><sourcefile name='b'><line nr='x' ci='1'/></sourcefile></package>")


class Gate(Change):
    """The gate measures in its full test run. The test entry here copies a real coverage file into place, which is
    what a suite run under coverage.py leaves, so the gate's own reading is what is under test."""

    def gate_project(self, profile, name="python"):
        work = self.change("python", {"test_command": COPY_LCOV, **profile}, name=name)
        (work / "coverage.lcov").unlink()
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: gate profile")
        return work

    def test_the_gate_lists_untested_lines_after_its_tests_and_still_passes(self):
        work = self.gate_project({})
        result = baseline(work, "gate")
        lines = [l for l in result.stdout.splitlines() if not l.startswith("hook:")]
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(lines[0], r"^lint   pass \(\d+\.\d s\)$")
        self.assertRegex(lines[1], r"^tests  pass \(\d+\.\d s\)$")
        self.assertRegex(lines[2], r"^cover  pass \(\d+\.\d s\)$")
        self.assertEqual(lines[3:10], [
            "  coverage: 11 of 13 changed lines run by a test (84.6%), 2 left out by baseline:no-cover",
            "  untested: calc.py:10",
            "  untested: calc.py:16",
            "  marked: calc.py:21 runs only on Windows (2 lines)",
            "  total: 88.5% of 26 lines in the coverage file run; printed, never gated",
            "  " + NEXT,
            "gate: passed; record written for tree " + run(work, "git", "rev-parse", "HEAD^{tree}").stdout.strip()])

    def test_a_test_run_that_wrote_no_coverage_file_is_a_note_never_a_stale_reading(self):
        work = self.gate_project({"test_command": "true"})
        shutil.copy(SAMPLES / "python" / "coverage.lcov", work / "coverage.lcov")
        run(work, "git", "add", "-Af")
        run(work, "git", "commit", "-qm", "chore: a committed coverage file from an earlier run")
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("  note: coverage not measured: the test run did not write coverage.lcov\n", result.stdout)
        self.assertNotIn("untested:", result.stdout)

    def test_a_failing_coverage_command_or_an_unreadable_file_is_a_note_and_the_gate_still_passes(self):
        picker = {"test_picker": "baseline tests", "picker": {"test_files": ["test_*.py"], "run": "true {files}",
                                                              "run_all": "true", "budget_seconds": 60}}
        work = self.gate_project({**picker, "coverage_command": "echo no >&2; exit 3"})
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.splitlines()[3:5], [
            "  note: coverage not measured: `echo no >&2; exit 3` exited 3", "  no"])
        work = self.gate_project({"test_command": "echo hello > coverage.lcov"}, name="junk")
        junk = baseline(work, "gate")
        self.assertEqual(junk.returncode, 0, junk.stdout)
        self.assertIn("  note: coverage not measured: the coverage file is not LCOV, a Go cover profile or JaCoCo XML\n", junk.stdout)

    def test_under_the_refuse_form_a_failure_to_measure_fails_the_gate_step(self):
        work = self.gate_project({"test_command": "true"})
        project = Project(work)
        project.rules["coverage"] = {"form": "refuse", "min_changed_percent": 100}
        code, lines = gate._cover(project, time.time())
        self.assertEqual((code, lines), (1, ["note: coverage not measured: the test run did not write coverage.lcov"]))
        (work / "coverage.lcov").write_text("hello\n")
        code, lines = gate._cover(project, time.time() - 60)
        self.assertEqual((code, lines), (1, ["note: coverage not measured: the coverage file is not LCOV, a Go cover profile or JaCoCo XML"]))

    def test_a_picker_only_gate_measures_nothing_until_a_full_suite_command_is_named(self):
        picker = {"test_picker": "baseline tests", "picker": {"test_files": ["test_*.py"], "run": "true {files}", "run_all": "true",
                                                              "budget_seconds": 60}}
        work = self.gate_project(picker)
        without = baseline(work, "gate")
        self.assertEqual(without.returncode, 0, without.stdout)
        self.assertNotIn("cover", without.stdout)
        work = self.gate_project({**picker, "coverage_command": COPY_LCOV}, name="named")
        result = baseline(work, "gate")
        self.assertIn("  untested: calc.py:10\n", result.stdout)


class Rule(Change):
    LINE = "21 line-coverage    "

    def line(self, work):
        return next(l for l in baseline(work, "check").stdout.splitlines() if self.LINE in l)

    def test_no_coverage_file_named_is_a_gap(self):
        work = self.change("python")
        profile = json.loads((work / ".baseline" / "profile.json").read_text())
        del profile["coverage_file"]
        (work / ".baseline" / "profile.json").write_text(json.dumps(profile))
        self.assertEqual(self.line(work), "GAP      21 line-coverage    "
                         "the profile names no coverage file: add coverage_file: the file the coverage tool writes, or none: <reason>")
        self.assertEqual(fix_lines(work, "line-coverage"), ["profile: add coverage_file: the file the coverage tool writes, or none: <reason>"])

    def test_a_coverage_file_that_is_not_text_or_leaves_the_project_is_a_gap(self):
        not_text = self.change("python", {"coverage_file": 3})
        self.assertEqual(self.line(not_text), "GAP      21 line-coverage    coverage_file in .baseline/profile.json is not text: make coverage_file text: a file path in the project, or none: <reason>")
        self.assertEqual(fix_lines(not_text, "line-coverage"), ["profile: make coverage_file text: a file path in the project, or none: <reason>"])
        for name, file in (("up", "../coverage.lcov"), ("abs", "/tmp/coverage.lcov")):
            work = self.change("python", {"coverage_file": file}, name=name)
            self.assertEqual(self.line(work),
                             "GAP      21 line-coverage    coverage_file in .baseline/profile.json must be a file path inside the project: make coverage_file a file path inside the project")
            self.assertEqual(fix_lines(work, "line-coverage"), ["profile: make coverage_file a file path inside the project"])

    def test_a_coverage_file_git_does_not_ignore_is_a_gap_because_the_gate_would_refuse_the_next_run(self):
        work = self.change("python")
        (work / ".gitignore").write_text("")
        self.assertEqual(self.line(work), "GAP      21 line-coverage    git does not ignore coverage.lcov, so "
                         "the gate refuses the next run: add coverage.lcov, and the coverage tool's data files, to .gitignore")
        self.assertEqual(fix_lines(work, "line-coverage"), ["you: add coverage.lcov, and the coverage tool's data files, to .gitignore"])

    def test_a_local_gate_that_runs_the_full_suite_passes(self):
        self.assertEqual(self.line(self.change("python")), "PASS     21 line-coverage    "
                         "the gate's test run writes coverage.lcov and the gate reads it")

    def test_none_with_a_reason_passes_as_written(self):
        work = self.change("python", {"coverage_file": "none: windows-only tooling"})
        self.assertEqual(self.line(work), "PASS     21 line-coverage    changed-line coverage: none: windows-only tooling")

    def test_a_picker_only_gate_needs_coverage_command_or_none(self):
        picker = {"test_picker": "baseline tests"}
        only = self.change("python", picker)
        self.assertEqual(self.line(only), "GAP      21 line-coverage    the gate runs only the test picker, so coverage needs a full-suite run: add coverage_command: the full-suite run that writes coverage.lcov, or none: <reason>")
        self.assertEqual(fix_lines(only, "line-coverage"),
                         ["profile: add coverage_command: the full-suite run that writes coverage.lcov, or none: <reason>"])
        full = self.change("python", {**picker, "coverage_command": "make coverage"}, name="full")
        self.assertEqual(self.line(full), "PASS     21 line-coverage    "
                         "the gate runs coverage_command, a full-suite run, and reads coverage.lcov")
        none = self.change("python", {**picker, "coverage_command": "none: the suite takes seconds"}, name="none")
        self.assertEqual(self.line(none), "PASS     21 line-coverage    "
                         "changed-line coverage: coverage_command is none: the suite takes seconds")

    def workflow(self, steps):
        return ("name: ci\non:\n  pull_request:\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
                "      - uses: actions/checkout@v4\n" + steps)

    def ci(self, steps, name):
        work = self.change("python", {"proof_owner": "ci:.github/workflows/ci.yml"}, name=name)
        (work / ".github" / "workflows").mkdir(parents=True)
        (work / ".github" / "workflows" / "ci.yml").write_text(self.workflow(steps))
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "ci: workflow")
        return work

    def test_a_ci_workflow_must_run_the_coverage_step_after_the_test_entry(self):
        test, cover = "      - run: %s\n" % PYTHON_TESTS, "      - run: baseline coverage\n"
        self.assertEqual(self.line(self.ci(test + cover, "after")), "PASS     21 line-coverage    "
                         ".github/workflows/ci.yml runs baseline coverage after the test entry and reads coverage.lcov")
        gap = "GAP      21 line-coverage    the claimed workflow .github/workflows/ci.yml does not run baseline coverage after the test entry: add a step to .github/workflows/ci.yml that runs baseline coverage after the test entry"
        self.assertEqual(self.line(self.ci(test, "missing")), gap)
        self.assertEqual(self.line(self.ci(cover + test, "before")), gap)
        self.assertEqual(self.line(self.ci("      - run: %s && baseline coverage\n" % PYTHON_TESTS, "same-line")),
                         "PASS     21 line-coverage    "
                         ".github/workflows/ci.yml runs baseline coverage after the test entry and reads coverage.lcov")


if __name__ == "__main__":
    unittest.main()
