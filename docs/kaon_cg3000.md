> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# KAON CG3000 – Home Assistant 0.1.2

**Közös kiadás:** 0.1.5 · **Típus:** DOCSIS 3.1 · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

DOCSIS diagnosztika, fő Wi-Fi, TCP/UDP porttovábbítás, DMZ, karbantartás.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Független magyar nyelvű, helyi Home Assistant-integráció a Telekom KAON CG3000 (DOCSIS 3.1) kábelmodemhez. Az eredeti Sagemcom és Technicolor integrációkat nem módosítja.

## Telepítés

1. Másold a `custom_components/telekom_hgw_ont` mappát a HA `/config/custom_components/` könyvtárába.
2. A megfelelő időpontban indítsd újra a Home Assistantot.
3. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → **KAON CG3000 (DOCSIS)**.
4. Add meg a HA gépéről elérhető, saját vagy engedéllyel használt tesztmodem elkülönített helyi IPv4 címét, admin felhasználónevét és jelszavát. **A modem gyári 192.168.0.1 címe ütközhet a fő routerrel! Ne kösd a tesztmodemet közös DHCP-hálózatra és ne használd a fő router címét.** Az integráció megköveteli a modem elkülönített elérésének megerősítését és a TLS-tanúsítvány SHA-256 ujjlenyomatának automatikus rögzítését. A bejelentkezési adatok csak az ellenőrzött Kaon hitelesítési felületre küldhetők.

## Adatok és vezérlés

* Rendszer- és DOCSIS eszközadatok, hőmérséklet, üzemidő, hálózati állapot, WAN/LAN, IPv4/IPv6, DNS, indulási állapotok, interfészenként külön adatforgalom és hibaszámláló.
* DOCSIS 3.0 és 3.1 letöltési, illetve feltöltési csatornák külön listában, csatornánként jelszint/SNR színezéssel. A nem lockolt, 0 Hz-es sor nem mérés; nem jelenítünk meg hozzá hamis jelszintet. A legördülő helyi megjelenítés, semmit nem módosít a modemen.
* 2,4/5 GHz és vendéghálózatok megfigyelt technikai beállításai. Wi-Fi-jelszó, RADIUS-kulcs, hitelesítési token vagy teljes modemválasz soha nem lesz HA-entitás.
* A két elsődleges Wi-Fi hálózat külön kapcsolója csak a frissen ellenőrzött, teljes írható natív űrlap mellett érhető el.
* Integráció beállításai → sávonként hálózatnév, új Wi-Fi-jelszó, igazolt WPA2-Personal (PSK2/AES) mód, Band Steering. A nem igazolt titkosítási módokat nem kapcsoljuk be. Aktív Band Steering mellett a név és új jelszó mindkét sávra érvényes; a különálló 5 GHz profil csak kikapcsolt Band Steering esetén módosítható. A gyári GUI a Band Steering váltásakor a 2,4 GHz-es nevet is módosítja. Eltérő vagy nem kiolvasható kulcsok/titkosítás esetén az egyesítés tiltott.
* Minden Wi-Fi mentés egy új, eredeti natív JSON-űrlap, a két rádió és mind a négy WLAN paramétereinek megőrzésével. A modem saját, helyi tokenhez tartozó AES-128-CBC mechanizmusa kódolja az aktív Wi-Fi-kulcsokat. A teljes formátum és a valódi kulcs hiányában az írás tiltott. A mentés után legfeljebb 25 másodperces, csak olvasó visszaellenőrzés történik; bizonytalan eredménynél nincs újabb automatikus PUT.
* **Újraindítás** és **Gyári visszaállítás** külön, kezdetben üres megerősítő jelölőnégyzettel ellátott integrációs beállítás. A gyári visszaállítás minden konfigurációt törölhet. A parancs elküldése után akkor is tartósan szünetel a HA modemlekérése, ha a válasz bizonytalan. Az **Újracsatlakozás / új belépési adatok** menüben új admin jelszó és külön tanúsítvány-jóváhagyás, sikeres belépés után engedélyezi újra a lekérést.

Az integráció nem módosítja a HA gépének vagy a routernek a hálózatát. Az adminisztrátori adatokat a HA saját konfigurációs bejegyzése tárolja; a HA biztonsági mentése bizalmas.

## Tesztelt firmware és korlátok

Firmware 1.02.54, CG3000 REV: V1.2 laborpéldány. A különálló tesztmodem hitelesített helyi API olvasása, a teljes Wi-Fi JSON formával végzett ideiglenes SSID módosítás majd eredeti értékének visszaállítása, és az újraindítási kérés HTTP200 nyugtázása, majd a modem visszatérése és alacsony üzemidője élő protokollvizsgálaton igazolt. A koaxiális csatlakozás nélküli készülék időnként újraindult, ezért a hiányos válaszokat és a hiányzó kulcsmezőket az integráció nem tekinti írhatónak. Ezen a modemen további fizikai írási teszt nem történt a HA integrációból. A gyári visszaállítás egyetlen, a tulajdonos által kifejezetten engedélyezett próbaparancsát a külön laborpéldány HTTP200 válasszal nyugtázta. A HA integrációból nem történt gyári visszaállítás; nincs automatikus visszaállítás vagy újrapróbálkozás.

Offline ellenőrzések: `python3 tests/test_kaon.py`, `python3 tests/test_ha_flow.py`. A HA saját futó példányán a tényleges beállítás csak a modem ütközésmentes helyi elérését követően lehetséges.

**0.1.1:** Élő modemmel igazolt TCP/UDP egyportos porttovábbítás, megtekintés, létrehozás és törlés pontos natív összetett azonosítóval; DMZ beállítása és kikapcsolása (üres cél-IP). Mindkét művelet külön megerősítést, igazolt CG3000 REV: V1.2 modellt, sorozatszámot, CM MAC-címet, router/NAT Enabled módot és tényleges privát LAN alhálózatot igényel. A külső internetes elérhetőség nem igazolt. Vendég Wi-Fi 2,4/5 GHz meglévő adatai csak olvashatók; a natív teljes Wi-Fi űrlap vendégmódosítása nem ellenőrzött, a gyári nyílt vendéghálózatot nem kapcsoljuk be.

## 0.1.2 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
