> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# KAON PG2390G – Home Assistant

**Közös kiadás:** 0.1.6 · **Típus:** Optikai ONT · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai adatok, kétsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ; a vezérlések igazolt firmware- és üzemmódkorlátokhoz kötöttek.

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
- Fő Wi-Fi: 2026-12-30-i, szolgáltatóhoz nem csatlakoztatott, vezetékes fizikai labor-ONT, firmware **1.0.6**. Mindkét sáv külön Enable, SSID, Password és WPA2/vegyes WPA2-WPA3 beállításának módosítása és egyenkénti visszaállítása natív ACK + friss visszaolvasással igazolt. A jelszó visszaolvasása konfigurációs bizonyíték, nem RF-klienscsatlakozási mérés.
- Steering: natív ki/be parancs időtúllépést adott, a friss olvasás mégis igazolta a beállított állapotot. A teljes nem titkos profil-egyezés nem igazolt a steering visszakapcsolása után, ezért a jelöltben a steering írás és az aktív steering melletti független főprofil-írás tiltott. A főprofilok írása csak pontos 1.0.6 firmware, igazolt konfigurált azonosító, router mód és kikapcsolt steering mellett engedett; mindkét sáv friss visszaolvasása védi a nem módosított mezőket. Nincs automatikus ismételt írás.
- 8 másodperces HTTP socket időkorlát a fizikai firmware-nél rövidnek bizonyult; a jelölt 25 másodpercet alkalmaz. A natív labor transport külön kötött, tartós HTTPS kapcsolata nem azonos a jelölt HA teljes életciklusával.
- Natív újraindítás: POST HTTP 200, azonos fizikai modem és tanúsítvány, üzemidő 579 → 177 másodperc. A karbantartási parancsok csak pontos firmware, router mód, konfigurált azonosság és külön megerősítés mellett; válasz önmagában nem igazol eredményes karbantartást. Gyári reset: natív POST HTTP 200, előzetes SSID-marker eltűnt, mindkét sáv gyári címke szerinti SSID-prefix és jelszó egyezett (csak memóriában ellenőrizve), steering bekapcsolva, azonos fizikai modem és pin, uptime 183 s. Az első boot utáni login HTTP500 volt, majd rendeződött; a jelölt nem ismétli automatikusan a resetet. A lekérdezések szünetelnek az explicit újracsatlakozásig.
- Natív ping: a GUI alapértelmezett négy csomagos, 56 bájtos, 2000 ms lekérés 4/4 választ, 1,204 ms átlagot adott helyi labor-PC felé. A 3 csomagos, 500 ms próbát a firmware elutasította. Traceroute: 500 ms, max. 2 ugrás, 1 helyi ugrás 1,102/1,153 ms, köztes hiányzó RTT. A natív API-jelölt csak explicit, az igazolt LAN-alhálózat privát IPv4-céljára fut; nincs nyilvános IP, DNS, IPv6, automatikus ismétlés vagy új kezelőfelületi gomb. A teljes HA-jelölt élő diagnosztikai tesztje még szükséges. A WAN nevű natív interfészparaméter nem bizonyít internetelérést.

A csomag nem tartalmaz valódi eszközjelszót, sorozatszámot vagy rögzített
modemválaszokat. Az integráció nem tárol Wi-Fi jelszót entitásban vagy
attribútumban. Az offline tesztek szintetikus mintaadatokat használnak.
A HA-nak közvetlen hálózati elérhetőség szükséges; a számítógépbe külön
csatlakoztatott labor ONT nem elérhető automatikusan.

**0.1.2:** Külön 2,4/5 GHz vendég Wi-Fi kapcsolók, SSID, jelszó, WPA2/WPA3/vegyes titkosítás. Ezek igazolt élő API-műveletek, függetlenek a fő Band Steeringtől. Csak elkülönített vendéghálózat módosítható router módban; a megfelelő főhálózat bekapcsolt állapota szükséges a vendég bekapcsolásához. Az elkülönítést és a mentett értékeket visszaellenőrizzük. A főhálózat legújabb, firmware-specifikus korlátait feljebb ismertetjük.

## 0.1.3 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

**Aktív Band Steering:** a korábbi natív SSID/titkosítás megfigyelései nem igazolják a teljes profil mellékhatás-mentességét; a jelöltben ezek az írások tiltottak. A fenti laboreredmények nem a teljes HA-integráció futó életciklusának tesztjei.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
