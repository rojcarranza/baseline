"""baseline lint and the two lint rules, run through the real program on sample projects.

Intent source: part 15 of the approved plan, lint rules L3 to L12: every lint step runs and every failure
is listed (L3), today's findings are listed and may only shrink (L4), a linter for each language (L7),
one sentence per line in docs with a fixer (L6), every test asserts (L8), unit tests start no programs
and no test sleeps (L9, L10), UI tests find controls by name (L10), install scripts only for listed
packages (L12). Each expected report is typed by hand.
"""
import json
import os
import shutil
from pathlib import Path

from tests import test_baseline as base
from tests.fixtures import SYSTEM_ENV, baseline, fix_lines, make, run

HEADER = ("# Lint findings when each check was first listed: check, tab, path, tab, findings.\n"
          "# A count may shrink but not grow. A check named alone had no findings then.\n")


def write(work, files):
    for rel, text in files.items():
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, so a script keeps LF on Windows, where shellcheck reports a CRLF as an error.
        path.write_bytes(text.encode())


def commit(work, files, message="chore: change"):
    write(work, files)
    run(work, "git", "add", "-A")
    run(work, "git", "commit", "-qm", message)


def set_up(test, files, steps=None, sample="go", parent=None):
    """A sample with files and lint steps, after apply on main, so its list holds today's findings."""
    work = make(parent or test.tmp, sample)
    profile = {"test_command": "go test ./...", "lint_steps": steps or {}}
    commit(work, {**files, ".baseline/profile.json": json.dumps(profile)})
    base.baseline(work, "apply")
    run(work, "git", "checkout", "-q", "main")
    run(work, "git", "merge", "-q", "chore/baseline-setup")
    return work


