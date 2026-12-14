# Badeanalyse 🚿

Finder bade ud fra luftfugtigheden på badeværelset og fjernvarmemåleren
(ESPMeter), og regner ud hvor længe de varede, hvor meget varme de brugte, og
hvad de kostede.

To dele:

| Fil | Hvad |
|---|---|
| [`badeanalyse.yaml`](badeanalyse.yaml) | Home Assistant-pakke: finder bade live og laver sensorer med pris pr. bad, pr. dag og pr. måned |
| [`find_bade.py`](find_bade.py) | Script der finder bade bagudrettet i `readings.csv` - til at tjekke og justere tærskler |

Forudsætter et hus hvor varmt vand kommer fra en **gennemstrømsunit** på
fjernvarmen (25-35 kW, mens vandet løber) og en fugtsensor på badet, fx
Danfoss Icon2 via Zigbee2MQTT.

## Sådan virker det

Måleren har kun 1 kWh opløsning og aflæses hver ~3,4 min. Gulvvarmen giver
~1 kWh hver 25. min, mens et bad giver 1-2 kWh *hver* aflæsning. Fugten er
derfor bedst til at se *hvornår*, og måleren til at se *hvor meget*:

```
fugt %   55 ──────╱‾‾‾‾‾‾‾‾‾‾╲___________
                  ↑ start     ↑ top = slut
måler  ──┐  ┌─┐┌┐┌┐┌┐┌┐┌──┐  ┌──────
         └──┘ └┘└┘└┘└┘└┘  └──┘
         |←15 min→|  bad   |← 10 min →|  energi = stigning - basis × hele vinduet
```

1. **Start:** fugten stiger 5 %-point eller mere over 10 min. Har måleren set
   varmt vand (> 8 kW) lige før, regnes badet fra da.
2. **Under badet** gemmes højeste fugt og sidste "varmtvandstrin" på måleren.
3. **Slut:** fugten er faldet 3 %-point fra toppen, og måleren har ikke set
   varmt vand i 8 min. Sluttidspunktet er det seneste af fugt-toppen og sidste
   varme trin. (Står fugten stille på 99 % med lukket dør, afgør måleren det.)
4. **10 min efter** - når måleren har indhentet badet - regnes energien ud:
   målerstigningen fra ~15 min før start til nu, minus basisforbruget
   (gulvvarmen) for hele perioden. Basis er et glidende gennemsnit af
   målerens trin uden bade (`input_number.badeanalyse_basis_kw`).
5. Pris = energi × `input_number.fjernvarme_pris`.

Fugt uden varmt vand (tøjtørring o.l.) tælles ikke: et bad skal bruge mindst 1 kWh.

## Installation

1. Slå pakker til i `configuration.yaml`, hvis det ikke allerede er gjort:
   ```yaml
   homeassistant:
     packages: !include_dir_named packages
   ```
2. Kopiér `badeanalyse.yaml` til `/config/packages/`.
3. Ret entity-id'erne øverst i filen (søg/erstat), hvis dine hedder noget andet:
   - `sensor.badevaerelse_luftfugtighed` - Icon2-sensorens fugt på badet
   - `sensor.fjernvarme` og `sensor.fjernvarme_last_reading` - fra ESPMeter
4. **Udviklerværktøjer → YAML → Tjek konfiguration**, og genstart.
5. Sæt **Fjernvarmepris** (`input_number.fjernvarme_pris`) i kr/kWh inkl. moms
   og afgifter under *Indstillinger → Enheder og tjenester → Hjælpere*.

Basisforbruget starter på 0 og er på plads efter et par timer.

## Sensorer

| Sensor | |
|---|---|
| `sensor.sidste_bad_pris` | kr - attributter: start, slut, varighed, energi, basis |
| `sensor.sidste_bad_varighed` | min |
| `sensor.sidste_bad_energi` | kWh |
| `sensor.bade_i_dag`, `sensor.badepris_i_dag` | nulstilles ved midnat |
| `sensor.bade_denne_maned`, `sensor.badeenergi_denne_maned`, `sensor.badepris_denne_maned` | nulstilles den 1. |
| `sensor.laengste_bad_denne_maned` | månedens rekord, med start og pris 🏆 |
| `input_boolean.badeanalyse_bad_igang` | tændt mens et bad er i gang |

Hvert bad skrives også i logbogen, og der fyres en event `badeanalyse_bad` med
alle tal, som du kan bruge i egne automationer (fx en notifikation - der er et
udkommenteret eksempel i scriptet `badeanalyse_beregn`).

