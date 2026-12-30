> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# Vantiva FGA2235MAG (Telekom Magenta Home Box) – Home Assistant 0.1.1

**Közös kiadás:** 0.1.4 · **Típus:** GPON · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai és hálózati adatok, két fő- és vendég-Wi-Fi, Band Steering.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció a FGA2235MAG optikai ONT-hoz. **Nem** a FGA2233 integráció felülírása. Másold a custom_components/telekom_hgw_ont mappát a HA custom_components mappájába, ellenőrizd a konfigurációt, majd választott időpontban indítsd újra a HA-t. Az Integráció hozzáadása menüben keresd: Vantiva FGA2235 (Telekom ONT).

A gyári helyi cím 192.168.1.1, a modem saját admin felhasználójával. A saját vagy engedéllyel használt teszteszköz helyi TLS tanúsítványának SHA256-ujjlenyomata automatikusan rögzül. Az ONT natív SRP kölcsönös hitelesítését használja. Az integráció az admin rendszeroldalon az FGA2235 gyártói azonosítót, Technicolor gyártót, Magenta Home Box terméknevet, a tényleges sorozatszámot és MAC-címet ellenőrzi; más modellre vagy eltérő azonosítójú modemre nem ír.

Diagnosztika: rendszer/firmware/hardver/bootloader/üzemidő, CPU/memória, GPON állapot, Rx/Tx, optikai hőmérséklet/áram/tápfeszültség, WAN/LAN/DHCP és diagnosztikai interfészadatok, Wi-Fi fő és vendég hálózatok. A modem által no-signal esetben jelzett -99 dBm nem tényleges mérés; nem jelenítünk meg kitalált adatot.

A két vendég-Wi-Fi külön natív űrlap. WPA2 és vegyes WPA2/WPA3 személyes biztonság, elkülönítés és egyenlő, érvényes meglévő PSK/SAE kulcs szükséges, működő fő rádió mellett. Név/jelszó/titkosítás írás csak letiltott vendég AP alatt; vegyes módú bekapcsolás laborban igazolt. A mentés az egész natív űrlapot használja, a nem módosított mezőket megőrzi, és az eredeti kulcsmezők AES-CBC/PKCS7 titkosítása az SRP munkamenetkulccsal történik. Visszaolvasás ellenőrzi az egész célformát és a másik három űrlapot. WPA3-only vagy nyílt/gyenge hálózat nem engedélyezett.

A Wi-Fi és admin jelszavak nem kerülnek HA-entitásba, naplóba vagy megosztható csomagba. A Home Assistant saját konfigurációs bejegyzése tárolja a felhasználó által megadott admin adatokat; a HA biztonsági mentése bizalmas. A külön PC Ethernetre kötött labor ONT nem feltétlenül érhető el közvetlenül a HA gépről. Közös hálózaton ügyelj a címütközésekre és a DHCP-re.

Offline tesztek: python -m unittest discover -s tests -q – szintetikus protokoll és HA opciós képernyő ellenőrzések, nem futó HA példányt jelentenek. Bizonytalan mentést soha nem ismétlünk automatikusan.

A két fő rádió és Band Steering külön kapcsolóval kezelhető. Az utolsó aktív fő rádió nem kapcsolható ki, hogy a konfigurálási elérhetőség megmaradjon. A Band Steering váltása natívan módosíthatja a közös 2,4 GHz-es hálózatnevet és megjelenítheti/elrejtheti az 5 GHz önálló profilját. A két fő profil neve, egyező PSK/SAE-jelszava és WPA2/vegyes WPA2-WPA3 titkosítása csak kikapcsolt Band Steering mellett külön állítható. NAT/DMZ/újraindítás/gyári reset ezen a modellen még nincs élőben igazolva, ezért nem engedélyezett.

## 0.1.1 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
