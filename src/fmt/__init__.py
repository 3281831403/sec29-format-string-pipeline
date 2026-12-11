"""Template readings from a log emitter.

Stages exchange plain dicts; these shapes are the frozen contract:

    Record = {"id": int, "plugin": str, "template": str, "argc": int,
              "uses": int, "verdict": str}
    Row    = {"template": str, "verdict": str, "uses": int}
    Spec   = {"plugin": str, "want": str, "take": int}

One line is one template a plugin handed in: three pipe separated fields, the
plugin, the template text and how many arguments the caller promised.  A plugin
is ``pl-`` and three to eight lower case letters.  Template text is one to forty
eight characters from letters, digits, space, ``%``, dot, underscore and minus.
The promised count runs from zero to nine.

A template is scanned left to right.  ``%%`` is one literal percent sign and
never takes an argument.  Any other ``%`` opens a conversion: up to any number
of flags from ``-+ 0#``, then an optional decimal width, then an optional dot
with an optional decimal precision, then one conversion letter from
``diouxXeEfgGaAcspn``.  Every conversion but ``n`` takes one argument; ``n``
takes a write target instead and is counted separately.  A ``%`` that does not
open a complete conversion makes the template malformed.

The reading of a template is ``write`` when it carries ``n``, else
``malformed`` when a ``%`` did not complete, else ``starved`` when it takes more
arguments than the caller promised, else ``clean``.  ``uses`` counts the
conversions that take an argument, so neither ``%%`` nor ``n`` is counted.

A row is one template inside the named plugin.  The same text may arrive with
different promised counts: the row keeps the severest reading, ordered
``clean`` then ``starved`` then ``malformed`` then ``write``, and the largest
``uses`` seen for that text.

Every stage charges abstract work units for what it touches; a caller may hand
in a :class:`Tally`, otherwise the stage keeps a throw-away counter.
"""

from __future__ import annotations

__all__ = ["Tally", "VERDICTS", "SEVERITY", "__version__"]

__version__ = "1"

VERDICTS = ("clean", "write", "malformed", "starved")
WANTS = VERDICTS + ("any",)
SEVERITY = {"clean": 0, "starved": 1, "malformed": 2, "write": 3}


class Tally:
    """Counts abstract work units charged by the stages that touch a line."""

    __slots__ = ("units",)

    def __init__(self):
        self.units = 0

    def charge(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.units += amount

    def reset(self):
        self.units = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Tally(units=%d)" % self.units
