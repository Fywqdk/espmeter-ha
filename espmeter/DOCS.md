# ESPMeter

Reads a utility meter (district heating, water, gas, electricity) from a
camera in Home Assistant using OCR, and publishes the value as a sensor
that works with the Energy dashboard.

The heavy OCR work runs in this app instead of on the ESP32, so a cheap
ESP32-CAM only has to take a picture and can sleep the rest of the time.

## How it works

1. The ESP32-CAM wakes up and turns its **ready entity** on.
2. The app turns on the **light**, waits, and takes one or more snapshots
   from the **camera** (only the last one is used).
3. The region of interest (ROI) around the digits is cropped and read with OCR.
4. The result is checked and published through MQTT.
5. The light is turned off and the **sleep switch** sends the ESP32 to deep sleep -
   also if something failed along the way.

## Requirements

- The Mosquitto broker app and the MQTT integration.
- An ESP32-CAM running ESPHome with a camera, a ready switch and a sleep switch.
  See `esphome_example.yaml` in the repository. Keep the `deep_sleep`
  `run_duration` as a failsafe in case Home Assistant is not running.

## Entities

| Entity | Description |
|---|---|
| `sensor.<meter_name>` | The meter reading (`total_increasing`) |
| Confidence | OCR confidence in % |
| Raw value | The digits as read, including leading zeros |
| Status | `OK` or why the last reading was rejected |
| Last reading | Time of the last accepted reading |
| Digits image | The cropped and adjusted digits the OCR saw |
| Camera image | The full camera picture - use it to find the ROI |

All entities become *unavailable* if the app stops.

## Plausibility checks

A `total_increasing` sensor that drops is treated by Home Assistant as a meter
reset, which shows up as a huge fake consumption. Therefore:

- With `digits` set, readings with a missing or extra digit are rejected -
  they would be 10x too small or too large.
- Readings lower than the last accepted value are never accepted.
- With `max_increase_per_hour` set, readings that increase more than that rate
  allows since the last accepted value are rejected. The limit grows with time,
  so a pause in readings does not lock the sensor.

OCR errors are systematic - the same picture gives the same wrong digits - so a
rejected value is never accepted just because it repeats. After replacing the
meter, press **Clear** under *Last accepted value* in the web UI.

The narrow "1" of a seven-segment display often gets low confidence even when it
is read right. A reading equal to or 1 above the last accepted value is therefore
accepted from `low_confidence_threshold` (default 50%) instead of
`confidence_threshold`. Larger steps always need full confidence.

## OCR engine

- **`segments`** - for seven-segment (LCD/LED) displays, which most utility
  meters have. The digits are found on an even grid, and each of the seven
  segments of each digit is checked. The narrow "1" is read as reliably as
  any other digit. Needs `digits` set to the number of digits on the display,
  including leading zeros, and the first digit must be a leading zero.
  The digits image shows the checked segments: green = on, red = off.
- **`easyocr`** - general OCR for other displays. It often reads the "1" of a
  seven-segment display with low confidence or as a 7.

## Finding the ROI

Open **ESPMeter** in the sidebar (or *Open web UI* on the app page):

1. The last camera image is shown. Press **New snapshot** to take a new one -
   this only works while the ESP32 is awake.
2. Drag a box around the digits. Drag inside the box to move it, or a corner
   to resize it. Arrow keys move the box 1 px, Shift + arrow keys resize it.
3. Adjust contrast and brightness. The OCR runs on every change and shows
   what it reads and how confident it is.
4. Press **Save**. The new values are used from the next reading, no restart needed.

The last `keep_images` pictures and a `readings.csv` log are saved in
`/share/espmeter`.

## Running without the Supervisor

On Home Assistant Container/Core installs, use `docker-compose.yml` from the
repository with a long-lived access token.
