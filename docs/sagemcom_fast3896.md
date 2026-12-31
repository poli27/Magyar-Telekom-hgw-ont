> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# Sagemcom F@st 3896 – Telekom Magyarország (Home Assistant)

**Közös kiadás:** 0.1.5 · **Típus:** DOCSIS 3.1 · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

DOCSIS csatornák, jelszint/SNR, események, Wi-Fi, router módban TCP/UDP porttovábbítás és DMZ.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Kísérleti helyi Home Assistant integráció. Alap: [gugahdl/haos-sagemcom-fast3896](https://github.com/gugahdl/haos-sagemcom-fast3896) v0.1.1, MIT License (Gustavo Duarte). A Telekom-változat a bejelentkezést, a HTTPS kapcsolatok kezelését és a DOCSIS/network mezőket bővíti.

**Tesztelt:** FAST3896_MAGYAR_sw23.83.19.23q-10 firmware, Home Assistant 2026.12.3, bridge mód. A helyi adatgyűjtés és a három legördülő működése élő eszközön igazolt. A későbbi 0.3.15 verzióban a router módú TCP/UDP porttovábbítás, DMZ és vendég SSID/kapcsolás is külön laborpéldányon, natív visszaolvasással igazolt. Az egyéb Wi-Fi funkciók ellenőrzésének korlátait az alábbi leírás és a változásnapló tartalmazza. A forgalmi és megszakítási adatok nem helyettesítik a szolgáltató hivatalos mérését.

## Fizikai laborvizsgálat, 2026-12-30 (új jelölt)

**FAST3896_MAGYAR_sw18.83.17.20i-2**, `routed` router mód, elkülönített Ethernet, koax/ISP nélkül. Pontos modellel, sorozatszámmal és CM MAC-cel igazolt fizikai eszköz. A korábbi `sw23.83.19.23q-10` bridge olvasási bizonyíték továbbra is érvényes; nem terjesztjük ki rá a mostani router-írási eredményeket.

- A natív XMO 2,4/5 GHz rádió be/ki, SSID és WPA2/vegyes WPA2-WPA3 mód módosítását és visszaállítását friss visszaolvasás igazolta, steering kikapcsolt állapotában. Steering konkrét `Device/WiFi/BandSteering/Enable` off/on és a teljes nem titkos alapállapot egyezése igazolt. A jelölt csak ezen pontos firmware-en, konfigurált azonosság, router mód és frissen ellenőrzött steering-off állapot mellett engedi a független rádió/név/titkosítás írásokat. A steering csak a konkrét egyértelmű natív úton engedélyezett.
- Jelszó módosítása és a címkés gyári jelszó visszaírása mindkét sávon XMO_NO_ERR választ adott, azonban a tényleges RF-klienscsatlakozás nem ellenőrzött. Az új jelölt ezért nem kínál jelszóírást és nem küld ilyen parancsot. A későbbi történeti szakaszok korábbi képességleírásai nem írják felül ezt a korlátot.
- Újraindítás: Device/reboot `{source:GUI}`, üzemidő 566 → 87 s, Soft/GUI natív ok és forrás. Gyári reset: Device/reinitialize `{RestoreMode:FACTORY}`, próba SSID eltűnt, címke szerinti SSID visszaállt, reboot count 12 → 2, azonos fizikai modem/pin. Mindkettő csak a pontos firmware és igazolt router mód mellett érhető el. Nem garantált más firmware-en.
- Natív LAN ping 3/3 csomag, min. 1,892 ms, átlag 1,908 ms, max. 1,934 ms. Trace két párhuzamos getEvents eseményből összeállított egy ugrás 0,729 ms; natív finishOK és cél IP. A jelölt kizárólag helyi privát IPv4 célra, friss LAN UID-val, kifejezett indítással, ismétlés nélkül használható; nincs automatikus diagnosztikai folyamat vagy új felületi gomb. Natív fizikai bizonyíték, a teljes HA-jelölt még offline ellenőrzött.
- A szolgáltatóhoz nem csatlakoztatott modem nem szolgáltat valódi DOCSIS-vonal- vagy internetes mérést. A natív API próbák nem a teljes Home Assistant-életciklus élő tesztjei.

## Telepítés

1. Készíts Home Assistant mentést. Azonos domainű korábbi integrációval nem telepíthető egymás mellé. Ha a jelenlegi változat működik, ne cseréld le mentés nélkül.
2. A ZIP `custom_components/telekom_hgw_ont` mappáját másold a HA `/config/custom_components/` mappájába.
3. Ellenőrizd a konfigurációt, majd indítsd újra a Home Assistantot.
4. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → Sagemcom F@st 3896 (Telekom HU).
5. Bridge módban általában `192.168.100.1`; router módban a modem saját helyi IPv4-címe (10.x, 172.16–31.x vagy 192.168.x). A HA gépéről a modem HTTPS webfelületének elérhetőnek kell lennie.
6. Add meg a modem saját helyi IPv4-címét és webes belépési adatait. Első telepítéskor a HA automatikusan lekéri a TLS tanúsítvány SHA-256 ujjlenyomatát, és az első helyi tanúsítványt rögzíti (trust on first use). A valódi bejelentkezés előtt két hitelesítő adat nélküli TLS kapcsolat során ellenőrzi az egyezést; a hitelesítő adatokat csak a rögzített tanúsítvánnyal küldi el. **Csak megbízható saját helyi hálózaton add meg a modemed címét.** Az automatikus lekérés sikertelensége esetén kézi ujjlenyomat megadása lehetséges. Helyi OpenSSL klienssel:
   ```sh
   openssl s_client -connect 192.168.100.1:443 -showcerts </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
   ```
   Router módban a fenti címet cseréld saját modemcímedre. Ellenőrizd, hogy valóban a saját modem tanúsítványa; a 64 hexadecimális számjegyet kettőspontokkal vagy anélkül illeszd be. A kliens az ujjlenyomatot minden kapcsolatkor ellenőrzi, és változás esetén nem küldi a hitelesítési adatokat. Nem kell nyilvános portot nyitni, tanúsítványellenőrzést kikapcsolni vagy a modemet módosítani.
7. Meglévő integráció esetén a tárolt ujjlenyomatot soha nem cseréli le automatikusan. Tanúsítványváltozáskor ellenőrizd a saját modemet, majd az Újrakonfigurálás menüben írd be az önállóan ellenőrzött új ujjlenyomatot; újrahitelesítés önmagában nem fogad el új tanúsítványt.

## Mért adatok és vezérlők

- DS 3.0, DS 3.1 és US legördülők a modem saját eszközlapján. Csatornaazonosító, frekvencia, sávszélesség, moduláció, SNR, jelszint, szimbólumsebesség, hibátlan/javítható/javíthatatlan kódszavak, 3.1 feltöltési profil – ha elérhetők.
- DOCSIS kezelőhálózati IP-cím, maszk, átjáró, IPv6-cím és előtag, időszerver, hálózati hozzáférés, szabvány, tanúsítványok, hővédelmi állapot.
- A modem saját WAN IPv4/IPv6 mezői. Bridge módban a publikus IP-t a másik router kapja; az integráció nem tünteti fel a modem privát kezelőhálózati IP-jét publikus címként.
- Wi-Fi 2,4/5 GHz állapot, SSID, csatorna, sávszélesség, titkosítás. Wi-Fi-jelszót nem olvas.
- Két Wi-Fi rádió be/ki kapcsoló, **kizárólag, ha a modem igazolt router módot és tényleges rádióállapotot jelent**. Bridge módban nem elérhetők. A kapcsoló csak az adott rádió Enable mezőjét módosítja, és visszaolvassa az állapotot. Nem módosítja a SSID-t, titkosítást vagy jelszót. A fizikai router módú kapcsolás a fent dokumentált firmware-en és steering OFF állapotban igazolt; ne kapcsolj ki olyan rádiót, amelyiken a HA hozzáférése múlik.
- A csatorna-legördülő kiválasztása csak helyi HA állapotot módosít, nem küld parancsot a modemnek.

Alap lekérdezési időköz 5 perc. Ha a modem egyidejű belépéseket nem enged, a webes kezelőfelület használata előtt ideiglenesen letiltható a HA-integráció, majd a webes kilépés után engedélyezhető.

Nem hivatalos Telekom- vagy Sagemcom-termék. Jelszó, eszköz-egyedi tanúsítvány, személyes hálózati adatok nincsenek a forráscsomagban. Az eredeti licenc megmaradt.

## 0.3.6
Mobilbarát, egysoros legördülők. DS jelszint: 🟢 |érték| ≤ 8 dBmV; 🟡 8 < |érték| ≤ 12; 🔴 |érték| > 12. US-re nem alkalmazzuk ezt a határértéket. A többi csatornaadat a kiválasztott csatorna attribútumaiban elérhető.

Feltöltési (US) jelszint: 🟢 32 dBmV-tól 50 dBmV alattig, 🟡 50–54 dBmV, 🔴 32 dBmV alatt vagy 54 dBmV fölött.

Az Utolsó sikeres lekérdezés időbélyeg csak sikeres modemadat-olvasáskor változik. A latest_attempt_ok attribútum jelzi az utolsó lekérdezés sikerét. Az időbélyeget a számlálókkal együtt tároljuk; 30 percnél régebbi dátumot a felületen érdemes piros figyelmeztetéssel kiemelni.

Egyetlen modem esetén az examples/freshness-card.yaml kártya az irányítópult tetejére illeszthető. Az opcionális examples/timestamp-backup-template.yaml blokk a template: lista része; az utolsó sikeres időpontot újraindításkor is megőrzi, ha a modem nem elérhető. A kártya a segédérzékelő tényleges entitásazonosítóját használja; eltérő azonosító esetén módosítsd. Több modemhez a szűrést külön kell beállítani.

Modem újraindítása: a gomb kizárólag kézi megnyomásra küldi a helyi gyári reboot parancsot, nincs automatikus ismétlés, és 3 percig védi a dupla indítást. A korábbi 0.3.6 verzióban a tényleges újraindítás még nem volt kipróbálva; a 2026-12-30-i, fent dokumentált fizikai router teszt igazolta. A példakártyán a gomb megnyomása előtt megerősítő ablak jelenik meg.

## 0.3.7

A letöltési adatmennyiség érzékelő új `ethernet_ports` attribútumában az egyes fizikai portok állapota, a modem által jelentett linksebesség, duplex beállítás, byte- és hibaszámlálók szerepelnek. A `power_sensors` és `temperature_sensors` attribútumok a szabványos, opcionális, ténylegesen mért adatokat tartalmazzák, ha az adott firmware támogatja. A tesztelt Telekom bridge módban két utóbbi nem adott értéket; a névleges értékeket nem használjuk mérésként.

A modem eseménynaplója az integráció beállításaiban választható. Az utolsó kábelkapcsolati hiba érzékelő `log` attribútumában legfeljebb az utolsó 10 bejegyzés szerepel, a 24 órás hibaszámláló pedig az észlelt DOCSIS-kapcsolati hibákat számolja. A példakártyákban cseréld a modem entitásazonosítóit a sajátodra.

## 0.3.8

Az integráció Konfigurálás menüjében külön-külön választható a 2,4 GHz-es vagy 5 GHz-es hálózat neve és jelszava. A változtatás csak igazolt router módban, a konkrét művelet megerősítése után történik. A Wi-Fi jelszó nem kerül HA-entitásba, konfigurációs opcióba vagy naplóba. A WPA2-Personal jelszó 8–63 nyomtatható ASCII karakter; a név legfeljebb 32 UTF-8 bájt. A név visszaolvasással ellenőrizhető; a jelszóparancs elfogadását a modem jelzi, tényleges csatlakozással ellenőrizendő. Kapcsolatvesztés esetén nincs automatikus ismétlés. A router módú tényleges írás még nem tesztelt; a bridge mód tiltása és a szimulált műveletek ellenőrizve. Vezetékes kapcsolatról állítsd be; a két sáv szinkronizálása mindkettőt érintheti.

## 0.3.9

Új telepítéskor az integráció bejegyzésének címe a fogaskerék mellett jelzi a Wi-Fi-beállításokat. Meglévő telepítésnél a bejegyzés hárompontos menüjében az Átnevezés menüponttal hozzáadható a felirat az eszköz vagy entitás átnevezése nélkül.

## 0.3.10

A Wi-Fi beállítások felirata egyértelműen megnevezi a fogaskerék gombot, és nyíllal mutat rá.


### 0.3.14 — NAT és DMZ (csak olvasás)
- IPv4 porttovábbítás és DMZ diagnosztikai szenzorok: kizárólag igazolt router módban elérhetők.
- Bridge módban vagy ismeretlen API esetén nem olvas NAT adatot; nem mutat hamis nulla értéket.
- A router módú natív API még külön laboratóriumi modemen ellenőrizendő. Nincs új NAT/DMZ írási művelet.
- Telepítés után újraindítás szükséges; saját, ellenőrzött modem SHA-256 tanúsítvány-ujjlenyomat szükséges.
- Offline teszt: `python tests/test_nat_data.py`.

### 0.3.17

- Automatikus SHA-256 TLS ujjlenyomat-lekérés az első telepítéskor, kézi fallback, változatlan pinning és meglévő tanúsítványok kézi újrakonfigurálása.

### 0.3.16

- HTTPS device-management link corrected; API transport unchanged.

### 0.3.15
Routed FAST3896_MAGYAR: verified model, serial and CM MAC guard. TCP/UDP single-port forwarding add/delete, description and enable changes, DMZ enable/disable with explicit confirmation; settings only, no external reachability claim. Guest 2.4/5 GHz SSID and enable switch with unchanged AP isolation, no guest password/security mutation (credential readback not verified). Bridge mode remains read-only/unavailable for these controls; existing DOCSIS data, logging and dashboard remain unchanged.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.

## Szerzői jog és licenc

A [gugahdl/haos-sagemcom-fast3896](https://github.com/gugahdl/haos-sagemcom-fast3896) eredeti MIT licencét és Gustavo Duarte szerzői megjelölését változatlanul megőriztük. A Telekom-változat módosításai: Bálint Pál / poli27 (2026), MIT licenc. A `LICENSE` fájl az eredeti upstream licencszöveget tartalmazza.
