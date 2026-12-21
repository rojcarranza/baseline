"""Command line: check, compliance, apply, gate, lint, coverage, doctor, guard, commit-msg, push-check, fleet, gated, scan, size, tests, readme. It never asks a question and never reads stdin."""
import os
import sys
from pathlib import Path

from . import (
    apply,
    checks,
    coverage,
    doctor,
    fleet,
    gate,
    gated,
    guard,
    lint,
    picker,
    readme,
    report,
    scan,
    size,
    work,
)
from .project import HOME, CommitProject, Project, UsageError

README_LINK = "https://github.com/rojcarranza/baseline#how-the-rule-file-is-set-up"
USAGE = """baseline - one standard setup for personal projects

usage: baseline <command> [project]

commands:
  check [--github] [project]  one line per rule: pass, gap, warning or not yet; in a terminal, grouped by status with
                              long messages wrapped; exit 1 when a gap exists; changes nothing
  compliance [--github] [project]
                              how far the project is from every rule that applies: one line per rule, then each fix
                              (apply writes it, the profile needs a fact, or you decide), the figure as N of M and a
                              percent, and the first step; runs no lint or test and changes nothing; exit 1 when a gap exists
  apply [project]             write and commit the missing pieces on the current branch, or on a new chore/baseline-setup from the default branch or a detached head; never pushes; a second run changes nothing
  gate [--stop] [project]     the one run before a push: refuses uncommitted changes, then runs lint and the test entry on the committed tree, lists every failure, and on a pass writes a record for the tree that the push hook reads; a second run at the same tree passes at once; one run per working copy, so a new run stops the older one there, and --stop stops that copy's run and nothing else
  lint [--fix] [project]      run every lint step in the profile and the baseline's searches, size and scan included; list every failure; exit 1 when a finding is new or a list grew; --fix splits doc lines with more than one sentence in each doc that fails
  coverage [--base=<ref>] [project]
                              list the lines the change adds or edits that no test runs, from the coverage file the profile names; a ci workflow runs it after the test entry; prints totals and never gates on them; a note and exit 0 when it cannot measure
  fleet [list | add [folder]... | remove <name or folder>...]
                              check every project on this computer's watch list; one line each; exit 1 when one is out of step or not found; add, remove and list change or show the list
  doctor                      list the ten tools and the per-computer pieces as present or missing; installs nothing
  gated [repo]                the gated projects, one per line; with a repo name, its push-guard checks, one JSON list of words per line; exit 1 when it is not gated
  scan [project]              the secret scanner; exit 1 when it finds a suspected secret; never prints the value
  size [project]              the size check: warns from 900 lines; exit 1 for a file over the limit that is new, or any listed file that grew
  tests [--list] [--base=<ref>] [project]
                              run only the tests the change reaches, as the profile's picker block says: edited
                              tests three times and alone once; everything when the change is empty, unreadable
                              or touches shared setup; exit 1 when a run fails or the time budget runs out
  proof-owner [--commit=<ref>] [project]
                              who owns the project's proof, ci or local, and why: one line, ci or local first;
                              from the project's files, or from the commit the push hook is asked about
  guard [--write]             a work computer's Copilot preToolUse guard: say whether it is in place; --write puts it in
                              the Copilot folder's hooks/baseline-guard.json, which VS Code's Copilot session target
                              reads, and its Local target too unless COPILOT_HOME moves the folder; it also removes the
                              copy earlier versions kept in the folder's settings.json
  commit-msg <file>           the commit-msg hook's check: refuse a message file whose first line does not start with a Jira key
  push-check --commit=<sha> --ref=<ref> --remote-sha=<sha> [project]
                              the pre-push hook's question: work or personal on the first line; for a work project, each refused branch name or commit subject the push adds
  readme [--write]            check the README's seven rules against rules/rules.json, or rewrite them

project defaults to the current folder. With no command, baseline shows the project's state.
exit codes: 0 ok, 1 a gap or finding, 2 a usage error
"""
SUMMARY = (
    "rule file: one AGENTS.md per project, with a one-line CLAUDE.md (@AGENTS.md) and a marked block of seven working rules that baseline keeps current",
    "rule file: rules true everywhere stay in your personal rule file; project-only rules and the upkeep note stay in AGENTS.md",
)

ALLOWED_FLAGS = {"check": {"--github"}, "compliance": {"--github"}, "readme": {"--write"}, "gate": {"--stop"}, "lint": {"--fix"}, "tests": {"--list"}, "guard": {"--write"}}


def _split(args):
    flags = [a for a in args if a.startswith("-")]
    rest = [a for a in args if not a.startswith("-")]
    return flags, rest


def _check(project, github, out, compliance=False):
    results = checks.run(project, github)
    gaps = [r for r in results if r[2] == checks.GAP]
    if compliance:
        next_text = report.next_step(results, [step for step, _ in apply.work_refusals(project)] if project.is_work() else [])
    else:
        next_text = "run baseline apply . to write the missing pieces" if gaps else "nothing to fix"
    # A caller that passes its own out reads lines, as a pipe does; only print to a terminal gets the grouped view.
    if out is print and report.is_terminal(sys.stdout):
        lines = report.grouped(results, next_text, report.terminal_width(), report.takes_color(os.environ), compliance)
    else:
        lines = report.plain(results, next_text, compliance)
    for line in lines:
        out(line)
    return 1 if gaps else 0


