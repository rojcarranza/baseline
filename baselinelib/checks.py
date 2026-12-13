"""The checks, one per rule in rules/rules.json. Each returns (status, detail)."""
import json
import os
import re
import subprocess
from pathlib import Path

from . import block, lint, picker, scan, size
from .project import CREW_SKIPS, HOME, SKIPPED_PARTS, UsageError, git

PASS, GAP, WARNING, NOT_YET = "pass", "gap", "warning", "not yet"
GITHUB_COMMAND = "BASELINE_GITHUB_COMMAND"


def _rule_file(p):
    agents = p.read("AGENTS.md")
    claude = p.read("CLAUDE.md")
    if agents is None:
        if claude and claude.strip() != "@AGENTS.md":
            return GAP, "AGENTS.md missing; CLAUDE.md holds the rules and must move into it"
        return GAP, "AGENTS.md missing"
    if claude is None or claude.strip() != "@AGENTS.md":
        return GAP, "CLAUDE.md must hold one line: @AGENTS.md"
    found = block.find(agents)
    if not found:
        return GAP, "baseline block missing in AGENTS.md"
    version = p.rules["version"]
    if found[0] < version:
        return WARNING, "baseline block is v%d, current is v%d" % (found[0], version)
    if found[1] != block.render(p.rules, p.gate_command()):
        return WARNING, "baseline block differs from the current rules"
    if block.has_placeholders(agents):
        return WARNING, "starter placeholders remain in AGENTS.md"
    return PASS, "AGENTS.md, one-line CLAUDE.md and current block v%d" % version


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
    gone = missing_paths(p, agents)
    if words > p.rules["rule_file_max_words"]:
        return GAP, "AGENTS.md has %d words, over the %d-word ceiling; prune it" % (words, p.rules["rule_file_max_words"])
    if gone:
        return GAP, "AGENTS.md names paths that do not exist: %s" % ", ".join(gone)
    if words > p.rules["rule_file_warn_words"]:
        return WARNING, "AGENTS.md has %d words, over the %d-word warning; prune it" % (words, p.rules["rule_file_warn_words"])
    return PASS, "AGENTS.md has %d words and every path it names exists" % words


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


def workflow_events(text):
    """The events under a workflow's top-level on: key; None when unread."""
    walked = _walk_on(text)
    return None if walked is None else [event for event, _, _ in walked]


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
# so a workflow in the pushed commit is not what runs there; only rule 3's no_ci check counts it.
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


def runs_on_pull_requests(text, with_target=False):
    """True when a pull request to the default branch gets this workflow's checks: it runs on a pull request or a
    merge group that takes the default branch, or on a push that every other branch gets; with_target also counts
    pull_request_target. False when it does not; None when its events or filters are unread."""
    triggers = workflow_triggers(text)
    if triggers is None:
        return None
    unread = False
    for event, filters in triggers.items():
        if "?" in filters:
            unread = unread or event in PR_EVENTS | {"push", "pull_request_target"}
        elif event in PR_EVENTS | ({"pull_request_target"} if with_target else set()):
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


def ci_workflows(p):
    """Workflow files that give a pull request checks; a file whose events baseline cannot read counts."""
    found = []
    for f in p.files():
        is_workflow = f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml"))
        if is_workflow and runs_on_pull_requests(p.read(f) or "", with_target=True) is not False:
            found.append(f)
    return found


WORKFLOW_RE = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")


class Proof:
    """Who owns a project's proof: owner is local or ci; claimed says the profile names ci; main says the
    claimed workflow also runs on a push to the default branch."""

    def __init__(self, owner, reason, claimed=False, workflow=None, main=False):
        self.owner, self.reason, self.claimed, self.workflow, self.main = owner, reason, claimed, workflow, main


def test_entries(p):
    """The commands that run the project's tests: the profile's test_command and the gate's test entries."""
    entries = [p.profile().get("test_command"), p.gate_commands().get("test")]
    entries += [g.get("command") for g in p.gates() if g.get("after") == "test"]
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
                 main=runs_on_default_branch(text) is True)


