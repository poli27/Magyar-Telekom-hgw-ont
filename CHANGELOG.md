# Változásnapló

## 0.1.7

- A Band Steering bekapcsolása előtt a CG3006 (1.01.41), az FGA2233 és az F@st 3896 támogatott felületén a kikapcsolt rádiók visszakapcsolnak. A CG3000 a két fő Wi-Fi-hálózatot együtt engedélyezi. A mentést állapotellenőrzés követi. Megszakításkor egy rádió már bekapcsolva maradhat. Ellenőrizd az állapotot.
- Az F@st 3896 ellenőrzött firmware-én aktív Band Steering mellett a közös Wi-Fi-jelszó módosítható. A modem nyugtázását követően próbáld ki a csatlakozást.
- A gyári visszaállításhoz a megerősítés mellett a RESET szó beírása is szükséges.
- A szűrt hibanapló az érintett Wi-Fi-műveletet is jelzi. A KAON kábelmodem-verzió külön mezőt kapott.
- Az Android-alkalmazásban a funkciókat valódi modemeken próbáltuk ki. A Home Assistant-integráció módosításait automatizált tesztekkel, köztük szimulált modemválaszokkal ellenőriztük. Az új vezérléseket vezetékes kapcsolatról próbáld ki.

## 0.1.6
- Kaon PG2380G (MT-MD6-t12): az új firmware natív bejelentkezése és az eszközazonosítás támogatása. A 2026-12-31-i közösségi hardverteszten a csatlakozás sikeres volt.
- Ennél a firmware-nél a modell, firmware és üzemidő olvasható; a beállításmódosítások nem részei a kiadásnak. A korábbi firmware-ek támogatása változatlan.

## 0.1.5
- F@st 5655v2: a natív XMO_AUTHENTICATION_ERR (16777223) felismerése a kérés szintű általános hiba előtt; hibás jelszó esetén újrahitelesítés. A munkamenetkorlát külön hibakategória marad.
- F@st 5670: a Band Steering csak olvasható, mindkét irányú írás letiltva a nem igazolt bekapcsolás miatt. Az állapotérzékelő megmarad.
- Új offline regressziós tesztek a hitelesítési válaszra és az írás tiltására; egyéb modemvezérlések változatlanok.

## 0.1.4
- A közös hitelesítési adapter és az opcionális oldalsáv/fault-report modulok betöltésének háttérszálra helyezése; a HA aszinkron életciklus a megfelelő eseményhurokban marad. Offline regresszió az importszál és az opcionális modulhiba kezelésére.
- Gyorskeresés: első az igazolt helyi átjáró, egyértelmű forrás-IPv4 és szigorú pozitív modell/TLS-bizonyíték; ismeretlen vagy ütköző jelekből nem következtet modellt. SRP esetén csak a család azonosítható anonim módon. A teljes keresés az igazolt helyi tartományon belül az átjárót priorizálja, változatlan címszám-korláttal.
- F@st 3896 (`FAST3896_MAGYAR_sw18.83.17.20i-2`, routed): fizikai natív rádió/SSID/WPA2↔vegyes és steering visszaolvasási bizonyíték. A független fővezérlések csak pontos firmware, modemazonosság, router mód és steering OFF mellett; a jelszóírási ACK nem RF-bizonyíték, ezért tiltott. A karbantartás pontos firmware-hez kötött; fizikai reboot és gyári reset igazolt.
- PG2390G (`1.0.6`, router): mindkét főprofil natív kapcsolás/SSID/jelszó/titkosítás és egyenkénti helyreállítás visszaolvasással igazolt. Aktív steering melletti független írás és steering-írás tiltott a nem igazolt teljes profil-visszaállítás miatt. 25 másodperces socket időkorlát, szigorú két sávos visszaolvasás. Fizikai reboot és gyári reset igazolt; a natív HTTP 200 szerződést javítottuk.
- FGA2233 (`19.5.1031-4361010-20230802150847`): fizikai Wi-Fi és karbantartási eredmények; a 5 GHz titkosítás tiltott a WPS-mellékhatás miatt, aktív/ismeretlen steering mellett a 5 GHz rádió tiltott; 2,4 GHz titkosítás csak ellenőrzött WPA2/vegyes mód. A valódi reboot/reset utáni állapotot külön igazoltuk.
- Három modell belső, kifejezetten indított, helyi IPv4 ping/traceroute API-jelöltje: igazolt natív paraméterek, véges várakozás, friss eredmény-ellenőrzés, automatikus újrapróbálkozás és új HA gomb nélkül. A FGA2233 jelölt diagnosztikai adaptert fizikailag is újrateszteltük; a F3896/PG2390G új adapterek jelenleg offline regresszióval ellenőrzöttek, natív hardveres protokollbizonyítékkal.
- A próbák elkülönített, fizikai modemeken, ISP nélkül történtek; nem jelentenek teljes optikai/DOCSIS/WAN mérési vagy teljes Home Assistant-életciklus bizonyítékot. A CG3006 újabb kiegészítő laborvizsgálata külön marad. A közös integráció verziója, oldalsáv cache-útvonala és támogatási naplója 0.1.4.

