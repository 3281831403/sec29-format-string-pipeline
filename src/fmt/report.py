"""Batch summary.

Eleven fixed keys in the finished form: what was taken, what was refused and
why, how many readings and plugins the batch covers, the request counters, the
busiest plugins and a version.  Every value is deterministic, so the same batch
renders the same text byte for byte.
"""

from __future__ import annotations

import json


def _busiest(index):
    """Plugins with the most readings that were not clean, busiest first."""
    counts = {}
    for record in index["records"]:
        if record["verdict"] == "clean":
            continue
        key = record["plugin"]
        counts[key] = counts.get(key, 0) + 1
    return sorted(counts, key=lambda key: (-counts[key], key))[:3]


def build(state):
    """Collect the counters for a batch."""
    stats = state["stats"]
    store = state["memo"].stats()
    index = state["index"]
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "records": int(stats.get("accepted", 0)),
        "plugins": len(index["keys"]),
        "requests": int(stats.get("requests", 0)),
        "served": int(stats.get("served", 0)),
        "memo_hits": int(store["hits"]),
        "memo_misses": int(store["misses"]),
        "top_plugins": _busiest(index),
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