def _gate_settings(p):
    text = p.read(".no-mistakes.yaml")
    if text is None:
        return GAP, ".no-mistakes.yaml missing"
    if any(line.strip() == "allow_repo_commands: true" for line in text.splitlines()):
        return GAP, "allow_repo_commands must not be true"
    if not p.has_top_key(text, "commands"):
        return GAP, "commands section missing"
    if p.has_pr_agent_gate():
        return GAP, "remove the PR-Agent review gate entry from gates: the gate runs no AI review"
    declared = any(line.strip() == "no_ci: true" for line in text.splitlines())
    ci = ci_workflows(p)
    if declared and ci:
        return GAP, "no_ci is true but the project has CI workflows: %s" % ", ".join(ci)
    if not declared and not ci:
        return GAP, "no CI workflows and no_ci: true is not declared"
    return PASS, ".no-mistakes.yaml has commands and no PR-Agent gate entry, no_ci matches"


def shim_problem(p):
    """Why the shared baseline hook would not run on a push from this working copy, or None when it would."""
    hook = p.root / ".githooks" / "pre-push"
    if not hook.is_file():
        return ".githooks/pre-push missing"
    if not os.access(hook, os.X_OK):
        return ".githooks/pre-push is not executable"
    if "baseline" not in hook.read_text():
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
        return "the gate's hooks folder has no pre-push, so its run worktrees push unguarded; run baseline apply"
    if hook.read_text() != (HOME / "templates" / "pre-push.shim").read_text():
        return "the gate's hooks folder holds a pre-push that is not the baseline shim"
    if not os.access(hook, os.X_OK):
        return "the gate's pre-push is not executable"
    return None


UNKNOWN_GATE = ("no-mistakes does not know this working copy, so the push hook cannot read its gate runs and refuses "
                "every push to origin: run no-mistakes init, then baseline apply .")


