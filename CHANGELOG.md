# Változásnapló

## 0.1.1
- Automatikus, egyetlen **Telekom HGW és ONT** oldalsávpanel, több modem támogatásával.
- Modellfüggő áttekintés, DS 3.0/3.1 és US 3.0/3.1 csatornatáblák, önálló SNR/jelszint-színezés, optikai és Ethernet-adatok, tápfeszültség/hőmérséklet, eseménynapló és porttovábbítási lista.
- Utolsó sikeres lekérdezés és 30 perces elavultsági jelzés.
- A meglévő HA-entitások pontos registry azonosítóinak használata, Wi-Fi kikapcsolás/újraindítás előtt külön megerősítéssel.
- A 0.1.0 integrációbejegyzések, entitások és natív modemadapterek megmaradnak. Nem kell újra bejelentkezni vagy új integrációt felvenni.
- Offline regresszió, panel-életciklus és JavaScript DOM tesztek.

Frissítés: Marketplace (HACS) → Magyar Telekom HGW és ONT → Frissítés → Home Assistant újraindítása. A panel a HA-adminisztrátoroknak automatikusan megjelenik.

## 0.1.0
- Kilenc modemmodell egyetlen helyi HA-integrációban, modellfüggő diagnosztika és ellenőrzött vezérlők.
