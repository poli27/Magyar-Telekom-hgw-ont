> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# Sagemcom F@st 5655v2 AC – Home Assistant

**Közös kiadás:** 0.1.6 · **Típus:** GPON · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

Optikai adatok, Wi-Fi és vendéghálózat, Band Steering, TCP/UDP porttovábbítás, DMZ.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció a Telekom F@st 5655v2 AC GPON ONT-hoz. Másold a custom_components/telekom_hgw_ont mappát a HA custom_components mappájába, ellenőrizd a konfigurációt, majd indítsd újra a HA-t. Az Integráció hozzáadása menüben keresd: Sagemcom F@st 5655v2 AC (ONT).

**Helyi HTTP hozzáférés:** gyári helyi cím 192.168.1.1. A csak HTTP-t kínáló régi firmware miatt kizárólag saját, ellenőrzött, elkülönített hálózaton használd. A natív MD5 XMO mechanizmust használja; a nyilvános JS-fájl ujjlenyomata interfészváltozást észlel, nem TLS-tanúsítvány és nem hitelesíti a hálózati társat. Belépés után pontos modell (Fast5655v2AC), ProductClass (Fast5655), sorozatszám és eszköz-MAC ellenőrzése; újra csatlakozáskor ugyanaz az eszköz szükséges.

**Élő firmware-en ellenőrzött adatok:** GPON állapot, Rx/Tx (dBm), hőmérséklet/optikai tápfeszültség/lézeráram, CATV állapot és elérhető nyers értékek, firmware/hardver/bootloader/üzemidő, CPU és memória arány (összes/szabad nyers memóriaérték), Ethernet 1–4 és külön HPNA, WAN/LAN/PPP és Wi-Fi fő/vendég diagnosztika. A no-signal sentinel nem valós mért érték.

**Ellenőrzött konfigurációs műveletek:**
- TCP és UDP egységes egyportos továbbítás hozzáadása, név módosítása, engedélyezés/letiltás és törlés, külön megerősítéssel, célcsak a tényleges saját privát LAN alhálózaton.
- DMZ cél és be-/kikapcsolás külön megerősítéssel, meglévő rejtett DMZ sor megőrzésével. A DMZ az összes bejövő portot kiteheti a célnak; a megőrzött konfiguráció nem igazolja a külső elérhetőséget.
- A 2,4 és 5 GHz fő Wi-Fi rádió és a Band Steering be-/kikapcsolása külön kapcsolókkal. Mentés utáni állapotellenőrzés.
- A két fő Wi-Fi hálózat neve és titkosítása (WPA2 vagy a régebbi, gyengébb vegyes WPA/WPA2) külön módosítható akkor is, ha Band Steering aktív. Az eltérő hálózatnév vagy titkosítás akadályozhatja a Band Steering működését. A Band Steering beállítás megmarad, a másik sáv nem módosul. WPA2-jelszó csak kikapcsolt Band Steering mellett írható.
- A 2,4 és 5 GHz vendég-Wi-Fi két független kapcsolóval kapcsolható, a natív AP és SSID együtt módosul. Név és WPA2-jelszó mindkét sávon csak letiltott, elkülönített vendéghálózatnál és működő fő rádió mellett módosítható. A vendégtitkosítás továbbra is csak olvasható; újraindítás és gyári reset még nem igazolt. A visszaolvasás ellenőrzi a többi profilt és a meglévő kulcsokat.

A router-módot nem következtetjük ki hiányzó mezőből: tényleges WAN→LAN bridge-port letiltása, induló router és PPP, WAN lower-layer, NAT, DHCP és aktuális LAN alhálózat egyezése szükséges. A Wi-Fi jelszó nem kerül entitásba vagy attribútumba. Az integráció nem tartalmaz valódi jelszót, MAC-címet, sorozatszámot vagy rögzített modemválaszt. A tesztmodem külön csatlakoztatott LAN-on volt; a HA közvetlen hálózati hozzáférése szükséges.

## 0.1.5 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A modem natív helyi HTTP protokollját használja, a nyilvános firmware marker és az egyedi eszközazonosító ellenőrzése megmarad. Nincs külön HTTP-jóváhagyási képernyő.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
