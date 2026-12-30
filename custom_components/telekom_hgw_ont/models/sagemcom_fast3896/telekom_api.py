"""Telekom FAST3896 HTTPS/XMO transport, using the firmware's login protocol."""
import asyncio
import hashlib
import http.client
import json
import secrets
import ssl
import errno
from urllib.parse import urlencode

from api import Fast3896Client, SagemcomError, SagemcomAuthError, SagemcomConnectionError, SagemcomCertificateError, SagemcomTimeoutError, SagemcomRefusedError, SagemcomUnreachableError, _sha512, _AUTH_ERRORS


HOST = "192.168.100.1"
PATH = "/cgi/json-req"

class PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host, fingerprint):
        self._expected_fingerprint = bytes.fromhex(fingerprint)
        # The modem uses a private self-signed certificate. Verify its
        # exact fingerprint before transmitting any request or credentials.
        super().__init__(host, 443, timeout=12, context=ssl._create_unverified_context())

    def connect(self):
        super().connect()
        if not secrets.compare_digest(hashlib.sha256(self.sock.getpeercert(binary_form=True)).digest(), self._expected_fingerprint):
            self.close()
            raise ssl.SSLError("Modem certificate fingerprint changed")

class TelekomClient(Fast3896Client):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._connection = PinnedConnection(self._host, self._fingerprint)

    def close(self):
        self._connection.close()

    def _exchange(self, payload):
        body = urlencode({"req": json.dumps({"request": payload}, separators=(",", ":"), ensure_ascii=True)})
        # Separate pinned connection per request: trace RPC and getEvents may
        # overlap using distinct request IDs in the same authenticated session.
        connection=PinnedConnection(self._host,self._fingerprint)
        try:
            connection.request("POST", PATH, body=body, headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
                "Connection": "close",
                "Origin": "https://" + self._host,
                "Referer": "https://" + self._host + "/2.0/gui/",
            })
            response=connection.getresponse()
            data=response.read(2_000_001)
        finally:connection.close()
        if response.status != 200:
            raise SagemcomConnectionError("HTTP status " + str(response.status))
        if len(data) > 2_000_000:
            raise SagemcomError("Oversized modem response")
        try:
            return json.loads(data)
        except ValueError:
            raise SagemcomError("Invalid modem JSON") from None

    async def _post(self, actions, priority=False):
        stage = actions[0].get("method", "probe") if actions else "probe"
        cnonce = secrets.randbelow(4294967296)
        ha1 = _sha512(f"{self._username}:{self._nonce}:{self._hash_pass}")
        key = self._auth_token or _sha512(f"{ha1}:{self._request_id}:{cnonce}:JSON:{PATH}")
        payload = {"id": self._request_id, "session-id": self._session_id,
                   "priority": priority, "actions": actions, "cnonce": cnonce, "auth-key": key}
        self._request_id += 1
        try:
            if stage != "logIn":
                await asyncio.sleep(0.35)
            data = await asyncio.to_thread(self._exchange, payload)
        except (OSError, http.client.HTTPException, SagemcomConnectionError) as err:
            self.close()
            kind=SagemcomConnectionError
            if isinstance(err,ssl.SSLError):kind=SagemcomCertificateError
            elif isinstance(err,TimeoutError):kind=SagemcomTimeoutError
            elif isinstance(err,ConnectionRefusedError):kind=SagemcomRefusedError
            elif isinstance(err,OSError) and err.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.ENETDOWN):kind=SagemcomUnreachableError
            raise kind("Native modem connection unavailable") from None
        reply = data.get("reply", {})
        acts = reply.get("actions") or []
        # Only transient explicit diagnostic event collection. No events in logs,
        # normal polling, states or persistent storage.
        if stage=="getEvents" and getattr(self,"_capture_diagnostic_events",False):
            events=reply.get("events",[])
            if not isinstance(events,list) or len(events)>16:
                raise SagemcomError("Unexpected diagnostic event count")
            self._diagnostic_events.extend(events)
            if len(self._diagnostic_events)>16:raise SagemcomError("Unexpected diagnostic event count")
        outer = reply.get("error", {}).get("description", "")
        details = [a.get("error", {}).get("description", "") for a in acts]
        errors = "/".join([outer] + details)
        from network_data import NETWORK_PATHS
        optional_network = bool(actions) and all(a.get("xpath") in NETWORK_PATHS.values() for a in actions)
        if optional_network and outer in ("XMO_REQUEST_NO_ERR", "XMO_REQUEST_ACTION_ERR", "") and acts:
            return acts
        if any(code in errors for code in _AUTH_ERRORS):
            raise SagemcomAuthError("Telekom login rejected")
        if outer not in ("XMO_REQUEST_NO_ERR", ""):
            from network_data import NETWORK_PATHS
            if outer == "XMO_REQUEST_ACTION_ERR" and acts and all(a.get("xpath") in NETWORK_PATHS.values() for a in actions):
                return acts
            raise SagemcomError(f"Telekom {stage}: {outer}" + ("/" + details[0] if details and details[0] else ""))
        if stage == "logIn":
            self._auth_token = (reply.get("auth") or {}).get("token", "")
        return acts

    async def _login(self):
        self._session_id = "0"
        self._request_id = 0
        self._nonce = self._auth_token = ""
        self._hash_pass = _sha512(self._password)
        actions = [{"id": 0, "method": "logIn", "parameters": {
            "user": self._username, "persistent": "true",
            "session-options": {
                "nss": [{"name": "gtw", "uri": "http://sagemcom.com/gateway-data"}],
                "context-flags": {"get-content-name": True, "local-time": True},
                "capability-depth": 2,
                "capability-flags": {"name": True, "default-value": False, "restriction": True, "description": False},
                "time-format": "ISO_8601", "jwt-auth": "true",
                "language": "ident"
            }
        }}]
        acts = await self._post(actions, priority=True)
        try:
            params = acts[0]["callbacks"][0]["parameters"]
            self._session_id = params["id"]
            self._nonce = params.get("nonce", "")
            if str(self._session_id) == "0":
                raise ValueError()
        except (IndexError, KeyError, TypeError, ValueError):
            raise SagemcomError("Telekom login: no valid session in modem reply") from None

        if self._expected_id is not None:
            try:
                model = await self._get_optional("Device/DeviceInfo/ModelName")
                number = await self._get_optional("Device/DeviceInfo/ModelNumber")
                serial = await self._get_optional("Device/DeviceInfo/SerialNumber")
                if not serial:
                    serial = await self._get_optional("Device/DeviceInfo/MACAddress")
                if str(model).upper() != "FAST3896_MAGYAR" or str(number or "").upper() not in ("","FAST3896") or str(serial or "").lower()!=self._expected_id:
                    raise SagemcomError("Configured modem identity mismatch")
            except Exception:
                await self._logout()
                raise
