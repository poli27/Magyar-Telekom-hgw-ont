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
from hmac import compare_digest
import json
import random
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import aiohttp

ENDPOINT = "/cgi/json-req"
UINT_MAX = 4294967295
VERIFIED_CONTROL_FIRMWARE = "FAST3896_MAGYAR_sw18.83.17.20i-2"
VERIFIED_MAIN_MODES = ("WPA2_PERSONAL","WPA2_WPA3_PERSONAL")
VERIFIED_STEERING = "Device/WiFi/BandSteering/Enable"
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
                raw["main_control_steering"] = None
                if router_mode(legacy,profile) and raw.get("Device/DeviceInfo/SoftwareVersion")==VERIFIED_CONTROL_FIRMWARE:
                    raw["main_control_steering"]=await self._verified_steering_state()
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

    async def _verified_control_identity(self):
        """Native routed model and firmware verified by lab readback; no guess."""
        if not isinstance(self._expected_id,str) or not self._expected_id:return False
        info="Device/DeviceInfo/"
        fields={k:await self._get_verified_optional(info+k) for k in ("ModelName","ModelNumber","SerialNumber","SoftwareVersion")}
        serial=fields["SerialNumber"]
        return (fields["ModelName"]=="FAST3896_MAGYAR" and fields["ModelNumber"]=="FAST3896"
                and fields["SoftwareVersion"]==VERIFIED_CONTROL_FIRMWARE
                and isinstance(serial,str) and compare_digest(serial.lower(),self._expected_id.lower()))

    async def _verified_steering_state(self):
        from network_data import STEERING_PATHS, steering_path, as_bool
        flags={p:await self._get_verified_optional(p) for p in STEERING_PATHS}
        return as_bool(flags[VERIFIED_STEERING]) if steering_path(flags)==VERIFIED_STEERING else None

    async def async_reboot(self) -> None:
        """One explicit software restart, through the pinned local transport."""
        if not self._worker:
            return await self._run_worker("reboot")
        async with self._lock:
            await self._login()
            try:
                from network_data import router_mode
                if not router_mode(*(await self._read_network_mode())) or not await self._verified_control_identity():
                    raise SagemcomError("Verified routed firmware and modem identity required")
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
            if len(acts)!=1 or str(acts[0].get("id"))!="0" or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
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
                from network_data import router_mode
                if not router_mode(*(await self._read_network_mode())) or not await self._verified_control_identity():
                    return "unsupported"
                submitted = True
                acts = await self._post([{"id": 0, "method": "reinitialize", "xpath": "Device",
                                          "parameters": {"RestoreMode": "FACTORY"}}])
                return "acknowledged" if len(acts)==1 and str(acts[0].get("id"))=="0" and acts[0].get("error", {}).get("description") == "XMO_NO_ERR" else "uncertain"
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
                if not await self._verified_control_identity():return {"router":False}
                state=await self._verified_steering_state()
                caps = {"router": True,"steering":state}
                if state is not False:return caps
                for band in ("wifi24", "wifi5"):
                    path = NETWORK_PATHS[band + "_security"]
                    mode = await self._get_optional(path)
                    modes = [m for m in security_options(await self._get_optional(path.rsplit("/", 1)[0] + "/ModesSupported")) if m in VERIFIED_MAIN_MODES]
                    if isinstance(mode, str):
                        caps[band + "_security"] = mode
                        caps[band + "_modes"] = modes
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
                if not await self._verified_control_identity():return "unavailable"
                if field == "security":
                    if await self._verified_steering_state() is not False:return "unavailable"
                    path = NETWORK_PATHS[band + "_security"]
                    current = await self._get_verified_optional(path)
                    supported = security_options(await self._get_optional(path.rsplit("/", 1)[0] + "/ModesSupported"))
                    if current not in VERIFIED_MAIN_MODES or value not in VERIFIED_MAIN_MODES or value not in supported:
                        return "unavailable"
                else:
                    path=VERIFIED_STEERING
                    current=await self._verified_steering_state()
                    if current is None:return "unavailable"
                    if value:
                        paths=[NETWORK_PATHS[key] for key in ("wifi24_enable","wifi5_enable")]
                        states=[as_bool(await self._get_verified_optional(p)) for p in paths]
                        if None in states:return "unavailable"
                        for p,enabled in zip(paths,states):
                            if enabled:continue
                            if current:return "unavailable"
                            submitted=True
                            reply=await self._post([{"id":0,"method":"setValue","xpath":p,"parameters":{"value":True}}])
                            if len(reply)!=1 or str(reply[0].get("id"))!="0" or reply[0].get("error",{}).get("description")!="XMO_NO_ERR":return "uncertain"
                            await asyncio.sleep(.5)
                            if as_bool(await self._get_verified_optional(p)) is not True:return "uncertain"
                        if submitted and await self._verified_steering_state() is not False:return "uncertain"
                if current == value:
                    return "unchanged"
                submitted = True
                acts = await self._post([{"id": 0, "method": "setValue", "xpath": path, "parameters": {"value": value}}])
                if len(acts)!=1 or str(acts[0].get("id"))!="0" or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
                    return "uncertain"
                await asyncio.sleep(.5)
                back = await self._get_verified_optional(path)
                if field=="steering" and value:
                    for p in paths:
                        if as_bool(await self._get_verified_optional(p)) is not True:return "uncertain"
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
        # A separate operation prevents an old single-band form changing both bands.
        if band=="shared" and field=="password":
            if not wifi_profile_valid("wifi24",field,value):return "invalid_value"
            if not self._worker:
                try:return await self._run_worker("wifi_profile",band=band,profile_field=field,profile_value=value)
                except Exception:return "uncertain"
            async with self._lock:
                submitted=False
                try:
                    await self._login()
                    if not router_mode(*(await self._read_network_mode())):return "bridge_mode"
                    if not await self._verified_control_identity() or await self._verified_steering_state() is not True:
                        return "unavailable"
                    names=[];modes=[];paths=[]
                    for prefix in ("wifi24","wifi5"):
                        names.append(await self._get_verified_optional(NETWORK_PATHS[prefix+"_ssid"]))
                        path=NETWORK_PATHS[prefix+"_security"]
                        modes.append(await self._get_verified_optional(path))
                        paths.append(path.rsplit("/",1)[0]+"/KeyPassphrase")
                    if not wifi_profile_valid("wifi24","ssid",names[0]) or names[0]!=names[1] or modes[0]!=modes[1] or modes[0] not in VERIFIED_MAIN_MODES:
                        return "unavailable"
                    submitted=True
                    acts=await self._post([{"id":i,"method":"setValue","xpath":p,"parameters":{"value":value}} for i,p in enumerate(paths)])
                    if len(acts)!=2 or any(str(act.get("id"))!=str(i) or act.get("error",{}).get("description")!="XMO_NO_ERR" for i,act in enumerate(acts)):
                        return "uncertain"
                    await asyncio.sleep(.5)
                    if await self._verified_steering_state() is not True:return "uncertain"
                    return "password_acknowledged"
                except Exception:
                    return "uncertain" if submitted else "unavailable"
                finally:
                    try:await self._logout()
                    except Exception:pass
        if field=="password":return "unavailable"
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
                if not await self._verified_control_identity() or await self._verified_steering_state() is not False:return "unavailable"
                raw = {p:await self._get_verified_optional(p) for p in (radio_path,ssid_path,security_path)}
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
                if len(acts)!=1 or str(acts[0].get("id"))!="0" or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
                    return "rejected" if acts and acts[0].get("error", {}).get("description") else "uncertain"
                if field == "ssid":
                    try:
                        await asyncio.sleep(0.5)
                        if await self._get_verified_optional(ssid_path) != value:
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
                if not await self._verified_control_identity() or await self._verified_steering_state() is not False:raise SagemcomError("Verified firmware, modem identity and steering-off state required")
                state = as_bool(await self._get_verified_optional(radio_path))
                if state is None:
                    raise SagemcomError("Radio state is unavailable")
                if state == enabled:
                    return state
                acts = await self._post([{"id": 0, "method": "setValue", "xpath": radio_path, "parameters": {"value": enabled}}])
                if len(acts)!=1 or str(acts[0].get("id"))!="0" or acts[0].get("error", {}).get("description") != "XMO_NO_ERR":
                    raise SagemcomError("Modem rejected the Wi-Fi setting")
                await asyncio.sleep(0.5)
                return as_bool(await self._get_verified_optional(radio_path))
            finally:
                await self._logout()


    async def async_native_diagnostic(self,kind,target,confirmed=False):
        """One explicitly requested LAN ping/trace; trace events are ephemeral."""
        if self._worker:
            import native_diagnostics as diag
        else:
            from . import native_diagnostics as diag
        if confirmed is not True or kind not in ("ping","traceRoute") or not diag.valid_target(target):return {"status":"unavailable"}
        if not self._worker:
            try:return await self._run_worker("native_diagnostic",profile_field=kind,profile_value=target,enabled=True)
            except Exception:return {"status":"uncertain"}
        from network_data import router_mode
        from routed_control import lan_subnet
        async with self._lock:
            submitted=False;task=None;poll=None
            self._capture_diagnostic_events=False;self._diagnostic_events=[]
            try:
                await self._login()
                if not router_mode(*(await self._read_network_mode())) or not await self._verified_control_identity():return {"status":"unavailable"}
                p=diag.params(kind,target,await self._get_verified_optional(diag.UID),lan_subnet(await self._get_verified_optional(diag.LAN)))
                action={"id":0,"method":kind,"xpath":"Device","parameters":p}
                if kind=="ping":
                    submitted=True
                    return diag.parse_ping(await self._post([action]),target)
                self._capture_diagnostic_events=True
                event_action={"id":0,"method":"getEvents"}
                # Native UI opens separate long-poll before posting trace;
                # _post allocates request IDs synchronously before first await.
                poll=asyncio.create_task(self._post([event_action]))
                await asyncio.sleep(.4)
                submitted=True;action["event-id"]="1"
                task=asyncio.create_task(self._post([action]))
                async with asyncio.timeout(25):
                    await poll
                    poll=asyncio.create_task(self._post([event_action]))
                    await poll
                    rows=await task
                return diag.parse_trace(rows,self._diagnostic_events,target)
            except Exception:return {"status":"uncertain" if submitted else "unavailable"}
            finally:
                for pending in (task,poll):
                    if pending is not None and not pending.done():pending.cancel()
                await asyncio.gather(*(p for p in (task,poll) if p is not None),return_exceptions=True)
                self._capture_diagnostic_events=False;self._diagnostic_events=[]
                try:await self._logout()
                except Exception:pass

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
