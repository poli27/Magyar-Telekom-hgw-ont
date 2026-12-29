"""Async client for the XMO JSON API of the Sagemcom F@st 3896 cable modem.

Protocol (as implemented by the modem's own web UI, ``gui-api.js``):

* ``POST http://<host>/cgi/json-req`` with a form field ``req=<JSON>``.
* ``hash_pass = sha512(password)`` (the UI uses an empty salt).
* ``ha1 = sha512(user:nonce:hash_pass)`` (the nonce is empty for ``logIn``).
* ``auth-key = sha512(ha1:request_id:cnonce:JSON:/cgi/json-req)``.

Each read opens a session, reads and logs out, the same way the web UI does.
This module has no Home Assistant dependency so it can be tested on its own.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import aiohttp

ENDPOINT = "/cgi/json-req"
UINT_MAX = 4294967295
LOG_XPATH = "Device/DeviceInfo/VendorLogFiles/VendorLogFile[@uid=1]"

# Error descriptions that mean "wrong user or password".
_AUTH_ERRORS = ("XMO_AUTHENTICATION_ERR", "XMO_ACCESS_RESTRICTION_ERR", "XMO_LOGIN_RETRY_ERR")


def _sha512(value: str) -> str:
    return hashlib.sha512(value.encode()).hexdigest()


class SagemcomError(Exception):
    """Generic error returned by the modem."""


class SagemcomAuthError(SagemcomError):
    """The modem rejected the user name or password."""


class SagemcomConnectionError(SagemcomError):
    """The modem could not be reached."""


class SagemcomCertificateError(SagemcomConnectionError):
    """Pinned local TLS could not be verified."""


class SagemcomTimeoutError(SagemcomConnectionError):
    """Native connection timed out."""


class SagemcomRefusedError(SagemcomConnectionError):
    """Native connection refused."""


class SagemcomUnreachableError(SagemcomConnectionError):
    """Native local peer unreachable."""


class Fast3896Client:
    """Minimal XMO client. All public methods are serialised by a lock, because
    the modem keeps one nonce per session and requests must not interleave."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        timeout: float = 15,
        worker: bool = False,
        fingerprint: str = "",
        expected_id: str | None = None,
    ) -> None:
        self._session = session
        self._worker = worker
        self._expected_id = expected_id
        self._host = host
        self._url = f"https://{host}{ENDPOINT}"
        # Telekom local certificate verified from two local clients.
        self._fingerprint = fingerprint.replace(":", "").replace(" ", "").lower()
        if len(self._fingerprint) != 64 or any(c not in "0123456789abcdef" for c in self._fingerprint):
            raise SagemcomError("A verified SHA-256 modem certificate fingerprint is required")
        self._tls = aiohttp.Fingerprint(bytes.fromhex(self._fingerprint))
        self._username = username
        self._password = password
        self._hash_pass = _sha512(password)
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session_id = 0
        self._auth_token = ""
        self._nonce = ""
        self._request_id = 0
        self._lock = asyncio.Lock()

    async def _run_worker(self, operation: str, read_event_log: bool = False, *, band=None, enabled=None, profile_field=None, profile_value=None) -> Any:
        async with self._lock:
            return await self._run_worker_unlocked(operation, read_event_log, band=band, enabled=enabled, profile_field=profile_field, profile_value=profile_value)

    async def _run_worker_unlocked(self, operation: str, read_event_log: bool = False, *, band=None, enabled=None, profile_field=None, profile_value=None) -> Any:
        """Run the exact local API client in the separately verified Core subprocess."""
        from .network_data import valid_local_host
        if not valid_local_host(self._host):
            raise SagemcomConnectionError("Unsupported modem address")
        payload = json.dumps({
            "operation": operation, "host": self._host,
            "username": self._username, "password": self._password,
            "read_event_log": read_event_log, "fingerprint": self._fingerprint,
            "expected_id": self._expected_id,
            "band": band, "enabled": enabled,
            "profile_field": profile_field, "profile_value": profile_value,
        }).encode()
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(Path(__file__).with_name("worker.py")),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(payload), timeout=80)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise
        if proc.returncode != 0:
            raise SagemcomConnectionError("Local modem worker failed")
        try:
            response = json.loads(stdout)
        except ValueError as err:
            raise SagemcomConnectionError("Invalid local modem worker response") from err
        if "error" in response:
            klass = {
                "SagemcomAuthError": SagemcomAuthError,
                "SagemcomConnectionError": SagemcomConnectionError,
                "SagemcomCertificateError": SagemcomCertificateError,
                "SagemcomTimeoutError": SagemcomTimeoutError,
                "SagemcomRefusedError": SagemcomRefusedError,
                "SagemcomUnreachableError": SagemcomUnreachableError,
            }.get(response["error"], SagemcomError)
            raise klass(response.get("message", "Unknown modem error"))
        return response["result"]

    @property
    def host(self) -> str:
        return self._host

    # ------------------------------------------------------------------ low level
    async def _post(self, actions: list[dict[str, Any]], priority: bool = False) -> list:
        cnonce = random.randint(0, UINT_MAX)
        ha1 = _sha512(f"{self._username}:{self._nonce}:{self._hash_pass}")
        auth_key = self._auth_token or _sha512(f"{ha1}:{self._request_id}:{cnonce}:JSON:{ENDPOINT}")
        payload = {
            "request": {
                "id": self._request_id,
                "session-id": self._session_id,
                "priority": priority,
                "actions": actions,
                "cnonce": cnonce,
                "auth-key": auth_key,
            }
        }
        self._request_id += 1
        try:
            async with aiohttp.ClientSession(timeout=self._timeout, trust_env=False) as local_session, local_session.post(
                self._url,
                data={"req": json.dumps(payload, separators=(",", ":"))},
                headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest", "Origin": f"https://{self._host}", "Referer": f"https://{self._host}/2.0/gui/"},
                ssl=self._tls,
                allow_redirects=False,
                timeout=self._timeout,
            ) as resp:
                resp.raise_for_status()
                text = await resp.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SagemcomConnectionError(f"{type(err).__name__}: {err}") from err
        try:
            data = json.loads(text)
        except ValueError as err:
            raise SagemcomError("invalid JSON reply") from err

        reply = data.get("reply", {})
        token = (reply.get("auth") or {}).get("token")
        if token and any(action.get("method") == "logIn" for action in actions):
            self._auth_token = token
        desc = reply.get("error", {}).get("description", "")
        if desc not in ("XMO_REQUEST_NO_ERR", ""):
            acts = reply.get("actions") or []
            detail = acts[0].get("error", {}).get("description", "") if acts else ""
            full = f"{desc}/{detail}" if detail else desc
            if any(code in full for code in _AUTH_ERRORS):
                raise SagemcomAuthError(full)
            raise SagemcomError(full)
        acts = reply.get("actions", [])
        for act in acts:
            detail = act.get("error", {}).get("description", "")
            if any(code in detail for code in _AUTH_ERRORS):
                raise SagemcomAuthError(detail)
        return acts

    async def _login(self) -> None:
        self._session_id = 0
        self._auth_token = ""
        self._nonce = ""
        self._request_id = 0
        actions = [
            {
                "id": 0,
                "method": "logIn",
                "parameters": {
                    "user": self._username,
                    "persistent": "true",
                    "session-options": {
                        "nss": [{"name": "gtw", "uri": "http://sagemcom.com/gateway-data"}],
                        "language": "ident",
                        "context-flags": {"get-content-name": True, "local-time": True},
                        "capability-depth": 2,
                        "capability-flags": {
                            "name": True,
                            "default-value": False,
                            "restriction": True,
                            "description": False,
                        },
                        "time-format": "ISO_8601",
                        "jwt-auth": "true",
                        "write-only-string": "_XMO_WRITE_ONLY_",
                        "undefined-write-only-string": "_XMO_UNDEFINED_WRITE_ONLY_",
                    },
                },
            }
        ]
        acts = await self._post(actions, priority=True)
        try:
            params = acts[0]["callbacks"][0]["parameters"]
            self._session_id = params["id"]
            self._nonce = params.get("nonce", "")
        except (IndexError, KeyError, TypeError) as err:
            raise SagemcomError("unexpected logIn reply") from err

    async def _logout(self) -> None:
        try:
            await self._post([{"id": 0, "method": "logOut"}])
        except SagemcomError:
            pass
        self._session_id = 0
        self._auth_token = ""
        self._nonce = ""

    async def _get_values(self, xpaths: list[str]) -> dict[str, Any]:
        """Read several xpaths in one request. If any xpath is unknown the whole
        request fails (XMO_REQUEST_ACTION_ERR), so only batch known paths."""
        actions = [
            {"id": i, "method": "getValue", "xpath": x, "options": {}}
            for i, x in enumerate(xpaths)
        ]
        acts = await self._post(actions)
        out: dict[str, Any] = {}
        for act in acts:
            try:
                xpath = xpaths[int(act["id"])]
            except (KeyError, ValueError, TypeError, IndexError):
                continue
            cbs = act.get("callbacks") or []
            if cbs and "parameters" in cbs[0]:
                out[xpath] = cbs[0]["parameters"].get("value")
        return out

    async def _get_optional(self, xpath: str) -> Any:
        try:
            return (await self._get_values([xpath])).get(xpath)
        except SagemcomAuthError:
            raise
        except SagemcomError:
            return None

    async def _get_verified_optional(self,xpath):
        """Mode/radio evidence requires an exact positively acknowledged XMO read."""
        try:
            acts=await self._post([{"id":0,"method":"getValue","xpath":xpath,"options":{}}])
        except SagemcomAuthError:
            raise
        except SagemcomError:
            return None
        try:
            if len(acts)!=1 or str(acts[0]["id"])!="0" or acts[0]["error"]["description"]!="XMO_NO_ERR":
                return None
            return acts[0]["callbacks"][0]["parameters"].get("value")
        except (KeyError,IndexError,TypeError,AttributeError):
            return None

    async def _read_network_mode(self):
        from network_data import NETWORK_PATHS
        return (await self._get_verified_optional(NETWORK_PATHS["bridge_mode"]),
                await self._get_verified_optional(NETWORK_PATHS["bridge_profile"]))

    async def _rpc(self, xpath: str, method: str, parameters: dict | None = None) -> dict:
        acts = await self._post(
            [{"id": 0, "method": method, "xpath": xpath, "parameters": parameters or {}}]
        )
        cbs = acts[0].get("callbacks") if acts else None
        if not cbs:
            raise SagemcomError(f"{method}: no callback")
        return cbs[0].get("parameters", {}) or {}

    async def _fetch_event_log(self) -> str:
        """The event log is downloaded from a URL returned by an RPC. The download
        needs HTTP Basic auth with the modem credentials (the session cookie is not
        accepted)."""
        uri = (await self._rpc(LOG_XPATH, "getVendorLogDownloadURI", {"FileName": "logFile"})).get("uri")
        if not uri:
            raise SagemcomError("empty log URI")
        parts = urlsplit(uri)
        if parts.scheme not in ("", "http", "https") or (
            parts.netloc and (
                parts.hostname != self._host or parts.username or parts.password
                or parts.port not in (None, 80, 443)
            )
        ):
            raise SagemcomError("event log URI outside the local modem")
        url = urlunsplit(("https", self._host, "/" + parts.path.lstrip("/"), parts.query, ""))
        try:
            async with aiohttp.ClientSession(timeout=self._timeout, trust_env=False) as local_session, local_session.get(
                url,
                auth=aiohttp.BasicAuth(self._username, self._password),
                ssl=self._tls,
                allow_redirects=False,
                timeout=self._timeout,
            ) as resp:
                resp.raise_for_status()
                return await resp.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise SagemcomConnectionError(f"log download: {err}") from err

    # ------------------------------------------------------------------ public API
    async def async_get_device_info(self) -> dict[str, Any]:
        """Login, read static device information, logout. Used by the config flow."""
        if not self._worker:
            return await self._run_worker("device_info")
        async with self._lock:
            await self._login()
            try:
                info = await self._get_values(["Device/DeviceInfo/ModelName"])
                for xpath in (
                    "Device/DeviceInfo/Manufacturer",
                    "Device/DeviceInfo/ModelNumber",
                    "Device/DeviceInfo/SerialNumber",
                    "Device/DeviceInfo/HardwareVersion",
                    "Device/DeviceInfo/SoftwareVersion",
                    "Device/DeviceInfo/MACAddress",
                ):
                    value = await self._get_optional(xpath)
                    if value is not None:
                        info[xpath] = value
                return {k.rsplit("/", 1)[-1]: v for k, v in info.items()}
            finally:
                await self._logout()

    async def async_poll(self, read_event_log: bool = True) -> dict[str, Any]:
        """Login, read status, signal, counters and (optionally) the event log, logout.

        Returns a dict with the raw values keyed by xpath plus ``ethernet`` and
        ``event_log`` (text or None)."""
        if not self._worker:
            return await self._run_worker("poll", read_event_log)
        async with self._lock:
            await self._login()
            try:
                raw = await self._get_values(
                    [
                        "Device/Docsis/CableModem/Status",
                        "Device/Docsis/CableModem/ServerBootState",
                        "Device/Docsis/CableModem/Downstreams",
                        "Device/Docsis/CableModem/Upstreams",
                        "Device/DeviceInfo/UpTime",
                        "Device/DeviceInfo/RebootCount",
                        "Device/DeviceInfo/SoftwareVersion",
                        "Device/WatchDog/LastRebootCause",
                        "Device/WatchDog/LastRebootSource",
                    ]
                )
                raw["Device/DeviceInfo/MemoryStatus"] = await self._get_optional(
                    "Device/DeviceInfo/MemoryStatus"
                )
                raw["ethernet"] = await self._get_optional("Device/Ethernet/Interfaces")
                # Standard TR-181 power telemetry is optional and may be absent.
                raw["power_status"] = await self._get_optional("Device/DeviceInfo/PowerStatus")
                raw["temperature_status"] = await self._get_optional("Device/DeviceInfo/TemperatureStatus")
                from network_data import NETWORK_PATHS, MODE_STATUS_KEYS, router_mode
                # New mode/status leaves remain separate optional calls; an
                # unsupported firmware field must not abort the DOCSIS poll.
                legacy,profile=await self._read_network_mode()
                raw[NETWORK_PATHS["bridge_mode"]]=legacy
                raw[NETWORK_PATHS["bridge_profile"]]=profile
                for field in ("wifi24_status","wifi5_status"):
                    raw[NETWORK_PATHS[field]]=await self._get_verified_optional(NETWORK_PATHS[field])
                try:
                    for group in ("cm", "wan", "wifi"):
                        paths = [path for key, path in NETWORK_PATHS.items()
                                 if key not in MODE_STATUS_KEYS and ((group == "cm" and not key.startswith(("wan_", "wifi")))
                                 or (group == "wan" and key.startswith("wan_"))
                                 or (group == "wifi" and key.startswith("wifi")))]
                        try:
                            raw.update(await self._get_values(paths))
                        except SagemcomError:
                            continue
                except SagemcomError:
                    pass
                if not raw.get(NETWORK_PATHS["cm_mac"]):
                    raw[NETWORK_PATHS["cm_mac"]] = await self._get_optional("Device/Docsis/Interfaces/Interface[Alias=\"CM\"]/MACAddress")
                # Optional router-mode NAT snapshot, in the existing authenticated poll.
                raw["nat"] = None
                try:
                    if __package__:
                        from .nat_data import read_nat_snapshot
                    else:
                        from nat_data import read_nat_snapshot
                    raw["nat"] = await read_nat_snapshot(
                        self._get_optional, legacy, profile)
                except SagemcomError:
                    pass
                # Additional routed-only controls; preserve existing bridge polling.
                raw["routed_controls"] = None
                if raw.get("nat") is not None:
                    try:
                        from routed_control import read_snapshot
                        raw["routed_controls"] = await read_snapshot(self)
                    except SagemcomError:
                        pass
                # Router mode only: verified native host list, in the same
                # authenticated worker poll. Never propagate raw host objects.
                raw["client_list_status"]="unavailable"
                try:
                    if router_mode(legacy,profile):
                        if __package__:
                            from .clients import parse_clients
                        else:
                            from clients import parse_clients
                        clients=parse_clients(await self._get_optional("Device/Hosts/Hosts"))
                        raw["client_list_status"]="available"
                        raw["connected_clients"]=clients
                        raw["connected_clients_count"]=sum(row["online"] is True for row in clients)
                except SagemcomAuthError:raise
                except (SagemcomError,ValueError):pass
                raw["event_log"] = None
                raw["event_log_error"] = None
                if read_event_log:
                    try:
                        raw["event_log"] = await self._fetch_event_log()
                    except SagemcomAuthError:
                        raise
                    except SagemcomError as err:
                        raw["event_log_error"] = "Modem event log unavailable"
                return raw
            finally:
                await self._logout()

    async def async_reboot(self) -> None:
        """One explicit software restart, through the pinned local transport."""
        if not self._worker:
            return await self._run_worker("reboot")
        async with self._lock:
            await self._login()
            try:
                acts = await self._post(
                    [{"id": 0, "method": "reboot", "xpath": "Device", "parameters": {"source": "GUI"}}]
                )
            except SagemcomConnectionError as err:
                # The command might already have reached the modem. Never retry.
                self._session_id = 0
                self._auth_token = ""
                self._nonce = ""
                raise SagemcomError(
                    "Az újraindítás nem igazolható. A modem már újraindulhatott; várj néhány percet, ne ismételd meg."
                ) from err
            except SagemcomError:
                await self._logout()
                raise
            if not acts or acts[0].get("error", {}).get("description") not in ("", "XMO_NO_ERR"):
                await self._logout()
                raise SagemcomError("A modem nem igazolta az újraindítási parancsot.")
            self._session_id = 0
            self._auth_token = ""
            self._nonce = ""

    async def async_factory_reset(self, confirmed=False):
        """One explicitly confirmed, firmware-guarded factory reset. No retry."""
        if confirmed is not True:
            return "not_confirmed"
        if not self._worker:
            try:
                return await self._run_worker("factory_reset", enabled=True)
            except Exception:
                return "uncertain"
        async with self._lock:
            submitted = False
            try:
                await self._login()
                model = await self._get_optional("Device/DeviceInfo/ModelName")
                number = await self._get_optional("Device/DeviceInfo/ModelNumber")
                firmware = await self._get_optional("Device/DeviceInfo/SoftwareVersion")
                if "3896" not in f"{model} {number}" or not str(firmware).upper().startswith("FAST3896_MAGYAR"):
                    return "unsupported"
                submitted = True
                acts = await self._post([{"id": 0, "method": "reinitialize", "xpath": "Device",
                                          "parameters": {"RestoreMode": "FACTORY"}}])
                return "acknowledged" if acts and acts[0].get("error", {}).get("description") == "XMO_NO_ERR" else "uncertain"
            except Exception:
                return "uncertain" if submitted else "unavailable"
            finally:
                if submitted:
                    self._session_id = 0
                    self._auth_token = ""
                    self._nonce = ""
                else:
                    try:
                        await self._logout()
                    except Exception:
                        pass

    async def async_wifi_capabilities(self):
        if not self._worker:
            try:
                return await self._run_worker("wifi_capabilities")
            except Exception:
                return {}
        from network_data import NETWORK_PATHS, router_mode, security_options, STEERING_PATHS, steering_path, as_bool
        async with self._lock:
            try:
                await self._login()
                if not router_mode(*(await self._read_network_mode())):
                    return {"router": False}
                caps = {"router": True}
                for band in ("wifi24", "wifi5"):
                    path = NETWORK_PATHS[band + "_security"]
                    mode = await self._get_optional(path)
                    modes = security_options(await self._get_optional(path.rsplit("/", 1)[0] + "/ModesSupported"))
                    if isinstance(mode, str):
                        caps[band + "_security"] = mode
                        caps[band + "_modes"] = modes
                flags = {p: await self._get_optional(p) for p in STEERING_PATHS}
                one = steering_path(flags)
                if one:
                    caps["steering"] = as_bool(flags[one])
                return caps
            except Exception:
                return {}
            finally:
                try:
                    await self._logout()
                except Exception:
                    pass

    async def async_set_wifi_advanced(self, band, field, value, confirmed=False):
        """Write one known security enum or unambiguous band-steering flag."""
        if confirmed is not True or field not in ("security", "steering") or band not in ("wifi24", "wifi5"):
            return "invalid_value"
        if field == "steering" and (band != "wifi24" or type(value) is not bool):
            return "invalid_value"
        if field == "security" and not isinstance(value, str):
            return "invalid_value"
        if not self._worker:
            try:
                return await self._run_worker("wifi_advanced", band=band, enabled=True, profile_field=field, profile_value=value)
            except Exception:
                return "uncertain"
        from network_data import NETWORK_PATHS, router_mode, security_options, STEERING_PATHS, steering_path, as_bool
        async with self._lock:
            submitted = False
            try:
                await self._login()
                if not router_mode(*(await self._read_network_mode())):
                    return "bridge_mode"
                if field == "security":
                    path = NETWORK_PATHS[band + "_security"]
                    current = await self._get_optional(path)
                    supported = security_options(await self._get_optional(path.rsplit("/", 1)[0] + "/ModesSupported"))
                    if not isinstance(current, str) or value not in supported:
                        return "unavailable"
                else:
                    flags = {p: await self._get_optional(p) for p in STEERING_PATHS}
                    path = steering_path(flags)
                    if not path:
                        return "unavailable"
                    current = as_bool(flags[path])
                if current == value:
                    return "unchanged"
                submitted = True
                acts = await self._post([{"id": 0, "method": "setValue", "xpath": path, "parameters": {"value": value}}])
                if not acts or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
                    return "uncertain"
                await asyncio.sleep(.5)
                back = await self._get_optional(path)
                return "applied" if (as_bool(back) if field == "steering" else back) == value else "uncertain"
            except Exception:
                return "uncertain" if submitted else "unavailable"
            finally:
                try:
                    await self._logout()
                except Exception:
                    pass

    async def async_set_wifi_profile(self, band, field, value):
        """Apply one explicit admin-confirmed SSID or WPA2 passphrase, never read it back."""
        if self._worker:
            from network_data import wifi_profile_valid, NETWORK_PATHS, router_mode, as_bool
        else:
            from .network_data import wifi_profile_valid, NETWORK_PATHS, router_mode, as_bool
        if not wifi_profile_valid(band, field, value):
            return "invalid_value"
        if not self._worker:
            try:
                return await self._run_worker("wifi_profile", band=band, profile_field=field, profile_value=value)
            except Exception:
                # A write may have reached the device. Never retry or echo exception/raw response.
                return "uncertain"
        ssid_path = NETWORK_PATHS[band + "_ssid"]
        security_path = NETWORK_PATHS[band + "_security"]
        radio_path = NETWORK_PATHS[band + "_enable"]
        password_path = security_path.rsplit("/", 1)[0] + "/KeyPassphrase"
        async with self._lock:
            try:
                await self._login()
            except Exception:
                return "not_connected"
            try:
                if not router_mode(*(await self._read_network_mode())):
                    return "bridge_mode"
                raw = await self._get_values([radio_path, ssid_path, security_path])
                if as_bool(raw.get(radio_path)) is None or not isinstance(raw.get(ssid_path), str) or not raw.get(ssid_path):
                    return "unavailable"
                if field == "password" and str(raw.get(security_path, "")).upper().replace("-", "_") not in ("WPA2_PERSONAL", "WPA_WPA2_PERSONAL"):
                    return "security_mode"
                if field == "ssid" and raw.get(ssid_path) == value:
                    return "unchanged"
                path = ssid_path if field == "ssid" else password_path
                try:
                    acts = await self._post([{"id": 0, "method": "setValue", "xpath": path, "parameters": {"value": value}}])
                except SagemcomConnectionError:
                    return "uncertain"
                except SagemcomError:
                    return "rejected"
                except Exception:
                    return "uncertain"
                if not acts or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
                    return "rejected" if acts and acts[0].get("error", {}).get("description") else "uncertain"
                if field == "ssid":
                    try:
                        await asyncio.sleep(0.5)
                        if (await self._get_values([ssid_path])).get(ssid_path) != value:
                            return "uncertain"
                    except Exception:
                        return "uncertain"
                    return "applied"
                # A successful command is acknowledged; secret readback is forbidden.
                return "password_acknowledged"
            except Exception:
                return "unavailable"
            finally:
                try:
                    await self._logout()
                except Exception:
                    pass

    async def async_set_wifi(self, band, enabled):
        """One allowlisted radio setting, checked against current bridge status."""
        if band not in ("wifi24_enable", "wifi5_enable") or type(enabled) is not bool:
            raise SagemcomError("Invalid Wi-Fi radio request")
        if not self._worker:
            return await self._run_worker("wifi_set", band=band, enabled=enabled)
        from network_data import NETWORK_PATHS, as_bool, router_mode
        async with self._lock:
            await self._login()
            try:
                radio_path = NETWORK_PATHS[band]
                if not router_mode(*(await self._read_network_mode())):
                    raise SagemcomError("Wi-Fi changes are allowed only in verified router mode")
                raw = await self._get_values([radio_path])
                state = as_bool(raw.get(radio_path))
                if state is None:
                    raise SagemcomError("Radio state is unavailable")
                if state == enabled:
                    return state
                acts = await self._post([{"id": 0, "method": "setValue", "xpath": radio_path, "parameters": {"value": enabled}}])
                if not acts or acts[0].get("error", {}).get("description") not in ("", "XMO_NO_ERR"):
                    raise SagemcomError("Modem rejected the Wi-Fi setting")
                await asyncio.sleep(0.5)
                return as_bool((await self._get_values([radio_path])).get(radio_path))
            finally:
                await self._logout()


    async def async_routed_control(self, payload):
        """One explicitly confirmed, identity-bound router-only mutation."""
        if not isinstance(payload, dict) or payload.get("confirmed") is not True:
            return "unavailable"
        if not self._worker:
            try:
                return await self._run_worker("routed_control", profile_value=payload)
            except Exception:
                return "uncertain"
        from routed_control import execute
        async with self._lock:
            try:
                await self._login()
                return await execute(self, payload)
            except Exception:
                return "unavailable"
            finally:
                try:
                    await self._logout()
                except Exception:
                    pass
