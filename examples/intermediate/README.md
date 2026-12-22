# Intermediate: match a bad second shot, grade both, hand over

Shot B is the hero scene rendered 0.55 stop darker with a blue cast in linear light, then stored as sRGB. The script solves a two-point CDL from the darkest usable and brightest grey-ramp steps, checks it on three regions that took no part in the solve, exports the correction as `.cc`, applies one look to both shots, writes a ProRes file, applies the look LUT with explicit colour handling and decodes a frame to measure it.

```bash
python examples/intermediate/run.py
```

| Check region | delta E 2000 before matching | after |
|---|---|---|
| grey | 8.75 | 0.002 |
| skin | 10.35 | 0.001 |
| pack | 9.35 | 0.001 |

Decoded H.264 against the graded still: delta E 0.20 to 0.38. Output tags: `bt709`, `bt709`, `iec61966-2-1`, `tv`.

The near-zero match error is a property of the synthetic fault (a pure gain, which offset and slope can undo almost exactly). Real shots with changed lighting will not match this well; that is what the independent check patch is for.

The transfer tag is sRGB because the graded pixels are sRGB. For a broadcast Rec.709 delivery, grade in `gamma24` and keep the `bt709` tag.

Status: Tested with Python 3.13, FFmpeg 9.1. Without FFmpeg the video step is skipped.
