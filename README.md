# ESPMeter for Home Assistant

Read utility meters (district heating, water, gas, electricity) with a cheap
ESP32-CAM and OCR, directly in Home Assistant.

[![Add repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FFywqdk%2Fespmeter-ha)

The ESP32-CAM runs plain ESPHome and only takes pictures. The OCR runs in a
Home Assistant app on your server, so the ESP32 can spend most of its time in
deep sleep - and a reading can never freeze the camera.

The idea is inspired by [AI-on-the-edge-device](https://github.com/jomjol/AI-on-the-edge-device),
which does the image recognition on the ESP32 itself.

## Features

- Reads the meter every time the ESP32 wakes up - no fixed schedule needed
- Sends the ESP32 back to deep sleep after every reading, also when something fails
- Sensors through MQTT discovery, ready for the **Energy dashboard**
- Web page in the Home Assistant sidebar to draw the region of interest on the
  camera image and test the OCR live
- Rejects implausible readings (lower than the last one, or too large jumps)
  so a misread digit never ruins your statistics
- Reports problems in a status sensor, and all entities become *unavailable* if the app stops
- Seven-segment engine that checks each segment of each digit - reads the narrow "1" of LCD meters reliably
- Runs fully offline - the OCR model is part of the image

## How it works

```
 ESP32-CAM (ESPHome)                     ESPMeter app                       Home Assistant
 ───────────────────                     ────────────                       ──────────────
 wakes up, "Ready" switch on  ───────▶  sees the switch turn on
                              ◀───────  turns on the light
                              ◀───────  takes snapshot(s) via HA
                                        crops the digits, runs OCR
                                        checks the value  ───────────────▶ sensor.<meter> (MQTT)
                              ◀───────  light off, "Sleep" switch on
 deep sleep (e.g. 3 min)
```

## Requirements

- Home Assistant OS or Supervised on **amd64** or **aarch64** (e.g. Raspberry Pi 4/5).
  For other installs, see [Running without the Supervisor](#running-without-the-supervisor).
- The **Mosquitto broker** app and the **MQTT** integration.
- An **ESP32-CAM** with ESPHome, placed in front of the meter, ideally with a
  small LED for even light. See [ESPHome](#esphome).

## Installation

1. Click the button above, or go to **Settings → Apps → App store → ⋮ → Repositories**
   and add `https://github.com/Fywqdk/espmeter-ha`.
2. Install **ESPMeter**. The first build takes a while - the OCR libraries are large.
3. On the **Configuration** tab, set your camera, ready, light and sleep entities.
4. Start the app and open **ESPMeter** in the sidebar to set the region of interest.

## ESPHome

The ESP32 needs four things, see [`esphome_example.yaml`](esphome_example.yaml)
for a complete config for the AI-Thinker ESP32-CAM:

| What | Example entity | Purpose |
|---|---|---|
| Camera | `camera.fjernvarme` | The picture of the meter |
| Ready switch | `switch.fjernvarme_ready_state` | Turned on by the ESP32 when it has booted - this starts a reading |
| Light | `switch.fjernvarme_cam_light` | Optional, turned on before the picture is taken |
| Sleep switch | `switch.fjernvarme_sleep_switch` | Optional, sends the ESP32 into deep sleep |

Keep `run_duration` in the `deep_sleep:` section. It makes the ESP32 go to sleep
on its own if Home Assistant is not there to send it to sleep.

## Configuration

| Option | Default | Description |
|---|---|---|
| `meter_name` | Fjernvarme | Device name in Home Assistant, also used in the entity IDs |
| `camera_entity` | | Camera pointing at the meter |
| `ready_entity` | | Entity that turns `on` when the camera is ready |
| `light_entity` | | Optional light or switch turned on before the picture |
| `sleep_entity` | | Optional switch turned on after the reading |
| `light_delay` | 10 | Seconds to wait after turning on the light |
| `snapshots` | 2 | Pictures to take - only the last is used, the first ones let the camera adjust exposure |
| `snapshot_interval` | 5 | Seconds between snapshots |
| `roi` | | The rectangle around the digits. Easiest set from the web page |
| `contrast` / `brightness` | 1.0 / 21 | Image adjustment before the OCR. Easiest set from the web page |
| `confidence_threshold` | 85 | Minimum OCR confidence (%) for a reading to be accepted |
| `low_confidence_threshold` | 50 | Lower minimum for readings equal to or 1 above the last accepted value - helps with the narrow "1" on seven-segment displays. 0 = off |
| `device_class` | energy | `energy`, `water`, `gas` or `none` |
| `unit_of_measurement` | kWh | Unit of the meter, e.g. kWh, MWh, m³ |
| `ocr_engine` | easyocr | `segments` for seven-segment (LCD/LED) displays - reads each segment, so the narrow "1" is read reliably. Needs `digits`. `easyocr` for other displays |
| `digits` | 0 | Number of digits on the meter, including leading zeros. Readings with more or fewer are rejected. 0 = off |
| `max_increase_per_hour` | 0 | Highest believable consumption per hour, e.g. 30 kWh/h. The allowed increase grows with the time since the last accepted reading. 0 = off |
| `trigger_timeout` | 30 | Minutes without a reading before the status says `No trigger received`. 0 = off |
| `keep_images` | 10 | Pictures kept in `/share/espmeter` for debugging |
| `mqtt_host` … `mqtt_password` | | Only needed if you do not use the Mosquitto broker app |

## Entities

All entities belong to one MQTT device named after `meter_name`:

| Entity | Description |
|---|---|
| `sensor.<meter_name>` | **The meter reading** (`total_increasing`) - use this one in the Energy dashboard |
| `sensor.<meter_name>_confidence` | OCR confidence in % |
| `sensor.<meter_name>_raw_value` | The digits as read, including leading zeros |
| `sensor.<meter_name>_status` | `OK`, or why the last reading was rejected |
| `sensor.<meter_name>_last_reading` | Time of the last accepted reading |
| `image.<meter_name>_digits_image` | The cropped digits as the OCR saw them |
| `image.<meter_name>_camera_image` | The full camera picture |

**District heating in the Energy dashboard:** Home Assistant has no district heating
category. Add the sensor under **Gas consumption** (it accepts kWh), or under
**Individual devices**.

### OCR engine

- **`segments`** - for seven-segment (LCD/LED) displays, which most utility
  meters have. The digits are found on an even grid, and each of the seven
  segments of each digit is checked. The narrow "1" is read as reliably as
  any other digit. Needs `digits` set to the number of digits on the display,
  including leading zeros, and the first digit must be a leading zero.
  The digits image shows the checked segments: green = on, red = off.
- **`easyocr`** - general OCR for other displays. It often reads the "1" of a
  seven-segment display with low confidence or as a 7.

### Plausibility checks

Home Assistant treats a `total_increasing` sensor that drops as a meter reset,
which shows up as a huge fake consumption. ESPMeter therefore rejects:

- readings with a missing or extra digit (with `digits` set) - they are 10x too small or too large,
- readings lower than the last accepted value,
- readings that increase faster than `max_increase_per_hour` allows since the last accepted value.

OCR errors are systematic - the same picture gives the same wrong digits - so a
rejected value is never accepted just because it repeats. After replacing the
meter, press **Clear** under *Last accepted value* on the web page.

The narrow "1" of a seven-segment display often gets low confidence even when it is
read right. Readings equal to or 1 above the last accepted value are therefore accepted
from `low_confidence_threshold` (50%) instead of `confidence_threshold`.

**Tip:** leave a little space around the digits when you draw the region of interest.
If the edge of the box cuts a digit, the OCR may drop it or read an extra one.

Every reading, accepted or not, is logged in `/share/espmeter/readings.csv`.

See [docs/troubleshooting.md](docs/troubleshooting.md) if readings stop or look wrong.

## Running without the Supervisor

On Home Assistant Container or Core installs, run the same image with Docker:

1. Copy `options.example.json` to `options.json` and edit it.
2. Create a long-lived access token in Home Assistant (*Profile → Security*).
3. Fill in [`docker-compose.yml`](docker-compose.yml) and run `docker compose up -d --build`.

The web page is then on port 8099. It has no password - keep it on your local network.

## Development

```bash
# Build the image
docker build -t espmeter-test espmeter

# Quick OCR test inside the container
docker run --rm --entrypoint /opt/venv/bin/python3 -w /app espmeter-test \
  -c "from ocr import MeterReader; MeterReader(); print('OCR model loads')"
```

Bump `version` in `espmeter/config.yaml` and add a line to
[`espmeter/CHANGELOG.md`](espmeter/CHANGELOG.md) for every change, so Home
Assistant offers the update.

## Limitations

- The image is about 2 GB because of PyTorch, which EasyOCR is built on.
- Only amd64 and aarch64 - PyTorch is not available for armv7 or i386.
- Reads one row of digits. Analog dials and pointers are not supported.

## License

[MIT](LICENSE)
