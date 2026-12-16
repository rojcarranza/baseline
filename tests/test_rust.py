"""Rust projects, run through the real program on sample projects.

Intent source: the approved plan's part rust-support, ask 1: Rust joins the linter map (cargo fmt --check and
cargo clippy with warnings as errors count as its linter), the test searches (.rs test files and #[test])
and the picker's placeholders. Ask 2: the proof-owner reader answers ci for a Rust project whose workflow
has the shape roj's tech spec chapter 9 plans, the gate on three systems with cargo-nextest.
Each expected line is typed by hand.
"""
import json

from tests import test_baseline as base
from tests.fixtures import baseline, make, run
from tests.test_lint import commit, write

FORMAT = "cargo fmt --check"
CLIPPY = "cargo clippy -- -D warnings"
NEXTEST = "cargo nextest run"
LINT_LINE = "GAP      16 lint-steps       no lint step runs a linter for rust (cargo fmt --check and cargo clippy -D warnings)"
# The workflow shape roj's tech spec chapter 9 plans: every change, on three systems, with cargo-nextest.
THREE_SYSTEMS = """name: gate
on:
  pull_request:
  push:
    branches: [main]
jobs:
  gate:
    strategy:
      matrix:
        os: [macos-latest, ubuntu-latest, windows-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: dtolnay/rust-toolchain@stable
      - uses: taiki-e/install-action@nextest
      - run: cargo fmt --check
      - run: cargo clippy -- -D warnings
      - run: cargo nextest run
"""
WORKFLOW = ".github/workflows/gate.yml"
TESTS = """#[test]
fn adds() {
    assert_eq!(1 + 1, 2);
}

#[test]
fn checks_nothing() {
    let _x = 1;
}

#[test]
fn waits() {
    assert!(true);
    std::thread::sleep(std::time::Duration::from_millis(5));
}

#[test]
#[should_panic]
fn panics() {
    panic!("expected");
}

#[tokio::test]
async fn async_checks_nothing() {
    let _x = 1;
}
"""
LIB = """pub fn run() {
    std::process::Command::new("ls");
    std::thread::sleep(std::time::Duration::from_millis(5));
    let _flag = "RERUN_FLAG";
}

#[cfg(test)]
mod tests {
    #[test]
    fn nothing() {}

    #[test]
    fn something() {
        assert_eq!(1, 1);
        std::thread::sleep(std::time::Duration::from_millis(5));
        std::process::Command::new("ls");
    }
}
"""


# Spelled in two parts so this file's own text holds no test retry setting for the retry search to find.
RERUNS = "-" + "-reruns"


def rust(test, profile=None, files=None):
    parent = test.tmp / str(len(list(test.tmp.iterdir())))
    parent.mkdir()
    work = make(parent, "rust")
    files = {rel: text.replace("RERUN_FLAG", RERUNS) for rel, text in (files or {}).items()}
    commit(work, {".baseline/profile.json": json.dumps(profile or {}), **files})
    return work