class EveryStepRuns(base.Sandbox):
    def test_a_failing_step_does_not_stop_the_next_and_each_failure_is_named(self):
        work = set_up(self, {}, {"first": "echo first broke; exit 3", "second": "exit 0", "third": "echo third broke >&2; exit 4"})
        result = baseline(work, "lint")
        self.assertEqual(result.stdout, (
            "fail: step first exited 3 without naming a file and line\n"
            "  first broke\n"
            "fail: step third exited 4 without naming a file and line\n"
            "  third broke\n"
            "lint: 3 steps and 6 searches run, size and scan included, 2 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))
        self.assertEqual(result.returncode, 1)

    def test_lint_runs_size_and_scan_too(self):
        work = set_up(self, {})
        write(work, {"big.go": "x\n" * 1001, "config.py": 'API_KEY = "sk-ant-' + "a" * 40 + '"\n'})
        result = baseline(work, "lint")
        self.assertEqual(result.stdout.splitlines()[:2], [
            "fail: size big.go has 1001 lines and is not on the list",
            "fail: scan config.py:1 Anthropic or OpenAI key"])
        self.assertEqual(result.returncode, 1)


class ListedFindings(base.Sandbox):
    """A real linter's findings are listed by apply; a file may not gain new ones."""

    SCRIPT = "#!/bin/sh\necho $1\n"
    STEPS = (("shellcheck", "shellcheck -f gcc run.sh"),)

    def test_apply_lists_todays_findings_and_lint_then_passes(self):
        work = set_up(self, {"run.sh": self.SCRIPT}, dict(self.STEPS), "docs")
        self.assertEqual((work / ".baseline-lint-known").read_text(),
                         HEADER + "one-sentence\nstep:shellcheck\nstep:shellcheck\trun.sh\t1\n"
                         + "test-asserts\ntest-process\ntest-retry\ntest-sleep\nui-structure\n")
        self.assertEqual(baseline(work, "lint").returncode, 0)

    def test_a_new_finding_in_a_listed_file_fails_with_every_finding_of_that_file(self):
        work = set_up(self, {"run.sh": self.SCRIPT}, dict(self.STEPS), "docs")
        write(work, {"run.sh": self.SCRIPT + "echo $2\n"})
        result = baseline(work, "lint")
        lines = result.stdout.splitlines()
        self.assertEqual([l.split(" [SC")[0] for l in lines[:3]], [
            "fail: step:shellcheck run.sh:2:6: note: Double quote to prevent globbing and word splitting.",
            "fail: step:shellcheck run.sh:3:6: note: Double quote to prevent globbing and word splitting.",
            "fail: step:shellcheck run.sh has 2 findings, 1 listed"])
        self.assertEqual(result.returncode, 1)

    def test_a_fixed_finding_is_a_note_and_apply_lowers_the_list_but_never_raises_it(self):
        work = set_up(self, {"run.sh": self.SCRIPT}, dict(self.STEPS), "docs")
        commit(work, {"run.sh": "#!/bin/sh\necho \"$1\"\n"})
        result = baseline(work, "lint")
        self.assertEqual(result.stdout.splitlines()[0],
                         "note: step:shellcheck run.sh shrank from 1 to 0; run baseline apply . to lower the list")
        self.assertEqual(result.returncode, 0)
        run(work, "git", "branch", "-qD", "chore/baseline-setup")
        base.baseline(work, "apply")
        self.assertNotIn("run.sh", (work / ".baseline-lint-known").read_text())
        run(work, "git", "checkout", "-q", "main")
        run(work, "git", "merge", "-q", "chore/baseline-setup")
        run(work, "git", "branch", "-qD", "chore/baseline-setup")
        commit(work, {"run.sh": self.SCRIPT + "echo $2\n"})
        base.baseline(work, "apply")
        self.assertNotIn("run.sh", (work / ".baseline-lint-known").read_text())
        self.assertEqual(baseline(work, "lint").returncode, 1)

    def test_a_step_not_on_the_list_fails_until_apply_lists_it(self):
        work = set_up(self, {"run.sh": self.SCRIPT}, sample="docs")
        commit(work, {".baseline/profile.json": json.dumps({"lint_steps": dict(self.STEPS)})})
        result = baseline(work, "lint")
        self.assertIn("fail: step:shellcheck is not on the list yet and has 1 findings; fix them, "
                      "or run baseline apply . to list today's", result.stdout)
        self.assertEqual(self.check_line(work), "GAP      16 lint-steps       step:shellcheck not on .baseline-lint-known yet: list today's lint findings in .baseline-lint-known")
        self.assertEqual(fix_lines(work, "lint-steps"), ["apply: list today's lint findings in .baseline-lint-known"])

    @staticmethod
    def check_line(work):
        return base.Apply.check_line(work, "lint-steps")


class MissingLinter(base.Sandbox):
    """Intent: issue #31, apply on a computer without one of the project's linters dropped that step's listed
    findings, so each one failed as new where the linter runs. A step that exits without naming a file and line
    counted nothing, so its entries stay as they were."""

    def without_linters(self):
        """A PATH with only the programs baseline needs, as on a computer where shellcheck is not installed."""
        folder = self.tmp / "no-linters"
        folder.mkdir()
        if os.name == "nt":
            # A program is found by its extension and loads its libraries from its own folder, so a link will not do:
            # the folders of git, python and sh serve, and none of them holds a linter.
            found = (shutil.which(tool) for tool in ("git", "python", "sh"))
            return {"PATH": os.pathsep.join(dict.fromkeys(str(Path(f).parent) for f in found)), **SYSTEM_ENV}
        for tool in ("git", "python3", "sh"):
            (folder / tool).symlink_to(shutil.which(tool))
        return {"PATH": str(folder)}

    def test_apply_keeps_the_steps_listed_findings_and_still_lowers_the_rest(self):
        work = set_up(self, {"run.sh": ListedFindings.SCRIPT, "docs/guide.md": "# Guide\nRun it. Then test it.\n"},
                      dict(ListedFindings.STEPS), "docs")
        commit(work, {"docs/guide.md": "# Guide\nRun it.\nThen test it.\n"})
        run(work, "git", "branch", "-qD", "chore/baseline-setup")
        result = baseline(work, "apply", env=self.without_linters())
        self.assertEqual(result.stdout.splitlines()[:3], [
            "wrote .baseline-lint-known",
            "committed on chore/baseline-setup; nothing was pushed",
            ("needs you: lint step shellcheck exited 127 without naming a file and line, "
             "so its entries on .baseline-lint-known stay as they were; fix it, then run apply again")])
        self.assertEqual((work / ".baseline-lint-known").read_text(),
                         HEADER + "one-sentence\nstep:shellcheck\nstep:shellcheck\trun.sh\t1\n"
                         + "test-asserts\ntest-process\ntest-retry\ntest-sleep\nui-structure\n")
        self.assertEqual(baseline(work, "lint").stdout, "lint: 1 steps and 6 searches run, size and scan included, 0 failures\n")

    def test_lint_names_the_step_and_asks_no_apply_to_lower_its_findings(self):
        work = set_up(self, {"run.sh": ListedFindings.SCRIPT}, dict(ListedFindings.STEPS), "docs")
        result = baseline(work, "lint", env=self.without_linters())
        # The indented lines are the shell's own words for a missing program, which differ between shells.
        self.assertEqual([l for l in result.stdout.splitlines() if not l.startswith("  ")], [
            "fail: step shellcheck exited 127 without naming a file and line",
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures",
            ("next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
             "a line that must stay takes the marker baseline:allow-<check>")])
        self.assertEqual(result.returncode, 1)

    def test_apply_leaves_a_step_not_yet_listed_off_the_list(self):
        work = set_up(self, {"run.sh": ListedFindings.SCRIPT}, sample="docs")
        commit(work, {".baseline/profile.json": json.dumps({"lint_steps": dict(ListedFindings.STEPS)})})
        run(work, "git", "branch", "-qD", "chore/baseline-setup")
        result = baseline(work, "apply", env=self.without_linters())
        self.assertEqual([l for l in result.stdout.splitlines() if "shellcheck" in l], [
            ("needs you: lint step shellcheck exited 127 without naming a file and line, "
             "so its entries on .baseline-lint-known stay as they were; fix it, then run apply again"),
            "gap remains: lint-steps - step:shellcheck not on .baseline-lint-known yet: list today's lint findings in .baseline-lint-known"])
        self.assertEqual((work / ".baseline-lint-known").read_text(),
                         HEADER + "one-sentence\ntest-asserts\ntest-process\ntest-retry\ntest-sleep\nui-structure\n")


class Searches(base.Sandbox):
    def test_each_search_names_file_line_and_what_it_found(self):
        work = set_up(self, {})
        write(work, {
            "docs/guide.md": "# Guide\nOne sentence. Two sentences.\n",
            "tests/test_app.py": "import subprocess\n\ndef test_runs():\n    subprocess.run(['ls'])\n",  # baseline:allow-test-process: a sample file's text, not a process start
            "app_test.go": "package main\n\nimport (\"testing\"; \"time\")\n\nfunc TestWait(t *testing.T) {\n"
                           "\ttime.Sleep(time.Second)\n\tif false { t.Fatal(\"x\") }\n}\n",
            "AppUITests/LoginTests.swift": "import XCTest\nfinal class LoginTests: XCTestCase {\n    func testLogin() {\n"
                                           "        let app = XCUIApplication()\n        app.buttons.element(boundBy: 0).tap()\n"
                                           "        XCTAssertTrue(app.staticTexts[\"Welcome\"].exists)\n    }\n}\n",
        })
        result = baseline(work, "lint")
        self.assertEqual(result.stdout.splitlines(), [
            "fail: one-sentence docs/guide.md:2 2 sentences on one line",
            "fail: test-asserts tests/test_app.py:3 test_runs asserts nothing",
            "fail: test-process tests/test_app.py:4 subprocess.run(['ls'])",  # baseline:allow-test-process: a sample file's text, not a process start
            "fail: test-sleep app_test.go:6 time.Sleep(time.Second)",
            "fail: ui-structure AppUITests/LoginTests.swift:5 app.buttons.element(boundBy: 0).tap()",
            "fail: one-sentence docs/guide.md has 1 findings, 0 listed",
            "fail: test-asserts tests/test_app.py has 1 findings, 0 listed",
            "fail: test-process tests/test_app.py has 1 findings, 0 listed",
            "fail: test-sleep app_test.go has 1 findings, 0 listed",
            "fail: ui-structure AppUITests/LoginTests.swift has 1 findings, 0 listed",
            "lint: 0 steps and 6 searches run, size and scan included, 5 failures",
            ("next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
             "a line that must stay takes the marker baseline:allow-<check>")])

    def test_tests_that_assert_through_their_language_pass(self):
        work = set_up(self, {})
        write(work, {
            "tests/test_app.py": "def test_a():\n    assert 1 == 1\n",
            "app_test.go": "package main\n\nimport \"testing\"\n\nfunc TestA(t *testing.T) {\n\tcheck(t, 1)\n}\n",
            "Tests/AppTests/A.swift": "import Testing\n@Test func adds() {\n    #expect(1 + 1 == 2)\n}\n",
            "web/a.test.ts": "test('adds', () => {\n  expect(1 + 1).toBe(2)\n})\n",
            "tests/integration/test_cli.py": "import subprocess\n\ndef test_cli():\n    assert subprocess.run(['true']).returncode == 0\n",  # baseline:allow-test-process: a sample file's text, not a process start
        })
        self.assertEqual(baseline(work, "lint").returncode, 0)

    def test_the_allow_marker_keeps_a_line(self):
        work = set_up(self, {})
        write(work, {"README.md": "Two here. Yes two.  <!-- baseline:allow-one-sentence -->\n"})
        self.assertEqual(baseline(work, "lint").returncode, 0)


class Fixer(base.Sandbox):
    def test_fix_puts_each_sentence_on_its_own_line_under_its_list_item(self):
        work = set_up(self, {})
        write(work, {"README.md": "# App\nIt runs. It stops, e.g. Monday.\n- First item. Second part.\n"
                                  "```\nkeep. This\n```\nSee `a. B` once.\n"})
        result = baseline(work, "lint", "--fix")
        self.assertEqual(result.stdout.splitlines()[0], "fixed: README.md")
        self.assertEqual((work / "README.md").read_text(), "# App\nIt runs.\nIt stops, e.g. Monday.\n- First item.\n"
                                                           "  Second part.\n```\nkeep. This\n```\nSee `a. B` once.\n")
        self.assertEqual(result.returncode, 0)

    def test_fix_leaves_a_doc_within_its_listed_count_as_it_is(self):
        """Intent source: a bug where lint --fix, run to fix one new doc, also rewrote every doc whose findings were listed."""
        listed = "# Layout\n- skills/baseline: the agent's contract. Keep it under 500 lines and free of command options.\n"
        work = set_up(self, {"docs/layout.md": listed})
        write(work, {"ARCHITECTURE.md": "# Architecture\nThe skill holds the judgment. The program holds everything fixed.\n"})
        result = baseline(work, "lint", "--fix")
        self.assertEqual((result.stdout, result.returncode), (
            "fixed: ARCHITECTURE.md\nlint: 0 steps and 6 searches run, size and scan included, 0 failures\n", 0))
        self.assertEqual((work / "docs" / "layout.md").read_text(), listed)
        self.assertEqual((work / "ARCHITECTURE.md").read_text(),
                         "# Architecture\nThe skill holds the judgment.\nThe program holds everything fixed.\n")

    def test_a_list_number_of_two_digits_ends_no_sentence(self):
        """Intent source: a bug where the number of list item 10 or later counted as a sentence and the fixer split after it."""
        work = set_up(self, {})
        write(work, {"docs/steps.md": "# Steps\n10. **Stop and tell.** Use the list at the end of this file.\n"
                                      "11. Write the profile (see \"The profile\").\n"})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: one-sentence docs/steps.md:2 2 sentences on one line\n"
            "fail: one-sentence docs/steps.md has 1 findings, 0 listed\n"
            "lint: 0 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))
        baseline(work, "lint", "--fix")
        self.assertEqual((work / "docs" / "steps.md").read_text(), "# Steps\n10. **Stop and tell.**\n"
                                                                    "    Use the list at the end of this file.\n"
                                                                    "11. Write the profile (see \"The profile\").\n")


class Rules(base.Sandbox):
    def test_a_moved_claude_md_keeps_its_findings_listed_under_agents_md(self):
        work = make(self.tmp, "docs")
        commit(work, {"CLAUDE.md": "Run it. Then test it.\n"})
        base.baseline(work, "apply")
        self.assertIn("one-sentence\tAGENTS.md\t1\n", (work / ".baseline-lint-known").read_text())
        self.assertEqual(baseline(work, "lint").returncode, 0)

    def test_a_language_with_no_linter_step_is_a_gap_until_one_is_named(self):
        work = set_up(self, {})
        self.assertEqual(base.Apply.check_line(work, "lint-steps"),
                         "GAP      16 lint-steps       no lint step runs a linter for go (golangci-lint): add a lint step to lint_steps that runs golangci-lint")
        # A stand-in that runs on every computer: apply lists only a step that ran, and golangci-lint is not
        # installed everywhere. The language check reads only that the step's command names golangci-lint.
        commit(work, {".baseline/profile.json": json.dumps({"test_command": "go test ./...", "lint_steps": {"go": "echo golangci-lint run"}})})
        run(work, "git", "branch", "-qD", "chore/baseline-setup")
        base.baseline(work, "apply")
        self.assertEqual(base.Apply.check_line(work, "lint-steps"),
                         "PASS     16 lint-steps       the gate runs baseline lint: 1 steps and 6 searches, today's findings listed")

    def install_line(self, files):
        parent = self.tmp / str(len(list(self.tmp.iterdir())))
        parent.mkdir()
        work = make(parent, "docs")
        commit(work, files)
        self.work = work
        return base.Apply.check_line(work, "install-scripts")

    def test_npm_packages_without_an_install_script_allowlist_are_a_gap(self):
        self.assertEqual(self.install_line({"worker/package.json": "{\"name\": \"worker\"}\n"}),
                         "GAP      17 install-scripts  worker/package.json lets every package run install scripts: set ignore-scripts=true in .npmrc, or list the allowed packages in pnpm's onlyBuiltDependencies")
        self.assertEqual(fix_lines(self.work, "install-scripts"),
                         ["you: set ignore-scripts=true in .npmrc, or list the allowed packages in pnpm's onlyBuiltDependencies"])

    def test_ignore_scripts_or_a_pnpm_allowlist_passes(self):
        for files in ({"package.json": "{}\n", ".npmrc": "ignore-scripts=true\n"},
                      {"package.json": "{\"pnpm\": {\"onlyBuiltDependencies\": [\"esbuild\"]}}\n"}):
            with self.subTest(files=files):
                self.assertEqual(self.install_line(files), "PASS     17 install-scripts  install scripts run only for listed packages")


# A design tool's JavaScript export, as an iPhone app keeps it beside its Swift code: components, their bundle and notes.
EXPORT = {
    "docs/design-export/components/Button.jsx": ("import React from 'react';\n\n"
                                                 "export function Button({ label, onPress }) {\n"
                                                 "  return <button onClick={onPress}>{label}</button>;\n}\n"),
    "docs/design-export/README.md": "# Design system\nExported from the design tool. Change the design there, then export again.\n",
}
BUNDLE = {"docs/design-export/_ds_bundle.js": "/* @ds-bundle: {\"format\":4} */\n(() => {\n" + "  __ds_ns.Button = Button;\n" * 1100 + "})();\n"}


class GeneratedFolders(base.Sandbox):
    """Intent: the owner chose to exempt a design tool's generated JavaScript rather than lint it, so a folder the
    profile names in generated_folders is skipped by the size limit, the lint searches and the linter-per-language check."""

    # A stand-in that runs on every computer: apply lists only a step that ran, and xcrun swift-format runs
    # only on a Mac. The language check reads only that the step's command names swift-format.
    STEPS = (("swift-format", "echo swift-format lint -s -r Sources"),)

    def exported(self, named, files, steps=None):
        """A Swift app set up on main, then the export committed, its folder named as generated or not."""
        parent = self.tmp / ("named" if named else "unnamed")
        parent.mkdir()
        work = set_up(self, {}, steps, "swift", parent)
        profile = json.loads((work / ".baseline" / "profile.json").read_text())
        if named:
            profile["generated_folders"] = ["docs/design-export"]
        commit(work, {**files, ".baseline/profile.json": json.dumps(profile)})
        return work

    def test_the_language_check_counts_no_javascript_in_a_generated_folder(self):
        for named, want in ((False, "GAP      16 lint-steps       no lint step runs a linter for javascript (eslint or biome): add a lint step to lint_steps that runs eslint or biome"),
                            (True, "PASS     16 lint-steps       the gate runs baseline lint: 1 steps and 6 searches, today's findings listed")):
            with self.subTest(named=named):
                work = self.exported(named, {**EXPORT, **BUNDLE}, dict(self.STEPS))
                self.assertEqual(base.Apply.check_line(work, "lint-steps"), want)

    def test_the_size_limit_skips_a_generated_bundle(self):
        for named, want, code in (
                (False, ("fail: docs/design-export/_ds_bundle.js has 1103 lines and is not on the list\n"
                         "size: 1 files over 900 lines, 1 problems\n"
                         "next: split the file; listed files may shrink but never grow\n"), 1),
                (True, "size: 0 files over 900 lines, 0 problems\n", 0)):
            with self.subTest(named=named):
                result = baseline(self.exported(named, {**EXPORT, **BUNDLE}), "size")
                self.assertEqual((result.stdout, result.returncode), (want, code))

    def test_the_lint_searches_skip_a_generated_folder(self):
        for named, want, code in (
                (False, ("fail: one-sentence docs/design-export/README.md:2 2 sentences on one line\n"
                         "fail: one-sentence docs/design-export/README.md has 1 findings, 0 listed\n"
                         "lint: 0 steps and 6 searches run, size and scan included, 1 failures\n"
                         "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
                         "a line that must stay takes the marker baseline:allow-<check>\n"), 1),
                (True, "lint: 0 steps and 6 searches run, size and scan included, 0 failures\n", 0)):
            with self.subTest(named=named):
                result = baseline(self.exported(named, EXPORT), "lint")
                self.assertEqual((result.stdout, result.returncode), (want, code))

    def test_a_value_that_is_not_folders_inside_the_project_is_refused(self):
        """Naming the whole project or a folder outside it would turn the size limit and lint off for the project's own code."""
        work = make(self.tmp, "swift")
        for value in ("docs/design-export", ["."], ["../shared"], ["/docs"], [3]):
            with self.subTest(value=value):
                write(work, {".baseline/profile.json": json.dumps({"generated_folders": value})})
                result = baseline(work, "check")
                self.assertEqual((result.stdout, result.returncode), (
                    ("error: generated_folders in .baseline/profile.json must list folder paths inside the project, "
                     "such as [\"docs/design-export\"]\nnext: run baseline --help\n"), 2))


def package(scripts):
    return json.dumps({"name": "app", "private": True, "type": "module", "scripts": scripts}, indent=2) + "\n"


APP_JS = "export function greet(name) {\n  return \"hi \" + name;\n}\n"
# The list apply writes once every search and the step have run with no findings.
LISTED = HEADER + "".join(c + "\n" for c in ("one-sentence", "test-asserts", "test-sleep", "test-process", "ui-structure",
                                             "test-retry", "step:lint"))
PASSES = "PASS     16 lint-steps       the gate runs baseline lint: 1 steps and 6 searches, today's findings listed"
NO_LINTER = ("GAP      16 lint-steps       no lint step runs a linter for javascript (eslint or biome): "
             "add a lint step to lint_steps that runs eslint or biome")


class PackageScripts(base.Sandbox):
    """Intent: a JavaScript project whose lint step runs ESLint or Biome through its own package script, such as
    npm run lint, passes the linter-per-language check, since the skill writes each lint step as the project's own
    command. A script that runs no linter, or a run the check cannot follow, stays a gap."""

    def check_line(self, step, files, around=None):
        """The check's lint-steps line for a project with files and one lint step, in a folder that holds around."""
        parent = self.tmp / str(len(list(self.tmp.iterdir())))
        parent.mkdir()
        write(parent, around or {})
        work = make(parent, "empty")
        commit(work, {**files, "src/app.js": APP_JS, ".baseline-lint-known": LISTED,
                      ".baseline/profile.json": json.dumps({"test_command": "npm test", "lint_steps": {"lint": step}})})
        return base.Apply.check_line(work, "lint-steps")

    def test_a_step_counts_the_linter_its_package_script_runs(self):
        web = {"web/package.json": package({"lint": "npm run lint:js", "lint:js": "eslint .", "test": "node --test"})}
        for step, files, want in (
                ("npm run lint", {"package.json": package({"lint": "eslint .", "test": "node --test"})}, PASSES),
                ("pnpm lint", {"package.json": package({"lint": "biome check .", "test": "node --test"})}, PASSES),
                ("npm run lint", {"package.json": package({"lint": "prettier --check .", "test": "node --test"})}, NO_LINTER),
                # npm runs a script only after run, and refuses npm lint as an unknown command.
                ("npm lint", {"package.json": package({"lint": "eslint .", "test": "node --test"})}, NO_LINTER),
                ("npm --prefix web run lint", web, PASSES),
                ("cd web && npm run lint", web, PASSES),
                # A run in a workspace's packages is not followed, so the root's script of the same name does not count.
                ("npm run lint -w web", {"package.json": package({"lint": "eslint ."}),
                                         "web/package.json": package({"lint": "tsc --noEmit"})}, NO_LINTER),
                ("pnpm -r lint", {"package.json": package({"lint": "eslint ."}),
                                  "packages/web/package.json": package({"lint": "tsc --noEmit"})}, NO_LINTER),
                # Two scripts that run each other end the reading.
                ("npm run lint", {"package.json": package({"lint": "npm run check", "check": "npm run lint"})}, NO_LINTER),
                # A step sh cannot read, and a package.json npm cannot read, count no linter, and the check still prints its report.
                ("npm run lint -- --rule 'no-console: off", {"package.json": package({"lint": "eslint ."})}, NO_LINTER),
                ("npm run lint", {"package.json": "{\n  \"scripts\": {\"lint\": \"eslint .\",}\n}\n"}, NO_LINTER)):
            with self.subTest(step=step, files=files):
                self.assertEqual(self.check_line(step, files), want)

    def test_a_step_that_leaves_the_project_reads_no_package_json(self):
        """The folder around the project may hold another package, whose scripts this project's step does not own."""
        self.assertEqual(self.check_line("cd .. && npm run lint", {}, {"package.json": package({"lint": "eslint ."})}), NO_LINTER)


JAVA_SLEEPY = ("package com.acme;\n\nimport org.junit.jupiter.api.Test;\n\nclass SlowTest {\n"
               "    @Test\n    void waits() throws Exception {\n        Thread.sleep(500);\n        assertTrue(true);\n    }\n\n"
               "    @Test\n    @DisplayName(\"nothing\")\n    void checksNothing() {\n        helper();\n    }\n\n"
               "    void helper() {\n    }\n}\n")


class JavaAndMaven(base.Sandbox):
    """Intent source: the approved work-baseline plan, piece 1 - lint handles Java and Maven projects."""

    def test_the_searches_read_java_tests_under_src_test(self):
        work = set_up(self, {})
        write(work, {
            "src/test/java/com/acme/SlowTest.java": JAVA_SLEEPY,
            "src/test/java/com/acme/RunTest.java": "class RunTest {\n    @Test\n    void runs() {\n"
                                                    "        new ProcessBuilder(\"ls\").start();\n        assertEquals(1, 1);\n    }\n}\n",
            "src/main/java/com/acme/Thread.java": "class Sleeper { void nap() throws Exception { Thread.sleep(5); } }\n",
        })
        self.assertEqual(baseline(work, "lint").stdout.splitlines()[:5], [
            "fail: test-asserts src/test/java/com/acme/SlowTest.java:14 checksNothing asserts nothing",
            "fail: test-process src/test/java/com/acme/RunTest.java:4 new ProcessBuilder(\"ls\").start();",
            "fail: test-sleep src/test/java/com/acme/SlowTest.java:8 Thread.sleep(500);",
            "fail: test-asserts src/test/java/com/acme/SlowTest.java has 1 findings, 0 listed",
            "fail: test-process src/test/java/com/acme/RunTest.java has 1 findings, 0 listed"])

    def test_a_surefire_rerun_count_fails_and_zero_is_fine(self):
        work = set_up(self, {"pom.xml": "<project><build><plugins><plugin><configuration>\n"
                                        "<rerunFailingTestsCount>0</rerunFailingTestsCount>\n</configuration></plugin></plugins></build></project>\n"})  # baseline:allow-test-retry: sample pom text the search must read
        self.assertEqual(baseline(work, "lint").returncode, 0)
        write(work, {"pom.xml": "<project><build><plugins><plugin><configuration>\n"
                                "<rerunFailingTestsCount>2</rerunFailingTestsCount>\n</configuration></plugin></plugins></build></project>\n"})  # baseline:allow-test-retry: sample pom text the search must read
        self.assertEqual(baseline(work, "lint").stdout.splitlines()[0],
                         "fail: test-retry pom.xml:2 <rerunFailingTestsCount>2</rerunFailingTestsCount>")  # baseline:allow-test-retry: sample pom text the search must read

    def test_a_maven_step_failure_is_placed_in_its_java_file(self):
        # The step prints the line maven-compiler-plugin 3.14.1 printed for this App.java. Maven names the file
        # by its physical path, so the sample resolves its temp folder, which macOS keeps behind the /var symlink.
        work = set_up(self, {"src/main/java/com/acme/App.java": "package com.acme;\nclass App { Missing m; }\n"})
        step = "echo \"[ERROR] %s/src/main/java/com/acme/App.java:[2,13] cannot find symbol\"; exit 1" % work.resolve()
        commit(work, {".baseline/profile.json": json.dumps({"test_command": "mvn -B test", "lint_steps": {"compile": step}})})
        out = baseline(work, "lint").stdout.splitlines()[0]
        self.assertEqual(out, "fail: step:compile src/main/java/com/acme/App.java:[2,13] cannot find symbol")

    def test_a_step_that_writes_windows_paths_is_placed_in_its_file(self):
        # Intent: baseline lint runs in Git Bash, where ruff prints tests\\test_x.py:3:1 with backslashes.
        work = set_up(self, {"src/main/java/com/acme/App.java": "package com.acme;\nclass App {}\n"})
        step = "printf '%s\\n' 'src\\main\\java\\com\\acme\\App.java:2:7: F401 unused'; exit 1"
        commit(work, {".baseline/profile.json": json.dumps({"test_command": "mvn -B test", "lint_steps": {"compile": step}})})
        out = baseline(work, "lint").stdout.splitlines()[0]
        self.assertEqual(out, "fail: step:compile src/main/java/com/acme/App.java:2:7: F401 unused")

    def test_java_code_needs_a_java_linter_step(self):
        work = set_up(self, {"src/main/java/com/acme/App.java": "package com.acme;\nclass App {}\n"})
        self.assertEqual(base.Apply.check_line(work, "lint-steps"),
                         "GAP      16 lint-steps       no lint step runs a linter for go (golangci-lint), java (checkstyle or spotbugs or pmd or spotless or errorprone): add a lint step to lint_steps that runs golangci-lint; add a lint step to lint_steps that runs checkstyle or spotbugs or pmd or spotless or errorprone")


# What ruff 0.17.7 printed for `ruff check .` on RUFF_SAMPLE, in its default format.
RUFF_SAMPLE = "import json\nimport os\nimport sys\n\n\ndef test_add():\n    assert 1 + 1 == 2\n"
RUFF_DEFAULT_OUTPUT = (
    "F401 [*] `json` imported but unused\n --> tests/test_calc.py:1:8\n  |\n1 | import json\n  |        ^^^^\n"
    "2 | import os\n3 | import sys\n  |\nhelp: Remove unused import: `json`\n  |\n  - import json\n1 | import os\n  |\n\n"
    "F401 [*] `os` imported but unused\n --> tests/test_calc.py:2:8\n  |\n1 | import json\n2 | import os\n  |        ^^\n"
    "3 | import sys\n  |\nhelp: Remove unused import: `os`\n  |\n1 | import json\n  - import os\n2 | import sys\n  |\n\n"
    "F401 [*] `sys` imported but unused\n --> tests/test_calc.py:3:8\n  |\n1 | import json\n2 | import os\n3 | import sys\n"
    "  |        ^^^\nhelp: Remove unused import: `sys`\n  |\n2 | import os\n  - import sys\n3 |\n  |\n\n"
    "Found 3 errors.\n[*] 3 fixable with `--fix`.\n")


class RuffDefaultOutput(base.Sandbox):
    """Intent: issue #103, a lint step `ruff check .` with findings stopped as a step that names no file and line;
    it lists each finding by file and line, as `ruff check --output-format concise .` does."""

    def test_each_finding_is_listed_by_file_line_and_message(self):
        work = set_up(self, {"tests/test_calc.py": RUFF_SAMPLE, "ruff.txt": RUFF_DEFAULT_OUTPUT})
        commit(work, {".baseline/profile.json": json.dumps({"lint_steps": {"ruff": "cat ruff.txt; exit 1"}})})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: step:ruff tests/test_calc.py:1:8: F401 [*] `json` imported but unused\n"
            "fail: step:ruff tests/test_calc.py:2:8: F401 [*] `os` imported but unused\n"
            "fail: step:ruff tests/test_calc.py:3:8: F401 [*] `sys` imported but unused\n"
            "fail: step:ruff is not on the list yet and has 3 findings; fix them, or run baseline apply . to list today's\n"
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))


