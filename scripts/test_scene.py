#!/usr/bin/env python3
"""Generate a deterministic scene-linear test image: a fictional product still life.

    python test_scene.py --output scene.exr
    python test_scene.py --output shot_b.png --encoding srgb --exposure -0.6 --cast 0.88 1.0 1.18

Contents (linear Rec.709, 18 % grey = 0.18): a seamless backdrop, a pack with a saturated
brand-style colour, a matte sphere in a skin-like tone, a glossy sphere with highlights well
above 1.0, a 9-step grey ramp one stop apart and six colour patches. Boxes for measuring are
printed as JSON. All shapes are computed analytically; no external assets.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import grade_math as gm  # noqa: E402
from imageio_util import write_image  # noqa: E402

PACK = (0.02, 0.19, 0.22)
SKIN = (0.42, 0.22, 0.15)
PATCHES = ((0.45, 0.03, 0.02), (0.55, 0.30, 0.01), (0.10, 0.28, 0.05),
           (0.01, 0.25, 0.40), (0.02, 0.04, 0.33), (0.30, 0.03, 0.22))
LIGHT = np.array([-0.55, 0.65, 0.52]) / np.linalg.norm([-0.55, 0.65, 0.52])
KEY = np.array([2.4, 2.25, 2.05])
FILL = np.array([0.30, 0.36, 0.46])


def _sphere(image, cx, cy, radius, albedo, gloss):
    h, w = image.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    nx, ny = (xx - cx) / radius, (cy - yy) / radius
    d = np.sqrt(nx * nx + ny * ny)
    coverage = np.clip((1 - d) * radius + 0.5, 0, 1)[..., None]
    nz = np.sqrt(np.clip(1 - d * d, 0, 1))
    normal = np.stack([nx, ny, nz], axis=-1)
    normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
    ndl = np.clip(normal @ LIGHT, 0, 1)[..., None]
    shade = np.asarray(albedo) * (ndl * KEY + FILL * (0.55 + 0.45 * normal[..., 1:2]))
    half = LIGHT + np.array([0, 0, 1.0])
    half /= np.linalg.norm(half)
    spec = np.clip(normal @ half, 0, 1)[..., None] ** (220 if gloss else 12)
    shade = shade + spec * KEY * (3.2 if gloss else 0.03)
    image[:] = image * (1 - coverage) + shade * coverage


def _shadow(image, cx, cy, rx, ry, strength):
    h, w = image.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    image *= (1 - strength * np.exp(-d * 1.6))[..., None]


def render(width=640, height=360):
    """Return (linear RGB image, measurement boxes as x, y, w, h)."""
    s = width / 640.0
    px = lambda v: int(round(v * s))  # noqa: E731
    yy = np.linspace(0, 1, height)[:, None, None]
    xx = np.linspace(0, 1, width)[None, :, None]
    backdrop = np.array([0.20, 0.19, 0.175])
    falloff = 1.25 - 0.55 * yy - 0.30 * ((xx - 0.3) ** 2)
    image = backdrop * np.broadcast_to(falloff, (height, width, 1))
    image = image.copy()
    boxes = {}

    _shadow(image, px(235), px(262), px(95), px(16), 0.75)
    left, right, top, bottom = px(165), px(285), px(70), px(262)
    v = np.linspace(-1, 1, right - left)[None, :, None]
    normal_light = np.clip(-0.55 * v + 0.55 * np.sqrt(1 - 0.7 * v * v), 0, 1)
    pack = np.asarray(PACK) * (normal_light * KEY + FILL)
    pack = pack + np.exp(-((v + 0.55) / 0.06) ** 2) * 1.6
    image[top:bottom, left:right] = np.broadcast_to(pack, (bottom - top, right - left, 3))
    image[px(140):px(185), left:right] = np.broadcast_to(
        np.array([0.75, 0.72, 0.66]) * (normal_light * KEY + FILL) * 0.55, (px(185) - px(140), right - left, 3))
    boxes["pack"] = [px(200), px(205), px(30), px(30)]

    _shadow(image, px(385), px(266), px(70), px(13), 0.7)
    _sphere(image, px(375), px(206), 58 * s, SKIN, gloss=False)
    boxes["skin"] = [px(350), px(185), px(18), px(18)]
    _shadow(image, px(525), px(264), px(62), px(12), 0.7)
    _sphere(image, px(515), px(214), 50 * s, (0.035, 0.035, 0.04), gloss=True)

    ramp_y, ramp_h, ramp_w = px(292), px(30), px(48)
    for i in range(9):
        x = px(104) + i * ramp_w
        image[ramp_y:ramp_y + ramp_h, x:x + ramp_w] = 0.18 * 2.0 ** (i - 6)
    inset = lambda i: [px(104) + i * ramp_w + px(12), ramp_y + px(6), px(24), px(18)]  # noqa: E731
    boxes.update(black=inset(1), grey=inset(6), white=inset(8))
    for i, colour in enumerate(PATCHES):
        x = px(176) + i * px(48)
        image[px(326):px(352), x:x + px(44)] = colour
    return image, boxes


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write a deterministic scene-linear test image.")
    parser.add_argument("--output", required=True, help=".exr or .npy for linear data, .png/.tif for encoded")
    parser.add_argument("--encoding", default="linear", choices=gm.ENCODINGS)
    parser.add_argument("--exposure", type=float, default=0.0, help="stops, applied in linear light")
    parser.add_argument("--cast", nargs=3, type=float, default=[1, 1, 1], help="linear per-channel gains")
    parser.add_argument("--width", type=int, default=640)
    args = parser.parse_args(argv)
    if args.width < 160:
        parser.error("--width must be at least 160")
    if Path(args.output).suffix.lower() in (".png", ".tif", ".jpg") and args.encoding == "linear":
        parser.error("integer formats cannot hold this linear image; pass --encoding srgb")
    try:
        image, boxes = render(args.width, args.width * 9 // 16)
        image = gm.exposure(image, args.exposure) * np.asarray(args.cast)
        write_image(args.output, gm.encode(image, args.encoding), 16)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(boxes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
