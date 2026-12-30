"""Local-only helper for Telekom FAST3896 XMO access.
Input/output use private pipes, never logging credentials or raw modem responses.
"""
import sys
import os
_worker_dir = os.path.dirname(os.path.abspath(__file__))
sys.path = [p for p in sys.path if os.path.abspath(p or os.curdir) != _worker_dir]
import select  # load the standard-library module before the HA select platform
sys.path.insert(0, _worker_dir)
import asyncio
import json
import sys
from api import SagemcomError, SagemcomAuthError, SagemcomConnectionError
from telekom_api import TelekomClient as Fast3896Client
from network_data import valid_local_host

async def main():
    request = json.load(sys.stdin)
    if not valid_local_host(request.get("host")):
        return {"error": "SagemcomConnectionError", "message": "Unsupported modem address"}
    operation = request["operation"]
    client = Fast3896Client(None, request["host"], request.get("username", ""),
                            request.get("password", ""), worker=True, fingerprint=request.get("fingerprint", ""), expected_id=request.get("expected_id"))
    try:
        if operation == "probe":
            try:
                await client._post([])
                result = "API_RESPONSE_OK"
            except SagemcomConnectionError:
                raise
            except SagemcomError as err:
                result = "API_REACHED " + str(err)
        elif operation == "device_info":
            result = await client.async_get_device_info()
        elif operation == "wifi_set":
            result = await client.async_set_wifi(request.get("band"), request.get("enabled"))
        elif operation == "wifi_profile":
            result = await client.async_set_wifi_profile(request.get("band"), request.get("profile_field"), request.get("profile_value"))
        elif operation == "factory_reset":
            result = await client.async_factory_reset(request.get("enabled") is True)
        elif operation == "wifi_capabilities":
            result = await client.async_wifi_capabilities()
        elif operation == "wifi_advanced":
            result = await client.async_set_wifi_advanced(request.get("band"), request.get("profile_field"),
                                                          request.get("profile_value"), request.get("enabled") is True)
        elif operation == "reboot":
            result = await client.async_reboot()
        elif operation == "native_diagnostic":
            result = await client.async_native_diagnostic(request.get("profile_field"),request.get("profile_value"),request.get("enabled") is True)
        elif operation == "routed_control":
            result = await client.async_routed_control(request.get("profile_value"))
        elif operation == "poll":
            result = await client.async_poll(bool(request.get("read_event_log", False)))
        else:
            raise SagemcomError("Read-only operation not supported")
        return {"result": result}
    except (SagemcomAuthError, SagemcomConnectionError, SagemcomError) as err:
        return {"error": type(err).__name__, "message": str(err)}
    except Exception as err:
        return {"error": "SagemcomError", "message": type(err).__name__}

if __name__ == "__main__":
    try:
        sys.stdout.write(json.dumps(asyncio.run(main()), separators=(",", ":")))
    except Exception as err:
        sys.stdout.write(json.dumps({"error": "SagemcomError", "message": type(err).__name__}))