## 0.1.3
- F@st 3896: a Bridge mód érzékelő megjelenik a HGW eszközoldalán; a korábbi entitásazonosítók, valamint a felhasználó által beállított rejtett és letiltott állapotok megmaradnak.
- A többi modem Wi-Fi engedélyezési beállításainak és a ténylegesen elérhető natív működési állapotjelzéseinek egyértelmű megkülönböztetése a felületen; az ellenőrzött modellfüggő vezérlők változatlanok.
- **F@st 3896 #1 javítás**: a natív Bridge mód és a profil együttes értékelése; ismert bridge jelzés esetén Bridge ON, hiányzó vagy ismeretlen profilnál biztonságosan nem elérhetők a router-only fő/vendég Wi-Fi, NAT/DMZ és klienslista. A Wi-Fi állapot a natív rádióműködési állapot, nem a mentett Enable bit; a DOCSIS-adatok és entitásazonosítók megmaradnak. Az ismert natív frontend hash ellenőrzése több biztonságos link/cache-buster változatnál működik; a kézi típusválasztás megmarad.
- **Elérhetőség ellenőrzése**: egyetlen, felhasználó által jóváhagyott privát IPv4 kezelőcím jelszó nélküli, korlátozott HTTP/HTTPS ellenőrzése. Nyilvános modemazonosítás, válaszoló nem azonosított felület és ellenőrzött kapcsolati hibakategóriák megkülönböztetése; optikai ONT PPPoE passthrough és koaxiális HGW bridge problémák célzott útmutatója, automatikus routermódosítás nélkül.
- **Teljes hálózati keresés**: külön, rendszergazda által jóváhagyott egyszeri keresés a HA ténylegesen engedélyezett privát IPv4 alhálózatán. Legfeljebb egy /24 szelet, 254 cím, nyolc forráscímhez kötött segéd és 60 másodperces hálózati időkeret; nincs jelszó, internetes keresés vagy beállításmódosítás. Folyamatjelzés és részleges találatok, a gyors keresés és kézi IP változatlanul elérhető.
- **Telekom hibabejelentés**: opcionális, helyben tárolható MT ügyfél-azonosító és kapcsolattartási adatok a sikeres kezdeti csatlakozás után, meglévő modemnél egyszeri, kihagyható felajánlással. Csak rendszergazda számára, szerkeszthető és törölhető; a HA biztonsági mentései tartalmazhatják a megadott adatokat.
- Szerkeszthető hibabejelentés-előnézet, frissességjelzés, modell/firmware, elérhető DOCSIS vagy optikai mérések és szűrt helyi hibakódok. A személyes adatok csak külön jóváhagyással kerülnek bele; a fejlesztői diagnosztika továbbra sem tartalmazza őket.
- Külön megerősítéssel másolható vagy helyben letölthető .txt és el nem küldött .eml levéltervezet. Levélküldés nincs; a címzettel megnyitható a saját levélkezelő vagy a Telekom hivatalos online hibabejelentése.
- A fejlesztői diagnosztikai JSON a három kábelmodem összes elérhető DS 3.0/3.1 és US 3.0/3.1 csatornáját tartalmazza, külön jelszinttel, SNR-rel, frekvenciával, modulációval/profillal, támogatott hibaszámlálókkal és igazolt zárolással, mérési időponttal és frissességgel. A nem mért adatok, helyettesítő jelszintek, nyers szövegek és ügyféladatok nem kerülnek bele.
- A meglévő HA integrációs bejegyzések és modemvezérlők megmaradnak; nincs újrakonfigurálási kényszer.

## 0.1.2
- **HGW/ONT keresése**: helyi átjáró és ismert modem-kezelőfelületi címek célzott, korlátozott, jelszó nélküli ellenőrzése; kézi IP-megadás megmarad.
- Nyolc modem natív klienslistája (FGA2233, FGA2235, F5670, F3896 router módban, CG3000, CG3006, PG2380G, PG2390G); a két Kaon kábelmodem DHCP/ARP adataiból nem következtetünk online állapotra. F5655v2 klienslistája nem ellenőrzött, az integráció megmarad.
- Adminisztrátori oldalról letölthető, tisztított diagnosztikai JSON és első csatlakozási hibánál szűrhető HGW hibakód/stádium a HA naplóban.
- Az ismétlődő F3896 csatornaválasztók csak akkor maradnak a panelen, ha a teljes megfelelő csatornatáblázat hiányzik; a HA-entitások változatlanok.
- Vantiva FGA2235: 10 vagy 11 karakteres gyártási sorozatszám támogatása, változatlan pontos GPON/MAC identitás-ellenőrzéssel.
- A korábbi integrációbejegyzések és vezérlők megmaradnak.

## 0.1.1
- Automatikus, egyetlen **Telekom HGW és ONT** oldalsávpanel, több modem támogatásával.
- Modellfüggő áttekintés, DS 3.0/3.1 és US 3.0/3.1 csatornatáblák, önálló SNR/jelszint-színezés, optikai és Ethernet-adatok, tápfeszültség/hőmérséklet, eseménynapló és porttovábbítási lista.
- Utolsó sikeres lekérdezés és 30 perces elavultsági jelzés.
- A meglévő HA-entitások pontos registry azonosítóinak használata, Wi-Fi kikapcsolás/újraindítás előtt külön megerősítéssel.
- A 0.1.0 integrációbejegyzések, entitások és natív modemadapterek megmaradnak. Nem kell újra bejelentkezni vagy új integrációt felvenni.
- Offline regresszió, panel-életciklus és JavaScript DOM tesztek.

Frissítés: Marketplace (HACS) → Magyar Telekom HGW és ONT → Frissítés → Home Assistant újraindítása. A panel a HA-adminisztrátoroknak automatikusan megjelenik.

## 0.1.0
- Kilenc modemmodell egyetlen helyi HA-integrációban, modellfüggő diagnosztika és ellenőrzött vezérlők.
