#!/usr/bin/env python3
"""Apply a .cube in FFmpeg with explicit colour handling, inspect tags, and verify the result.

    python ffmpeg_colour.py probe input.mov
    python ffmpeg_colour.py apply input.mov look.cube output.mov [--dry-run]
    python ffmpeg_colour.py frame input.mov --time 1.5 --output frame.png
    python ffmpeg_colour.py verify look.cube [--interp tetrahedral]

apply refuses to guess: if the input has no matrix or range tag it stops and asks for
--in-matrix / --in-range. The LUT must expect the same encoding the video carries.
ffmpeg and ffprobe come from PATH, or the FFMPEG and FFPROBE environment variables.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402

import cube_lut  # noqa: E402
from imageio_util import ffmpeg_path  # noqa: E402

FIELDS = ("pix_fmt", "color_range", "color_space", "color_primaries", "color_transfer")
MATRICES = ("bt709", "smpte170m", "bt470bg", "bt2020nc")
PROFILES = {
    "h264": (["-c:v", "libx264", "-preset", "medium", "-crf", "16"], "yuv420p"),
    "prores": (["-c:v", "prores_ks", "-profile:v", "3"], "yuv422p10le"),
    "ffv1": (["-c:v", "ffv1", "-level", "3"], "yuv444p10le"),
}


def probe(path):
    done = subprocess.run(
        [ffmpeg_path("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=" + ",".join(FIELDS) + ",width,height", "-of", "json", str(path)],
        capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"ffprobe failed on {path}: {done.stderr.strip()}")
    streams = json.loads(done.stdout).get("streams")
    if not streams:
        raise ValueError(f"{path}: no video stream")
    info = {key: streams[0].get(key, "unknown") for key in FIELDS}
    info.update(width=streams[0].get("width"), height=streams[0].get("height"))
    return info


def is_rgb(pix_fmt):
    return pix_fmt.startswith(("rgb", "bgr", "gbr", "argb", "abgr", "0rgb", "0bgr", "pal8"))


def escape_filter_path(path):
    """Escape a path for a filter option value: option level first, then filtergraph level."""
    text = Path(path).as_posix()
    for char in ("\\", "'", ":"):
        text = text.replace(char, "\\" + char)
    for char in ("\\", "'", "[", "]", ",", ";"):
        text = text.replace(char, "\\" + char)
    return text


def to_rgb(info, in_matrix=None, in_range=None):
    """Filters that turn the input into 16-bit planar RGB with a stated matrix and range."""
    if is_rgb(info["pix_fmt"]):
        return "format=gbrp16le"
    matrix = in_matrix or info["color_space"]
    rng = in_range or info["color_range"]
    if matrix == "unknown":
        raise ValueError("input has no colour matrix tag; pass --in-matrix (HD footage is normally bt709, "
                         "SD smpte170m). FFmpeg would silently assume BT.601")
    if rng == "unknown":
        raise ValueError("input has no range tag; pass --in-range tv (limited) or pc (full)")
    if matrix not in MATRICES:
        raise ValueError(f"unsupported input matrix {matrix!r}")
    return f"scale=in_color_matrix={matrix}:in_range={rng}:flags=accurate_rnd+full_chroma_int,format=gbrp16le"


def extract_frame(source, target, time=0.0, in_matrix=None, in_range=None):
    """Decode one frame to a 16-bit RGB PNG holding the video's own code values."""
    target = Path(target)
    if target.suffix.lower() != ".png":
        raise ValueError("--output must end in .png")
    chain = to_rgb(probe(source), in_matrix, in_range) + ",format=rgb48be"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    done = subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-ss", str(time), "-i", str(source), "-vf", chain,
                           "-frames:v", "1", "-update", "1", str(target)], capture_output=True, text=True)
    if done.returncode or not target.is_file():
        raise RuntimeError(f"no frame decoded at {time} s: {done.stderr.strip() or 'is the time past the end?'}")
    return target


def build_filter(info, cube_path, interp="tetrahedral", in_matrix=None, in_range=None,
                 out_matrix="bt709", out_pix_fmt="yuv420p", out_primaries="bt709", out_transfer="bt709"):
    """YUV or RGB in -> 16-bit planar RGB -> LUT -> tagged YUV out."""
    steps = [to_rgb(info, in_matrix, in_range)]
    steps.append(f"lut3d=file={escape_filter_path(cube_path)}:interp={interp}")
    steps.append(f"scale=out_color_matrix={out_matrix}:out_range=tv:flags=accurate_rnd+full_chroma_int")
    steps.append(f"format={out_pix_fmt}")
    steps.append(f"setparams=colorspace={out_matrix}:color_primaries={out_primaries}:"
                 f"color_trc={out_transfer}:range=tv")
    return ",".join(steps)


