"""apply: write the missing pieces, commit them on a task branch and stop before pushing. A second run changes nothing."""
import json
import os
import re
import stat
import subprocess

from . import block, checks, lint, size
from .project import HOME, Project, UsageError, gates_section, git, runs_pr_agent

BRANCH = "chore/baseline-setup"
GATE_LINT = "baseline lint ."
STEPS = Project.AUTO_FIX_STEPS


# The two ways a rule file line once started the gate for a crew push: a gate run with its options, and a push to the gate
# with skip options. Inside or outside a code span, the match ends before the span's closing backtick or a trailing comment.
OLD_CREW = re.compile(r"no-mistakes axi run(?:[ \t]+--[a-z-]+(?:(?:=|[ \t]+)[^\s`#-][^\s`#]*)?)*"
                      r"|git push -o no-mistakes\.skip=[a-z,]+ no-mistakes <branch>")


def crew_flow(text):
    """Rewrite each text that starts the no-mistakes crew flow to the one command crew pushes run now."""
    return OLD_CREW.sub("baseline gate", text)


def _starter(p):
    text = (HOME / "templates" / "AGENTS.starter.md").read_text()
    text = text.replace("<Project name>", p.root.name)
    return text.replace("{block}\n", block.render(p.rules))


def _rule_files(p, notes):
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
        new = crew_flow(block.replace(agents, p.rules))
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


def _gate(p, notes):
    text = p.read(".no-mistakes.yaml")
    test = p.profile().get("test_command")
    picker = p.profile().get("test_picker")
    # With the picker, the gate's test entry runs only what the change reaches; the nightly suite runs the rest.
    uses_picker = isinstance(picker, str) and picker.startswith("baseline tests")
    # A project whose ci owns the proof runs the whole suite on every pull request, so its gate runs picked tests only.
    ci = checks.proof_owner(p).owner == "ci"
    if ci:
        test = picker if uses_picker else None
    elif test and uses_picker:
        test = picker
    if text is None:
        lines = ["# Gate settings, read from the default branch. Project commands stay off."]
        if not checks.ci_workflows(p):
            lines.append("no_ci: true")
        lines += ["allow_repo_commands: false", "commands:"]
        lines.append("  lint: " + json.dumps(GATE_LINT))
        if test:
            lines = _add_test_gate(lines, json.dumps(test), notes)
        lines += _auto_fix_block()
        return {".no-mistakes.yaml": "\n".join(lines) + "\n"}
    lines = text.splitlines()
    test_gates = [g for g in p.gates() if g.get("after") == "test"]
    value, comments = (json.dumps(test) if test else None), []
    if not p.has_top_key(text, "commands"):
        lines += ["commands:", "  lint: " + json.dumps(GATE_LINT)]
    elif _commands_flow(lines):
        notes.append("commands is written inline; write it as a block with one key per line, then run apply again")
    else:
        lines = _extend_lint(p, lines, notes)
        if not test_gates and not ci:
            lines, own, comments = _take_commands_test(lines, notes)
            if own is not None:
                value = json.dumps(picker) if uses_picker else own
    if value and not test_gates and _commands_test(lines) is None:
        lines = _add_test_gate(lines, value, notes, comments)
    if uses_picker and test_gates and not any(g.get("command", "").startswith("baseline tests") for g in test_gates):
        notes.append("the profile names baseline tests, but the gate's after: test entry runs something else; point it at baseline tests")
    if p.has_pr_agent_gate():
        lines = _drop_pr_agent(lines, notes)
    if not checks.ci_workflows(p) and not any(l.strip() == "no_ci: true" for l in lines):
        lines.append("no_ci: true")
    lines = _zero_auto_fix(p, lines, notes)
    new = "\n".join(lines) + "\n"
    return {} if new == text else {".no-mistakes.yaml": new}


def _commands_test(lines):
    """The index of the test key under a block-style commands section, or None."""
    start = next((i for i, l in enumerate(lines) if l.startswith("commands:")), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i][:1] not in (" ", "\t", "", "#")), len(lines))
    return next((i for i in range(start + 1, end) if lines[i][:1] in (" ", "\t") and lines[i].strip().startswith("test:")), None)


