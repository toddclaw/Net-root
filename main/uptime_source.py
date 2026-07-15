"""Optional Deco uptime source for cross-checking the ping-edge intervals.

The monitor works fully without any of this (returns None). If you want the
device's self-reported uptime as a second signal, use one of the sources below.

The direct-to-Deco local API needs a reverse-engineered RSA/AES login that
varies by firmware; rather than ship crypto I can't verify, the reliable path
is Home Assistant with the `ha-tplink-deco` integration installed, then read
the uptime entity over HA's REST API.
"""
from __future__ import annotations

from typing import Protocol


class UptimeSource(Protocol):
    def uptime_seconds(self) -> float | None:
        """Deco uptime in seconds, or None if unavailable this tick."""
        ...


class NoUptime:
    def uptime_seconds(self) -> float | None:
        return None


class HomeAssistantUptime:
    """Read a Deco uptime sensor from Home Assistant's REST API.

    entity_id is whatever ha-tplink-deco exposes (e.g. a sensor that reports
    uptime in seconds, or a 'last boot' timestamp). Adjust `parse` to match:
    default assumes the state string is uptime in seconds.
    """
    def __init__(self, base_url: str, token: str, entity_id: str,
                 parse=lambda state: float(state)) -> None:
        self._url = f"{base_url.rstrip('/')}/api/states/{entity_id}"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._parse = parse

    def uptime_seconds(self) -> float | None:
        import requests  # local import so the file has no hard dep unless used
        try:
            r = requests.get(self._url, headers=self._headers, timeout=5)
            r.raise_for_status()
            return self._parse(r.json()["state"])
        except Exception:
            return None


# --- direct-to-Deco example (needs the tplink-deco library; unverified) -----
#
# from tplink_deco import ...        # the lib behind the HA integration
#
# class DecoDirectUptime:
#     def __init__(self, host, password): ...   # performs the local login
#     def uptime_seconds(self):
#         # call the lib's performance/status endpoint, return uptime in seconds
#         ...
#
# Prefer HomeAssistantUptime unless you want to own the reverse-engineered
# handshake yourself.
