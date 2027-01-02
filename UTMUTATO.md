<p align="center"><img src="custom_components/telekom_hgw_ont/brand/icon@2x.png" alt="Magyar Telekom HGW és ONT projekt emblémája" width="124"></p>

# Magyar Telekom HGW és ONT – Home Assistant

[![Marketplace (HACS) – hozzáadás](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=poli27&repository=Magyar-Telekom-hgw-ont&category=integration)

**Egy integráció, kilenc HGW- és ONT-típus.** Egyetlen telepítésből több külön modem is felvehető. A Home Assistant helyi hálózatán lekérdezi az adott eszköz saját natív kezelőfelületét; ahol igazolt, beállításokat is módosíthat. Független, magyar nyelvű közösségi projekt, nem hivatalos Telekom termék.

## 0.1.7 – Wi-Fi és diagnosztika

A [változásnapló](CHANGELOG.md) felsorolja a támogatott Band Steering műveleteket. Gyári visszaállításkor pipáld ki a megerősítést, és írd be pontosan a RESET szót. A művelet törölheti az egyéni beállításokat.

## 0.1.6 – PG2380G firmware-támogatás

KAON PG2380G MT-MD6-t12: modell-, firmware- és üzemidő-olvasás. További funkciók ezen a firmware-en még nem támogatottak.

## 0.1.5 – HACS-felülvizsgálati javítások

Az F@st 5655v2 elutasított hitelesítése új jelszó megadását kéri kapcsolat-hiba helyett. Az F@st 5670 Band Steering állapota csak olvasható, mert a bekapcsolás hardveres visszaellenőrzése nem sikerült. A két módosításhoz offline regressziós tesztek készültek.

## 0.1.4 – helyi felismerés és ellenőrzött vezérlések

A gyorskeresés az igazolt helyi átjáróval kezd, egyértelmű helyi IPv4-forráshoz köti az anonim lekéréseket, és a pontos modelljelzés vagy az SRP-család mellett a TLS-tanúsítvány ujjlenyomatát is ellenőrzi (a két igazolt régi HTTP-modell kivételével). Az SRP-család nem pontos modemmodell. A teljes alhálózati keresés az adott, jóváhagyott helyi tartományban helyezi előre az átjárót; nincs tartománybővítés vagy jelszópróba. A Home Assistant háttérszálon tölti be a hitelesítéshez és az opcionális oldalsávhoz szükséges modulokat.

A 2026-12-30-i, ISP-kapcsolat nélküli fizikai laborvizsgálat érintett modelljei: [FGA2233](docs/technicolor_fga2233.md), [F@st 3896](docs/sagemcom_fast3896.md), [PG2390G](docs/kaon_pg2390g.md). Ez nem igazolja az összes modell/firmware, a teljes futó HA-életciklus vagy az aktív szolgáltatói hálózat működését. Kérjük, a vezérléseket vezetékes kapcsolatról használd. A nem ellenőrzött vagy mellékhatással járó műveleteket a kiadás szigorúbban korlátozza: F3896 fő Wi-Fi jelszóírás, PG2390G steering-írás, FGA2233 5 GHz titkosítás, valamint az egyes aktív steering melletti független vezérlések letiltottak. A PG2390G és F3896 fő vezérlései a dokumentált firmware/router mód mellett működhetnek; az olvasási funkciók és entitásazonosítók megmaradnak.

A három modellhez előkészített natív ping/traceroute útvonalak helyi, privát IPv4-célra, külön indításra korlátozott belső adapterfunkciók; nem jelennek meg új Home Assistant gombként vagy szolgáltatásként, nincs háttérmérés vagy automatikus ismétlés. A diagnosztikai és karbantartási parancs HTTP-válasza önmagában nem igazolja a tényleges eredményt. A CG3006 későbbi kiegészítő laboreredményei nem részei ennek a kiadásnak.

## Támogatott modemek

| Modell | Hozzáférés | Főbb képességek |
|---|---|---|
| [Sagemcom F@st 3896](docs/sagemcom_fast3896.md) | DOCSIS 3.1 | DS/US, SNR, jelszintek, események, Wi-Fi, router módban TCP/UDP porttovábbítás és DMZ |
| [Technicolor FGA2233](docs/technicolor_fga2233.md) | GPON | Optikai adatok, fő- és vendég-Wi-Fi, Band Steering, újraindítás és gyári reset |
| [Vantiva FGA2235MAG](docs/vantiva_fga2235.md) | GPON | Optikai adatok, fő- és vendég-Wi-Fi, Band Steering |
| [KAON CG3000](docs/kaon_cg3000.md) | DOCSIS 3.1 | DOCSIS diagnosztika, fő Wi-Fi, TCP/UDP porttovábbítás, DMZ, karbantartás |
| [KAON CG3006](docs/kaon_cg3006.md) | DOCSIS 3.1 | DOCSIS diagnosztika, Wi-Fi profilok, Band Steering, karbantartás |
| [KAON PG2380G Tuning Box](docs/kaon_pg2380g.md) | XGS-PON | Optikai adatok, háromsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ, karbantartás |
| [KAON PG2390G](docs/kaon_pg2390g.md) | Optikai ONT | Optikai adatok, kétsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ; firmware-specifikus írási korlátok |
| [Sagemcom F@st 5670 MT](docs/sagemcom_fast5670.md) | Optikai ONT | Optikai adatok, Wi-Fi és vendéghálózat, TCP porttovábbítás, DMZ, karbantartás |
| [Sagemcom F@st 5655v2 AC](docs/sagemcom_fast5655v2.md) | GPON | Optikai adatok, Wi-Fi és vendéghálózat, Band Steering, TCP/UDP porttovábbítás, DMZ |

A modelloldalak röviden felsorolják a képességeket és a szükséges firmware-korlátokat. Olyan mezőt, amely nincs a modem válaszában, az integráció nem talál ki.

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

Optikai ONT PPPoE passthrough vagy koaxiális HGW bridge mód esetén a HA alapértelmezett átjárója gyakran saját router. A modem kezelőfelülete emiatt külön IP-címen lehet elérhető, vagy a meglévő hálózati útvonalak miatt egyáltalán nem érhető el. Nem garantált, hogy a készülék a .254 címen érhető el. Ha nincs találat, válaszd a kézi IP-megadást. A gyári és dokumentált címek típustól és firmware-től eltérhetnek: [Telekom F@st 5655v2](https://login.telekom.hu/lakossagi/ugyintezes/keszulekbeallitasok/halozati-eszkozok/sagemcom-fast-5655v2), [F@st 5670/5670v2](https://www.telekom.hu/lakossagi/static/sw/file/SzereldMagadU_Sagemcom_F_st_5670_5670v2.pdf), [FGA2233/2235](https://www.telekom.hu/lakossagi/static/sw/file/SzereldMagadU_TechnicolorFGA_2233_2235_MAG.pdf).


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
- Koaxiális HGW bridge, optikai ONT PPPoE passthrough és natív router módban eltérhetnek a ténylegesen hozzáférhető funkciók. Egyes vezérlők csak igazolt router mód, megfelelő Wi-Fi állapot, pontos modemmodell és firmware esetén jelennek meg vagy működnek.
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

### Teljes hálózati keresés (opcionális)

A meglévő **Gyors HGW/ONT keresés** és a kézi IP-megadás mellett külön **Teljes hálózati keresés** menüpont érhető el a Home Assistant rendszergazdai integrációfelvételénél. A funkció nem fut automatikusan: csak az alhálózat kiválasztása és a saját hálózat egyszeri ellenőrzésének jóváhagyása után indul.

- A választható tartományok kizárólag a HA engedélyezett hálózati adaptereihez tartozó közvetlen, privát RFC1918 IPv4 alhálózatok: 10.x.x.x, 172.16–31.x.x vagy 192.168.x.x, nem csak gyári modemcímek. Több külön aktív alhálózat esetén választható a kívánt tartomány. Az egymást átfedő, eltérő adapterekhez tartozó bizonytalan tartományok kimaradnak.
- A /24-nél nagyobb helyi hálózatból kizárólag a HA saját IP-címét tartalmazó /24 szelet jelenik meg; ennél nagyobb illetve tetszőleges vagy internetes tartomány nem adható meg. Egy keresés legfeljebb 254 címet érint; a HA saját címei, a hálózati/broadcast címek és a már beállított modemek kimaradnak.
- Egyszeri, legfeljebb nyolc párhuzamos, a kiválasztott adapter helyi forráscímére kötött rövid TCP kapcsolat a 443/80-as kezelőportokon, majd kizárólag az ismert nyilvános modem-oldalak ellenőrzése. Nem küld jelszót, nem végez DNS-lekérdezést, nem követ átirányítást, nem változtat eszközbeállítást vagy útvonalat, nem fut a háttérben folyamatosan.
- A HA grafikus folyamatjelzést mutat; a hálózati keresés 60 másodperces időkereten belül zajlik. Ha lejár, a részleges eredmény és az ellenőrzött címek száma jelenik meg. A találat nem igazolja a teljes elérhetőséget; ha nincs találat, próbáld a gyors keresést vagy kézzel add meg a pontos címet.
- Minden találat csak előzetes, nyilvános modemazonosítás. Választás után újból ellenőrizzük a helyi alhálózatot és a modem kezelőfelületét; csak ezután használjuk a felhasználó által megadott adminisztrátori adatokat a meglévő, biztonságos bejelentkezési eljárással. Optikai ONT PPPoE passthrough vagy koaxiális HGW bridge mód esetén a modem kezelőfelülete másik hálózaton lehet; a teljes keresés nem módosít útvonalakat, ezért a kézi pontos IP vagy a gyors ismert címek keresése továbbra is hasznos.

**English:** Full network discovery is a distinct, explicitly approved one-shot option. Select an enabled directly attached RFC1918 IPv4 subnet (larger networks are limited to HA's own /24 slice; ambiguous overlapping adapters are excluded). It checks up to 254 addresses using at most eight source-bound helpers, a 60-second network budget, ports 80/443 and the existing public-only modem identity probe. It does not send credentials, use DNS, scan the internet, follow redirects, change routes or run continuously. Partial/empty results allow quick search or manual IP; model/network and the existing secure login checks still run before authentication.

#### Optikai ONT PPPoE passthrough, koaxiális HGW bridge és saját router

A Telekom optikai ONT-k esetén a saját routeres megoldás PPPoE passthrough lehet, nem egy általános Ethernet bridge mód; a koaxiális kábelmodemeknél fordul elő bridge mód. Ha a HA a saját router mögött van, az ONT privát kezelőcíme nem feltétlenül érhető el a virtuális PPPoE interfészen keresztül. Az ONT kezelőhálózata és az otthoni LAN legyen külön alhálózat. Példa: ONT kezelőcíme 192.168.1.254, saját router **fizikai WAN Ethernet** kezelőcíme 192.168.1.2/24 (nem a PPPoE virtuális interfész), otthoni LAN 192.168.50.0/24. A routeren szükség lehet az ONT felé célzott útvonalra és az otthoni LAN/HA forgalmára korlátozott forrás-NAT-ra, vagy megfelelő visszaútra az ONT felől. Ne állíts be ehhez új alapértelmezett átjárót, ne nyiss kezelőportot az internet felé, és ne módosíts széles körű tűzfalszabályokat. Az adott router gyártói dokumentációja alapján állítsd be; egy lehetséges megoldás a [Netgate pfSense hivatalos modemelérési útmutatója](https://docs.netgate.com/pfsense/en/latest/recipes/modem-access.html). Ha a célcím már elérhető a HA felől, használd a kézi IP-megadást vagy a gyors ismert címek keresését. A teljes keresés kizárólag a közvetlen helyi alhálózatot vizsgálja; az integráció nem konfigurálja át a routeredet.

#### Elérhetőség ellenőrzése – egyetlen cím, jelszó nélkül

Ha a gyors keresés nem találja a modemet, vagy ismered a kezelőcímet, de nem tudsz csatlakozni, válaszd az **Elérhetőség ellenőrzése** menüpontot. A HA saját futtatási környezetéből, egyetlen megadott RFC1918 privát IPv4 címre indítjuk az egyszeri, kifejezetten jóváhagyott ellenőrzést a 80/443-as ismert HTTP/HTTPS modemoldalakon. Modelltől és beállítástól függő példák: 192.168.1.1, 192.168.1.254, 192.168.100.1. Nem küld jelszót, nem kér DNS-feloldást, nem követ külső átirányítást, nem módosít útvonalat/tűzfalat és nem vizsgál más címeket vagy portokat.

A kijelzett eredmény megkülönbözteti a nyilvános modemmodellt/családot, az HTTP/HTTPS választ támogatott modelljelzés nélkül, az időtúllépést, a kapcsolat elutasítását, az elérhetetlenséget vagy TLS-hibát (ha a natív válaszból pontosan megállapítható). Vegyes vagy nem egyértelmű hiba esetén nem találgatunk. Egyetlen sikeres vagy sikertelen próba sem bizonyítja a hálózati topológiát. Ha van támogatott nyilvános modelljel, a külön **Tovább a modem csatlakoztatásához** gomb után ismét ellenőrizzük az azonosságot, és csak akkor kérünk admin jelszót; egyébként kézi IP, gyors keresés vagy teljes keresés választható.

**Routeres ellenőrzési sorrend (konfigurációt az integráció nem módosít):**

- Ellenőrizd a modem matricáján vagy natív kezelőfelületén a tényleges kezelőcímet (HTTP/HTTPS a firmware szerint), és azt, hogy a HA helyi hálózatának eltérő alhálózata van-e. A PC böngészőből elérhető cím még nem bizonyítja, hogy a HA konténerből is elérhető. Használd az egycímű elérhetőségi próbát.
- Optikai **PPPoE passthrough** mellett a saját router fizikai, ONT irányú Ethernet interfészén (nem a virtuális PPPoE interfészen) szükség lehet az ONT kezelőhálózatában egy szabad privát IPv4 címre. Kábel **bridge** módban az adott kábelmodem kezelőcíméhez vezető, célzott útvonal lehet szükséges. A két alhálózat ne ütközzön; ne változtasd meg az internet alapértelmezett útvonalát. Csak a HA/belső LAN és a modem kezelőcíme közti forgalom célzott útvonalát, visszaútját vagy forrás-NAT-ját ellenőrizd.
- **MikroTik RouterOS:** a [helyi IP-cím/interfész](https://manual.mikrotik.com/docs/cli-reference/ip/address/), [útválasztás](https://manual.mikrotik.com/docs/user-guides/routing-and-networking-protocols/routing-decision/) és [forrás-NAT](https://manual.mikrotik.com/docs/cli-reference/ip/firewall/nat/) hivatalos leírása. A meglévő címeket, connected route-ot és csak a modemre célzott forrás-NAT szabályt vizsgáld; univerzális parancsot nem adunk a különféle WAN/VLAN/bridge felépítésekhez.
- **pfSense / Netgate:** a [modemelérés hivatalos receptje](https://docs.netgate.com/pfsense/en/latest/recipes/modem-access.html) a PPPoE fizikai interfész elkülönített kezelőcímét és célzott kimenő NAT-ot mutatja be. Más routertípusnál a megfelelő gyártói útmutatót kövesd. Az aktuális ONT módot a szolgáltató modellhez tartozó beállításai alapján ellenőrizd; a [Telekom szakértő FGA2235 PPPoE passthrough magyarázata](https://kozosseg.telekom.hu/topic/48321-technicolor-routeren-vpn-csatlakoz%C3%A1s/) nem ígéri a kezelőfelület elérhetőségét.
- **Ne** nyisd meg a modem kezelőportját az internetre; ne kapcsold ki a tűzfalat, IPv6-ot, VLAN-t vagy DHCP-t a keresés miatt, és ne köss be második LAN–LAN kábelt, amely hálózati hurkot okozhat. Ha nincs elérés, a routered dokumentációja/szolgáltatód alapján ellenőrizd a külön kezelőhálózatot; a HA integráció nem állítja át a hálózatot.

**English:** Optical Telekom ONT PPPoE passthrough is not the same as cable HGW bridge mode. Check one explicit private IPv4 management address from HA itself using the new password-free reachability check. Results distinguish a supported public modem hint, HTTP/HTTPS response without a supported signature, and only the verified failure category. Separate modem/LAN subnets and the router's physical WAN management interface may be needed for a targeted route, return path or source NAT; consult the official RouterOS and pfSense guides above. Never expose modem management to the Internet, broadly disable network/security features, or create a second cable loop. The integration does not make router changes.

#### Sagemcom F@st 3896: bridge és Wi-Fi állapot (GitHub #1)

A [#1 hibajegy](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues/1) szerint egyes 3896 firmware-ekben a régi `BridgedMode` mező bridge módban is OFF lehet. Az integráció ezért együtt értékeli a natív `BridgedMode` és `BridgedModeProfile` értékét: bármely ismert bridge jelzés esetén a normalizált Bridge mód ON. Csak az egyértelműen igazolt `routed` profil, ellentmondó régi jelzés nélkül engedi a router-módú funkciókat. Hiányzó vagy ismeretlen profil mellett a régi OFF érték önmagában nem elegendő, ezért a router-only klienslista, NAT/DMZ és a fő/vendég Wi-Fi vezérlés nem érhető el. A DOCSIS jelszintek, csatornák, forgalom és a modem eseménynaplója továbbra is olvasható.

A két meglévő Wi-Fi állapotérzékelő a modem saját működési `Radio/Status` jelzését használja, nem a mentett `Enable` beállítást. Igazolt router módban a működő rádió aktívnak jelenhet meg, a natívan leállt rádió inaktívnak; hiányzó vagy ellentmondó állapot esetén nem következtetünk működésre. A Wi-Fi kapcsolók csak igazolt router mód esetén mutatják az engedélyezett konfigurációs bitet, bridge módban a kapcsolók nem elérhetők. Ez nem külön RF-mérés: a modem által jelentett működési állapot jelenik meg. A korábbi HA entitásazonosítók megmaradnak. A fejlesztői diagnosztika csak a normalizált módot és a szűrt rádióállapotot is tartalmazza, nem az eszköz vagy hálózat azonosítóit.

Az automatikus 3896 típusfelismerés több biztonságos natív `config.js` linkváltozatot és hexadecimális cache-buster paramétert elfogad, de továbbra is a korábban ellenőrzött frontend pontos SHA-256 hash-ét és a bejelentkezéskori modemazonosságot ellenőrzi. Nem garantált, hogy minden firmware nyilvános modellje felismerhető. Ha nem található a modem (HGW-116), használd a kézi IP- és típusválasztást; a biztonsági azonosság-ellenőrzés ekkor is megmarad.

**English:** F3896 mode is determined by the combined native legacy and profile values; any verified bridge indicator wins. Router controls require the verified `routed` profile and no contradictory legacy result. Legacy OFF without a supported profile is unknown. Wi-Fi status reflects reported native radio operational Status, not configured Enable; bridge/unknown controls are unavailable, missing or contradictory operating status is unknown. DOCSIS monitoring remains available. Public detection recognizes safe native config.js link/cache-buster variations only when the exact verified frontend hash matches; unsupported firmware may still require manual model selection. No identity check is relaxed.

#### Wi-Fi állapot a többi modemmodellnél

A Wi-Fi kapcsolók az engedélyezési **beállítást** mutatják, nem külön rádiófrekvenciás mérést. Az oldalsávon külön felirattal jelöljük a mentett engedélyezési értékeket, ahol a natív API ezt adja vissza. A F5670 és F5655v2 külön natív rádió- és AP-állapotot (Status), a PG2380G rádió- és SSID-állapotot, a PG2390G a fő Wi-Fi profil Status mezőjét, a CG3006 külön interfaceup jelzést is közöl. Az engedélyezett profil lehet például Dormant; a külön működési jelzés nem RF-teszt. A CG3000, FGA2233 és FGA2235 ellenőrzött Wi-Fi űrlapjai konfigurációs értéket adnak: ezekből nem állapítjuk meg, hogy ténylegesen sugároz-e az eszköz. A CG3006 natív bridge jelzését már ellenőrizzük a Wi-Fi módosítása előtt; a CG3000 NAT engedélyezése önmagában nem bridge-állapot. Az optikai ONT PPPoE passthrough módja önmagában nem bizonyítja, hogy a Wi-Fi leállt. A többi modell korábban ellenőrzött, modellfüggő írási feltételei változatlanok. Nem következtetünk az ismeretlen firmware-ek működési állapotára.

**English:** Switches indicate configured enable settings, not measured RF. Labels now distinguish these from native operating-status fields where verified (F5670/F5655v2, PG2380G/PG2390G, CG3006). CG3000 and FGA2233/FGA2235 expose verified configuration bits, not an independently verified operating state. CG3006 already checks its native bridge status before altering Wi-Fi; CG3000 NAT enable is not a bridge detector. Optical PPPoE passthrough does not imply Wi-Fi is down. Existing model-specific write conditions and identity checks remain unchanged.

### Opcionális Telekom hibabejelentés

Sikeres modemcsatlakozás után **kihagyható** kapcsolattartási lépés jelenik meg.
Az MT ügyfél-azonosító, név, telepítési cím, opcionális visszahívási szám és e-mail cím mentéséhez külön engedélyező jelölőnégyzet szükséges. Frissítés után a korábban beállított modemek első megnyitásakor külön, egyenként egy opcionális felugró kérdés ajánlja fel a megadást. A „Most nem, ne kérdezd újra” választást személyes adat nélkül eltároljuk; a beállításkori kihagyás és a mentett személyes adatok törlése szintén letiltja a további kérdést. Kézzel bármikor megnyitható a beállítás. A később már telepített modemeknél is elérhető a **Telekom hibabejelentés** gomb a bal oldali HGW/ONT panelen. Csak Home Assistant rendszergazda nyithatja meg, módosíthatja és törölheti a helyi adatokat.

Az elérhetőségek a HA külön, helyi és privát fájljában tárolódnak, nem az integráció beállításainak adatai között, nem kerülnek az entitásokba, a fejlesztői diagnosztikába, az integráció naplójába, vagy automatikus küldésbe. A HA helyi fájljai és biztonsági mentései tartalmazhatják őket; ez **nem külön titkosított adatbázis**. A törlés az aktív helyi személyes adatokat távolítja el; csak a kérdés elutasításának jelzése marad. Az integrációs bejegyzés eltávolítása ezt a jelzést is törli. A korábbi biztonsági mentéseket nem módosítja. Ne kapcsold be a HA teljes WebSocket/HTTP forgalmának debug naplózását, miközben személyes adatokat szerkesztesz.

A fejlesztői diagnosztikai JSON a kábelmodemeknél mostantól a teljes DS 3.0/3.1 és US 3.0/3.1 csatornalistát is tartalmazza (azonosító, frekvencia, jelszint, SNR, moduláció/profil, elérhető hibaszámlálók, igazolt zárolás), a mért adatok frissességével. Ismeretlen vagy nem mért mező nem kerül bele; a be nem zárt csatornák helyettesítő jelszintjei kimaradnak. Az optikai modemeknél ez a mező nem jelenik meg. A hibajegytervezet alapértelmezésben személyes adat nélkül készül: az utolsó sikeres lekérdezés időpontja (UTC), frissessége, modell/firmware, elérhető DOCSIS jelszintek/SNR vagy igazolt mértékegységű optikai adatok, állapot és az utolsó legfeljebb 20 szűrt integrációs hibakód. Régi vagy sikertelen frissítés esetén a tervezet egyértelműen korábbi adatként jelöli a méréseket; hiányzó igazolt mérési időpontnál nem közöl jelszinteket. Nincs nyers eseménynapló, eszközazonosító, IP, MAC, SSID, jelszó, klienslista vagy tanúsítvány a generált szövegben. A saját kézzel beírt hibaleírást és címzettet küldés előtt mindig ellenőrizd. Az elmentett kapcsolattartási adatokat csak az előnézet külön jelölőnégyzetének bekapcsolásával lehet belefoglalni.

Az előnézetben szerkeszthető a címzett, tárgy, hibaleírás és a teljes szöveg. A szöveg külön jóváhagyással másolható a vágólapra vagy letölthető helyi .txt vagy el nem küldött .eml levéltervezetként. Az .eml fájlt a kompatibilis levélkezelők szerkeszthető tervezetként nyitják meg; ha a kliens ezt nem támogatja, használd a másolást vagy a .txt fájlt. A levélkezelőt csak a címzettel nyitja meg; a tervezetet te másolod be és a küldést is te engedélyezed. Sem levélküldő szolgáltatás, sem automatikus külső kérés nincs, és a hibabejelentés ügyfélszolgálati befogadását az integráció nem tudja igazolni. A letöltött vagy vágólapra másolt tervezet személyes adatokat is tartalmazhat.

A kiinduló lakossági címzett a Telekom [hivatalos ügyfélszolgálati oldalán](https://www.telekom.hu/lakossagi/english/customer-centre) szereplő **ugyfelszolgalat@telekom.hu**. Az aktuális hivatalos [online hibabejelentési lehetőség](https://www.telekom.hu/lakossagi/ugyintezes/problemam-van) közvetlenül elérhető; a Telekom-fiókban is indítható [hibabejelentés](https://www.telekom.hu/lakossagi/static/sw/file/online_hibabejelentes.pdf).

**English:** Optional contact details are stored privately in the local HA storage, not entry data/options or developer diagnostics; HA backups may contain them. Admins can add/edit/delete them from the modem sidebar. Existing entries show a one-time optional offer on first selected panel opening; skip/delete persists a non-personal dismissal marker and never requires entering any contact details. The report is editable, does not include personal data unless explicitly opted in, includes only allowlisted technical measurements and sanitized error history, and never sends email automatically. Copy or download the checked text or unsent .eml draft (if your mail client supports opening editable .eml drafts), open your own mail client, and send it yourself, or use the official Telekom online fault reporting link.

## Jogi megjegyzés

Ez a projekt közösségi, nem hivatalos megoldás. A Magyar Telekom név, valamint a kapcsolódó védjegyek és szolgáltatások a jogos tulajdonosaikhoz tartoznak. A projekt célja kizárólag a végfelhasználói integráció és az otthoni automatizálási felhasználás támogatása.
