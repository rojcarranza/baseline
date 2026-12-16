# Pushes and the gate

How a push reaches origin: the gate, its record, and the pushes the hook lets through.

## No gate settings file

`baseline gate` takes its lint from `baseline lint` and its tests from the profile, so no settings file for another tool is part of the standard.
`baseline apply` writes none and `baseline check` reads none: the report is the same with a `.no-mistakes.yaml` in the project and without one.
A settings file a project already holds stays as it is.
The tool itself is an optional second opinion outside the app: run it by hand when you want an AI review of a change, and the hook still lets that push reach its remote.

## Pushes to origin

One command, `baseline gate`, owns a crew push's checks, so no second tool sits in the push path and each check runs once.
It refuses a working copy with uncommitted changes, so it checks what the push carries.
On the committed tree it runs the profile's lint steps through `baseline lint`, then the project's test entry, and lists every failure in one report.
The test entry is `baseline tests` where the profile names the picker, else the profile's `test_command`, then each command in the profile's `extra_tests` list.
Where the profile names a `coverage_file` and the gate runs the full suite, a coverage step follows the tests and lists the change's untested lines (see [Changed-line coverage](coverage.md)); it never fails the gate under the shipped `report` form.
Extra tests are for checks the picker and the test command do not reach, such as guard scripts; they always run, ci project included.
A project whose ci owns the proof runs the picker and the extra tests, never `test_command`.
It does not rebase and needs no intent file.
The gate runs nothing of no-mistakes.

On a pass it writes a record named for the checked tree in the clone's shared git folder, under `baseline/gate-records`, so every linked worktree of the clone sees it.
A second run at a tree with a record passes at once, and a commit that leaves the tree alone, such as a reworded message or a rebase onto the same files, keeps it.
Every run appends one line to `baseline/gate.log` there: the time, the tree, the result (`pass`, `pass-recorded`, `fail` or `refused-dirty`) and the seconds each step took.
The first run in a clone turns the push hook on, `core.hooksPath` set to `.githooks`, when the shim is there and the setting is unset.

The shared hook lets a push reach the gate's remote, `no-mistakes`, as before: the owner's own pushes there only have their branch name checked.
It lets a branch reach `origin` when its tip's tree has a record.
Three pushes to `origin` need no record: a `tmp/<words>` branch, which the app pushes only to request checks, a commit of a project whose ci owns the proof (see [Who owns the proof](proof-owner.md)), and a commit already on origin's default branch, such as the dry run a task makes before its first edit (git runs the hook on `--dry-run`).
Any other push to `origin` is refused, as is any other remote.
The refusal says there is no gate record for the tree, names the proof owner's reason, and says to run `baseline gate`.
The baseline block's rule line says it: run `baseline gate`, then `git push origin <branch>`.
`baseline apply` rewrites a `no-mistakes axi run` text in `AGENTS.md` or `CLAUDE.md`, and a `git push -o no-mistakes.skip=... no-mistakes <branch>` one, to `baseline gate`.
`baseline check` shows a line that still starts a no-mistakes run or pushes to its remote as a gap on rule 19, with its file and line; apply leaves a plain push as written, because the words around it, such as "then PR" or "never origin", must change with it.
A `gate_command` in the profile is no longer read, and rule 19 shows it as a gap.
The quick check (rule 11) is the same run: the rule file names `baseline gate`.

## Pushes from the gate

The gate's run worktrees take their hooks from the gate's own hooks folder, not from `.githooks`, so `baseline apply` puts the shim there too.
In a run worktree the shared hook lets only the gate's push step push: it pushes to the project's URL, never to a named remote.
Every other push from a run worktree is refused, and so is any push while `NO_MISTAKES_GATE` is set, which the gate sets for each agent it starts.
The push-hook rule shows a gap while the gate's hooks folder has no shim.

## Pushes from a shared clone

Some coding tools keep one clone of a project and give each task its own linked worktree of it.
Such a clone starts with no hook folder, so a push from any of its worktrees runs no hook, and `baseline check` shows gaps on the push-hook and issue-first rules there.
Run `baseline apply .` once in any one of its worktrees.
Git keeps the hook folder in the clone's shared settings, so every worktree of that clone, present and later, then runs the hook.
When apply has nothing else to write, it commits nothing on the task branch.

The record lives in the clone's shared git folder, so a gate run in any worktree of the clone covers a push from any other worktree at the same tree.
