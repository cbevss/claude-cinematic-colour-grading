# Advanced: scene-linear frames to a tagged film through ACEScct and ACES 2.0

The shape of a commercial finish for rendered footage:

1. 24 linear EXR frames of the still life, with a 0.6 stop light-up.
2. Each converted to a 16-bit ACEScct PNG. This is the shaper: the whole linear range fits in 0..1.
3. One show LUT, ACEScct in, Rec.1886 out: the `product_film_cct` look followed by the ACES 2.0 SDR output transform from OpenColorIO's built-in config.
4. FFmpeg applies the LUT and writes H.264 with all four colour tags.
5. The last frame is checked against the float computation, before and after encoding.

```bash
python -m pip install opencolorio
python examples/advanced/run.py
```

| Measure (65-point LUT, last frame) | 8-bit codes |
|---|---|
| LUT against float transform | mean 0.06, 99th percentile 0.62, largest 1.46 |
| Decoded video patches against float | 0.57 to 1.30 |

The LUT emits Rec.1886 code values, so the file is tagged `bt709` and judged on a 2.4 gamma reference.

Status: Tested with OpenColorIO 2.6.0, config `cg-config-v5.0.0_aces-v2.1_ocio-v2.6`, FFmpeg 9.1.
