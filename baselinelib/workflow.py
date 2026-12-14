"""Reads a GitHub workflow file: which events run it, and whether a push to the default branch or a pull request does.

It reads the text with no YAML library; an event it cannot read answers None, so a claim built on it fails closed.
"""
import re

ON_KEY_RE = re.compile(r"""^(?:on|"on"|'on')\s*:(.*)$""")


def uncomment(line):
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
    inline = uncomment(ON_KEY_RE.match(lines[start]).group(1)).strip()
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
        body = uncomment(line)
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
        rest = uncomment(rest).strip()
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