def main(argv, out=print):
    if any(a in ("-h", "--help") for a in argv):
        out(USAGE.rstrip())
        return 0
    command, rest = (argv[0], argv[1:]) if argv else ("", [])
    flags, positional = _split(rest)
    base = [f.split("=", 1)[1] for f in flags if command in ("tests", "coverage") and f.startswith("--base=")]
    flags = [f for f in flags if not (command in ("tests", "coverage") and f.startswith("--base="))]
    commit = [f.split("=", 1)[1] for f in flags if command == "proof-owner" and f.startswith("--commit=")]
    flags = [f for f in flags if not (command == "proof-owner" and f.startswith("--commit="))]
    push = {k: [f.split("=", 1)[1] for f in flags if f.startswith(k + "=")] for k in ("--commit", "--ref", "--remote-sha")} \
        if command == "push-check" else {}
    if command == "push-check":
        flags = [f for f in flags if not f.startswith(("--commit=", "--ref=", "--remote-sha="))]
    unknown = [f for f in flags if f not in ALLOWED_FLAGS.get(command, set())]
    if unknown and command != "help":
        out("error: unknown option '%s' for '%s'" % (unknown[0], command or "baseline"))
        out(USAGE.rstrip())
        return 2
    if command == "help":
        out(USAGE.rstrip())
        return 0
    try:
        if command == "doctor":
            return doctor.run(out)
        if command == "fleet":
            return fleet.run(positional, out)
        if command == "gated":
            if len(positional) > 1:
                raise UsageError("gated takes at most one repo name")
            return gated.run(positional[0] if positional else None, out)
        if command == "guard":
            return guard.run("--write" in flags, out)
        if command == "commit-msg":
            if len(positional) != 1:
                raise UsageError("commit-msg takes the commit message file")
            return work.commit_msg(positional[0], out)
        if command == "push-check":
            if any(len(v) != 1 or not v[0] for v in push.values()) or len(positional) > 1:
                raise UsageError("push-check takes one --commit=<sha>, one --ref=<ref>, one --remote-sha=<sha> and one project")
            project = CommitProject(positional[0] if positional else ".", push["--commit"][0])
            return work.push_check(project, push["--ref"][0], push["--commit"][0], push["--remote-sha"][0], out)
        if command == "readme":
            target = Path(positional[0]) if positional else HOME / "README.md"
            return readme.run(target, "--write" in flags, out)
        if command == "proof-owner":
            if len(commit) > 1 or (commit and not commit[0]) or len(positional) > 1:
                raise UsageError("proof-owner takes one --commit=<ref> and one project")
            path = positional[0] if positional else "."
            project = CommitProject(path, commit[0]) if commit else Project(path)
            proof = checks.proof_owner(project)
            out("%s %s" % (proof.owner, proof.reason))
            return 0
        if command in ("", "check", "compliance", "apply", "gate", "lint", "coverage", "scan", "size", "tests"):
            path = positional[0] if positional else "."
            project = Project(path)
            if command == "":
                results = checks.run(project)
                out("baseline state of %s: %s; %s" % (project.root.name, report.figure_text(results), report.tally(results)))
                for line in SUMMARY:
                    out(line)
                out("readme: " + README_LINK)
                out("next: run baseline compliance . for what is missing and what to do")
                return 0
            if command in ("check", "compliance"):
                return _check(project, "--github" in flags, out, command == "compliance")
            if command == "apply":
                return apply.run(project, out)
            if command == "gate":
                return gate.stop(project, out) if "--stop" in flags else gate.run(project, out)
            if command == "lint":
                return lint.run(project, out, "--fix" in flags)
            if command == "coverage":
                if len(base) > 1 or (base and not base[0]):
                    raise UsageError("coverage takes one --base=<ref>")
                return coverage.run(project, base[0] if base else None, out)
            if command == "tests":
                if len(base) > 1 or (base and not base[0]):
                    raise UsageError("tests takes one --base=<ref>")
                return picker.run(project, base[0] if base else None, "--list" in flags, out)
            if command == "scan":
                findings = scan.scan(project)
                for rel, number, name in findings:
                    out("%s:%d %s" % (rel, number, name))
                out("scan: %d suspected secrets" % len(findings))
                if findings:
                    out("next: remove the secret, rotate it, keep it in Infisical; a line that is not a secret takes the marker baseline:allow-secret, which is the owner's call")
                return 1 if findings else 0
            long, problems, notes = size.measure(project)
            for line in problems:
                out("fail: " + line)
            for line in notes:
                out("note: " + line)
            out("size: %d files over %d lines, %d problems" % (len(long), project.rules["size_warn_line"], len(problems)))
            if problems:
                out("next: split the file; listed files may shrink but never grow")
            return 1 if problems else 0
        out("error: unknown command '%s'" % command)
        out(USAGE.rstrip())
        return 2
    except UsageError as error:
        out("error: %s" % error)
        out("next: run baseline --help")
        return 2
    except (BrokenPipeError, KeyboardInterrupt):
        return 2
    except Exception as error:  # exit 1 means a gap, so any other failure must end in 2
        out("error: unexpected failure: %s: %s" % (type(error).__name__, error))
        out("next: run baseline --help, and report this if it repeats")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
