"""Print every counted target beside its limit for this repository.

Usage, from the repository root::

    python tools/bench.py

The material is generated here, so a reading moves only when the implementation
moves.  One line per target: value, comparison, limit, verdict.  The last line
repeats the readings as JSON.
"""

from __future__ import annotations

import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fmt import Tally, cache, index, pipeline, query  # noqa: E402

CORPUS = 200
BAD = 10
QUERIES = 28
CAPACITY = 8

LARGE_CORPUS = 2000
LARGE_BAD = 100
LARGE_QUERIES = 280

ACCEPTED = CORPUS - BAD
LARGE_ACCEPTED = LARGE_CORPUS - LARGE_BAD

SUBJECTS = (
    "pl-banner",
    "pl-audit",
    "pl-metric",
    "pl-alert",
    "pl-trace",
)
VERDICTS = ("clean", "write", "malformed", "starved")
WANTS = VERDICTS + ("any",)
FLOORS = ("any", "clean", "write", "malformed", "starved")
TAKES = (1, 2, 3, 4, 6)
CAPACITIES = (0, 1, 2, 8)

CODES = ("bad_shape", "bad_plugin", "bad_template", "bad_argc")
SCOPE = "plugins"
TOPS = "top_plugins"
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

LIMITS = {"units": 2078, "take1": 1678, "intake": 1008, "bytes": 5275, "large": 185575, "peak": 1268580}

SEVERITY = {"clean": 0, "starved": 1, "malformed": 2, "write": 3}


def scan_template(template):
    """Independent scan: returns ``(uses, flag)`` where flag is write/malformed."""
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


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        plugin, template, argc_text = parts
        if not PLUGIN_RE.match(plugin):
            continue
        if not TEMPLATE_RE.match(template):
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


def floor_ok(rows, floor):
    if floor == "any":
        return True
    return all(row["verdict"] == floor for row in rows)


def scope_of(records):
    return len({record["plugin"] for record in records})


def reference_rows(records, spec):
    """Independent answer to one question, from records only."""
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


def top_of(records):
    counts = {}
    for record in records:
        if record["verdict"] == "clean":
            continue
        counts[record["plugin"]] = counts.get(record["plugin"], 0) + 1
    return sorted(counts, key=lambda name: (-counts[name], name))[:3]


def spec_at(plugin, floor, take):
    return {"plugin": plugin, "want": floor, "take": take}


def make_specs(seed, n, take=None):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        out.append(
            spec_at(
                rng.choice(SUBJECTS),
                rng.choice(FLOORS),
                take if take is not None else rng.choice(TAKES),
            )
        )
    return out


def f1(got, want):
    got_items = {tuple(row[field] for field in ROW_FIELDS) for row in got}
    want_items = {tuple(row[field] for field in ROW_FIELDS) for row in want}
    if not want_items:
        return 1.0 if not got_items else 0.0
    if not got_items:
        return 0.0
    common = len(got_items & want_items)
    if not common:
        return 0.0
    precision = common / len(got_items)
    recall = common / len(want_items)
    return 2 * precision * recall / (precision + recall)


BAD_SPECS = [
    "not a question",
    None,
    9,
    {},
    {"plugin": SUBJECTS[0], "want": "any"},
    {"plugin": SUBJECTS[0], "want": "any", "take": 3, "template": 1},
    {"plugin": "", "want": "any", "take": 3},
    {"plugins": SUBJECTS[0], "want": "any", "take": 3},
    {"plugin": SUBJECTS[0].upper(), "want": "any", "take": 3},
    {"plugin": SUBJECTS[0], "want": "SAFE", "take": 3},
    {"plugin": SUBJECTS[0], "want": "", "take": 3},
    {"plugin": SUBJECTS[0], "want": 1, "take": 3},
    {"plugin": SUBJECTS[0], "want": "any", "take": 0},
    {"plugin": SUBJECTS[0], "want": "any", "take": 12 + 1},
]

PIECES = (
    "%s", "%d", "%x", "%08x", "%.3f", "%-6s", "%c", "%p", "%%",
    "text", " ", "_", "alert", "%n", "%", "%z", "%10.2e", "%ld",
)


def make_template(rng):
    while True:
        text = "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 4)))
        if 1 <= len(text) <= 48 and TEMPLATE_RE.match(text):
            return text


def make_lines(seed, n):
    """Deterministic template list: a seeded mix of safe and unsafe pieces."""
    rng = random.Random(seed)
    out = []
    for seat in range(n):
        plugin = SUBJECTS[seat] if seat < len(SUBJECTS) else rng.choice(SUBJECTS)
        out.append("%s|%s|%d" % (plugin, make_template(rng), rng.randint(0, 9)))
    return out


def bad_lines():
    """Ten broken lines, spread over the four refusal codes."""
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


