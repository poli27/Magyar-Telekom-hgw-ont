"""Small bounded RFC6455 text-only client over explicitly pinned local TLS."""
from __future__ import annotations
import base64,hashlib,hmac,ipaddress,json,os,socket,ssl,struct
MAX_BODY=2_500_000
NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
class TransportError(Exception):pass

def private_ipv4(host):
    try:return any(ipaddress.IPv4Address(host) in n for n in NETWORKS)
    except (ValueError,TypeError):return False

def context():
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);ctx.check_hostname=False;ctx.verify_mode=ssl.CERT_NONE
    return ctx

def tls_socket(host,port,pin=None):
    if not private_ipv4(host) or port not in (443,8000):raise TransportError("Invalid local modem address")
    sock=None;tls=None
    try:
        sock=socket.create_connection((host,port),timeout=10)
        tls=context().wrap_socket(sock,server_hostname=host)
        fingerprint=hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
        if pin is not None and not hmac.compare_digest(fingerprint,pin):
            raise TransportError("Certificate mismatch")
        tls.settimeout(35)
        return tls,fingerprint
    except (OSError,ValueError,TransportError):
        if tls:tls.close()
        elif sock:sock.close()
        raise TransportError("Unable to establish verified TLS") from None

def discover(host):
    one,a=tls_socket(host,443)
    one.close()
    two,b=tls_socket(host,8000,a)
    two.close()
    if not hmac.compare_digest(a,b):raise TransportError("Interfaces have different certificates")
    return a

class WebSocket:
    def __init__(self,host,pin):
        self.sock=None
        self.reader=None
        try:
            self.sock,_=tls_socket(host,8000,pin)
            self.reader=self.sock.makefile("rb")
            key=base64.b64encode(os.urandom(16)).decode("ascii")
            request=("GET / HTTP/1.1\r\nHost: "+host+":8000\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     "Origin: https://"+host+"\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "+key+"\r\n\r\n")
            self.sock.sendall(request.encode("ascii"))
            status=self._line()
            if not status.startswith("HTTP/1.1 101 "):raise TransportError("WebSocket upgrade refused")
            hdr={}
            for _ in range(64):
                line=self._line()
                if not line:break
                name,sep,value=line.partition(":")
                if not sep or name.lower() in hdr:raise TransportError("Malformed upgrade headers")
                hdr[name.lower()]=value.strip()
            else:raise TransportError("Excessive upgrade headers")
            accept=base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()).decode()
            if not hmac.compare_digest(hdr.get("sec-websocket-accept",""),accept) or hdr.get("upgrade","").lower()!="websocket" or "upgrade" not in [v.strip() for v in hdr.get("connection","").lower().split(",")] or "sec-websocket-extensions" in hdr:
                raise TransportError("Invalid WebSocket upgrade")
        except (OSError,ValueError,TransportError):
            self.close()
            raise TransportError("WebSocket handshake failed") from None

    def _line(self):
        raw=self.reader.readline(8193)
        if not raw or len(raw)>8192 or not raw.endswith(b"\r\n"):raise TransportError("Invalid HTTP header")
        return raw[:-2].decode("iso-8859-1")

    def _read(self,n):
        if not 0<=n<=MAX_BODY:raise TransportError("Frame too large")
        raw=self.reader.read(n)
        if len(raw)!=n:raise TransportError("Incomplete frame")
        return raw

    def _write_frame(self,opcode,payload):
        if len(payload)>MAX_BODY:raise TransportError("Frame too large")
        n=len(payload)
        head=bytes([0x80|opcode])
        if n<126:head+=bytes([0x80|n])
        elif n<65536:head+=bytes([0x80|126])+struct.pack("!H",n)
        else:head+=bytes([0x80|127])+struct.pack("!Q",n)
        mask=os.urandom(4)
        self.sock.sendall(head+mask+bytes(b^mask[i%4] for i,b in enumerate(payload)))

    def request(self,payload):
        try:
            self._write_frame(1,json.dumps(payload,separators=(",",":"),ensure_ascii=False).encode("utf-8"))
            result=bytearray();started=False
            for _ in range(128):
                a,b=self._read(2);fin=bool(a&128);opcode=a&15
                if a&112 or b&128:raise TransportError("Unsupported server frame")
                n=b&127
                if n==126:n=struct.unpack("!H",self._read(2))[0]
                elif n==127:n=struct.unpack("!Q",self._read(8))[0]
                if n>MAX_BODY or len(result)+n>MAX_BODY:raise TransportError("Frame too large")
                data=self._read(n)
                if opcode==8:raise TransportError("WebSocket closed")
                if opcode in (9,10):
                    if not fin or n>125:raise TransportError("Invalid control frame")
                    if opcode==9:self._write_frame(10,data)
                    continue
                if (opcode==1 and not started) or (opcode==0 and started):
                    started=True;result.extend(data)
                    if fin:return json.loads(bytes(result).decode("utf-8"))
                else:raise TransportError("Unexpected frame")
            raise TransportError("Too many WebSocket frames")
        except (OSError,ValueError,UnicodeError,TransportError):
            raise TransportError("WebSocket exchange failed") from None

    def close(self):
        if self.reader:
            try:self.reader.close()
            except OSError:pass
            self.reader=None
        if self.sock:
            try:self.sock.close()
            except OSError:pass
            self.sock=None
