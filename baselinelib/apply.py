"""apply: write the missing pieces, commit them on a task branch and stop before pushing. A second run changes nothing."""
import json
import os
import re
import stat
import subprocess

from . import block, checks, lint, size, work
from .project import HOME, UsageError, git, write_lf

BRANCH = "chore/baseline-setup"


# The two ways a rule file line once started the gate for a crew push: a gate run with its options, and a push to the gate
# with skip options. Inside or outside a code span, the match ends before the span's closing backtick or a trailing comment.
OLD_CREW = re.compile(r"no-mistakes axi run(?:[ \t]+--[a-z-]+(?:(?:=|[ \t]+)[^\s`#-][^\s`#]*)?)*"
                      r"|git push -o no-mistakes\.skip=[a-z,]+ no-mistakes <branch>")


def crew_flow(text):
    """Rewrite each text that starts the no-mistakes crew flow to the one command crew pushes run now."""
    return OLD_CREW.sub("baseline gate", text)


def _starter(p):
    text = (HOME / "templates" / "AGENTS.starter.md").read_text(encoding="utf-8")
    text = text.replace("<Project name>", p.root.name)
    return text.replace("{block}\n", block.render(p.rules, p.profile()))


def _work_rule_files(p, notes):
    """A work project keeps its rules in AGENTS.md alone: no CLAUDE.md is written, and one that holds text is the team's."""
    agents = p.read("AGENTS.md")
    claude = (p.read("CLAUDE.md") or "").strip()
    if claude and claude != "@AGENTS.md":
        notes.append("CLAUDE.md holds text; move what the team wants for every agent into AGENTS.md by hand")
    new = _starter(p) if agents is None else crew_flow(block.replace(agents, p.rules, p.profile()))
    return {} if new == agents else {"AGENTS.md": new}


def _rule_files(p, notes):
    if p.is_work():
        return _work_rule_files(p, notes)
    agents, claude = p.read("AGENTS.md"), p.read("CLAUDE.md")
    out = {}
    pointer = claude is not None and claude.strip() == "@AGENTS.md"
    if agents is None and claude and not pointer:
        # CLAUDE.md content becomes AGENTS.md; the block goes in unless it is there already.
        agents = claude
    elif agents is None:
        out["AGENTS.md"] = _starter(p)
        agents = None
    if agents is not None:
        new = crew_flow(block.replace(agents, p.rules, p.profile()))
        if new != p.read("AGENTS.md"):
            out["AGENTS.md"] = new
    if not pointer:
        if claude and p.read("AGENTS.md") is not None:
            notes.append("CLAUDE.md and AGENTS.md both hold text; merge CLAUDE.md into AGENTS.md by hand")
        else:
            out["CLAUDE.md"] = "@AGENTS.md\n"
    return out


def _gitignore(p):
    if checks.env_ignored(p):
        return {}
    text = p.read(".gitignore") or ""
    if text and not text.endswith("\n"):
        text += "\n"
    return {".gitignore": text + ".env\n"}


# A shim checked out with CRLF fails with "/bin/sh^M: bad interpreter", which a Windows clone made with
# core.autocrlf=true does without this line.
HOOK_EOL = ".githooks/* text eol=lf"
EOL_PATTERNS = ("*", ".githooks/*", "/.githooks/*", ".githooks/pre-push", "/.githooks/pre-push")


def _gitattributes(p):
    text = p.read(".gitattributes") or ""
    for line in text.splitlines():
        words = line.split()
        if words and words[0] in EOL_PATTERNS and "eol=lf" in words[1:]:
            return {}
    if text and not text.endswith("\n"):
        text += "\n"
    return {".gitattributes": text + HOOK_EOL + "\n"}


def _agent_settings(p, notes):
    text = p.read(".claude/settings.json")
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        notes.append(".claude/settings.json is not valid JSON; fix it, then run apply again")
        return {}
    deny = data.setdefault("permissions", {}).setdefault("deny", [])
    # Only the exact entry apply once wrote goes; a project's own entries stay.
    want = [e for e in deny if e != checks.OLD_PUSH_DENY] + ([] if checks.PUSH_DENY in deny else [checks.PUSH_DENY])
    if want == deny:
        return {}
    data["permissions"]["deny"] = want
    return {".claude/settings.json": json.dumps(data, indent=2) + "\n"}


def _long_files(p):
    """Write the list once. Afterwards apply may lower or drop an entry, never add or raise one."""
    over, _, _ = size.measure(p)
    if not p.exists(size.LIST_FILE):
        return {size.LIST_FILE: size.render_list(over)}
    listed = size.read_list(p)
    kept = {rel: min(listed[rel], over[rel]) for rel in listed if rel in over}
    new = size.render_list(kept)
    return {} if new == p.read(size.LIST_FILE) else {size.LIST_FILE: new}


