# Advanced techniques

## Grade in stops

In ACEScct, offset is exposure: `offset = stops / 17.52`. A request for "a third of a stop brighter" is `offset 0.019`. Colour balance in the same units: an offset of `+0.01 R, -0.01 B` is +/- 0.175 stops per channel, a visible but modest warming. This works because the curve is a pure log2 above 0.155; below that the toe compresses, so near-black moves less.

## Split the range without masks

One CDL node applies the same offset everywhere. To cool shadows while keeping highlights warm, use the difference between slope and offset about a pivot:

```
highlights warmer:  slope R 1.03, B 0.97   offset R -0.012, B +0.012
```

At the pivot (0.4136) the two cancel (`0.4136 x 0.03 = 0.012`), above it the image warms, below it cools. The neutral axis now changes hue with level, which is the point; check it does so smoothly on a ramp.

## Protect what the client will check

A product colour and skin are the two things viewers have a reference for. Before a look is approved:

1. Choose boxes on flat, lit, non-specular areas of each.
2. Run `apply_grade.py drift` with a tolerance agreed for the job.
3. If the pack moves too far, key it back with a `secondary` op (hue, width, softness) that counters the look inside that hue range only, rather than weakening the whole look.

CIEDE2000 of about 1 is near the threshold of visibility side by side; a brand may specify its own limit, and that limit wins. The number is computed on the decoded Rec.709 values, so it says nothing about how an uncalibrated phone will show the pack.

## Secondaries that do not fall apart

- Soften the key: at least 15 degrees of hue softness and a saturation threshold, so neutrals are never selected.
- Keep the correction small. A hue-keyed exposure change larger than about half a stop shows as an outline on edges and as blotches on noisy or 4:2:0 footage.
- A hue key cannot separate a pack from a backdrop of the same hue. Use a matte from the render (Cryptomatte) or a mask: that is compositing, owned by `video-compositing`.

## OpenColorIO

OpenColorIO 2.x ships ACES configurations inside the library, so no config download is needed:

```python
import PyOpenColorIO as ocio

config = ocio.Config.CreateFromBuiltinConfig("cg-config-v5.0.0_aces-v2.1_ocio-v2.6")
processor = config.getProcessor("ACEScg", "sRGB - Display",
                                "ACES 2.0 - SDR 100 nits (Rec.709)", ocio.TRANSFORM_DIR_FORWARD)
cpu = processor.getDefaultCPUProcessor()
cpu.applyRGB(pixels)  # float32 (..., 3), modified in place
```

- Pin the config by its full name. `ocio://default` changes between library releases.
- A display transform takes four arguments: source space, display, view, direction. A space-to-space conversion takes two.
- `CDLTransform` defaults to the no-clamp style. `FileTransform` reads `.cube`, `.cc`, `.cdl` and `.clf`.
- Blender 5.3.1 has its own config with different names (`Linear Rec.709`, view `ACES 2.0`); names do not transfer between configs.

`examples/advanced/run.py` runs a linear to ACEScct to CDL to ACES 2.0 pipeline this way.

## ACES 1.3 and 2.0

The ACES 2.0 output transform is a different rendering, not a small revision: the Blender manual describes it as more neutral, with less mid-tone contrast and a gentler highlight roll-off. A look approved under 1.3 must be re-approved under 2.0. Record the version with the look.

## Baking a view transform

`blender_colour.py bake` turns a Blender view and look into a `.cube`, so the same picture can be produced outside Blender. Feed it linear light converted with the matching shaper:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" apply --preset "${CLAUDE_SKILL_DIR}/templates/looks/identity_cct.json" \
    --input-encoding linear --output-encoding cct709 --output cct frames/*.exr
```

`cct709` is the ACEScct curve applied to linear Rec.709 without the AP1 matrix. It is not a standard colour space; it exists because a view that clips or curves each Rec.709 channel then lines up with the cube's axes. Error in 8-bit codes against Blender 5.3.1's own render, random colours from 6 stops under to 4 stops over mid grey:

| View | Shaper | Nodes | Mean | 99th percentile | Largest |
|---|---|---|---|---|---|
| AgX, Medium High Contrast | cct709 | 33 | 0.42 | 4.5 | 17.0 |
| AgX, Medium High Contrast | cct709 | 65 | 0.17 | 2.1 | 7.4 |
| AgX, Medium High Contrast | acescct | 65 | 0.27 | 3.3 | 9.5 |
| Standard | cct709 | 65 | 0.12 | 3.3 | 5.2 |

Use 65 nodes. Re-run with `--check` for your own view; the random colours are harsher than most pictures. Linear values with negative components (outside Rec.709) below about -0.007 clamp at the cube edge. The cube holds only what the view does per pixel: no dithering, and nothing from the compositor.

## Log footage from cameras

Order: camera input transform (to linear or ACEScct), balance, look, output transform. Applying a Rec.709 look LUT directly to log footage is wrong in both directions: the look assumes a display curve it is not getting. Use the manufacturer's transform or the matching input colour space (Blender 5.3.1 lists ARRI LogC3 and LogC4, S-Log3, V-Log, Apple Log, CanonLog and others); do not approximate a camera curve by eye.

## Banding and noise

- Work in 16-bit or float; quantise once, at the end.
- Stretching 8-bit source by a factor `c` leaves gaps of `c` code values. Past about 1.3 on smooth gradients, expect bands; add contrast in the renderer instead, or dither or grain the delivery.
- Grade before adding grain. Grain added before a contrast look gets contrasted with it.
