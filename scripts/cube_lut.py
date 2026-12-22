#!/usr/bin/env python3
""".cube 3D LUTs: generate from a grade preset, validate, apply and compare.

    python cube_lut.py generate --preset grade.json --size 33 --output look.cube
    python cube_lut.py validate look.cube
    python cube_lut.py apply look.cube in.png out.png --interp tetrahedral
    python cube_lut.py compare a.cube b.cube
    python cube_lut.py normalise resolve_export.cube plain.cube

Data order is red fastest, blue slowest (Adobe Cube LUT Specification 1.0).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_math as gm  # noqa: E402
import numpy as np  # noqa: E402

LUT_ENCODINGS = ("srgb", "gamma24", "bt709", "acescct", "cct709")


class CubeError(ValueError):
    pass


@dataclass
class Cube:
    """table[b, g, r] -> output RGB, so that a flat reshape gives .cube line order."""

    table: np.ndarray
    domain_min: np.ndarray = field(default_factory=lambda: np.zeros(3))
    domain_max: np.ndarray = field(default_factory=lambda: np.ones(3))
    title: str = ""
    warnings: list = field(default_factory=list)

    @property
    def size(self):
        return self.table.shape[0]


def lattice(size, domain_min=(0, 0, 0), domain_max=(1, 1, 1)):
    """Input coordinates of every LUT node, shape (size, size, size, 3), indexed [b, g, r]."""
    lo, hi = np.asarray(domain_min, float), np.asarray(domain_max, float)
    steps = np.linspace(0.0, 1.0, size)
    b, g, r = np.meshgrid(steps, steps, steps, indexing="ij")
    return lo + np.stack([r, g, b], axis=-1) * (hi - lo)


def parse(text):
    """Strict reader. Raises CubeError with a line number; collects interoperability warnings."""
    size = None
    title = ""
    domain = {"DOMAIN_MIN": np.zeros(3), "DOMAIN_MAX": np.ones(3)}
    seen, rows, warnings = set(), [], []
    size_line = 0
    if "\r" in text:
        warnings.append("file uses carriage returns; the specification requires LF line endings")
    for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        line = raw.strip()
        if len(raw.encode("utf-8")) > 250:
            warnings.append(f"line {number}: longer than 250 bytes")
        if not line or line.startswith("#"):
            continue
        word = line.split()[0]
        if re.match(r"[A-Za-z_]", word) and word.lower() not in ("nan", "inf", "infinity"):
            if rows:
                raise CubeError(f"line {number}: keyword {word} after table data")
            if word in seen:
                raise CubeError(f"line {number}: {word} appears twice")
            seen.add(word)
            values = line.split()[1:]
            if word == "TITLE":
                match = re.fullmatch(r'TITLE\s+"([^"]*)"', line)
                if not match:
                    raise CubeError(f"line {number}: TITLE needs one quoted string")
                title = match.group(1)
            elif word == "LUT_3D_SIZE":
                if len(values) != 1 or not values[0].isdigit() or not 2 <= int(values[0]) <= 256:
                    raise CubeError(f"line {number}: LUT_3D_SIZE must be an integer from 2 to 256")
                size, size_line = int(values[0]), number
            elif word in domain:
                try:
                    domain[word] = np.array([float(v) for v in values]).reshape(3)
                except ValueError:
                    raise CubeError(f"line {number}: {word} needs three numbers") from None
                if not size_line:
                    warnings.append(f"line {number}: {word} before LUT_3D_SIZE is ignored by FFmpeg 9.1 lut3d")
            elif word == "LUT_3D_INPUT_RANGE":  # DaVinci Resolve's own way to state the domain
                try:
                    low, high = (float(v) for v in values)
                except ValueError:
                    raise CubeError(f"line {number}: {word} needs two numbers") from None
                domain["DOMAIN_MIN"], domain["DOMAIN_MAX"] = np.full(3, low), np.full(3, high)
                warnings.append(f"line {number}: {word} is a Resolve extension that FFmpeg 9.1 lut3d rejects or "
                                "ignores; rewrite the file with 'cube_lut.py normalise'")
            elif word == "LUT_1D_SIZE":
                raise CubeError(f"line {number}: this file holds a 1D LUT (alone, or as a shaper in front of a 3D "
                                "LUT); only plain 3D LUTs are handled here, so export it again without the shaper")
            else:
                raise CubeError(f"line {number}: unknown keyword {word}")
            continue
        parts = line.split()
        try:
            row = [float(v) for v in parts]
        except ValueError:
            raise CubeError(f"line {number}: not a number: {line!r}") from None
        if len(row) != 3:
            raise CubeError(f"line {number}: expected 3 values, got {len(row)}")
        if not np.all(np.isfinite(row)):
            raise CubeError(f"line {number}: NaN or infinity in the table")
        rows.append(row)
    if size is None:
        raise CubeError("missing LUT_3D_SIZE")
    if len(rows) != size ** 3:
        raise CubeError(f"LUT_3D_SIZE {size} needs {size ** 3} rows, found {len(rows)}")
    lo, hi = domain["DOMAIN_MIN"], domain["DOMAIN_MAX"]
    if np.any(lo >= hi):
        raise CubeError("DOMAIN_MIN must be lower than DOMAIN_MAX")
    if np.any(lo != 0):
        warnings.append("DOMAIN_MIN is not 0: FFmpeg 9.1 lut3d does not subtract it")
    if np.any(hi - lo < 1):
        warnings.append("domain narrower than 1: FFmpeg 9.1 lut3d limits its scale factor to 1")
    table = np.array(rows).reshape(size, size, size, 3)
    return Cube(table, lo, hi, title, warnings)


def read_cube(path):
    try:
        text = Path(path).read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CubeError(f"{path}: not a text file") from None
    return parse(text)


def write_cube(path, cube, decimals=8):
    if cube.table.shape != (cube.size,) * 3 + (3,) or not 2 <= cube.size <= 256:
        raise CubeError("table must be N x N x N x 3 with N from 2 to 256")
    if not np.all(np.isfinite(cube.table)):
        raise CubeError("table holds NaN or infinity")
    if '"' in cube.title:
        raise CubeError("title must not contain double quotes")
    lines = []
    if cube.title:
        lines.append(f'TITLE "{cube.title}"')
    lines.append(f"LUT_3D_SIZE {cube.size}")
    if np.any(cube.domain_min != 0) or np.any(cube.domain_max != 1):
        # After LUT_3D_SIZE on purpose: FFmpeg only looks for DOMAIN_ lines there.
        lines.append("DOMAIN_MIN " + " ".join(f"{v:g}" for v in cube.domain_min))
        lines.append("DOMAIN_MAX " + " ".join(f"{v:g}" for v in cube.domain_max))
    lines += [" ".join(f"{v:.{decimals}f}" for v in row) for row in cube.table.reshape(-1, 3)]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


def apply_cube(cube, rgb, interp="tetrahedral"):
    """Look rgb up in the cube. Inputs outside the domain clamp to it."""
    if interp not in ("nearest", "trilinear", "tetrahedral"):
        raise ValueError("interp must be nearest, trilinear or tetrahedral")
    rgb = np.asarray(rgb, dtype=np.float64)
    n = cube.size
    pos = (np.clip(rgb, cube.domain_min, cube.domain_max) - cube.domain_min) / (cube.domain_max - cube.domain_min)
    pos = np.nan_to_num(pos) * (n - 1)
    t = cube.table
    if interp == "nearest":
        i = np.rint(pos).astype(int)
        return t[i[..., 2], i[..., 1], i[..., 0]]
    lo = np.minimum(pos.astype(int), n - 2)
    f = pos - lo
    r, g, b = lo[..., 0], lo[..., 1], lo[..., 2]

    def node(dr, dg, db):
        return t[b + db, g + dg, r + dr]

    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    if interp == "trilinear":
        c00 = node(0, 0, 0) * (1 - fr) + node(1, 0, 0) * fr
        c10 = node(0, 1, 0) * (1 - fr) + node(1, 1, 0) * fr
        c01 = node(0, 0, 1) * (1 - fr) + node(1, 0, 1) * fr
        c11 = node(0, 1, 1) * (1 - fr) + node(1, 1, 1) * fr
        return (c00 * (1 - fg) + c10 * fg) * (1 - fb) + (c01 * (1 - fg) + c11 * fg) * fb
    # Tetrahedral: the cell splits into six tetrahedra that share the black-white diagonal.
    # Walk from (0,0,0) to (1,1,1) adding axes in order of decreasing fraction.
    order = np.argsort(-f, axis=-1, kind="stable")
    sorted_f = np.take_along_axis(f, order, axis=-1)
    step = np.zeros(f.shape, dtype=int)
    result = node(0, 0, 0) * (1 - sorted_f[..., 0:1])
    weights = (sorted_f[..., 0:1] - sorted_f[..., 1:2], sorted_f[..., 1:2] - sorted_f[..., 2:3], sorted_f[..., 2:3])
    for k, weight in enumerate(weights):
        np.put_along_axis(step, order[..., k:k + 1], 1, axis=-1)
        result = result + t[b + step[..., 2], g + step[..., 1], r + step[..., 0]] * weight
    return result


def from_function(fn, size=33, title=""):
    """Sample fn (array of RGB in, same shape out) on the lattice."""
    return Cube(np.asarray(fn(lattice(size)), dtype=np.float64), title=title)


def from_preset(preset, size=33, input_encoding="srgb", output_encoding=None, clip=True):
    """Bake one preset, or a list applied in order. The LUT takes input_encoding code values in 0..1."""
    presets = [preset] if isinstance(preset, dict) else list(preset)
    if input_encoding not in LUT_ENCODINGS:
        raise CubeError(f"a LUT input must be a 0..1 encoding {LUT_ENCODINGS}, not {input_encoding!r}: "
                        "scene-linear values need a shaper (see references/workflows.md)")
    output_encoding = output_encoding or input_encoding

    def fn(x):
        out = gm.apply_presets(x, presets, input_encoding, output_encoding)
        return np.clip(out, 0, 1) if clip and output_encoding != "linear" else out

    names = " + ".join(p["name"] for p in presets if p.get("name"))
    return from_function(fn, size, f"{names} ({input_encoding} to {output_encoding})".strip())


def diagnose(cube):
    """Numbers that expose a broken or destructive LUT."""
    t = cube.table
    grid = lattice(cube.size, cube.domain_min, cube.domain_max)
    steps = np.linspace(0, cube.size - 1, cube.size).astype(int)
    neutral = t[steps, steps, steps]
    neutral_luma = neutral @ gm.LUMA
    jumps = max(np.abs(np.diff(t, axis=axis)).max() for axis in (0, 1, 2))
    step = float((cube.domain_max - cube.domain_min).max() / (cube.size - 1))
    return {
        "size": cube.size,
        "title": cube.title,
        "output_min": round(float(t.min()), 6),
        "output_max": round(float(t.max()), 6),
        "max_change_from_identity": round(float(np.abs(t - grid).max()), 6),
        "neutral_black": [round(float(v), 6) for v in neutral[0]],
        "neutral_white": [round(float(v), 6) for v in neutral[-1]],
        "neutral_axis_monotonic": bool(np.all(np.diff(neutral_luma) >= -1e-6)),
        "max_neutral_chroma": round(float((neutral.max(axis=1) - neutral.min(axis=1)).max()), 6),
        "max_node_step_ratio": round(float(jumps / step), 3),
        "warnings": cube.warnings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate, validate, apply and compare .cube 3D LUTs.")
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="bake a grade preset to a .cube file")
    gen.add_argument("--preset", required=True, action="append", help="repeat to chain (balance, then look)")
    gen.add_argument("--size", type=int, default=33, help="nodes per axis (17, 33, 65)")
    gen.add_argument("--input", default="srgb", choices=LUT_ENCODINGS, help="encoding of the pixels fed to the LUT")
    gen.add_argument("--output-encoding", choices=LUT_ENCODINGS, help="encoding the LUT emits (default: --input)")
    gen.add_argument("--output", required=True)
    val = sub.add_parser("validate", help="parse strictly and report diagnostics as JSON")
    val.add_argument("cube")
    val.add_argument("--strict", action="store_true", help="exit 1 on warnings or a non-monotonic neutral axis")
    app = sub.add_parser("apply", help="apply a LUT to a still image")
    app.add_argument("cube")
    app.add_argument("input")
    app.add_argument("output")
    app.add_argument("--interp", default="tetrahedral", choices=("nearest", "trilinear", "tetrahedral"))
    app.add_argument("--bits", type=int, default=8, choices=(8, 16))
    cmp_ = sub.add_parser("compare", help="largest and mean difference between two LUTs")
    cmp_.add_argument("a")
    cmp_.add_argument("b")
    cmp_.add_argument("--samples", type=int, default=20000)
    cmp_.add_argument("--max", type=float, help="exit 1 if the largest difference exceeds this")
    nor = sub.add_parser("normalise", help="rewrite a 0..1 LUT with plain specification syntax and LF endings")
    nor.add_argument("input")
    nor.add_argument("output")
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            if not 2 <= args.size <= 129:
                raise CubeError("--size must be 2 to 129")
            cube = from_preset([gm.load_preset(p) for p in args.preset], args.size, args.input, args.output_encoding)
            write_cube(args.output, cube)
            print(json.dumps(diagnose(cube)))
        elif args.command == "validate":
            report = diagnose(read_cube(args.cube))
            print(json.dumps(report, indent=2))
            if args.strict and (report["warnings"] or not report["neutral_axis_monotonic"]):
                return 1
        elif args.command == "apply":
            from imageio_util import read_image, write_image
            cube = read_cube(args.cube)
            write_image(args.output, apply_cube(cube, read_image(args.input), args.interp), args.bits)
        elif args.command == "normalise":
            cube = read_cube(args.input)
            if np.any(cube.domain_min != 0) or np.any(cube.domain_max != 1):
                raise CubeError(f"input domain is {cube.domain_min.tolist()} to {cube.domain_max.tolist()}, not 0..1: "
                                "rescale the pixels to 0..1 first, or bake the LUT again over 0..1")
            write_cube(args.output, cube)
            print(json.dumps(diagnose(read_cube(args.output))))
        else:
            a, b = read_cube(args.a), read_cube(args.b)
            x = np.random.default_rng(0).random((args.samples, 3))
            difference = np.abs(apply_cube(a, x) - apply_cube(b, x))
            report = {"max": float(difference.max()), "mean": float(difference.mean()),
                      "max_code_values_8bit": float(difference.max() * 255)}
            print(json.dumps(report))
            if args.max is not None and report["max"] > args.max:
                return 1
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
