"""The checks, one per rule in rules/rules.json. Each returns (status, detail) or (status, detail, fixes).

A fix is (who, action), one per cause: apply (baseline apply writes it), profile (a fact for .baseline/profile.json,
read from the project's files) or you (the owner's decision or a code change). The detail says only what is missing.
"""
import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

from . import block, guard, lint, picker, scan, size, work
from .project import HOME, SKIPPED_PARTS, UsageError, git

PASS, GAP, WARNING, NOT_YET, OFF = "pass", "gap", "warning", "not yet", "off"
APPLY, PROFILE, YOU = "apply", "profile", "you"
GITHUB_COMMAND = "BASELINE_GITHUB_COMMAND"
QUICK_CHECK = "baseline gate"


COPILOT_INSTRUCTIONS = ".github/copilot-instructions.md"


def copilot_instructions_text(p):
    """The text of Copilot's own instructions file, which a work project may already use for its rules."""
    return (p.read(COPILOT_INSTRUCTIONS) or "").strip()


def _work_rule_file(p):
    """A work project keeps its rules in AGENTS.md alone, which Copilot reads in VS Code and JetBrains, and asks no
    CLAUDE.md. Text in Copilot's own file means the team already chose where rules live, so nothing is written over it."""
    if copilot_instructions_text(p):
        return GAP, "%s holds text" % COPILOT_INSTRUCTIONS, [
            (YOU, "decide with the team where the rules live, then move the text into AGENTS.md")]
    agents = p.read("AGENTS.md")
    if agents is None:
        return GAP, "AGENTS.md missing", [(APPLY, "write AGENTS.md with the work block")]
    found = block.find(agents)
    if not found:
        return GAP, "baseline block missing in AGENTS.md", [(APPLY, "write the work block into AGENTS.md")]
    version = p.rules["version"]
    if found[0] < version:
        return WARNING, "baseline block is v%d, current is v%d" % (found[0], version), [(APPLY, "rewrite the baseline block to v%d" % version)]
    if found[1] != block.render(p.rules, p.profile()):
        return WARNING, "baseline block differs from the current rules", [(APPLY, "rewrite the baseline block to the current rules")]
    if block.has_placeholders(agents):
        return WARNING, "starter placeholders remain in AGENTS.md", [(YOU, "replace each starter placeholder in AGENTS.md with the project's own text")]
    return PASS, "AGENTS.md alone, with the current work block v%d" % version


def _verdict(causes, ok):
    """Fold causes, each (status, detail, fixes), into one result: the worst status, every detail and every fix."""
    if not causes:
        return PASS, ok, []
    status = GAP if any(c[0] == GAP for c in causes) else WARNING
    return status, "; ".join(c[1] for c in causes), [f for c in causes for f in c[2]]


def _rule_file(p):
    if p.is_work():
        return _work_rule_file(p)
    agents = p.read("AGENTS.md")
    claude = p.read("CLAUDE.md")
    if agents is None:
        write = ("write AGENTS.md with the baseline block and CLAUDE.md as the one line @AGENTS.md, "
                 "moving rules held in CLAUDE.md into AGENTS.md")
        return _verdict([(GAP, "AGENTS.md missing", [(APPLY, write)])], "")
    causes = []
    if not block.holds_text(claude) and (claude is None or claude.strip() != "@AGENTS.md"):
        causes.append((GAP, "CLAUDE.md missing", [(APPLY, "write CLAUDE.md as the one line @AGENTS.md")]))
    elif block.holds_text(claude):
        merge = ("merge CLAUDE.md into AGENTS.md by hand, then leave CLAUDE.md as the one line @AGENTS.md; "
                 "apply never merges two files that hold text")
        causes.append((GAP, "CLAUDE.md is not the one line @AGENTS.md", [(YOU, merge)]))
    found = block.find(agents)
    version = p.rules["version"]
    if not found:
        causes.append((GAP, "baseline block missing in AGENTS.md", [(APPLY, "add the baseline block to AGENTS.md")]))
    elif found[0] < version:
        causes.append((WARNING, "baseline block is v%d, current is v%d" % (found[0], version), [(APPLY, "rewrite the baseline block to v%d" % version)]))
    elif found[1] != block.render(p.rules, p.profile()):
        causes.append((WARNING, "baseline block differs from the current rules", [(APPLY, "rewrite the baseline block to the current rules")]))
    if block.has_placeholders(agents):
        causes.append((WARNING, "starter placeholders remain in AGENTS.md", [(YOU, "replace each starter placeholder in AGENTS.md with the project's own text")]))
    return _verdict(causes, "AGENTS.md, one-line CLAUDE.md and current block v%d" % version)


# A path is a backticked word with a slash; globs, placeholders, home and absolute paths and URLs are not checked.
PATH_RE = re.compile(r"`([^`\s*?<>{}$~]+/[^`\s*?<>{}$~]*)`")


def missing_paths(p, text):
    found = []
    for raw in PATH_RE.findall(text):
        rel = raw.split(":")[0].removeprefix("./").rstrip("/")
        if not rel or "://" in raw or rel.startswith(("/", "-", "..")):
            continue
        if not p.exists(rel) and rel not in found:
            found.append(rel)
    return found


def _rule_file_small(p):
    agents = p.read("AGENTS.md")
    if agents is None:
        return NOT_YET, "no rule file yet"
    words = len(agents.split())
    most, warn = p.rules["rule_file_max_words"], p.rules["rule_file_warn_words"]
    causes = []
    if words > warn:
        causes.append((GAP if words > most else WARNING, "AGENTS.md has %d words, over the %d-word %s" % (
            words, most if words > most else warn, "ceiling" if words > most else "warning"),
            [(YOU, "prune AGENTS.md to %d words or fewer: keep what almost every session needs" % warn)]))
    gone = missing_paths(p, agents)
    if gone:
        causes.append((GAP, "AGENTS.md names paths that do not exist: %s" % ", ".join(gone), [(YOU, "correct or remove each path AGENTS.md names that does not exist")]))
    return _verdict(causes, "AGENTS.md has %d words and every path it names exists" % words)