class LinterMap(base.Sandbox):
    def line(self, lint_steps):
        work = rust(self, {"test_command": NEXTEST, "lint_steps": lint_steps})
        # Only the missing-linter cause: the unlisted-findings cause beside it is owned by tests/test_lint.py.
        return base.Apply.check_line(work, "lint-steps").split("; one-sentence")[0]

    def test_no_lint_step_is_a_gap_naming_both_tools(self):
        self.assertEqual(self.line({}), LINT_LINE)

    def test_clippy_without_warnings_as_errors_is_not_a_linter(self):
        self.assertEqual(self.line({"fmt": FORMAT, "clippy": "cargo clippy"}), LINT_LINE)

    def test_a_formatter_that_rewrites_files_is_not_a_check(self):
        self.assertEqual(self.line({"fmt": "cargo fmt", "clippy": CLIPPY}), LINT_LINE)

    def test_a_check_flag_of_another_tool_in_the_next_step_is_not_the_formatters(self):
        self.assertEqual(self.line({"fmt": "cargo fmt", "toml": "taplo fmt --check", "clippy": CLIPPY}), LINT_LINE)
        self.assertEqual(self.line({"fmt": FORMAT, "other": "cargo build", "clippy": "cargo clippy --deny warnings"}),
                         "GAP      16 lint-steps       one-sentence, test-asserts, test-sleep, test-process, ui-structure, test-retry, "
                         "step:fmt, step:other, step:clippy not on .baseline-lint-known yet: list today's lint findings in .baseline-lint-known")

    def test_the_formatter_check_and_clippy_with_warnings_as_errors_count(self):
        for steps in ({"fmt": FORMAT, "clippy": CLIPPY},
                      {"fmt": "cargo fmt --all -- --check", "clippy": "cargo clippy --all-targets -- -Dwarnings"},
                      {"fmt": "cargo +nightly fmt --check", "clippy": "cargo clippy -- --deny warnings"}):
            with self.subTest(steps=steps):
                self.assertTrue(self.line(steps).startswith("GAP      16 lint-steps       "))
                self.assertNotIn("no lint step runs a linter", self.line(steps))


class TestSearches(base.Sandbox):
    def findings(self, files):
        work = rust(self, {}, files)
        return baseline(work, "lint", ".").stdout.splitlines()[:-2]

    def test_each_rust_test_that_asserts_nothing_sleeps_or_retries_is_found(self):
        self.assertEqual(self.findings({"tests/cli.rs": TESTS}), [
            "fail: test-asserts tests/cli.rs:7 checks_nothing asserts nothing",
            "fail: test-asserts tests/cli.rs:24 async_checks_nothing asserts nothing",
            "fail: test-sleep tests/cli.rs:14 std::thread::sleep(std::time::Duration::from_millis(5));",
            "fail: test-asserts is not on the list yet and has 2 findings; fix them, or run baseline apply . to list today's",
            "fail: test-sleep is not on the list yet and has 1 findings; fix them, or run baseline apply . to list today's",
        ])

    def test_a_src_file_is_searched_only_inside_its_test_functions(self):
        """Every search reaches a unit test in src, and none reaches the product's own sleep, process call or retry text."""
        self.assertEqual(self.findings({"src/lib.rs": LIB}), [
            "fail: test-asserts src/lib.rs:10 nothing asserts nothing",
            "fail: test-sleep src/lib.rs:15 std::thread::sleep(std::time::Duration::from_millis(5));",
            "fail: test-process src/lib.rs:16 std::process::Command::new(\"ls\");",
            "fail: test-asserts is not on the list yet and has 1 findings; fix them, or run baseline apply . to list today's",
            "fail: test-sleep is not on the list yet and has 1 findings; fix them, or run baseline apply . to list today's",
            "fail: test-process is not on the list yet and has 1 findings; fix them, or run baseline apply . to list today's",
        ])

    def test_a_sleep_in_a_test_helper_of_tests_is_found_because_the_whole_file_is_test_code(self):
        files = {"tests/common/mod.rs": "pub fn settle() {\n    std::thread::sleep(std::time::Duration::from_millis(5));\n}\n",
                 "tests/cli.rs": "fn helper() {\n    std::thread::sleep(std::time::Duration::from_millis(5));\n}\n"}
        self.assertEqual(self.findings(files), [
            "fail: test-sleep tests/cli.rs:2 std::thread::sleep(std::time::Duration::from_millis(5));",
            "fail: test-sleep tests/common/mod.rs:2 std::thread::sleep(std::time::Duration::from_millis(5));",
            "fail: test-sleep is not on the list yet and has 2 findings; fix them, or run baseline apply . to list today's",
        ])

    def test_a_nextest_retry_setting_is_refused_and_a_zero_count_is_not(self):
        """Intent: docs/lint.md says test-retry refuses every retry setting; nextest is the runner roj plans."""
        two = self.findings({".config/nextest.toml": "[profile.default]\nretries = 2\n"})
        self.assertEqual(two, [
            "fail: test-retry .config/nextest.toml:2 retries = 2",
            "fail: test-retry .config/nextest.toml has 1 test retry settings; fix the test where the fault is, never retry it",
        ])
        self.assertEqual(self.findings({".config/nextest.toml": "[profile.default]\nretries = 0\n"}), [])

    def test_a_retry_setting_in_a_test_function_is_refused_and_one_in_product_code_is_not(self):
        files = {"src/lib.rs": 'pub fn flag() -> &\'static str {\n    "RERUN_FLAG"\n}\n',
                 "tests/retry.rs": '#[test]\nfn runs() {\n    assert!(true);\n    let _flag = "RERUN_FLAG";\n}\n'}
        self.assertEqual(self.findings(files), [
            'fail: test-retry tests/retry.rs:4 let _flag = "%s";' % RERUNS,
            "fail: test-retry tests/retry.rs has 1 test retry settings; fix the test where the fault is, never retry it",
        ])

    def test_a_tests_folder_inside_src_is_unit_test_code_that_may_not_start_programs(self):
        files = {"src/tests/helpers.rs": '#[test]\nfn runs() {\n    let out = std::process::Command::new("ls").output();\n    assert!(out.is_ok());\n}\n'}
        self.assertEqual(self.findings(files), [
            'fail: test-process src/tests/helpers.rs:3 let out = std::process::Command::new("ls").output();',
            "fail: test-process is not on the list yet and has 1 findings; fix them, or run baseline apply . to list today's",
        ])

    def test_a_program_started_in_tests_is_an_integration_test_not_a_finding(self):
        files = {"tests/run.rs": '#[test]\nfn runs() {\n    let out = std::process::Command::new("ls").output();\n    assert!(out.is_ok());\n}\n'}
        self.assertEqual(self.findings(files), [])

    def test_the_build_folder_is_not_searched(self):
        self.assertEqual(self.findings({"target/debug/tests/x.rs": TESTS}), [])


