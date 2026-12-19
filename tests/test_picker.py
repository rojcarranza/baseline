"""Tests for baseline tests, the test picker.

Intent: the accepted plan's part 10 - a gate test entry that runs only edited tests and tests reading a
changed file within a per-project time budget, everything on an empty, unreadable or shared-setup change,
and by target and class for iPhone projects - and part 18's runs of edited test files three times and alone once.
"""
import json
import os
import sys
import time
from unittest import mock

from baselinelib import picker
from baselinelib.project import UsageError
from tests import test_baseline as base
from tests.fixtures import BASELINE, baseline, fix_lines, run

PYTHON_PICKER = {
    "test_files": ["tests/test_*.py"],
    "run": "python3 -m unittest {modules}",
    "run_all": "python3 -m unittest discover -s tests -t .",
    "budget_seconds": 60,
}
PYTHON = {
    "app/__init__.py": "",
    "app/calc.py": "def add(a, b):\n    return a + b\n",
    "app/words.py": "def greet():\n    return 'hi'\n",
    "tests/__init__.py": "",
    "tests/helpers.py": "ONE = 1\n",
    "tests/test_calc.py": ("import unittest\nfrom app import calc\n\n\nclass Calc(unittest.TestCase):\n"
                           "    def test_add(self):\n        self.assertEqual(calc.add(1, 2), 3)\n"),
    "tests/test_words.py": ("import unittest\nfrom app import words\n\n\nclass Words(unittest.TestCase):\n"
                            "    def test_greet(self):\n        self.assertEqual(words.greet(), 'hi')\n"),
    "tests/test_readme.py": ("import unittest\nfrom pathlib import Path\n\n\nclass Readme(unittest.TestCase):\n"
                             "    def test_title(self):\n        self.assertIn('App', Path('README.md').read_text())\n"),
    "README.md": "# App\n",
}
# An iPhone app laid out as Xcode makes it: the app, a unit test target and a UI test target.
IPHONE = {
    "Lineup/LineupApp.swift": "import SwiftUI\n@main struct LineupApp: App {}\n",
    "Lineup/SongStore.swift": "final class SongStore {}\n",
    "Lineup/Theme.swift": "enum Theme {}\n",
    "LineupTests/SongStoreTests.swift": ("import XCTest\n@testable import Lineup\n\n"
                                         "final class SongStoreTests: XCTestCase {\n    func testEmpty() { _ = SongStore() }\n}\n"),
    "LineupTests/OrderTests.swift": ("import Testing\n@testable import Lineup\n\n@Suite struct OrderingSuite {\n"
                                     "    @Test func keepsOrder() { _ = SongStore() }\n}\n"),
    "LineupUITests/LaunchTests.swift": "import XCTest\n\nfinal class LaunchTests: XCTestCase {\n    func testLaunch() {}\n}\n",
}
IPHONE_PICKER = {
    "test_files": ["*Tests/*Tests.swift"],
    "run": "xcodebuild test -scheme Lineup -destination 'platform=iOS Simulator,name=iPhone 16' {only}",
    "run_all": "xcodebuild test -scheme Lineup -destination 'platform=iOS Simulator,name=iPhone 16'",
    "budget_seconds": 900,
}


class Picker(base.Sandbox):
    def project(self, files, picker, **profile):
        """A git project whose main branch holds `files`, checked out on a new feature branch."""
        work = self.tmp / "app"
        work.mkdir()
        files = dict(files)
        files[".baseline/profile.json"] = json.dumps({"test_picker": "baseline tests", "picker": picker, **profile})
        for rel, text in files.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
        run(work, "git", "init", "-q", "-b", "main")
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: initial")
        run(work, "git", "checkout", "-qb", "feat/change")
        return work

    def change(self, work, files):
        for rel, text in files.items():
            (work / rel).write_text(text)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "feat: change")


