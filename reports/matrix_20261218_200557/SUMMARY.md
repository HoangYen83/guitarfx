# Pi realtime benchmark

WAV: `/home/pisyga/guitarfx/out/input.wav`

Kernel/governor unchanged. Matrix uses fixed presets; soak exercises controls.

| Preset | Block | Requested seconds | Controls stress | Exit | Log |
|---|---:|---:|---|---:|---|
| clean | 64 | 10.0 | False | 0 | [01_block64.log](01_block64.log) |
| crunch | 64 | 10.0 | False | 0 | [02_block64.log](02_block64.log) |
| lead | 64 | 10.0 | False | 0 | [03_block64.log](03_block64.log) |
| ambient | 64 | 10.0 | False | 0 | [04_block64.log](04_block64.log) |
| clean | 128 | 10.0 | False | 0 | [05_block128.log](05_block128.log) |
| crunch | 128 | 10.0 | False | 0 | [06_block128.log](06_block128.log) |
| lead | 128 | 10.0 | False | 0 | [07_block128.log](07_block128.log) |
| ambient | 128 | 10.0 | False | 0 | [08_block128.log](08_block128.log) |
| clean | 256 | 10.0 | False | 0 | [09_block256.log](09_block256.log) |
| crunch | 256 | 10.0 | False | 0 | [10_block256.log](10_block256.log) |
| lead | 256 | 10.0 | False | 0 | [11_block256.log](11_block256.log) |
| ambient | 256 | 10.0 | False | 0 | [12_block256.log](12_block256.log) |
| ambient | 128 | 900.0 | True | 0 | [13_block128_stress.log](13_block128_stress.log) |

Completed jobs: 13/13
Exit 0 means the stream ran successfully; inspect each live report for xruns/deadline misses.
