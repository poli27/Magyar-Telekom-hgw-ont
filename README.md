<p align="center"><img src="custom_components/telekom_hgw_ont/brand/icon@2x.png" alt="Magyar Telekom HGW és ONT projekt emblémája" width="124"></p>

# Magyar Telekom HGW és ONT – Home Assistant

[![Marketplace (HACS) – hozzáadás](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=poli27&repository=Magyar-Telekom-hgw-ont&category=integration)

**Egy integráció, kilenc HGW- és ONT-típus.** Egyetlen telepítésből több külön modem is felvehető. A Home Assistant helyi hálózatán lekérdezi az adott eszköz saját natív kezelőfelületét; ahol igazolt, beállításokat is módosíthat. Független, magyar nyelvű közösségi projekt, nem hivatalos Telekom termék.

## Támogatott modemek

| Modell | Hozzáférés | Főbb képességek |
|---|---|---|
| [Sagemcom F@st 3896](docs/sagemcom_fast3896.md) | DOCSIS 3.1 | DS/US, SNR, jelszintek, események, Wi-Fi, router módban TCP/UDP porttovábbítás és DMZ |
| [Technicolor FGA2233](docs/technicolor_fga2233.md) | GPON | Optikai adatok, fő- és vendég-Wi-Fi, Band Steering, újraindítás és gyári reset |
| [Vantiva FGA2235MAG](docs/vantiva_fga2235.md) | GPON | Optikai adatok, fő- és vendég-Wi-Fi, Band Steering |
| [KAON CG3000](docs/kaon_cg3000.md) | DOCSIS 3.1 | DOCSIS diagnosztika, fő Wi-Fi, TCP/UDP porttovábbítás, DMZ, karbantartás |
| [KAON CG3006](docs/kaon_cg3006.md) | DOCSIS 3.1 | DOCSIS diagnosztika, Wi-Fi profilok, Band Steering, karbantartás |
| [KAON PG2380G Tuning Box](docs/kaon_pg2380g.md) | XGS-PON | Optikai adatok, háromsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ, karbantartás |
| [KAON PG2390G](docs/kaon_pg2390g.md) | Optikai ONT | Optikai adatok, kétsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ; egyes műveletek kísérletiek |
| [Sagemcom F@st 5670 MT](docs/sagemcom_fast5670.md) | Optikai ONT | Optikai adatok, Wi-Fi és vendéghálózat, TCP porttovábbítás, DMZ, karbantartás |
| [Sagemcom F@st 5655v2 AC](docs/sagemcom_fast5655v2.md) | GPON | Optikai adatok, Wi-Fi és vendéghálózat, Band Steering, TCP/UDP porttovábbítás, DMZ |

A modellspecifikus dokumentáció részletezi a tesztelt firmware-eket és az eltérő képességeket. Olyan mezőt, amely nincs a modem válaszában, az integráció nem talál ki.

## Telepítés a Marketplace (HACS) segítségével

1. Nyisd meg a **Beállítások → Marketplace (korábban HACS)** menüt. A Marketplace a Home Assistant 2026.11 óta beépített funkció, külön HACS telepítése nem szükséges. Ehhez az integrációhoz legalább HA 2026.12.0 szükséges. [Hivatalos Marketplace útmutató](https://www.home-assistant.io/integrations/marketplace/).
2. A Marketplace jobb felső sarkában válaszd a **Hozzáadás linkből (Add from link)** lehetőséget. Add meg a `https://github.com/poli27/Magyar-Telekom-hgw-ont` címet; ha kéri, válaszd az **Integráció** típust, és csatlakoztasd a GitHub-fiókodat. A katalógusfelvétel még folyamatban van.
3. Készíts Home Assistant mentést. Nyisd meg a **Magyar Telekom HGW és ONT** tárolót, válaszd a **Telepítés (Install)** lehetőséget, majd szükség esetén indítsd újra a HA-t.
4. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → **Magyar Telekom HGW és ONT**.
5. Válaszd a **HGW/ONT keresése** lehetőséget, ha nem ismered az IP-címet, vagy az **IP-cím kézi megadása** lehetőséget, majd add meg a modem admin felhasználónevét és jelszavát.
6. Az integráció megpróbálja felismerni a modellt a nyilvános helyi kezelőfelület alapján; a két Technicolor/Vantiva SRP-modell esetén azonos hitelesítési protokollból, egy belépés után ellenőrzi a pontos típust. Ha nincs elég azonosító információ, válaszd ki a matricán szereplő modellt. Nem próbálkozik több külön protokollal ugyanazzal a jelszóval.
7. Ha van másik modemed, ugyanitt újabb bejegyzést adhatsz hozzá. Minden modem saját vezérlőket és érzékelőket kap.

A HA gépének kell elérnie a modem helyi kezelőfelületét. Egy közvetlenül a számítógépbe csatlakoztatott labor eszközt a HA nem ér el automatikusan. CG3000/3006 esetén külön ellenőrizd az IP-címet, mert az megegyezhet a fő routeredével.

#### HGW/ONT keresése

A keresés csak külön kérésre indul, és legfeljebb hat címet ellenőriz párhuzamosan: a HA engedélyezett helyi IPv4-interfészéhez tartozó privát alapértelmezett átjárót (ha a rendszer jelenti), továbbá az elérhetőnek tekinthető ismert kezelőfelületi címeket: `192.168.0.1`, `192.168.1.1`, `192.168.100.1`, `192.168.0.254`, `192.168.1.254`. Nem végez teljes alhálózati szkennelést, nem használ DNS-t, nem küld jelszót a keresés során, és nem módosít útvonalakat vagy modemkonfigurációt. Csak az ismert modemfelületet mutatja találatként; a kijelölt címet és a TLS-tanúsítványt bejelentkezés előtt újra ellenőrzi. Több találat esetén a megfelelő modemet a listából kell választani.

Az optikai ONT PPPoE/bridge/passthrough üzemmódjában a HA alapértelmezett átjárója gyakran saját router. A modem kezelőfelülete emiatt külön IP-címen lehet elérhető, vagy a meglévő hálózati útvonalak miatt egyáltalán nem érhető el. Nem garantált, hogy a készülék a .254 címen érhető el. Ha nincs találat, válaszd a kézi IP-megadást. A gyári és dokumentált címek típustól és firmware-től eltérhetnek: [Telekom F@st 5655v2](https://login.telekom.hu/lakossagi/ugyintezes/keszulekbeallitasok/halozati-eszkozok/sagemcom-fast-5655v2), [F@st 5670/5670v2](https://www.telekom.hu/lakossagi/static/sw/file/SzereldMagadU_Sagemcom_F_st_5670_5670v2.pdf), [FGA2233/2235](https://www.telekom.hu/lakossagi/static/sw/file/SzereldMagadU_TechnicolorFGA_2233_2235_MAG.pdf).


### Kézi telepítés

A repository `custom_components/telekom_hgw_ont` mappáját másold a HA `/config/custom_components/` könyvtárába. Ellenőrizd a konfigurációt, majd indítsd újra a HA-t. Csak ezt az egy komponenst kell telepíteni.

### Átállás a korábbi külön integrációkról

A régi, modellspecifikus domainek és az új `telekom_hgw_ont` külön HA-bejegyzések. **Ne futtasd egyszerre két integrációban ugyanazt a modemet**, mert egyes készülékek csak egy aktív belépést engednek. Mentsd a meglévő HA-konfigurációt és jegyezd fel az automatizálásokban használt entitásokat. Távolítsd el az adott modem korábbi HA-bejegyzését, majd vedd fel az új egységes integrációban. Az entitásazonosítók eltérhetnek; az automatizálások és a kártyák hivatkozásait szükség esetén igazítsd. Nincs automatikus, háttérben végzett adat- vagy entitásmigráció. A régi komponens kódját más modemek esetén nem kell automatikusan törölni.

## 0.1.1 – automatikus modem áttekintő az oldalsávon

A Beállítások → Frissítések menüben vagy a Marketplace (HACS) tárolóoldalán frissíts a **0.1.1** verzióra, majd indítsd újra a Home Assistantot. A korábbi 0.1.0 integrációbejegyzések és entitások változatlanul megmaradnak; nem kell újra megadni a modem jelszavát, illetve eltávolítani és újra felvenni az integrációt.

Az oldalsávban automatikusan megjelenik a **Telekom HGW és ONT** panel a HA adminisztrátoroknak. Nincs szükség YAML módosításra. Több modem esetén egyetlen panelen válthatsz az eszközök között. Külön áttekintés, frissességjelző, Wi-Fi-vezérlők, optikai és DOCSIS adatok, DS 3.0/3.1 és US 3.0/3.1 csatornatáblák (külön színezett jelszint és SNR), Ethernet-portok, modem eseménynapló és a meglévő porttovábbítások láthatók, ha az adott modell ezeket jelenti. A mobilbarát táblázatok vízszintesen görgethetők.

A panel a már meglévő HA-entitásokat és az utolsó sikeres lekérdezés adatait olvassa; nem indít extra modem-bejelentkezést. A Wi-Fi kapcsolók az integráció meglévő, firmware-ellenőrzött vezérlőit használják. A modem újraindítása és a Wi-Fi kikapcsolása külön megerősítést kér. A név, jelszó, titkosítás, porttovábbítás, DMZ és gyári reset továbbra is az integráció fogaskerék / Konfigurálás menüjében érhető el. A panel nem jelenít meg admin jelszót vagy Wi-Fi kulcsot.

A panel nem módosít és nem töröl saját Lovelace irányítópultot; azok változatlanul megmaradnak. Ha a panel alapértelmezett URL-címe foglalt, másik szabad útvonalat használ. Az utolsó modem eltávolítása után a saját oldalsáv-bejegyzést eltávolítja (rövid késleltetéssel, hogy egy integráció-újratöltés ne hozza létre többször).

## Biztonság és korlátok

- Kizárólag saját vagy engedéllyel kezelhető modemet adj hozzá, saját megbízható helyi hálózaton.
- HTTPS esetén első telepítéskor automatikusan rögzül az SHA-256 tanúsítvány-ujjlenyomat. Két egyező, hitelesítési adat nélküli ellenőrzés szükséges. A belépés csak az egyező tanúsítványon történik. Meglévő modem megváltozott tanúsítványát nem fogadjuk el automatikusan; az újrakonfiguráláskor külön jóváhagyás, majd eredeti eszközazonosító-egyezés szükséges.
- A F@st 5655v2 és F@st 5670 ismert firmware-e natív HTTP-t használ. Az interfész ujjlenyomata változást észlel, nem titkosított TLS kapcsolat. Ezeket csak elkülönített, megbízható helyi hálózaton használd.
- Bridge és router módban eltérnek a ténylegesen hozzáférhető funkciók. Egyes vezérlők csak igazolt router mód, megfelelő Wi-Fi állapot, pontos modemmodell és firmware esetén jelennek meg vagy működnek.
- A porttovábbítás/DMZ mentése nem igazolja a külső internetes elérhetőséget. DMZ esetén a célgép összes bejövő portja elérhetővé válhat.
- Bizonytalan mentést vagy gyári visszaállítást nem ismétlünk automatikusan. Gyári reset után újracsatlakoztatás szükséges az aktuális admin adatokkal. A lehetőségek modelltől függnek.
- A modem sorozatszáma, MAC-címe, jelszavai és tanúsítványa ne kerüljön nyilvános hibajelentésbe. A HA saját konfigurációs mentése is bizalmas.

## Tesztelési állapot

Az egyes modemadaptereket valós, engedéllyel használt labor modemen vizsgáltuk. A teljes **új, egységes HA telepítés** élő Home Assistant-rendszeren és minden firmware-en még nem ellenőrzött. Az offline regressziós tesztek szintetikus mintaadatokkal, a natív adapter és HA konfigurációs folyamatok ellenőrzéseivel futnak:

```bash
python -m pip install aiohttp cryptography
python run_tests.py
node tests/test_panel.mjs
```

A 0.1.1 oldalsáv-modulhoz külön offline életciklus-, adatvédelmi és DOM-szintű JavaScript-tesztek is tartoznak. A 0.1.1 panel a Sagemcom F@st 3896 eszközzel élő Home Assistant-rendszeren is megjelent; a többi eszköz és firmware együttes tesztelése folyamatban van. A GitHub Actions HACS/hassfest ellenőrzések közzététel után futnak. A tároló linkből hozzáadható a Marketplace-hez (HACS). A [katalógusfelvételi kérelem](https://github.com/hacs/default/pull/17477) elbírálás alatt áll.

## Hibajelentés és licenc

[GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). A pontos modemmodell, firmware és HA verzió mellett a személyes adatoktól megtisztított hibaüzenetet add meg.

MIT – eredeti egységes integráció és új modemadapterek: Bálint Pál / poli27, 2026. A F@st3896 adapter a [gugahdl/haos-sagemcom-fast3896](https://github.com/gugahdl/haos-sagemcom-fast3896) MIT forrását használja és bővíti. Az eredeti Gustavo Duarte szerzői megjelölés és licenc változatlanul megőrizve: [LICENSE-GUSTAVO-DUARTE](LICENSE-GUSTAVO-DUARTE). Saját kód: [LICENSE](LICENSE).

### Csatlakozott eszközök

Az adminisztrátori oldalsávon a HGW saját, hitelesített eszközlistája jelenik meg. A funkciót élő teszteszközön ellenőriztük: Technicolor FGA2233, Vantiva FGA2235, Sagemcom F@st 5670, Sagemcom F@st 3896 (router mód), KAON PG2390G, KAON PG2380G, KAON CG3000 és KAON CG3006. A ténylegesen elérhető név, MAC-cím, IPv4/IPv6, LAN/Wi-Fi interfész, aktivitás, kapcsolódási időtartam vagy DHCP-bérlet látható; a hiányzó adatok nem becsült értékek. Az adminisztrátoroknak szóló táblázat kliensadatai nem kerülnek HA-entitásattribútumokba, diagnosztikai exportba, naplóba vagy külön adatbázisba. Csak az igazolt aktív kliensek száma lehet önálló szenzor. Nem végez hálózati szkennelést. A CG3000 és CG3006 DHCP/ARP-bérletlistát adnak; ezekből nem állapítható meg biztosan az aktuális aktivitás vagy a fizikai LAN/Wi-Fi kapcsolat, ezért nem számolunk belőlük aktív klienseket. A F@st 5655v2 AC integrációja megmarad, de a klienslista natív olvasása nincs ellenőrizve. F@st 3896 bridge módban a router mögötti kliensek a modemből nem láthatók.

A klienslista elérhetetlensége nem jelent üres eszközlistát. Sikertelen frissítéskor az utolsó sikeres adat elavultként jelenik meg.


### Hibajelentés és diagnosztikai napló

- **Már hozzáadott modem:** a Telekom HGW és ONT adminisztrátori oldalsávon válaszd ki az érintett modemet, majd kattints a **Diagnosztikai napló letöltése** gombra. A helyi JSON fájl a modell, ellenőrizhető firmware-verzió, integráció- és HA-verzió, technikai mért értékek és a legutóbbi legfeljebb 128 művelet időpontja, lépése és biztonságos hibakódja. Csak az érintett modem jelentését tölti le, nem más készülékét.
- A HA natív **Diagnosztika letöltése (Download diagnostics)** funkciója is használható az integráció bejegyzésén. A HA saját rendszerinformációkat is csomagolhat hozzá, ezért megosztás előtt nézd át; az oldalsáv célzott JSON-ja kifejezetten ennek az integrációnak a jelentése.
- **Első csatlakozás sikertelen, még nincs integrációbejegyzés:** Beállítások → Rendszer → Naplók, keresd a `HGW support code=` szöveget (naplózó: `custom_components.telekom_hgw_ont.support`). Másold ki csak ezeket a sorokat a hibajelentésbe. Tartalmazzák a hiba lépését, általános okát, időpontját és az integráció verzióját, például: `HGW-101 stage=trust reason=timeout`. HGW-102 = kapcsolat elutasítva, HGW-103 = cím nem elérhető, HGW-105/106 = TLS/tanúsítvány, HGW-107 = hitelesítés, HGW-108 = modelltípus, HGW-109 = készülékazonosság, HGW-111 = natív válasz nem ellenőrizhető. Ha a firmware nem ad pontos okot, nem találgatunk.
- A diagnosztikai események csak memóriában maradnak az integráció futása alatt, modemként külön, nem kerülnek HA Recorderbe vagy automatikus külső szolgáltatásba. Első csatlakozásnál csak a HA saját naplójába kerül a fenti rövid, tisztított sor. A jelentés nem tartalmaz modem- vagy kliens-IP/MAC-címet, SSID-t, sorozatszámot, tanúsítvány-ujjlenyomatot, jelszót, tokent, sütit, nyers válaszokat vagy kivételszöveget. A fájlt vagy a kiválasztott biztonságos hibanapló-sort saját döntésed alapján csatold a [GitHub hibajelentéshez](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Ne küldd el a teljes HA rendszernaplót vagy a config entry adatait.
