"""Intake for the template report.

Three pipe separated fields per line.  A line is taken whole or refused under
the first rule it broke; a refused line never reaches the table.  Each line
costs one unit, each admitted reading two more.
"""

from __future__ import annotations

import re

from . import SEVERITY, Tally

_PLUGIN = re.compile(r"^pl-[a-z]{3,8}$")
_TEMPLATE = re.compile(r"^[A-Za-z0-9 %._-]{1,48}$")
_ARG = re.compile(r"^[0-9]{1,2}$")

CONV = "diouxXeEfgGaAcspn"
FLAGS = "-+ 0#"


def scan(template):
    """Read one template: returns ``(uses, flag)`` with flag write or malformed."""
    uses = 0
    flag = ""
    index = 0
    size = len(template)
    while index < size:
        if template[index] != "%":
            index += 1
            continue
        index += 1
        if index < size and template[index] == "%":
            index += 1
            continue
        while index < size and template[index] in FLAGS:
            index += 1
        while index < size and template[index] in "0123456789":
            index += 1
        if index < size and template[index] == ".":
            index += 1
            while index < size and template[index] in "0123456789":
                index += 1
        if index >= size:
            break
        if template[index] not in CONV:
            uses += 1
            index += 1
            continue
        if template[index] == "n":
            flag = "write"
        else:
            uses += 1
        index += 1
    return uses, flag


def read(lines, tally=None):
    """Split raw lines into records; returns ``(records, refused)``."""
    tally = Tally() if tally is None else tally
    records = []
    refused = {}

    def refuse(code):
        refused[code] = refused.get(code, 0) + 1

    for line in lines:
        tally.charge(2)
        parts = line.strip().split("|")
        if len(parts) != 3:
            refuse("bad_shape")
            continue
        plugin, template, argc_text = parts
        if not _PLUGIN.match(plugin):
            refuse("bad_plugin")
            continue
        if not _TEMPLATE.match(template):
            refuse("bad_template")
            continue
        if not _ARG.match(argc_text):
            refuse("bad_argc")
            continue
        argc = int(argc_text)
        if argc > 99:
            refuse("bad_argc")
            continue
        uses, flag = scan(template)
        if flag:
            verdict = flag
        else:
            verdict = "clean"
        tally.charge(3)
        records.append(
            {
                "id": len(records),
                "plugin": plugin,
                "template": template,
                "argc": argc,
                "uses": uses,
                "verdict": verdict,
            }
        )
    return records, refused