Eksempel på kort:

```yaml
type: entities
title: Bade
entities:
  - entity: input_boolean.badeanalyse_bad_igang
    name: Bad i gang
  - entity: sensor.sidste_bad_varighed
  - entity: sensor.sidste_bad_pris
  - entity: sensor.badepris_i_dag
  - entity: sensor.badepris_denne_maned
  - entity: sensor.laengste_bad_denne_maned
```

## Justering

Tærsklerne står som `variables` øverst i automationerne og scriptet:

| Hvor | Variabel | Default | |
|---|---|---|---|
| Find bad | `fugt_stigning` | 5 | %-point stigning over 10 min, der starter et bad. Sænk hvis bade misses, hæv ved falske bade |
| Find bad | `fugt_fald` | 3 | %-point fald fra toppen = vandet er slukket |
| Find bad | `varme_pause_min` | 8 | min uden varmt vand på måleren før slut |
| Varmt vand | `varme_kw` | 8 | effekt der tolkes som varmt vand |
| Beregn | `min_kwh` | 1.0 | mindste energi for at tælle som bad |
| Beregn | `unit_kw` | 30 | unittens effekt - bruges til "varighed ud fra energi" |

Se på historikken for fugtsensoren under et par bade: hvor hurtigt stiger den,
og hvor ofte melder den? Melder den sjældnere end hvert 2.-3. minut, bliver
start og slut tilsvarende upræcise.

### Tip: plausibilitetsgrænsen i ESPMeter

Står `max_increase_per_hour` på 30 og trækker unitten over 30 kW, afvises
aflæsningerne **i hele resten af badet** (grænsen er et gennemsnit siden sidste
godkendte aflæsning, og badet løber hele tiden fra den). Energien kommer med
bagefter i ét stort trin, så prisen bliver rigtig, men måleren kan ikke længere
se hvornår vandet løb. Sæt den til fx **50**, så den stadig fanger læsefejl,
men ikke et bad.

## Tjek bagudrettet: `find_bade.py`

Kører med ren Python (intet at installere), fx fra *Advanced SSH & Web Terminal*:

```bash
python3 find_bade.py /share/espmeter/readings.csv --pris 0.85
```

```
651 aflæsninger, 14/12 15:31 - 16/12 15:27 (48 t), 160 kWh i alt

Start         Min  Vindue    kWh      Kr  Basis kW
14/12 19:09    11      12    5.4    4.59      2.14
15/12 07:11    33      42   16.6   14.11      3.00
15/12 21:01    19      22    9.7    8.24      2.14

3 bade, 31.7 kWh, 26.94 kr
```

- **Min** = energi / unittens effekt (`--unit-kw`, 30). Oftest det mest præcise bud på varigheden.
- **Vindue** = tid fra første til sidste hurtige trin. Bliver for langt, når aflæsninger er
  afvist midt i badet, eller når måleren runder ned og sidste kWh først tikker bagefter.
- Bade tættere end 10 min (`--flet`) slås sammen - to unger i træk bliver ét bad.
- Bade under ~2 kWh (`--min-kwh`), dvs. under 4-5 min, kan ikke skelnes fra støj.
- `--csv bade.csv` gemmer resultatet. `--fra` vælger startdato (default: skiftet til
  segment-motoren 14/12 kl. 15:25 - de tidligere EasyOCR-data har store huller).
- Virker også med en historik-CSV downloadet fra HA (*Historik → Download data*) for
  `sensor.fjernvarme`, men den har kun tidspunkter for *ændringer*, så tiderne bliver
  grovere end med `readings.csv`.

Eksemplet ovenfor er fra simulerede data med kendte bade (12 min/6,0 kWh, to bade i træk på
25+8 min/17,0 kWh og 18 min/10,2 kWh). Energien rammer inden for ~0,5 kWh og "Min" inden
for 1 min. Tjek gerne mod et par bade, hvor du kender tid og længde.

## Begrænsninger

- Det er et estimat: ±1 kWh pr. bad pga. målerens opløsning, og ± et par minutter på tiden.
- Den ved ikke *hvem* der er i bad 😉 - men tidspunktet afslører nok en del.
- Andet varmt vand i samme periode (opvask, håndvask) tæller med i badet.
- To bade lige efter hinanden kan blive til ét, hvis fugten ikke når at falde imellem.
