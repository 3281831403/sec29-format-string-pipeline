"""Template table over admitted readings.

A question starts at one plugin, so the table keeps that plugin's templates and
folds the several arrivals of one text into a single slot while building: the
slot holds the severest reading and the largest argument taking count seen.

The packed form is a compact, order fixed byte string: a magic mark, the plugin
names, every distinct template text once, then one fixed width record per
reading.  The plugin/template groups are rebuilt from the records when the
bytes are read back, so a reading is stored exactly once.
"""

from __future__ import annotations

import struct

from . import SEVERITY, Tally, VERDICTS

_MAGIC = b"FS1"
_HEADER = struct.Struct(">HH")
_TEXT = struct.Struct(">H")
_RECORD = struct.Struct(">IHBBBB")
_COUNT = struct.Struct(">I")


def build(records, tally=None):
    """Group admitted readings by plugin, then by template.

    Each distinct (plugin, template) pair is folded into one slot: the slot's
    verdict is the severest arrival and its uses count the largest one.
    """
    tally = Tally() if tally is None else tally
    groups = {}
    texts = []
    places = {}
    for record in records:
        tally.charge(1)
        text = record["template"]
        if text not in places:
            places[text] = len(texts)
            texts.append(text)
        bucket = groups.get(record["plugin"])
        if bucket is None:
            bucket = {}
            groups[record["plugin"]] = bucket
        slot = bucket.get(text)
        if slot is None:
            tally.charge(1)
            bucket[text] = [record["verdict"], record["uses"]]
            continue
        if SEVERITY[record["verdict"]] > SEVERITY[slot[0]]:
            slot[0] = record["verdict"]
        if record["uses"] > slot[1]:
            slot[1] = record["uses"]

    return {
        "records": records,
        "groups": groups,
        "keys": sorted(groups),
        "texts": texts,
        "places": places,
    }


def serialize(index, tally=None):
    """Write the table out as deterministic bytes."""
    tally = Tally() if tally is None else tally
    names = index["keys"]
    name_place = {name: position for position, name in enumerate(names)}
    places = index["places"]

    out = bytearray()
    out += _MAGIC
    out += _HEADER.pack(len(names), len(index["texts"]))
    for name in names:
        raw = name.encode("utf-8")
        out += _TEXT.pack(len(raw))
        out += raw
    for text in index["texts"]:
        raw = text.encode("utf-8")
        out += _TEXT.pack(len(raw))
        out += raw

    rows = index["records"]
    out += _COUNT.pack(len(rows))
    verdict_place = {name: position for position, name in enumerate(VERDICTS)}
    for record in rows:
        tally.charge(1)
        out += _RECORD.pack(
            record["id"],
            places[record["template"]],
            name_place[record["plugin"]],
            record["argc"],
            record["uses"],
            verdict_place[record["verdict"]],
        )
    return bytes(out)


def deserialize(data):
    """Rebuild a table from :func:`serialize` output."""
    if data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown table payload")
    offset = len(_MAGIC)
    name_count, text_count = _HEADER.unpack_from(data, offset)
    offset += _HEADER.size

    names = []
    for _ in range(name_count):
        length = _TEXT.unpack_from(data, offset)[0]
        offset += _TEXT.size
        names.append(data[offset : offset + length].decode("utf-8"))
        offset += length

    texts = []
    for _ in range(text_count):
        length = _TEXT.unpack_from(data, offset)[0]
        offset += _TEXT.size
        texts.append(data[offset : offset + length].decode("utf-8"))
        offset += length

    record_count = _COUNT.unpack_from(data, offset)[0]
    offset += _COUNT.size
    records = []
    groups = {}
    for _ in range(record_count):
        rid, text_slot, plugin_slot, argc, uses, verdict_slot = _RECORD.unpack_from(
            data, offset
        )
        offset += _RECORD.size
        plugin = names[plugin_slot]
        text = texts[text_slot]
        verdict = VERDICTS[verdict_slot]
        records.append(
            {
                "id": int(rid),
                "plugin": plugin,
                "template": text,
                "argc": int(argc),
                "uses": int(uses),
                "verdict": verdict,
            }
        )
        bucket = groups.get(plugin)
        if bucket is None:
            bucket = {}
            groups[plugin] = bucket
        slot = bucket.get(text)
        if slot is None:
            bucket[text] = [verdict, uses]
        else:
            if SEVERITY[verdict] > SEVERITY[slot[0]]:
                slot[0] = verdict
            if uses > slot[1]:
                slot[1] = uses
    return {
        "records": records,
        "groups": groups,
        "keys": sorted(groups),
        "texts": texts,
        "places": {text: position for position, text in enumerate(texts)},
    }
