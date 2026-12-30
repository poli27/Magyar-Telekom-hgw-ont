"""Bounded native FAST3896 LAN diagnostics; schema verified on lab firmware."""
from ipaddress import IPv4Address,IPv4Network
import math,re
PRIVATE=tuple(IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
UID='Device/IP/Interfaces/Interface[Alias="IP_BR_LAN"]/@uid'
LAN='Device/IP/Interfaces/Interface[Alias="IP_BR_LAN"]/IPv4Addresses'
class Invalid(ValueError):pass

def valid_target(target):
    try:
        a=IPv4Address(target)
        return isinstance(target,str) and str(a)==target and any(a in n for n in PRIVATE) and a.packed[-1] not in (0,255)
    except (ValueError,TypeError):return False

def params(kind,target,uid,lan):
    try:
        ip,mask=lan;net=IPv4Network((ip,mask),strict=False);a=IPv4Address(target)
        if kind not in ('ping','traceRoute') or not valid_target(target) or a not in net or a in (IPv4Address(ip),net.network_address,net.broadcast_address) or type(uid) not in (str,int) or not re.fullmatch(r'[1-9][0-9]{0,5}',str(uid)):raise Invalid('Unsupported diagnostic route')
        return {'Host':target,'Count':3 if kind=='ping' else 2,'Protocol':'IPv4','Interface':'Device.IP.Interface.'+str(uid)}
    except (ValueError,TypeError):raise Invalid('Unsupported diagnostic route') from None

def rpc(rows,target):
    try:
        if len(rows)!=1 or str(rows[0]['id'])!='0' or rows[0]['error']['description']!='XMO_NO_ERR':raise Invalid()
        callbacks=rows[0]['callbacks']
        if len(callbacks)!=1 or callbacks[0]['xpath']!='Device' or callbacks[0]['result']['description']!='XMO_NO_ERR':raise Invalid()
        p=callbacks[0]['parameters']
        if p['IPAddressUsed']!=target:raise Invalid()
        return p
    except (KeyError,IndexError,TypeError,Invalid):raise Invalid('Unexpected diagnostic callback') from None

def parse_ping(rows,target):
    p=rpc(rows,target)
    try:
        sent=p['PacketsTransmitted'];received=p['PacketsReceived']
        if type(sent) is not int or sent!=3 or type(received) is not int or not 0<=received<=3:raise Invalid()
        minimum,avg,maximum=(float(p[x]) for x in ('RoundTripMin','RoundTripAvg','RoundTripMax'))
        if not all(math.isfinite(x) for x in (minimum,avg,maximum)) or not 0<=minimum<=avg<=maximum<=10000:raise Invalid()
        return {'status':'complete','sent':sent,'received':received,'min_ms':minimum,'avg_ms':avg,'max_ms':maximum}
    except (ValueError,TypeError,KeyError):raise Invalid('Unexpected ping result') from None

def fragments(events):
    if not isinstance(events,list) or len(events)>16:raise Invalid('Unexpected diagnostic events')
    out=[]
    for event in events:
        if not isinstance(event,dict) or str(event.get('id'))!='1' or event.get('type')!='RPC' or event.get('xpath')!='Device':continue
        try:text=event['parameters']['value']['EventString']
        except (KeyError,TypeError):raise Invalid('Malformed trace event') from None
        if not isinstance(text,str) or not 1<=len(text)<=512:raise Invalid('Malformed trace event')
        out.append(text)
    return out

def parse_trace(rows,events,target):
    p=rpc(rows,target)
    if p.get('RoundTripAvg')!='finishOK':raise Invalid('Trace not completed')
    text=''.join(fragments(events));t=re.escape(target)
    if not re.match(r'^traceroute to '+t+r' \('+t+r'\), 2 hops max, \d+ byte packets\n',text):raise Invalid('Trace target not correlated')
    hops=[]
    for line in text.splitlines()[1:]:
        m=re.fullmatch(r'\s*([12])\s+([0-9.]+) \(([0-9.]+)\)\s+(\d+(?:\.\d+)?) ms\s*',line)
        if not m or m[2]!=m[3] or not valid_target(m[2]) or int(m[1])!=len(hops)+1:raise Invalid('Incomplete or unexpected trace hop')
        rtt=float(m[4]);
        if not 0<=rtt<=10000:raise Invalid('Unexpected trace timing')
        hops.append({'hop':int(m[1]),'ip':m[2],'rtt_ms':rtt})
    if not hops:raise Invalid('Missing trace hops')
    return {'status':'complete','target_reached':hops[-1]['ip']==target,'hops':hops}
