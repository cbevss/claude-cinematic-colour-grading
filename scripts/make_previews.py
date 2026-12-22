#!/usr/bin/env python3
"""Rebuild the images in assets/previews from this repository's own code.

    python make_previews.py --output ../assets/previews
    python make_previews.py --output ../assets/previews --views-dir views --views-look-dir views_look

The two --views directories come from `blender_colour.py views` run on the linear test scene;
without them the Blender comparison sheet is left untouched.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import grade_math as gm  # noqa: E402
import scopes  # noqa: E402
import test_scene  # noqa: E402
from imageio_util import read_image, write_image  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def resize(image, width):
    import cv2
    height = round(image.shape[0] * width / image.shape[1])
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)


def label(image, text):
    import cv2
    canvas = np.rint(np.clip(image, 0, 1) * 255).astype(np.uint8)
    (width, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
    cv2.rectangle(canvas, (0, 0), (width + 14, 22), (0, 0, 0), -1)
    cv2.putText(canvas, text, (7, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1, cv2.LINE_AA)
    return canvas / 255.0


def titled(image, text):
    """Add a header band above the image so that nothing in it is covered."""
    band = np.zeros((24, image.shape[1], 3))
    return np.concatenate([label(band, text), image], axis=0)


def row(images, gap=4):
    spacer = np.zeros((images[0].shape[0], gap, 3))
    parts = []
    for image in images:
        parts += [image, spacer]
    return np.concatenate(parts[:-1], axis=1)


def column(images, gap=4):
    spacer = np.zeros((gap, images[0].shape[1], 3))
    parts = []
    for image in images:
        parts += [image, spacer]
    return np.concatenate(parts[:-1], axis=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render the README preview images.")
    parser.add_argument("--output", required=True)
    parser.add_argument("--views-dir", help="PNG output of blender_colour.py views")
    parser.add_argument("--views-look-dir", help="same, rendered with AgX and a contrast look")
    args = parser.parse_args(argv)
    out = Path(args.output)

    linear, boxes = test_scene.render(640, 360)
    before = gm.encode(linear, "srgb").clip(0, 1)
    preset = gm.load_preset(ROOT / "templates" / "looks" / "warm_key_cool_shadow.json")
    after = gm.apply_preset(before, preset).clip(0, 1)
    write_image(out / "grade_before_after.png", row([
        label(resize(before, 478), "before"), label(resize(after, 478), "after: warm_key_cool_shadow")]))
    write_image(out / "scopes_before_after.png", column([
        titled(resize(scopes.sheet(image, gain=2.0), 960), name)
        for name, image in (("before", before), ("after", after))], gap=8))

    shot_b = gm.encode(gm.exposure(linear, -0.55) * np.array([0.9, 1.0, 1.16]), "srgb").clip(0, 1)
    mean = lambda image, box: image[box[1]:box[1] + box[3], box[0]:box[0] + box[2]].reshape(-1, 3).mean(0)  # noqa: E731
    solved = gm.match_two_point(mean(shot_b, boxes["black"]), mean(shot_b, boxes["white"]),
                                mean(before, boxes["black"]), mean(before, boxes["white"]))
    matched = gm.cdl(shot_b, **solved)
    write_image(out / "shot_match.png", row([
        label(resize(before, 317), "hero"), label(resize(shot_b, 317), "shot B as supplied"),
        label(resize(matched, 317), "shot B matched")]))

    if args.views_dir:
        views = Path(args.views_dir)
        tiles = [("Standard", views / "standard.png"), ("AgX (base)", views / "agx.png"),
                 ("ACES 2.0", views / "aces_2_0.png"), ("Khronos PBR Neutral", views / "khronos_pbr_neutral.png")]
        if args.views_look_dir:
            tiles.insert(2, ("AgX - Medium High Contrast", Path(args.views_look_dir) / "agx.png"))
        cells = [label(resize(read_image(path), 317), name) for name, path in tiles]
        while len(cells) % 3:
            cells.append(np.zeros_like(cells[0]))
        write_image(out / "blender_views.png", column([row(cells[i:i + 3]) for i in range(0, len(cells), 3)]))
    print(out.as_posix())


if __name__ == "__main__":
    main()
