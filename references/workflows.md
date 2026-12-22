# Production workflows

Each workflow ends in something checkable. Commands assume `${CLAUDE_SKILL_DIR}` is the skill folder.

## Contents

- Identify what you have
- Write a preset
- Balance and match shots
- Build and apply a look
- Scene-linear sources
- Blender renders
- Video through FFmpeg
- Handing a grade to someone else

## Identify what you have

```bash
python "${CLAUDE_SKILL_DIR}/scripts/ffmpeg_colour.py" probe shot.mov
```

| Finding | Meaning | Action |
|---|---|---|
| `color_space: bt709`, `color_range: tv` | normal HD video | proceed with `gamma24` or `srgb` as the graded encoding |
| all `unknown` | untagged | find out from the producer of the file; HD is normally BT.709 limited; pass it explicitly |
| `color_transfer: smpte2084` or `arib-std-b67` | HDR | stop: the SDR recipes here do not apply |
| camera log in the picture (flat, grey) with `bt709` tags | tags lie, common with log footage | get the camera's input transform (manufacturer LUT, Blender or OCIO input space) and apply it first |
| EXR | scene-linear | see "Scene-linear sources" |

Every measuring tool here reads stills. Take them from video with the matrix stated, not with a bare `ffmpeg -i`:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/ffmpeg_colour.py" frame shot.mov --time 1.5 --output shot.png
```

The PNG holds the video's own code values, so its encoding is that of the video (`gamma24` for normal HD). Untagged files need `--in-matrix` and `--in-range`, here and in `apply`.

Exit check: you can state input encoding, primaries, range and target in one sentence.

## Write a preset

A preset is JSON: `{"name": ..., "working": <encoding>, "ops": [...]}`. Ops run top to bottom on values in the `working` encoding. A triple is one number or `[R, G, B]`.

| Op | Keys (bold are required) | Behaviour |
|---|---|---|
| `exposure` | **`stops`** | gain in linear light, whatever the working encoding |
| `white_balance` | **`gains`** triple | per-channel gain in linear light |
| `cdl` | `slope`, `offset`, `power` triples, `saturation`, `clamp` (default true) | ASC CDL; set `"clamp": false` when `working` is `linear` |
| `lgg` | `lift` (0), `gamma` (1), `gain` (1) triples | formula in `references/fundamentals.md`; clamps below 0 only |
| `contrast` | **`amount`**, **`pivot`** | straight line through the pivot, no clamp |
| `saturation` | **`value`** | mix with Rec.709 luma, no clamp |
| `soft_clip` | `knee` (0.85) | rolls off above the knee; 1.0 in does not give 1.0 out |
| `secondary` | **`hue`**, **`width`** in degrees, `softness` (15), `sat_min` (0.08); then any of `exposure` (stops), `gain`, `saturation` | soft hue key; hue is HSV hue of the working values |

Any op may carry a `note`. Unknown keys are rejected. `templates/preset.schema.json` is the machine-readable form.

## Balance and match shots

Balance the hero shot first, then bring the others to it. If the hero has a neutral object, solve it:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" balance hero.png --neutral 404 298 24 18 \
    --encoding gamma24 --level 0.18 --output bal_hero.json
```

`--level` is the linear value the patch should reach: 0.18 for an 18 % grey card in the key light. Leave it out for a white shirt or a wall, whose true level is unknown; then only the cast is removed. Do not neutralise a cast that belongs to the scene (sunset, tungsten practicals): apply part of the correction or none.

Then match the other shots to the balanced hero:

1. Pick patches that exist in both shots and should be identical: a dark neutral and a light neutral (grey card, label white, backdrop). Avoid speculars and anything clipped.
2. Measure them. Reject a patch whose standard deviation is large compared with the difference you are correcting.

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" patch shot_b.png --box 164 298 24 18
   ```

3. Solve and apply:

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" match --source shot_b.png --reference hero.png \
       --black 164 298 24 18 --white 500 298 24 18 --working srgb --output match_b.json
   python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" apply --preset match_b.json \
       --input-encoding srgb --output balanced shot_b.png
   ```

   When the framing differs, add `--reference-black` and `--reference-white` with the hero's own boxes.

4. Check a third patch that was not used in the solve (`drift`, with `--after-box` when it sits elsewhere in the second frame). Two points fix slope and offset only; if a mid-grey or skin patch is still off, the difference is a curve (add power) or a mixed-light problem that no global grade fixes.

Choose the space by the fault. An exposure or white-balance error is a gain in linear light: fix it there (`exposure`, `white_balance` ops) when the source allows. A two-point CDL match in display space is the right tool when you only have finished files.

Exit check: third patch within 2 code values (8-bit) per channel, or within delta E 2000 of 2.

## Build and apply a look

1. Write the preset (`templates/looks/`). One `working` space, ops in order.
2. Apply to three stills that stress it: skin, the product colour, the brightest and darkest frame.
3. Read the scopes and levels:

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/scopes.py" graded/hero.png --output hero_scopes.png
   ```

4. Measure protected colours:

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" drift --before hero.png --after graded/hero.png \
       --box 200 205 30 30 --box 350 185 18 18 --max 4
   ```

5. Bake and validate:

   ```bash
   python "${CLAUDE_SKILL_DIR}/scripts/cube_lut.py" generate --preset look.json --size 33 --input srgb --output look.cube
   python "${CLAUDE_SKILL_DIR}/scripts/cube_lut.py" validate look.cube --strict
   ```

   For a shot with its own correction, bake both into one LUT, correction first: `--preset match_b.json --preset look.json`. One LUT per shot avoids quantising twice.

