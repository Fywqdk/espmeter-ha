"""Crops the meter digits from an image and reads them with EasyOCR."""
import logging
import os
import threading
from dataclasses import dataclass

import cv2
import numpy as np

log = logging.getLogger(__name__)

MODEL_DIR = os.environ.get('EASYOCR_MODEL_DIR', '/opt/easyocr')


@dataclass
class Reading:
    value: int | None       # None if no digits were found
    confidence: float       # 0-100
    raw: str                # digits as read, including leading zeros
    roi_jpeg: bytes         # the processed crop that was read


class MeterReader:
    def __init__(self):
        import easyocr  # slow import - only load it once

        # Readings and previews from the web UI may run at the same time
        self._lock = threading.Lock()
        # We only read a fixed region, so the text detector model is not needed.
        # Loaded once and reused for every reading.
        self._reader = easyocr.Reader(['en'], gpu=False, detector=False, quantize=False,
                                      verbose=False, model_storage_directory=MODEL_DIR)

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
        roi_jpeg = cv2.imencode('.jpg', adjusted)[1].tobytes()

        with self._lock:
            result = self._reader.recognize(adjusted, allowlist='0123456789')
        log.debug('Raw OCR result: %s', result)

        if not result or not result[0][1]:
            return Reading(None, 0.0, '', roi_jpeg)

        raw = result[0][1]
        confidence = round(float(result[0][2]) * 100, 2)
        return Reading(int(raw), confidence, raw, roi_jpeg)
