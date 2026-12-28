"""Credential-free TLS peer discovery for the explicitly selected LAN modem."""
from __future__ import annotations

import hashlib
import re
import socket
import ssl

from .network_data import valid_local_host

TLS_PORT = 443
TLS_TIMEOUT = 5


class FingerprintDiscoveryError(Exception):
    """Sanitized failure; do not reveal SSL/socket internals."""


def normalize_fingerprint(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    fingerprint = value.replace(":", "").replace(" ", "").strip().lower()
    return fingerprint if re.fullmatch(r"[a-f0-9]{64}", fingerprint) else None


def discover_fingerprint(host: str) -> str:
    """Only TLS handshake on an explicit RFC1918 IPv4:443; no app requests."""
    if not valid_local_host(host):
        raise FingerprintDiscoveryError("Invalid local modem address")
    # Discovery cannot authenticate a self-signed modem certificate. It only
    # retrieves the peer cert to display to the operator; no credentials or
    # HTTP data pass through this socket. The real client still pins SHA-256.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, TLS_PORT), timeout=TLS_TIMEOUT) as raw:
            raw.settimeout(TLS_TIMEOUT)
            with context.wrap_socket(raw, server_hostname=host) as peer:
                cert = peer.getpeercert(binary_form=True)
                if not cert:
                    raise FingerprintDiscoveryError("Peer did not send a certificate")
                return hashlib.sha256(cert).hexdigest()
    except (OSError, ValueError, ssl.SSLError):
        raise FingerprintDiscoveryError("Could not retrieve local modem certificate") from None
