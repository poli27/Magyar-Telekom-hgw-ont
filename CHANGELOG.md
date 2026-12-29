# Változásnapló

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
