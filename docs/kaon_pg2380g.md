> A jelenlegi kiadás egyetlen közös integrációként telepítendő: [közös telepítési útmutató](../README.md). Az alábbi modellspecifikus dokumentáció a képességek és korábbi változások referenciája; az esetleges korábbi menüfeliratok és telepítési lépések helyett a közös útmutatót kövesd.

# KAON PG2380G Tuning Box ONT – Home Assistant

**Közös kiadás:** 0.1.6 · **Típus:** XGS-PON · [Az összes támogatott modem](https://github.com/poli27/Magyar-Telekom-hgw-ont)

**MT-MD6-t12:** a 0.1.6 kiadásban a natív belépés, modell- és firmware-azonosítás, valamint az üzemidő olvasása támogatott. A 2026-12-31-i közösségi hardverteszt igazolta a csatlakozást. Ezen a firmware-en a lenti, korábbi firmware-hez tartozó vezérlések és további adatok egyelőre nem támogatottak.

Optikai adatok, háromsávos Wi-Fi és vendéghálózat, Band Steering, porttovábbítás, DMZ, karbantartás.

Nem hivatalos, független közösségi projekt. Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. Nincs szükség a modem kezelőfelületének internetes megnyitására. A támogatott funkciók firmware-től és üzemmódtól függnek; a pontos korlátok alább olvashatók.

Hibabejelentés: [GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues). Jelszót, teljes mentést, eszközsorozatszámot, MAC-címet és tokent ne csatolj.

Önálló egyedi integráció a KAON PG2380G Telekom optikai ONT-hoz.
A többi modem integrációját nem módosítja. Másold a
`custom_components/telekom_hgw_ont` mappát a HA `/config/custom_components`
mappájába, ellenőrizd a konfigurációt, majd indítsd újra a HA-t. Az
Integráció hozzáadása menüben keresd: KAON PG2380G (ONT).

**Helyi hozzáférés:** gyári cím 192.168.1.1. Csak a saját, ellenőrzött,
elkülönített, nem ütköző című ONT-t használd. A HTTPS tanúsítvány SHA-256
ujjlenyomatát automatikusan rögzíti. A belépés után az eszköz modelljét és
sorozatszámát ellenőrizzük; más eszközön nem történhet írás.

- XGS-PON optikai kapcsolat, Rx/Tx dBm, hőmérséklet, feszültség,
  lézeráram, névleges sebesség. A no-signal sentinel nem valós jelszint.
- Üzemidő, firmware, memória, CPUUsage (nyers adat, nem igazolt százalék),
  helyi rendszeridő, WAN/LAN címek, DNS, WAN byte számlálók, PON/10GbE
  fizikai közeg és WAN mód.
- Wi-Fi 2,4 GHz, 5 GHz, 6 GHz fő- és vendéghálózatok. A három
  fő- és három vendég be-/kikapcsoló az adott AP-t vezérli, nem a fizikai rádiót.
- Külön vendég 2,4/5/6 GHz beállítás: SSID, jelszó, titkosítás,
  a főhálózat Band Steeringjétől függetlenül. Kizárólag ellenőrzött
  Guest típusú, elkülönített br-guest profilt módosít; elkülönítés megmarad.
  6 GHz WPA3, 2,4/5 GHz igazolt WPA2/WPA3/vegyes mód.
- Főhálózat profilmódosítás csak igazolt `vlanmode_ppp` PPP router módban és
  kikapcsolt Band Steering mellett. A 2,4/5 GHz sávon WPA2, WPA3 és vegyes
  mód; 6 GHz sávon csak WPA3. Érvényes kulcs megőrzése és visszaellenőrzése.
- Band Steering módosítás és visszaolvasás. Bekapcsoláskor a 2,4/5 GHz
  profilok kompatibilis titkosításúak és azonos jelszavúak legyenek.
- Porttovábbítás: megtekintés, statikus szabály létrehozása és törlése.
  A létrehozás és törlés előtt külön jelölőnégyzetes megerősítés kell.
  Csak ellenőrzött saját helyi alhálózati célcím, egyetlen TCP/UDP port;
  ütköző szabály nem írható felül. A mentett szabály visszaellenőrzése
  nem jelent igazolt külső internetes elérhetőséget.
- DMZ megtekintés és külön megerősített módosítás. Alapértelmezésben
  nincs engedélyezve; cél csak a modem aktuális privát LAN alhálózatán
  található másik IPv4-eszköz lehet. FIGYELEM: engedélyezve a céleszköz
  minden bejövő internetes portnak ki lehet téve; a módosításhoz külön
  megerősítő jelölőnégyzet szükséges. Üres cél csak kikapcsoláskor megengedett.
- Újraindítás és gyári reset csak külön, alaphelyzetben üres megerősítő
  jelölőnégyzettel; a nem ellenőrzött művelet nem ismétlődik. A reset
  után a lekérések szünetelnek, amíg az Újracsatlakozás menüben a
  tanúsítványt és az új/gyári admin belépést sikeresen nem ellenőrizted.

A Wi-Fi jelszó nem kerül entitásba, attribútumba vagy opcióba.
A csomag nem tartalmaz valódi eszközjelszót, sorozatszámot vagy rögzített
modemválaszt. Tesztjei szintetikus mintaadatokat használnak. A Home
Assistantnak közvetlen hálózati elérhetőség szükséges; a számítógépbe
külön csatlakoztatott labor ONT nem elérhető automatikusan.

## 0.1.3 – egyszerűbb első beállítás

Első telepítéskor csak a saját modem helyi IPv4-címe és admin hozzáférése szükséges. A TLS SHA-256 ujjlenyomat automatikusan kerül rögzítésre két hitelesítő adat nélküli ellenőrzés után; a bejelentkezés továbbra is csak a pontos rögzített tanúsítványon történik. Első használatkor csak megbízható saját helyi hálózatot használj. Meglévő eltérő tanúsítványt soha nem fogad el automatikusan; az Újracsatlakozás menüben ellenőrzött új tanúsítvány jóváhagyása szükséges.

**Aktív Band Steering:** a három fő SSID külön írható; 2,4/5 GHz-en a vegyes WPA2/WPA3 és WPA3 között külön váltás élőben igazolt az eredeti kulcs megőrzésével. A 6 GHz marad WPA3. Az aktív steering alatti jelszóírás és rádiókapcsolás nem igazolt, ezért tiltott. Az eltérő nevek vagy titkosítások ronthatják a roamingot. A beállítások visszaolvasása nem bizonyít tényleges vezeték nélküli átadást.

## Licenc

MIT licenc. Copyright (c) 2026 Bálint Pál / poli27. Részletek: [LICENSE](LICENSE). A gyártói és szolgáltatói márkák a megfelelő tulajdonosokhoz tartoznak; az integráció független közösségi projekt.

## Fejlesztés és ellenőrzés

Az offline testszkriptek szintetikus mintaadatokkal futnak: `python -m unittest discover -s tests -q`. A HACS/Hassfest GitHub Actions ellenőrzi a csomag szerkezetét. A Marketplace (HACS) alapértelmezett katalógusába kerülés külön felülvizsgálatot igényel; addig a Hozzáadás linkből (Add from link) menüpont használható.
