# Változásnapló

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