# What `cargo clippy -q -- -D warnings` (clippy 0.1.100) printed for CLIPPY_SAMPLE, in its default format.
CLIPPY_SAMPLE = ("#![deny(unused_variables)]\n\nmod util;\n\npub fn add(a: i32, b: i32) -> i32 {\n    let unused = 1;\n"
                 "    util::twice(a) + b\n}\n\npub fn len_zero(v: &Vec<i32>) -> bool {\n    v.len() == 0\n}\n")
CLIPPY_DEFAULT_OUTPUT = (
    "error: unused variable: `unused`\n --> src/lib.rs:6:9\n  |\n6 |     let unused = 1;\n"
    "  |         ^^^^^^ help: if this is intentional, prefix it with an underscore: `_unused`\n  |\n"
    "note: the lint level is defined here\n --> src/lib.rs:1:9\n  |\n1 | #![deny(unused_variables)]\n"
    "  |         ^^^^^^^^^^^^^^^^\n\n"
    "error: writing `&Vec` instead of `&[_]` involves a new object where a slice will do\n  --> src/lib.rs:10:20\n   |\n"
    "10 | pub fn len_zero(v: &Vec<i32>) -> bool {\n   |                    ^^^^^^^^^\n   |\n"
    "   = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.100.0/index.html#ptr_arg\n"
    "   = note: `-D clippy::ptr-arg` implied by `-D warnings`\n"
    "   = help: to override `-D warnings` add `#[allow(clippy::ptr_arg)]`\nhelp: change this to\n   |\n"
    "10 - pub fn len_zero(v: &Vec<i32>) -> bool {\n10 + pub fn len_zero(v: &[i32]) -> bool {\n   |\n\n"
    "error: length comparison to zero\n  --> src/lib.rs:11:5\n   |\n11 |     v.len() == 0\n"
    "   |     ^^^^^^^^^^^^ help: using `is_empty` is clearer and more explicit: `v.is_empty()`\n   |\n"
    "   = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.100.0/index.html#len_zero\n"
    "   = note: `-D clippy::len-zero` implied by `-D warnings`\n"
    "   = help: to override `-D warnings` add `#[allow(clippy::len_zero)]`\n\n"
    "error: could not compile `calc` (lib) due to 3 previous errors\n")


