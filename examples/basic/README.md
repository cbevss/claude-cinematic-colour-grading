# Basic: one still, one look, one LUT

Demonstrates applying a preset directly, baking the same preset to a 33-point `.cube`, and measuring that the two agree.

```bash
python examples/basic/run.py
```

Writes to `examples/basic/out/`: the test still, the graded still, the LUT, scope sheets for both and `report.json`.

Expected result (from the run here):

| Measure | Value |
|---|---|
| LUT against direct grade, 8-bit codes | mean 0.008, 99.9th percentile 1.02, largest 1.15 |
| Neutral axis monotonic | yes, no warnings |
| Protected colour shift, delta E 2000 | pack 2.14, skin 2.33 |

Status: Tested with Python 3.13, NumPy 2.5.5, OpenCV 5.1.0, colour-science 0.4.7 on Windows 11.
