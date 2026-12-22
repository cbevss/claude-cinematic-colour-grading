# Compatibility

Statuses: `Tested` means run while building this skill (Windows 11), `Documented, not tested` means taken from documentation, `Conceptual` means reasoned without a documentation statement or a run.

## Matrix

| Component | Version | Status | Notes |
|---|---|---|---|
| Python | 3.13 | Tested | scripts, examples, test suite |
| Python | 3.10 to 3.12 | Conceptual | no newer language features are used deliberately |
| NumPy | 2.5.5 | Tested | |
| opencv-python-headless | 5.1.0 | Tested | drawing functions need 8-bit images in this version; EXR writing not available in the wheel |
| colour-science | 0.4.7 | Tested | CIEDE2000 and `.cube` cross-check |
| OpenColorIO (PyPI `opencolorio`) | 2.6.0 | Tested | config `cg-config-v5.0.0_aces-v2.1_ocio-v2.6`, CDLTransform, FileTransform |
| FFmpeg | 9.1 | Tested | lut3d, scale, setparams, ProRes, libx264, FFV1, EXR |
| FFmpeg | 6.x, 7.x, 8.x | Documented, not tested | filter names and options used exist in the documentation; matrix, tag and domain behaviour may differ, re-run `ffmpeg_colour.py verify` and probe outputs |
| Blender | 5.3.1 | Tested | background mode, Cycles CPU |
| Blender | 4.2 LTS to 5.2 | Conceptual | the compositor API and colour-management lists differ between these releases; `report` shows what a build offers, `bake` and `check-nodes` are written for 5.x and were run only on 5.3.1 |
| Linux, macOS | any | Conceptual | paths are handled with `pathlib`; only the CI workflow targets Ubuntu and it has not been run at build time |
| `.cube` in Resolve syntax (`LUT_3D_INPUT_RANGE`) | n/a | Tested | parsed and normalised from a file written in that syntax, not from a real Resolve export |
| DaVinci Resolve, Premiere Pro, on-set LUT boxes | any | Conceptual | they read `.cube` and CDL; not opened here |
| HDR delivery (PQ, HLG) | n/a | Conceptual | out of scope for the scripts |

## Measured here

| Check | Result |
|---|---|
| `lut3d` against the NumPy lookup, 33 points, nearest, trilinear, tetrahedral | within 1.01 codes of 16-bit |
| NumPy lookup against colour-science, trilinear and tetrahedral | within 1e-6 |
| CDL against OpenColorIO `CDLTransform`, ASC and no-clamp | within 2e-4 |
| Blender Color Balance, ASC-CDL mode against `grade_math` | largest difference 1.5e-7 (no saturation, no upper clamp, negative offsets through `Base Offset`) |
| Blender Color Balance, lift/gamma/gain mode | largest difference 1.6e-7, with Blender lift = this lift + 1 |
| Blender colour sockets with a negative offset | ignored (clamped to 0) |

Known ahead: Blender 5.3.1 warns that `Scene.compositing_node_group`, used by `check-nodes`, is expected to be removed in 6.0.

## Blender 5.3.1 colour management, as enumerated

- Displays: `sRGB`, `Display P3`, `Rec.1886`, `Rec.2020`, `Rec.2100-PQ`, `Rec.2100-HLG`.
- Views on `sRGB`: `Standard`, `ACES 1.3`, `ACES 2.0`, `Khronos PBR Neutral`, `AgX`, `Filmic`, `Filmic Log`, `False Color`, `Raw`. Other displays offer subsets; the HDR displays offer peak-specific ACES views and AgX HDR or SDR.
- New file: display `sRGB`, view `AgX`, look `None`, working space `Linear Rec.709`, sequencer `sRGB`.
- Working spaces: `Linear Rec.709`, `Linear Rec.2020`, `ACEScg`.
- Looks for `AgX` and `False Color` carry the view's name as a prefix (`AgX - Punchy`, `AgX - Greyscale`, `AgX - Very High Contrast` down to `AgX - Very Low Contrast`, with `AgX - Base Contrast`). `Standard`, `Filmic`, `Raw` and `Khronos PBR Neutral` offer unprefixed `Very High Contrast` to `Very Low Contrast`. ACES views offer `ACES 1.3 - Reference Gamut Compression` or `ACES 2.0 - Reference Gamut Compression`.
- 64 input colour spaces, including `ACEScct`, `ACEScg`, `ARRI LogC3 (EI800)`, `ARRI LogC4`, `S-Log3 S-Gamut3.Cine`, `V-Log V-Gamut`, `Apple Log`.

Re-run on your build:

```bash
blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_colour.py" -- report --output cm.json
```
