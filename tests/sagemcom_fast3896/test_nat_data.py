"""Offline tests; no network or modem connection."""
import asyncio
import unittest
import importlib.util
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
candidates = [here.parent.parent /"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast3896" / "nat_data.py"]
path = next(p for p in candidates if p.exists())
spec = importlib.util.spec_from_file_location("nat_data", path)
module = importlib.util.module_from_spec(spec)
sys.modules["nat_data"] = module
spec.loader.exec_module(module)
from nat_data import (
    BRIDGE_PROFILE, PORT_MAPPINGS, DMZ_ENABLE, DMZ_CLIENT,
    nat_router_mode, parse_nat_snapshot, read_nat_snapshot,
)

RULE = {"Alias":"PORTFW_RULE_1", "Description":"Test", "Enable":True,
        "Protocol":"TCP", "ExternalPort":"1234", "ExternalPortEndRange":"1235",
        "InternalPort":4321, "InternalClient":"192.168.1.100",
        "Creator":"USER", "Secret":"never expose"}
DMZ = {"Service":"DMZ","Enable":False,"InternalClient":"192.168.1.90"}
UPNP = {"Creator":"UPNP","Enable":True,"ExternalPort":9999}
class NatTests(unittest.TestCase):
    def test_mode(self):
        for legacy, profile, expected in [
            (False, "routed", True), ("OFF",None,False), (None,"routed",True),
            (True,"routed",False), (False,"all_ports_bridged",False),
            (False,"one_port_bridged",False), (False,"nonsense",False),
            (None,None,False), ("unknown",None,False), ("unknown","routed",False), (False,"false",False),
        ]:
            with self.subTest(legacy=legacy,profile=profile):
                self.assertEqual(nat_router_mode(legacy,profile),expected)
    def test_rows(self):
        for table in ([RULE,DMZ,UPNP], {"PortMapping":[RULE,DMZ,UPNP]},
                      {"PortMappings":{"PortMapping":[RULE,DMZ,UPNP]}},
                      [{"PortMapping":RULE},{"PortMapping":DMZ},{"PortMapping":UPNP}]):
            result = parse_nat_snapshot(table)
            self.assertEqual(len(result["port_mappings"]),1)
            row=result["port_mappings"][0]
            self.assertEqual(row["external_port"],1234)
            self.assertEqual(row["external_port_end"],1235)
            self.assertEqual(row["internal_port"],4321)
            self.assertNotIn("Secret",row)
            self.assertIs(result["dmz_enabled"],False)
            self.assertEqual(result["dmz_host"],"192.168.1.90")
    def test_singleton(self):
        self.assertEqual(len(parse_nat_snapshot(RULE)["port_mappings"]),1)
    def test_empty_vs_unknown(self):
        self.assertEqual(parse_nat_snapshot([])["port_mappings"],[])
        self.assertEqual(parse_nat_snapshot([])["dmz_enabled"],"not_configured")
        for table in (None, {}, "error", [None], [{"random":"key"}]):
            self.assertIsNone(parse_nat_snapshot(table))
    def test_direct_and_conflict(self):
        self.assertIs(parse_nat_snapshot(None,True,"192.168.1.90")["dmz_enabled"],True)
        self.assertIsNone(parse_nat_snapshot([DMZ],True)["dmz_enabled"])
        self.assertIsNone(parse_nat_snapshot([DMZ,DMZ])["dmz_enabled"])
    def test_no_nat_query_if_bridge(self):
        async def run(legacy, profile, expected_calls):
            called=[]
            async def get(path):
                called.append(path)
                return {BRIDGE_PROFILE:profile, PORT_MAPPINGS:[RULE], DMZ_ENABLE:False,
                        DMZ_CLIENT:"192.168.1.90"}[path]
            result=await read_nat_snapshot(get,legacy)
            self.assertEqual(called,expected_calls)
            return result
        self.assertIsNone(asyncio.run(run(True,"routed",[])))
        self.assertIsNone(asyncio.run(run(False,"one_port_bridged",[BRIDGE_PROFILE])))
        self.assertIsNone(asyncio.run(run(None,None,[BRIDGE_PROFILE])))
        self.assertIsNotNone(asyncio.run(run(False,"routed",
            [BRIDGE_PROFILE,PORT_MAPPINGS,DMZ_ENABLE,DMZ_CLIENT])))
if __name__=="__main__":
    unittest.main()
