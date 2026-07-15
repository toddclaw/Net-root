"""Records Deco failure/recovery edges and classifies the failure period.

The discriminating datum is the interval from each *recovery* to the next
*failure*: because the Deco's millisecond uptime counter resets on reboot, a
counter-overflow fires a fixed ~24.855 days after each boot, so that interval
equals the uptime at death — obtainable from ping edges alone. A memory/
resource leak instead produces a variable interval that tracks usage.

Records are append-only JSONL (crash-safe: no rewrites), so history survives a
restart of the monitor itself. Edge detection and classification are pure and
unit-tested; only _emit touches disk.
"""
from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, asdict
from typing import Callable

from root_cause_monitor import Status

# Overflow constants, in seconds.
OVERFLOW_SIGNED_S = 2 ** 31 / 1000     # 2,147,483.648 s ≈ 24.855 days
OVERFLOW_UNSIGNED_S = 2 ** 32 / 1000   # ≈ 49.710 days
DAY = 86400.0
REBOOT_DROP_S = 60.0                    # uptime dropping by >1 min ⇒ a reboot


# ---- verdict (pure) --------------------------------------------------------

@dataclass(frozen=True)
class Verdict:
    label: str
    n: int
    mean_days: float | None
    cv: float | None      # coefficient of variation (stdev/mean)
    note: str


def _near(x: float, target: float, frac: float) -> bool:
    return abs(x - target) <= target * frac


def classify_intervals(intervals_s: list[float]) -> Verdict:
    """Classify recovery→failure intervals as overflow / leak / other."""
    n = len(intervals_s)
    if n < 3:
        return Verdict("insufficient_data", n, None, None,
                       "Need ~3+ full cycles to distinguish a fixed period "
                       "from a variable one.")
    mean = statistics.fmean(intervals_s)
    cv = statistics.pstdev(intervals_s) / mean if mean else float("inf")
    mean_d = mean / DAY
    tight = cv < 0.05  # <5% spread ⇒ fixed-period, load-independent

    if tight and _near(mean, OVERFLOW_SIGNED_S, 0.05):
        return Verdict("signed_ms_overflow", n, mean_d, cv,
                       "Fixed ~24.86-day period ⇒ signed 32-bit millisecond "
                       "counter overflow, not a memory leak. Fix: firmware "
                       "update, or preempt with a scheduled reboot < ~24 days.")
    if tight and _near(mean, OVERFLOW_UNSIGNED_S, 0.05):
        return Verdict("unsigned_ms_overflow", n, mean_d, cv,
                       "Fixed ~49.7-day period ⇒ unsigned 32-bit ms overflow.")
    if tight:
        return Verdict("fixed_other", n, mean_d, cv,
                       f"Tight {mean_d:.1f}-day period but not a known overflow "
                       "constant — a scheduled task or other fixed timer.")
    return Verdict("variable_leak_like", n, mean_d, cv,
                   f"Variable interval (CV {cv:.0%}) ⇒ consistent with a "
                   "memory/resource leak or an external trigger; check "
                   "correlation with traffic volume.")


# ---- logger ----------------------------------------------------------------

@dataclass(frozen=True)
class Record:
    type: str          # "fail" | "recover" | "reboot"
    ts: float
    iso: str
    uptime_s: float | None = None
    interval_since_recovery_s: float | None = None


class OutageLogger:
    def __init__(self, path: str | None = "deco_outages.jsonl",
                 emit: Callable[[Record], None] | None = None) -> None:
        self.path = path
        self.records: list[Record] = []
        self._emit_hook = emit
        self._prev_deco: Status | None = None
        self._prev_uptime: float | None = None
        self._last_good_uptime: float | None = None
        self._last_recovery_ts: float | None = None

    def observe(self, now: float, deco: Status,
                uptime_s: float | None = None) -> None:
        # Uptime cross-check: a sudden drop is an unambiguous reboot marker,
        # and the pre-drop value is the precise uptime at death.
        if uptime_s is not None:
            if (self._prev_uptime is not None
                    and uptime_s + REBOOT_DROP_S < self._prev_uptime):
                self._write("reboot", now, uptime_s=self._prev_uptime)
            if deco is Status.GREEN:
                self._last_good_uptime = uptime_s
            self._prev_uptime = uptime_s

        # Only GREEN/RED are definitive; AMBER/GRAY don't move the edge machine.
        if deco is Status.RED and self._prev_deco is not Status.RED:
            interval = (now - self._last_recovery_ts
                        if self._last_recovery_ts is not None else None)
            self._write("fail", now, uptime_s=self._last_good_uptime,
                        interval_since_recovery_s=interval)
            self._prev_deco = Status.RED
        elif deco is Status.GREEN:
            if self._prev_deco is Status.RED:
                self._write("recover", now)
            self._last_recovery_ts = now
            self._prev_deco = Status.GREEN

    def _write(self, type_: str, ts: float, **kw) -> None:
        rec = Record(type=type_, ts=ts,
                     iso=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts)),
                     **kw)
        self.records.append(rec)
        if self.path:
            with open(self.path, "a") as f:
                f.write(json.dumps(asdict(rec)) + "\n")
        if self._emit_hook:
            self._emit_hook(rec)


def recovery_to_failure_intervals(records: list[Record]) -> list[float]:
    """Extract the interval series used for classification."""
    return [r.interval_since_recovery_s for r in records
            if r.type == "fail" and r.interval_since_recovery_s is not None]
