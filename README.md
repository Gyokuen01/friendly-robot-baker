# Friendly Robot Baker

[![bounty](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)
[![rank](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/Gyokuen01/friendly-robot-baker/rank.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)
[![reward](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef/Gyokuen01/friendly-robot-baker/reward.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-febbcbef)

One image: a tiny earnest kitchen robot, dusted head to boot in flour and
wearing its chef hat at a slipping tilt, proudly presents its first
sourdough — one side ballooned enormous, the other deflated and flopping
sadly over the edge of the tray. TA-DA!

The whole picture is drawn by `main.py` using nothing but the Python
standard library: a hand-written scanline rasteriser renders the scene at
2x resolution, box-downsamples it to 1024x1024, and a tiny hand-rolled PNG
encoder (zlib + struct) writes the file. No third-party packages, no
external binaries, no network. Output is deterministic — two runs produce
byte-identical files.

## Run

```sh
python3 main.py
```

Writes `entry.png` (1024x1024) to `$MAKEFUN_OUTPUT_DIR` when that variable
is set, otherwise to `/output`, creating the directory if needed. Runtime
is a few seconds.
