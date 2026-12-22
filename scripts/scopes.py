#!/usr/bin/env python3
"""Waveform, RGB parade, vectorscope and level statistics for stills.

    python scopes.py shot.png --output shot_scopes.png --json shot_levels.json
    python scopes.py shot.png --stats-only

The input is read as display-encoded R'G'B' (what a delivery monitor receives). Do not feed
scene-linear data to these scopes. 100 % is code value 1.0; Y'CbCr uses BT.709 weights.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import grade_math as gm  # noqa: E402
from imageio_util import read_image, write_image  # noqa: E402

CB_DIVISOR = 2 * (1 - gm.LUMA[2])  # 1.8556
CR_DIVISOR = 2 * (1 - gm.LUMA[0])  # 1.5748
BARS_75 = {"R": (0.75, 0, 0), "YL": (0.75, 0.75, 0), "G": (0, 0.75, 0),
           "CY": (0, 0.75, 0.75), "B": (0, 0, 0.75), "MG": (0.75, 0, 0.75)}


def ycbcr(rgb):
    """Y' in 0..1, Cb and Cr in -0.5..0.5, from BT.709 non-constant-luminance equations."""
    rgb = np.asarray(rgb, dtype=np.float64)
    y = rgb @ gm.LUMA
    return y, (rgb[..., 2] - y) / CB_DIVISOR, (rgb[..., 0] - y) / CR_DIVISOR


def levels(rgb):
    """Percentages are of all pixels. "Clipped" means at or beyond the last 8-bit code."""
    y, cb, cr = ycbcr(np.clip(rgb, 0, 1))
    high = 1 - 0.5 / 255
    low = 0.5 / 255
    flat = rgb.reshape(-1, 3)
    pct = np.percentile(y, [0.1, 1, 50, 99, 99.9])
    return {
        "luma_percentiles": {k: round(float(v) * 100, 2) for k, v in zip(("p0.1", "p1", "p50", "p99", "p99.9"), pct)},
        "clipped_high_percent": [round(float((flat[:, i] >= high).mean()) * 100, 3) for i in range(3)],
        "clipped_low_percent": [round(float((flat[:, i] <= low).mean()) * 100, 3) for i in range(3)],
        "mean_rgb_percent": [round(float(v) * 100, 2) for v in flat.mean(axis=0)],
        "max_chroma_percent": round(float(np.sqrt(cb * cb + cr * cr).max()) * 100, 2),
        "mean_cb_cr_percent": [round(float(cb.mean()) * 100, 3), round(float(cr.mean()) * 100, 3)],
    }


