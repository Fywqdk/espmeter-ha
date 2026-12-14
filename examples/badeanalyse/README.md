# Badeanalyse 🚿

Finder bade ud fra luftfugtighed og temperatur på badeværelset og
fjernvarmemåleren (ESPMeter). Den regner ud, hvor længe vandet løb, hvor længe
man var på badet, hvor meget varme der blev brugt, og hvad det kostede.

| Fil | Hvad |
|---|---|
| [`badeanalyse_blueprint.yaml`](badeanalyse_blueprint.yaml) | **Blueprint** - du vælger sensorerne i UI'et |
| [`badeanalyse_sensorer.yaml`](badeanalyse_sensorer.yaml) | Valgfri pakke med sensorer: sidste bad, i dag, denne måned, månedens længste bad |
| [`tjek_bade.py`](tjek_bade.py) | Kører blueprintets regler på historik (fugt + `readings.csv`) - til at prøve tærskler af |
| [`find_bade.py`](find_bade.py) | Finder varmt vand bagudrettet i `readings.csv` alene |

Forudsætter, at varmt vand kommer fra en **gennemstrømsunit** på fjernvarmen,
og at der er en fugtsensor på badet, fx Danfoss Icon2 via Zigbee2MQTT. Unitten
kan trække 25-35 kW, men et brusebad bruger i praksis ~15-20 kW (målt her).

## Sådan virker det

Fugten er bedst til at se, *hvornår* nogen er i bad, og måleren til at se, *hvor
meget* varme der bruges. Et eksempel fra et rigtigt bad (Icon2, 13/12):

```
        20:16  20:21  20:26  20:36  20:45  20:50  20:55  21:00
fugt %   47  →  74  →  82  →  87  →  89  →  72  →  53  →  45
temp °C 21.5 → 21.9 → 22.4 → 22.7 → 23.1 → 22.1 → 21.1 → 20.5
               ↑ start (+27 i én måling)    ↑ slut (vinduet åbnes)
```

1. **Start:** fugten springer mindst 10 %-point i én måling. Badet starter også,
   hvis måleren ser varmt vand, og fugten derefter stiger 10 %-point inden for 10 min.
   Når et vindue lukkes, stiger fugten kun 5-10, så det tæller ikke.
2. **Under badet** følges højeste fugt og temperatur og sidste "varmtvandstrin"
   på måleren. Et trin er varmt vand, hvis effekten siden forrige trin er over 8 kW.
   Gulvvarmen giver ~1 kWh hver 25. min (~2,5 kW), et bad ~1 kWh hver aflæsning (3,4 min).
3. **Slut:** fugten falder 3 %-point, **eller** temperaturen falder 1 °C fra toppen
   (døren eller vinduet åbnes). Samtidig skal måleren have **aflæst** i 8 min uden
   varmt vand, så den har nået at registrere hele badet. Er aflæsningerne afvist
   (fx af plausibilitetsgrænsen) eller ulæselige, venter den, til måleren er med igen.
4. **Energi** = målerstigning fra før badet til slut − basisforbrug × tid.
   **Pris** = energi × kr/kWh.

Du får tre tal for tid:

| | |
|---|---|
| **Varighed** | Hvor længe vandet løb: fra start til sidste varmtvandstrin på måleren (± 3 min). Ved meget korte bade skønnes den ud fra energien |
| **Tid på badet** | Fra start til fugt eller temperatur falder. Badet 14/12 havde fx 48 min vand og **108 min** på badet 😄 |

Fugt uden varmt vand (fx tøjtørring) tælles ikke: et bad skal bruge mindst 1 kWh.

## Installation

### 1. Blueprint

Kopiér `badeanalyse_blueprint.yaml` til
`/config/blueprints/automation/badeanalyse/badeanalyse.yaml`. Du kan også
importere det fra GitHub-URL'en under *Indstillinger → Automatiseringer →
Blueprints → Importér*, når filen ligger på main-branchen.

Opret så **én automation pr. badeværelse** ud fra blueprintet. De deler måleren. Vælg:

| Input | Eksempel |
|---|---|
| Rum | `Lille bad` - står i logbogen, eventen og på sensorerne |
| Luftfugtighed på badet | `sensor.icon2_humidity_9` |
| Temperatur på badet | `climate.gt_lille_bad` - for en climate-entitet bruges `current_temperature` |
| Fjernvarmemåler | `sensor.fjernvarme` |
| Sidste aflæsning | `sensor.fjernvarme_last_reading` - anbefales. Uden den kan et bad slutte, før måleren har indhentet det |
| Pris pr. kWh | Inkl. moms og afgifter, eller vælg en entitet med prisen |
| Basisforbrug | ~2,5 kW (målt 14/12). Er det koldt og bruger gulvvarmen mere, så sæt det op. 0,5 kW forkert giver ca. 0,3 kWh fejl pr. bad |

