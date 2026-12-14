"""The check and compliance reports in their two views: one line per rule through a pipe, and grouped by status in a terminal.

Agents, scripts and the tests read the piped view line by line, so only a terminal gets the grouped one.
The compliance report adds each fix, the compliance figure and the first step; a result is (number, id, status, detail, fixes).
"""
import os
import shutil
import textwrap

from . import checks

LABELS = {checks.PASS: "PASS", checks.GAP: "GAP", checks.WARNING: "WARNING", checks.NOT_YET: "NOT YET", checks.OFF: "OFF"}
# Off counts appear only in a work project, where a rule is switched off.
TALLY = (checks.PASS, checks.GAP, checks.WARNING, checks.NOT_YET, checks.OFF)
# Least urgent first, so the gaps end just above the summary and the next step, where the eye lands when the command ends.
GROUPS = (checks.OFF, checks.PASS, checks.NOT_YET, checks.WARNING, checks.GAP)
COLORS = {checks.PASS: "32", checks.NOT_YET: "36", checks.WARNING: "33", checks.GAP: "31", checks.OFF: "2"}
# Lines much longer than a hundred characters are hard to follow, so a wider window still wraps here.
MAX_WIDTH = 120
# Narrower than this the message column holds a word or two per line; a window that narrow wraps the rest itself.
MIN_MESSAGE = 20


def tally(results, paint=lambda status, text: text):
    kinds = [s for s in TALLY if s != checks.OFF or any(r[2] == s for r in results)]
    return ", ".join(paint(s, "%d %s" % (sum(1 for r in results if r[2] == s), LABELS[s].lower())) for s in kinds)


def figure(results):
    """(met, applying, percent): rules met over rules that apply. A warning applies and is not met; not yet and off apply to nothing."""
    met = sum(1 for r in results if r[2] == checks.PASS)
    applying = sum(1 for r in results if r[2] in (checks.PASS, checks.WARNING, checks.GAP))
    return met, applying, 100 * met // applying if applying else 100


def figure_text(results):
    met, applying, percent = figure(results)
    return "%d of %d rules met (%d%%)" % (met, applying, percent)


def todo_text(results):
    """How many fixes each actor owns, for the terminal view."""
    count = {who: sum(1 for r in results for w, _ in r[4] if w == who) for who in (checks.APPLY, checks.PROFILE, checks.YOU)}
    return "to do: %d by baseline apply, %d in the profile, %d yours" % (count[checks.APPLY], count[checks.PROFILE], count[checks.YOU])


def next_step(results, first=()):
    """The first step: apply only while a fix is apply's and apply would write, then the profile facts, then the owner's
    items. first holds what must happen before apply can write at all, such as a branch that carries a Jira key."""
    who = {w for r in results for w, _ in r[4]}
    if checks.APPLY in who:
        before = "".join("%s, then " % step for step in first)
        return before + "run baseline apply . to write what it can, then run baseline compliance . again"
    if checks.PROFILE in who:
        return "add the profile facts listed above to .baseline/profile.json, then run baseline compliance . again"
    if checks.YOU in who:
        return "the owner's items listed above need a decision or a change; apply and the profile cannot do them"
    return "nothing to fix"


def line_detail(result, fixes):
    """What a row says. compliance lists each fix on its own line; check has no fix lines, so its row carries each fix's words."""
    detail, fix_list = result[3], result[4]
    actions = list(dict.fromkeys(action for _, action in fix_list))
    return detail if fixes or not actions else "%s: %s" % (detail, "; ".join(actions))


def plain(results, next_text, fixes=False):
    lines = ["%-8s %2d %-16s %s" % (LABELS[r[2]], r[0], r[1], line_detail(r, fixes)) for r in results]
    if fixes:
        lines += ["%-8s %2d %-16s %s: %s" % ("FIX", r[0], r[1], who, action) for r in results for who, action in r[4]]
        lines.append("compliance: " + figure_text(results))
    return lines + ["summary: " + tally(results), "next: " + next_text]


def is_terminal(stream):
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


def takes_color(environ):
    """NO_COLOR (no-color.org) and TERM=dumb turn color off. A Windows console prints the codes as text
    unless the program switches them on first, so Windows gets none."""
    return os.name != "nt" and not environ.get("NO_COLOR") and environ.get("TERM") != "dumb"


def terminal_width():
    return min(shutil.get_terminal_size().columns, MAX_WIDTH)


def grouped(results, next_text, columns, color, fixes=False):
    """The terminal view: one group per status with its count, each message wrapped under its own column."""
    def paint(code, text):
        return "\x1b[%sm%s\x1b[0m" % (code, text) if color else text

    number_width = max(len(str(r[0])) for r in results)
    id_width = max(len(r[1]) for r in results)
    indent = 2 + number_width + 2 + id_width + 2
    wrap = max(columns - indent, MIN_MESSAGE)
    lines = []
    for status in GROUPS:
        rows = [r for r in results if r[2] == status]
        if not rows:
            continue
        if lines:
            lines.append("")
        lines.append(paint("1;" + COLORS[status], "%s (%d)" % (LABELS[status], len(rows))))
        for row in rows:
            number, rule_id, fix_list, detail = row[0], row[1], row[4], line_detail(row, fixes)
            parts = textwrap.wrap(detail, wrap, break_long_words=False, break_on_hyphens=False) or [""]
            lines.append(("  %*d  %-*s  %s" % (number_width, number, id_width, rule_id, parts[0])).rstrip())
            lines += [" " * indent + part for part in parts[1:]]
            for who, action in fix_list if fixes else []:
                lines += textwrap.wrap("-> %s: %s" % (who, action), wrap + indent, initial_indent=" " * (indent - 3),
                                       subsequent_indent=" " * indent, break_long_words=False, break_on_hyphens=False)
    counts = tally(results, lambda s, text: paint(COLORS[s], text) if any(r[2] == s for r in results) else text)
    ending = [paint("1", "compliance:") + " " + figure_text(results), todo_text(results)] if fixes else []
    # A next step longer than the window breaks at a word, like every other line; the floor keeps a window of one column from reaching textwrap as width 0.
    steps = textwrap.wrap("next: " + next_text, max(columns, MIN_MESSAGE), subsequent_indent="      ", break_long_words=False, break_on_hyphens=False)
    return lines + [""] + ending + [paint("1", "summary:") + " " + counts] + [paint("1", step) for step in steps]