def _take_commands_test(lines, notes):
    """Remove commands.test and the comment lines right above it; return its value as written and those comments.
    Crew pushes skip commands.test along with the test step."""
    index = _commands_test(lines)
    if index is None:
        return lines, None, []
    own = lines[index].strip()[len("test:"):].strip()
    if not own or own[0] in "|>":
        notes.append("commands.test is a multi-line value; move it into a gates entry with after: test, then run apply again")
        return lines, None, []
    top = index
    while top > 0 and lines[top - 1][:1] in (" ", "\t") and lines[top - 1].lstrip().startswith("#"):
        top -= 1
    return lines[:top] + lines[index + 1:], own, [l.strip() for l in lines[top:index]]


def _add_test_gate(lines, value, notes, comments=()):
    """The tests run as a gates entry after the test step, never as commands.test: crew pushes skip the
    test step, which is the AI test agent, and commands.test is skipped with it. value is written as given."""
    start = next((i for i, l in enumerate(lines) if l.startswith("gates:")), None)
    if start is None:
        return lines + ["gates:"] + ["  " + c for c in comments] + ["  - name: tests", "    after: test", "    command: " + value]
    if lines[start].split("#")[0].strip() != "gates:":
        notes.append("gates is written inline; write it as a block list, then run apply again")
        return lines
    end = next((i for i in range(start + 1, len(lines)) if lines[i][:1] not in (" ", "\t", "", "#", "-")), len(lines))
    first = next((l for l in lines[start + 1:end] if l.lstrip().startswith("- ")), "  - ")
    dash = first[:len(first) - len(first.lstrip())]
    entry = [dash + c for c in comments] + [dash + "- name: tests", dash + "  after: test", dash + "  command: " + value]
    return lines[:start + 1] + entry + lines[start + 1:]


def _auto_fix_block():
    return ["auto_fix:"] + ["  %s: 0" % step for step in STEPS]


def _zero_auto_fix(p, lines, notes):
    """Set every auto_fix step to 0, keeping other keys, comments and the block's indent."""
    found = p.auto_fix()
    if found is None:
        notes.append("auto_fix is written inline; write it as a block with one key per line, then run apply again")
        return lines
    if not any(l.startswith("auto_fix:") for l in lines):
        return lines + _auto_fix_block()
    start = next(i for i, l in enumerate(lines) if l.startswith("auto_fix:"))
    indent = _commands_indent(lines, start)
    body, seen, i = [], set(), start + 1
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith((" ", "\t", "#"))):
        key = lines[i].split("#")[0].strip().partition(":")[0].strip()
        if key in STEPS:
            seen.add(key)
            lead = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
            body.append(lines[i] if found.get(key) == "0" else "%s%s: 0" % (lead, key))
        else:
            body.append(lines[i])
        i += 1
    missing = ["%s%s: 0" % (indent, s) for s in STEPS if s not in seen]
    return lines[:start + 1] + missing + body + lines[i:]


def _commands_flow(lines):
    start = next((i for i, l in enumerate(lines) if l.startswith("commands:")), None)
    return start is not None and lines[start].split("#")[0].strip() != "commands:"


def _commands_indent(lines, start):
    """The indent of the first key under commands, so an added key lines up with the others."""
    for line in lines[start + 1:]:
        if line.strip() and not line.lstrip().startswith("#"):
            return line[:len(line) - len(line.lstrip())] or "  "
    return "  "


def _drop_pr_agent(lines, notes):
    """Remove the gates entries that run PR-Agent; the gates key goes too when no entry is left."""
    found = gates_section(lines)
    if found is None or found[2] is None:
        notes.append("the PR-Agent entry is not a block list entry under gates; remove it by hand, then run apply again")
        return lines
    start, end, entries = found
    kept = [e for e in entries if not runs_pr_agent(e)]
    if not any(l.lstrip().startswith("- ") for e in kept for l in e):
        return lines[:start] + lines[end:]
    return lines[:start + 1] + [l for e in kept for l in e] + lines[end:]


def _lint_value(raw, notes):
    """The lint command in a YAML scalar, or None when it is too complex to extend safely."""
    # A JSON string is a valid YAML double-quoted scalar, so every command is written as one.
    if raw[:1] == '"' and raw.endswith('"') and len(raw) > 1:
        try:
            return json.loads(raw)
        except ValueError:
            pass
    elif raw[:1] == "'" and raw.endswith("'") and len(raw) > 1:
        return raw[1:-1].replace("''", "'")
    elif raw[:1] not in ('"', "'", "|", ">", "&", "*", "!"):
        # A trailing comment would swallow the steps added after it.
        return re.sub(r"\s+#.*$", "", raw)
    notes.append("commands.lint is too complex to extend; make it baseline lint . by hand")
    return None