ON_KEY_RE = re.compile(r"""^(?:on|"on"|'on')\s*:(.*)$""")


def _uncomment(line):
    return re.sub(r"(^|\s)#.*$", "", line).rstrip()


def _flow_items(body):
    """The top-level names in the inside of a [list] or {map}: an item's text before its first colon."""
    names, depth, part = [], 0, ""
    for ch in body + ",":
        depth += (ch in "[{") - (ch in "]}")
        if ch == "," and depth == 0:
            names.append(part.split(":")[0].strip().strip("'\""))
            part = ""
        else:
            part += ch
    return [n for n in names if n]


def _walk_on(text):
    """The events under a workflow's top-level on: key, in its word, [list], {map} or block form, as (event, value,
    children): value is the text after the event's own colon and children the deeper lines under it. None when unread."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if ON_KEY_RE.match(l)), None)
    if start is None:
        return None
    inline = _uncomment(ON_KEY_RE.match(lines[start]).group(1)).strip()
    if inline[:1] in ("[", "{"):
        if inline[-1:] != {"[": "]", "{": "}"}[inline[0]]:
            return None
        # A {map} may carry filters in nested braces, which the reader does not parse.
        value = "?" if inline[0] == "{" and any(k in inline for k in FILTER_KEYS + OTHER_FILTER_KEYS) else ""
        return [(e, value, []) for e in _flow_items(inline[1:-1])] or None
    if inline:
        return [(inline.strip("'\""), "", [])]
    found, indent = [], None
    for line in lines[start + 1:]:
        body = _uncomment(line)
        if not body.strip():
            continue
        depth = len(body) - len(body.lstrip())
        # YAML lets a list under a key start at the key's own column; any other column-0 line is the next key.
        if depth == 0 and not (body.startswith("-") and indent in (None, 0)):
            break
        indent = depth if indent is None else indent
        if depth < indent:
            break
        if depth == indent:
            item = body.strip()
            if item.startswith("-"):
                found.append((item[1:].strip().strip("'\""), "", []))
            else:
                name, _, value = item.partition(":")
                found.append((name.strip().strip("'\""), value.strip(), []))
        elif found:
            found[-1][2].append(body)
    return found or None


def _flow_values(text):
    text = text.strip()
    if text[:1] == "[":
        text = text[1:text.rfind("]")] if "]" in text else text[1:]
    return [v.strip().strip("'\"") for v in text.split(",") if v.strip().strip("'\"")]


FILTER_KEYS = ("branches", "branches-ignore", "tags")
# Filters that narrow a run further; the reader does not model them, so an event that has one is unread.
OTHER_FILTER_KEYS = ("types", "paths", "paths-ignore")


def _filters(children):
    """The lines under one event as {key: patterns}; a key the reader does not model is "?"."""
    found = {}
    for i, line in enumerate(children):
        key, _, rest = line.strip().partition(":")
        if key in OTHER_FILTER_KEYS:
            found["?"] = []
        if key not in FILTER_KEYS:
            continue
        rest = _uncomment(rest).strip()
        if rest:
            found[key] = _flow_values(rest)
            continue
        depth, values = len(line) - len(line.lstrip()), []
        for after in children[i + 1:]:
            if len(after) - len(after.lstrip()) < depth or not after.strip().startswith("-"):
                break
            values.append(after.strip()[1:].strip().strip("'\""))
        found[key] = values
    return found


def workflow_triggers(text):
    """Each event under a workflow's on: key with its filters, or None when the events are unread. An event whose
    filters are not fully read, such as a value on its own line or a paths filter, carries the key "?"."""
    walked = _walk_on(text)
    if walked is None:
        return None
    triggers = {}
    for event, value, children in walked:
        filters = _filters(children)
        # GitHub reads ?, + and [] in a branch pattern as repetition and a character class; the reader models none.
        if any(c in pattern for key in ("branches", "branches-ignore") for pattern in filters.get(key, []) for c in "?+["):
            filters["?"] = []
        if value == "?" or (value and value not in ("{}", "[]", "null", "~")):
            filters["?"] = []
        triggers[event] = filters
    return triggers


# The events that give a pull request checks of their own. pull_request_target runs the base branch's workflow,
# so a workflow in the pushed commit is not what runs there and it is no pull request check here.
PR_EVENTS = {"pull_request", "merge_group"}
DEFAULT_BRANCHES = ("main", "master")
# Branch names the hook accepts, one per type, kept equal to the type list in hooks/pre-push: a push filter gives pull requests checks only when it lets them all in.
PROBE_BRANCHES = tuple(t + "/x" for t in ("feat", "fix", "chore", "test", "refactor", "docs", "perf", "ci", "build", "inf", "tmp"))


def _glob(pattern):
    """GitHub's branch pattern as a regular expression: ** is any characters and * stays inside one path part.
    A pattern with ?, + or [ never gets here: workflow_triggers marks its event unread."""
    out, i = "", 0
    while i < len(pattern):
        two = pattern[i:i + 2]
        if two == "**":
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return out


def _matches(patterns, branch):
    """GitHub's reading of a branch list: patterns in order, a ! pattern takes a match back out."""
    included = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        if re.fullmatch(_glob(pattern.removeprefix("!")), branch):
            included = not negated
    return included


def _lets_in(filters, branch):
    """True when the branches or branches-ignore filter lets a push or pull request on branch through."""
    if "branches" in filters:
        return _matches(filters["branches"], branch)
    if "branches-ignore" in filters:
        return not _matches([p for p in filters["branches-ignore"] if not p.startswith("!")], branch)
    return "tags" not in filters


def runs_on_pull_requests(text):
    """True when a pull request to the default branch gets this workflow's checks: it runs on a pull request or a
    merge group that takes the default branch, or on a push that every other branch gets. False when it does not; None when its events or filters are unread."""
    triggers = workflow_triggers(text)
    if triggers is None:
        return None
    unread = False
    for event, filters in triggers.items():
        if "?" in filters:
            unread = unread or event in PR_EVENTS | {"push", "pull_request_target"}
        elif event in PR_EVENTS:
            if any(_lets_in(filters, b) for b in DEFAULT_BRANCHES):
                return True
        elif event == "push" and all(_lets_in(filters, b) for b in PROBE_BRANCHES):
            return True
    return None if unread else False


def runs_on_default_branch(text):
    """True when a push to the default branch runs this workflow; None when its events or filters are unread."""
    triggers = workflow_triggers(text)
    if triggers is None:
        return None
    filters = triggers.get("push")
    if filters is None:
        return False
    return None if "?" in filters else any(_lets_in(filters, b) for b in DEFAULT_BRANCHES)


WORKFLOW_RE = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")


class Proof:
    """Who owns a project's proof: owner is local or ci; claimed says the profile names ci; main says the
    claimed workflow also runs on a push to the default branch; coverage_step says it runs baseline coverage after
    the test entry, which the changed-line coverage rule reads."""

    def __init__(self, owner, reason, claimed=False, workflow=None, main=False, coverage_step=False):
        self.owner, self.reason, self.claimed, self.workflow, self.main = owner, reason, claimed, workflow, main
        self.coverage_step = coverage_step


def test_entries(p):
    """The commands that run the project's tests: the profile's test_command."""
    entries = [p.profile().get("test_command")]
    # The picker runs only the tests a change reaches, so it is not the suite a workflow must run.
    return [e for e in entries if isinstance(e, str) and e.strip() and not e.startswith("baseline tests")]


COMMAND_SEPARATOR_RE = re.compile(r"&&|\|\||[;|(]")


def runs_entry(line, entry):
    """True when a command on a workflow line is entry, the whole command and not a longer name. A command starts at
    the line's start or after a separator, and entry may itself hold a separator, so the rest of the line is matched."""
    starts = [0] + [m.end() for m in COMMAND_SEPARATOR_RE.finditer(line)]
    for start in starts:
        rest = line[start:].strip().removeprefix("- ").strip().removeprefix("run:").strip().lstrip("'\"")
        if re.match(re.escape(entry) + r"(\s|['\"]|$)", rest):
            return True
    return False


COVERAGE_ENTRY = "baseline coverage"


def _coverage_after(lines, entries):
    """True when the workflow runs baseline coverage after a test entry: on a later line, or later on the same one."""
    tests = [(n, line.find(e)) for n, line in enumerate(lines) for e in entries if runs_entry(line, e)]
    cover = [(n, line.find(COVERAGE_ENTRY)) for n, line in enumerate(lines) if runs_entry(line, COVERAGE_ENTRY)]
    return bool(tests) and any(c > min(tests) for c in cover)


def proof_owner(p):
    """The one reader of who owns a project's proof. It answers ci only when the profile's proof_owner is
    ci:<workflow file> and that file is in the project (the pushed commit, for the hook), runs on pull requests
    and runs one of the project's test entries, written whole on one line of the file. In every other case it
    answers local with the reason, so a wrong claim fails closed."""
    claim = p.profile().get("proof_owner")
    if claim is None or claim == "local":
        return Proof("local", "the profile makes no ci claim")
    if not isinstance(claim, str) or not claim.startswith("ci:"):
        return Proof("local", "proof_owner must be local or ci:<workflow file>", claimed=True)
    path = claim[3:].strip()
    if not WORKFLOW_RE.match(path):
        return Proof("local", "a ci claim names a workflow file under .github/workflows, not %r" % path, claimed=True)
    text = p.read(path)
    if text is None:
        return Proof("local", "the claimed workflow %s is not in the project" % path, claimed=True)
    runs = runs_on_pull_requests(text)
    if runs is not True:
        why = "its events cannot be read" if runs is None else "it does not run on pull requests, or only on pushes to main"
        return Proof("local", "the claimed workflow %s gives a pull request no checks: %s" % (path, why), claimed=True)
    entries = test_entries(p)
    if not entries:
        return Proof("local", "the project names no test entry for the workflow to run", claimed=True)
    lines = [_uncomment(l) for l in text.splitlines()]
    if not any(runs_entry(line, entry) for entry in entries for line in lines):
        return Proof("local", "the claimed workflow %s does not run the test entry: %s" % (path, " or ".join(entries)), claimed=True)
    return Proof("ci", "%s runs the test entry on pull requests" % path, claimed=True, workflow=path,
                 main=runs_on_default_branch(text) is True, coverage_step=_coverage_after(lines, entries))


def shim_problem(p):
    """Why the shared baseline hook would not run on a push from this working copy, or None when it would."""
    hook = p.root / ".githooks" / "pre-push"
    if not hook.is_file():
        return ".githooks/pre-push missing"
    if not os.access(hook, os.X_OK):
        return ".githooks/pre-push is not executable"
    if "baseline" not in hook.read_text(encoding="utf-8"):
        return ".githooks/pre-push is not the baseline shim"
    path = git(p.root, "config", "--local", "core.hooksPath", check=False).stdout.strip()
    if path != ".githooks":
        return "core.hooksPath is not .githooks in this working copy"
    return None


def gate_hooks(p):
    """The hooks folder of the gate behind the no-mistakes remote, or None when that remote is missing or not a local path."""
    url = git(p.root, "config", "--get", "remote.no-mistakes.url", check=False).stdout.strip()
    url = url.removeprefix("file://")
    # A gate is a repository on this computer; a URL or host:path form names no folder apply can write to.
    if not url or "://" in url or (":" in url.split("/")[0] and not os.path.isabs(url)):
        return None
    return (p.root / url).resolve() / "hooks"


def gate_problem(p):
    """Why the gate's run worktrees would push without the shared hook, or None when they would not."""
    hooks = gate_hooks(p)
    if hooks is None:
        return None
    if not hooks.is_dir():
        return "the no-mistakes remote names no gate repository with a hooks folder"
    # no-mistakes points each run worktree's hooks at this folder, so .githooks never runs there.
    hook = hooks / "pre-push"
    if not hook.is_file():
        return "the gate's hooks folder has no pre-push, so its run worktrees push unguarded"
    if hook.read_text(encoding="utf-8") != (HOME / "templates" / "pre-push.shim").read_text(encoding="utf-8"):
        return "the gate's hooks folder holds a pre-push that is not the baseline shim"
    if not os.access(hook, os.X_OK):
        return "the gate's pre-push is not executable"
    return None


SHIM_FILE = HOME / "templates" / "pre-push.shim"


def _shim_fix(p):
    """Who clears a shim problem: apply, unless the project's own hook is there or the shim only lacks the executable bit, which apply does not rewrite."""
    hook = p.root / ".githooks" / "pre-push"
    text = hook.read_text(encoding="utf-8") if hook.is_file() else None
    if text is not None and "baseline" not in text:
        return YOU, "read the project's own .githooks/pre-push, then replace it with templates/pre-push.shim; apply never overwrites it"
    if text is not None and text != SHIM_FILE.read_text(encoding="utf-8") and not os.access(hook, os.X_OK):
        return YOU, "make .githooks/pre-push executable with chmod +x"
    return APPLY, "write the .githooks/pre-push shim and set core.hooksPath to .githooks"


def _gate_fix(p):
    hooks = gate_hooks(p)
    hook = hooks / "pre-push"
    if not hooks.is_dir():
        return YOU, "repair the no-mistakes remote so it names a gate repository with a hooks folder, or remove it with git remote remove no-mistakes"
    if hook.is_file() and "baseline" not in hook.read_text(encoding="utf-8"):
        return YOU, "read the gate's own pre-push, then replace it with templates/pre-push.shim; apply never overwrites it"
    return APPLY, "install the baseline shim as the gate's pre-push, executable"


def _push_hook(p):
    causes = [(GAP, problem, [fix(p)]) for problem, fix in ((shim_problem(p), _shim_fix), (gate_problem(p), _gate_fix)) if problem]
    if causes:
        return _verdict(causes, "")
    if gate_hooks(p) is not None:
        return PASS, ".githooks/pre-push set in this working copy and in the gate's hooks folder"
    return PASS, ".githooks/pre-push set in this working copy"


# --no-verify skips the push hook, so the agent may not pass it in any position; the hook decides every other push.
# One entry with no spaces around the flag: a live Claude Code session let `git push origin x --no-verify` through
# Bash(git push * --no-verify *), whose trailing " *" needs more text after the flag.
PUSH_DENY = "Bash(git push *--no-verify*)"
# The blanket entry apply wrote before; it refused the documented pushes in the owner's own Claude Code sessions.
OLD_PUSH_DENY = "Bash(git push:*)"


def _agent_no_push(p):
    if p.is_work():
        # Copilot's hook sits in the computer's own settings, so a teammate who works another way is never blocked.
        found = guard.problem()
        if found:
            return GAP, found, [(YOU, "run baseline guard --write on this computer to put the Copilot guard in place")]
        return PASS, "Copilot preToolUse guard refuses --no-verify, force pushes and core.hooksPath changes"
    text = p.read(".claude/settings.json")
    if text is None:
        return GAP, ".claude/settings.json missing", [(APPLY, "write .claude/settings.json with the deny rule for git push --no-verify")]
    try:
        deny = json.loads(text).get("permissions", {}).get("deny", [])
    except (ValueError, AttributeError):
        return GAP, ".claude/settings.json is not valid JSON", [(YOU, "repair .claude/settings.json so it is valid JSON; apply stops on a file it cannot read")]
    if OLD_PUSH_DENY in deny:
        return GAP, "deny rule %s blocks every push" % OLD_PUSH_DENY, [(APPLY, "narrow the deny rule to %s" % PUSH_DENY)]
    if PUSH_DENY not in deny:
        return GAP, "no deny rule for git push --no-verify", [(APPLY, "add the deny rule %s" % PUSH_DENY)]
    return PASS, "agent deny rule for git push --no-verify"


# A line that still starts the no-mistakes gate run: crew pushes run baseline gate, which has no second tool in the push path.
GATE_START_RE = re.compile(r"no-mistakes axi run\b")
# The words after git push, up to the end of a Markdown code span; the remote is the first word that is not an option.
GIT_PUSH_RE = re.compile(r"\bgit push((?:[ \t]+[^\s`]+)*)")
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def _pushes_to_gate(line):
    """True when a git push in line names the gate's remote, no-mistakes, as its remote."""
    for after_push in GIT_PUSH_RE.findall(line):
        words = iter(after_push.split())
        for word in words:
            if word in PUSH_OPTIONS_WITH_VALUE:
                next(words, None)
            elif not word.startswith("-"):
                if word.rstrip(",.;:)'\"") == "no-mistakes":
                    return True
                break
    return False


def gate_start_lines(text):
    """The line numbers of text that start a no-mistakes gate run or push to the gate's remote."""
    return [n for n, line in enumerate(text.splitlines(), 1) if _pushes_to_gate(line) or GATE_START_RE.search(line)]


def _crew_push(p):
    files = [(name, p.read(name)) for name in ("AGENTS.md", "CLAUDE.md")]
    files = [(name, text) for name, text in files if text is not None]
    if not files:
        return NOT_YET, "no rule file yet"
    causes = []
    found = block.find(p.read("AGENTS.md"))
    # No block at all is rule 1's gap; this rule asks only that a block there carries the line.
    if found and block.working_rules(p.rules, p.profile())[1] not in found[1]:
        line = "the stop-for-review line" if p.is_work() else "the crew push line, run baseline gate then git push origin <branch>"
        causes.append((GAP, "the baseline block does not carry %s" % line,
                       [(APPLY, "rewrite the baseline block so it carries %s" % ("the stop-for-review line" if p.is_work() else "the crew push line"))]))
    # Apply rewrites the one file that becomes AGENTS.md (the block replaced, then each run text): a line it leaves
    # standing, such as a plain push, or any line of a CLAUDE.md that stays beside an AGENTS.md, is the owner's.
    source = "AGENTS.md" if p.read("AGENTS.md") is not None else "CLAUDE.md"
    replaced = set(block.replace(dict(files)[source], p.rules, p.profile()).splitlines())
    old = {APPLY: [], YOU: []}
    for name, text in files:
        lines = text.splitlines()
        for n in gate_start_lines(text):
            line = lines[n - 1]
            cleared = name == source and (line not in replaced or not gate_start_lines(block.crew_flow(line)))
            old[APPLY if cleared else YOU].append("%s:%d" % (name, n))
    for who, action in ((APPLY, "let apply rewrite each line: a run text to baseline gate, a stale baseline block whole"),
                        (YOU, "change each line to run baseline gate, then git push origin <branch>")):
        if old[who]:
            causes.append((GAP, "a line at %s starts a no-mistakes run or pushes to its remote" % ", ".join(old[who]), [(who, action)]))
    if "gate_command" in p.profile():
        causes.append((GAP, ".baseline/profile.json still holds gate_command, which nothing reads", [(PROFILE, "remove gate_command from .baseline/profile.json")]))
    if causes:
        return _verdict(causes, "")
    if not found:
        return PASS, "no line starts a no-mistakes run; rule 1 asks for the baseline block that carries the baseline gate line"
    if p.is_work():
        return PASS, "the rule file stops for the owner's review before any commit or push, and no line starts a no-mistakes run"
    return PASS, "the rule file runs baseline gate, then git push origin <branch>, and no line starts a no-mistakes run"


def env_ignored(p):
    for line in (p.read(".gitignore") or "").splitlines():
        if line.strip() in (".env", ".env*", "*.env", "/.env", ".env.*"):
            return True
    return False


def _no_secrets(p):
    causes = []
    if not env_ignored(p):
        causes.append((GAP, ".env is not ignored in .gitignore", [(APPLY, "add .env to .gitignore")]))
    findings = scan.scan(p)
    if not env_ignored(p):
        # Ignoring .env, which apply writes, clears a finding that is an untracked file named .env.
        findings = [f for f in findings if f[0].rsplit("/", 1)[-1] != ".env"
                    or git(p.root, "ls-files", "--error-unmatch", "--", f[0], check=False).returncode == 0]
    if findings:
        remove = ("run baseline scan to list them; remove and rotate each secret and keep it in Infisical; "
                  "a line that is not a secret takes baseline:allow-secret, which is the owner's call")
        causes.append((GAP, "%d suspected secrets" % len(findings), [(YOU, remove)]))
    return _verdict(causes, ".env ignored, scanner in the gate, nothing found")


def _size_limit(p):
    long, problems, notes = size.measure(p)
    # Apply writes the list once and afterwards only lowers or drops an entry, so only a stale entry or a missing list is its work.
    stale = [n for n in notes if n.endswith(("update the list", "remove it from the list"))]
    listless = not p.exists(size.LIST_FILE)
    write = (APPLY, "write %s, listing the files past the warning line" % size.LIST_FILE)
    causes = []
    if problems:
        causes.append((GAP, "; ".join(problems), [write if listless else (YOU, "split each file that is over the limit and not listed, or has grown")]))
    if len(stale) < len(notes):
        causes.append((WARNING, "; ".join(n for n in notes if n not in stale), [write if listless else (YOU, "split each file past the warning line")]))
    if stale:
        causes.append((WARNING, "; ".join(stale), [(APPLY, "update %s to the current line counts" % size.LIST_FILE)]))
    return _verdict(causes, "%d files over %d lines, none new or grown" % (len(long), p.rules["size_warn_line"]))


COMMIT_MSG_HOOK = ".githooks/commit-msg"


def commit_msg_problem(p):
    """Why the commit-msg shim would not run at a commit in this working copy, or None when it would."""
    hook = p.root / COMMIT_MSG_HOOK
    if not hook.is_file():
        return "%s missing" % COMMIT_MSG_HOOK
    if not os.access(hook, os.X_OK):
        return "%s is not executable" % COMMIT_MSG_HOOK
    if "baseline" not in hook.read_text(encoding="utf-8"):
        return "%s is not the baseline shim" % COMMIT_MSG_HOOK
    return None


def _work_issue_first(p):
    found = block.find(p.read("AGENTS.md"))
    if not (found and "Find the Jira issue first" in found[1]):
        return GAP, "the Jira issue and branch rule is not in the baseline block", [(APPLY, "rewrite the baseline block so it carries the Jira issue and branch rule")]
    try:
        named = work.prefixes(p)
    except UsageError as error:
        return GAP, str(error), [(PROFILE, "make branch_prefixes in .baseline/profile.json a list of text prefixes")]
    if named is None:
        seen = work.seen_prefixes(p)
        hint = "; the project's branches use %s" % ", ".join(seen) if seen else ""
        return GAP, "the profile names no branch_prefixes: add them to .baseline/profile.json%s" % hint, [(PROFILE, "add branch_prefixes: the prefixes the project's branches use")]
    problem = shim_problem(p) or commit_msg_problem(p)
    if problem:
        fix = _shim_fix(p) if shim_problem(p) else (APPLY, "write the .githooks/commit-msg shim, executable")
        return GAP, "rule in the block, but the hooks would not check the Jira key: %s" % problem, [fix]
    return PASS, "rule in the block; the hooks check branches with prefixes %s and each commit message for a Jira key" % ", ".join(named)


def _issue_first(p):
    if p.is_work():
        return _work_issue_first(p)
    found = block.find(p.read("AGENTS.md"))
    causes = []
    if not (found and "Find or create the issue first" in found[1]):
        causes.append((GAP, "the issue and branch rule is not in the baseline block", [(APPLY, "rewrite the baseline block so it carries the issue and branch rule")]))
    # Only the shared baseline hook checks branch names, so the rule holds only where that hook runs.
    problem = shim_problem(p)
    if problem:
        causes.append((GAP, "no hook checks branch names: %s" % problem, [_shim_fix(p)]))
    return _verdict(causes, "rule in the block; branch names checked by the push hook")


def _gh(path, *extra):
    """Run the GitHub reader; return (output, problem). Exit failures keep the reader's own words."""
    command = os.environ.get(GITHUB_COMMAND, "gh-axi api").split()
    try:
        out = subprocess.run(command + [path, *extra], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, "the reader could not run (%s)" % type(error).__name__
    text = (out.stdout or out.stderr).strip()
    return (text, None) if out.returncode == 0 else (text, text.splitlines()[0] if text else "the reader failed")


def _github(p, enabled):
    if p.is_work():
        return OFF, p.rules["work"]["off"]["github-settings"]
    if not enabled:
        return NOT_YET, "read only when asked: check --github"
    remote = git(p.root, "remote", "get-url", "origin", check=False).stdout.strip()
    slug = remote.removesuffix(".git").split("github.com")[-1].lstrip(":/")
    if "github.com" not in remote or slug.count("/") != 1:
        return NOT_YET, "origin is not a GitHub project"
    # gh-axi re-encodes JSON answers in its own line format, so one bare string is asked for and read as two words.
    text, problem = _gh("repos/" + slug, "--jq", '"\\(.delete_branch_on_merge) \\(.private)"')
    if problem:
        return NOT_YET, "GitHub could not be read: %s" % problem
    words = text.split()
    if len(words) != 2 or any(w not in ("true", "false") for w in words):
        return NOT_YET, "GitHub answered in a form baseline cannot read"
    delete_merged, private = (w == "true" for w in words)
    if not delete_merged:
        return GAP, "delete merged branches is off", [(YOU, "turn on delete merged branches in the GitHub project settings; only after your click")]
    if not private:
        text, problem = _gh("repos/%s/branches/main/protection" % slug, "--jq", ".url")
        if problem and "404" in problem:
            return _main_ruleset(slug)
        if problem:
            return NOT_YET, "GitHub could not be read: %s" % problem
        return PASS, "delete merged branches is on; the main branch is protected"
    return PASS, "delete merged branches is on"


# The two rules GitHub selects by default on a new branch ruleset, and what classic protection blocks once it is on.
# A ruleset holding only other rules, such as Copilot code review, leaves the branch open to both.
MAIN_GUARDS = (("deletion", "restrict deletions"), ("non_fast_forward", "block force pushes"))


def _main_ruleset(slug):
    """Judge a public project's main branch by the active ruleset rules on it, which classic protection's read never shows."""
    # One bare line per page under --paginate; the prefix keeps an empty rule list apart from an empty answer.
    text, problem = _gh("repos/%s/rules/branches/main" % slug, "--paginate", "--jq", '"rules: \\([.[].type] | join(" "))"')
    if problem:
        return NOT_YET, "GitHub could not be read: %s" % problem
    lines = text.splitlines()
    if not lines or not all(line.startswith("rules:") for line in lines):
        return NOT_YET, "GitHub answered in a form baseline cannot read"
    types = {word for line in lines for word in line[len("rules:"):].split()}
    if not types:
        return GAP, "public project: the main branch is not protected", [(YOU, "protect the main branch in the GitHub project settings; only after your click")]
    missing = [setting for rule, setting in MAIN_GUARDS if rule not in types]
    if missing:
        return GAP, "public project: the rules on the main branch do not %s" % " or ".join(missing), [(YOU, "in the GitHub project settings, make the main branch's rules %s; only after your click" % " and ".join(missing))]
    return PASS, "delete merged branches is on; a ruleset protects the main branch"


def _work_secrets(p):
    store = p.profile().get("secret_store")
    if isinstance(store, str) and store.strip():
        return PASS, "secrets live in %s, named in the profile" % store.strip()
    if "secret_store" in p.profile():
        return GAP, "secret_store in .baseline/profile.json must be the name of the team's secret store, as text", [(PROFILE, "make secret_store the name of the team's secret store, as text")]
    if p.profile().get("uses_secrets") or p.exists(".env.example"):
        return GAP, "the project uses secrets but the profile names no secret_store: add the team's store to .baseline/profile.json", [(PROFILE, "add secret_store: the name of the team's secret store")]
    return NOT_YET, "no secrets yet"


def _infisical(p):
    if p.is_work():
        return _work_secrets(p)
    if p.exists(".infisical.yaml") or p.exists(".infisical.json"):
        return PASS, "Infisical project named"
    if p.profile().get("uses_secrets") or p.exists(".env.example"):
        return GAP, "the project uses secrets but names no Infisical project", [(YOU, "name the project's Infisical project: run infisical init, which writes .infisical.json")]
    return NOT_YET, "no secrets yet"


def extra_tests(p):
    """The profile's extra_tests: commands the gate always runs beside the picker or test command, for tests those
    do not reach, such as guard scripts. Anything but a list of non-empty text is read as none."""
    value = p.profile().get("extra_tests")
    return [c for c in value if isinstance(c, str) and c.strip()] if isinstance(value, list) else []


def _tests_lint(p):
    if not p.code_files():
        return NOT_YET, "no code yet"
    steps = p.profile().get("lint_steps")
    extra = p.profile().get("extra_tests")
    causes = []
    if extra is not None and (not isinstance(extra, list) or len(extra_tests(p)) != len(extra)):
        causes.append((GAP, "extra_tests in .baseline/profile.json is not a list of commands, each non-empty text", [(PROFILE, "make extra_tests a list of commands, each non-empty text")]))
    # The pull request's checks run the whole suite there, so the gate needs lint only.
    ci = proof_owner(p).owner == "ci"
    if not (ci or has_tests(p)):
        causes.append((GAP, "the profile names no test command", [(PROFILE, "add test_command: the command that runs the project's tests, read from its files")]))
    if not (isinstance(steps, dict) and steps):
        causes.append((GAP, "the profile names no lint command", [(PROFILE, "add lint_steps: a step that runs each linter the project's files name")]))
    return _verdict(causes, "the gate runs lint, and the project's ci runs the tests on pull requests" if ci else "the gate runs test and lint")


def _changed_line_coverage(p):
    proof = proof_owner(p)
    if not p.code_files():
        return NOT_YET, "no code yet"
    if proof.owner != "ci" and not has_tests(p):
        return NOT_YET, "no tests yet"
    file = p.profile().get("coverage_file")
    if not file:
        return GAP, "the profile names no coverage file", [(PROFILE, "add coverage_file: the file the coverage tool writes, or none: <reason>")]
    if not isinstance(file, str):
        return GAP, "coverage_file in .baseline/profile.json is not text", [(PROFILE, "make coverage_file text: a file path in the project, or none: <reason>")]
    if file.startswith("none"):
        return PASS, "changed-line coverage: %s" % file
    if PurePosixPath(file).is_absolute() or ".." in PurePosixPath(file).parts:
        return GAP, "coverage_file in .baseline/profile.json must be a file path inside the project", [(PROFILE, "make coverage_file a file path inside the project")]
    causes = []
    if not p.ignores(file):
        causes.append((GAP, "git does not ignore %s, so the gate refuses the next run" % file,
                       [(YOU, "add %s, and the coverage tool's data files, to .gitignore" % file)]))
    if proof.owner == "ci":
        if not proof.coverage_step:
            causes.append((GAP, "the claimed workflow %s does not run %s after the test entry" % (proof.workflow, COVERAGE_ENTRY),
                           [(YOU, "add a step to %s that runs %s after the test entry" % (proof.workflow, COVERAGE_ENTRY))]))
        return _verdict(causes, "%s runs %s after the test entry and reads %s" % (proof.workflow, COVERAGE_ENTRY, file))
    picker = p.profile().get("test_picker")
    if isinstance(picker, str) and picker.startswith("baseline tests"):
        command = p.profile().get("coverage_command")
        if not isinstance(command, str) or not command.strip():
            causes.append((GAP, "the gate runs only the test picker, so coverage needs a full-suite run",
                           [(PROFILE, "add coverage_command: the full-suite run that writes %s, or none: <reason>" % file)]))
        elif command.startswith("none"):
            return _verdict(causes, "changed-line coverage: coverage_command is %s" % command)
        else:
            return _verdict(causes, "the gate runs coverage_command, a full-suite run, and reads %s" % file)
        return _verdict(causes, "")
    return _verdict(causes, "the gate's test run writes %s and the gate reads it" % file)


def _lint_steps(p):
    if not p.code_files():
        return NOT_YET, "no code yet"
    try:
        missing = lint.missing_linters(p)
        named, _ = lint.read_list(p)
        unlisted = [c for c in lint.checks_run(p) if c not in named]
    except UsageError as error:
        return GAP, str(error), [(PROFILE, "correct .baseline/profile.json as the detail says")]
    causes = []
    if missing:
        causes.append((GAP, "no lint step runs a linter for %s" % ", ".join("%s (%s)" % (name, " or ".join(lint.LINTERS[name][1])) for name in missing),
                       [(PROFILE, "add a lint step to lint_steps that runs %s" % " or ".join(lint.LINTERS[name][1])) for name in missing]))
    if unlisted:
        causes.append((GAP, "%s not on %s yet" % (", ".join(unlisted), lint.LIST_FILE), [(APPLY, "list today's lint findings in %s" % lint.LIST_FILE)]))
    return _verdict(causes, "the gate runs baseline lint: %d steps and %d searches, today's findings listed" % (len(lint.lint_steps(p)), len(lint.SEARCHES)))


def npm_folders(p):
    return sorted({str(Path(f).parent) for f in p.files() if Path(f).name == "package.json"
                   and not SKIPPED_PARTS.intersection(Path(f).parts)})


def _install_scripts(p):
    folders = npm_folders(p)
    if not folders:
        return NOT_YET, "no npm packages"
    unguarded = []
    for folder in folders:
        base = "" if folder == "." else folder + "/"
        npmrc = (p.read(base + ".npmrc") or "") + (p.read(".npmrc") or "")
        allowlist = "onlyBuiltDependencies" in (p.read(base + "package.json") or "") + (p.read(base + "pnpm-workspace.yaml") or "")
        bun = p.exists(base + "bun.lock") or p.exists(base + "bun.lockb")
        if not (re.search(r"(?m)^\s*ignore-scripts\s*=\s*true", npmrc) or allowlist or bun):
            unguarded.append(base + "package.json")
    if unguarded:
        return GAP, "%s lets every package run install scripts" % ", ".join(unguarded), [
            (YOU, "set ignore-scripts=true in .npmrc, or list the allowed packages in pnpm's onlyBuiltDependencies")]
    return PASS, "install scripts run only for listed packages"


def _profile_name(p, key, label, needs_tests):
    """A rule met by naming one command in the profile; the program cannot run it, only read that it is named."""
    if needs_tests and not has_tests(p):
        return NOT_YET, "no tests yet"
    if not needs_tests and not p.code_files():
        return NOT_YET, "no code yet"
    value = p.profile().get(key)
    if not value:
        return GAP, "the profile names no %s" % label, [(PROFILE, "add %s: the %s's command, read from the project's files, or none: <reason>" % (key, label))]
    if not isinstance(value, str):
        return GAP, "%s in .baseline/profile.json is not text" % key, [(PROFILE, "make %s text: a command, or none: <reason>" % key)]
    return PASS, "%s: %s" % (label, value)


def has_tests(p):
    return bool(p.profile().get("test_command") or extra_tests(p))


def _proof_owner(p):
    proof = proof_owner(p)
    if proof.owner == "ci":
        return PASS, "proof owner: ci, %s" % proof.reason
    if proof.claimed:
        return GAP, "the profile claims ci proof, but %s" % proof.reason, [
            (YOU, "change the claimed workflow so the claim holds, or set proof_owner to local in .baseline/profile.json; until then the push hook asks for a gate record")]
    return PASS, "proof owner: local, the push hook asks for a gate record for the pushed tree"


def _quick_check(p):
    if not p.code_files():
        return NOT_YET, "no code yet"
    if QUICK_CHECK not in (p.read("AGENTS.md") or ""):
        return GAP, "AGENTS.md does not name the quick check: %s" % QUICK_CHECK, [(APPLY, "rewrite the baseline block, which names %s" % QUICK_CHECK)]
    return PASS, "quick check: %s, named in AGENTS.md" % QUICK_CHECK


def _test_picker(p):
    status, detail, *fixes = _profile_name(p, "test_picker", "test picker", True)
    if status == PASS and p.profile()["test_picker"].startswith("baseline tests"):
        found = picker.problems(p.profile())
        if found:
            return GAP, "the profile's picker block cannot run", [(PROFILE, f) for f in found]
    return (status, detail, *fixes)


def _nightly_suite(p):
    status, detail, *fixes = _profile_name(p, "nightly_suite", "nightly suite", True)
    if status != PASS or not p.profile()["nightly_suite"].startswith("none"):
        return (status, detail, *fixes)
    picker = p.profile().get("test_picker")
    proof = proof_owner(p)
    skips = isinstance(picker, str) and not picker.startswith("none")
    name = [(PROFILE, "name the full suite in nightly_suite")]
    if proof.owner == "ci":
        if proof.main:
            return PASS, "nightly suite: the main branch run of %s" % proof.workflow
        if skips:
            return GAP, "the test picker skips tests on each push, and %s does not run on pushes to main" % proof.workflow, name
    if skips:
        return GAP, "the test picker skips tests on each push, so the nightly suite must run the full suite", name
    return status, detail


def _is_none(value):
    return isinstance(value, str) and value.startswith("none")


def _test_split(p):
    if not has_tests(p):
        return NOT_YET, "no tests yet"
    profile = p.profile()
    causes = []
    for key, label in (("unit_tests", "unit test command"), ("nightly_label", "nightly label")):
        if not profile.get(key):
            causes.append((GAP, "the profile names no %s" % label, [(PROFILE, "add %s: the %s, or none: <reason>" % (key, label))]))
        elif not isinstance(profile[key], str):
            causes.append((GAP, "%s in .baseline/profile.json is not text" % key, [(PROFILE, "make %s text" % key)]))
    unit, label = profile.get("unit_tests"), profile.get("nightly_label")
    limit, most = profile.get("unit_time_limit"), p.rules["unit_time_limit_max"]
    if isinstance(unit, str) and unit and not _is_none(unit):
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit <= 0:
            causes.append((GAP, "the profile names no unit time limit", [(PROFILE, "add unit_time_limit: the seconds the unit command allows a test")]))
        elif limit > most:
            causes.append((GAP, "the unit time limit is %g seconds, over the %d-second most" % (limit, most), [(YOU, "fake the slow part of each slow unit test, or label it integration")]))
    if isinstance(label, str) and label and not _is_none(label) and _is_none(profile.get("nightly_suite")):
        causes.append((GAP, "labeled tests run nightly, so the nightly suite must run them", [(PROFILE, "name the suite that runs the labeled tests in nightly_suite")]))
    if causes:
        return _verdict(causes, "")
    if _is_none(unit):
        return PASS, "unit tests: %s; nightly label: %s" % (unit, label)
    return PASS, "unit tests: %s, %g s a test; nightly label: %s" % (unit, limit, label)


def _vision(p):
    if p.is_work():
        return OFF, p.rules["work"]["off"]["vision"]
    if p.exists("VISION.md"):
        return PASS, "VISION.md present"
    return NOT_YET, "no VISION.md; vision works after about 30 merges"


def _backpass(p):
    if p.is_work():
        return OFF, p.rules["work"]["off"]["backpass"]
    if p.exists(".backpassrc.json"):
        return PASS, "backpass settings present"
    return NOT_YET, "no backpass settings; add them after 2 agent sessions"


CHECKS = {
    "one-rule-file": _rule_file, "rule-file-small": _rule_file_small,
    "push-hook": _push_hook, "agent-no-push": _agent_no_push, "no-secrets": _no_secrets,
    "size-limit": _size_limit, "issue-first": _issue_first, "infisical": _infisical,
    "tests-lint": _tests_lint, "quick-check": _quick_check, "test-picker": _test_picker,
    "nightly-suite": _nightly_suite, "vision": _vision, "backpass": _backpass,
    "lint-steps": _lint_steps, "install-scripts": _install_scripts, "test-split": _test_split,
    "crew-push": _crew_push, "proof-owner": _proof_owner, "line-coverage": _changed_line_coverage,
}


def run(project, github=False):
    """Return one (number, id, status, detail, fixes) per rule in the rule list; fixes is a list of (who, action)."""
    results = []
    for number, rule in enumerate(project.rules["rules"], 1):
        rule_id = rule["id"]
        found = _github(project, github) if rule_id == "github-settings" else CHECKS[rule_id](project)
        status, detail, *fixes = found
        results.append((number, rule_id, status, detail, fixes[0] if fixes else []))
    return results
