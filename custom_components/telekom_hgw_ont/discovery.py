"""User-initiated discovery on a small set of network-derived local endpoints."""
from __future__ import annotations

import asyncio
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
import struct

from .probe import Evidence, private_ipv4, probe

# Native factory defaults plus the user-confirmed .254 bridge/PPPoE management candidates.
DEFAULTS = ("192.168.0.1", "192.168.1.1", "192.168.100.1", "192.168.0.254", "192.168.1.254")
MAX_TARGETS = 6
PROBE_TIMEOUT = 12


def local_routes(path="/proc/net/route"):
    """Read kernel route metadata if present (HA OS/Linux/Container).

    No shell, DNS, interface modification or network traffic. Non-Linux
    platforms or inaccessible procfs simply have no gateway hint.
    """
    gateways = []
    try:
        with Path(path).open("r", encoding="ascii") as f:
            for n, line in enumerate(f):
                if n >= 128:
                    break
                parts = line.split()
                if len(parts) < 11 or parts[1] != "00000000" or parts[7] != "00000000":
                    continue
                try:
                    if int(parts[3], 16) & 3 != 3:
                        continue
                    gateway = str(IPv4Address(struct.pack("<I", int(parts[2], 16))))
                    metric = int(parts[6])
                except (ValueError, struct.error):
                    continue
                if private_ipv4(gateway):
                    gateways.append((metric, parts[0], gateway))
    except (OSError, UnicodeError):
        return []
    return [(iface, host) for _, iface, host in sorted(gateways)]


def candidate_hosts(adapters, routes=(), excluded=()):
    """Return <=6 private unicast candidates; never iterate a subnet.

    HA enabled network interface metadata bounds local defaults and verifies
    kernel gateway hints. The documented cable bridge address is additionally
    useful through a private, on-link default gateway, including GPON passthrough/bridge.
    """
    networks = []
    own = set()
    for adapter in adapters:
        if not isinstance(adapter, dict):
            continue
        for config in adapter.get("ipv4", ()):
            if not isinstance(config, dict):
                continue
            try:
                addr = config["address"]
                prefix = config["network_prefix"]
                if not private_ipv4(addr) or type(prefix) is not int or not 1 <= prefix <= 32:
                    continue
                intf = IPv4Interface(f"{addr}/{prefix}")
            except (KeyError, ValueError, TypeError):
                continue
            own.add(str(intf.ip))
            if adapter.get("enabled") is True:
                networks.append((adapter.get("name"), intf.network))

    rejected = own | set(excluded)
    result = []
    def on_link(host, iface=None):
        address = IPv4Address(host)
        return any((iface is None or iface == name) and address in subnet
                   and (subnet.prefixlen >= 31 or address not in (subnet.network_address, subnet.broadcast_address))
                   for name, subnet in networks)

    def add(host):
        if private_ipv4(host) and host not in rejected and host not in result and len(result) < MAX_TARGETS:
            result.append(host)

    # Gateway info is accepted only from one of HA's enabled on-link IPv4
    # adapters, not disconnected, public or unrelated Docker interfaces.
    private_gateway = False
    for interface, host in routes:
        if private_ipv4(host) and host not in own and on_link(host, interface):
            private_gateway = True
            add(host)
            break
    for host in DEFAULTS:
        if on_link(host):
            add(host)
    # A separate router can be HA's default gateway while a bridge/passthrough
    # modem has its own management IP. Try only the known supported management addresses
    # through an on-link private gateway, without changing routes or settings.
    if private_gateway:
        for host in DEFAULTS:
            address = IPv4Address(host)
            if any(address in subnet for _, subnet in networks) and not on_link(host):
                continue  # never probe a subnet network/broadcast address
            add(host)
    return tuple(result)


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
    targets = candidate_hosts(adapters, routes, excluded)
    if not targets:
        return {}

    async def check(host):
        try:
            evidence = await hass.async_add_executor_job(probe, host)
            if isinstance(evidence, Evidence) and not evidence.conflict and (evidence.model or evidence.srp):
                return host, evidence
        except Exception:
            pass
        return host, None

    tasks = [asyncio.create_task(check(host)) for host in targets]
    try:
        done, pending = await asyncio.wait(tasks, timeout=PROBE_TIMEOUT)
        results = dict(task.result() for task in done)
        return {host: results[host] for host in targets if results.get(host) is not None}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
