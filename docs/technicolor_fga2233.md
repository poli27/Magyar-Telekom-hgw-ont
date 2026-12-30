> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# Technicolor FGA2233 – Telekom optikai ONT 0.1.3

**Közös kiadás:** 0.1.4 · **Típus:** GPON · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai és hálózati adatok, fő- és vendég-Wi-Fi, Band Steering, újraindítás és gyári visszaállítás.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Független, magyar nyelvű Home Assistant custom integration. A Sagemcom integrációt nem módosítja. A szükséges ONT-nek elérhetőnek kell lennie a Home Assistant helyi hálózatáról.

1. Másold a `custom_components/telekom_hgw_ont` könyvtárat a Home Assistant `/config/custom_components/` mappájába.
2. Indítsd újra a Home Assistantot az általad választott időpontban.
3. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → **Technicolor FGA2233 (Telekom ONT)**.
4. Add meg a saját vagy engedéllyel használt teszt ONT helyi IPv4 címét, admin felhasználónevét és jelszavát. A rendszer automatikusan lekéri és rögzíti a helyi TLS tanúsítvány SHA-256 ujjlenyomatát. A belépés kizárólag az elfogadott tanúsítvánnyal, a modem saját SRP protokollján keresztül történik.
5. Az entitások automatikusan a megfelelő eszközhöz kerülnek. Az alap frissítési idő 60 másodperc, az integráció beállításaiban 30–3600 mp-re módosítható.

Elérhető adatok a firmware válaszaitól függően: rendszerinformációk, CPU/memória, üzemidő, GPON kapcsolat és optikai jelszint, transceiver hőmérséklet, feszültség és lézeráram, WAN/LAN/DHCP, Wi-Fi (2,4/5 GHz, vendéghálózat, Band Steering, titkosítási mód), kezelőfelület WAN-diagnosztikája és interfészenkénti számlálók. Ha az optikai kapcsolat hiányzik, a `-99 dBm` helyettesítő érték nem tényleges mérés; az entitás ismeretlen értéket mutat a valódi mérésig. A nem elérhető mezőkhöz nem talál ki adatot.

Az integráció nem teszi HA-entitásba a Wi-Fi, PPPoE vagy modem adminisztrátori jelszavakat. Nem kerül lemezre az ONT teljes válasza, nem továbbít adatot külső szolgáltatásnak. A HA saját konfigurációs bejegyzése tárolja a felhasználó által megadott admin adatokat a szokásos HA-integrációknak megfelelően; a HA biztonsági mentését kezeld bizalmasan. A v0.1.0 csak olvasó volt; a 0.1.1 vezérlési lehetőségeit az alábbi fejezet írja le.

A labor ONT optikai jel nélkül is kezelhető. HA és ONT között elérhetőség szükséges: a PC külön Ethernet csatlakozásán elérhető IP nem automatikusan érhető el a HA gépről. Közös hálózathoz csatlakoztatás előtt ügyelj az ONT DHCP-szerverére és a már meglévő router IP-címének ütközésére.

Teszt: `python3 tests/test_ont.py` (szintetikus SRP szerveroldali ellenőrző teszt, HTML-mintaadatok, irányonkénti számlálók, hiányzó GPON értékek, jelszómezők kizárása).

## Fizikai laborvizsgálat, 2026-12-30 (új jelölt)

FGA2233MAG, HW GCNT-R, firmware **19.5.1031-4361010-20230802150847**, optika nélkül, PON NoSignal és WAN Disabled. Az anonim SRP-család felismerés nem pontos modellazonosítás; a hitelesített eszközazonosító ellenőrzése külön szükséges.

- A 2,4 GHz fő SSID/jelszó/titkosítás és rádió, 5 GHz független SSID/jelszó, valamint mindkét vendégprofil módosítása és helyreállítása fizikailag visszaolvasással igazolt. A 5 GHz titkosítás módosításakor WPS 0→1 változás történt, az aktív steering melletti 5 GHz rádió kikapcsolása pedig letiltotta a steeringet. Ezeket a jelölt konzervatívan tiltja: 5 GHz független titkosítás nem írható, aktív/unknown steering mellett 5 GHz rádió nem írható. A 2,4 GHz titkosítás csak az ellenőrzött WPA2 és vegyes WPA2/WPA3 módokra korlátozott.
- Újraindítás: POST válasz kapcsolatvesztés miatt bizonytalan, de üzemidő 1162 → 50 s és User Initiated ok, azonos modem/pin igazolt. Gyári reset: próba SSID eltűnt, gyári címke SSID visszaállt, uptime 91 s, Factory Reset ok. A pin megváltozott; közvetlen fizikai azonosítás után új bizalmi rögzítés történt. Nem automatikus pin-csere.
- Natív ping 3/3, átlag 1 ms; trace egy ugrás, hostname és error code 0; a jelölt API fizikai újrapróbája is sikeres. A hostname nem bizonyítja a cél numerikus IP-egyezését. Kizárólag privát IPv4 célra, explicit művelet, korlátozott darabszám/méret/ugrás, véges várakozás, nincs automatikus ismétlés vagy új felületi gomb. A teljes HA-életciklus nem igazolt.
- A fizikai teszt a v0.1.3 Wi-Fi kontrollmódszereit használta külön Ethernet kötésű és egyszeri hitelesített munkamenetben; ismételt belépések HTTP 503-at okoztak. Nem állítunk minden HA per-call műveletre zavartalan teljesítést. Az elveszett írás-válasz után nincs automatikus újrapróba. ISP-jelszint, WAN sebesség és IPv6 mérések nem igazoltak.