class RustNotes(base.Sandbox):
    """Intent: issue #103's fix reads the place under a message, and rustc and clippy put a note there too, such as
    where the lint level is set. The note belongs to the finding above it and counts as none, as the short format shows."""

    def test_a_note_under_a_finding_is_not_a_finding(self):
        work = set_up(self, {"src/lib.rs": CLIPPY_SAMPLE, "clippy.txt": CLIPPY_DEFAULT_OUTPUT})
        commit(work, {".baseline/profile.json": json.dumps({"lint_steps": {"clippy": "cat clippy.txt; exit 101"}})})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: step:clippy src/lib.rs:6:9: error: unused variable: `unused`\n"
            "fail: step:clippy src/lib.rs:10:20: error: writing `&Vec` instead of `&[_]` involves a new object where a slice will do\n"
            "fail: step:clippy src/lib.rs:11:5: error: length comparison to zero\n"
            "fail: step:clippy is not on the list yet and has 3 findings; fix them, or run baseline apply . to list today's\n"
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))


# What ESLint 10.17.0 printed for `eslint .` on ESLINT_SAMPLE with @eslint/js's recommended rules, no-console and
# prefer-const, in its default format. It names each file by its absolute path, written ROOT/ here. It also reads
# src/build, a build output that git ignores, so the project's files do not hold it.
ESLINT_SAMPLE = {
    ".gitignore": "src/build/\n",
    "src/app.js": 'import { helper } from "./lib/util.js";\n\nconst unused = 1;\n\nexport function run(x) {\n'
                  "  console.log(helper(x));\n  if (x == undefinedName) {\n    return;\n  }\n}\n",
    "src/broken.js": "export const x = ;\n",
    "src/build/app.min.js": "var a = 1;\nvar a = 2;\n",
    "src/long.js": "export function long(a) {\n  console.log(a);\n" + "  a += 1;\n" * 7
                   + "  let c = a;\n  return a;\n}\nlet d = 3;\nexport { d };\n",
}
ESLINT_DEFAULT_OUTPUT = (
    "\nROOT/src/app.js\n"
    "  3:7   error    'unused' is assigned a value but never used  no-unused-vars\n"
    "  6:3   error    'console' is not defined                     no-undef\n"
    "  6:3   warning  Unexpected console statement                 no-console\n"
    "  7:12  error    'undefinedName' is not defined               no-undef\n\n"
    "ROOT/src/broken.js\n  1:18  error  Parsing error: Unexpected token ;\n\n"
    "ROOT/src/build/app.min.js\n"
    "  2:5  error  'a' is already defined                  no-redeclare\n"
    "  2:5  error  'a' is assigned a value but never used  no-unused-vars\n\n"
    "ROOT/src/long.js\n"
    "   2:3  error    'console' is not defined                      no-undef\n"
    "   2:3  warning  Unexpected console statement                  no-console\n"
    "  10:7  error    'c' is assigned a value but never used        no-unused-vars\n"
    "  10:7  error    'c' is never reassigned. Use 'const' instead  prefer-const\n"
    "  13:5  error    'd' is never reassigned. Use 'const' instead  prefer-const\n\n"
    "✖ 12 problems (10 errors, 2 warnings)\n  2 errors and 0 warnings potentially fixable with the `--fix` option.\n\n")