Under **Efter badet** kan du tilføje handlinger, fx en notifikation:

```yaml
action: notify.mobile_app_din_telefon
data:
  title: Bad slut 🚿
  message: "{{ varighed }} min under bruseren, {{ tid_paa_badet }} min på badet = {{ pris }} kr"
```

Variabler: `rum`, `varighed`, `tid_paa_badet` (min), `energi` (kWh), `pris` (kr), `start`.

Hvert bad skrives også i logbogen, og der fyres en event `badeanalyse_bad`.

### 2. Sensorer (valgfri)

Slå pakker til i `configuration.yaml`, hvis det ikke allerede er gjort, og læg
`badeanalyse_sensorer.yaml` i `/config/packages/`. Genstart bagefter.

```yaml
homeassistant:
  packages: !include_dir_named packages
```

| Sensor | |
|---|---|
| `sensor.sidste_bad_pris` | kr. Attributter: start, slut, varighed, tid på badet, energi |
| `sensor.sidste_bad_varighed`, `sensor.sidste_bad_tid_pa_badet`, `sensor.sidste_bad_energi` | |
| `sensor.bade_i_dag`, `sensor.badepris_i_dag` | Nulstilles ved midnat |
| `sensor.bade_denne_maned`, `sensor.badeenergi_denne_maned`, `sensor.badepris_denne_maned` | Nulstilles den 1. |
| `sensor.laengste_bad_denne_maned` | Månedens rekord, med start og pris 🏆 |

## Tip: plausibilitetsgrænsen i ESPMeter

Er `max_increase_per_hour` lavere end det, et bad trækker (gulvvarme + bruser,
~20 kW), afvises aflæsningerne **i resten af badet**. Grænsen er et gennemsnit
siden sidste godkendte aflæsning, og badet trækker hele tiden over den. Sådan
gik det 14/12: alle aflæsninger fra 15:46 til 16:14 blev afvist (grænsen ser ud
til at være 15). Energien kommer med bagefter i ét stort trin, så prisen bliver
rigtig, men måleren kan ikke se, hvornår vandet løb. Sæt den til fx **50**. Så
fanger den stadig læsefejl, men ikke et bad.

## Test

Blueprintet er kørt i Home Assistant 2026.2 med rigtige data for flere bade.
De 30 dage fra 14/11 er kørt for begge badeværelser med [`tjek_bade.py`](tjek_bade.py),
som bruger samme regler. Den giver det samme som Home Assistant på de bade, der
er kørt i begge (±1 kWh, fordi testen i HA lagde hændelser i samme minut sammen).

| | Bade | Vand pr. bad | kWh | Kr (0,85 kr/kWh) |
|---|---|---|---|---|
| Lille bad | 14 | 6-96 min, typisk 10-50 | 124,2 | 106 |
| Stort bad | 25 | 4-11 min | 50,2 | 43 |
| **I alt** | **39** | | **174,4** | **148** |

Derudover blev 9 bade fundet ud fra fugten, men uden varmedata (5 t 15 min på badet).

Det lille badeværelse har de lange bade. Fx 21/11 (96 min vand, 142 min på badet,
20 kr), 29/11 (94 min, 19 kr) og 14/12 (48 min vand, 107 min på badet, 15 kr). I det
store er det korte morgenbade.

- Alle fugtspring på 10 %-point eller mere blev fundet som bad. Ingen mindre spring
  (vinduer der lukkes o.l.) startede et bad.
- Energien passer med `find_bade.py` (måleren alene) inden for ~1 kWh.
- 29/11 blev aflæsningerne afvist i 80 min (plausibilitetsgrænsen). Blueprintet venter,
  til måleren har indhentet badet, når *Sidste aflæsning* er valgt.
- 9 bade kunne ikke måles, fordi EasyOCR næsten ingen aflæsninger godkendte. Med
  segment-motoren (fra 14/12) er det ikke længere et problem.
- 2/12 blev begge badeværelser brugt samtidig. `tjek_bade.py` tæller energien én gang og
  deler den (6,3 + 1,8 kWh). Blueprintet ville have talt den dobbelt (8,1 + 7,1 kWh).
  Det skete kun den ene gang på 30 dage.