A LUT can hold only a point operation: output depends on the pixel's own RGB. Vignettes, masks, sharpening, halation and power windows stay outside it.

LUT size: 17 for gentle primaries, 33 as the default, 65 when the look has secondaries or a steep toe. `max_node_step_ratio` in the validation report is the largest output change between neighbouring nodes divided by the input step; 1 is identity, and above about 3 expect visible contouring on gradients.

Exit check: validation passes, neutral axis monotonic, protected colours within tolerance, gradients clean.

## Scene-linear sources

A `.cube` covers a finite input box, and linear light does not fit in 0..1 at useful precision: a 33-point cube over 0..64 puts its second node at linear 2, above almost everything in the picture. Put a shaper in front.

Two options:

- Do the grade in float with `grade_math` (no LUT): `apply_grade.py apply --input-encoding linear --output-encoding srgb`. With `linear` to `srgb` and no view transform, everything above 1.0 clips; add a `soft_clip` op, or use a real view transform.
- Use ACEScct as the shaper. Convert linear to ACEScct in float, then run a LUT whose input is ACEScct:

  ```bash
  python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" apply --preset templates/looks/identity_cct.json \
      --input-encoding linear --output-encoding acescct --format exr --output cct frames/*.exr
  ```

  then apply an ACEScct-input LUT, for example an OpenColorIO output transform (see `examples/advanced/`). For a LUT baked from a Blender view, convert to `cct709` instead (`references/advanced-techniques.md`).

Never put raw linear frames into FFmpeg `lut3d` with a 0..1 cube: everything above 1.0 is clamped before the lookup.

## Blender renders

1. Render to 32-bit or 16-bit float EXR. Keep the view transform for viewing only.
2. Set the view deliberately; a new 5.3.1 file is AgX, look None. Check:

   ```bash
   blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_colour.py" -- report --output cm.json
   ```

3. Compare views on your own frame before choosing:

   ```bash
   blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_colour.py" -- \
       views --input frame.exr --output-dir views --view "AgX" --view "Khronos PBR Neutral" --view "Standard"
   ```

| View | Choose when |
|---|---|
| AgX | photographic scenes with strong light and saturated emitters; add a contrast look, the base is flat |
| Khronos PBR Neutral | product work where base colours must stay close and highlights are small |
| ACES 1.3 / 2.0 | the job is an ACES delivery, or must match other ACES material |
| Standard | UI, flat graphics, footage already display-referred; clips at 1.0 |
| Raw, False Color | inspection only |
| Filmic | matching an older project; the Blender manual calls it deprecated in favour of AgX |

Look names depend on the view: AgX offers `AgX - Medium High Contrast` and so on, Standard offers `Medium High Contrast`, and Standard rejects the AgX names. Set the view first, then the look.

## Video through FFmpeg

```bash
python "${CLAUDE_SKILL_DIR}/scripts/ffmpeg_colour.py" apply in.mp4 look.cube out.mp4 --dry-run
python "${CLAUDE_SKILL_DIR}/scripts/ffmpeg_colour.py" apply in.mp4 look.cube out.mp4
```

The chain it builds, and why each part is there:

```
scale=in_color_matrix=bt709:in_range=tv:flags=accurate_rnd+full_chroma_int,   YUV to RGB with the right matrix
format=gbrp16le,                                                             precision for the lookup
lut3d=file=look.cube:interp=tetrahedral,
scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int, RGB back to Rec.709 YUV
format=yuv420p,
setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv     write all the tags
```

Observed with FFmpeg 9.1 on this skill's tests:

- An untagged YUV input is converted with BT.601. An identity LUT then changes (200, 60, 40) to (187, 47, 42).
- RGB to YUV without a stated matrix uses BT.601.
- With `libx264`, the output options `-color_primaries` and `-color_trc` did not tag the stream; `setparams` did.

The FFV1 profile needs an `.mkv` output: in `.mov` FFmpeg 9.1 loses the range tag. `apply` exits 1 whenever a tag is missing from the result. The chain converts matrix and range, not primaries: SD (`smpte170m`) or wide-gamut sources need a primaries conversion first.

Still sequences (PNG in, video out) use the same output half. Encoding choices beyond colour belong to `ffmpeg-production`.

Exit check: `probe` on the output shows four tags, none `unknown`, and a frame taken with `ffmpeg_colour.py frame` matches the graded still.

## Handing a grade to someone else

| Deliver | When | Include |
|---|---|---|
| `.cc` / `.cdl` | primaries only, to be adjusted further | the space they were graded in, clamp or no-clamp |
| `.cube` | a fixed look for preview or on set | input encoding, output encoding, size |
| graded EXR or ProRes | finished shots | tags, and the untouched source |

```bash
python "${CLAUDE_SKILL_DIR}/scripts/cdl_xml.py" export --preset match_b.json --id shot_b --output shot_b.cc
python "${CLAUDE_SKILL_DIR}/scripts/cdl_xml.py" import shot_b.cc --working srgb --output shot_b.json
```

The export writes the working encoding and clamp style into the `Description` element. Applications may display it; none acts on it, so say it in the handover note as well.

Never deliver a look LUT alone as the only record of a grade; keep the preset that made it.
