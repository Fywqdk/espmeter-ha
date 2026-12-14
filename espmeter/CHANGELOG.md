# Changelog

## 0.4.0

- New option `ocr_engine: segments` for seven-segment displays. Instead of general OCR it finds the
  digits on an even grid and checks which of the seven segments are dark. EasyOCR often read the
  narrow "1" with low confidence or as a 7, which stopped readings for up to 37 hours. Needs `digits`.
- With the segments engine the digits image shows the checked segments (green = on, red = off).
- EasyOCR is only loaded when it is used.

## 0.3.1

- New option `low_confidence_threshold` (default 50%): a reading equal to or 1 above the last
  accepted value is accepted from this lower confidence. The narrow "1" on seven-segment displays
  gave low confidence even when read right, so readings could stop for hours (e.g. at 42100).
  Larger steps still need `confidence_threshold`.

## 0.3.0

- **Fix:** a wrong reading could be accepted just because it was read 3 times in a row.
  OCR errors repeat on the same picture, so this rule is removed.
- New option `digits`: readings with a missing or extra digit (10x too small or too large) are rejected.
- `max_increase` is replaced by `max_increase_per_hour`: the allowed increase now grows with the time
  since the last accepted reading, so a reading is not stuck after a long pause.
- Readings lower than the last accepted value are never accepted. Use *Clear* under
  *Last accepted value* in the web UI after replacing the meter.
- Web UI: shows the last accepted value and warns when the preview has the wrong number of digits.

## 0.2.2

- Web UI: no black box and no accidental ROI change when there is no image yet
- Clear error when the camera entity does not exist (HTTP 404) instead of "probably asleep"
- Warns in the log, the status sensor and the web UI if a configured entity does not exist

## 0.2.1

- Web UI: long texts and error messages wrap inside their boxes, fixed input fields overflowing in Firefox
- Shorter error messages in the web UI (full details in the app log)

## 0.2.0

- Web UI (Ingress) to draw the region of interest on the camera image and test the OCR live

## 0.1.0

- First version
