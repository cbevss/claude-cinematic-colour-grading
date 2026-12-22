---
name: cinematic-colour-grading
description: "Colour grading with colour management: balance and match shots, ASC CDL, lift gamma gain, looks, .cube LUTs, scopes, ACES, OpenColorIO, Blender view transforms, FFmpeg lut3d and colour tags. Use for washed-out, flat or shifted colour, clipped highlights, shots that do not match, or a LUT that looks wrong. Not for mattes (video-compositing), palette design (cinematic-art-direction) or encoding (ffmpeg-production)."
license: MIT
compatibility: "Scripts need Python 3.10+ with NumPy; image work needs opencv-python-headless; drift checks need colour-science. FFmpeg for video and EXR; Blender 5.3 and OpenColorIO 2.5+ are optional."
metadata:
  author: cbevss
  version: "1.0.0"
  collection: cinematic-production-skills
  category: video-production
---

# Cinematic Colour Grading

This skill lets Claude grade stills, sequences and video with the colour pipeline under control: know what each pixel value means, correct in the right space, apply one look to many shots, hand it over as CDL or LUT, and prove with numbers that the delivered file matches what was approved.

Core principle: **a colour operation is only defined together with the encoding it runs in.** The same CDL, LUT or contrast value is a different grade on linear, log and display data.

## Settle first

