# Changed-line coverage

How the program finds the lines a change adds or edits that no test runs, and how to mark one that cannot run.

Rule 21 asks that every line a change adds or edits is run by a test, deleted, or marked.
A whole-project percentage is not the rule: 100% or 90% of everything punishes old code the change never touched.
The form lives in `rules/rules.json` under `coverage`: `"form": "report"` lists each untested line and never refuses; `"refuse"` also fails a change whose share of run lines is under `min_changed_percent`.
It ships as `report`.

`baseline coverage` reads the coverage file the profile names as `coverage_file`: LCOV, a Go cover profile or JaCoCo XML.
It compares the committed branch with the default branch, as the picker does (`--base=<ref>` names it), and keeps the changed lines the coverage tool counts as coverable.
Rule 21 is also a gap while git does not ignore the coverage file, because the gate refuses a working copy with untracked files; ignore it and the coverage tool's data files, such as `.coverage`.
It prints the share run, `untested: file:line` for each other line, the marked lines, a changed code file the coverage file does not hold, and the coverage file's own total, which is never gated.

A line the tests cannot run where they run, such as Windows-only code on a Mac, takes the marker `baseline:no-cover <reason>` in a comment.
After code it marks that line; alone on a comment line it marks the next code line.
A marked line that ends in a colon or an opening brace marks its body too, the lines indented deeper.
For a brace, the closing line counts as part of the block, as LLVM and V8 count it.
The report lists each marked line with its reason; a marker with no reason leaves nothing out.
Test rule T5 says what to do with an untested line: test the intent it serves, delete it when no intent needs it, or mark it, and never write a test only to cover a line.

Coverage is measured only where the full suite runs, never on the picker's subset:
- A project whose ci owns the proof runs `baseline coverage` as a workflow step after the test entry, and the proof-owner reader confirms that step as it confirms the test entry.
  A runner has no baseline, so an earlier step downloads one fixed version of the public repository and puts its `bin` folder on the path:
  ```
  - name: Put baseline on the path
    run: |
      git clone -q https://github.com/rojcarranza/baseline "$RUNNER_TEMP/baseline"
      git -C "$RUNNER_TEMP/baseline" checkout -q <full commit id of a baseline version>
      echo "$RUNNER_TEMP/baseline/bin" >> "$GITHUB_PATH"
  - name: Changed-line coverage
    run: baseline coverage
  ```
  The pinned commit keeps the project's checks the same from run to run; raise it when you want baseline's fixes.
  Rule 21 is a gap when the claimed workflow has no such step.
  Fetch the full history in that workflow (`fetch-depth: 0`) so the default branch is there to compare with.
- A local project's gate reads the file its full `test_command` wrote, after the profile's `coverage_command` when it names one.
  The file must be newer than the gate's start, so a stale file is a note, not a reading.
  Under the shipped `report` form the gate never fails on coverage, and a failure to measure is a note.
- A local project whose gate runs only the picker names `coverage_command`, a full-suite run that writes the coverage file, or writes `none: <reason>`.
