> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# KAON PG2390G – Home Assistant

**Verzió:** 0.1.3 · **Típus:** Optikai ONT · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai adatok, kétsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ; egyes műveletek kísérletiek.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció a KAON PG2390G Telekom ONT-hoz. A PG2380G
modelltől eltérő natív REST API-t használ; a többi modem integrációját
nem módosítja. Másold a `custom_components/telekom_hgw_ont` mappát a
HA `/config/custom_components` mappájába, ellenőrizd a konfigurációt,
majd indítsd újra a HA-t. Az Integráció hozzáadása menüben keresd:
KAON PG2390G (ONT).

**Helyi hozzáférés:** gyári cím 192.168.1.1. Csak a saját, ellenőrzött,
elkülönített, nem ütköző című ONT-t használd. A HTTPS tanúsítvány SHA-256
ujjlenyomatát automatikusan rögzíti. A belépés után két külön natív végpont
modellazonosítóját és a készülék sorozatszámát ellenőrizzük.

- PON állapot, rendszer/firmware, üzemidő, memória, LAN/WAN címek és
  forgalmi számlálók, DHCP, Wi-Fi 2,4/5 GHz (fő- és vendéghálózat),
  Band Steering, MLO, energiaállapot és VoIP.
- Nem aktív PON esetén a nulla optikai értékek nem jelennek meg
  valós mérésekként. A firmware kalibrációja nélkül az optikai adatok
  csak nyers diagnosztikai értékek.
- Porttovábbítás: listázás, statikus szabály létrehozása és törlése, csak
  a tényleges helyi alhálózat másik privát IPv4-eszközére, külön
  megerősítéssel, ütközésvizsgálattal és konfiguráció-visszaellenőrzéssel.
- DMZ: külön megerősítés és minden bejövő internetes portra vonatkozó
  figyelmeztetés; az aktuális helyi alhálózaton belüli cél megadása
  szükséges. A kikapcsolás megőrzi a korábbi célcímet, de letiltja a DMZ-t.
- Band Steering ki/bekapcsolás ellenőrzött; a módosítás átmenetileg
  megszakíthatja a modem kezelőfelületét. Soha ne ismételd automatikusan
  a parancsot. A külön Wi-Fi-profil és rádió be/ki vezérlés kísérleti.
- KÍSÉRLETI funkciók: a próbapéldány webes kezelőfelülete külön Wi-Fi
  profil vagy közös steering profil módosításakor, sőt módosítás nélkül
  is időszakosan megszakadt. Az ismert natív Wi-Fi profil, főhálózat
  be/ki, újraindítás és gyári reset parancsok ezért kísérleti jelzéssel
  elérhetők, de tényleges működésük a tesztelt firmware-en nem
  ellenőrizhető. Csak vezetékes kapcsolatról, felügyelve használd.
  Aktív Band Steering esetén a közös 2,4/5 GHz profil állítható.
  Újraindítás és gyári reset csak külön, alaphelyzetben üres
  megerősítő jelölőnégyzettel; a reset után a lekérdezések szünetelnek
  az explicit Újracsatlakozásig. A parancs HTTP visszajelzése nem igazolja
  a tényleges újraindulást vagy resetet. Nincs automatikus ismételt írás.

A csomag nem tartalmaz valódi eszközjelszót, sorozatszámot vagy rögzített
modemválaszokat. Az integráció nem tárol Wi-Fi jelszót entitásban vagy
attribútumban. Az offline tesztek szintetikus mintaadatokat használnak.
A HA-nak közvetlen hálózati elérhetőség szükséges; a számítógépbe külön
csatlakoztatott labor ONT nem elérhető automatikusan.

**0.1.2:** Külön 2,4/5 GHz vendég Wi-Fi kapcsolók, SSID, jelszó, WPA2/WPA3/vegyes titkosítás. Ezek igazolt élő API-műveletek, függetlenek a fő Band Steeringtől. Csak elkülönített vendéghálózat módosítható router módban; a megfelelő főhálózat bekapcsolt állapota szükséges a vendég bekapcsolásához. Az elkülönítést és a mentett értékeket visszaellenőrizzük. A főhálózat korábbi kísérleti figyelmeztetése változatlan.

## 0.1.3 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

**Aktív Band Steering:** a 2,4/5 GHz fő SSID és a vegyes WPA2/WPA3 ↔ WPA3 külön írható. Az 5 GHz módosítása natívan a közös SSID/titkosítást is módosítja, a 2,4 GHz profil változatlan. Az aktív steering melletti jelszóírás nem igazolt és tiltott. Eltérő beállításokkal a roaming nem feltétlenül működik.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