class EslintDefaultOutput(base.Sandbox):
    """Intent: issue #113, a lint step `eslint .` with findings stopped as a step that names no file and line;
    it lists each finding by file and line, as many as ESLint's unix formatter, the eslint-formatter-unix package
    since ESLint 9, prints for the project's own files."""

    def test_each_finding_is_listed_under_its_file(self):
        work = set_up(self, ESLINT_SAMPLE)
        output = ESLINT_DEFAULT_OUTPUT
        for rel in ESLINT_SAMPLE:
            # ESLint writes the path its system gives the file: backslashes on Windows, from the physical folder.
            output = output.replace("ROOT/" + rel, str(work.resolve() / rel))
        commit(work, {"eslint.txt": output, ".baseline/profile.json": json.dumps({"lint_steps": {"eslint": "cat eslint.txt; exit 1"}})})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: step:eslint src/app.js:3:7: error  'unused' is assigned a value but never used  no-unused-vars\n"
            "fail: step:eslint src/app.js:6:3: error  'console' is not defined  no-undef\n"
            "fail: step:eslint src/app.js:6:3: warning  Unexpected console statement  no-console\n"
            "fail: step:eslint src/app.js:7:12: error  'undefinedName' is not defined  no-undef\n"
            "fail: step:eslint src/broken.js:1:18: error  Parsing error: Unexpected token ;\n"
            "fail: step:eslint src/long.js:2:3: error  'console' is not defined  no-undef\n"
            "fail: step:eslint src/long.js:2:3: warning  Unexpected console statement  no-console\n"
            "fail: step:eslint src/long.js:10:7: error  'c' is assigned a value but never used  no-unused-vars\n"
            "fail: step:eslint src/long.js:10:7: error  'c' is never reassigned. Use 'const' instead  prefer-const\n"
            "fail: step:eslint src/long.js:13:5: error  'd' is never reassigned. Use 'const' instead  prefer-const\n"
            "fail: step:eslint is not on the list yet and has 10 findings; fix them, or run baseline apply . to list today's\n"
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))


