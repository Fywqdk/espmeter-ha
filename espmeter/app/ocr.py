"""Crops the meter digits from an image and reads them.

Two engines:
  easyocr  - general OCR, works on most displays
  segments - checks each segment of a seven-segment display (see segments.py)
"""
import logging
import os
import threading
from dataclasses import dataclass

import cv2
import numpy as np

import segments

log = logging.getLogger(__name__)

MODEL_DIR = os.environ.get('EASYOCR_MODEL_DIR', '/opt/easyocr')


@dataclass
class Reading:
    value: int | None       # None if no digits were found or a digit is unreadable
    confidence: float       # 0-100
    raw: str                # digits as read, including leading zeros ('?' = unreadable digit)
    roi_jpeg: bytes         # the processed crop that was read


class MeterReader:
    def __init__(self, s):
        # Settings are read on every call, so changes from the web UI apply at once
        self._s = s
        # Readings and previews from the web UI may run at the same time
        self._lock = threading.Lock()
        self._easyocr = None
        if s.ocr_engine == 'easyocr':
            self._load_easyocr()

    def _load_easyocr(self):
        with self._lock:
            if self._easyocr is None:
                import easyocr  # slow import - only load it once
                # We only read a fixed region, so the text detector model is not needed.
                # Loaded once and reused for every reading.
                self._easyocr = easyocr.Reader(['en'], gpu=False, detector=False, quantize=False,
                                               verbose=False, model_storage_directory=MODEL_DIR)
        return self._easyocr

    def read(self, jpeg: bytes, roi, contrast: float, brightness: int) -> Reading:
        """Blocking - run it in an executor thread."""
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError('Camera image could not be decoded')

        x1, y1, x2, y2 = roi
        height, width = image.shape[:2]
        if x2 > width or y2 > height or x1 >= x2 or y1 >= y2:
            raise ValueError(f'ROI {tuple(roi)} does not fit inside the {width}x{height} image')

        roi = image[y1:y2, x1:x2]
        adjusted = cv2.convertScaleAbs(roi, alpha=contrast, beta=brightness)

        if self._s.ocr_engine == 'segments':
            return self._read_segments(adjusted)
        return self._read_easyocr(adjusted)

    def _read_easyocr(self, adjusted) -> Reading:
        roi_jpeg = cv2.imencode('.jpg', adjusted)[1].tobytes()
        reader = self._load_easyocr()
        with self._lock:
            result = reader.recognize(adjusted, allowlist='0123456789')
        log.debug('Raw OCR result: %s', result)

        if not result or not result[0][1]:
            return Reading(None, 0.0, '', roi_jpeg)

        raw = result[0][1]
        confidence = round(float(result[0][2]) * 100, 2)
        return Reading(int(raw), confidence, raw, roi_jpeg)

    def _read_segments(self, adjusted) -> Reading:
        digits = self._s.digits
        if not digits:
            raise ValueError('Set "digits" to use the segments engine')
        gray = cv2.cvtColor(adjusted, cv2.COLOR_BGR2GRAY)
        raw, confidence, boxes = segments.decode(gray, digits)
        log.debug('Segments result: %r (%s%%)', raw, confidence)

        # Draw the checked segments: green = on, red = off
        vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        for sx, sy, ex, ey, on in boxes:
            cv2.rectangle(vis, (sx, sy), (ex - 1, ey - 1), (0, 200, 0) if on else (0, 0, 230), 1)
        roi_jpeg = cv2.imencode('.jpg', vis)[1].tobytes()

        value = int(raw) if raw and raw.isdigit() else None
        return Reading(value, confidence, raw, roi_jpeg)
