"""Loopback latency test (needs hardware): connect the audio interface's OUTPUT
to its INPUT with a cable (turn the volume down!). Plays a noise burst and finds
when it comes back. Round trip = DAC + ADC + buffers = the pedal's input->output
latency floor. Writes reports/loopback_*.md. Target for the course: < 10 ms."""
import argparse

import numpy as np

from guitarfx.report import write_report


def make_signal(sr, seconds=1.5):
    rng = np.random.default_rng(1)
    sig = np.zeros(int(sr * seconds))
    burst = rng.uniform(-0.5, 0.5, int(sr * 0.05))
    sig[int(sr * 0.3):int(sr * 0.3) + len(burst)] = burst
    return sig, int(sr * 0.3)


def estimate_delay(played, recorded, sr):
    """Cross-correlate; returns (delay in samples, delay in ms)."""
    nfft = 1 << int(np.ceil(np.log2(len(played) + len(recorded))))
    corr = np.fft.irfft(np.fft.rfft(recorded, nfft) * np.conj(np.fft.rfft(played, nfft)), nfft)
    lag = int(np.argmax(np.abs(corr[:len(recorded)])))
    return lag, lag / sr * 1000.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sr", type=int, default=48000)
    ap.add_argument("--block", type=int, default=128)
    ap.add_argument("--device", default=None)
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    import sounddevice as sd
    device = int(args.device) if args.device and args.device.isdigit() else args.device

    sig, _ = make_signal(args.sr)
    results = []
    for i in range(args.runs):
        rec = sd.playrec(sig[:, None], samplerate=args.sr, channels=1, blocksize=args.block,
                         latency="low", device=device, dtype="float32")
        sd.wait()
        if np.max(np.abs(rec)) < 0.01:
            raise SystemExit("Nothing recorded: check the loopback cable and the input level.")
        lag, ms = estimate_delay(sig, rec[:, 0].astype(np.float64), args.sr)
        results.append(ms)
        print(f"run {i+1}: {ms:.2f} ms ({lag} samples)")
    r = np.array(results)
    verdict = "PASS" if r.mean() < 10 else "NOT YET (<10 ms target)"
    notes = [f"## Loopback round trip\n\n- runs: {len(r)}\n- mean **{r.mean():.2f} ms**, min {r.min():.2f}, max {r.max():.2f}\n"
             f"- target < 10 ms: **{verdict}**\n- Measures the audio path (DAC + ADC + buffers); effect processing time is in the live report."]
    print("report:", write_report("loopback", {"sample_rate": args.sr, "block": args.block,
                                               "device": args.device or "default"}, notes=notes))


if __name__ == "__main__":
    main()
