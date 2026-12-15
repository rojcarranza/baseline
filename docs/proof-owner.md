# Who owns the proof

Which of the project's checks proves a push: the local gate or the project's own workflow.

Every project has one proof owner, named in `.baseline/profile.json` as `proof_owner`.
`local` is the default: the push hook asks for a gate record for the pushed tree (see [Pushes and the gate](pushes.md)).
`ci:<workflow file>`, such as `ci:.github/workflows/ci.yml`, says the project's own workflow runs the gate on every pull request.
The hook then asks for no record.
One reader, `baseline proof-owner`, decides, and the hook, `baseline check`, `baseline apply`, `baseline gate` and rules 10 and 13 all ask it.
It answers `ci` only when all three hold, read from the pushed commit when the hook asks and from the working copy otherwise:
1. the named file is under `.github/workflows` and is in the project;
2. it gives a pull request checks: it runs on `pull_request` or `merge_group` for main or master, or on a push that every branch other than main and master gets, with `branches`, `branches-ignore` and `!` read as GitHub reads them;
3. one line of it starts a command that is one of the project's test entries whole: the profile's `test_command`, never the picker; `pip install pytest` does not run a `pytest` entry, nor `make test-deps` a `make test` entry.

A workflow that gives the pushed commit no run on a pull request, such as one on pushes to main only, or only on tags, a schedule, a manual start or a comment, gives a pull request no checks.
A `types`, `paths` or `paths-ignore` filter, or `pull_request_target` alone, leaves the answer `local`.
The last runs the base branch's file, not the pushed one.

In every other case, a wrong claim included, it answers `local` with the reason, so a claim fails closed.
The hook prints that reason when it refuses a push.
`baseline check` shows the fact under rule 20.
A `ci` claim the files do not back is a gap there.
In a ci project the tests-lint rule asks for lint only.
The gate run of such a project is lint, picked tests and extra tests, never the whole suite.
The nightly suite (rule 13) may be `none: <reason>` when the claimed workflow also runs on pushes to main, because that run counts as the nightly suite.

### Baseline's own checks

Baseline's workflow, `.github/workflows/checks.yml`, runs `scripts/gate` under coverage.py, then `baseline coverage` on the LCOV file it writes, then `baseline lint .` on every pull request to main and on every push to main, on Linux, macOS and Windows, where the suite and lint run in Git Bash.
A second workflow, `.github/workflows/install.yml`, runs the install script's whole journey with each system's real scheduler on Linux, macOS and Windows, when the script or that workflow changes.
Baseline is a public repository, so GitHub's standard runners cost nothing.
No step calls a model.
Baseline's profile names `proof_owner` as `ci:.github/workflows/checks.yml`, so its push hook asks for no gate record and its gate runs lint only.