class Picker(base.Sandbox):
    def test_the_tests_placeholder_names_each_picked_integration_test_target(self):
        from baselinelib import picker
        self.assertEqual(
            picker.fill(None, "cargo nextest run {tests}", ["tests/cli.rs", "tests/store/main.rs", "tests/store/other.rs"]),
            "cargo nextest run --test cli --test store")

    def test_a_helper_folder_without_a_main_file_is_shared_setup_that_runs_everything(self):
        profile = {"test_command": NEXTEST, "test_picker": "baseline tests", "picker": {
            "test_files": ["tests/*.rs"], "run": "echo {tests}", "run_all": "echo all", "budget_seconds": 60}}
        files = {"tests/common/mod.rs": "pub fn setup() {}\n", "tests/store/main.rs": "mod part;\n",
                 "tests/store/part.rs": "#[test]\nfn puts() { assert!(true); }\n"}
        work = rust(self, profile, files)
        run(work, "git", "push", "-q", "origin", "main")
        run(work, "git", "checkout", "-q", "-b", "feat/helper")
        write(work, {"tests/common/mod.rs": "pub fn setup() { let _ = 1; }\n"})
        run(work, "git", "commit", "-qam", "feat: helper")
        self.assertIn("tests: runs everything: tests/common/mod.rs is shared setup", baseline(work, "tests").stdout)
        run(work, "git", "checkout", "-q", "main")
        run(work, "git", "checkout", "-q", "-b", "feat/part")
        write(work, {"tests/store/part.rs": "#[test]\nfn puts() { assert!(1 == 1); }\n"})
        run(work, "git", "commit", "-qam", "feat: part")
        out = baseline(work, "tests").stdout
        self.assertIn("  tests/store/part.rs: edited", out)
        self.assertIn("--test store", out)
        self.assertNotIn("common", out)

    def test_a_picker_run_with_tests_is_a_whole_command_and_one_without_a_placeholder_is_refused(self):
        from baselinelib import picker
        block = {"test_files": ["tests/*.rs"], "run": "cargo nextest run --lib {tests}", "run_all": NEXTEST, "budget_seconds": 300}
        self.assertEqual(picker.problems({"picker": block}), [])
        self.assertEqual(picker.problems({"picker": {**block, "run": NEXTEST}}),
                         ["picker.run must name the tests with one of {files}, {dirs}, {modules}, {only}, {classes}, {tests}"])

    def test_a_source_change_picks_the_test_that_names_it_and_a_cargo_toml_change_runs_everything(self):
        work = rust(self, {"test_command": NEXTEST, "test_picker": "baseline tests", "picker": {
            "test_files": ["tests/*.rs"], "run": "echo {tests}", "run_all": "echo all", "budget_seconds": 60}},
            {"src/store.rs": "pub fn put() {}\n", "tests/store.rs": "use app::store;\n#[test]\nfn puts() { assert!(true); }\n",
             "tests/other.rs": "#[test]\nfn other() { assert!(true); }\n",
             "tests/common/mod.rs": "pub fn store() {}\n"})
        # The picker reads its settings from the default branch, so they must be pushed there first.
        run(work, "git", "push", "-q", "origin", "main")
        run(work, "git", "checkout", "-q", "-b", "feat/store")
        write(work, {"src/store.rs": "pub fn put() { let _ = 1; }\n"})
        run(work, "git", "commit", "-qam", "feat: store")
        out = baseline(work, "tests").stdout
        self.assertIn("tests: picked 1 of 3 test files", out)
        self.assertIn("  tests/store.rs: reads src/store.rs", out)
        self.assertIn("--test store", out)
        self.assertNotIn("--test other", out)
        self.assertNotIn("--test common", out)
        write(work, {"Cargo.toml": "[package]\nname = \"app\"\nversion = \"0.2.0\"\n"})
        run(work, "git", "commit", "-qam", "chore: bump")
        self.assertIn("tests: runs everything: Cargo.toml is shared setup", baseline(work, "tests").stdout)


