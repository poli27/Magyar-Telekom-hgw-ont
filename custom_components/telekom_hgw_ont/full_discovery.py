"""One explicit, bounded scan of a directly attached RFC1918 subnet.

No credentials, DNS, shell, broadcast requests, arbitrary ports, writes, or
ongoing discovery. The separate quick search is unchanged.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
import socket
import re
from threading import BoundedSemaphore
from time import monotonic

from .probe import LOCAL, Evidence, private_ipv4, probe
from .registry import MODELS, SRP, HTTP
from .network_routes import local_routes

WORKERS = 8
FULL_SCAN_TIMEOUT = 60
CONNECT_TIMEOUT = 0.30
HOST_PROBE_TIMEOUT = 6
MAX_HOSTS = 254
LOCK_KEY = "telekom_hgw_ont.full_discovery_lock"
_SOCKET_SLOTS = BoundedSemaphore(WORKERS)


@dataclass(frozen=True)
class LocalSubnet:
    network: IPv4Network
    source: str
    adapter: str
    original: IPv4Network

    @property
    def label(self):
        return f"{self.network} ({self.adapter})" + (
            f" ({self.original})" if self.original != self.network else "")


@dataclass
class ScanResult:
    matches: dict[str, Evidence]
    checked: int = 0
    total: int = 0
    status: str = "complete"


def _interfaces(adapters, *, enabled_only=False):
    if not isinstance(adapters,(list,tuple)):
        return
    for adapter in adapters[:128]:
        if not isinstance(adapter,dict) or enabled_only and adapter.get("enabled") is not True:
            continue
        name=adapter.get("name")
        if not isinstance(name,str) or not name or len(name)>80:
            continue
        addresses=adapter.get("ipv4",())
        if not isinstance(addresses,(list,tuple)):
            continue
        for config in addresses[:32]:
            if not isinstance(config,dict):
                continue
            host=config.get("address")
            prefix=config.get("network_prefix")
            if not private_ipv4(host) or type(prefix) is not int or not 1<=prefix<=32:
                continue
            try:
                intf=IPv4Interface(f"{host}/{prefix}")
            except ValueError:
                continue
            yield name,intf


def local_subnets(adapters):
    """Offer only connected subnets, slicing larger networks around HA's IP."""
    result={}
    ambiguous=set()
    enabled=list(_interfaces(adapters,enabled_only=True))
    for name,intf in enabled:
        original=intf.network
        if original.prefixlen>30 or not any(original.subnet_of(private) for private in LOCAL):
            continue
        if intf.ip in (original.network_address,original.broadcast_address):
            continue
        network=original if original.prefixlen>=24 else IPv4Network(f"{intf.ip}/24",strict=False)
        # If HA is on .0/.255 of a larger subnet, leave it out as usual;
        # the slice excludes these addresses from targets.
        key=str(network)
        if any(other!=name and network.overlaps(other_intf.network) for other,other_intf in enabled):
            ambiguous.add(key)
            continue
        candidate=LocalSubnet(network,str(intf.ip),name,original)
        if key in result:
            if result[key].adapter!=name:
                ambiguous.add(key)
            continue
        result[key]=candidate
    # Any overlapping range on distinct enabled adapters is not safe to guess.
    return {key:value for key,value in result.items() if key not in ambiguous}


def scoped_targets(adapters, subnet, excluded=(), routes=()):
    """Revalidate exact selected subnet against fresh metadata, no free-form input."""
    if not isinstance(subnet,str):
        return None,()
    selected=local_subnets(adapters).get(subnet)
    if selected is None or selected.network.prefixlen<24 or selected.network.num_addresses>256:
        return None,()
    own={str(intf.ip) for _,intf in _interfaces(adapters)}
    rejected=own|set(excluded)
    hosts=tuple(str(addr) for addr in selected.network.hosts()
                if private_ipv4(str(addr)) and str(addr) not in rejected)
    # Prioritize only gateway candidates already in this exact selected scope.
    gateways=[]
    for route in routes:
        if not isinstance(route,(tuple,list)) or len(route)!=2:continue
        name,host=route
        if name==selected.adapter and host in hosts and host not in gateways:
            gateways.append(host)
    return selected,tuple(gateways)+tuple(h for h in hosts if h not in gateways)[:MAX_HOSTS-len(gateways)]