def _extend_lint(p, lines, notes):
    """Put baseline lint in place of the baseline's size and scan steps; the project's own steps stay for the owner to move."""
    start = next(i for i, l in enumerate(lines) if l.startswith("commands:"))
    end = next((i for i in range(start + 1, len(lines)) if lines[i][:1] not in (" ", "\t", "", "#")), len(lines))
    for i in range(start + 1, end):
        stripped = lines[i].strip()
        if stripped.startswith("lint:"):
            value = _lint_value(stripped[5:].strip(), notes)
            if value is None:
                return lines
            # A segment the profile already names as a lint step runs inside baseline lint, so it leaves the line.
            steps = p.profile().get("lint_steps")
            named = set(steps.values()) if isinstance(steps, dict) else set()
            own = checks.own_lint_segments(value)
            # A segment that already runs baseline lint stays as written: baseline's own gate puts the branch's
            # program first on PATH, and dropping that prefix would lint with whichever copy the gate finds first.
            kept = [seg for seg in (s.strip() for s in value.split("&&"))
                    if "baseline lint" in seg or (seg in own and seg not in named)]
            new = " && ".join(kept if any("baseline lint" in seg for seg in kept) else kept + [GATE_LINT])
            if new != value or not stripped[5:].strip().startswith('"'):
                lines[i] = lines[i][:len(lines[i]) - len(lines[i].lstrip())] + "lint: " + json.dumps(new)
            return lines
    lines.insert(start + 1, _commands_indent(lines, start) + "lint: " + json.dumps(GATE_LINT))
    return lines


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


def _hook(p, notes):
    shim = (HOME / "templates" / "pre-push.shim").read_text()
    path = p.root / ".githooks" / "pre-push"
    if path.is_file() and path.read_text() != shim:
        # A hook the project wrote is never replaced without you reading it first.
        if "baseline" not in path.read_text():
            notes.append(".githooks/pre-push is the project's own hook; read it, then replace it with the shim in templates/pre-push.shim")
        return {}
    if path.is_file() and os.access(path, os.X_OK):
        return {}
    return {".githooks/pre-push": shim}


def _gate_hook(p, notes):
    """The gate's pre-push path when apply should write the shim there, else None."""
    if checks.gate_problem(p) is None:
        return None
    hooks = checks.gate_hooks(p)
    path = hooks / "pre-push"
    if not hooks.is_dir():
        notes.append("the no-mistakes remote names no gate repository with a hooks folder; run no-mistakes init, then apply again")
        return None
    if path.is_file() and "baseline" not in path.read_text():
        # A gate hook someone else wrote, such as a project's own guard, is never replaced unread.
        notes.append("the gate's hooks folder holds its own pre-push (%s); read it, then replace it with templates/pre-push.shim" % path)
        return None
    return path


def _install_gate_hook(path):
    tmp = path.with_name("pre-push.baseline-tmp")
    tmp.write_text((HOME / "templates" / "pre-push.shim").read_text())
    tmp.chmod(0o755)
    tmp.replace(path)


def plan(p):
    """Return (changes, notes): files to write and what needs you."""
    notes = []
    changes = {}
    for part in (_rule_files(p, notes), _gitignore(p), _agent_settings(p, notes), _gate(p, notes), _hook(p, notes)):
        changes.update(part)
    # The long-file list depends on code files only, so it is planned from the current tree.
    changes.update(_long_files(p))
    changes.update(_lint_list(p, changes, notes))
    return changes, notes


def _tree_is_clean(p):
    out = git(p.root, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    return [l for l in out if not l[3:].startswith(".baseline/")]


def commit(p, message):
    result = subprocess.run(["git", "-C", str(p.root), "commit", "-q", "-m", message], capture_output=True, text=True)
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


def run(p, out):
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
            path.write_text(text)
            if rel == ".githooks/pre-push":
                path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            out("wrote %s" % rel)
        git(p.root, "config", "--local", "core.hooksPath", ".githooks")
        if changes:
            tracked = sorted(changes) + ([".baseline/profile.json"] if p.exists(".baseline/profile.json") else [])
            git(p.root, "add", "--", *tracked)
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
