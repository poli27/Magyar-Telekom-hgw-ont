> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# Sagemcom F@st 5670 (Telekom optikai ONT) – Home Assistant

**Közös kiadás:** 0.1.6 · **Típus:** Optikai ONT · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai adatok, Wi-Fi és vendéghálózat, TCP porttovábbítás, DMZ, karbantartás.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció, 0.1.2, a Telekom Fast5670AX / SGFm firmware-hez.
A 3896, FGA2233 és CG3000 integrációt nem módosítja. Másold a
`custom_components/telekom_hgw_ont` mappát a HA `/config/custom_components`
mappájába, ellenőrizd a konfigurációt, majd indítsd újra a HA-t. Az
Integráció hozzáadása menüben keresd a Sagemcom F@st 5670 (ONT) nevet.

**Csak megbízható elkülönített helyi hálózat.** A tesztelt firmware HTTP-t
használ HTTPS nélkül. A nyilvános belépési JavaScript SHA-256 lenyomata
segít észlelni a felület változását, de nem TLS-tanúsítvány, nem igazolja
a modem azonosságát és nem teszi titkosítottá a kapcsolatot.
Ne tedd ki WAN-ra, ne használj ütköző IP-címet. A gyári IP 192.168.1.1.
A helyi HTTP-eléréshez nem kell külön képernyő.
Belépés után a válaszolt modell, firmware és sorozatszám ellenőrzése
kötelező; más eszközön a parancsok nem futnak le.

- Optikai állapot, GPON, vételi/adási jelszint dBm, hőmérséklet, feszültség,
  optikai és Ethernet számlálók; a hibás/no-signal értékek nem lesznek valós
  mérésként megjelenítve.
- Rendszer, firmware, üzemidő, CPU/memória, LAN/WAN IP-válaszok, PPP állapot,
  Ethernet link/sebesség/duplex, Wi-Fi rádiók és profilok.
- Csak az aktuálisan igazolt router mód, megfelelő profil-hozzárendelés
  és firmware által visszaadott támogatott beállítások esetén történik írás.
  Az ellenőrzött WPA2-Personal, WPA2/WPA3-Personal és WPA3-Personal módok
  között az aktív kulcsot megőrzi; vegyes módnál mindkét kulcsot visszaellenőrzi.
  A Band Steering állapota csak olvasható; a labor eszköz a bekapcsolást
  nem erősítette meg, ezért egyik irányú módosítás sem érhető el a HA-ban.
  Vezetékes hozzáférés szükséges. A Wi-Fi jelszó nem lesz HA-entitás,
  attribútum vagy HA-integrációs opció.
- Újraindítás és gyári reset kizárólag külön megerősítő jelölőnégyzettel.
  A reset után a lekérések szünetelnek, amíg az Újracsatlakozás menüben
  nem ellenőrzöd az új belépési adatokat. Bizonytalan írás nem ismétlődik.
- Az ONT-t el kell érnie magának a HA-nak; a számítógéphez közvetlenül
  csatlakoztatott elkülönített tesztmodem nem érhető el automatikusan a HA-ból.

A csomag nem tartalmaz valódi eszközjelszót, sorozatszámot vagy rögzített
modemválaszokat. Az offline tesztek szintetikus mintaadatokat használnak.

**0.1.1:** Önálló 2,4/5 GHz vendéghálózat kapcsoló (AP és SSID együtt), WPA2 SSID és jelszó módosítása, titkosítás kijelzése; külön vendég alhálózat igazolása, nem módosítja az izolációt. TCP porttovábbítás, statikus felhasználói szabályok létrehozása és törlése, külön megerősítés. UDP írás nem igazolt. DMZ külön megerősítéssel, meglévő rejtett DMZ sor módosítása, sohasem törlése; cél csak a modem aktuális privát LAN alhálózatán lévő másik eszköz. A DMZ az összes bejövő portot kiteheti; a mentés nem igazolja a külső elérhetőséget.

## 0.1.2 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A modem natív helyi HTTP protokollját használja, a nyilvános firmware marker és az egyedi eszközazonosító ellenőrzése megmarad. Nincs külön HTTP-jóváhagyási képernyő.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
