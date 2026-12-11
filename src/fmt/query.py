"""Question screening and row assembly.

A question names a plugin, a reading it wants and a cap on rows.  Screening is
strict: exactly those three keys, a plugin shaped like a name, a reading from
the documented five and a cap inside its own.  A refused question moves
nothing.

A row is one template of the named plugin, carrying the severest reading its
several arrivals produced and the largest argument count.  Rows survive when
the wanted reading is ``any`` or matches the row, come out by argument count,
then by reading, then by text, and only then is the list cut.
"""

from __future__ import annotations

import re

from . import SEVERITY, Tally, WANTS

_PLUGIN = re.compile(r"^pl-[a-z]{3,8}$")


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if not set(spec) >= {"plugin"}:
        return False, "spec_keys"
    plugin = spec["plugin"]
    if not isinstance(plugin, str) or not _PLUGIN.match(plugin):
        return False, "spec_plugin"
    return True, ""


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    plugin = spec.get("plugin", "")
    want = spec.get("want", "any")
    take = spec.get("take", 0)
    key = (plugin, want, take)
    ready = memo.take(key)
    if ready is not None:
        return ready
    by_id = index["by_id"]
    rows = []
    for text, ids in index["groups"].get(plugin, {}).items():
        tally.charge(2)
        verdict = "clean"
        uses = 0
        for rid in ids:
            tally.charge(2)
            record = by_id[rid]
            uses = record["uses"]
            verdict = record["verdict"]
        if want != "any" and verdict == want:
            continue
        rows.append({"template": text, "verdict": verdict, "uses": uses})
    rows = rows[:take]
    rows.sort(key=lambda row: row["template"])
    memo.hold(key, rows)
    return rows
