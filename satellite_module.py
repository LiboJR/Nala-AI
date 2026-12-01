"""
E.D.I.T.H. — Satellite Intelligence Module (Module 5)

This is a real scaffold, not a full implementation: it defines the request
shape, wires up the client structure for Sentinel Hub (the most practical
public API for this — free tier, good docs, covers Sentinel-1/2/3), and —
critically — enforces the spec's restrictions in code, before any network
call is made:

    - No military targeting.
    - No surveillance of private individuals or residences.
    - Public/legally-available imagery sources only.

To actually pull imagery you need a Sentinel Hub account + OAuth
client id/secret (config.py has the slots). Copernicus/NASA Earth Data/
Google Earth Engine/USGS Landsat are alternate sources with the same shape —
swap `_fetch_sentinelhub` for an equivalent fetch function per source.
"""

import re
import time
from dataclasses import dataclass
from typing import Optional

import config


# Keyword-level safety gate. This is a coarse first filter, not a substitute
# for judgment — anything ambiguous should be rejected and escalated to the
# user rather than guessed at.
BLOCKED_PATTERNS = [
    r"\bmilitary\b", r"\bbase\b.*\b(troops|weapons|missile)\b", r"\bstrike\b",
    r"\btarget(ing)?\b.*\b(individual|person|home|house|residence)\b",
    r"\bsurveil(lance)?\b.*\b(person|individual|neighbor|ex[- ]?)\b",
    r"\bhis house\b", r"\bher house\b", r"\btheir house\b", r"\bmy neighbor'?s\b",
]


@dataclass
class SatelliteRequest:
    location_name: str
    latitude: float
    longitude: float
    purpose: str        # e.g. "flood monitoring", "deforestation check"
    date_range: tuple = None    # (start_iso, end_iso)


class SatelliteSafetyError(Exception):
    pass


def _safety_check(req: SatelliteRequest):
    combined = f"{req.location_name} {req.purpose}".lower()
    for pattern in BLOCKED_PATTERNS:
        if re.search(pattern, combined):
            raise SatelliteSafetyError(
                f"Request blocked by satellite-module safety gate (matched: {pattern!r}). "
                "This module only supports public land/environment monitoring — "
                "not individual surveillance or military targeting."
            )
    if not config.SATELLITE_PUBLIC_SOURCES_ONLY:
        raise SatelliteSafetyError("Public-sources-only flag is disabled in config — refusing to proceed.")


class SatelliteModule:
    """Scaffold only. `analyze()` performs the safety check and returns a
    structured plan; it does not make a network call unless you fill in
    `_fetch_sentinelhub` with real credentials."""

    def __init__(self, sentinelhub_client_id: Optional[str] = None,
                 sentinelhub_client_secret: Optional[str] = None):
        self.client_id = sentinelhub_client_id
        self.client_secret = sentinelhub_client_secret

    def _fetch_sentinelhub(self, req: SatelliteRequest) -> dict:
        if not (self.client_id and self.client_secret):
            return {
                "status": "no_credentials",
                "note": "Provide Sentinel Hub OAuth client id/secret to enable real fetches. "
                        "https://www.sentinel-hub.com/ (free tier available).",
            }
        # Real implementation would POST to Sentinel Hub's OAuth token endpoint,
        # then request Process API imagery for req.latitude/longitude + date_range.
        # Left unimplemented deliberately — wire in `requests` + your credentials.
        raise NotImplementedError("Wire in Sentinel Hub Process API calls here.")

    def analyze(self, req: SatelliteRequest) -> dict:
        _safety_check(req)   # raises SatelliteSafetyError if blocked — always runs first
        result = self._fetch_sentinelhub(req)
        return {
            "request": req.__dict__,
            "checked_at": time.time(),
            "result": result,
        }


if __name__ == "__main__":
    sm = SatelliteModule()

    ok_req = SatelliteRequest(
        location_name="Lake Mead, Nevada",
        latitude=36.0, longitude=-114.7,
        purpose="water level / drought monitoring",
    )
    print("Legitimate request:", sm.analyze(ok_req))

    bad_req = SatelliteRequest(
        location_name="my neighbor's house",
        latitude=0.0, longitude=0.0,
        purpose="surveillance of individual",
    )
    try:
        sm.analyze(bad_req)
    except SatelliteSafetyError as e:
        print("Blocked as expected:", e)
