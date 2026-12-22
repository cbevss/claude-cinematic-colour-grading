<p align="center">
  <img src="assets/banner.svg" alt="Cinematic Colour Grading: Colour-managed grading from scene-linear to delivery" width="100%">
</p>

# Cinematic Colour Grading

> With this skill installed, Claude can balance, match and grade footage and renders with the colour pipeline under control, and measure that what is delivered matches what was approved.

[![Validate](https://github.com/cbevss/claude-cinematic-colour-grading/actions/workflows/validate.yml/badge.svg)](https://github.com/cbevss/claude-cinematic-colour-grading/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/cbevss/claude-cinematic-colour-grading?sort=semver)](https://github.com/cbevss/claude-cinematic-colour-grading/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-informational)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8A63D2)](https://code.claude.com/docs/en/skills)

A grade goes wrong less often through taste than through bookkeeping: a matrix assumed, a tag lost, a LUT fed the wrong encoding. This skill makes Claude state what each pixel value means before changing it, then gives it working tools for the grade itself.

The tools are NumPy and command-line Python, with FFmpeg for video and Blender and OpenColorIO for renders.

![Test still before and after the warm_key_cool_shadow look](assets/previews/grade_before_after.png)

*Procedural test still before and after `templates/looks/warm_key_cool_shadow.json`. Rendered by `scripts/make_previews.py` (NumPy 2.5.5, OpenCV 5.1.0).*

## What it does

- Identifies scene-referred and display-referred material, and picks the space each operation belongs in.
- Applies ASC CDL (clamp and no-clamp), lift-gamma-gain, exposure, white balance, contrast, saturation, soft clip and soft hue secondaries from a JSON preset.
- Solves white balance and exposure from a grey patch.
- Matches shots by solving slope and offset from a dark and a light neutral patch, and checks a third region.
- Bakes, validates, compares and applies `.cube` LUTs, chains a correction and a look into one, and rewrites Resolve-style headers FFmpeg rejects; verifies FFmpeg `lut3d` against its own lookup.
- Reads and writes `.cc`, `.ccc` and `.cdl`.
- Draws waveform, RGB parade and vectorscope, and reports levels and clipping.
- Measures CIEDE2000 movement of protected colours such as a pack or skin.
- Applies LUTs to video, and extracts frames from it, with explicit matrix, range and tags.
- In Blender: lists and compares view transforms, bakes one to a LUT with a measured error, and checks the Color Balance node.

## Use cases

- Two product shots rendered or filmed at different times need to sit in one edit.
- A client has a fixed pack colour and the look must not move it.
- A LUT looks right in one application and wrong in the FFmpeg render.
- A Blender render must be reproduced outside Blender with the same view transform.
- Footage comes out washed out or with shifted reds after a conversion step.
- A grade has to be handed to another application as CDL.

## Install

Requires [Claude Code](https://code.claude.com/docs/en/setup). The commands use the [`skills` CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or newer.

Every project on this machine:

```bash
npx skills add cbevss/claude-cinematic-colour-grading --agent claude-code --global --yes
```

One project (run in the project root):

```bash
npx skills add cbevss/claude-cinematic-colour-grading --agent claude-code --yes
```

Without Node.js, clone the repository into your skills folder under the skill's name:

```bash
git clone https://github.com/cbevss/claude-cinematic-colour-grading.git ~/.claude/skills/cinematic-colour-grading
```

On Windows PowerShell use `git clone https://github.com/cbevss/claude-cinematic-colour-grading.git "$HOME\.claude\skills\cinematic-colour-grading"`. For a single project, clone into `.claude/skills/cinematic-colour-grading` inside it.

Start a new Claude Code session, or run `/reload-skills`, then type `/cinematic-colour-grading`.

To update: `npx skills update cinematic-colour-grading --global`. To remove: `npx skills remove cinematic-colour-grading --global --agent claude-code`.

To install the whole collection, see [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Use

Claude loads the skill when a request is about grading, LUTs, colour management or shifted colour. You can also call it with `/cinematic-colour-grading` followed by the task.

```text
Match shot_b.png to hero.png and give me the correction as a .cc file.
This LUT looks right in my editor but the FFmpeg export is darker and the reds shift. Find out why.
Grade these EXR frames warmer in the highlights without moving the pack colour more than delta E 2.
My Blender render looks flat. Show me the view transform options on this frame and recommend one.
Bake our look to a 33-point cube for on-set preview and tell me what input it expects.
Check levels and clipping on final_frames/ and show me scopes for the worst one.
/cinematic-colour-grading Set up an ACEScct to Rec.709 finish for this 10 second product render.
```

## Example output

Shot matching, from `scripts/make_previews.py`: the second image is the same scene 0.55 stop darker with a blue cast.

![Hero shot, unmatched second shot, matched second shot](assets/previews/shot_match.png)

Running `examples/intermediate/run.py` here gave, for three regions that took no part in the solve:

| Region | delta E 2000 before | after |
|---|---|---|
| grey | 8.75 | 0.002 |
| skin | 10.35 | 0.001 |
| pack | 9.35 | 0.001 |

The fault is synthetic (a pure gain), which is why the match is nearly exact. Real footage with changed lighting will not be.

Scopes for the still above, from `scripts/scopes.py` through `make_previews.py`:

![Waveform, RGB parade and vectorscope before and after the grade](assets/previews/scopes_before_after.png)

The same linear still through Blender 5.3.1 view transforms (`scripts/blender_colour.py views`, then assembled by `make_previews.py`):

![The test still through Standard, AgX, AgX Medium High Contrast, ACES 2.0 and Khronos PBR Neutral](assets/previews/blender_views.png)

## Compatibility

| Component | Version | Status |
|---|---|---|
| Python, NumPy | 3.13, 2.5.5 | Tested |
| FFmpeg | 9.1 | Tested |
| Blender | 5.3.1 | Tested |
| OpenColorIO | 2.6.0 | Tested |
| colour-science | 0.4.7 | Tested |
| FFmpeg 6 to 8 | n/a | Documented, not tested |
| Blender 4.2 LTS to 5.2 | n/a | Conceptual |
| Linux and macOS | n/a | Conceptual |

Details and measured differences between tools are in [references/compatibility.md](references/compatibility.md).

## Requirements

To use the guidance: Claude Code.

To run the scripts:

- Python 3.10 or newer with NumPy (tested on 3.13).
- `opencv-python-headless` for images and scopes.
- `colour-science` for the `drift` check.
- FFmpeg and ffprobe for video and EXR (on `PATH`, or set `FFMPEG` and `FFPROBE`).
- Optional: Blender 5.3 for `blender_colour.py`; `opencolorio` 2.5 or newer for the advanced example.

```bash
python -m pip install numpy opencv-python-headless colour-science opencolorio
```

## Repository structure

```text
SKILL.md                 instructions Claude follows
references/              fundamentals, workflows, advanced techniques, compatibility,
                         troubleshooting, quality control, sources
scripts/grade_math.py    transfer functions, CDL, LGG, matching, presets
scripts/cube_lut.py      .cube generate, validate, apply, compare
scripts/cdl_xml.py       ASC CDL XML in and out
scripts/apply_grade.py   grade images, match shots, measure drift
scripts/scopes.py        waveform, parade, vectorscope, levels
scripts/ffmpeg_colour.py colour-safe LUT application and verification
scripts/blender_colour.py view transforms, view-to-LUT bake, node check
scripts/test_scene.py    procedural scene-linear test still
scripts/make_previews.py the images in this README
scripts/imageio_util.py  image reading and writing
scripts/validate.py      repository structure checks
templates/               look presets, preset schema, grade brief
examples/                basic, intermediate, advanced
tests/                   pytest suite
assets/                  banner and previews
```

## Testing and validation

```bash
python -m pip install -r tests/requirements.txt
python scripts/validate.py
python -m pytest tests -q
```

The tests cover known CDL answers, round trips for every transfer function, agreement with OpenColorIO and colour-science, `.cube` and CDL XML parsing, agreement between FFmpeg `lut3d` and the NumPy lookup, tag writing, and all three examples. Tests that need FFmpeg or Blender skip when it is absent. CI runs the validator and pytest on Ubuntu without installing FFmpeg or Blender.

Local run: 81 passed, 1 skipped (the Blender test, which needs a `blender` command; the same check was run through a background wrapper, with the figures in `references/compatibility.md`). Windows 11, Python 3.13, FFmpeg 9.1, Blender 5.3.1.

Not tested: Linux, macOS, other FFmpeg and Blender releases, HDR, real camera footage, and reading the produced files in commercial grading applications.

## Troubleshooting

- **`input has no colour matrix tag`**: the script will not guess. HD footage is normally `--in-matrix bt709 --in-range tv`; confirm with whoever made the file.
- **`ffmpeg not found`**: add it to `PATH` or set `FFMPEG` and `FFPROBE`.
- **FFmpeg rejects a LUT exported from DaVinci Resolve**: run `cube_lut.py normalise in.cube out.cube`.
- **LUT clips highlights on EXR**: convert to a log shaper first; see `references/workflows.md`.
- **Negative offset has no effect in Blender's Color Balance node**: use `Base Offset`.

More in [references/troubleshooting.md](references/troubleshooting.md).

## FAQ

**Is this a replacement for a grading application?** No. There is no interactive viewer, tracking or power windows. It covers primaries, looks, LUTs, measurement and pipeline correctness.

**Does it grade HDR?** No. The scripts are for SDR delivery and refuse HDR-tagged video in the FFmpeg wrapper.

**Why is there no film emulation LUT pack?** Looks are JSON presets you can read and change; bake your own.

**Can a `.cube` hold a vignette or a mask?** No. A 3D LUT maps one colour to one colour.

**Which interpolation should I use?** Tetrahedral, which the Cube specification recommends and FFmpeg uses by default.

## Known limitations

- SDR only. No PQ or HLG authoring.
- Secondaries are hue keys; no spatial masks or tracking.
- A two-point match corrects offset and gain, not curve differences or mixed lighting.
- Baked view LUTs differ from Blender by a few code values in extreme colours (figures in `references/advanced-techniques.md`).
- The FFmpeg wrapper converts matrix and range, not primaries.
- `scopes.py` works on stills, one frame at a time.
- Test images are synthetic; no claim is made about results on camera footage.

## Related skills

- [cinematic-art-direction](https://github.com/cbevss/claude-cinematic-art-direction): defines the palette and mood that a grade serves.
- [video-compositing](https://github.com/cbevss/claude-video-compositing): layers, mattes, keys and passes.
- [ffmpeg-production](https://github.com/cbevss/claude-ffmpeg-production): encoding, delivery presets and inspection.
- [visual-quality-assurance](https://github.com/cbevss/claude-visual-quality-assurance): technical defect checks on finished files.
- [blender-cycles-rendering](https://github.com/cbevss/claude-blender-cycles-rendering): render settings and passes before the grade.

All skills in the collection are listed in [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Contributing

Corrections with a primary source are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

If this skill saves you time, a star helps other people find it.

## License

[MIT](LICENSE). No third-party assets are bundled; all images are generated by the scripts.