Regn med ±1 kWh pr. bad (målerens opløsning) og ± et par minutter.

Prøv selv med andre tærskler:

```bash
python3 tjek_bade.py lille_bad.csv stort_bad.csv /share/espmeter/readings.csv --pris 0.85 --stig 8
```

Én historik-CSV pr. badeværelse (fugtsensoren og evt. climate-entiteten). Filnavnet bruges
som rummets navn. Til sidst vises pris og tid samlet pr. badeværelse, og hvor mange bade
der kun blev fundet ud fra fugten, fordi måleren havde huller (markeret `(?)`).

## Bagudrettet: `find_bade.py`

Kører med ren Python, fx fra *Advanced SSH & Web Terminal*. Bruger kun måleren:

```bash
python3 find_bade.py /share/espmeter/readings.csv --pris 0.85
```

- **Vindue** = tid fra første til sidste hurtige trin - hvor længe vandet løb.
  **Min** = energi / bruserens effekt (`--unit-kw`, 18) - et skøn.
- Uden fugtdata finder den også andet varmt vand (opvask o.l.) på 2-3 kWh. De store
  er bade: på dine data fra 3/11 fx 21/11 og 29/11 med 22-24 kWh 😮
- Bade tættere end 10 min (`--flet`) slås sammen. Bade under ~2 kWh (`--min-kwh`) kan ikke
  skelnes fra støj.
- `--csv bade.csv` gemmer resultatet. `--fra` vælger startdato (default: skiftet til
  segment-motoren 14/12 kl. 15:25).
- Virker også med en historik-CSV fra HA for `sensor.fjernvarme`, men tiderne bliver grovere.

## Rørfølere: `varmtvand_esp8266.yaml` / `varmtvand_esp32.yaml`

En selvstændig ESPHome-enhed (ESP8266 eller ESP32) med DS18B20-følere på rørene med varmt vand.
Et bad kan så ses direkte på røret til det badeværelse, og samtidige bade kan skilles ad.

**Ledninger** (én fælles 3-leder-bus, alle følere parallelt):

| DS18B20 | ESP8266 |
|---|---|
| VDD (rød) | 3V3 |
| GND (sort) | GND |
| DATA (gul) | GPIO4 (D2 på ESP8266) + 4,7 kΩ pull-up til 3V3 |

- Brug ikke parasitstrøm (VDD til GND). Det er ustabilt med mange følere.
- Med lange ledninger (over ~10 m i alt) eller mange følere: sænk pull-up til 2,2 kΩ.
- Monter føleren tæt mod røret med strips, gerne med varmeledningspasta, og isoler udenpå.
  Det er stigningen, der skal bruges, ikke den præcise vandtemperatur.

**Første opstart:**

1. Opret i `secrets.yaml`: `wifi_ssid`, `wifi_password`, `varmtvand_api_key`
   (generér med `openssl rand -base64 32`), `varmtvand_ota_password` og
   `varmtvand_ap_password`.
2. Ret `board:` (`d1_mini` for Wemos D1 mini, `nodemcuv2` for NodeMCU) og flash via USB.
3. I loggen står `Found devices:` med en adresse (`0x...`) for hver føler.
4. Find ud af, hvilken føler der sidder hvor: tilslut dem én ad gangen, eller hold
   en føler i hånden ad gangen og se, hvilken der stiger. Du kan også åbne én hane ad gangen.
5. Skriv adresserne ind i stedet for `0x000...01` osv. Slet de poster, du ikke bruger,
   eller kopiér flere.

Følerne måles hvert 5. sekund, men sendes kun til HA ved en ændring på 0,2 °C, eller
mindst hvert 5. minut. En badestart kan derfor ses inden for få sekunder.

## Begrænsninger

- Den ved ikke, *hvem* der er i bad 😉
- Andet varmt vand i samme periode (opvask) tæller med i badet.
- Bader to på hver sit badeværelse samtidig, får begge automationer hele målerstigningen,
  så energien tælles dobbelt. `tjek_bade.py` deler den i stedet efter, hvor længe fugten
  steg i hvert rum.
- To bade lige efter hinanden bliver ét, hvis fugten ikke når at falde imellem.
- Genstartes Home Assistant midt i et bad, går det bad tabt.
- Fugtsensoren melder kun hvert ~5. min. Starten registreres derfor typisk et
  par minutter efter, vandet er tændt. Det korrigeres for i energien.
