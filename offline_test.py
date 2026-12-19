"""Run every preset on a wav file (or a synthetic 'guitar') block by block,
save the results to out/ and report the CPU load per preset.
No audio hardware needed. Add --report to also write reports/offline_*.md"""
import argparse
import os
import time

import numpy as np
from scipy.io import wavfile

from guitarfx.chain import Chain
from guitarfx.report import write_report
from guitarfx.store import PresetStore


def synth_guitar(sr, seconds=8.0):
    """Cheap plucked-string riff (decaying harmonics) so you can test with no recording."""
    notes = [(0.0, 110.0), (0.5, 146.8), (1.0, 164.8), (1.5, 196.0),
             (2.0, 164.8), (2.5, 146.8), (3.0, 110.0), (4.0, 82.4), (4.5, 110.0)]
    y = np.zeros(int(sr * seconds))
    for start, f in notes:
        n = int(sr * 1.8)
        t = np.arange(n) / sr
        tone = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (2.5 + 0.9 * k)) / k
                   for k in range(1, 9))
        i = int(start * sr)
        if i >= len(y):
            continue
        end = min(i + n, len(y))
        y[i:end] += tone[: end - i]
    return 0.5 * y / np.max(np.abs(y))


from guitarfx.audio_source import load_wav


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", help="input wav (mono/stereo). Default: synthetic guitar")
    ap.add_argument("--sr", type=int, default=48000)
    ap.add_argument("--block", type=int, default=128)
    ap.add_argument("--presets", default="presets.json")
    ap.add_argument("--report", action="store_true", help="write reports/offline_*.md")
    args = ap.parse_args()

    sr, x = load_wav(args.wav) if args.wav else (args.sr, synth_guitar(args.sr))
    block = args.block
    x = np.pad(x, (0, (-len(x)) % block))
    os.makedirs("out", exist_ok=True)
    wavfile.write("out/input.wav", sr, (x * 32767).astype(np.int16))

    chain = Chain(sr, block, PresetStore(args.presets))
    budget_ms = block / sr * 1000
    print(f"sr={sr} block={block} -> budget per block = {budget_ms:.2f} ms\n")
    print(f"{'preset':<10}{'mean ms':>9}{'p99 ms':>9}{'max ms':>9}{'load %':>8}{'peak':>7}")
    rows = []
    for name in chain.store.names():
        chain.load_now(name)                    # fresh state for every preset
        out, times = np.empty_like(x), []
        for i in range(0, len(x), block):
            t0 = time.perf_counter()
            out[i:i + block] = chain.process(x[i:i + block])
            times.append((time.perf_counter() - t0) * 1000)
        t = np.array(times)
        r = {"preset": name, "mean": t.mean(), "p99": np.percentile(t, 99), "max": t.max(),
             "load": t.mean() / budget_ms * 100, "peak": np.max(np.abs(out))}
        rows.append(r)
        wavfile.write(f"out/{name}.wav", sr, (np.clip(out, -1, 1) * 32767).astype(np.int16))
        print(f"{name:<10}{r['mean']:>9.3f}{r['p99']:>9.3f}{r['max']:>9.3f}{r['load']:>8.1f}{r['peak']:>7.2f}")
    print("\nListen to out/*.wav. 'load %' must stay well below 100 (aim < 30) "
          "and max ms below the budget, otherwise the real device will glitch.")
    if args.report:
        meta = {"sample_rate": sr, "block": block, "budget_ms": round(budget_ms, 3)}
        print("report:", write_report("offline", meta, presets=rows))


if __name__ == "__main__":
    main()
