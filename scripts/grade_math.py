#!/usr/bin/env python3
"""Colour-grading maths on NumPy arrays: transfer functions, ASC CDL, lift-gamma-gain, shot matching.

Images are float arrays of shape (..., 3) in R, G, B order. Every function returns a new array.

Run directly to apply a grade to single values:
    python grade_math.py --preset grade.json --rgb 0.18 0.18 0.18
    python grade_math.py --lgg-to-cdl --lift 0.02 --gamma 1.1 --gain 0.95
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    sys.exit("grade_math needs NumPy: python -m pip install numpy")

# Rec.709 luma weights, the ones ASC CDL saturation is defined with.
LUMA = np.array([0.2126, 0.7152, 0.0722])

# Linear Rec.709 (D65) <-> linear ACES AP1 (D60), Bradford adaptation.
REC709_TO_AP1 = np.array([
    [0.6130974024, 0.3395231462, 0.0473794514],
    [0.0701937225, 0.9163538791, 0.0134523985],
    [0.0206155929, 0.1095697729, 0.8698146342],
])
AP1_TO_REC709 = np.linalg.inv(REC709_TO_AP1)

# "cct709" is not a standard space: it is the ACEScct curve on Rec.709 primaries, used as a
# shaper when baking a transform that works channel by channel on linear Rec.709.
ENCODINGS = ("linear", "srgb", "gamma24", "bt709", "acescct", "cct709")


def _rgb(x):
    a = np.asarray(x, dtype=np.float64)
    if a.shape[-1:] != (3,):
        raise ValueError(f"expected an array whose last axis is 3 (R, G, B), got shape {a.shape}")
    return a


def _triple(value, name):
    a = np.broadcast_to(np.asarray(value, dtype=np.float64), (3,))
    if not np.all(np.isfinite(a)):
        raise ValueError(f"{name} must be finite")
    return a


def luma(rgb):
    """Rec.709 weighted sum. Luminance if rgb is linear Rec.709, luma (Y') if it is encoded."""
    return _rgb(rgb) @ LUMA


# --- transfer functions ------------------------------------------------------------------

def srgb_encode(x):
    x = np.asarray(x, dtype=np.float64)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 0.0031308), 1 / 2.4) - 0.055)


def srgb_decode(v):
    v = np.asarray(v, dtype=np.float64)
    return np.where(v <= 0.04045, v / 12.92, np.power((np.maximum(v, 0.04045) + 0.055) / 1.055, 2.4))


def gamma24_encode(x):
    """Inverse of the BT.1886 display EOTF with zero black level (pure 2.4 power)."""
    return np.power(np.maximum(x, 0.0), 1 / 2.4)


def gamma24_decode(v):
    return np.power(np.maximum(v, 0.0), 2.4)


def bt709_oetf(x):
    """BT.709 camera OETF. Not the inverse of what a BT.1886 display does."""
    x = np.asarray(x, dtype=np.float64)
    return np.where(x < 0.018, 4.5 * x, 1.099 * np.power(np.maximum(x, 0.018), 0.45) - 0.099)


def bt709_oetf_inverse(v):
    v = np.asarray(v, dtype=np.float64)
    return np.where(v < 0.081, v / 4.5, np.power((np.maximum(v, 0.081) + 0.099) / 1.099, 1 / 0.45))


_CCT_X = 0.0078125
_CCT_Y = 0.155251141552511
_CCT_A = 10.5402377416545
_CCT_B = 0.0729055341958355


def acescct_encode(lin_ap1):
    """S-2016-001 curve. Input is linear AP1; negative values stay on the linear toe."""
    x = np.asarray(lin_ap1, dtype=np.float64)
    log = (np.log2(np.maximum(x, _CCT_X)) + 9.72) / 17.52
    return np.where(x <= _CCT_X, _CCT_A * x + _CCT_B, log)


def acescct_decode(cct):
    v = np.asarray(cct, dtype=np.float64)
    return np.where(v <= _CCT_Y, (v - _CCT_B) / _CCT_A, np.exp2(np.minimum(v, 1.468) * 17.52 - 9.72))


def decode(rgb, encoding):
    """Encoded values to linear Rec.709 primaries."""
    rgb = _rgb(rgb)
    if encoding == "linear":
        return rgb.copy()
    if encoding == "srgb":
        return srgb_decode(rgb)
    if encoding == "gamma24":
        return gamma24_decode(rgb)
    if encoding == "bt709":
        return bt709_oetf_inverse(rgb)
    if encoding == "acescct":
        return acescct_decode(rgb) @ AP1_TO_REC709.T
    if encoding == "cct709":
        return acescct_decode(rgb)
    raise ValueError(f"unknown encoding {encoding!r}; use one of {ENCODINGS}")


