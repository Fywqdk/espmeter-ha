"""Reads a seven-segment display by checking each segment of each digit.

EasyOCR is trained on printed text, where a "1" sits in the middle of its
place. On a seven-segment display the "1" only uses the two right segments,
so EasyOCR often reads it with low confidence, as a 7 or not at all. This
decoder instead finds the digits on a fixed, even grid and checks which of
the seven segments are dark:

     aaa
    f   b
     ggg
    e   c
     ddd
"""
import cv2
import numpy as np

# Where each segment is checked, relative to the digit box: (x0, x1, y0, y1)
SEGMENTS = {
    'a': (0.25, 0.75, 0.00, 0.14),
    'b': (0.78, 1.00, 0.14, 0.44),
    'c': (0.78, 1.00, 0.56, 0.86),
    'd': (0.25, 0.75, 0.86, 1.00),
    'e': (0.00, 0.22, 0.56, 0.86),
    'f': (0.00, 0.22, 0.14, 0.44),
    'g': (0.25, 0.75, 0.42, 0.58),
}
# Segments that are on -> digit. 6, 7 and 9 are drawn in two ways on different displays.
DIGITS = {
    'abcdef': '0', 'bc': '1', 'abdeg': '2', 'abcdg': '3', 'bcfg': '4', 'acdfg': '5',
    'acdefg': '6', 'cdefg': '6', 'abc': '7', 'abcf': '7', 'abcdefg': '8', 'abcdfg': '9', 'abcfg': '9',
}
ON = 0.25       # share of dark pixels in a segment box above which the segment is on
MARGIN = 0.15   # full confidence when a segment is this far from ON (on > 0.40, off < 0.10)
INK = 0.05      # share of dark pixels for a row or column to count as part of a digit


def decode(gray: np.ndarray, digits: int) -> tuple[str, float, list]:
    """Returns (text, confidence 0-100, segment boxes).

    The text has '?' for a digit that is not a valid pattern, and is empty if
    no row of `digits` evenly spaced digits was found. The boxes are
    (x0, y0, x1, y1, on) for drawing.
    """
    bw = _binarize(gray)
    band = _longest(_runs(bw.mean(axis=1) > INK))
    if not band:
        return '', 0.0, []
    y0, y1 = band
    h = y1 - y0
    cols = _runs(bw[y0:y1].mean(axis=0) > INK, max(2, int(0.04 * h)))
    grid = _find_grid(cols, digits, h)
    if not grid:
        return '', 0.0, []
    left, w, pitch = grid

    text, conf, boxes = '', 1.0, []
    for i in range(digits):
        x0 = left + i * pitch
        # A slightly rotated camera moves the digits up or down. Use this digit's
        # own extent, but only if it has the full height - a faded top or bottom
        # segment must not shrink the boxes (a 3 would become a 7).
        own = _longest(_runs(bw[:, int(x0):int(x0 + w)].mean(axis=1) > INK))
        cy0, cy1 = own if own and abs((own[1] - own[0]) - h) < 0.12 * h else (y0, y1)
        ch = cy1 - cy0
        on = ''
        for name, (a, b, c, d) in SEGMENTS.items():
            sx, ex = int(x0 + a * w), int(x0 + b * w)
            sy, ey = int(cy0 + c * ch), int(cy0 + d * ch)
            share = float(bw[sy:ey, sx:ex].mean()) if ex > sx and ey > sy else 0.0
            if share > ON:
                on += name
            conf = min(conf, min(1.0, abs(share - ON) / MARGIN))
            boxes.append((sx, sy, ex, ey, share > ON))
        digit = DIGITS.get(on)
        if digit is None:
            digit, conf = '?', 0.0
        text += digit
    return text, round(conf * 100, 2), boxes


def _binarize(gray: np.ndarray) -> np.ndarray:
    """Dark segments -> True. Stretches the contrast first, so the contrast and
    brightness settings and uneven light matter little."""
    lo, hi = np.percentile(gray, (2, 98))
    norm = np.clip((gray.astype(np.float32) - lo) * 255 / max(1.0, hi - lo), 0, 255).astype(np.uint8)
    blur = cv2.GaussianBlur(norm, (5, 5), 0)
    block = max(15, (gray.shape[0] // 3) | 1)
    return cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, block, 15) > 0


def _find_grid(cols, n, h):
    """Left edge, digit width and pitch of n evenly spaced digits explaining all column runs.

    The first digit must be a wide digit (normally a leading zero) - it gives the
    digit width. Runs that do not fit the grid, like the display frame, are left out
    by trying the right edge of each run from the right.
    """
    for i, first in enumerate(cols):
        w = first[1] - first[0]
        if w < 0.3 * h:
            continue
        if n == 1:
            return first[0], w, 0.0
        for last in reversed(cols[i + 1:]):
            pitch = (last[1] - first[0] - w) / (n - 1)
            if not 0.9 * w <= pitch <= 2.5 * w:
                continue
            tol = 0.15 * w
            inside = [c for c in cols if first[0] <= c[0] and c[1] <= last[1]]
            if all(any(first[0] + k * pitch - tol <= c[0] and c[1] <= first[0] + k * pitch + w + tol
                       for k in range(n)) for c in inside):
                # A wide run further right is another digit - "digits" is set too low
                if any(c[0] >= last[1] and c[1] - c[0] >= 0.5 * w for c in cols):
                    return None
                return first[0], w, pitch
    return None


def _runs(mask, min_len=1):
    """(start, end) of each run of True values."""
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    return out


def _longest(runs):
    return max(runs, key=lambda r: r[1] - r[0]) if runs else None