class ProofOwnerForRoj(base.Sandbox):
    """The reader answers for a Rust project shaped like roj's plan; roj names it from its own checks file."""

    def project(self, workflow):
        return rust(self, {"checks_file": "roj.toml", "proof_owner": "ci:" + WORKFLOW}, {
            "roj.toml": '[checks]\nformat = "%s"\nlint = "%s"\ntest = "%s"\n' % (FORMAT, CLIPPY, NEXTEST),
            WORKFLOW: workflow})

    def answer(self, work):
        return baseline(work, "proof-owner").stdout

    def test_a_three_system_nextest_gate_on_every_change_is_ci(self):
        self.assertEqual(self.answer(self.project(THREE_SYSTEMS)), "ci %s runs the test entry on pull requests\n" % WORKFLOW)

    def test_the_same_gate_that_runs_only_on_pushes_to_main_is_local(self):
        pushes = THREE_SYSTEMS.replace("  pull_request:\n", "")
        self.assertEqual(self.answer(self.project(pushes)),
                         "local the claimed workflow %s gives a pull request no checks: "
                         "it does not run on pull requests, or only on pushes to main\n" % WORKFLOW)

    def test_a_gate_that_never_runs_nextest_is_local(self):
        self.assertEqual(self.answer(self.project(THREE_SYSTEMS.replace("cargo nextest run", "cargo test"))),
                         "local the claimed workflow %s does not run the test entry: %s\n" % (WORKFLOW, NEXTEST))

    def test_check_names_ci_as_the_owner_and_the_gate_runs_lint_only(self):
        work = self.project(THREE_SYSTEMS)
        self.assertEqual(base.Apply.check_line(work, "proof-owner"),
                         "PASS     20 proof-owner      proof owner: ci, %s runs the test entry on pull requests" % WORKFLOW)
        self.assertEqual(base.Apply.check_line(work, "tests-lint"),
                         "PASS     10 tests-lint       the gate runs lint, and the project's ci runs the tests on pull requests")
