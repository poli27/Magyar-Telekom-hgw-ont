"""Offline native lab protocol replay; no real endpoints or credentials."""
import unittest
from unittest.mock import patch,AsyncMock
from test_bridge_modes import NativeClient,api
import native_diagnostics as diag
import asyncio
TARGET='192.168.10.2'
PARAMS={'Host':TARGET,'Count':3,'Protocol':'IPv4','Interface':'Device.IP.Interface.1'}

def callback(fields):return [{'id':0,'error':{'description':'XMO_NO_ERR'},'callbacks':[{'xpath':'Device','result':{'description':'XMO_NO_ERR'},'parameters':{'IPAddressUsed':TARGET,**fields}}]}]
def evt(text,id=1):return {'id':id,'type':'RPC','xpath':'Device','parameters':{'value':{'EventString':text}}}
EVENTS=[evt(f'traceroute to {TARGET} ({TARGET}), 2 hops max, 38 byte packets\n 1'),evt(f'  {TARGET} ({TARGET})  0.729 ms')]
PING=callback({'PacketsTransmitted':3,'PacketsReceived':3,'RoundTripMin':'1.892','RoundTripMax':'1.934','RoundTripAvg':'1.908'})
TRACE=callback({'RoundTripAvg':'finishOK'})
class Fake(NativeClient):
 def __init__(self):
  super().__init__(False,'routed');self.raw[diag.UID]=1;self.ops=[];self.n=0
 async def _post(self,actions,priority=False):
  action=actions[0];kind=action['method']
  if kind=='getValue':return await super()._post(actions,priority)
  self.ops.append(action)
  if kind=='ping':return PING
  if kind=='traceRoute':return TRACE
  if kind=='getEvents':
   self._diagnostic_events.append(EVENTS[self.n]);self.n+=1;return []
  raise AssertionError(kind)
class DiagnosticTests(unittest.IsolatedAsyncioTestCase):
 async def test_native_ping_and_exact_local_interface(self):
  c=Fake();r=await c.async_native_diagnostic('ping',TARGET,True)
  self.assertEqual((r['received'],r['avg_ms']),(3,1.908));self.assertEqual(c.ops,[{'id':0,'method':'ping','xpath':'Device','parameters':PARAMS}])
 async def test_trace_event_protocol_and_fragment_reassembly(self):
  c=Fake()
  r=await c.async_native_diagnostic('traceRoute',TARGET,True)
  self.assertTrue(r['target_reached']);self.assertEqual(r['hops'][0]['rtt_ms'],.729)
  self.assertEqual([x['method'] for x in c.ops],['getEvents','traceRoute','getEvents']);self.assertEqual(c.ops[1]['event-id'],'1');self.assertEqual(c.ops[1]['parameters'],{**PARAMS,'Count':2});self.assertEqual(c._diagnostic_events,[])
 async def test_invalid_or_nonlocal_never_rpc(self):
  c=Fake()
  for target in ('example.com','8.8.8.8','192.168.10.255','192.168.11.2'):
   self.assertEqual(await c.async_native_diagnostic('ping',target,True),{'status':'unavailable'})
  self.assertEqual(await c.async_native_diagnostic('ping',TARGET,False),{'status':'unavailable'});self.assertEqual(c.ops,[])
 def test_partial_or_wrong_event_rejected(self):
  for events in (EVENTS[:1],[EVENTS[0],evt('  192.168.10.2 (192.168.10.2)  0.729 ms',2)]):
   with self.assertRaises(diag.Invalid):diag.parse_trace(TRACE,events,TARGET)
  with self.assertRaises(diag.Invalid):diag.parse_ping(callback({'PacketsTransmitted':3,'PacketsReceived':3}),TARGET)
