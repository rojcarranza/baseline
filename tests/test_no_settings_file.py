"""No gate settings file: the retired gate-settings and auto-fix-off rules, and every reader of .no-mistakes.yaml.

Intent source: BASE-46 part retire-gate-rules. `baseline check` prints the same report with and without a
settings file, `baseline apply` writes none and leaves one a project already holds as it is, and `baseline gate`
takes its test entry from the profile only. Every expected value is typed by hand.
"""
from tests import test_baseline as base
from tests.fixtures import SAMPLES, baseline, counted, make, run, suite_runs

# What a project's settings file once held: a failing test gate and a lint line, so a reader would show.
SETTINGS = ("no_ci: false\nallow_repo_commands: true\ncommands:\n  lint: make lint\n  test: false\n"
            "auto_fix:\n  lint: 3\ngates:\n  - name: tests\n    after: test\n    command: \"false\"\n"
            "  - name: pr-agent-review\n    after: review\n    command: run-review\n")


class NoSettingsFile(base.Sandbox):
    def test_check_prints_the_same_report_with_and_without_a_settings_file(self):
        for name in SAMPLES:
            with self.subTest(sample=name):
                work = make(self.tmp, name)
                without = baseline(work, "check")
                (work / ".no-mistakes.yaml").write_text(SETTINGS)
                run(work, "git", "add", "-A")
                run(work, "git", "commit", "-qm", "chore: settings")
                self.assertEqual(baseline(work, "check").stdout, without.stdout)

    def test_the_rule_list_has_no_gate_settings_or_auto_fix_rule(self):
        out = baseline(make(self.tmp, "docs"), "check").stdout
        self.assertNotIn("gate-settings", out)
        self.assertNotIn("auto-fix-off", out)

    def test_apply_writes_no_settings_file_and_leaves_an_existing_one_as_it_is(self):
        fresh = make(self.tmp, "go")
        baseline(fresh, "apply")
        self.assertFalse((fresh / ".no-mistakes.yaml").exists())
        held = make(self.tmp, "docs")
        (held / ".no-mistakes.yaml").write_text(SETTINGS)
        run(held, "git", "add", "-A")
        run(held, "git", "commit", "-qm", "chore: settings")
        baseline(held, "apply")
        self.assertEqual((held / ".no-mistakes.yaml").read_text(), SETTINGS)

    def test_the_gate_runs_the_profile_test_entry_and_never_one_in_a_settings_file(self):
        work, counter = counted(self.tmp)
        (work / ".no-mistakes.yaml").write_text(SETTINGS)
        run(work, "git", "add", "-A")
        run(work, "git", "commit", "-qm", "chore: settings")
        result = baseline(work, "gate")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(suite_runs(counter), 1)