def build_command(source, cube_path, target, profile="h264", **options):
    info = probe(source)
    for tag in (info["color_transfer"], info["color_primaries"]):
        if tag in ("smpte2084", "arib-std-b67", "bt2020"):
            raise ValueError(f"input is tagged {tag} (HDR or wide gamut); an SDR Rec.709 LUT would be wrong")
    codec, pix_fmt = PROFILES[profile]
    chain = build_filter(info, cube_path, out_pix_fmt=pix_fmt, **options)
    return [ffmpeg_path(), "-v", "error", "-y", "-i", str(source), "-vf", chain,
            *codec, "-c:a", "copy", str(target)]


def test_pixels(width=256, height=256, seed=0):
    """Ramps plus random colours, 16-bit, so interpolation is exercised across the cube."""
    rng = np.random.default_rng(seed)
    image = rng.integers(0, 65536, (height, width, 3)).astype(np.uint16)
    ramp = np.linspace(0, 65535, width).astype(np.uint16)
    image[:8] = ramp[None, :, None]
    return image


def verify(cube_path, interp="tetrahedral"):
    """Run the same pixels through FFmpeg lut3d and cube_lut.apply_cube; return the differences."""
    cube = cube_lut.read_cube(cube_path)
    source = test_pixels()
    height, width = source.shape[:2]
    command = [
        ffmpeg_path(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{width}x{height}",
        "-i", "-", "-vf", f"format=gbrp16le,lut3d=file={escape_filter_path(cube_path)}:interp={interp},format=rgb48le",
        "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"]
    done = subprocess.run(command, input=source.astype("<u2").tobytes(), capture_output=True)
    if done.returncode:
        raise RuntimeError("ffmpeg failed: " + done.stderr.decode("utf-8", "replace").strip())
    theirs = np.frombuffer(done.stdout, dtype="<u2").reshape(height, width, 3).astype(np.float64)
    ours = np.clip(cube_lut.apply_cube(cube, source / 65535.0, interp), 0, 1) * 65535.0
    difference = np.abs(theirs - ours)
    return {"interp": interp, "size": cube.size, "pixels": width * height,
            "max_difference_16bit": round(float(difference.max()), 3),
            "mean_difference_16bit": round(float(difference.mean()), 3),
            "max_difference_8bit": round(float(difference.max() / 257), 4),
            "warnings": cube.warnings}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Colour-safe FFmpeg LUT application and checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    pro = sub.add_parser("probe", help="print the colour tags of the first video stream")
    pro.add_argument("input")
    app = sub.add_parser("apply", help="apply a .cube and write tagged Rec.709 video")
    app.add_argument("input")
    app.add_argument("cube")
    app.add_argument("output")
    app.add_argument("--profile", default="h264", choices=PROFILES)
    app.add_argument("--interp", default="tetrahedral", choices=("nearest", "trilinear", "tetrahedral"))
    app.add_argument("--in-matrix", choices=MATRICES)
    app.add_argument("--in-range", choices=("tv", "pc"))
    app.add_argument("--out-transfer", default="bt709", choices=("bt709", "iec61966-2-1"),
                     help="iec61966-2-1 if the LUT output is sRGB and the player honours it")
    app.add_argument("--dry-run", action="store_true", help="print the command as JSON and stop")
    fra = sub.add_parser("frame", help="decode one frame to a 16-bit PNG for scopes, patches and matching")
    fra.add_argument("input")
    fra.add_argument("--time", type=float, default=0.0, help="seconds")
    fra.add_argument("--output", required=True)
    fra.add_argument("--in-matrix", choices=MATRICES)
    fra.add_argument("--in-range", choices=("tv", "pc"))
    ver = sub.add_parser("verify", help="compare FFmpeg lut3d with the NumPy implementation")
    ver.add_argument("cube")
    ver.add_argument("--interp", default="tetrahedral", choices=("nearest", "trilinear", "tetrahedral"))
    ver.add_argument("--tolerance", type=float, default=2.0, help="allowed difference in 16-bit codes")
    args = parser.parse_args(argv)
    try:
        if args.command == "probe":
            print(json.dumps(probe(args.input)))
        elif args.command == "apply":
            warnings = cube_lut.read_cube(args.cube).warnings
            if warnings:
                raise ValueError("FFmpeg would not read this LUT as written: " + "; ".join(warnings))
            command = build_command(args.input, args.cube, args.output, args.profile, interp=args.interp,
                                    in_matrix=args.in_matrix, in_range=args.in_range,
                                    out_transfer=args.out_transfer)
            if args.dry_run:
                print(json.dumps(command))
                return 0
            done = subprocess.run(command, capture_output=True, text=True)
            if done.returncode:
                raise RuntimeError("ffmpeg failed: " + done.stderr.strip())
            tags = probe(args.output)
            print(json.dumps(tags))
            if missing := [key for key in FIELDS if tags[key] == "unknown"]:
                print(f"error: the output lost {', '.join(missing)}; choose another container "
                      "(FFV1 keeps its range tag in .mkv, not in .mov)", file=sys.stderr)
                return 1
        elif args.command == "frame":
            print(extract_frame(args.input, args.output, args.time, args.in_matrix, args.in_range).as_posix())
        else:
            report = verify(args.cube, args.interp)
            print(json.dumps(report))
            if report["max_difference_16bit"] > args.tolerance:
                return 1
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
