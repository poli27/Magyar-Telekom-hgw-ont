# Magyar Telekom HGW és ONT – Home Assistant

[![HACS – hozzáadás](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=poli27&repository=Magyar-Telekom-hgw-ont&category=integration)

**Egy integráció, kilenc modemmodell.** Egyetlen telepítésből több külön modem is felvehető. A Home Assistant helyi hálózatán lekérdezi az adott eszköz saját natív kezelőfelületét; ahol igazolt, beállításokat is módosíthat. Független, magyar nyelvű közösségi projekt, nem hivatalos Telekom termék.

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

## Telepítés HACS-szal

1. A Home Assistantban legyen telepítve a [HACS](https://www.hacs.xyz/).
2. HACS → menü (⋮) → Egyéni tárolók. Add hozzá a `https://github.com/poli27/Magyar-Telekom-hgw-ont` címet, kategória: **Integráció**.
3. Töltsd le a **Magyar Telekom HGW és ONT** integrációt. Készíts Home Assistant mentést, majd indítsd újra a HA-t.
4. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → **Magyar Telekom HGW és ONT**.
5. Add meg a modem helyi IPv4-címét (bridge módban gyakori a `192.168.100.1`, routeres modemeknél gyakori a `192.168.0.1` vagy `192.168.1.1`), admin felhasználónevét és jelszavát.
6. Az integráció megpróbálja felismerni a modellt a nyilvános helyi kezelőfelület alapján; a két Technicolor/Vantiva SRP-modell esetén azonos hitelesítési protokollból, egy belépés után ellenőrzi a pontos típust. Ha nincs elég azonosító információ, válaszd ki a matricán szereplő modellt. Nem próbálkozik több külön protokollal ugyanazzal a jelszóval.
7. Ha van másik modemed, ugyanitt újabb bejegyzést adhatsz hozzá. Minden modem saját vezérlőket és érzékelőket kap.

A HA gépének kell elérnie a modem helyi kezelőfelületét. Egy közvetlenül a számítógépbe csatlakoztatott labor eszközt a HA nem ér el automatikusan. CG3000/3006 esetén külön ellenőrizd az IP-címet, mert az megegyezhet a fő routeredével.

### Kézi telepítés

A repository `custom_components/telekom_hgw_ont` mappáját másold a HA `/config/custom_components/` könyvtárába. Ellenőrizd a konfigurációt, majd indítsd újra a HA-t. Csak ezt az egy komponenst kell telepíteni.

### Átállás a korábbi külön integrációkról

A régi, modellspecifikus domainek és az új `telekom_hgw_ont` külön HA-bejegyzések. **Ne futtasd egyszerre két integrációban ugyanazt a modemet**, mert egyes készülékek csak egy aktív belépést engednek. Mentsd a meglévő HA-konfigurációt és jegyezd fel az automatizálásokban használt entitásokat. Távolítsd el az adott modem korábbi HA-bejegyzését, majd vedd fel az új egységes integrációban. Az entitásazonosítók eltérhetnek; az automatizálások és a kártyák hivatkozásait szükség esetén igazítsd. Nincs automatikus, háttérben végzett adat- vagy entitásmigráció. A régi komponens kódját más modemek esetén nem kell automatikusan törölni.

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
```

A GitHub Actions HACS/hassfest ellenőrzések közzététel után futnak. A repository egyéni HACS tárolóként készül; alapértelmezett HACS katalógusba kerülés csak külön jóváhagyás után történhet.

## Hibajelentés és licenc

[GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). A pontos modemmodell, firmware és HA verzió mellett a személyes adatoktól megtisztított hibaüzenetet add meg.

MIT – eredeti egységes integráció és új modemadapterek: Bálint Pál / poli27, 2026. A F@st3896 adapter a [gugahdl/haos-sagemcom-fast3896](https://github.com/gugahdl/haos-sagemcom-fast3896) MIT forrását használja és bővíti. Az eredeti Gustavo Duarte szerzői megjelölés és licenc változatlanul megőrizve: [LICENSE-GUSTAVO-DUARTE](LICENSE-GUSTAVO-DUARTE). Saját kód: [LICENSE](LICENSE).