def _lint_list(p, changes, notes):
    """List today's lint findings, counted as the files will be once this run's other changes are written."""
    found, broken = lint.run_steps(p)
    found += lint.search(p, changes)
    for name, code, _ in broken:
        notes.append("lint step %s exited %d without naming a file and line, so its entries on %s stay as they were; "
                     "fix it, then run apply again" % (name, code, lint.LIST_FILE))
    new = lint.updated_list(p, found, broken)
    return {} if new == p.read(lint.LIST_FILE) else {lint.LIST_FILE: new}


def _hook(p, notes, name="pre-push"):
    shim = (HOME / "templates" / (name + ".shim")).read_text(encoding="utf-8")
    path = p.root / ".githooks" / name
    if path.is_file() and path.read_text(encoding="utf-8") != shim:
        # A hook the project wrote is never replaced without you reading it first.
        if "baseline" not in path.read_text(encoding="utf-8"):
            notes.append(".githooks/%s is the project's own hook; read it, then replace it with the shim in templates/%s.shim" % (name, name))
        return {}
    if path.is_file() and os.access(path, os.X_OK):
        return {}
    return {".githooks/" + name: shim}


def _gate_hook(p, notes):
    """The gate's pre-push path when apply should write the shim there, else None."""
    if checks.gate_problem(p) is None:
        return None
    hooks = checks.gate_hooks(p)
    path = hooks / "pre-push"
    if not hooks.is_dir():
        notes.append("the no-mistakes remote names no gate repository with a hooks folder; run no-mistakes init, then apply again")
        return None
    if path.is_file() and "baseline" not in path.read_text(encoding="utf-8"):
        # A gate hook someone else wrote, such as a project's own guard, is never replaced unread.
        notes.append("the gate's hooks folder holds its own pre-push (%s); read it, then replace it with templates/pre-push.shim" % path)
        return None
    return path


def _install_gate_hook(path):
    tmp = path.with_name("pre-push.baseline-tmp")
    write_lf(tmp, (HOME / "templates" / "pre-push.shim").read_text(encoding="utf-8"))
    tmp.chmod(0o755)
    tmp.replace(path)


def plan(p):
    """Return (changes, notes): files to write and what needs you."""
    notes = []
    changes = {}
    # A work project's agent guard lives in the computer's Copilot settings, never in the project.
    settings = {} if p.is_work() else _agent_settings(p, notes)
    parts = [_rule_files(p, notes), _gitignore(p), _gitattributes(p), settings, _hook(p, notes)]
    if p.is_work():
        parts.append(_hook(p, notes, "commit-msg"))
    for part in parts:
        changes.update(part)
    # The long-file list depends on code files only, so it is planned from the current tree.
    changes.update(_long_files(p))
    changes.update(_lint_list(p, changes, notes))
    return changes, notes


