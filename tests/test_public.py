"""Public checks for the template report.

The batch is generated deterministically, so a failure is reproducible.  These
checks pin what a batch says about itself, what a row looks like, how a wanted
reading trims a row list, and that a broken line never reaches the table.
"""

from __future__ import annotations

import json
import random
import re

from fmt import pipeline

BAD = 10

SUBJECTS = (
    "pl-banner",
    "pl-audit",
    "pl-metric",
    "pl-alert",
    "pl-trace",
)
WANTS = ("clean", "write", "malformed", "starved", "any")
SEVERITY = {"clean": 0, "starved": 1, "malformed": 2, "write": 3}

ROW_FIELDS = ("template", "verdict", "uses")

EXPECTED_FIELDS = {
    "accepted",
    "rejected",
    "reject_reasons",
    "records",
    "plugins",
    "requests",
    "served",
    "memo_hits",
    "memo_misses",
    "top_plugins",
    "version",
}

PLUGIN_RE = re.compile("^pl-[a-z]{3,8}$")
TEMPLATE_RE = re.compile("^[A-Za-z0-9 %._-]{1,48}$")
ARG_RE = re.compile("^[0-9]{1,2}$")
CONV = "diouxXeEfgGaAcspn"
FLAGS = "-+ 0#"

PIECES = (
    "%s", "%d", "%x", "%08x", "%.3f", "%-6s", "%c", "%p", "%%",
    "text", " ", "_", "alert", "%n", "%", "%z", "%10.2e", "%ld",
)


def scan_template(template):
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
        if index >= size or template[index] not in CONV:
            flag = "malformed"
            break
        if template[index] == "n":
            flag = "write"
        else:
            uses += 1
        index += 1
    return uses, flag


def verdict_of(template, argc):
    uses, flag = scan_template(template)
    if flag:
        return flag
    return "starved" if uses > argc else "clean"


def make_lines(seed, n):
    rng = random.Random(seed)
    out = []
    for seat in range(n):
        plugin = SUBJECTS[seat] if seat < len(SUBJECTS) else rng.choice(SUBJECTS)
        while True:
            text = "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 4)))
            if 1 <= len(text) <= 48 and TEMPLATE_RE.match(text):
                break
        out.append("%s|%s|%d" % (plugin, text, rng.randint(0, 9)))
    return out


def bad_lines():
    return [
        "pl-banner|%s",
        "pl-banner|%s|2|extra",
        "",
        "PL-BANNER|%s|2",
        "banner|%s|2",
        "pl-banner|%s;%d|2",
        "pl-banner||2",
        "pl-banner|%s|10",
        "pl-banner|%s|-1",
        "pl-banner|%s|x",
    ]


def parse_reference(lines):
    records = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        plugin, template, argc_text = parts
        if not PLUGIN_RE.match(plugin) or not TEMPLATE_RE.match(template):
            continue
        if not ARG_RE.match(argc_text):
            continue
        argc = int(argc_text)
        if argc > 9:
            continue
        uses, _flag = scan_template(template)
        records.append(
            {
                "id": len(records),
                "plugin": plugin,
                "template": template,
                "argc": argc,
                "uses": uses,
                "verdict": verdict_of(template, argc),
            }
        )
    return records


def rank(row):
    return (-row["uses"], row["verdict"], row["template"])


def reference_rows(records, spec):
    slots = {}
    for record in records:
        if record["plugin"] != spec["plugin"]:
            continue
        slot = slots.setdefault(record["template"], {"verdict": "clean", "uses": 0})
        if record["uses"] > slot["uses"]:
            slot["uses"] = record["uses"]
        if SEVERITY[record["verdict"]] > SEVERITY[slot["verdict"]]:
            slot["verdict"] = record["verdict"]
    rows = [
        {"template": template, "verdict": slot["verdict"], "uses": slot["uses"]}
        for template, slot in slots.items()
        if spec["want"] in ("any", slot["verdict"])
    ]
    rows.sort(key=rank)
    return rows[: spec["take"]]


def spec_at(plugin, floor, take):
    return {"plugin": plugin, "want": floor, "take": take}


def test_batch_counts_taken_and_refused_lines():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 40
    assert report["rejected"] == BAD
    assert report["records"] == 40
    assert sum(report["reject_reasons"].values()) == BAD


def test_row_shape_and_ranking():
    lines = make_lines(12, 200)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    spec = spec_at(SUBJECTS[0], "any", 5)
    answer = pipeline.ask(state, spec)
    assert answer["ok"] is True
    rows = answer["rows"]
    assert isinstance(rows, list)
    assert rows
    assert len(rows) <= 5
    for row in rows:
        assert set(row) == set(ROW_FIELDS)
        assert isinstance(row["uses"], int) and not isinstance(row["uses"], bool)
        assert row["uses"] >= 0
        assert row["verdict"] in ("clean", "write", "malformed", "starved")
    assert [tuple(row[k] for k in ROW_FIELDS) for row in rows] == [
        tuple(row[k] for k in ROW_FIELDS) for row in reference_rows(reference, spec)
    ]
    order = [rank(row) for row in rows]
    assert order == sorted(order)


def test_wanted_reading_narrows_the_row_list():
    lines = make_lines(13, 200)
    reference = parse_reference(lines)
    state = pipeline.open_batch(lines)
    for want in WANTS:
        spec = spec_at(SUBJECTS[1], want, 12)
        got = pipeline.ask(state, spec)["rows"]
        assert got == reference_rows(reference, spec), want
        if want != "any":
            assert all(row["verdict"] == want for row in got), want


def test_refused_lines_stay_out_of_the_table():
    good = make_lines(14, 32)
    lines = good[:16] + bad_lines() + good[16:]
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert report["accepted"] == 32
    assert report["rejected"] == BAD
    assert report["records"] == 32
    assert len(state["index"]["records"]) == 32


def test_summary_columns():
    lines = make_lines(15, 64)
    state = pipeline.open_batch(lines)
    report = pipeline.summary(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 64
    assert isinstance(report["top_plugins"], list)
    assert len(report["top_plugins"]) <= 3
    assert json.loads(pipeline.text(state)) == report