class PicksWhatTheChangeReaches(Picker):
    def test_a_code_change_runs_only_the_tests_that_name_the_changed_file(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"app/calc.py": "def add(a, b):\n    return b + a\n"})
        result = baseline(work, "tests", "--list")
        self.assertEqual(result.stdout, (
            "tests: settings from main\n"
            "tests: change against main: 1 file\n"
            "tests: picked 1 of 3 test files\n"
            "  tests/test_calc.py: reads app/calc.py\n"
            "would run once: python3 -m unittest tests.test_calc\n"))
        self.assertEqual(result.returncode, 0)

    def test_the_picked_run_really_runs_and_its_result_is_the_exit_code(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"app/calc.py": "def add(a, b):\n    return a - b\n"})
        result = baseline(work, "tests")
        self.assertIn("run once: python3 -m unittest tests.test_calc\n", result.stdout)
        self.assertIn("fail: once exited 1; later runs are skipped and nothing is retried\n", result.stdout)
        self.assertIn("FAILED (failures=1)", result.stderr)
        self.assertNotIn("test_greet", result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_a_file_named_by_its_path_is_read_even_without_an_import(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"README.md": "# App\nMore.\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[2:], [
            "tests: picked 1 of 3 test files",
            "  tests/test_readme.py: reads README.md",
            "would run once: python3 -m unittest tests.test_readme"])

    def test_a_change_no_test_reads_runs_nothing(self):
        work = self.project({**PYTHON, "docs/notes.txt": "a\n"}, PYTHON_PICKER)
        self.change(work, {"docs/notes.txt": "b\n"})
        result = baseline(work, "tests")
        self.assertEqual(result.stdout, "tests: settings from main\ntests: change against main: 1 file\ntests: no test reads this change; nothing to run\n")
        self.assertEqual(result.returncode, 0)

    def test_go_tests_reach_their_own_package_and_its_importers(self):
        files = {
            "go.mod": "module example.invalid/app\n\ngo 1.22\n",
            "internal/store/count.go": "package store\n\nfunc Count() int { return 1 }\n",
            "internal/store/store_test.go": "package store\n\nimport \"testing\"\n\nfunc TestCount(t *testing.T) {}\n",
            "cmd/app/main_test.go": "package main\n\nimport (\n\t\"testing\"\n\t\"example.invalid/app/internal/store\"\n)\n\nfunc TestMain(t *testing.T) { store.Count() }\n",
            "internal/other/other_test.go": "package other\n\nimport \"testing\"\n\nfunc TestOther(t *testing.T) {}\n",
        }
        picker = {"test_files": ["*_test.go"], "run": "go test {dirs}", "run_all": "go test ./...", "budget_seconds": 300}
        work = self.project(files, picker)
        self.change(work, {"internal/store/count.go": "package store\n\nfunc Count() int { return 2 }\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[2:], [
            "tests: picked 2 of 3 test files",
            "  cmd/app/main_test.go: reads internal/store/count.go",
            "  internal/store/store_test.go: reads internal/store/count.go",
            "would run once: go test ./cmd/app ./internal/store"])


