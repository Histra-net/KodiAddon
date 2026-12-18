# histra.net pro Kodi (`service.histra`)

**Stažení:** nejnovější verze v [Releases](https://github.com/Histra-net/KodiAddon/releases/latest).

Služba pro Kodi, která automaticky posílá do [histra.net](https://histra.net),
co právě sledujete, a synchronizuje knihovnu oběma směry. Plní se tak historie
sledování a rozkoukané filmy a epizody a Kodi ví, co jste viděli jinde.
Funguje na Kodi 19 (Matrix) a novějších.

## Instalace

1. Stáhněte zip addonu (`service.histra-<verze>.zip`) nebo si ho zabalte sami:
   ```powershell
   python package.py
   ```
   Zip vznikne v `dist/`.
2. V Kodi povolte instalaci z neznámých zdrojů:
   *Nastavení → Systém → Doplňky → Neznámé zdroje*.
3. *Doplňky → Instalovat ze souboru zip* a vyberte stažený zip.
4. Otevřete nastavení doplňku **histra.net** a vložte API token
   (viz níže). Tlačítkem **Otestovat připojení** ověříte, že token platí.

## Kde vzít API token

Na histra.net otevřete **Nastavení → API** a vytvořte nový osobní token
(např. s popiskem „Kodi obývák“). Token začíná `hst_` a zobrazí se jen
jednou. Zkopírujte ho do nastavení addonu. Token kdykoli odvoláte tamtéž
a Kodi pak přestane odesílat.

## Co addon posílá

Jediný endpoint: `POST /api/v1/scrobble` s hlavičkou
`Authorization: Bearer hst_…`. Titul se identifikuje externími id, takže
addon histra id nepotřebuje:

| Událost v Kodi | Akce | Průběh |
|---|---|---|
| Začátek přehrávání (po 3 s, až Kodi skočí na uloženou pozici) | `start` | aktuální % |
| Během přehrávání, každých *N* sekund (výchozí 60) | `start` | aktuální % |
| Pauza | `pause` | aktuální % |
| Pokračování po pauze | `start` | aktuální % |
| Zastavení | `stop` | poslední známé % |
| Konec souboru | `stop` | 100 % |
| Vypnutí Kodi během přehrávání | `pause` | poslední známé % |

Ukázka těla:

```json
{ "action": "pause", "progress": 42.5, "session_id": "…",
  "movie": { "tmdb": "27205", "imdb": "tt1375666" } }
```

```json
{ "action": "stop", "progress": 100, "session_id": "…",
  "show": { "tmdb": "1399", "tvdb": "121361" },
  "episode": { "season": 1, "number": 2 } }
```

O tom, zda je titul zhlédnutý, rozhoduje histra.net podle prahu uživatele
(výchozí 90 %): `pause` i `stop` nad prahem zapíšou zhlédnutí do historie,
`start` nikdy. Pod prahem se uloží rozkoukané.

### Odkud se berou id

- **Filmy:** `uniqueid` z knihovny Kodi (tmdb, imdb, tvdb), doplněné
  z `VideoInfoTag` — funguje i pro filmy z doplňků, které id vyplňují.
- **Epizody:** id **seriálu** z knihovny (`VideoLibrary.GetTVShowDetails`)
  + číslo série a dílu. Epizody mimo knihovnu, u kterých Kodi id seriálu
  nezná, se neposílají.
- Položky bez jakéhokoli id (domácí videa, živé TV) se ignorují.

## Obousměrná synchronizace

Běží minutu po startu Kodi, po každé aktualizaci knihovny a pak v intervalu
(výchozí 6 hodin; během přehrávání se odkládá). Ručně: nastavení doplňku →
**Synchronizovat nyní**.

| Směr | Co se přenese | Endpoint |
|---|---|---|
| histra → Kodi | zhlédnuté filmy a epizody se v knihovně označí jako zhlédnuté | `GET /api/v1/tracking/history` |
| histra → Kodi | rozkoukané dostanou pozici pro pokračování (jen když ji Kodi nemá) | `GET /api/v1/scrobble/continue`, `/scrobble/episodes/continue` |
| Kodi → histra | zhlédnuté z knihovny, které histra ještě nemá | `POST /api/v1/sync/watched` |

- Párování: film podle tmdb/imdb, epizoda podle id seriálu + série a dílu.
- `POST /api/v1/sync/watched` hlásí stav, ne nové přehrání — opakovaná
  synchronizace nepřidává zhlédnutí do historie.
- Synchronizace jen **přidává**. Zrušení zhlédnutí se nepřenáší (nejde
  poznat, jestli titul někdo odznačil, nebo ho druhá strana ještě nemá),
  odznačte ho na obou stranách.
- Každý směr jde v nastavení vypnout.

## Nastavení

| Volba | Výchozí | Popis |
|---|---|---|
| API token | — | Osobní token `hst_…` |
| Adresa serveru | `https://histra.net` | Jen pro vlastní instanci nebo vývoj |
| Odesílat filmy / epizody | zapnuto | Vypnutím se daný typ neposílá |
| Interval průběhu | 60 s | Jak často se během přehrávání posílá průběh (15–300 s) |
| Oznámení | vypnuto | Oznámení „Odesílám…“ a „Označeno jako zhlédnuté“ |
| Obousměrná synchronizace | zapnuto | Hlavní vypínač synchronizace knihovny |
| Označit v Kodi zhlédnuté / Pozice z rozkoukaných / Posílat zhlédnuté z Kodi | zapnuto | Jednotlivé směry |
| Interval synchronizace | 6 h | 0 = jen po startu a po aktualizaci knihovny |
| Podrobné logování | vypnuto | Každý scrobble do `kodi.log` |

## Chování při chybách

- **401** (neplatný token): oznámení a do konce přehrávání se nic neposílá.
- **404** (histra titul nezná ani na TMDb): zalogováno, titul se přeskočí.
- **Výpadek sítě / 5xx:** zalogováno, další průběh se pošle v dalším intervalu.

## Struktura

```
service.histra/
  addon.xml                 metadata, služba + skript pro test připojení
  service.py                vstupní bod služby
  script.py                 „Otestovat připojení“ z nastavení
  resources/settings.xml    nastavení
  resources/language/       en_GB, cs_CZ
  resources/lib/api.py      HTTP klient (jen standardní knihovna)
  resources/lib/media.py    zjištění titulu a id přes JSON-RPC
  resources/lib/player.py   události xbmc.Player → scrobble (fronta, 1 vlákno)
  resources/lib/sync.py     obousměrná synchronizace knihovny
  resources/lib/service.py  hlavní smyčka + plánovač synchronizace
```
