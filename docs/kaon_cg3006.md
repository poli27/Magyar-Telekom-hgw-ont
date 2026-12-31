> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# KAON CG3006 DOCSIS – Home Assistant

**Közös kiadás:** 0.1.5 · **Típus:** DOCSIS 3.1 · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

DOCSIS diagnosztika, Wi-Fi profilok, Band Steering, karbantartás.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció a KAON CG3006 Telekom kábelmodemhez. Az előző
CG3000 modelltől eltérő natív protokollt használ. Másold a
`custom_components/telekom_hgw_ont` mappát a HA `/config/custom_components`
mappájába, ellenőrizd a konfigurációt, majd indítsd újra a HA-t.
Az Integráció hozzáadása menüben keresd: KAON CG3006 (DOCSIS).

**Csak a saját, megbízható elkülönített helyi modemhez.** A gyári
192.168.0.1 cím ütközhet a fő routerrel vagy más DHCP-kiszolgálóval.
Ne csatlakoztasd ütköző című tesztmodemként a normál hálózathoz.
A beállításkor a 443 (HTTPS) és 8000 (WSS) port azonos, SHA-256
tanúsítványlenyomatát automatikusan rögzíti. A kód a belépés után ellenőrzi a
CG3006 eszközazonosítót és a kábelmodem inicializálása után a CM
MAC-címet/sorozatszámot. Inicializálás közben részleges olvasás
lehetséges, de írás nem.

## Funkciók

- DOCSIS állapot, üzemidő, hőmérséklet, DS 3.0/3.1 és US csatornák,
  jelszint, SNR, kódszóhibák; külön olvasható csatornasorok.
- DS jelszint: ±8 dBmV zöld, ±12-ig sárga, azon kívül piros;
  US: 32–49,9 zöld, 50–54 sárga, ezeken kívül piros;
  SNR 36 dB alatt piros. Nem zárolt 0 Hz-es csatornák nem mérésként jelennek meg.
- Rendszeridő, üzemidő, memóriakihasználás, CPU load, WAN/LAN és
  Ethernet interfészek állapota és számlálói, Wi-Fi főhálózat/vendég
  hálózatok, bridge mód.
- Router módban a külön profilok SSID-je, jelszava és WPA2, WPA3, illetve
  WPA2/WPA3 módja módosítható. Aktív Band Steering mellett előbb kapcsold
  ki a steeringet; a profilok megfelelő egységesítése után állítsd vissza.
  A steering átírhatja az SSID-ket. A változtatásokhoz vezetékes kapcsolódás
  javasolt.
- A Wi-Fi rádió be/ki kapcsoló jelenleg nem írható: a labor modemen a
  letiltási parancs utáni natív apply nem volt megbízható. Az aktuális
  rádióállapot olvasható.
- Újraindítás kizárólag külön megerősítő jelölőnégyzettel. A modem
  azonnal bontja a WSS kapcsolatot, ezért a parancs után ellenőrizd
  az újraindulást; ne ismételd automatikusan.
- Gyári reset csak külön, alaphelyzetben üres megerősítő jelölőnégyzettel.
  A modem a parancs után azonnal bontja a WSS-kapcsolatot. Ne ismételd.
  A megerősített reset után a lekérdezések
  szünetelnek, amíg az Újracsatlakozás menüben új belépési adatokat
  és tanúsítványt nem hagysz jóvá.

A jelszavak nem kerülnek HA-entitásokba, attribútumokba vagy módosítási
opciókba. A csomag nem tartalmaz valódi eszközjelszót, sorozatszámot,
tanúsítványt vagy élő válaszfelvételt. Az integráció tesztjei szintetikus
mintaadatokat használnak. A HA-nak magának kell elérnie a modemet;
a számítógépbe közvetlenül dugott próbapéldányt nem éri el automatikusan.

## 0.1.1 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
