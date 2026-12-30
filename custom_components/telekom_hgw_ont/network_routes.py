"""Read-only private default route hints."""
from ipaddress import IPv4Address
from pathlib import Path
import struct
from .probe import private_ipv4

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