def gate_reader_problem(p):
    """Why the push hook could not read this working copy's gate runs, so it refuses every push to origin; None when it can."""
    # The hook asks `no-mistakes axi status --branch <pushed branch>`; whether no-mistakes knows the working copy
    # does not depend on the branch, and on a detached head --branch has no exact name to take.
    branch = git(p.root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    try:
        out = subprocess.run(["no-mistakes", "axi", "status"] + (["--branch", branch] if branch else []), cwd=p.root,
                             capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        said = "could not run (%s)" % type(error).__name__
    else:
        if out.returncode == 0:
            return None
        said = (out.stdout.strip() or out.stderr.strip() or "exit %d" % out.returncode).splitlines()[0]
        # no-mistakes knows a clone only after init ran in it, and init points the remote at the clone's own gate,
        # whose hooks folder apply then guards.
        if "not initialized" in said:
            return UNKNOWN_GATE
    return "the push hook cannot read the gate's runs here, so it refuses every push to origin; no-mistakes axi status %s" % said


def _push_hook(p):
    # Before the hook folders: apply in a clone no-mistakes does not know puts the shim in another clone's gate.
    problem = gate_reader_problem(p) or shim_problem(p) or gate_problem(p)
    if problem:
        return GAP, problem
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
    text = p.read(".claude/settings.json")
    if text is None:
        return GAP, ".claude/settings.json missing"
    try:
        deny = json.loads(text).get("permissions", {}).get("deny", [])
    except (ValueError, AttributeError):
        return GAP, ".claude/settings.json is not valid JSON"
    if OLD_PUSH_DENY in deny:
        return GAP, "deny rule %s blocks every push; run apply to narrow it" % OLD_PUSH_DENY
    if PUSH_DENY not in deny:
        return GAP, "no deny rule for git push --no-verify"
    return PASS, "agent deny rule for git push --no-verify"


# A skip list sits after --skip on a gate run line, wherever it falls in the same code span: --intent-file <file> --skip ...
# is as common as --skip first. Another tool's --skip (git rebase --skip) is not a crew list and stays unread.
SKIP_RE = re.compile(r"(no-mistakes axi run\b[^`\n]*?--skip[ =]|no-mistakes\.skip=)([a-z,]+)")
# Where a line starts the gate: a gate run, or the baseline block's own rule line, whatever command follows it.
GATE_START_RE = re.compile(r"no-mistakes axi run\b|push once through the gate:")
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


def crew_push_lines(text):
    """The lines of text that start a gate run without the full crew skip list: (number, missing skips), where
    missing is None for a gate start with no skip list at all."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        lists = SKIP_RE.findall(line)
        if lists:
            missing = [s for s in CREW_SKIPS if any(s not in found_list.split(",") for _, found_list in lists)]
            if missing:
                found.append((number, missing))
        # A line that names a skip list follows the crew flow, even when it also warns against a plain push.
        elif _pushes_to_gate(line) or GATE_START_RE.search(line):
            found.append((number, None))
    return found


def _crew_push(p):
    files = [(name, p.read(name)) for name in ("AGENTS.md", "CLAUDE.md")]
    files = [(name, text) for name, text in files if text is not None]
    if not files:
        return NOT_YET, "no rule file yet"
    plain, short, missing = [], [], set()
    command = p.profile().get("gate_command")
    # A gate_command is a gate start whatever its words, so it needs a full list; the default carries one.
    profile_gap = command is not None and not (SKIP_RE.search(command) and not crew_push_lines(command))
    for name, text in files:
        for number, lacks in crew_push_lines(text):
            if lacks is None:
                plain.append("%s:%d" % (name, number))
            else:
                short.append("%s:%d" % (name, number))
                missing.update(lacks)
    problems = []
    if plain:
        problems.append("a gate start with no skip list at %s (a plain git push no-mistakes, a bare gate run or a bare rule line) "
                        "runs the gate's agent steps, and its test step can stop for an approval: run the gate with the crew "
                        "skip list %s, then push to origin" % (", ".join(plain), ",".join(CREW_SKIPS)))
    if short:
        problems.append("the crew skip list at %s leaves out %s: run baseline apply . to widen it" % (
            ", ".join(short), ",".join(s for s in CREW_SKIPS if s in missing)))
    if profile_gap:
        problems.append(".baseline/profile.json gate_command starts the gate without the full crew skip list: "
                        "remove it to use the default")
    if problems:
        return GAP, "; ".join(problems)
    return PASS, "no rule file line pushes through the gate without the full crew skip list"


def env_ignored(p):
    for line in (p.read(".gitignore") or "").splitlines():
        if line.strip() in (".env", ".env*", "*.env", "/.env", ".env.*"):
            return True
    return False


def _no_secrets(p):
    if not env_ignored(p):
        return GAP, ".env is not ignored in .gitignore"
    if not re.search(r"baseline (scan|lint)", p.gate_text()):
        return GAP, "the gate does not run baseline scan"
    findings = scan.scan(p)
    if findings:
        return GAP, "%d suspected secrets; run baseline scan" % len(findings)
    return PASS, ".env ignored, scanner in the gate, nothing found"


def _size_limit(p):
    if not re.search(r"baseline (size|lint)", p.gate_text()):
        return GAP, "the gate does not run baseline size"
    long, problems, notes = size.measure(p)
    if problems:
        return GAP, "; ".join(problems)
    if notes:
        return WARNING, "; ".join(notes)
    return PASS, "%d files over %d lines, none new or grown" % (len(long), p.rules["size_warn_line"])


def _issue_first(p):
    found = block.find(p.read("AGENTS.md"))
    if not (found and "Find or create the issue first" in found[1]):
        return GAP, "the issue and branch rule is not in the baseline block"
    # Only the shared baseline hook checks branch names, so the rule holds only where that hook runs.
    problem = shim_problem(p)
    if problem:
        return GAP, "rule in the block, but no hook checks branch names: %s" % problem
    return PASS, "rule in the block; branch names checked by the push hook"


def _gh(path, *extra):
    """Run the GitHub reader; return (output, problem). Exit failures keep the reader's own words."""
    command = os.environ.get(GITHUB_COMMAND, "gh-axi api").split()
    try:
        out = subprocess.run(command + [path, *extra], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, "the reader could not run (%s)" % type(error).__name__
    text = (out.stdout or out.stderr).strip()
    return (text, None) if out.returncode == 0 else (text, text.splitlines()[0] if text else "the reader failed")


def _github(p, enabled):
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
        return GAP, "delete merged branches is off; turn it on only after your click"
    if not private:
        text, problem = _gh("repos/%s/branches/main/protection" % slug, "--jq", ".url")
        if problem and "404" in problem:
            return GAP, "public project: the main branch is not protected"
        if problem:
            return NOT_YET, "GitHub could not be read: %s" % problem
        return PASS, "delete merged branches is on; the main branch is protected"
    return PASS, "delete merged branches is on"


def _infisical(p):
    if p.exists(".infisical.yaml") or p.exists(".infisical.json"):
        return PASS, "Infisical project named"
    if p.profile().get("uses_secrets") or p.exists(".env.example"):
        return GAP, "the project uses secrets but names no Infisical project"
    return NOT_YET, "no secrets yet"


def _tests_lint(p):
    if not p.code_files():
        return NOT_YET, "no code yet"
    commands = p.gate_commands()
    # The baseline's own steps share the lint command; only the project's own lint counts, in the gate or the profile.
    own_lint = own_lint_segments(commands.get("lint", ""))
    if "baseline lint" in commands.get("lint", "") and isinstance(p.profile().get("lint_steps"), dict):
        own_lint = own_lint or list(p.profile()["lint_steps"])
    # Crew pushes skip the gate's test step, and commands.test with it, so only a gates entry after the test step
    # runs the tests on every push.
    suite = any(g.get("after") == "test" for g in p.gates())
    # The pull request's checks run the whole suite there, so the gate needs lint only.
    ci = proof_owner(p).owner == "ci"
    suite = suite or ci
    missing = [k for k, ok in (("test", suite or commands.get("test")), ("lint", own_lint)) if not ok]
    if missing:
        return GAP, "the gate has no %s command" % " or ".join(missing)
    if not suite:
        return GAP, "commands.test runs only in the gate's test step, which crew pushes skip: run baseline apply to move it into a gates entry"
    return PASS, "the gate runs lint, and the project's ci runs the tests on pull requests" if ci else "the gate runs test and lint"


def own_lint_segments(value):
    return [seg.strip() for seg in value.split("&&") if seg.strip() and not re.search(r"baseline (size|scan|lint)", seg)]


def _lint_steps(p):
    if not p.code_files():
        return NOT_YET, "no code yet"
    gate = p.gate_commands().get("lint", "")
    if "baseline lint" not in gate:
        return GAP, "the gate's lint does not run baseline lint ."
    chained = own_lint_segments(gate)
    if chained:
        return GAP, "the gate's lint chains %s, so its first failure hides the rest: name each as a lint step in .baseline/profile.json" % ", ".join(chained)
    try:
        missing = lint.missing_linters(p)
    except UsageError as error:
        return GAP, str(error)
    if missing:
        return GAP, "no lint step runs a linter for %s" % ", ".join(
            "%s (%s)" % (name, " or ".join(lint.LINTERS[name][1])) for name in missing)
    named, _ = lint.read_list(p)
    unlisted = [c for c in lint.checks_run(p) if c not in named]
    if unlisted:
        return GAP, "%s not on %s yet: run baseline apply . to list today's findings" % (", ".join(unlisted), lint.LIST_FILE)
    return PASS, "the gate runs baseline lint: %d steps and %d searches, today's findings listed" % (
        len(lint.lint_steps(p)), len(lint.SEARCHES))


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
        return GAP, "%s lets every package run install scripts: set ignore-scripts=true in .npmrc, or list the allowed packages in pnpm's onlyBuiltDependencies" % ", ".join(unguarded)
    return PASS, "install scripts run only for listed packages"


def _profile_name(p, key, label, needs_tests):
    """A rule met by naming one command in the profile; the program cannot run it, only read that it is named."""
    if needs_tests and not has_tests(p):
        return NOT_YET, "no tests yet"
    if not needs_tests and not p.code_files():
        return NOT_YET, "no code yet"
    value = p.profile().get(key)
    if not value:
        return GAP, "the profile names no %s: add %s to .baseline/profile.json" % (label, key)
    if not isinstance(value, str):
        return GAP, "%s in .baseline/profile.json must be text" % key
    return PASS, "%s: %s" % (label, value)


def has_tests(p):
    return bool(p.profile().get("test_command") or p.gate_commands().get("test")
                or any(g.get("after") == "test" for g in p.gates()))


def _proof_owner(p):
    proof = proof_owner(p)
    if proof.owner == "ci":
        return PASS, "proof owner: ci, %s" % proof.reason
    if proof.claimed:
        return GAP, "the profile claims ci proof, but %s: the push hook asks for a gate run until the claim holds" % proof.reason
    return PASS, "proof owner: local, the push hook asks for a gate run on the pushed tree"


def _quick_check(p):
    status, detail = _profile_name(p, "quick_check", "quick check", False)
    if status == PASS and proof_owner(p).owner == "ci" and p.profile()["quick_check"] in test_entries(p):
        return GAP, "the project's ci runs the tests on every pull request, so the quick check is lint and picked tests, not the whole suite: %s" % p.profile()["quick_check"]
    if status == PASS and p.profile()["quick_check"].startswith("none"):
        return GAP, "the quick check has no none: name the command"
    if status == PASS and p.profile()["quick_check"] not in (p.read("AGENTS.md") or ""):
        return GAP, "AGENTS.md does not name the quick check: %s" % p.profile()["quick_check"]
    return status, detail


def _test_picker(p):
    status, detail = _profile_name(p, "test_picker", "test picker", True)
    if status == PASS and p.profile()["test_picker"].startswith("baseline tests"):
        found = picker.problems(p.profile())
        if found:
            return GAP, found[0]
        if not any(g.get("after") == "test" and g.get("command", "").startswith("baseline tests") for g in p.gates()):
            return GAP, "no gates entry after the test step runs baseline tests, so crew pushes never run it: run baseline apply"
    return status, detail


def _nightly_suite(p):
    status, detail = _profile_name(p, "nightly_suite", "nightly suite", True)
    picker = p.profile().get("test_picker")
    proof = proof_owner(p)
    if status == PASS and p.profile()["nightly_suite"].startswith("none") and proof.owner == "ci":
        if proof.main:
            return PASS, "nightly suite: the main branch run of %s" % proof.workflow
        if isinstance(picker, str) and not picker.startswith("none"):
            return GAP, "the test picker skips tests on each push, and %s does not run on pushes to main: it must, or the nightly suite must name the full suite" % proof.workflow
    if status == PASS and p.profile()["nightly_suite"].startswith("none") and isinstance(picker, str) and not picker.startswith("none"):
        return GAP, "the test picker skips tests on each push, so the nightly suite must run the full suite: name it"
    return status, detail


def _is_none(value):
    return isinstance(value, str) and value.startswith("none")


def _test_split(p):
    if not has_tests(p):
        return NOT_YET, "no tests yet"
    profile = p.profile()
    for key, label in (("unit_tests", "unit test command"), ("nightly_label", "nightly label")):
        if not profile.get(key):
            return GAP, "the profile names no %s: add %s to .baseline/profile.json" % (label, key)
        if not isinstance(profile[key], str):
            return GAP, "%s in .baseline/profile.json must be text" % key
    unit, label = profile["unit_tests"], profile["nightly_label"]
    limit, most = profile.get("unit_time_limit"), p.rules["unit_time_limit_max"]
    if not _is_none(unit):
        if isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit <= 0:
            return GAP, "the profile names no unit time limit: add unit_time_limit, the seconds the unit command allows a test"
        if limit > most:
            return GAP, "the unit time limit is %g seconds, over the %d-second most; fake the slow part or label the test integration" % (limit, most)
    if not _is_none(label) and _is_none(profile.get("nightly_suite")):
        return GAP, "labeled tests run nightly, so the nightly suite must run them: name it"
    if _is_none(unit):
        return PASS, "unit tests: %s; nightly label: %s" % (unit, label)
    return PASS, "unit tests: %s, %g s a test; nightly label: %s" % (unit, limit, label)


def _vision(p):
    if p.exists("VISION.md"):
        return PASS, "VISION.md present"
    return NOT_YET, "no VISION.md; vision works after about 30 merges"


def _backpass(p):
    if p.exists(".backpassrc.json"):
        return PASS, "backpass settings present"
    return NOT_YET, "no backpass settings; add them after 2 agent sessions"


def _auto_fix_off(p):
    if p.read(".no-mistakes.yaml") is None:
        return GAP, ".no-mistakes.yaml missing"
    found = p.auto_fix()
    if found is None:
        return GAP, "auto_fix is written inline; write it as a block with one key per line"
    wrong = [step for step in p.AUTO_FIX_STEPS if found.get(step) != "0"]
    if wrong:
        return GAP, "auto_fix must be 0 for %s: the gate never commits fixes" % ", ".join(wrong)
    return PASS, "auto_fix is 0 for every step: a failing check returns to the pusher"


CHECKS = {
    "one-rule-file": _rule_file, "rule-file-small": _rule_file_small, "gate-settings": _gate_settings,
    "push-hook": _push_hook, "agent-no-push": _agent_no_push, "no-secrets": _no_secrets,
    "size-limit": _size_limit, "issue-first": _issue_first, "infisical": _infisical,
    "tests-lint": _tests_lint, "quick-check": _quick_check, "test-picker": _test_picker,
    "nightly-suite": _nightly_suite, "vision": _vision, "backpass": _backpass,
    "lint-steps": _lint_steps, "install-scripts": _install_scripts, "test-split": _test_split,
    "auto-fix-off": _auto_fix_off, "crew-push": _crew_push, "proof-owner": _proof_owner,
}


def run(project, github=False):
    """Return one (number, id, status, detail) per rule in the rule list."""
    results = []
    for number, rule in enumerate(project.rules["rules"], 1):
        rule_id = rule["id"]
        if rule_id == "github-settings":
            status, detail = _github(project, github)
        else:
            status, detail = CHECKS[rule_id](project)
        results.append((number, rule_id, status, detail))
    return results
