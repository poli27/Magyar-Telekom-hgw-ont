"""User-initiated discovery on a small set of network-derived local endpoints."""
from __future__ import annotations

import asyncio
from ipaddress import IPv4Address
from functools import partial

from .probe import LOCAL, private_ipv4, probe
from .full_discovery import _interfaces, _positive
from .network_routes import local_routes

# Native factory defaults plus the user-confirmed .254 bridge/PPPoE management candidates.
DEFAULTS = ("192.168.0.1", "192.168.1.1", "192.168.100.1", "192.168.0.254", "192.168.1.254")
MAX_TARGETS = 6
PROBE_TIMEOUT = 12


def candidate_bindings(adapters, routes=(), excluded=()):
    """Ordered private targets paired with exactly one unambiguous source IP.

    Never iterate a subnet. Off-link documented defaults require an on-link
    private gateway on a unique enabled interface with a unique source.
    """
    own={str(intf.ip) for _,intf in _interfaces(adapters)}
    networks=list(_interfaces(adapters,enabled_only=True))
    rejected=own|set(excluded)
    results={}

    def containing(host):
        address=IPv4Address(host)
        return [(name,intf) for name,intf in networks if address in intf.network]

    def source_for(host, interface=None):
        address=IPv4Address(host)
        matches=containing(host)
        # Do not let a route hint break an ambiguous overlapping subnet tie.
        if len({name for name,_ in matches})!=1:
            return None
        valid={(name,str(intf.ip)) for name,intf in matches
               if (interface is None or interface==name)
               and any(intf.network.subnet_of(private) for private in LOCAL)
               and (intf.network.prefixlen>=31 or intf.ip not in
                    (intf.network.network_address,intf.network.broadcast_address))
               and (intf.network.prefixlen>=31 or address not in
                    (intf.network.network_address,intf.network.broadcast_address))}
        if len(valid)!=1:return None
        name,source=next(iter(valid))
        # Source IP must not belong to another enabled interface either.
        if len({n for n,_ in containing(source)})!=1:return None
        return source

    def add(host,source):
        if (source and private_ipv4(host) and host not in rejected
                and host not in results and len(results)<MAX_TARGETS):
            results[host]=source

    gateway_source=None
    for route in routes:
        if not isinstance(route,(tuple,list)) or len(route)!=2:continue
        interface,host=route
        if not private_ipv4(host) or host in own:continue
        source=source_for(host,interface)
        if source:
            gateway_source=source
            add(host,source)
            break
    for host in DEFAULTS:
        add(host,source_for(host))
    if gateway_source:
        for host in DEFAULTS:
            # Never reroute a locally ambiguous or non-unicast target.
            if not containing(host):add(host,gateway_source)
    return results


def candidate_hosts(adapters, routes=(), excluded=()):
    """Compatibility view of the bounded, source-bound candidate plan."""
    return tuple(candidate_bindings(adapters,routes,excluded))


async def discover(hass, excluded=()):
    """Return confirmed public model hints only. No credential requests."""
    try:
        # Official HA network adapter metadata; fallback manual if unavailable.
        from homeassistant.components import network
        adapters = await asyncio.wait_for(network.async_get_adapters(hass), timeout=3)
    except (ImportError, AttributeError, asyncio.TimeoutError):
        return {}
    except Exception:
        return {}
    try:
        routes = await asyncio.wait_for(hass.async_add_executor_job(local_routes), timeout=2)
    except Exception:
        routes = []
    targets = candidate_bindings(adapters, routes, excluded)
    if not targets:
        return {}

    async def check(host, source):
        try:
            evidence = await hass.async_add_executor_job(partial(probe, host, source_address=source))
            if _positive(evidence):
                return host, evidence
        except Exception:
            pass
        return host, None

    tasks = [asyncio.create_task(check(host, source)) for host,source in targets.items()]
    try:
        done, pending = await asyncio.wait(tasks, timeout=PROBE_TIMEOUT)
        results = dict(task.result() for task in done)
        return {host: results[host] for host in targets if results.get(host) is not None}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
