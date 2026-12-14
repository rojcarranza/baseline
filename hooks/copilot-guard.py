#!/usr/bin/env python3
"""Copilot agent preToolUse hook: refuse a push that skips the pre-push hook.

Copilot Chat's agent mode runs this before each tool call and sends the call as JSON on stdin.
In a work project, whose profile says "work": true, the agent may not commit or push at all, nor run merge, pull, rebase, revert,
cherry-pick or am, which record commits too: the owner does each by hand.
A terminal command that pushes with --no-verify, forces a push, changes core.hooksPath, commits with --no-verify or defines
a git alias that could hide such a push is refused with exit code 2 and a deny decision on stdout; any other command is allowed.
Python 3.9 or newer, standard library only.
"""
import json
import os
import re
import sys
from pathlib import Path

GIT = re.compile(r"(?<![\w.-])git(?:\.exe)?(?![\w.-])")
SEPARATORS = re.compile(r"[;&|\n)`]")
# A git alias defined in the command, with the text that follows its name.
ALIAS = re.compile(r"(?<![\w.-])alias\.[\w.-]+[\"']?(?:\s*=\s*|\s+)([^;&|\n)`]*)", re.IGNORECASE)
# A git alias whose value comes from an environment variable.
ENV_ALIAS = re.compile(r"(?:GIT_CONFIG_KEY_\w*|--config-env)\W*alias\.", re.IGNORECASE)
# Options git takes before the subcommand, with the number of words they consume.
GLOBAL_WITH_VALUE = {"-c", "-C", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}


WORK = False
# Subcommands other than commit and push that record commits: pull merges or rebases what it fetches.
COMMITTING = ("merge", "pull", "rebase", "revert", "cherry-pick", "am")


def is_work(folder):
    """True when the folder, or the nearest folder above it with a baseline profile, marks a work project."""
    try:
        for parent in [Path(folder).resolve(), *Path(folder).resolve().parents]:
            profile = parent / ".baseline" / "profile.json"
            if profile.is_file():
                return json.loads(profile.read_text(encoding="utf-8", errors="replace")).get("work") is True
    except (OSError, ValueError, AttributeError):
        pass
    return False


# Only what an agent runs in the terminal is checked: a file edit or an explanation that merely
# mentions these commands is not a push.
COMMAND_KEYS = {"command", "cmd", "commandline"}


