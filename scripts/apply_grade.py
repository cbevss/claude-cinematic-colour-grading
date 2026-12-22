#!/usr/bin/env python3
"""Apply a grade preset to stills or a numbered sequence, or solve a two-point shot match.

    python apply_grade.py apply --preset grade.json --input-encoding linear \\
        --output-encoding srgb --output graded frame_0001.exr frame_0002.exr
    python apply_grade.py patch image.png --box 40 60 32 32
    python apply_grade.py balance shot.png --neutral 40 60 32 32 --encoding gamma24 --level 0.18 --output bal.json
    python apply_grade.py match --source b.png --reference a.png \\
        --black 10 10 20 20 --white 100 10 20 20 --working srgb --output match.json
    python apply_grade.py drift --before a.png --after b.png --box 200 205 30 30 --max 3
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_math as gm  # noqa: E402
from imageio_util import read_image, write_image  # noqa: E402


def patch_stats(image, box):
    """Mean, and per-channel standard deviation, of the x y width height region."""
    x, y, w, h = box
    height, width = image.shape[:2]
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError(f"box {box} is outside the {width}x{height} image")
    region = image[y:y + h, x:x + w].reshape(-1, 3)
    return region.mean(axis=0), region.std(axis=0)


def delta_e(before, after, encoding="srgb"):
    """CIEDE2000 between two encoded RGB triples shown on a Rec.709 / D65 display."""
    try:
        import colour
    except ImportError as error:
        raise RuntimeError("drift needs colour-science: python -m pip install colour-science") from error
    space = colour.RGB_COLOURSPACES["ITU-R BT.709"]
    white = space.whitepoint

    def lab(rgb):
        xyz = gm.decode(rgb, encoding) @ space.matrix_RGB_to_XYZ.T
        return colour.XYZ_to_Lab(xyz, white)

    return float(colour.delta_E(lab(before), lab(after), method="CIE 2000"))


def _emit(preset, output):
    text = json.dumps(preset, indent=2) + "\n"
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Apply grade presets to images and match shots.")
    sub = parser.add_subparsers(dest="command", required=True)
    app = sub.add_parser("apply", help="grade one or more images")
    app.add_argument("images", nargs="+")
    app.add_argument("--preset", required=True, action="append", help="repeat to chain (shot match, then look)")
    app.add_argument("--input-encoding", required=True, choices=gm.ENCODINGS)
    app.add_argument("--output-encoding", choices=gm.ENCODINGS, help="default: same as input")
    app.add_argument("--output", required=True, help="output directory")
    app.add_argument("--format", default="png", choices=("png", "tif", "jpg", "exr", "npy"))
    app.add_argument("--bits", type=int, default=16, choices=(8, 16))
    pat = sub.add_parser("patch", help="print the mean and noise of a region")
    pat.add_argument("image")
    pat.add_argument("--box", nargs=4, type=int, required=True, metavar=("X", "Y", "W", "H"))
    bal = sub.add_parser("balance", help="solve white balance (and exposure) from one neutral patch")
    bal.add_argument("image")
    bal.add_argument("--neutral", nargs=4, type=int, required=True, metavar=("X", "Y", "W", "H"))
    bal.add_argument("--encoding", required=True, choices=gm.ENCODINGS, help="encoding the image is stored in")
    bal.add_argument("--level", type=float, help="linear level the patch should reach, 0.18 for an 18 %% grey card "
                                                 "(default: keep its luminance)")
    bal.add_argument("--output")
    mat = sub.add_parser("match", help="solve slope/offset from a dark and a light neutral patch")
    mat.add_argument("--source", required=True)
    mat.add_argument("--reference", required=True)
    mat.add_argument("--black", nargs=4, type=int, required=True, metavar=("X", "Y", "W", "H"))
    mat.add_argument("--white", nargs=4, type=int, required=True, metavar=("X", "Y", "W", "H"))
    mat.add_argument("--reference-black", nargs=4, type=int, metavar=("X", "Y", "W", "H"), help="default: --black")
    mat.add_argument("--reference-white", nargs=4, type=int, metavar=("X", "Y", "W", "H"), help="default: --white")
    mat.add_argument("--working", default="srgb", choices=gm.ENCODINGS, help="encoding both images are stored in")
    mat.add_argument("--output")
    dri = sub.add_parser("drift", help="CIEDE2000 shift of protected regions between two stills")
    dri.add_argument("--before", required=True)
    dri.add_argument("--after", required=True)
    dri.add_argument("--box", nargs=4, type=int, action="append", required=True, metavar=("X", "Y", "W", "H"))
    dri.add_argument("--after-box", nargs=4, type=int, action="append", metavar=("X", "Y", "W", "H"),
                     help="where each --box sits in the second still, if the framing differs")
    dri.add_argument("--encoding", default="srgb", choices=("srgb", "gamma24"))
    dri.add_argument("--max", type=float, help="exit 1 if any region moves more than this")
    args = parser.parse_args(argv)
    try:
        if args.command == "apply":
            presets = [gm.load_preset(p) for p in args.preset]
            source, target = args.input_encoding, args.output_encoding or args.input_encoding
            names = [Path(p).stem for p in args.images]
            if len(set(names)) != len(names):
                raise ValueError("input files share a name; grade them in separate runs")
            for path in args.images:
                value = gm.apply_presets(read_image(path), presets, source, target)
                out = write_image(Path(args.output) / f"{Path(path).stem}.{args.format}", value, args.bits)
                print(out.as_posix())
        elif args.command == "drift":
            before, after = read_image(args.before), read_image(args.after)
            after_boxes = args.after_box or args.box
            if len(after_boxes) != len(args.box):
                raise ValueError("give one --after-box per --box")
            regions = [{"box": box, "delta_e_2000": round(delta_e(
                patch_stats(before, box)[0], patch_stats(after, other)[0], args.encoding), 3)}
                for box, other in zip(args.box, after_boxes)]
            print(json.dumps({"regions": regions}))
            if args.max is not None and any(r["delta_e_2000"] > args.max for r in regions):
                return 1
        elif args.command == "patch":
            mean, std = patch_stats(read_image(args.image), args.box)
            print(json.dumps({"mean": mean.round(5).tolist(), "std": std.round(5).tolist()}))
        elif args.command == "balance":
            x, y, w, h = args.neutral
            image = read_image(args.image)
            patch_stats(image, args.neutral)  # bounds check
            patch = gm.decode(image[y:y + h, x:x + w], args.encoding).reshape(-1, 3).mean(axis=0)
            ops = [{"op": "white_balance", "gains": gm.neutral_gains(patch).round(6).tolist()}]
            if args.level is not None:
                if args.level <= 0:
                    raise ValueError("--level must be above 0")
                ops.append({"op": "exposure", "stops": round(math.log2(args.level / float(patch @ gm.LUMA)), 4)})
            _emit({"name": f"balance {Path(args.image).stem}", "working": args.encoding, "ops": ops}, args.output)
        else:
            source, reference = read_image(args.source), read_image(args.reference)
            result = gm.match_two_point(
                patch_stats(source, args.black)[0], patch_stats(source, args.white)[0],
                patch_stats(reference, args.reference_black or args.black)[0],
                patch_stats(reference, args.reference_white or args.white)[0])
            preset = {"name": f"match {Path(args.source).stem}", "working": args.working,
                      "ops": [{"op": "cdl", **{k: [round(v, 6) for v in result[k]] for k in result}}]}
            if args.working == "linear":  # the ASC clamp would cut every highlight at 1.0
                preset["ops"][0]["clamp"] = False
            _emit(preset, args.output)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