def _column_histogram(values, width, bins):
    """values: (rows, cols) in 0..1. Returns (bins, width) hit density with 1.0 at the bottom row."""
    rows, cols = values.shape
    x = np.broadcast_to((np.arange(cols) * width) // cols, (rows, cols)).ravel()
    y = np.rint((1 - np.clip(values, 0, 1)) * (bins - 1)).astype(int).ravel()
    hist = np.bincount(y * width + x, minlength=bins * width).reshape(bins, width).astype(np.float64)
    per_column = np.maximum(np.bincount(x, minlength=width), 1)
    return hist / per_column


def _trace(density, colour):
    glow = 1 - np.exp(-density * 60)
    return glow[..., None] * np.asarray(colour, dtype=np.float64)


def _cv2():
    try:
        import cv2
    except ImportError as error:
        raise RuntimeError("drawing scopes needs OpenCV: python -m pip install opencv-python-headless") from error
    return cv2


def _draw(canvas, colour, paint):
    """Blend an anti-aliased shape into a float canvas (OpenCV only draws on 8-bit images)."""
    mask = np.zeros(canvas.shape[:2], dtype=np.uint8)
    paint(mask)
    alpha = mask[..., None] / 255.0
    canvas[:] = canvas * (1 - alpha) + np.asarray(colour, dtype=np.float64) * alpha


def _line(cv2, canvas, start, end, colour):
    _draw(canvas, colour, lambda m: cv2.line(m, start, end, 255, 1, cv2.LINE_AA))


def _text(cv2, canvas, text, x, y, scale=0.38, colour=(0.62, 0.62, 0.62)):
    _draw(canvas, colour, lambda m: cv2.putText(m, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 1, cv2.LINE_AA))


def _graticule(cv2, panel, x0):
    height = panel.shape[0]
    for percent in (0, 25, 50, 75, 100):
        y = int(round((1 - percent / 100) * (height - 21))) + 10
        _line(cv2, panel, (x0, y), (panel.shape[1] - 1, y), (0.22, 0.22, 0.22))
        _text(cv2, panel, str(percent), 2, y + 4)


def _plot_panel(layers, width, height, title):
    cv2 = _cv2()
    left = 30
    panel = np.full((height, width + left, 3), 0.04)
    _graticule(cv2, panel, left)
    panel[10:height - 10, left:] += layers
    _text(cv2, panel, title, left + 4, 8 + 14)
    return np.clip(panel, 0, 1)


def waveform(rgb, width=420, height=276):
    y, _, _ = ycbcr(rgb)
    return _plot_panel(_trace(_column_histogram(y, width, height - 20), (0.75, 0.95, 0.8)), width, height,
                       "Waveform Y'")


def parade(rgb, width=420, height=276):
    third = width // 3
    layers = np.zeros((height - 20, width, 3))
    for i, colour in enumerate(((1.0, 0.3, 0.3), (0.3, 1.0, 0.4), (0.4, 0.55, 1.0))):
        layers[:, i * third:(i + 1) * third] = _trace(_column_histogram(rgb[..., i], third, height - 20), colour)
    return _plot_panel(layers, width, height, "RGB parade")


def vectorscope(rgb, size=276, skin_angle=123.0, gain=1.0):
    """Cb to the right, Cr up. skin_angle (degrees from +Cb) is a guide line, not a target."""
    cv2 = _cv2()
    panel = np.full((size, size, 3), 0.04)
    centre = size // 2
    radius = centre - 8

    def to_xy(cb, cr):
        return (centre + np.rint(cb * 2 * radius * gain).astype(int),
                centre - np.rint(cr * 2 * radius * gain).astype(int))

    _draw(panel, (0.22, 0.22, 0.22), lambda m: cv2.circle(m, (centre, centre), radius, 255, 1, cv2.LINE_AA))
    _line(cv2, panel, (centre - radius, centre), (centre + radius, centre), (0.16, 0.16, 0.16))
    _line(cv2, panel, (centre, centre - radius), (centre, centre + radius), (0.16, 0.16, 0.16))
    angle = math.radians(skin_angle)
    tip = (int(centre + radius * math.cos(angle)), int(centre - radius * math.sin(angle)))
    _line(cv2, panel, (centre, centre), tip, (0.75, 0.55, 0.4))
    _, cb, cr = ycbcr(rgb)
    x, y = to_xy(cb.ravel(), cr.ravel())
    keep = (x >= 0) & (x < size) & (y >= 0) & (y < size)
    hist = np.bincount(y[keep] * size + x[keep], minlength=size * size).reshape(size, size) / max(x.size, 1)
    glow = 1 - np.exp(-hist * 20000)
    panel += glow[..., None] * np.array((0.8, 0.95, 0.85))
    for name, bar in BARS_75.items():
        _, bcb, bcr = ycbcr(np.array(bar, dtype=np.float64))
        bx, by = to_xy(bcb, bcr)
        bx, by = int(bx), int(by)
        if 0 <= bx < size and 0 <= by < size:
            _draw(panel, (0.55, 0.55, 0.55), lambda m: cv2.rectangle(m, (bx - 5, by - 5), (bx + 5, by + 5), 255, 1))
            _text(cv2, panel, name, min(bx + 7, size - 22), by + 4, 0.34)
    _text(cv2, panel, f"Vectorscope x{gain:g}", 4, 14)
    return np.clip(panel, 0, 1)


def sheet(rgb, gain=1.0, skin_angle=123.0):
    """Waveform, parade and vectorscope side by side."""
    rgb = np.clip(np.asarray(rgb, dtype=np.float64), 0, 1)
    panels = [waveform(rgb), parade(rgb), vectorscope(rgb, skin_angle=skin_angle, gain=gain)]
    gap = np.zeros((panels[0].shape[0], 6, 3))
    return np.concatenate([panels[0], gap, panels[1], gap, panels[2]], axis=1)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render video scopes and level statistics for a still.")
    parser.add_argument("image", help="display-encoded PNG, TIFF or JPEG")
    parser.add_argument("--output", help="scope sheet image")
    parser.add_argument("--json", help="write level statistics here")
    parser.add_argument("--stats-only", action="store_true")
    parser.add_argument("--gain", type=float, default=1.0, help="vectorscope zoom (2 for subtle casts)")
    parser.add_argument("--skin-angle", type=float, default=123.0)
    args = parser.parse_args(argv)
    if not args.stats_only and not args.output:
        parser.error("give --output, or --stats-only")
    try:
        rgb = read_image(args.image)
        report = levels(rgb)
        if args.output:
            write_image(args.output, sheet(rgb, args.gain, args.skin_angle), 8)
        if args.json:
            Path(args.json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(report))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