async def adapters(hass):
    try:
        from homeassistant.components import network
        value=await asyncio.wait_for(network.async_get_adapters(hass),timeout=3)
    except Exception:
        return []
    return value if isinstance(value,(list,tuple)) else []


async def available_subnets(hass):
    return local_subnets(await adapters(hass))


def _reachable(host, source, deadline):
    """Short source-bound TCP connects on the two native management ports only."""
    ports=[]
    if not private_ipv4(host) or not private_ipv4(source):
        return ()
    for port in (443,80):
        budget=min(CONNECT_TIMEOUT,deadline-monotonic())
        if budget<=0:break
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as conn:
                conn.settimeout(budget)
                conn.bind((source,0))
                conn.connect((host,port))
                ports.append(port)
        except OSError:
            continue
    return tuple(ports)


def _positive(evidence):
    return (isinstance(evidence,Evidence) and not evidence.conflict
            and type(evidence.srp) is bool
            and (evidence.model in MODELS or evidence.srp and evidence.model is None)
            and (not evidence.srp or evidence.model is None or evidence.model in SRP)
            and (evidence.model in HTTP or isinstance(evidence.fingerprint,str)
                 and re.fullmatch(r"[0-9a-f]{64}",evidence.fingerprint) is not None))


def _check_host(host, selected, deadline):
    """Blocking helper, never starts a new network call after its deadline."""
    if (not isinstance(selected,LocalSubnet) or selected.network.prefixlen<24
            or not private_ipv4(host) or IPv4Address(host) not in selected.network
            or host in (str(selected.network.network_address),str(selected.network.broadcast_address),selected.source)
            or not private_ipv4(selected.source) or IPv4Address(selected.source) not in selected.original
            or not selected.network.subnet_of(selected.original)
            or not any(selected.original.subnet_of(private) for private in LOCAL)
            or monotonic()>=deadline):
        return None
    # A previous timed-out executor helper can still finish its last bounded
    # socket call; keep the physical concurrency limit across scan boundaries.
    wait=max(0,min(2,deadline-monotonic()))
    if not _SOCKET_SLOTS.acquire(timeout=wait):
        return None
    try:
        if monotonic()>=deadline:return None
        ports=_reachable(host,selected.source,deadline)
        if not ports or monotonic()>=deadline:
            return None
        try:
            evidence=probe(host,source_address=selected.source,ports=ports,
                           deadline=min(deadline,monotonic()+HOST_PROBE_TIMEOUT))
        except Exception:
            return None
        return evidence if _positive(evidence) else None
    finally:
        _SOCKET_SLOTS.release()


async def full_scan(hass, subnet, excluded=(), progress=None, expected=None):
    """At most one scan per HA, eight workers, one selected local /24 or smaller."""
    lock=hass.data.setdefault(LOCK_KEY,asyncio.Lock())
    if lock.locked():
        return ScanResult({},status="busy")
    async with lock:
        metadata=await adapters(hass)
        try:
            routes=await asyncio.wait_for(hass.async_add_executor_job(local_routes),timeout=2)
        except Exception:
            routes=[]
        selected,hosts=scoped_targets(metadata,subnet,excluded,routes)
        if selected is None or expected is not None and selected!=expected:
            return ScanResult({},status="invalid")
        result=ScanResult({},total=len(hosts))
        if not hosts:return result
        deadline=monotonic()+FULL_SCAN_TIMEOUT
        targets=iter(hosts)
        last_percent=-5

        async def worker():
            nonlocal last_percent
            while monotonic()<deadline:
                host=next(targets,None)
                if host is None:return
                try:
                    evidence=await hass.async_add_executor_job(_check_host,host,selected,deadline)
                except Exception:
                    evidence=None
                if _positive(evidence):
                    result.matches[host]=evidence
                result.checked+=1
                percent=int(100*result.checked/result.total)
                if progress and (percent-last_percent>=5 or result.checked==result.total):
                    last_percent=percent
                    try:progress(result.checked/result.total)
                    except Exception:pass

        tasks=[asyncio.create_task(worker()) for _ in range(min(WORKERS,len(hosts)))]
        try:
            _,pending=await asyncio.wait(tasks,timeout=FULL_SCAN_TIMEOUT)
            if pending or result.checked<result.total:
                result.status="timeout"
        finally:
            # At most eight already-running socket helpers may finish within
            # their deadline. Never enqueue remaining targets after timeout.
            for task in tasks:
                if not task.done():task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
        result.matches={host:result.matches[host] for host in hosts if host in result.matches}
        return result
