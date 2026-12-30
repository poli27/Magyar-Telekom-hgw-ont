"""Explicit, local PG2390G native diagnostics from firmware 1.0.6 archive."""
from ipaddress import IPv4Address,IPv4Network
import re
PATHS={'ping':'/api/int/diagnostics/ping','traceroute':'/api/int/diagnostics/traceroute'}
PRIVATE=tuple(IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
TIMEOUT=25.0

class Invalid(ValueError):pass

def valid_target(target):
    try:
        a=IPv4Address(target)
        return isinstance(target,str) and str(a)==target and any(a in n for n in PRIVATE) and a.packed[-1] not in (0,255)
    except (ValueError,TypeError):return False

def local_target(target,ip,mask):
    try:
        net=IPv4Network((ip,mask),strict=False);a=IPv4Address(target)
        return valid_target(target) and a in net and a not in (net.network_address,net.broadcast_address,IPv4Address(ip))
    except (ValueError,TypeError):return False

def payload(kind,target):
    if kind not in PATHS or not valid_target(target):raise Invalid('Unsupported diagnostic target')
    params={'host':target,'ip_protocol':'ipv4','interface':'wan','timeout':2000 if kind=='ping' else 500}
    params.update(repeatCount=4,dataBlockSize=56) if kind=='ping' else params.update(maxHopCount=2)
    return {'action':'start','params':params}

def valid_payload(path,body):
    try:
        kind=next(k for k,v in PATHS.items() if v==path)
        expected=payload(kind,body['params']['host'])
        return body==expected and all(type(body['params'][k]) is type(v) for k,v in expected['params'].items())
    except (StopIteration,TypeError,KeyError,Invalid):return False

def state(kind,data):
    if not isinstance(data,dict):raise Invalid('Unexpected diagnostic state')
    text=data.get('ResultsFile','')
    if not isinstance(text,str) or len(text)>16384:raise Invalid('Unexpected diagnostic output')
    status=data.get('DiagnosticsState')
    if status=='None' and (kind!='ping' or data.get('PingState')=='None'):return 'idle',text
    if status=='Complete' and (kind!='ping' or data.get('PingState')=='Complete'):return 'complete',text
    # Native GUI treats Not_Complete as running; unknown state is never success.
    if kind=='ping' and data.get('PingState')=='Not_Complete' or kind=='traceroute' and status in ('Requested','InProgress','Running','Not_Complete'):return 'running',text
    raise Invalid('Unknown diagnostic status')

def parse(kind,text,target):
    if not isinstance(text,str) or len(text)>16384 or not valid_target(target) or not text.rstrip().endswith('test done'):raise Invalid('Incomplete native diagnostic result')
    t=re.escape(target)
    if kind=='ping':
        if not re.match(r'^PING '+t+r' \('+t+r'\) 56\(84\) bytes of data\.',text):raise Invalid('Unexpected ping target')
        stats=re.search(r'^4 packets transmitted, ([0-4]) received, (\d{1,3}(?:\.\d+)?)% packet loss, time \d+ms$',text,re.M)
        if not stats:raise Invalid('Unexpected ping summary')
        received=int(stats[1]);loss=float(stats[2]);
        if loss!=(4-received)*25:raise Invalid('Inconsistent ping summary')
        result={'status':'complete','sent':4,'received':received,'loss_percent':loss}
        rtt=re.search(r'^rtt min/avg/max/mdev = (\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?) ms$',text,re.M)
        if received:
            if not rtt:raise Invalid('Missing ping timing')
            minimum,average,maximum,deviation=map(float,rtt.groups())
            if not 0<=minimum<=average<=maximum<=10000:raise Invalid('Inconsistent ping timing')
            result.update(min_ms=minimum,avg_ms=average,max_ms=maximum)
        return result
    if kind=='traceroute':
        if not re.match(r'^traceroute to '+t+r' \('+t+r'\), 2 hops max, \d+ byte packets',text):raise Invalid('Unexpected trace target')
        hops=[]
        for line in text.splitlines()[1:-1]:
            m=re.fullmatch(r'\s*([12])\s+([0-9.]+) \(([0-9.]+)\)\s+(.+)',line)
            if not m or m[2]!=m[3] or not valid_target(m[2]) or int(m[1])!=len(hops)+1:raise Invalid('Unexpected trace hop')
            bits=re.findall(r'(?:\*|\d+(?:\.\d+)? ms)',m[4]);
            if len(bits)!=3 or re.sub(r'(?:\*|\d+(?:\.\d+)? ms)|\s','',m[4]):raise Invalid('Unexpected trace timings')
            values=tuple(None if x=='*' else float(x[:-3]) for x in bits)
            if any(x is not None and not 0<=x<=10000 for x in values):raise Invalid('Unexpected trace timings')
            hops.append({'hop':int(m[1]),'ip':m[2],'rtt_ms':values})
        if not hops:raise Invalid('Missing trace hops')
        return {'status':'complete','target_reached':hops[-1]['ip']==target,'hops':hops}
    raise Invalid('Unknown diagnostic')
