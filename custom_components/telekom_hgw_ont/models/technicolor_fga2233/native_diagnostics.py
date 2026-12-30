"""Explicit native FGA2233 diagnostics, based on disconnected-LAN lab traces.
No automatic invocation, no DNS target, no cancellation endpoint guessed.
"""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import re
from .parser import _parse

PATH='/modals/diagnostics-ping-modal.lp'
FIELDS={'PING':('ProtocolVersion','ipAddress','NumberOfRepetitions','DataBlockSize'),
        'TRACE':('ProtocolVersionTrace','ipAddressTrace','MaxHopCount','MaxSize')}
TABS={'PING':'diagnostics-ping-tab','TRACE':'diagnostics-tracert-tab'}
TABLE={'PING':'pingtrace','TRACE':'routehops'}
HEADERS={'PING':('Bytes','IP','Seq','TTL','Time'),'TRACE':('Hostname','Error code','RTT1 (ms)','RTT2 (ms)','RTT3 (ms)')}
MAX_BODY=500_000
TIMEOUT=25.0
POLL_INTERVAL=3.0
PRIVATE=tuple(IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))

class DiagnosticFormError(ValueError): pass


def valid_target(target):
    # The physical evidence covers offline LAN targets only. Public, reserved,
    # DNS, IPv6, broadcast, multicast and loopback are not enabled in candidate.
    try:
        addr=IPv4Address(target)
        return isinstance(target,str) and str(addr)==target and any(addr in x for x in PRIVATE) and addr.packed[-1] not in (0,255)
    except (ValueError,TypeError):return False


def payload(action,target,count,size):
    if action not in FIELDS or not valid_target(target) or type(count) is not int or type(size) is not int or size!=56:
        raise DiagnosticFormError('Unsupported diagnostic parameters')
    if not 1<=count<=(3 if action=='PING' else 2):raise DiagnosticFormError('Unsupported diagnostic limit')
    return {'action':action,'fromModal':'YES',**dict(zip(FIELDS[action],('IPv4',target,str(count),str(size))))}


def valid_payload(body):
    try:
        action=body['action'];f=FIELDS[action]
        if set(body)!={'action','fromModal','CSRFtoken',*f}:return False
        expected=payload(action,body[f[1]],int(body[f[2]]),int(body[f[3]]))
        return all(body[k]==v for k,v in expected.items())
    except (KeyError,ValueError,TypeError):return False


def _one(nodes, predicate):
    matches=[n for n in nodes if predicate(n)]
    if len(matches)!=1:raise DiagnosticFormError('Unexpected diagnostic schema')
    return matches[0]


def _number(text, maxval, *, integer=False, unit=''):
    pattern=r'\d{1,8}' if integer else r'\d{1,8}(?:\.\d{1,6})?'
    if not re.fullmatch(pattern+re.escape(unit),text):raise DiagnosticFormError('Unexpected diagnostic result')
    value=int(text.removesuffix(unit)) if integer else float(text.removesuffix(unit))
    if value>maxval:raise DiagnosticFormError('Unexpected diagnostic result')
    return value

@dataclass(frozen=True)
class Page:
    running:bool
    rows:tuple
    summary:tuple|None
    target_echo:str|None
    explicit_ongoing:bool


