# The test picker

How `baseline tests` picks the tests a change reaches.

`baseline tests` is the gate's test entry in a project whose profile names `"test_picker": "baseline tests"`.
It is the gate's test entry: the profile's `test_picker` names it, and `baseline gate` runs it in place of the whole suite.
`baseline check` reports a gap when the picker block is broken.
It compares the branch with the default branch (`origin/HEAD`, then `origin/main`, `origin/master`, `main`, `master`) and adds uncommitted and new files.
It reads the `picker` block from that default branch, so a change cannot loosen its own gate, and uses the branch's own block only while the default branch has none.
A broken `picker` block on the branch still stops the branch's own run, so it never reaches the default branch.

- **Edited tests** run three times in all, then each one alone once, so a test never leans on another test's setup.
  A change that edits more than 10 test files (`MAX_ALONE_RUNS`) runs the picked tests once together instead, with no repeat rounds and no apart runs, because each of those reruns the whole picked set and wide edits took hours of gate time.
- **Tests that read a changed file** run once.
  A test reads a file when its text names the file's path, its file name, or its name without the extension as a whole word.
  A Go test also reads every file of its own package, and a Java test named like a class (`OrderServiceTest`, `OrderServiceIT`) reads that class.
  Imports are not followed further; the nightly full suite catches what this misses.
- **Everything runs** when the change is empty, when it cannot be read, or when it touches shared setup: a build or dependency file such as `package.json`, `go.mod`, `Package.swift`, `pom.xml` or the Xcode project, a pattern in `picker.shared`, or a file in a test folder that is not itself a test.
- **iPhone projects** pick by test target and class: the target is the test file's folder ending in `Tests`, the classes are its `XCTestCase` classes and `@Suite` types, and a file with neither, such as one of top-level `@Test` functions, runs its whole target.
- **The time budget** stops the whole run at `budget_seconds`.
  The first failure stops the rest, and nothing is retried.
- **On Windows** it runs from Git Bash: the commands run with the `sh` on `PATH`, and the budget ends every process a run started.
  It runs the profile's commands as written and never swaps `python3` for `python`, so a profile used on Windows names a Python that Git Bash finds.

The profile's `picker` block:

```json
"picker": {
  "test_files": ["tests/test_*.py"],
  "run": "python3 -m unittest {modules}",
  "run_all": "python3 -m unittest discover -s tests -t .",
  "budget_seconds": 300,
  "shared": ["tests/fixtures.py"]
}
```

`test_files` are file patterns, where `*` also crosses folders.
`run` names the picked tests with `{files}` (paths), `{dirs}` (Go packages such as `./internal/store`), `{modules}` (Python modules), `{only}` (`-only-testing:Target/Class` for `xcodebuild`) `{classes}` (comma-separated class names, as Maven's `-Dtest=` takes them) or `{tests}` (`--test name` for each picked file under `tests/`, as cargo and cargo-nextest take them).
A file in a folder of `tests/` is that folder's target only when the folder holds a `main.rs`; any other file there, such as `tests/common/mod.rs`, is shared setup and runs the whole suite.
`{tests}` names `tests/` targets only, so a picker `run` that should also run the unit tests in `src` carries `--lib` beside it, such as `cargo nextest run --lib {tests}`.
`run_all` is the full suite, and `shared` is optional.
`baseline gate` runs the entry with this copy's `bin` folder first on `PATH`, so `baseline tests` is found.
