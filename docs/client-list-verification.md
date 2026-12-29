# Klienslisták tesztelési jegyzete (forrástervezet)

Élő, külön LAN-kábellel csatlakoztatott laboratóriumi eszközökön, csak olvasással ellenőrizve. Minden sikeres próba során a saját vezetékes teszt-PC valódi IPv4- és MAC-címe egyezett a modem natív táblájában. A tesztadatok és hitelesítő adatok nem kerülnek a repóba.

| Modell | Natív forrás | Ellenőrzött séma / állapot |
|---|---|---|
| FGA2233 | GET /modals/ipv6devices-modal.lp | 11 oszlop, LAN port, zöld aktív, kapcsolódás időtartama/bérlet |
| FGA2235 | GET /modals/ipv6devices-modal.lp | egyező 11 oszlop, PC IP/MAC; gyártási sorozatszám 11 karakter is lehetséges, pontos GPON/MAC egyezéssel |
| F@st 5670 | XMO getValue Device/Hosts/Hosts | Active bool, HostName, PhysAddress, IPAddress, IPv4Addresses/IPv6Addresses, InterfaceType, fizikai LAN port; LeaseTimeRemaining, ActiveLastChange üres |
| PG2390G | GET /api/int/device-list | active 1/0, hostName, macAddress, ipAddress lista, interfaceType LAN/Wi-Fi, remainingLease |
| PG2380G | seBatch Get Device.Hosts.Host. | Active 1/0, HostName, PhysAddress, IPv4Address/IPv6Address numerikus map, Ethernet/Other, natív ActiveLastChange (modemórától függ) |
| F@st 3896 | XMO getValue Device/Hosts/Hosts (router mód) | Active bool, HostName/PhysAddress, IPv4Addresses/IPv6Addresses, Ethernet PHY1, DHCP lease; nem hálózati USB és üres inaktív sor elhagyva |
| CG3000 | GET /api/device/info/dhcpv4 + /api/device/info/arptable | DHCPv4 hostname/IP/MAC/expires + br0 ARP korreláció; aktivitás és fizikai LAN/Wi-Fi nem bizonyított, DHCPv6 üres és nem igazolt nemüres séma |
| CG3006 | WSS UBUS webdevice.dhcp/get_devices | result.leased_devices: ip, mac, name; nincs aktivitás/idő/interfész, nem aktív kliensszám |

A PG2390G firmware átmenetileg elérhetetlenné válhatott olvasás közben; az elfogadott teszt a modell+azonosító ellenőrzése után sikeres volt. Nem állítunk tényleges Wi-Fi kliensváltást vagy kapcsolatindítási időt olyan adatokból, amelyek azt nem tartalmazzák.

## Nem ellenőrzött klienslista

- **F@st 5655v2 AC**: a felhasználó döntése alapján a kifutó típus klienslista-tesztje elmaradt. Az eredeti integráció és mérések/vezérlők megmaradnak; klienslista nem jelenik meg ellenőrzött adatként.

Mind a nyolc tesztelt készülék natív eszközlistájában a vezetékes teszt-PC IPv4/MAC egyezett. A CG3000/CG3006 bérleti/ARP-listából nem számolunk aktív klienst, a F3896 bridge módját nem szkenneljük. A táblázat csak adminisztrátori felületen jelenik meg; nincsenek egyedi kliens-entitások vagy diagnosztikai exportban kliensadatok.