def parse_page(html,action,*,verify_controls=False):
    if not isinstance(html,str) or len(html)>MAX_BODY or action not in FIELDS:raise DiagnosticFormError('Unexpected diagnostic schema')
    nodes=_parse(html)
    if verify_controls:
        form=_one(nodes,lambda n:n.tag=='form' and n.attrs.get('method','').lower()=='post' and n.attrs.get('action') in (PATH,PATH[1:]))
        nodes=list(form.descendants())
    tab=_one(nodes,lambda n:n.tag=='fieldset' and n.attrs.get('id')==TABS[action])
    fields=list(tab.descendants()); f=FIELDS[action]
    controls=[n for n in fields if n.tag in ('input','select') and n.attrs.get('data-for')==action]
    if verify_controls:
        if len(controls)!=len(f) or {n.attrs.get('name') for n in controls}!=set(f):raise DiagnosticFormError('Unexpected diagnostic fields')
        proto=_one(controls,lambda n:n.tag=='select' and n.attrs.get('name')==f[0])
        if not any(n.tag=='option' and n.attrs.get('value')=='IPv4' for n in proto.descendants()):raise DiagnosticFormError('IPv4 unsupported')
    inputs=[n for n in controls if n.tag=='input' and n.attrs.get('name')==f[1]]
    if len(inputs)>1:raise DiagnosticFormError('Unexpected diagnostic fields')
    echo=inputs[0].attrs.get('value') if inputs else None
    if echo and not valid_target(echo) and not verify_controls:raise DiagnosticFormError('Unexpected diagnostic target echo')
    if not echo:echo=None
    button=_one(fields,lambda n:n.attrs.get('id') in ('send-config_'+action,'stop-config_'+action))
    running=button.attrs.get('id')=='stop-config_'+action
    if verify_controls and not running and (button.attrs.get('data-name')!='action' or button.attrs.get('data-value')!=action):raise DiagnosticFormError('Unexpected diagnostic action')
    statuses=[n.text() for n in fields if n.tag=='span' and n.attrs.get('id')=='Status:']
    if running and statuses not in ([],[''],['Ongoing']) or not running and any(x for x in statuses):raise DiagnosticFormError('Unverified diagnostic state')
    table=_one(fields,lambda n:n.tag=='table' and n.attrs.get('id')==TABLE[action])
    rows=[tuple(c.text() for c in tr.descendants() if c.tag in ('th','td')) for tr in table.descendants() if tr.tag=='tr']
    if not rows or rows[0]!=HEADERS[action] or len(rows)>9:raise DiagnosticFormError('Unexpected diagnostic table')
    entries=[]
    for row in rows[1:]:
        if len(row)!=5:raise DiagnosticFormError('Malformed diagnostic row')
        if action=='PING':
            if not valid_target(row[1]):raise DiagnosticFormError('Unexpected reply address')
            entries.append((_number(row[0],64,integer=True),row[1],_number(row[2],3,integer=True),_number(row[3],255,integer=True),_number(row[4],60000)))
        else:
            # Native trace response is Hostname, not always a numeric IP.
            # Do not interpret a hostname as proof of the requested target.
            if not re.fullmatch(r'[A-Za-z0-9._-]{1,253}',row[0]):raise DiagnosticFormError('Unexpected hop hostname')
            entries.append((row[0],_number(row[1],65535,integer=True),*(_number(t,60000) for t in row[2:])))
    summary=None
    if action=='PING':
        keys=('Success Count:','Failure Count:','Min Resp Time:','Max Resp Time:','Avg Resp Time:')
        values=[_one(fields,lambda n:n.tag=='span' and n.attrs.get('id')==k).text() for k in keys]
        summary=tuple(_number(v,3,integer=True) if i<2 else _number(v,60000,unit=' ms') for i,v in enumerate(values))
    return Page(running,tuple(entries),summary,echo,statuses==["Ongoing"])


def result(page,action,target,count):
    if page.running or page.target_echo not in (None,target):raise DiagnosticFormError('Diagnostic result not correlated')
    if action=='PING':
        success,failed,minimum,maximum,average=page.summary
        if success+failed!=count or len(page.rows)!=success or len({r[2] for r in page.rows})!=success or any(r[1]!=target or r[0]!=64 or r[2]>=count for r in page.rows) or not minimum<=average<=maximum:
            raise DiagnosticFormError('Diagnostic result not correlated')
        return {'status':'complete','sent':count,'received':success,'failed':failed,'min_ms':minimum,'max_ms':maximum,'avg_ms':average,'rows':page.rows}
    if not 1<=len(page.rows)<=count:raise DiagnosticFormError('Diagnostic result not correlated')
    reached=page.rows[-1][0]==target and page.rows[-1][1]==0
    return {'status':'complete','target_reached':True if reached else None,'hops':page.rows}
