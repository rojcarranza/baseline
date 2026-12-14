"""The marked baseline block in AGENTS.md: the only part of a shared file the program writes."""
import re

BLOCK_RE = re.compile(
    r"<!-- baseline:start v(\d+) - kept current by baseline -->\n.*?<!-- baseline:end -->\n?", re.S)


def secret_store(rules, profile):
    """The secret store a work project's profile names, else the work list's default words."""
    named = profile.get("secret_store")
    return named.strip() if isinstance(named, str) and named.strip() else rules["work"]["default_secret_store"]


def _test_rules_line(rules, profile, rule):
    """The test rules line with the profile's test_rules (a path or address in the project, or none to leave them to
    the project), else the public address when the profile says public, else the owner's own copy; None when left out."""
    named = profile.get("test_rules")
    if named is None and profile.get("public") is True:
        named = rules["block"]["public_test_rules"]
    if named == "none":
        return None
    if isinstance(named, str) and named:
        rule = rule.replace(rules["block"]["private_test_rules"], named if "://" in named else "`%s`" % named)
    return rule


def working_rules(rules, profile):
    """The working rules a project's block carries. A work project gets the work list, with its profile's secret store
    named. A public project that says it uses no secrets gets no Infisical line."""
    work = profile.get("work") is True
    found = []
    for rule in (rules["work"]["working_rules"] if work else rules["working_rules"]):
        if work and rule == rules["work"]["secrets_rule"]:
            rule = rule.replace("{secret_store}", secret_store(rules, profile))
        elif not work and rule == rules["block"]["secrets_rule"] and profile.get("public") is True and profile.get("uses_secrets") is False:
            continue
        if rule == rules["block"]["test_rules_rule"]:
            rule = _test_rules_line(rules, profile, rule)
            if rule is None:
                continue
        found.append(rule)
    return found


def render(rules, profile=None):
    lines = ["<!-- baseline:start v%d - kept current by baseline -->" % rules["version"], "## Working rules"]
    lines += ["- " + r for r in working_rules(rules, profile or {})]
    lines.append("<!-- baseline:end -->")
    return "\n".join(lines) + "\n"


def find(text):
    """Return (version, matched text) of the block, or None."""
    m = BLOCK_RE.search(text or "")
    return (int(m.group(1)), m.group(0)) if m else None


def replace(text, rules, profile=None):
    new = render(rules, profile)
    if BLOCK_RE.search(text):
        return BLOCK_RE.sub(lambda _: new, text, count=1)
    marker = "## Project rules"
    if marker in text:
        return text.replace(marker, new + marker, 1)
    return text.rstrip("\n") + "\n" + new


def holds_text(claude):
    """True when CLAUDE.md holds anything besides the one line @AGENTS.md; a missing or blank file holds none."""
    return claude is not None and claude.strip() not in ("", "@AGENTS.md")


def has_placeholders(text):
    return bool(re.search(r"<(Project name|One paragraph|folder>|how to run|how to test|Rules that are)", text))


# The two ways a rule file line once started the gate for a crew push: a gate run with its options, and a push to the gate
# with skip options. Inside or outside a code span, the match ends before the span's closing backtick or a trailing comment.
OLD_CREW = re.compile(r"no-mistakes axi run(?:[ \t]+--[a-z-]+(?:(?:=|[ \t]+)[^\s`#-][^\s`#]*)?)*"
                      r"|git push -o no-mistakes\.skip=[a-z,]+ no-mistakes <branch>")


def crew_flow(text):
    """Rewrite each text that starts the no-mistakes crew flow to the one command crew pushes run now."""
    return OLD_CREW.sub("baseline gate", text)