class RunsEverything(Picker):
    def test_an_empty_change_runs_the_full_suite(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        result = baseline(work, "tests")
        self.assertEqual(result.stdout.splitlines()[:4], [
            "tests: settings from main",
            "tests: change against main: 0 files",
            "tests: runs everything: the change is empty",
            "run the full suite: python3 -m unittest discover -s tests -t ."])
        self.assertIn("Ran 3 tests", result.stderr)
        self.assertEqual(result.returncode, 0)

    def test_a_base_that_does_not_resolve_runs_the_full_suite(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.assertEqual(baseline(work, "tests", "--list", "--base=origin/nowhere").stdout, (
            "tests: settings from this branch: no base branch resolves\n"
            "tests: runs everything: the change could not be read: no base branch resolves (tried origin/nowhere)\n"
            "would run the full suite: python3 -m unittest discover -s tests -t .\n"))

    def test_a_shared_test_helper_runs_the_full_suite_then_the_edited_rounds(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"tests/helpers.py": "ONE = 1.0\n", "tests/test_words.py": PYTHON["tests/test_words.py"] + "\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout, (
            "tests: settings from main\n"
            "tests: change against main: 2 files\n"
            "tests: runs everything: tests/helpers.py is shared setup\n"
            "would run the full suite: python3 -m unittest discover -s tests -t .\n"
            "would run round 2 of 3, edited tests: python3 -m unittest tests.test_words\n"
            "would run round 3 of 3, edited tests: python3 -m unittest tests.test_words\n"
            "would run alone, tests/test_words.py: python3 -m unittest tests.test_words\n"))

    def test_a_shared_setup_pattern_from_the_profile_runs_the_full_suite(self):
        work = self.project({**PYTHON, "app/settings.toml": "a = 1\n"}, {**PYTHON_PICKER, "shared": ["app/*.toml"]})
        self.change(work, {"app/settings.toml": "a = 2\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[2],
                         "tests: runs everything: app/settings.toml is shared setup")


class EditedTestRounds(Picker):
    def test_edited_tests_run_three_times_then_each_alone_once(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"tests/test_calc.py": PYTHON["tests/test_calc.py"] + "\n",
                           "tests/test_words.py": PYTHON["tests/test_words.py"] + "\n",
                           "app/words.py": "def greet():\n    return 'hi'  # same\n"})
        result = baseline(work, "tests")
        runs = [l for l in result.stdout.splitlines() if l.startswith("run ")]
        self.assertEqual(runs, [
            "run round 1 of 3, edited and reading tests: python3 -m unittest tests.test_calc tests.test_words",
            "run round 2 of 3, edited tests: python3 -m unittest tests.test_calc tests.test_words",
            "run round 3 of 3, edited tests: python3 -m unittest tests.test_calc tests.test_words",
            "run alone, tests/test_calc.py: python3 -m unittest tests.test_calc",
            "run alone, tests/test_words.py: python3 -m unittest tests.test_words"])
        self.assertIn("tests: 5 runs passed in ", result.stdout)
        self.assertEqual(result.returncode, 0)

    def test_a_wide_test_edit_runs_apart_in_ten_groups_not_one_run_per_file(self):
        # The case that cost hours: a change edited 164 of 175 test files and got 167 runs. Twelve files show the same cap.
        names = ["t%02d" % n for n in range(12)]
        files = {"tests/test_%s.py" % n: "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
                 for n in names}
        work = self.project({**PYTHON, **files}, PYTHON_PICKER)
        self.change(work, {path: text + "\n" for path, text in files.items()})
        out = baseline(work, "tests", "--list").stdout.splitlines()
        everything = " ".join("tests.test_" + n for n in names)
        self.assertEqual([l for l in out if "apart" in l or l.startswith("would run round")], [
            "tests: 12 edited tests run apart in 10 groups, not one by one",
            "would run round 1 of 3, edited and reading tests: python3 -m unittest " + everything,
            "would run round 2 of 3, edited tests: python3 -m unittest " + everything,
            "would run round 3 of 3, edited tests: python3 -m unittest " + everything,
            "would run apart, group 1 of 10: python3 -m unittest tests.test_t00 tests.test_t01",
            "would run apart, group 2 of 10: python3 -m unittest tests.test_t02 tests.test_t03",
            "would run apart, group 3 of 10: python3 -m unittest tests.test_t04",
            "would run apart, group 4 of 10: python3 -m unittest tests.test_t05",
            "would run apart, group 5 of 10: python3 -m unittest tests.test_t06",
            "would run apart, group 6 of 10: python3 -m unittest tests.test_t07",
            "would run apart, group 7 of 10: python3 -m unittest tests.test_t08",
            "would run apart, group 8 of 10: python3 -m unittest tests.test_t09",
            "would run apart, group 9 of 10: python3 -m unittest tests.test_t10",
            "would run apart, group 10 of 10: python3 -m unittest tests.test_t11"])
        self.assertEqual(len([l for l in out if l.startswith("would run")]), 13)

    def test_a_failed_round_stops_the_rest_with_no_retry(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        # Passes on its first run and fails on every later one, as a test that leaks state into the next run does.
        flaky = ("import unittest\nfrom pathlib import Path\n\n\nclass Leaky(unittest.TestCase):\n"
                 "    def test_first_run_only(self):\n        marker = Path('runs.txt')\n"
                 "        marker.write_text(marker.read_text() + 'x' if marker.exists() else 'x')\n"
                 "        self.assertEqual(marker.read_text(), 'x')\n")
        self.change(work, {"tests/test_leaky.py": flaky})
        result = baseline(work, "tests")
        self.assertIn("fail: round 2 of 3, edited tests exited 1; later runs are skipped and nothing is retried\n", result.stdout)
        self.assertNotIn("run round 3", result.stdout)
        self.assertEqual((work / "runs.txt").read_text(), "xx")
        self.assertEqual(result.returncode, 1)


# Windows Python's signal module has no SIGHUP; this takes it away before the program loads.
WITHOUT_SIGHUP = ("import runpy, signal, sys\nvars(signal).pop('SIGHUP', None)\nsys.argv[0] = %r\n"
                  "runpy.run_path(sys.argv[0], run_name='__main__')\n" % str(BASELINE))


class WindowsPython(Picker):
    """Intent: the owner's ask that baseline tests runs the picked tests on Windows Python from Git Bash,
    which has no SIGHUP and no /bin/sh, while a Linux run behaves as before."""

    def test_a_python_without_sighup_runs_the_picked_tests(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"app/calc.py": "def add(a, b):\n    return b + a\n"})
        result = run(work, sys.executable, "-I", "-B", "-c", WITHOUT_SIGHUP, "tests")
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:-1], [
            "tests: settings from main",
            "tests: change against main: 1 file",
            "tests: picked 1 of 3 test files",
            "  tests/test_calc.py: reads app/calc.py",
            "run once: python3 -m unittest tests.test_calc"])
        self.assertRegex(lines[-1], r"^tests: 1 run passed in \d+ of 60 seconds$")
        self.assertIn("Ran 1 test", result.stderr)
        self.assertEqual(result.returncode, 0)

    def test_windows_runs_with_the_sh_on_path_and_linux_keeps_bin_sh(self):
        git_bash = self.tmp / "Git" / "usr" / "bin"
        git_bash.mkdir(parents=True)
        # Windows finds a program by its extension; the stand-in is never started.
        stub = git_bash / ("sh.exe" if os.name == "nt" else "sh")
        stub.write_bytes(b"")
        stub.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": str(git_bash)}):
            with mock.patch.object(picker, "WINDOWS", True):
                self.assertEqual(os.path.normcase(picker._shell()), os.path.normcase(str(stub)))
            with mock.patch.object(picker, "WINDOWS", False):
                self.assertEqual(picker._shell(), "/bin/sh")

    def test_windows_without_an_sh_on_path_is_a_usage_error_naming_git_bash(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp)}), mock.patch.object(picker, "WINDOWS", True), \
                self.assertRaises(UsageError) as raised:
            picker._shell()
        self.assertEqual(str(raised.exception), "no sh on PATH to run the tests with: run baseline tests from Git Bash")