## 0.1.1 – vezérlés

A **Wi-Fi 2,4 GHz rádió** és **Wi-Fi 5 GHz rádió** kapcsoló külön vezérelhető. Csak az aktuálisan ellenőrzött, írható natív firmware-űrlap mellett aktívak. A Home Assistant integráció fogaskereke → Wi-Fi 2,4 vagy 5 GHz alatt állítható a hálózat neve, új Wi-Fi-jelszava, WPA2/WPA3 titkosítása és (2,4 GHz) a Band Steering. Aktív Band Steering mellett az 5 GHz-es hálózat önálló SSID/jelszó/titkosítás módosítása tiltott.

Az alkalmazás minden egyes módosításhoz friss, hitelesített helyi űrlapot kér le, a nem módosított mezőket megőrzi, és az ONT natív SRP-munkamenetkulcsával, külön véletlen IV-ket használó AES-256-CBC titkosítással menti a PSK-mezőket. Az inaktív RADIUS mezőket változatlanul továbbítja; sem ezek, sem a Wi-Fi jelszavak nem kerülnek HA-entitásokba, naplóba vagy opciókba. Mentés után visszaolvassa az új értéket. Bizonytalan kimenetelnél nem küld automatikusan újabb mentést.

**ONT újraindítása** és **Gyári visszaállítás** külön konfigurációs menüpont, kezdetben üres megerősítő jelölőnégyzettel. A gyári visszaállítás minden konfigurációt törölhet. A visszaállítási parancs elküldése után (akkor is, ha a válasz bizonytalan) a HA lekéréseit tartósan szünetelteti. Az **Újracsatlakozás / új belépési adatok** menüpontban új jelszó és újonnan ellenőrzött tanúsítvány megadása után, sikeres belépés esetén indul újra a lekérdezés. A gyári visszaállításhoz nincs közvetlen, megerősítést megkerülhető kapcsoló vagy gomb.

Tesztparancsok: `python3 tests/test_ont.py`, `python3 tests/test_controls.py`, `python3 tests/test_ha_flow.py`. Az első kettő szintetikus ONT protokollt, az utolsó HA opciós képernyőket modellez, nem egy futó HA példányt. A 0.1.0 élő olvasási próba és a HA konfiguráció-ellenőrzés sikeres volt.

Élő, külön vezetékes labor ONT-próba: a tulajdonos gyári visszaállítása utáni új TLS-tanúsítványt és a címkén lévő eszközazonosító MAC-címet ellenőriztük. A Python adapterrel a 2,4 GHz-es SSID, Wi-Fi-jelszó, WPA-titkosítás és rádióállapot ideiglenes módosítása, majd eredeti értékének visszaállítása mind sikeres és visszaellenőrzött volt. A további 5 GHz-es teszt még a SAVE előtt kapcsolatprobléma miatt megállt; nem küldtünk további változtatást. A 5 GHz-es és Band Steering vezérlés, újraindítás és gyári visszaállítás szintetikus protokolltesztje sikeres. A számítógépes laborpróbán a helyi Python cryptography hiánya miatt ugyanazt az AES-256-CBC/PKCS7 műveletet a Windows .NET könyvtárával hajtottuk végre; a csomag eredeti cryptography megvalósításának offline tesztje is sikeres. A HA saját hálózatáról történő élő konfigurálás még hátravan.

## 0.1.2 – külön vendéghálózat

A 2,4 és 5 GHz vendég Wi-Fi AP külön kapcsolóval kapcsolható, a fő Wi-Fi rádió bekapcsolt állapota és elkülönített, ellenőrzött személyes titkosítás szükséges. A vendéghálózat neve és jelszava mindkét sávon csak kikapcsolt vendég AP esetén módosítható. A két kulcsmező egyazon ellenőrzött értéket kap; a többi fő- és vendégprofil friss, csak helyi munkamenetben tárolt ellenőrző olvasása változatlan eredményét ellenőrzi. Nem küld újabb mentést bizonytalan eredmény esetén.

A kikapcsolt vendégprofil titkosítása WPA2-Personal és vegyes WPA2/WPA3-Personal között váltható, az eredeti egyező PSK/SAE kulcsok megőrzésével. A kapcsoló és név/jelszó írás kizárólag az élőben ellenőrzött WPA2 állapotban engedélyezett.

## 0.1.3 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
