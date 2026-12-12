"""Question screening and row assembly.

A question names a plugin, a reading it wants and a cap on rows.  Screening is
strict: exactly those three keys, a plugin shaped like a name, a reading from
the documented five and a cap from one to twelve.  A refused question moves
nothing and is answered before any table work happens.

A row is one template of the named plugin, carrying the severest reading its
several arrivals produced and the largest argument taking count.  Rows survive
when the wanted reading is ``any`` or matches the row, come out by argument
count descending, then reading, then template text, and only then is the list
cut to the asked cap.
"""

from __future__ import annotations

import re

from . import SEVERITY, Tally, WANTS

_PLUGIN = re.compile(r"^pl-[a-z]{3,8}$")
_MAX_TAKE = 12


def valid(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "spec_shape"
    if set(spec) != {"plugin", "want", "take"}:
        return False, "spec_keys"
    plugin = spec["plugin"]
    if not isinstance(plugin, str) or not _PLUGIN.match(plugin):
        return False, "spec_plugin"
    want = spec["want"]
    if want not in WANTS:
        return False, "spec_want"
    take = spec["take"]
    if isinstance(take, bool) or not isinstance(take, int):
        return False, "spec_take"
    if not 1 <= take <= _MAX_TAKE:
        return False, "spec_take"
    return True, ""


def _rank(row):
    return (-row["uses"], row["verdict"], row["template"])


def run(index, memo, spec, tally=None):
    """Assemble the rows for an already screened question."""
    tally = Tally() if tally is None else tally
    plugin = spec["plugin"]
    want = spec["want"]
    take = spec["take"]
    key = (plugin, want, take)

    ready = memo.take(key)
    if ready is not None:
        return ready

    rows = []
    for text, slot in index["groups"].get(plugin, {}).items():
        tally.charge(1)
        verdict, uses = slot
        if want != "any" and verdict != want:
            continue
        rows.append({"template": text, "verdict": verdict, "uses": uses})
    rows.sort(key=_rank)
    rows = rows[:take]
    memo.hold(key, rows)
    return rows