def command_texts(node, in_command=False):
    """Every command string in the tool call; a command that is itself JSON is read too."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from command_texts(value, in_command or str(key).lower() in COMMAND_KEYS)
    elif isinstance(node, list):
        for value in node:
            yield from command_texts(value, in_command)
    elif isinstance(node, str):
        if in_command:
            yield node
        if node.lstrip().startswith(("{", "[")):
            try:
                yield from command_texts(json.loads(node), in_command)
            except ValueError:
                pass


def words(span):
    found = [w for w in re.split(r"\s+", span.replace('"', " ").replace("'", " ")) if w]
    # A word that starts with # begins a shell comment, which the shell never runs.
    for position, word in enumerate(found):
        if word.startswith("#"):
            return found[:position]
    return found


def check_span(span):
    """The reason this git command is refused, or None."""
    args = words(span)
    index, config = 0, []
    while index < len(args) and args[index].startswith("-"):
        if args[index] in GLOBAL_WITH_VALUE:
            config += args[index + 1:index + 2]
            index += 2
        else:
            index += 1
    if any(value.lower().startswith("core.hookspath") for value in config):
        return "changing core.hooksPath would turn off the pre-push hook"
    if index < len(args) and args[index] == "config":
        return _config_reason(args[index + 1:])
    if index < len(args) and args[index] in COMMITTING:
        return _work_reason(args[index])
    if index < len(args) and args[index] == "commit":
        # A commit made with --no-verify, or its short form -n, skips the commit-msg hook that asks for the Jira key.
        for arg in args[index + 1:]:
            if _short_n(arg) or (arg.startswith("--no-v") and "--no-verify".startswith(arg.split("=")[0])):
                return "a commit with --no-verify skips the commit-msg hook"
        return _work_reason("commit")
    if index >= len(args) or args[index] != "push":
        return None
    for arg in args[index + 1:]:
        # git accepts any unique start of a long option, so --no-v and --for count.
        if arg.startswith("--no-v") and "--no-verify".startswith(arg.split("=")[0]):
            return "a push with --no-verify skips the pre-push hook"
        if arg.startswith("--for") or arg in ("--mirror", "--prune"):
            return "a force push can overwrite the team's work"
        if re.fullmatch(r"-[A-Za-z]+", arg) and "f" in arg:
            return "a force push can overwrite the team's work"
        if arg.startswith("+") and len(arg) > 1:
            return "a refspec starting with + is a force push"
    return _work_reason("push")


def _work_reason(verb):
    return "an agent never runs git %s in a work project: the owner reviews and does it by hand" % verb if WORK else None


def _short_n(arg):
    """-n, or a cluster such as -an or -nm: an n before the first short option that takes a value (m, F, c, C, t)."""
    if not re.fullmatch(r"-[A-Za-z]+", arg):
        return False
    for letter in arg[1:]:
        if letter == "n":
            return True
        if letter in "mFcCt":
            return False
    return False


def _config_reason(args):
    """git config that touches core.hooksPath: reading it and turning on .githooks are allowed."""
    if not any("core.hookspath" in a.lower() for a in args):
        return None
    key = next(i for i, a in enumerate(args) if "core.hookspath" in a.lower())
    # A read option counts only before the key: after it, it is a value or another word.
    if any(a in ("--get", "--get-all", "--list", "-l") for a in args[:key]):
        return None
    if [a for a in args if not a.startswith("--")] == ["core.hooksPath", ".githooks"]:
        return None
    return "changing core.hooksPath would turn off the pre-push hook"


def refusal(text, depth=0):
    # A backslash continues a line in bash and a backtick in PowerShell, but each is literal or opens a
    # command substitution in the other shell, so the command is judged both as written and joined.
    joined = re.sub(r"[\\`]\r?\n", " ", text)
    # Turning the hook on, with the folder the project commits, is the one change allowed.
    if re.fullmatch(r"\s*git config core\.hooksPath \.githooks/?\s*", joined, re.IGNORECASE):
        return None
    for form in dict.fromkeys((text, joined)):
        reason = _refusal(form, depth)
        if reason:
            return reason
    return None


def _refusal(text, depth):
    # Outside a git config command, as in an environment setting or a script line, any mention is refused.
    outside = re.sub(r"(?<![\w.-])git(?:\.exe)?\s+config\b[^;&|\n)`]*", " ", text)
    if "core.hookspath" in outside.lower():
        return "changing core.hooksPath would turn off the pre-push hook"
    # An alias runs its value as a git subcommand, or as a shell command when it starts with !.
    unreadable = "a git alias whose value comes from a variable could hide a push that skips the pre-push hook"
    if ENV_ALIAS.search(text):
        return unreadable
    for value in ALIAS.findall(text):
        alias = words(value)
        if re.search(r"[$%]", value):
            return unreadable
        if re.search(r"(?<![\w.-])push(?![\w.-])", value):
            return "a git alias for push could pass options that skip the pre-push hook"
        if alias and alias[0].startswith("!"):
            reason = _refusal(" ".join([alias[0][1:]] + alias[1:]), depth)
        else:
            reason = check_span(" ".join(alias))
        if reason:
            return reason
    for match in GIT.finditer(text):
        span = SEPARATORS.split(text[match.end():], 1)[0]
        reason = check_span(span)
        if reason:
            return reason
    # A quoted command string, as in bash -c "git push --no-verify", is read on its own too.
    if depth < 2:
        for quoted in re.findall(r"\"([^\"]*)\"|'([^']*)'", text):
            for part in quoted:
                if part and GIT.search(part):
                    reason = refusal(part, depth + 1)
                    if reason:
                        return reason
    return None


def main():
    global WORK
    raw = sys.stdin.read()
    folder = None
    try:
        data = json.loads(raw)
        texts = list(command_texts(data))
        folder = data.get("cwd") if isinstance(data, dict) else None
    except ValueError:
        texts = [raw]
    # The payload names the folder the agent works in; a hook that is started there without one reads its own.
    WORK = is_work(folder if isinstance(folder, str) and folder else os.getcwd())
    for text in texts:
        reason = refusal(text)
        if reason:
            message = f"baseline: refused: {reason}. Stop and ask the owner."
            # The top-level pair is the documented deny output the agent is shown; hookSpecificOutput is the same decision in the shape Claude Code's hooks use.
            print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": message, "hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": message}}))
            print(message, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