def encode(lin, encoding):
    """Linear Rec.709 primaries to encoded values."""
    lin = _rgb(lin)
    if encoding == "linear":
        return lin.copy()
    if encoding == "srgb":
        return srgb_encode(lin)
    if encoding == "gamma24":
        return gamma24_encode(lin)
    if encoding == "bt709":
        return bt709_oetf(lin)
    if encoding == "acescct":
        return acescct_encode(lin @ REC709_TO_AP1.T)
    if encoding == "cct709":
        return acescct_encode(lin)
    raise ValueError(f"unknown encoding {encoding!r}; use one of {ENCODINGS}")


def convert(rgb, source, target):
    if source == target:
        return _rgb(rgb).copy()
    return encode(decode(rgb, source), target)


# --- primary corrections ------------------------------------------------------------------

def cdl(rgb, slope=1.0, offset=0.0, power=1.0, saturation=1.0, clamp=True):
    """ASC CDL: slope, offset, power per channel, then saturation.

    clamp=True is the ASC v1.2 behaviour (clamp before power and after saturation).
    clamp=False passes negative values through the power step unchanged and never clamps.
    """
    slope, offset, power = _triple(slope, "slope"), _triple(offset, "offset"), _triple(power, "power")
    if np.any(slope < 0):
        raise ValueError("slope must be >= 0")
    if np.any(power <= 0):
        raise ValueError("power must be > 0")
    if saturation < 0:
        raise ValueError("saturation must be >= 0")
    v = _rgb(rgb) * slope + offset
    if clamp:
        v = np.power(np.clip(v, 0.0, 1.0), power)
    else:
        v = np.where(v < 0, v, np.power(np.abs(v), power))
    y = (v @ LUMA)[..., None]
    out = y + saturation * (v - y)
    return np.clip(out, 0.0, 1.0) if clamp else out


def cdl_inverse(rgb, slope=1.0, offset=0.0, power=1.0, saturation=1.0, clamp=True):
    """Inverse of cdl(). Exact only where the forward transform did not clamp."""
    slope, offset, power = _triple(slope, "slope"), _triple(offset, "offset"), _triple(power, "power")
    if np.any(slope <= 0) or np.any(power <= 0) or saturation <= 0:
        raise ValueError("inverse needs slope, power and saturation all > 0")
    v = _rgb(rgb)
    if clamp:
        v = np.clip(v, 0.0, 1.0)
    y = (v @ LUMA)[..., None]
    v = y + (v - y) / saturation
    if clamp:
        v = np.power(np.clip(v, 0.0, 1.0), 1 / power)
    else:
        v = np.where(v < 0, v, np.power(np.abs(v), 1 / power))
    out = (v - offset) / slope
    return np.clip(out, 0.0, 1.0) if clamp else out


def lift_gamma_gain(rgb, lift=0.0, gamma=1.0, gain=1.0):
    """out = max(0, gain * (x + lift * (1 - x))) ** (1 / gamma).

    lift raises black and pins white, gain scales white and pins black, gamma > 1 brightens
    midtones. Matches Blender 5.3's Color Balance node, whose lift value is this lift plus 1.
    """
    lift, gamma, gain = _triple(lift, "lift"), _triple(gamma, "gamma"), _triple(gain, "gain")
    if np.any(gamma <= 0):
        raise ValueError("gamma must be > 0")
    x = _rgb(rgb)
    v = np.maximum(gain * (x + lift * (1.0 - x)), 0.0)
    return np.power(v, 1.0 / gamma)


def lgg_to_cdl(lift=0.0, gamma=1.0, gain=1.0):
    """Exact CDL equivalent of lift_gamma_gain (identical wherever the result is within 0..1)."""
    lift, gamma, gain = _triple(lift, "lift"), _triple(gamma, "gamma"), _triple(gain, "gain")
    slope = gain * (1.0 - lift)
    if np.any(slope < 0):
        raise ValueError("this lift/gain gives a negative slope, which ASC CDL cannot express")
    return {"slope": slope.tolist(), "offset": (gain * lift).tolist(), "power": (1.0 / gamma).tolist()}


def cdl_to_lgg(slope=1.0, offset=0.0, power=1.0):
    slope, offset, power = _triple(slope, "slope"), _triple(offset, "offset"), _triple(power, "power")
    gain = slope + offset
    if np.any(gain <= 0):
        raise ValueError("slope + offset must be > 0 to express as lift/gamma/gain")
    return {"lift": (offset / gain).tolist(), "gamma": (1.0 / power).tolist(), "gain": gain.tolist()}