# What shellcheck 0.11.0 printed for `shellcheck run.sh scripts/build.sh eof.sh` on SHELLCHECK_SAMPLE, in its default format.
SHELLCHECK_SAMPLE = {
    "run.sh": "#!/bin/sh\necho $1\nfor f in $(ls *.txt); do\n\tcat $f\ndone\ncd /tmp\n",
    "scripts/build.sh": "#!/bin/bash\nx=1\nif [ $y == 2 ]; then echo hi; fi\n",
    "eof.sh": "#!/bin/sh\nif true; then\n  echo hi\n\n",
}
SHELLCHECK_DEFAULT_OUTPUT = (
    "\nIn run.sh line 2:\necho $1\n     ^-- SC2086 (info): Double quote to prevent globbing and word splitting.\n\n"
    "Did you mean:\necho \"$1\"\n\n\n"
    "In run.sh line 3:\nfor f in $(ls *.txt); do\n"
    "         ^---------^ SC2045 (error): Iterating over ls output is fragile. Use globs.\n"
    "              ^-- SC2035 (info): Use ./*glob* or -- *glob* so names with dashes won't become options.\n\n\n"
    "In run.sh line 4:\n\tcat $f\n            ^-- SC2086 (info): Double quote to prevent globbing and word splitting.\n\n"
    "Did you mean:\n\tcat \"$f\"\n\n\n"
    "In run.sh line 6:\ncd /tmp\n^-----^ SC2164 (warning): Use 'cd ... || exit' or 'cd ... || return' in case cd fails.\n\n"
    "Did you mean:\ncd /tmp || exit\n\n\n"
    "In scripts/build.sh line 2:\nx=1\n^-- SC2034 (warning): x appears unused. Verify use (or export if used externally).\n\n\n"
    "In scripts/build.sh line 3:\nif [ $y == 2 ]; then echo hi; fi\n"
    "     ^-- SC2154 (warning): y is referenced but not assigned.\n"
    "     ^-- SC2086 (info): Double quote to prevent globbing and word splitting.\n\n"
    "Did you mean:\nif [ \"$y\" == 2 ]; then echo hi; fi\n\n\n"
    "In eof.sh line 2:\nif true; then\n^-- SC1046 (error): Couldn't find 'fi' for this 'if'.\n"
    "^-- SC1073 (error): Couldn't parse this if expression. Fix to allow more checks.\n\n\n"
    "In eof.sh line 5:\n\n^-- SC1047 (error): Expected 'fi' matching previously mentioned 'if'.\n"
    "^-- SC1072 (error): Expected 'fi'. Fix any mentioned problems and try again.\n\n"
    "For more information:\n  https://www.shellcheck.net/wiki/SC1046 -- Couldn't find 'fi' for this 'if'.\n"
    "  https://www.shellcheck.net/wiki/SC2045 -- Iterating over ls output is fragi...\n"
    "  https://www.shellcheck.net/wiki/SC2034 -- x appears unused. Verify use (or ...\n")

