<p align="center"><img src="custom_components/telekom_hgw_ont/brand/icon@2x.png" alt="Magyar Telekom HGW és ONT projekt emblémája" width="124"></p>

# Magyar Telekom HGW és ONT – Home Assistant

[![Marketplace (HACS) – hozzáadás](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=poli27&repository=Magyar-Telekom-hgw-ont&category=integration)

Független, magyar nyelvű integráció kilenc Telekom HGW- és ONT-típushoz, automatikus típusfelismeréssel. Több készülék is kezelhető egyetlen integrációból.

## Funkciók

- DOCSIS- és optikai jelszintek, csatornák, üzemidő és állapot.
- Wi-Fi, vendéghálózat, Band Steering, csatlakozott eszközök.
- Porttovábbítás, DMZ és karbantartás, ahol az adott firmware támogatja.
- Automatikus oldalsáv, diagnosztikai napló, opcionális hibajelentés-tervezet (nincs automatikus küldés).
- Gyors keresés, helyi hálózati keresés és kézi IP-megadás.

## Támogatott HGW-k és ONT-k

| Koaxiális HGW | Optikai ONT |
|---|---|
| [Sagemcom F@st 3896](docs/sagemcom_fast3896.md) | [Technicolor FGA2233](docs/technicolor_fga2233.md) |
| [KAON CG3000](docs/kaon_cg3000.md) | [Vantiva FGA2235MAG](docs/vantiva_fga2235.md) |
| [KAON CG3006](docs/kaon_cg3006.md) | [KAON PG2380G](docs/kaon_pg2380g.md) |
| | [KAON PG2390G](docs/kaon_pg2390g.md) |
| | [Sagemcom F@st 5670 MT](docs/sagemcom_fast5670.md) |
| | [Sagemcom F@st 5655v2 AC](docs/sagemcom_fast5655v2.md) |

A képességek modellenként, firmware-enként és üzemmódonként eltérnek. A modell nevére kattintva elérhető a részletes támogatás.

## Telepítés a Marketplace (HACS) segítségével

Home Assistant 2026.12.0 vagy újabb szükséges.

1. Készíts Home Assistant biztonsági mentést.
2. A fenti Marketplace gombbal add hozzá a tárolót, vagy a **Beállítások → Marketplace → Hozzáadás hivatkozásból** menüben add meg a GitHub-tároló címét.
3. Telepítsd az integrációt, majd indítsd újra a Home Assistantot.
4. **Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → Magyar Telekom HGW és ONT**.
5. Keresd meg a HGW-t/ONT-t vagy add meg az IP-címét és a saját adminisztrátori belépési adataidat.

A **Telekom HGW és ONT** menüpont automatikusan megjelenik az adminisztrátorok oldalsávján. A [Marketplace katalógusfelvétel](https://github.com/hacs/default/pull/17477) elbírálás alatt áll.

## Fontos tudnivalók

Csak saját vagy engedéllyel kezelhető eszközön, megbízható helyi hálózaton használd. A vezérléseket lehetőleg vezetékes kapcsolatról végezd. Ugyanazt a készüléket ne használd párhuzamosan két integrációban. Nem minden firmware és szolgáltatói üzemmód tesztelt; az el nem érhető vezérléseket az integráció korlátozza. Ne nyisd meg a kezelőfelületet az internet felé.

## Hibajelentés és licenc

[GitHub Issues](https://github.com/poli27/Magyar-Telekom-hgw-ont/issues) – add meg a pontos HGW/ONT típust, firmware-t, üzemmódot, HA- és integrációverziót, hibakódot és személyes adatoktól megtisztított diagnosztikai naplót. Jelszót, IP/MAC-címet és eszközazonosítót ne ossz meg.

- [Kiadások és változások](https://github.com/poli27/Magyar-Telekom-hgw-ont/releases)
- [Részletes telepítési és műszaki útmutató](UTMUTATO.md)
- [Biztonság](SECURITY.md)
- [MIT licenc](LICENSE). Az F@st 3896 adapter a [gugahdl/haos-sagemcom-fast3896](https://github.com/gugahdl/haos-sagemcom-fast3896) MIT forrását használja és bővíti; az [eredeti szerzői megjelölés és licenc](LICENSE-GUSTAVO-DUARTE) megmaradt.

## Jogi megjegyzés

Ez a projekt közösségi, nem hivatalos megoldás. A Magyar Telekom név, valamint a kapcsolódó védjegyek és szolgáltatások a jogos tulajdonosaikhoz tartoznak. A projekt célja kizárólag a végfelhasználói integráció és az otthoni automatizálási felhasználás támogatása.
