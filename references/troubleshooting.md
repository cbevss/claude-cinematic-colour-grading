# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Colours shift slightly after any FFmpeg RGB step (reds darker, greens off) | BT.709 video converted with the BT.601 matrix because a tag or flag was missing | state `in_color_matrix` / `out_color_matrix`; use `ffmpeg_colour.py apply` |
| Output looks washed out or crushed | limited range read as full, or the reverse | probe `color_range`; set `in_range` and `out_range` explicitly |
| `ffprobe` shows `color_primaries=unknown` although `-color_primaries bt709` was given | the output option did not tag the stream (seen with FFmpeg 9.1 and libx264) | add `setparams=...` in the filter chain |
| A `.cube` with a `DOMAIN_MIN` or `DOMAIN_MAX` line looks right in one tool and wrong in FFmpeg | FFmpeg 9.1 ignores domain lines placed before `LUT_3D_SIZE`, does not subtract `DOMAIN_MIN`, and never scales up a domain narrower than 1 | bake over 0..1 and shape the input beforehand; `cube_lut.py validate` warns |
| FFmpeg: `Error initializing filters` or `Invalid data` on a LUT exported from DaVinci Resolve | `LUT_3D_INPUT_RANGE` after `LUT_3D_SIZE`; FFmpeg 9.1 reads it as table data | `cube_lut.py normalise in.cube out.cube`. If the file also has `LUT_1D_SIZE` it contains a shaper: export it again as a plain 3D LUT |
| White background or graphics no longer pure white after a look | `soft_clip` never reaches 1.0 | remove that op, or composite graphics after the grade |
| `color_range` unknown after writing FFV1 | `.mov` does not keep the FFV1 range tag (FFmpeg 9.1) | write `.mkv` |
| Highlights cut at 1.0 when a CDL runs on linear data | the `cdl` op clamps by default | `"clamp": false`, or grade in ACEScct |
| Highlights flat after applying a LUT to linear EXR | values above the domain clamp before the lookup | use a log shaper (`references/workflows.md`) |
| Contouring in a sky or backdrop | 8-bit intermediate, small LUT, or steep curve | 16-bit working format, 33 or 65 nodes, check `max_node_step_ratio` |
| The grade darkens when contrast increases | pivot is not mid grey of the working space | pivot 0.4136 in ACEScct, 0.46 in sRGB, 0.49 in gamma 2.4 |
| Neutral objects pick up colour in one tonal range only | per-channel power or slope differ | check the parade on a grey ramp |
| CDL gives different results in two applications | different working space, clamp style or saturation order | send the space and style with the file; OCIO defaults to no clamp |
| Lift/gamma/gain values do not reproduce elsewhere | every tool defines its own formula | convert to CDL with `grade_math.py --lgg-to-cdl` |
| Saved PNG from Blender does not match the viewport | image saved without the view transform, or a different view set in the output settings | enable Save as Render, or use `Image.save_render` with the scene |
| A negative offset typed or scripted into Blender's Color Balance node does nothing | the colour sockets clamp negative components to 0 (measured, 5.3.1) | put the most negative value in the `Base Offset` float and add the differences in `Color Offset` |
| `TypeError: ... enum "..." not found` setting a look | look names depend on the view transform | set `view_transform` first, then pick from that view's looks |
| Blender script succeeds but did nothing | Python errors exit 0 by default | `--python-exit-code 1` |
| Render differs from the approved still by a little noise in flat areas | Blender adds dither (`render.dither_intensity`) | set it to 0 for measurements and LUT bakes |
| Image looks different in the browser and in a video player | players disagree about the BT.709 transfer | pick the reference viewing condition, judge there, record it |
| OpenCV cannot write EXR | the wheel has no EXR codec enabled | the scripts use FFmpeg for EXR; set `FFMPEG` if it is not on PATH |