# What shellcheck 0.11.0 printed for `find . -name '*.sh' -exec shellcheck {} +` on SHELLCHECK_FIND_SAMPLE, in its default
# format. find also reaches build/gen.sh, a build output that git ignores, between two of the project's files.
SHELLCHECK_FIND_SAMPLE = {
    ".gitignore": "build/\n",
    "run.sh": "#!/bin/sh\necho $1\n",
    "build/gen.sh": "#!/bin/sh\n# written by the build\nrm -rf $OUT/*\n",
    "scripts/build.sh": "#!/bin/bash\nx=1\n",
}
SHELLCHECK_FIND_OUTPUT = (
    "\nIn ./run.sh line 2:\necho $1\n     ^-- SC2086 (info): Double quote to prevent globbing and word splitting.\n\n"
    "Did you mean:\necho \"$1\"\n\n\n"
    "In ./build/gen.sh line 3:\nrm -rf $OUT/*\n"
    "       ^----^ SC2115 (warning): Use \"${var:?}\" to ensure this never expands to /* .\n"
    "       ^--^ SC2086 (info): Double quote to prevent globbing and word splitting.\n\n"
    "Did you mean:\nrm -rf \"$OUT\"/*\n\n\n"
    "In ./scripts/build.sh line 2:\nx=1\n^-- SC2034 (warning): x appears unused. Verify use (or export if used externally).\n\n"
    "For more information:\n  https://www.shellcheck.net/wiki/SC2034 -- x appears unused. Verify use (or ...\n"
    "  https://www.shellcheck.net/wiki/SC2115 -- Use \"${var:?}\" to ensure this nev...\n"
    "  https://www.shellcheck.net/wiki/SC2086 -- Double quote to prevent globbing ...\n")


