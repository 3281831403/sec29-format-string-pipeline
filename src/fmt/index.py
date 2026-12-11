"""Template table over admitted readings.

A question starts at one plugin, so the table keeps that plugin's templates and,
under each template, the reading ids in arrival order.  The packed form keeps
one flat list per reading: id, plugin slot, template slot, promised count, uses
and verdict slot.  Template lists are rebuilt from that list, so nothing is
written twice.
"""

from __future__ import annotations

import json

from . import VERDICTS, Tally

_MAGIC = "FS1"


def build(records, tally=None):
    """Group admitted readings by plugin, then by template."""
    tally = Tally() if tally is None else tally
    groups = {}
    names = []
    place = {}
    for record in records:
        tally.charge(2)
        slots = groups.setdefault(record["plugin"], {})
        text = record["template"]
        if text not in place:
            place[text] = len(names)
            names.append(text)
        ids = slots.setdefault(text, [])
        if not ids:
            ids.append(record["id"])
        tally.charge(1)
    return {
        "records": list(records),
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
        "texts": names,
        "places": place,
    }


def serialize(index, tally=None):
    """Write the table out as bytes."""
    tally = Tally() if tally is None else tally
    names = index["keys"]
    place = {name: position for position, name in enumerate(names)}
    texts = index["texts"]
    rows = []
    for record in index["records"]:
        tally.charge(1)
        rows.append(
            {
                "id": record["id"],
                "plugin": place[record["plugin"]],
                "template": index["places"][record["template"]],
                "argc": record["argc"],
                "uses": record["uses"],
                "verdict": VERDICTS.index(record["verdict"]),
            }
        )
    payload = {
        "m": _MAGIC,
        "k": names,
        "t": texts,
        "r": rows,
        "g": {
            name: {text: list(ids) for text, ids in sorted(index["groups"][name].items())}
            for name in names
        },
    }
    return json.dumps(payload, sort_keys=True, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown table payload")
    names = list(payload["k"])
    texts = list(payload["t"])
    records = []
    groups = {}
    places = {}
    for packed in payload["r"]:
        rid = packed["id"]
        plugin_slot = packed["plugin"]
        text_slot = packed["template"]
        argc = packed["argc"]
        uses = packed["uses"]
        verdict_slot = packed["verdict"]
        plugin = names[plugin_slot]
        text = texts[text_slot]
        places[text] = text_slot
        records.append(
            {
                "id": int(rid),
                "plugin": plugin,
                "template": text,
                "argc": int(argc),
                "uses": int(uses),
                "verdict": VERDICTS[verdict_slot],
            }
        )
        groups.setdefault(plugin, {}).setdefault(text, []).append(int(rid))
    return {
        "records": records,
        "by_id": {record["id"]: record for record in records},
        "groups": groups,
        "keys": sorted(groups),
        "texts": texts,
        "places": places,
    }