def exposure(lin, stops):
    """Exposure change in stops. Apply to linear light only."""
    return _rgb(lin) * 2.0 ** float(stops)


def neutral_gains(lin_patch):
    """Per-channel gains that make a linear-light neutral patch grey at unchanged luminance."""
    patch = _rgb(lin_patch).reshape(-1, 3).mean(axis=0)
    if np.any(patch <= 0):
        raise ValueError("neutral patch has a zero or negative channel; pick a brighter patch")
    return (patch @ LUMA) / patch


def contrast(rgb, amount, pivot):
    """Linear contrast around a pivot in the current encoding. Equals CDL slope=amount."""
    return (_rgb(rgb) - pivot) * float(amount) + pivot


def saturate(rgb, amount):
    v = _rgb(rgb)
    y = (v @ LUMA)[..., None]
    return y + float(amount) * (v - y)


def soft_clip(rgb, knee=0.85):
    """Roll values above the knee towards 1.0 with a continuous first derivative."""
    if not 0 <= knee < 1:
        raise ValueError("knee must be in [0, 1)")
    v = _rgb(rgb)
    span = 1.0 - knee
    return np.where(v <= knee, v, knee + span * (1.0 - np.exp(-np.maximum(v - knee, 0) / span)))


def hue_saturation(rgb):
    """Hue in degrees and HSV saturation, used to build secondary mattes."""
    v = _rgb(rgb)
    mx, mn = v.max(axis=-1), v.min(axis=-1)
    d = mx - mn
    r, g, b = v[..., 0], v[..., 1], v[..., 2]
    safe = np.where(d == 0, 1.0, d)
    hue = np.where(mx == r, (g - b) / safe % 6, np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60.0
    return np.where(d == 0, 0.0, hue), np.where(mx <= 0, 0.0, d / np.where(mx <= 0, 1.0, mx))


def qualifier(rgb, hue, width, softness=15.0, sat_min=0.08, sat_softness=0.08):
    """Soft matte (0..1) selecting a hue range; near-neutral pixels are excluded.

    Full selection within width/2 degrees of hue, falling to zero over `softness` degrees.
    """
    h, s = hue_saturation(rgb)
    distance = np.abs((h - hue + 180.0) % 360.0 - 180.0)
    hue_key = np.clip((width / 2 + softness - distance) / max(softness, 1e-6), 0, 1)
    sat_key = np.clip((s - sat_min) / max(sat_softness, 1e-6), 0, 1)
    smooth = lambda k: k * k * (3 - 2 * k)  # noqa: E731
    return smooth(hue_key) * smooth(sat_key)


# --- shot matching ------------------------------------------------------------------------

def match_two_point(source_black, source_white, reference_black, reference_white):
    """Per-channel slope and offset mapping two measured source patches onto reference patches.

    All four arguments are RGB triples in the encoding the CDL will be applied in.
    """
    sb, sw, rb, rw = (_triple(v, n) for v, n in (
        (source_black, "source_black"), (source_white, "source_white"),
        (reference_black, "reference_black"), (reference_white, "reference_white")))
    if np.any(sw - sb <= 1e-4):
        raise ValueError("source white must be brighter than source black in every channel")
    slope = (rw - rb) / (sw - sb)
    if np.any(slope < 0):
        raise ValueError("reference white is darker than reference black; check the patch order")
    return {"slope": slope.tolist(), "offset": (rb - slope * sb).tolist(), "power": [1.0, 1.0, 1.0]}


# --- grade presets ------------------------------------------------------------------------

LINEAR_OPS = {"exposure", "white_balance"}
OP_KEYS = {
    "exposure": {"stops"},
    "white_balance": {"gains"},
    "cdl": {"slope", "offset", "power", "saturation", "clamp"},
    "lgg": {"lift", "gamma", "gain"},
    "contrast": {"amount", "pivot"},
    "saturation": {"value"},
    "soft_clip": {"knee"},
    "secondary": {"hue", "width", "softness", "sat_min", "saturation", "exposure", "gain"},
}
REQUIRED = {"exposure": {"stops"}, "white_balance": {"gains"}, "contrast": {"amount", "pivot"},
            "saturation": {"value"}, "secondary": {"hue", "width"}}


def validate_preset(preset):
    """Return a list of problems; an empty list means the preset can be applied."""
    problems = []
    if not isinstance(preset, dict):
        return ["preset must be a JSON object"]
    if preset.get("working") not in ENCODINGS:
        problems.append(f"'working' must be one of {list(ENCODINGS)}")
    ops = preset.get("ops")
    if not isinstance(ops, list):
        return problems + ["'ops' must be a list"]
    for i, op in enumerate(ops):
        kind = op.get("op") if isinstance(op, dict) else None
        if kind not in OP_KEYS:
            problems.append(f"ops[{i}]: unknown op {kind!r}; known: {sorted(OP_KEYS)}")
            continue
        keys = set(op) - {"op", "note"}
        if extra := keys - OP_KEYS[kind]:
            problems.append(f"ops[{i}] {kind}: unknown keys {sorted(extra)}")
        if missing := REQUIRED.get(kind, set()) - keys:
            problems.append(f"ops[{i}] {kind}: missing {sorted(missing)}")
    if not problems:
        try:
            apply_preset(np.full((1, 3), 0.4), preset)
        except (ValueError, TypeError) as error:
            problems.append(str(error))
    return problems


def load_preset(path):
    preset = json.loads(Path(path).read_text(encoding="utf-8"))
    if problems := validate_preset(preset):
        raise ValueError(f"{path}: " + "; ".join(problems))
    return preset


def _apply_op(v, op, working):
    kind = op["op"]
    args = {k: val for k, val in op.items() if k not in ("op", "note")}
    if kind in LINEAR_OPS:
        lin = decode(v, working)
        lin = exposure(lin, args["stops"]) if kind == "exposure" else lin * _triple(args["gains"], "gains")
        return encode(lin, working)
    if kind == "cdl":
        return cdl(v, **args)
    if kind == "lgg":
        return lift_gamma_gain(v, **args)
    if kind == "contrast":
        return contrast(v, args["amount"], args["pivot"])
    if kind == "saturation":
        return saturate(v, args["value"])
    if kind == "soft_clip":
        return soft_clip(v, args.get("knee", 0.85))
    matte = qualifier(v, args["hue"], args["width"], args.get("softness", 15.0), args.get("sat_min", 0.08))
    changed = v
    if "exposure" in args:
        changed = encode(exposure(decode(changed, working), args["exposure"]), working)
    if "gain" in args:
        changed = changed * _triple(args["gain"], "gain")
    if "saturation" in args:
        changed = saturate(changed, args["saturation"])
    return v + matte[..., None] * (changed - v)


def apply_preset(rgb, preset, input_encoding=None, output_encoding=None):
    """Convert to the preset's working encoding, run its ops in order, convert to the output.

    input_encoding defaults to the working encoding; output_encoding defaults to the input one.
    """
    working = preset["working"]
    source = input_encoding or working
    target = output_encoding or source
    v = convert(rgb, source, working)
    for op in preset["ops"]:
        v = _apply_op(v, op, working)
    return convert(v, working, target)


def apply_presets(rgb, presets, input_encoding, output_encoding=None):
    """Apply several presets in order. Values stay in float and are not clipped in between."""
    value, current = rgb, input_encoding
    for index, preset in enumerate(presets):
        following = (output_encoding or input_encoding) if index == len(presets) - 1 else preset["working"]
        value = apply_preset(value, preset, current, following)
        current = following
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="Apply a grade preset to values, or convert LGG <-> CDL.")
    parser.add_argument("--preset", help="grade preset JSON")
    parser.add_argument("--rgb", nargs=3, type=float, metavar=("R", "G", "B"))
    parser.add_argument("--input", choices=ENCODINGS, help="encoding of --rgb (default: preset working)")
    parser.add_argument("--output", choices=ENCODINGS, help="encoding of the result (default: same as input)")
    parser.add_argument("--lgg-to-cdl", action="store_true")
    parser.add_argument("--cdl-to-lgg", action="store_true")
    for name, default in (("lift", 0.0), ("gamma", 1.0), ("gain", 1.0), ("slope", 1.0), ("offset", 0.0), ("power", 1.0)):
        parser.add_argument(f"--{name}", nargs="+", type=float, default=[default], help="one value or R G B")
    args = parser.parse_args(argv)
    one = lambda v: v[0] if len(v) == 1 else v  # noqa: E731
    try:
        if args.lgg_to_cdl:
            out = lgg_to_cdl(one(args.lift), one(args.gamma), one(args.gain))
        elif args.cdl_to_lgg:
            out = cdl_to_lgg(one(args.slope), one(args.offset), one(args.power))
        elif args.preset and args.rgb:
            preset = load_preset(args.preset)
            out = {"rgb": apply_preset(np.array([args.rgb]), preset, args.input, args.output)[0].round(6).tolist()}
        else:
            parser.error("give --preset with --rgb, or --lgg-to-cdl, or --cdl-to-lgg")
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
