#!/usr/bin/env python3
"""Advanced: scene-linear frames to a tagged Rec.709 film through ACEScct and ACES 2.0.

    linear EXR frames -> 16-bit ACEScct PNG -> one show LUT (look + ACES 2.0, from OpenColorIO)
    -> FFmpeg lut3d -> H.264 with four colour tags, then checked against the float render

    python run.py                 writes to ./out; needs FFmpeg and `pip install opencolorio`
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

import cube_lut  # noqa: E402
import ffmpeg_colour  # noqa: E402
import grade_math as gm  # noqa: E402
import test_scene  # noqa: E402
from imageio_util import ffmpeg_path, read_image, write_image  # noqa: E402

CONFIG = "cg-config-v5.0.0_aces-v2.1_ocio-v2.6"
DISPLAY = "Rec.1886 Rec.709 - Display"
VIEW = "ACES 2.0 - SDR 100 nits (Rec.709)"


def output_transform():
    """ACEScct code values to Rec.1886 code values, ACES 2.0, on float arrays (..., 3)."""
    try:
        import PyOpenColorIO as ocio
    except ImportError:
        sys.exit("this example needs OpenColorIO 2.5 or later: python -m pip install opencolorio")
    config = ocio.Config.CreateFromBuiltinConfig(CONFIG)
    cpu = config.getProcessor("ACEScct", DISPLAY, VIEW, ocio.TRANSFORM_DIR_FORWARD).getDefaultCPUProcessor()

    def apply(x):
        pixels = np.ascontiguousarray(x, dtype=np.float32).copy()
        shape = pixels.shape
        flat = pixels.reshape(-1, 3)
        cpu.applyRGB(flat)
        return np.clip(flat.reshape(shape).astype(np.float64), 0, 1)

    return apply


def main(argv=None):
    parser = argparse.ArgumentParser(description="ACEScct grade, ACES 2.0 show LUT, tagged delivery.")
    parser.add_argument("--output", default=Path(__file__).parent / "out", type=Path)
    parser.add_argument("--frames", type=int, default=24)
    parser.add_argument("--size", type=int, default=65)
    args = parser.parse_args(argv)
    if not 1 <= args.frames <= 120:
        parser.error("--frames must be 1 to 120")
    out = args.output
    (out / "linear").mkdir(parents=True, exist_ok=True)
    preset = gm.load_preset(ROOT / "templates" / "looks" / "product_film_cct.json")
    to_display = output_transform()

    base, boxes = test_scene.render(640, 360)
    for index in range(args.frames):
        # A slow exposure rise, as a light would be dimmed up on set.
        stops = -0.6 + 0.6 * index / max(args.frames - 1, 1)
        linear = out / "linear" / f"frame_{index:04d}.exr"
        write_image(linear, gm.exposure(base, stops))
        cct = gm.convert(read_image(linear), "linear", "acescct")
        write_image(out / "cct" / f"frame_{index:04d}.png", cct, bits=16)

    def show(x):
        return to_display(gm.apply_preset(x, preset, "acescct", "acescct"))

    cube = cube_lut.from_function(show, args.size, "product film ACEScct to Rec1886 ACES2")
    lut = out / "show.cube"
    cube_lut.write_cube(lut, cube, decimals=6)

    movie = out / "film.mp4"
    chain = (f"format=gbrp16le,lut3d=file={ffmpeg_colour.escape_filter_path(lut)}:interp=tetrahedral,"
             "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,"
             "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv")
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-framerate", "24",
                    "-i", str(out / "cct" / "frame_%04d.png"), "-vf", chain,
                    "-c:v", "libx264", "-crf", "14", str(movie)], check=True)

    last = args.frames - 1
    source = read_image(out / "cct" / f"frame_{last:04d}.png")
    reference = show(source)
    through_lut = cube_lut.apply_cube(cube, source)
    write_image(out / "reference_last.png", reference, bits=16)
    decoded = out / "decoded_last.png"
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", str(movie), "-vf",
                    f"select=eq(n\\,{last}),scale=in_color_matrix=bt709:in_range=tv:"
                    "flags=accurate_rnd+full_chroma_int,format=rgb24", "-frames:v", "1", str(decoded)], check=True)

    def codes(a, b):
        difference = np.abs(a - b) * 255
        return {"mean": round(float(difference.mean()), 3), "p99": round(float(np.percentile(difference, 99)), 3),
                "max": round(float(difference.max()), 3)}

    def patch(image, name):
        x, y, w, h = boxes[name]
        return image[y:y + h, x:x + w].reshape(-1, 3).mean(axis=0)

    report = {
        "config": CONFIG, "view": VIEW, "lut_size": args.size, "frames": args.frames,
        "lut_error_8bit_codes_vs_float": codes(through_lut, reference),
        "decoded_patch_error_8bit_codes": {
            name: round(float(np.abs(patch(read_image(decoded), name) - patch(reference, name)).max() * 255), 3)
            for name in ("black", "grey", "white", "skin", "pack")},
        "delivery_tags": ffmpeg_colour.probe(movie),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
