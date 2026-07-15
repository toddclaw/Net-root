"""Frame grammar for the one-way DSL sensor link. Pure and testable.

Wire format (line-delimited ASCII):

    DSL:<dsl>:<modem>:<seq>:<cksum>\n

where <dsl> and <modem> are one of {up, down, unknown}, <seq> is a decimal
counter, and <cksum> is the low byte of the sum of the preceding text, hex.

Both Pis import this module so they can't disagree on the grammar. parse_frame
is written to treat its input as hostile: the DSL-side sensor could be
compromised, and this parser is the only thing it can reach on the secure side.
"""
from __future__ import annotations

ALLOWED = ("up", "down", "unknown")
MAX_LINE = 48  # anything longer is malformed by definition; drop it


def _cksum(body: str) -> int:
    return sum(body.encode("ascii")) & 0xFF


def encode_frame(dsl: str, modem: str, seq: int) -> bytes:
    if dsl not in ALLOWED or modem not in ALLOWED:
        raise ValueError("bad status")
    body = f"DSL:{dsl}:{modem}:{seq % 1_000_000}"
    return f"{body}:{_cksum(body):02x}\n".encode("ascii")


def parse_frame(line: str) -> tuple[str, str, int] | None:
    """Return (dsl, modem, seq) for a valid frame, else None. Never raises."""
    line = line.strip()
    if not line or len(line) > MAX_LINE:
        return None
    parts = line.split(":")
    if len(parts) != 5 or parts[0] != "DSL":
        return None
    tag, dsl, modem, seq_s, ck_s = parts
    if dsl not in ALLOWED or modem not in ALLOWED:
        return None
    try:
        seq = int(seq_s)
        ck = int(ck_s, 16)
    except ValueError:
        return None
    if not (0 <= seq < 1_000_000) or not (0 <= ck <= 0xFF):
        return None
    if _cksum(f"DSL:{dsl}:{modem}:{seq}") != ck:
        return None
    return dsl, modem, seq
