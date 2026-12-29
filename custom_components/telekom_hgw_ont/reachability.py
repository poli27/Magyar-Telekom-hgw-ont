"""One explicitly selected private host, checked without credentials."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from .full_discovery import _positive
from .probe import Evidence, PinChanged, private_ipv4, probe
from .support_log import classify

CHECK_TIMEOUT=12
LOCK_KEY="telekom_hgw_ont.reachability_lock"
_REASONS={"timeout":"HGW-101","refused":"HGW-102","unreachable":"HGW-103",
          "connection":"HGW-104","tls":"HGW-105","certificate_changed":"HGW-106",
          "conflict":"HGW-108","invalid":"HGW-110","unknown":"HGW-111",
          "responded":"HGW-116","busy":"HGW-112"}


@dataclass(frozen=True)
class CheckResult:
    status:str
    evidence:Evidence|None=None

    @property
    def code(self):
        return _REASONS.get(self.status,"HGW-000" if self.status=="found" else "HGW-111")


def _safe_failure(reason):
    return reason if reason in ("timeout","refused","unreachable","connection","tls","certificate_changed") else "unknown"


async def check_host(hass,host):
    """Same bounded public-only HTTP/HTTPS probe as quick search; no authentication."""
    if not private_ipv4(host):
        return CheckResult("invalid")
    # Explicit, one at a time; don't spawn parallel probes from multiple forms.
    lock=hass.data.setdefault(LOCK_KEY,asyncio.Lock())
    if lock.locked():
        return CheckResult("busy")
    async with lock:
        try:
            evidence=await asyncio.wait_for(hass.async_add_executor_job(probe,host),timeout=CHECK_TIMEOUT)
        except asyncio.TimeoutError:
            return CheckResult("timeout")
        except PinChanged:
            return CheckResult("certificate_changed")
        except Exception as err:
            return CheckResult(_safe_failure(classify(err)))
        if not isinstance(evidence,Evidence):
            return CheckResult("unknown")
        if evidence.conflict:
            return CheckResult("conflict")
        if _positive(evidence):
            return CheckResult("found",evidence)
        # Native model evidence without a valid certificate is not safe for a
        # subsequent credentialed TLS login. Do not claim a supported device.
        if evidence.model or evidence.srp:
            return CheckResult("unknown")
        if evidence.responded is True:
            # At least one public HTTP(S) response was observed. It need not
            # have status 200, and this does not prove that it is a modem.
            return CheckResult("responded")
        return CheckResult(_safe_failure(evidence.failure))
