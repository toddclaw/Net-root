"""Read the outage JSONL and print intervals + the overflow-vs-leak verdict.

    python analyze_outages.py [deco_outages.jsonl]

Run it after a few failure cycles have accumulated.
"""
from __future__ import annotations

import json
import sys

from outage_log import (
    Record, classify_intervals, recovery_to_failure_intervals,
    OVERFLOW_SIGNED_S, DAY,
)


def load(path: str) -> list[Record]:
    out: list[Record] = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(Record(**json.loads(line)))
    return out


def main(path: str) -> None:
    records = load(path)
    fails = [r for r in records if r.type == "fail"]
    intervals = recovery_to_failure_intervals(records)

    print(f"{len(fails)} failures logged; "
          f"{len(intervals)} usable recovery→failure intervals\n")

    for r in fails:
        d = (r.interval_since_recovery_s / DAY
             if r.interval_since_recovery_s is not None else None)
        up = (f"{r.uptime_s / DAY:.2f}d" if r.uptime_s is not None else "—")
        span = f"{d:.2f}d" if d is not None else "(no prior recovery)"
        print(f"  {r.iso}   interval={span:>16}   uptime_at_death={up}")

    v = classify_intervals(intervals)
    print(f"\nverdict: {v.label}")
    if v.mean_days is not None:
        print(f"  mean interval: {v.mean_days:.3f} d   "
              f"(signed-overflow constant = {OVERFLOW_SIGNED_S / DAY:.3f} d)")
    if v.cv is not None:
        print(f"  spread (CV):   {v.cv:.1%}")
    print(f"  {v.note}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "deco_outages.jsonl")
