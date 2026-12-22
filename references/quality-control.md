# Quality control

Thresholds are working defaults for SDR Rec.709 delivery. A client or broadcaster specification overrides them.

## Before grading

- [ ] Input encoding, primaries, range and delivery target written down.
- [ ] Source files untouched and kept.
- [ ] A reference image or a grade brief agreed (`templates/grade-brief.md`).

## Balance and match

- [ ] Neutral patches in the balanced shot: channel spread within 2 code values (8-bit) unless a cast is intended.
- [ ] Matched shots: an independent check patch within delta E 2000 of 2 of the hero.
- [ ] Skin and product hues sit in the same direction on the vectorscope across shots.

## Look

- [ ] Grey ramp stays monotonic; no step reverses (`cube_lut.py validate`, `neutral_axis_monotonic`).
- [ ] Pure speculars may clip; no textured highlight clipped. `clipped_high_percent` compared before and after, and any increase explained.
- [ ] Blacks: `p0.1` luma not forced to 0 over textured shadow.
- [ ] Protected colours within the agreed delta E (`apply_grade.py drift`).
- [ ] Gradients checked at 100 % zoom on the darkest and smoothest frame.
- [ ] Secondaries checked on a moving sequence, not only a still: keys chatter.

## LUT

- [ ] `validate --strict` passes: size, row count, finite values, no domain warnings, monotonic neutrals.
- [ ] `ffmpeg_colour.py verify` agrees with the NumPy lookup within 2 codes of 16-bit.
- [ ] Title or file name states input and output encoding.

## Delivery

- [ ] Four tags present: `color_space`, `color_primaries`, `color_transfer`, `color_range`.
- [ ] A frame decoded from the delivered file, with the tagged matrix, matches the approved still (compare mean values of the neutral patches; difference within 2 code values after lossy encoding).
- [ ] Watched once on the device class it is for.

Black frames, flicker, legal-level scanning and container checks belong to `visual-quality-assurance`.

## Measuring

```bash
python "${CLAUDE_SKILL_DIR}/scripts/scopes.py" frame.png --stats-only
python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" patch frame.png --box 404 298 24 18
python "${CLAUDE_SKILL_DIR}/scripts/apply_grade.py" drift --before a.png --after b.png --box 200 205 30 30 --max 3
python "${CLAUDE_SKILL_DIR}/scripts/cube_lut.py" validate look.cube --strict
python "${CLAUDE_SKILL_DIR}/scripts/ffmpeg_colour.py" probe delivery.mp4
```
