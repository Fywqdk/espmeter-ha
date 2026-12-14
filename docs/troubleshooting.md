# Troubleshooting

Lessons from running ESPMeter on a district heating meter with a
seven-segment LCD. Every reading is logged in `/share/espmeter/readings.csv`
(time, raw digits, confidence, status) - start there.

## Readings stop although the raw value looks right

**Status `Confidence too low`, often when the value contains a 1.**
EasyOCR is trained on printed text, where a "1" sits in the middle of its
place. On a seven-segment display it only uses the two right segments, so
EasyOCR reads it with low confidence, as a 7, or drops it. In one month of
data, 88% of readings ending in 1 were below the threshold, and readings
stopped for up to 37 hours while the meter showed `0041xxx`.

Fix: `ocr_engine: segments` with `digits` set. It checks each segment of each
digit and reads the "1" like any other digit. The digits image shows the
checked segments (green = on, red = off) - if the boxes do not sit on the
segments, adjust the ROI.

## Values 10 times too small or too large

A missing or extra digit (`004027` instead of `0040270`). Set `digits` so such
readings are rejected. Leave a little space around the digits in the ROI -
an edge that cuts a digit gives missing or extra digits.

Never accept a value just because it is read several times in a row: OCR
errors are systematic, the same picture gives the same wrong digits.

## `Rejected: increase of X is more than the Y allowed`

`max_increase_per_hour` is a rate, not a step per reading:

    allowed = ceil(max_increase_per_hour × hours since the last accepted reading)

With a reading every 3-4 minutes, only about +1 to +2 is allowed right after
an accepted reading. Short peaks (an instantaneous hot water unit can draw
30+ kW) are caught up on later readings. If the status shows this many times
in a row with full confidence and steadily rising values, the real
consumption is above the limit - raise it. The unit's rated power on its
nameplate is a good upper bound.

**Clear** in the web UI forgets the last accepted value, so the next reading
is accepted without the plausibility checks. Check the display first.

## The meter entity is missing

The entities come from MQTT discovery. Deleting the device in Home Assistant
(for example while removing an old installation with the same meter name)
also deletes the discovery config. Restart the app to send it again. If the
entity gets a new entity ID, rename it back so the history and the Energy
dashboard continue.

## `Error: 500, message='Internal Server Error'` in the status

Home Assistant answered 500 when the app turned on the light at the start of
a reading. ESPHome reports this when the ESP32 is not connected - it was
asleep or offline. A common cause is another installation or automation
using the same ready or sleep switch and sending the ESP32 to sleep in the
middle of a reading. Make sure only one installation reads the meter.