class Budget(Picker):
    def test_the_run_stops_at_the_project_budget(self):
        slow = ("import time\nimport unittest\nfrom app import calc\n\n\nclass Slow(unittest.TestCase):\n"
                "    def test_slow(self):\n        time.sleep(30)\n")  # baseline:allow-test-sleep: the slow test under the budget
        work = self.project({**PYTHON, "tests/test_slow.py": slow}, {**PYTHON_PICKER, "budget_seconds": 2})
        self.change(work, {"app/calc.py": "def add(a, b):\n    return b + a\n"})
        started = time.monotonic()
        result = baseline(work, "tests")
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(result.stdout.splitlines()[-1], "fail: stopped once at the 2-second budget")
        self.assertEqual(result.returncode, 1)


MAVEN = {
    "pom.xml": "<project><modelVersion>4.0.0</modelVersion></project>\n",
    "src/main/java/com/acme/OrderService.java": "package com.acme;\npublic class OrderService {}\n",
    "src/main/java/com/acme/Pricing.java": "package com.acme;\npublic class Pricing {}\n",
    "src/main/java/com/acme/Mailer.java": "package com.acme;\npublic class Mailer {}\n",
    "src/test/java/com/acme/OrderServiceTest.java": ("package com.acme;\n\nclass OrderServiceTest {\n    @Test\n"
                                                     "    void places() { assertNotNull(new Object()); }\n}\n"),
    "src/test/java/com/acme/CheckoutTest.java": ("package com.acme;\n\nclass CheckoutTest {\n    @Test\n"
                                                 "    void prices() { assertNotNull(new Pricing()); }\n}\n"),
    "src/test/java/com/acme/MailerTest.java": ("package com.acme;\n\nclass MailerTest {\n    @Test\n"
                                               "    void sends() { assertNotNull(new Mailer()); }\n}\n"),
}
MAVEN_PICKER = {
    "test_files": ["src/test/java/*Test.java"],
    "run": "mvn -B test -Dtest={classes}",
    "run_all": "mvn -B test",
    "budget_seconds": 600,
}