def _tree_is_clean(p):
    out = git(p.root, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    return [l for l in out if not l[3:].startswith(".baseline/")]


def commit(p, message):
    result = subprocess.run(["git", "-C", str(p.root), "commit", "-q", "-m", message], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise UsageError("git commit failed: %s" % result.stderr.strip())


def _has_branch(p, ref):
    return git(p.root, "show-ref", "--verify", "--quiet", ref, check=False).returncode == 0


def _default_branch(p):
    """The branch origin/HEAD names, else main, else master, else None."""
    named = git(p.root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False).stdout.strip()
    if named.startswith("origin/"):
        return named[len("origin/"):]
    return next((b for b in ("main", "master")
                 if _has_branch(p, "refs/heads/" + b) or _has_branch(p, "refs/remotes/origin/" + b)), None)


def _work_branch(p):
    """The branch apply commits on, switching to a new BRANCH only from the default branch or a detached head.

    A crew's linked worktrees each sit on their own task branch; one shared BRANCH would move a task's
    work off its branch, and a second worktree could not create it again.
    """
    current = git(p.root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    if current and current != _default_branch(p):
        return current
    if _has_branch(p, "refs/heads/" + BRANCH):
        raise UsageError("branch %s already exists; switch to it or delete it, then run apply again" % BRANCH)
    git(p.root, "switch", "-c", BRANCH)
    return BRANCH


HOOK_FILES = (".githooks/pre-push", ".githooks/commit-msg")
WORK_MESSAGE = "%s - Set up baseline"
# The files a work setup commits: what plan writes there, and the profile the skill writes beside them.
WORK_PIECES = ("AGENTS.md", ".gitignore", ".gitattributes") + HOOK_FILES + (size.LIST_FILE, lint.LIST_FILE, ".baseline/profile.json")


def _uncommitted(p, paths):
    """The paths that differ from HEAD, staged, unstaged or untracked, sorted; git ignores a path that matches nothing."""
    out = git(p.root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", "--", *paths).stdout
    return sorted({entry[3:] for entry in out.split("\0") if entry})


def _keyed_branch(p):
    """The branch a work apply writes on, which must already carry a Jira key: apply never creates or commits one."""
    current = git(p.root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    if not current or current == _default_branch(p):
        raise UsageError("a work project's setup goes on its own branch, and %s is not one: switch to a branch named "
                         "<prefix>/<JIRA-KEY>-<topic>, such as feature/PROJ-123-baseline-setup, then run apply again; nothing was written"
                         % (current or "a detached head"))
    key = work.key_in(current)
    if key is None:
        raise UsageError("branch %s carries no Jira key: switch to a branch named <prefix>/<JIRA-KEY>-<topic>, such as "
                         "feature/PROJ-123-baseline-setup, then run apply again; nothing was written" % current)
    return current, key


def _run_work(p, out):
    """A work project is reviewed by its owner before anything is committed: apply writes the pieces, stages and
    commits nothing, and each run prints the command that commits every piece still uncommitted, with a message
    that starts with the key the branch carries."""
    if checks.copilot_instructions_text(p):
        raise UsageError("%s holds text: decide with the team where the rules live, move what stays into AGENTS.md, "
                         "then run apply again; nothing was written" % checks.COPILOT_INSTRUCTIONS)
    branch, key = _keyed_branch(p)
    changes, notes = plan(p)
    hooks_set = git(p.root, "config", "--local", "core.hooksPath", check=False).stdout.strip() == ".githooks"
    for rel, text in sorted(changes.items()):
        path = p.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        write_lf(path, text)
        if rel in HOOK_FILES:
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        out("wrote %s" % rel)
    if not hooks_set:
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        out("set core.hooksPath to .githooks in this working copy")
    # A later run may write one piece while earlier ones still wait, so the list is every piece that differs from
    # HEAD, never only this run's. Only pieces are named, so unrelated work in progress is never staged.
    pieces = _uncommitted(p, sorted(set(WORK_PIECES) | set(changes)))
    if not changes and hooks_set:
        out("nothing to do: every piece apply writes is already in place")
    if pieces:
        out("nothing was staged or committed: review the changes on %s first" % branch)
    for note in notes:
        out("needs you: " + note)
    gaps = [r for r in checks.run(p) if r[2] == checks.GAP]
    for number, rule_id, _, detail in gaps:
        out("gap remains: %s - %s" % (rule_id, detail))
    if pieces:
        # Git for Windows clones with core.fileMode=false, which stages a hook as 100644 and so skips it elsewhere.
        out("next: after your review, run: git add -- %s && git add --chmod=+x %s && git commit -m \"%s\""
            % (" ".join(pieces), " ".join(HOOK_FILES), WORK_MESSAGE % key))
    elif gaps or notes:
        out("next: fix what is listed, then run: baseline check .")
    else:
        out("next: review the branch, then push through the gate")
    return 1 if gaps else 0


def run(p, out):
    if p.is_work():
        return _run_work(p, out)
    dirty = _tree_is_clean(p)
    if dirty:
        raise UsageError("the working copy has uncommitted changes; commit or stash them first (%s)" % dirty[0][3:])
    changes, notes = plan(p)
    hooks_set = git(p.root, "config", "--local", "core.hooksPath", check=False).stdout.strip() == ".githooks"
    gate_hook = _gate_hook(p, notes)
    if gate_hook is not None:
        # Like the hook folder, the gate's hooks are local to this computer and need no branch.
        _install_gate_hook(gate_hook)
        out("installed the baseline shim as the gate's pre-push: %s" % gate_hook)
    if not changes and hooks_set:
        if gate_hook is None:
            out("nothing to do: every piece apply writes is already in place")
    elif not changes:
        # The hook folder is local git config, the one-time step of each working copy; it needs no branch.
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        out("set core.hooksPath to .githooks in this working copy; no files changed")
    else:
        branch = _work_branch(p)
        if "AGENTS.md" in changes and p.read("AGENTS.md") is None and p.exists("CLAUDE.md") \
                and p.read("CLAUDE.md").strip() != "@AGENTS.md":
            # A separate rename commit lets history follow CLAUDE.md into AGENTS.md.
            git(p.root, "mv", "CLAUDE.md", "AGENTS.md")
            commit(p, "chore: move CLAUDE.md to AGENTS.md")
            out("moved CLAUDE.md to AGENTS.md")
        for rel, text in sorted(changes.items()):
            path = p.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            write_lf(path, text)
            if rel == ".githooks/pre-push":
                path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            out("wrote %s" % rel)
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        if changes:
            tracked = sorted(changes) + ([".baseline/profile.json"] if p.exists(".baseline/profile.json") else [])
            git(p.root, "add", "--", *tracked)
            # Git for Windows clones with core.fileMode=false, which stages the shim as 100644 and so skips the hook elsewhere.
            if ".githooks/pre-push" in changes:
                git(p.root, "add", "--chmod=+x", "--", ".githooks/pre-push")
            commit(p, "chore: set up baseline")
            out("committed on %s; nothing was pushed" % branch)
    for note in notes:
        out("needs you: " + note)
    gaps = [r for r in checks.run(p) if r[2] == checks.GAP]
    for number, rule_id, _, detail in gaps:
        out("gap remains: %s - %s" % (rule_id, detail))
    if gaps or notes:
        out("next: fix what is listed, commit it, then run: baseline check .")
    else:
        out("next: review the branch, then push through the gate")
    return 1 if gaps else 0
