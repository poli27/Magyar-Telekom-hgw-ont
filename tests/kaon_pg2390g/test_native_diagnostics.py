"""Synthetic offline replay of verified PG2390G 1.0.6 diagnostic schema."""
import unittest
from unittest.mock import patch
from test_pg2390g import api
from kaon_pg2390g import native_diagnostics as diag
TARGET='192.168.10.2'
PING=f'PING {TARGET} ({TARGET}) 56(84) bytes of data.\n64 bytes from {TARGET}: icmp_seq=1 ttl=128 time=1.24 ms\n\n--- {TARGET} ping statistics ---\n4 packets transmitted, 4 received, 0% packet loss, time 3005ms\nrtt min/avg/max/mdev = 1.153/1.204/1.262/0.048 ms\ntest done\n'
TRACE=f'traceroute to {TARGET} ({TARGET}), 2 hops max, 72 byte packets\n 1  {TARGET} ({TARGET})  1.102 ms  *  1.153 ms\ntest done\n'
IDLE={'DiagnosticsState':'None','PingState':'None','ResultsFile':''}
DONE={'DiagnosticsState':'Complete','PingState':'Complete','ResultsFile':PING}
class DiagnosticTests(unittest.TestCase):
 def setUp(self):self.c=api.KaonClient('192.168.10.1','admin','synthetic','a'*64,expected_id='synthetic')
 def run_diag(self,kind,data):
  with patch.object(self.c,'_login'),patch.object(self.c,'close'),patch.object(self.c,'_identify',return_value=({}, {'RouterStatus':{'SoftwareVersion':'1.0.6'},'Wan':{'isBridge':False}})),patch.object(self.c,'_get',side_effect=[{'IPAddress':'192.168.10.1','SubnetMask':'255.255.255.0'},[{'Name':'wan'}]]),patch.object(self.c,'_http',side_effect=data) as http,patch.object(api.time,'sleep'):
   answer=getattr(self.c,kind)(TARGET,confirmed=True);self.assertEqual(sum(call.args[0]=='POST' for call in http.call_args_list),1);self.assertEqual(http.call_args_list[2].args,('POST',diag.PATHS[kind],diag.payload(kind,TARGET)));return answer
 def test_ping_verified_parameters_and_summary(self):
  result=self.run_diag('ping',[IDLE,IDLE,None,DONE]);self.assertEqual((result['received'],result['avg_ms']),(4,1.204))
  self.assertFalse(diag.valid_payload(diag.PATHS['ping'],{'action':'start','params':{**diag.payload('ping',TARGET)['params'],'timeout':500,'repeatCount':3}}))
 def test_trace_verified_parameters(self):
  result=self.run_diag('traceroute',[IDLE,IDLE,None,{'DiagnosticsState':'Complete','ResultsFile':TRACE}]);self.assertTrue(result['target_reached']);self.assertEqual(result['hops'][0]['rtt_ms'],(1.102,None,1.153))
 def test_invalid_target_and_incomplete_result(self):
  for v in ('example.com','8.8.8.8','192.168.10.255','::1','192.168.10.2;test'):
   with self.assertRaises(api.FormUnavailable):self.c.ping(v,confirmed=True)
  with self.assertRaises(diag.Invalid):diag.parse('ping',PING.replace('test done',''),TARGET)
  with self.assertRaises(diag.Invalid):diag.parse('traceroute',TRACE.replace(TARGET,'192.168.10.3'),TARGET)
  self.assertFalse(diag.local_target('192.168.11.2','192.168.10.1','255.255.255.0'))
 def test_existing_completed_result_never_reused_after_ack(self):
  with patch.object(self.c,'_login'),patch.object(self.c,'close'),patch.object(self.c,'_identify',return_value=({}, {'RouterStatus':{'SoftwareVersion':'1.0.6'},'Wan':{'isBridge':False}})),patch.object(self.c,'_get',side_effect=[{'IPAddress':'192.168.10.1','SubnetMask':'255.255.255.0'},[{'Name':'wan'}]]),patch.object(self.c,'_http',side_effect=[DONE,IDLE,None]) as http,patch.object(diag,'TIMEOUT',.01):
   with self.assertRaises(api.MutationUncertain):self.c.ping(TARGET,confirmed=True)
   self.assertEqual(sum(call.args[0]=='POST' for call in http.call_args_list),1)
