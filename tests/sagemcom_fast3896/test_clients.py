"""Sanitized native F3896 host-list shape, no actual client records."""
import importlib.util
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[2]/"custom_components/telekom_hgw_ont/models/sagemcom_fast3896/clients.py"
spec=importlib.util.spec_from_file_location("lab_clients",p)
clients=importlib.util.module_from_spec(spec);spec.loader.exec_module(clients)
class Clients(unittest.TestCase):
 def test_network_rows_only(self):
  raw=[{"Active":False,"InterfaceType":"USB","HostName":"ignored","PhysAddress":"","IPAddress":""},{"Active":True,"HostName":"Example-PC","PhysAddress":"02:00:00:00:00:01","IPAddress":"192.0.2.10","IPv4Addresses":[{"Active":True,"IPAddress":"192.0.2.10"}],"IPv6Addresses":[{"Active":True,"IPAddress":"fe80::1","Type":"LinkLocal"}],"InterfaceType":"Ethernet","Layer1Interface":"Device/Ethernet/Interfaces/Interface[PHY1]","LeaseTimeRemaining":3562,"ActiveLastChange":"","Options":[{"OptionValue":"DONTDUMP"}]},{"Active":False,"InterfaceType":"Unknown","PhysAddress":"","IPAddress":""}]
  a=clients.parse_clients(raw)
  self.assertEqual(len(a),1);self.assertEqual(a[0]["interface"],"Ethernet (PHY1)")
  self.assertEqual(a[0]["ipv4"],"192.0.2.10");self.assertIs(a[0]["online"],True);self.assertIsNone(a[0]["connected_seconds"])
  self.assertNotIn("DONTDUMP",str(a))
