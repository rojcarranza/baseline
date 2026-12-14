"""The check report in its two views: one line per rule through a pipe, and grouped by status in a terminal.

Agents, scripts and the tests read the piped view line by line, so only a terminal gets the grouped one.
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


def plain(results, next_step):
    lines = ["%-8s %2d %-16s %s" % (LABELS[status], number, rule_id, detail) for number, rule_id, status, detail in results]
    return lines + ["summary: " + tally(results), "next: " + next_step]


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


def grouped(results, next_step, columns, color):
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
        for number, rule_id, _, detail in rows:
            parts = textwrap.wrap(detail, wrap, break_long_words=False, break_on_hyphens=False) or [""]
            lines.append(("  %*d  %-*s  %s" % (number_width, number, id_width, rule_id, parts[0])).rstrip())
            lines += [" " * indent + part for part in parts[1:]]
    counts = tally(results, lambda s, text: paint(COLORS[s], text) if any(r[2] == s for r in results) else text)
    return lines + ["", paint("1", "summary:") + " " + counts, paint("1", "next: " + next_step)]