Inspect before asking (`scripts/ffmpeg_colour.py probe`, file types, the Blender file's view settings):

1. Input encoding: scene-linear EXR, camera log, or finished display-referred footage? Tags present?
2. Delivery: SDR Rec.709 video, sRGB stills, or something else? HDR is outside these recipes.
3. Which colours may not move (product, pack, skin, brand)?

Ask only what cannot be inspected: the intent of the look (with references), and who approves it on what screen.

## Choose the approach

| Need | Use | Avoid |
|---|---|---|
| Fix exposure or white balance on linear or EXR | gains in linear light (`exposure`, `white_balance` ops) | offsets on linear data |
| Match finished shots | two-point CDL solve on neutral patches | matching by eye on a single shot view |
| A primary grade others will adjust | ASC CDL, `.cc` / `.cdl` | lift-gamma-gain numbers (not portable) |
| A fixed look for many files | `.cube`, input encoding stated | a LUT for masks, vignettes or blur (impossible) |
| Grade scene-linear material | ACEScct as grading space, then a view or output transform | linear pixels straight into a 0..1 LUT |
| Blender render looks flat or harsh | choose view transform and look, keep EXR | fixing it with compositor contrast first |
| Video in FFmpeg | `ffmpeg_colour.py` (explicit matrix, range, tags) | bare `-vf lut3d` on untagged YUV |

## Workflow

1. **Identify.** State input encoding, primaries, range, target. For video, pull stills to measure with `ffmpeg_colour.py frame`. Exit: one sentence; no `unknown` left unexplained.
2. **Normalise.** Camera log and renders through their input transform into one space. Exit: a neutral reads neutral or its cast is explained.
3. **Balance the hero shot.** White balance and exposure, from a neutral patch with `apply_grade.py balance`. Exit: channels of that patch equal; levels from `scopes.py`; no unintended clipping.
4. **Match the others.** `apply_grade.py match`. Exit: a patch not used in the solve within delta E 2000 of 2.
5. **Look.** One preset for all shots, ops in order. Exit: grey ramp monotonic; `apply_grade.py drift` within tolerance on protected colours.
6. **Secondaries.** Few, soft, small. Exit: checked on moving footage, no edge chatter.
7. **Bake and apply.** One LUT per shot: `cube_lut.py generate` with the shot's balance or match first, then the look; `validate --strict`, `ffmpeg_colour.py verify`. Exit: all pass.
8. **Deliver and re-check.** Tag, probe, decode a frame and measure it. Exit: four tags present; decoded neutrals within 2 code values of the still.

Show the user before and after at the same size, plus scopes, and say which values changed.

## Rules and reasons

- Balance before look. A look tuned to compensate for a bad balance fails on the next shot.
- Grade scene-referred sources before the view transform. Compressed highlights cannot be recovered afterwards.
- Judge numbers on display-encoded values; do exposure arithmetic in linear or log. Each is uniform only there.
- In ACEScct one stop is 0.0571 and mid grey is 0.4136: use offset for exposure and pivot contrast at 0.4136. Pivot at 0.46 in sRGB, 0.49 in gamma 2.4.
- CDL saturation uses Rec.709 weights 0.2126, 0.7152, 0.0722 and follows SOP. State clamp or no-clamp: OpenColorIO defaults to no clamp, ASC v1.2 clamps.
- Never let FFmpeg choose the matrix. Untagged YUV and unqualified RGB-to-YUV use BT.601.
- Write colour tags with `setparams`; with FFmpeg 9.1 and libx264 the `-color_primaries` and `-color_trc` output options did not tag the stream.
- Bake LUTs over 0..1. FFmpeg 9.1 mishandles `DOMAIN_MIN`/`DOMAIN_MAX` (details in `references/troubleshooting.md`).
- `soft_clip` is asymptotic: at knee 0.9 an input of 1.0 comes out at 0.963. Leave it out when white must stay 100 % (white cyclorama, graphics).
- A `cdl` op clamps at 1.0 unless `"clamp": false`; on linear data that cuts every highlight.
- A `.cube` from DaVinci Resolve may carry `LUT_3D_INPUT_RANGE`, which FFmpeg rejects: run `cube_lut.py normalise`.
- A `.cube` lists red fastest. A blue-fastest writer swaps red and blue.
- Blender's Color Balance colour sockets silently clamp negative offsets to 0; use the `Base Offset` float.
- In Blender set view transform, then look; look names differ per view. Set dither to 0 for measurements. Use `--python-exit-code 1`.
- A look is approved on a named view transform and version. ACES 1.3 and 2.0 render differently.

## Failure, cause, fix

| Failure | Cause | Fix |
|---|---|---|
| Washed out or crushed video | range misread | probe, set in and out range |
| Slight hue shift after a LUT in FFmpeg | BT.601 assumed | explicit matrix |
| LUT on EXR clips highlights | no shaper | convert to ACEScct first |
| Shots match in grey but not skin | curve or mixed light, not offset/gain | add power, or a mask (`video-compositing`) |
| Pack colour drifts under the look | global look | soft `secondary` op, re-measure |
| Banding | 8-bit intermediate or steep LUT | 16-bit, 33 or 65 nodes, less stretch |

## Acceptance criteria

- Input and output encodings written next to every preset and LUT.
- `cube_lut.py validate --strict` passes; FFmpeg and NumPy agree within 2 codes of 16-bit.
- Protected colours within the agreed delta E 2000 (default 4 for a look, 2 for shot matching).
- No new clipping in textured areas; neutral axis monotonic.
- Delivered file has `color_space`, `color_primaries`, `color_transfer`, `color_range`, and a decoded frame matches the approved still.

## Scripts

Run with `python "${CLAUDE_SKILL_DIR}/scripts/<name>"`; every one has `--help`. Exit 0 success, 1 a check failed, 2 bad input.

| Command | Does |
|---|---|
| `grade_math.py --preset p.json --rgb 0.18 0.18 0.18` | apply a preset to a value; `--lgg-to-cdl`, `--cdl-to-lgg` |
| `apply_grade.py apply --preset p.json --input-encoding srgb --output out in.png` | grade stills or sequences (PNG, TIFF, JPEG, EXR, NPY) |
| `apply_grade.py balance shot.png --neutral x y w h --encoding gamma24 --level 0.18` | solve white balance and exposure from a grey patch |
| `apply_grade.py match --source b.png --reference a.png --black x y w h --white x y w h` | solve a matching CDL; also `patch`, `drift` (`--after-box` if the framing differs) |
| `cube_lut.py generate --preset p.json --input srgb --output l.cube` | bake (repeat `--preset` to chain); also `validate`, `apply`, `compare`, `normalise` |
| `cdl_xml.py export --preset p.json --id shot --output shot.cc` | ASC CDL XML out; `import` back to a preset |
| `scopes.py frame.png --output scopes.png` | waveform, RGB parade, vectorscope, level statistics |
| `ffmpeg_colour.py apply in.mp4 l.cube out.mp4` | colour-safe LUT application; also `probe`, `frame`, `verify` |
| `test_scene.py --output scene.exr` | deterministic linear test still |
| `make_previews.py --output dir` | rebuild the README images |

Blender (enumerate views, compare them, bake a view to a LUT, check compositor nodes):

```bash
blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_colour.py" -- report --output cm.json
blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_colour.py" -- bake --view "AgX" --look "AgX - Medium High Contrast" --output agx.cube --check agx_error.json
```

## Read when

| File | Open it when |
|---|---|
| `references/fundamentals.md` | you need formulas, constants, CDL/LGG maths or how to read scopes |
| `references/workflows.md` | starting a job, or writing a preset (op table): identify, match, look, linear sources, Blender, FFmpeg, handover |
| `references/advanced-techniques.md` | grading in stops, protecting colours, OpenColorIO/ACES, camera log, view LUTs |
| `references/troubleshooting.md` | colour differs between tools or something clips, bands or shifts |
| `references/quality-control.md` | before approval or delivery |
| `references/compatibility.md` | using another version of Blender, FFmpeg or OpenColorIO |
| `references/sources.md` | a claim needs checking |
| `templates/grade-brief.md` | the brief is vague |
| `templates/looks/`, `templates/preset.schema.json` | writing a preset |
| `examples/basic/`, `examples/intermediate/`, `examples/advanced/` | you want a runnable pipeline to adapt |

## Related skills

If a neighbour is not installed, state the boundary, do the basic version and carry on.

- `cinematic-art-direction`: decides the palette and mood; this skill executes the technical grade.
- `video-compositing`: layers, mattes, keys, light wrap.
- `ffmpeg-production`: codecs, bitrates and delivery presets.
- `visual-quality-assurance`: black or frozen frames, flicker, legal levels, conformity.
- `blender-cycles-rendering`: render settings, passes, noise.