class ShellcheckDefaultOutput(base.Sandbox):
    """Intent: issue #113, a lint step `shellcheck <files>` with findings stopped as a step that names no file and line;
    it lists each finding by file and line, as many as `shellcheck -f gcc` prints."""

    def test_each_caret_is_a_finding_at_the_line_above_it(self):
        work = set_up(self, SHELLCHECK_SAMPLE)
        commit(work, {"shellcheck.txt": SHELLCHECK_DEFAULT_OUTPUT,
                      ".baseline/profile.json": json.dumps({"lint_steps": {"shellcheck": "cat shellcheck.txt; exit 1"}})})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: step:shellcheck run.sh:2: SC2086 (info): Double quote to prevent globbing and word splitting.\n"
            "fail: step:shellcheck run.sh:3: SC2045 (error): Iterating over ls output is fragile. Use globs.\n"
            "fail: step:shellcheck run.sh:3: SC2035 (info): Use ./*glob* or -- *glob* so names with dashes won't become options.\n"
            "fail: step:shellcheck run.sh:4: SC2086 (info): Double quote to prevent globbing and word splitting.\n"
            "fail: step:shellcheck run.sh:6: SC2164 (warning): Use 'cd ... || exit' or 'cd ... || return' in case cd fails.\n"
            "fail: step:shellcheck scripts/build.sh:2: SC2034 (warning): x appears unused. Verify use (or export if used externally).\n"
            "fail: step:shellcheck scripts/build.sh:3: SC2154 (warning): y is referenced but not assigned.\n"
            "fail: step:shellcheck scripts/build.sh:3: SC2086 (info): Double quote to prevent globbing and word splitting.\n"
            "fail: step:shellcheck eof.sh:2: SC1046 (error): Couldn't find 'fi' for this 'if'.\n"
            "fail: step:shellcheck eof.sh:2: SC1073 (error): Couldn't parse this if expression. Fix to allow more checks.\n"
            "fail: step:shellcheck eof.sh:5: SC1047 (error): Expected 'fi' matching previously mentioned 'if'.\n"
            "fail: step:shellcheck eof.sh:5: SC1072 (error): Expected 'fi'. Fix any mentioned problems and try again.\n"
            "fail: step:shellcheck is not on the list yet and has 12 findings; fix them, or run baseline apply . to list today's\n"
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))

    def test_a_path_from_dot_slash_counts_and_a_file_git_ignores_does_not(self):
        """Intent: issue #113, a step such as `find . -name '*.sh' -exec shellcheck {} +` names each file from ./,
        and lists each finding in the project's own files, as many as `shellcheck -f gcc` prints for them."""
        work = set_up(self, SHELLCHECK_FIND_SAMPLE)
        commit(work, {"shellcheck.txt": SHELLCHECK_FIND_OUTPUT,
                      ".baseline/profile.json": json.dumps({"lint_steps": {"shellcheck": "cat shellcheck.txt; exit 1"}})})
        self.assertEqual(baseline(work, "lint").stdout, (
            "fail: step:shellcheck run.sh:2: SC2086 (info): Double quote to prevent globbing and word splitting.\n"
            "fail: step:shellcheck scripts/build.sh:2: SC2034 (warning): x appears unused. Verify use (or export if used externally).\n"
            "fail: step:shellcheck is not on the list yet and has 2 findings; fix them, or run baseline apply . to list today's\n"
            "lint: 1 steps and 6 searches run, size and scan included, 1 failures\n"
            "next: fix each failure; baseline lint --fix splits doc lines with more than one sentence; "
            "a line that must stay takes the marker baseline:allow-<check>\n"))
