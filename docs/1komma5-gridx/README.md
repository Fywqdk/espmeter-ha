# 1KOMMA5° i Home Assistant på den gamle gridX-platform

Gælder hvis du logger ind på **my.1komma5.io** eller **1komma5.gridx.de** og ikke kan bruge den nye Heartbeat-app
eller `auth.1komma5grad.com`.

## Hvad de tre repositories kan

| Repository | Login | Virker med gammel gridX-konto? |
|---|---|---|
| [BirknerAlex/ha-1komma5grad](https://github.com/BirknerAlex/ha-1komma5grad) | `auth.1komma5grad.com` (ny Heartbeat-API) | Nej. README'en siger selv at man skal bruge derlangemarkus' løsning, hvis man logger ind på my.1komma5.io |
| [mrebbert/1komma5-ha](https://github.com/mrebbert/1komma5-ha) | OAuth2 PKCE mod `auth.1komma5grad.com` | Nej. Deres FAQ siger at konti der kun logger ind via my.1komma5.io ikke understøttes, også selvom anlægget kører på gridX |
| [derlangemarkus/1komma5grad_ha](https://github.com/derlangemarkus/1komma5grad_ha) | `gridx.eu.auth0.com` (gridX' egen Auth0) + `api.gridx.de` | **Ja.** Det er den gamle platform |

Løsningen er derfor derlangemarkus' REST-metode. Den logger ind med samme e-mail og adgangskode som på
my.1komma5.io, mod gridX' login-server:

- Token: `POST https://gridx.eu.auth0.com/oauth/token` med `realm: 1komma5grad-authentication-db`,
  `audience: my.gridx`, `client_id: CrqUiQt6VhwOgWHqkX40CgYNlhABF3dB`
- Data: `GET https://api.gridx.de/systems/<system-id>/live` med `Authorization: Bearer <id_token>`
- Liste over dine anlæg: `GET https://api.gridx.de/systems`

Samme gridX-platform bruges af E.ON Home, og biblioteket `gridx-connector` (PyPI) bruger præcis samme
login-metode og endpoints, bare med en anden realm. Det bekræfter at metoden stadig er den platformen bruger.

Pakken her er derlangemarkus' YAML, forbedret:

- E-mail, adgangskode og system-id ligger i `secrets.yaml` i stedet for i selve filen
  (derlangemarkus skriver at han ikke fandt en måde; det gør man ved at lægge hele payload'en i én secret)
- Token-sensoren viser ikke en bid af token som tilstand
- Sensorer bliver *unavailable* når API'et ikke svarer, i stedet for at vise 0 W (som ellers ødelægger statistik)
- kWh-sensorer til Energi-dashboardet: netmålerens tællerværk (hvis anlægget leverer det) og Riemann-integraler
  af produktion, net og batteri
- Danske navne

## 1. Test login og find dit system-id

På din egen computer (kræver kun Python 3):

```bash
python3 test_login.py din@email.dk
```

Scriptet spørger om adgangskoden, logger ind, viser dit **system-id** og udskriver et live-svar, så du kan se
hvilke felter dit anlæg leverer. Intet gemmes.

- *Login fejlede (HTTP 403, "Wrong email or password")*: forkert login, eller kontoen ligger ikke i 1KOMMA5°'s
  gridX-realm. Prøv at logge ind på my.1komma5.io med samme oplysninger.
- *GET /systems giver 401 med id_token, men 200 med access_token*: skift `id_token` til `access_token` i
  `Authorization`-linjen i `1komma5_gridx.yaml`.

Alternativt kan du finde system-id'et som derlangemarkus beskriver: log ind på my.1komma5.io, åbn
udviklerværktøjet (F12) → Network, genindlæs, og find et kald til `https://api.gridx.de/systems/<id>/live`.

## 2. Installer pakken

1. Tilføj i `configuration.yaml` (hvis du ikke allerede bruger packages):

   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```

2. Kopiér `1komma5_gridx.yaml` til `<config>/packages/1komma5_gridx.yaml`.
3. Kopiér de to linjer fra `secrets.example.yaml` ind i din `<config>/secrets.yaml` og udfyld e-mail,
   adgangskode og system-id. Indeholder adgangskoden `"` eller `\`, skal de skrives som `\"` og `\\`.
4. (Anbefalet) Hold token ude af databasen. Tilføj i `configuration.yaml`:

   ```yaml
   recorder:
     exclude:
       entities:
         - sensor.1komma5_api_token
   ```

5. Udviklerværktøjer → YAML → *Tjek konfiguration*, og genstart Home Assistant.

## 3. Entiteter

| Entitet | Indhold |
|---|---|
| `sensor.1komma5_api_token` | Intern. Tilstand = sekunder til udløb, token i attributter |
| `sensor.1komma5_produktion` | Solcelleproduktion, W |
| `sensor.1komma5_husforbrug` | Husets forbrug, W |
| `sensor.1komma5_direkte_forbrug` | Forbrug direkte fra solceller, W |
| `sensor.1komma5_net` | Net, W (+ køb / − salg) |
| `sensor.1komma5_net_kob` / `_net_salg` | Køb og salg delt op, W |
| `sensor.1komma5_batteri` | Batteri, W (+ opladning / − afladning) |
| `sensor.1komma5_batteri_opladning` / `_afladning` | Delt op, W |
| `sensor.1komma5_batteri_ladetilstand` | SoC, % |
| `sensor.1komma5_selvforsyningsgrad` | % |
| `sensor.1komma5_net_kobt_energi_maler` / `_net_solgt_energi_maler` | Netmålerens tællerværk, kWh (kun hvis anlægget leverer `gridMeterReadingPositive/Negative`) |
| `sensor.1komma5_produktion_energi`, `_net_kob_energi`, `_net_salg_energi`, `_batteri_opladning_energi`, `_batteri_afladning_energi` | kWh, beregnet fra W |

### Energi-dashboardet

- **Net**: brug målersensorerne (`..._energi_maler`), hvis de har en værdi; ellers `1komma5 Net køb energi` og
  `1komma5 Net salg energi`.
- **Solceller**: `1komma5 Produktion energi`.
- **Batteri**: `1komma5 Batteri opladning energi` (ind) og `1komma5 Batteri afladning energi` (ud).

De beregnede kWh-sensorer tæller kun mens Home Assistant kører, og afviger lidt fra 1KOMMA5°'s egne tal.

## Hvis noget ikke virker

- Fortegn: tjek i live-svaret fra `test_login.py`. Hvis `battery.power` er positiv når batteriet *lader*,
  så byt om på fortegnene i de tre batterisensorer. Hvis `grid` er et objekt og ikke et tal, er dit anlæg på en
  nyere API-version; send mig live-svaret (uden system-id), så tilpasser vi skabelonerne.
- Hvis `sensor.1komma5_api_token` er *unknown*: login fejler. Se loggen (Indstillinger → System → Logs, søg
  efter `rest`).
- Det er et uofficielt API. 1KOMMA5° kan lukke det, særligt når din konto bliver flyttet til den nye platform.
  Så skifter du til BirknerAlex' eller mrebbert's integration.
