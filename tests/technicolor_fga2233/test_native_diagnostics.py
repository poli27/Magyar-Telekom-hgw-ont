"""Synthetic/reduced fixtures based on redacted 2026-12-30 FGA2233 lab trace.
No network, no real identifiers or credentials. Actual physical results documented separately.
"""
import unittest
from unittest.mock import patch
from test_ont import api
from technicolor_fga2233 import native_diagnostics as diag

TARGET='192.168.10.2'; PIN='a'*64
PING_ROWS=(("64",TARGET,"0","128","0.981"),("64",TARGET,"1","128","1.285"),("64",TARGET,"2","128","1.064"))
TRACE_ROWS=(("lab-pc.example","0","1.191","0","0.856"),)
def section(action,running=False,rows=(),summary=None,explicit=True,echo=None):
    f=diag.FIELDS[action];button=('stop' if running else 'send')+'-config_'+action
    controls=f'<select name="{f[0]}" data-for="{action}"><option value="IPv4">IPv4</option></select>'+''.join(f'<input name="{name}" data-for="{action}"'+(f' value="{echo}"' if i==0 and echo else '')+'>' for i,name in enumerate(f[1:]))
    status='<span id="Status:">Ongoing</span>' if running and explicit else ''
    if action=='PING':
        values=summary or ('0','0','0 ms','0 ms','0 ms'); keys=('Success Count:','Failure Count:','Min Resp Time:','Max Resp Time:','Avg Resp Time:')
        status+=''.join(f'<span id="{k}">{v}</span>' for k,v in zip(keys,values))
    table='<table id="'+diag.TABLE[action]+'"><tr>'+''.join(f'<th>{x}</th>' for x in diag.HEADERS[action])+'</tr>'+''.join('<tr>'+''.join(f'<td>{x}</td>' for x in row)+'</tr>' for row in rows)+'</table>'
    return f'<fieldset id="{diag.TABS[action]}"><div id="{button}" data-name="action" data-value="{action}"></div>'+controls+status+table+'</fieldset>'
def page(ping=None,trace=None):
    return '<form method="post" action="modals/diagnostics-ping-modal.lp">'+section('PING',**(ping or {}))+section('TRACE',**(trace or {}))+'</form>'

class Client(api.FGA2233Client):
    def __init__(self,pages):
        super().__init__('192.168.10.1','admin','synthetic',PIN,expected_serial='SYNTHETIC',expected_mac='020000000001')
        self.pages=iter(pages);self.calls=[];self.post_count=0;self.logged_out=False;self.identity_ok=True
    def login(self):self._csrf='a'*32;self.calls.append('login')
    def _check_system(self):
        self.calls.append('identity')
        if not self.identity_ok:raise api.OntError('Identity mismatch')
    def logout(self):self.logged_out=True
    def _request(self,method,path,form=None,*,diagnostic_deadline=None,**kw):
        assert path==diag.PATH and diagnostic_deadline is not None
        self.calls.append(method)
        if method=='POST':
            self.post_count+=1;assert diag.valid_payload(form);self.post=form
        data=next(self.pages)
        if isinstance(data,Exception):raise data
        return data

class DiagnosticsTests(unittest.TestCase):
    def test_ping_actual_schema(self):
        final=page(ping={'rows':PING_ROWS,'summary':('3','0','1 ms','1 ms','1 ms')})
        c=Client([page(),page(ping={'running':True}),final]);
        with patch.object(api.time,'sleep') as sleep:r=c.ping(TARGET,confirmed=True)
        self.assertEqual((r['sent'],r['received'],r['avg_ms']),(3,3,1));self.assertEqual(c.calls,['login','identity','GET','POST','GET']);self.assertEqual(c.post_count,1);self.assertTrue(c.logged_out);sleep.assert_called_once()
        self.assertEqual(set(c.post),{'action','fromModal','CSRFtoken','ProtocolVersion','ipAddress','NumberOfRepetitions','DataBlockSize'})
    def test_trace_actual_schema_hostname_not_ip_proof(self):
        c=Client([page(),page(trace={'running':True}),page(trace={'running':True,'explicit':False}),page(trace={'rows':TRACE_ROWS})]);
        with patch.object(api.time,'sleep'):r=c.traceroute(TARGET,confirmed=True)
        self.assertEqual(len(r['hops']),1);self.assertIsNone(r['target_reached']);self.assertEqual(c.post_count,1)
        self.assertEqual(set(c.post),{'action','fromModal','CSRFtoken','ProtocolVersionTrace','ipAddressTrace','MaxHopCount','MaxSize'})
    def test_stale_results_rejected_and_no_resend(self):
        final=page(ping={'rows':PING_ROWS,'summary':('3','0','1 ms','1 ms','1 ms')})
        c=Client([final,final]);
        with self.assertRaises(api.MutationUncertain):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,1);self.assertTrue(c.logged_out)
        wrong=page(ping={'rows':tuple((r[0],'192.168.10.3',*r[2:]) for r in PING_ROWS),'summary':('3','0','1 ms','1 ms','1 ms')})
        c=Client([page(),page(ping={'running':True}),wrong]);
        with patch.object(api.time,'sleep'),self.assertRaises(api.MutationUncertain):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,1)
    def test_failure_identity_busy_and_invalid_inputs_before_post(self):
        c=Client([])
        for target in ('example.com','8.8.8.8','127.0.0.1','192.168.10.255','::1','192.168.10.2;test'):
            with self.assertRaises(api.FormUnavailable):c.ping(target,confirmed=True)
        with self.assertRaises(api.FormUnavailable):c.ping(TARGET)
        with self.assertRaises(api.FormUnavailable):c.ping(TARGET,count=4,confirmed=True)
        with self.assertRaises(api.FormUnavailable):c.traceroute(TARGET,max_hops=3,confirmed=True)
        with self.assertRaises(api.FormUnavailable):c.ping(TARGET,size=1024,confirmed=True)
        self.assertEqual(c.calls,[])
        c.identity_ok=False
        with self.assertRaises(api.OntError):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.calls,['login','identity']);self.assertEqual(c.post_count,0)
        c=Client([page(trace={'running':True})]);
        with self.assertRaises(api.FormUnavailable):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,0)
    def test_uncertain_timeout_and_missing_schema(self):
        c=Client([page(),api.OntError('lost response')]);
        with self.assertRaises(api.MutationUncertain):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,1)
        c=Client([page(),page(ping={'running':True})]);
        with patch.object(diag,'TIMEOUT',.01),self.assertRaises(api.MutationUncertain):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,1)
        c=Client(['<html>Not a modem</html>'])
        with self.assertRaises(api.FormUnavailable):c.ping(TARGET,confirmed=True)
        self.assertEqual(c.post_count,0)
    def test_native_allowlist_never_opens_connection_for_invalid_post(self):
        c=api.FGA2233Client('192.168.10.1','admin','synthetic',PIN);c._logged_in=True;c._csrf='a'*32
        good={**diag.payload('PING',TARGET,3,56),'CSRFtoken':c._csrf}
        with patch.object(api,'_PinnedHTTPSConnection') as conn:
            for body in ({**good,'action':'STOP'},{**good,'ipAddress':'example.com'},{**good,'NumberOfRepetitions':'99'},{**good,'extra':'1'}):
                with self.assertRaises(api.OntError):c._request('POST',diag.PATH,body,diagnostic_deadline=api.time.monotonic()+1)
            with self.assertRaises(api.OntError):c._request('POST',diag.PATH,good)
            conn.assert_not_called()