class Maven(Picker):
    """Intent source: the approved work-baseline plan, piece 1 - the test picker handles Java and Maven projects."""

    def test_a_class_change_picks_the_test_named_for_it_and_the_tests_that_name_it(self):
        work = self.project(MAVEN, MAVEN_PICKER)
        self.change(work, {"src/main/java/com/acme/OrderService.java": "package com.acme;\npublic class OrderService { int n; }\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout, (
            "tests: settings from main\n"
            "tests: change against main: 1 file\n"
            "tests: picked 1 of 3 test files\n"
            "  src/test/java/com/acme/OrderServiceTest.java: reads src/main/java/com/acme/OrderService.java\n"
            "would run once: mvn -B test -Dtest=OrderServiceTest\n"))
        self.change(work, {"src/main/java/com/acme/Pricing.java": "package com.acme;\npublic class Pricing { int n; }\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[-1],
                         "would run once: mvn -B test -Dtest=CheckoutTest,OrderServiceTest")

    def test_an_edited_test_runs_three_rounds_then_alone_by_class(self):
        work = self.project(MAVEN, MAVEN_PICKER)
        self.change(work, {"src/test/java/com/acme/MailerTest.java": MAVEN["src/test/java/com/acme/MailerTest.java"] + "\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[-4:], [
            "would run round 1 of 3, edited and reading tests: mvn -B test -Dtest=MailerTest",
            "would run round 2 of 3, edited tests: mvn -B test -Dtest=MailerTest",
            "would run round 3 of 3, edited tests: mvn -B test -Dtest=MailerTest",
            "would run alone, src/test/java/com/acme/MailerTest.java: mvn -B test -Dtest=MailerTest"])

    def test_a_change_to_the_pom_runs_everything(self):
        work = self.project(MAVEN, MAVEN_PICKER)
        self.change(work, {"pom.xml": "<project><modelVersion>4.0.0</modelVersion><version>2</version></project>\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[2:],
                         ["tests: runs everything: pom.xml is shared setup", "would run the full suite: mvn -B test"])


class IPhone(Picker):
    def test_iphone_tests_are_picked_by_target_and_class(self):
        work = self.project(IPHONE, IPHONE_PICKER)
        self.change(work, {"Lineup/SongStore.swift": "final class SongStore { var count = 0 }\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout, (
            "tests: settings from main\n"
            "tests: change against main: 1 file\n"
            "tests: picked 2 of 3 test files\n"
            "  LineupTests/OrderTests.swift: reads Lineup/SongStore.swift\n"
            "  LineupTests/SongStoreTests.swift: reads Lineup/SongStore.swift\n"
            "would run once: xcodebuild test -scheme Lineup -destination 'platform=iOS Simulator,name=iPhone 16'"
            " -only-testing:LineupTests/OrderingSuite -only-testing:LineupTests/SongStoreTests\n"))

    def test_an_edited_ui_test_runs_alone_by_its_own_target(self):
        work = self.project(IPHONE, IPHONE_PICKER)
        self.change(work, {"LineupUITests/LaunchTests.swift": IPHONE["LineupUITests/LaunchTests.swift"] + "\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[-1],
                         "would run alone, LineupUITests/LaunchTests.swift: xcodebuild test -scheme Lineup"
                         " -destination 'platform=iOS Simulator,name=iPhone 16' -only-testing:LineupUITests/LaunchTests")

    def test_a_file_of_top_level_test_functions_runs_its_whole_target(self):
        work = self.project({**IPHONE, "LineupTests/ThemeTests.swift": "import Testing\n\n@Test func themeLoads() {}\n"},
                            IPHONE_PICKER)
        self.change(work, {"LineupTests/ThemeTests.swift": "import Testing\n\n@Test func themeLoads() {}\n@Test func themeSwaps() {}\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[-1],
                         "would run alone, LineupTests/ThemeTests.swift: xcodebuild test -scheme Lineup"
                         " -destination 'platform=iOS Simulator,name=iPhone 16' -only-testing:LineupTests")

    def test_a_change_to_the_xcode_project_runs_everything(self):
        work = self.project({**IPHONE, "Lineup.xcodeproj/project.pbxproj": "{}\n"}, IPHONE_PICKER)
        self.change(work, {"Lineup.xcodeproj/project.pbxproj": "{ }\n"})
        self.assertEqual(baseline(work, "tests", "--list").stdout.splitlines()[2],
                         "tests: runs everything: Lineup.xcodeproj/project.pbxproj is shared setup")


class Settings(Picker):
    def test_without_a_picker_block_the_command_is_a_usage_error(self):
        work = self.project(PYTHON, None)
        result = baseline(work, "tests")
        self.assertEqual(result.stdout, "error: the profile has no picker block: add picker to .baseline/profile.json\n"
                                        "next: run baseline --help\n")
        self.assertEqual(result.returncode, 2)

    # The captain's ruling: the picker block comes from main, so a change cannot loosen its own gate;
    # the branch's own block counts only until main has one.
    def test_the_base_branch_block_wins_over_the_branch_edit(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {"app/pricing.py": "def price(n):\n    return n * 3\n",
                           ".baseline/profile.json": json.dumps({"test_picker": "baseline tests", "picker": {
                               **PYTHON_PICKER, "run_all": "true", "budget_seconds": 99999}})})
        self.assertEqual(baseline(work, "tests", "--list").stdout, (
            "tests: settings from main\n"
            "tests: change against main: 2 files\n"
            "tests: runs everything: .baseline/profile.json is shared setup\n"
            "would run the full suite: python3 -m unittest discover -s tests -t .\n"))

    def test_the_branch_block_counts_while_the_base_has_none(self):
        work = self.project(PYTHON, None)
        self.change(work, {".baseline/profile.json": json.dumps({"test_picker": "baseline tests", "picker": PYTHON_PICKER})})
        self.assertEqual(baseline(work, "tests", "--list").stdout, (
            "tests: settings from this branch: main has no picker block\n"
            "tests: change against main: 1 file\n"
            "tests: runs everything: .baseline/profile.json is shared setup\n"
            "would run the full suite: python3 -m unittest discover -s tests -t .\n"))

    def test_a_broken_block_on_the_base_branch_is_a_usage_error_naming_it(self):
        work = self.project(PYTHON, {**PYTHON_PICKER, "budget_seconds": 0})
        self.change(work, {".baseline/profile.json": json.dumps({"test_picker": "baseline tests", "picker": PYTHON_PICKER})})
        result = baseline(work, "tests", "--list")
        self.assertEqual(result.stdout, "error: the picker block on main: picker.budget_seconds must be a number of seconds above 0\n"
                                        "next: run baseline --help\n")
        self.assertEqual(result.returncode, 2)

    def test_a_broken_block_on_this_branch_fails_its_own_run(self):
        work = self.project(PYTHON, PYTHON_PICKER)
        self.change(work, {".baseline/profile.json": json.dumps(
            {"test_picker": "baseline tests", "picker": {**PYTHON_PICKER, "budget_seconds": "300"}})})
        result = baseline(work, "tests", "--list")
        self.assertEqual(result.stdout, "error: the picker block on this branch: picker.budget_seconds must be a number of seconds above 0\n"
                                        "next: run baseline --help\n")
        self.assertEqual(result.returncode, 2)

    def test_the_check_names_a_broken_picker_block_and_passes_a_whole_one(self):
        work = self.project(PYTHON, {**PYTHON_PICKER, "run": "python3 -m unittest", "budget_seconds": 0},
                            test_command="python3 -m unittest")
        self.assertEqual(base.Apply.check_line(work, "test-picker"),
                         "GAP      12 test-picker      the profile's picker block cannot run: picker.run must name the tests with one of {files}, {dirs}, {modules}, {only}, {classes}, {tests}; picker.budget_seconds must be a number of seconds above 0")
        self.assertEqual(fix_lines(work, "test-picker"), [
            "profile: picker.run must name the tests with one of {files}, {dirs}, {modules}, {only}, {classes}, {tests}",
            "profile: picker.budget_seconds must be a number of seconds above 0"])
        (work / ".baseline" / "profile.json").write_text(json.dumps(
            {"test_command": "python3 -m unittest", "test_picker": "baseline tests", "picker": PYTHON_PICKER}))
        self.assertEqual(base.Apply.check_line(work, "test-picker"), "PASS     12 test-picker      test picker: baseline tests")