def malformed_24():
    """Twenty four broken lines spread over the same four codes."""
    return [
        "a|b|c",
        "",
        "  ",
        "pl-banner|%s",
        "pl-banner|%s|2|extra",
        "PL-BANNER|%s|2",
        "banner|%s|2",
        "pl-:banner|%s|2",
        "pl-verylongplugin|%s|2",
        "pl-banner|%s;%d|2",
        "pl-banner|%s\\n|2",
        "pl-banner||2",
        "pl-banner|%s|10",
        "pl-banner|%s|99",
        "pl-banner|%s|-1",
        "pl-banner|%s|+2",
        "pl-banner|%s| 2",
        "pl-banner|%s|\u0662",
        "pl-banner|%s|2.0",
        "pl-banner|%s|",
        "pl-banner|%s %d %x %c %p %n %08x %-6s %.3f %10.2e %s %d %x %c|2",
        "pl-banner|" + "x" * 60 + "|2",
        "pl-banner|{%s}|2",
        "pl-banner|%s|2.",
    ]


def batch_with_rejects(seed, total, bad):
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = (bad_lines() * (bad // len(bad_lines()) + 1))[:bad]
    return good[:half] + noisy + good[half:]



def readings():
    out = []
    lines = batch_with_rejects(21, CORPUS, BAD)
    reference = parse_reference(lines)

    tally = Tally()
    state = pipeline.open_batch(lines, capacity=CAPACITY, tally=tally)
    out.append(("intake units", tally.units, "<=", LIMITS["intake"]))
    report = pipeline.summary(state)
    out.append(("accepted lines", report["accepted"], "==", ACCEPTED))
    out.append(("rejected lines", report["rejected"], "==", BAD))
    out.append(("summary keys", len(report), "==", len(EXPECTED_FIELDS)))
    data = index.serialize(state["index"])
    out.append(("payload bytes", len(data), "<=", LIMITS["bytes"]))
    out.append(("same payload", 1 if index.serialize(state["index"]) == data else 0, "==", 1))

    asked = pipeline.open_batch(lines, capacity=CAPACITY)
    scores = []
    for spec in make_specs(31, QUERIES):
        scores.append(f1(pipeline.ask(asked, spec)["rows"], reference_rows(reference, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", 0.95))
    out.append(("question units", asked["tally"].units, "<=", LIMITS["units"]))

    tight = pipeline.open_batch(lines, capacity=CAPACITY)
    tight_scores = []
    for spec in make_specs(32, QUERIES, take=1):
        tight_scores.append(f1(pipeline.ask(tight, spec)["rows"], reference_rows(reference, spec)))
    out.append(("take1 units", tight["tally"].units, "<=", LIMITS["take1"]))
    out.append(("take1 overlap", round(sum(tight_scores) / len(tight_scores), 4), ">=", 0.95))

    warm = pipeline.open_batch(lines, capacity=CAPACITY)
    warm_specs = [
        spec_at(SUBJECTS[position % 3], FLOORS[position % len(FLOORS)], 5)
        for position in range(max(1, CAPACITY - 1))
    ]
    before = warm["tally"].units
    first = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    first_cost = warm["tally"].units - before
    before = warm["tally"].units
    second = [pipeline.ask(warm, spec)["rows"] for spec in warm_specs]
    second_cost = warm["tally"].units - before
    out.append(
        ("warm ratio", round(0.0 if not first_cost else second_cost / first_cost, 3), "<=", 0.05)
    )
    wrong = sum(
        1
        for spec, rows in zip(warm_specs, second)
        if rows != reference_rows(reference, spec)
    )
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large = pipeline.open_batch(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(201, LARGE_QUERIES):
        large_scores.append(
            f1(pipeline.ask(large, spec)["rows"], reference_rows(large_reference, spec))
        )
    out.append(("tenfold overlap", round(sum(large_scores) / len(large_scores), 4), ">=", 0.95))
    out.append(("tenfold units", large["tally"].units, "<=", LIMITS["large"]))

    memory_lines = batch_with_rejects(72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.open_batch(memory_lines, capacity=CAPACITY)
    for spec in make_specs(202, 100):
        pipeline.ask(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", LIMITS["peak"]))

    faulty = pipeline.open_batch(bad_lines())
    out.append(("faulty refused", pipeline.summary(faulty)["rejected"], "==", BAD))

    probe = pipeline.open_batch(make_lines(22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS[:12]:
        try:
            answer = pipeline.ask(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.open_batch(make_lines(23, CORPUS), capacity=CAPACITY)
    two = pipeline.open_batch(make_lines(23, CORPUS), capacity=CAPACITY)
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1))

    restored = index.deserialize(data)
    mismatch = 0
    for spec in make_specs(33, 6):
        if query.run(restored, cache.Memo(4), spec) != reference_rows(reference, spec):
            mismatch += 1
    out.append(("roundtrip mismatch", mismatch, "==", 0))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = readings()
    except Exception as exc:  # pragma: no cover - a shipped build may raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit), "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())

