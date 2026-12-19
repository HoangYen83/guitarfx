"""Collect callback timings and write the latency & CPU report (Markdown)."""
import datetime
import os
import platform
from pathlib import Path

import numpy as np


class Stats:
    """Lock-free ring of callback durations (ms), written by the audio thread."""

    def __init__(self, cap=200_000, budget_ms=None):
        if cap <= 0:
            raise ValueError("cap must be positive")
        self.cap, self.dt, self.n, self.xruns = cap, np.zeros(cap), 0, 0
        self.budget_ms = budget_ms
        self.total_ms = self.lifetime_max = 0.0
        self.deadline_misses = 0
        self.status_counts = {}

    def add(self, ms, xrun=False):
        self.dt[self.n % self.cap] = ms
        self.n += 1
        self.xruns += bool(xrun)
        self.total_ms += ms
        self.lifetime_max = max(self.lifetime_max, ms)
        if self.budget_ms is not None and ms > self.budget_ms:
            self.deadline_misses += 1
        if xrun:
            key = str(xrun)
            self.status_counts[key] = self.status_counts.get(key, 0) + 1

    def values(self, last=None):
        n = self.n
        count = min(n, self.cap)
        if last is not None:
            count = min(count, max(0, last))
        return self.dt[np.arange(n - count, n) % self.cap].copy()

    def summary(self, budget_ms, last=None):
        v = self.values(last)
        if len(v) == 0:
            return {"callbacks": 0, "mean_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0,
                    "load_pct": 0.0, "xruns": self.xruns}
        return {"callbacks": int(self.n), "mean_ms": float(v.mean()),
                "p50_ms": float(np.percentile(v, 50)), "p95_ms": float(np.percentile(v, 95)),
                "p99_ms": float(np.percentile(v, 99)), "max_ms": float(v.max()),
                "load_pct": float(v.mean() / budget_ms * 100), "xruns": self.xruns,
                "window_callbacks": len(v), "deadline_misses_total": self.deadline_misses,
                "lifetime_mean_ms": self.total_ms / self.n,
                "lifetime_max_ms": self.lifetime_max,
                "status_counts": dict(self.status_counts)}


LATENCY_TARGET_MS = 10.0


class LatencyMeter:
    """Per-callback end-to-end latency from PortAudio/ALSA timestamps (audio thread writes).

    duplex (real ADC):   e2e = outputBufferDacTime - inputBufferAdcTime
    WAV / no ADC:        e2e = block/sr (time to capture one block, as a codec would)
                               + (outputBufferDacTime - currentTime) (measured output queue)
    DSP algorithmic delay is 0 samples (dry path, see tests), so it adds nothing here.
    """

    def __init__(self, sr, cap=200_000):
        self.sr = sr
        self.out = Stats(cap)
        self.e2e = Stats(cap)
        self.invalid = 0
        self.mode = None

    def add(self, time_info, frames, duplex):
        now = time_info.currentTime
        dac = time_info.outputBufferDacTime
        out_ms = (dac - now) * 1000.0
        if not now or not dac or not 0.0 <= out_ms < 1000.0:
            self.invalid += 1          # backend gave no usable timestamps
            return
        adc = time_info.inputBufferAdcTime if duplex else 0.0
        if duplex and adc and 0.0 < (dac - adc) * 1000.0 < 1000.0:
            e2e, self.mode = (dac - adc) * 1000.0, "measured ADC→DAC timestamps"
        else:
            e2e = frames / self.sr * 1000.0 + out_ms
            self.mode = "virtual ADC (1 block) + measured output queue"
        self.out.add(out_ms)
        self.e2e.add(e2e)

    def summary(self, last=None):
        if not self.e2e.n:
            return {"valid": 0, "invalid": self.invalid}
        e, o = self.e2e.summary(1.0, last), self.out.summary(1.0, last)
        return {"valid": self.e2e.n, "invalid": self.invalid, "mode": self.mode,
                "e2e_mean_ms": e["mean_ms"], "e2e_p99_ms": e["p99_ms"],
                "e2e_max_ms": e["lifetime_max_ms"], "out_mean_ms": o["mean_ms"],
                "out_max_ms": o["lifetime_max_ms"],
                "pass": e["lifetime_max_ms"] < LATENCY_TARGET_MS}

    def markdown(self, block, deadline_misses, xruns):
        s = self.summary()
        L = ["## End-to-end latency (target < 10 ms)", ""]
        if not s["valid"]:
            return "\n".join(L + [f"- Backend did not provide timestamps ({s['invalid']} callbacks); "
                                  "not proven. Use an ALSA hw device (`--device hw:...`)."])
        block_ms = block / self.sr * 1000.0
        ok = s["pass"] and not deadline_misses and not xruns
        L += [f"- method: {s['mode']}; {s['valid']} callbacks measured, {s['invalid']} without timestamps",
              f"- input capture (1 block): {block_ms:.3f} ms; DSP algorithmic delay: 0 samples",
              f"- output queue (DAC time − now): mean {s['out_mean_ms']:.3f} ms, max {s['out_max_ms']:.3f} ms",
              f"- **end-to-end: mean {s['e2e_mean_ms']:.3f} ms, p99 {s['e2e_p99_ms']:.3f} ms, "
              f"max {s['e2e_max_ms']:.3f} ms**",
              f"- every callback finished before its deadline: {'yes' if not deadline_misses else f'no ({deadline_misses} misses)'}; xruns: {xruns}",
              f"- verdict: **{'PASS' if ok else 'FAIL'}** (max e2e < 10 ms AND 0 deadline misses AND 0 xruns)"]
        return "\n".join(L)


def env_info():
    def read(path):
        try:
            return Path(path).read_text().strip().strip("\x00")
        except OSError:
            return "unavailable"
    return {"board_model": read("/proc/device-tree/model"),
            "cpu_governor": read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
            "platform": platform.platform(), "machine": platform.machine(),
            "python": platform.python_version(), "kernel": platform.release(),
            "preempt_rt": "PREEMPT_RT" in platform.version()}


def write_report(prefix, meta, summary=None, ctl_lat=None, presets=None, notes=None, out_dir="reports"):
    """meta: dict of settings. summary: Stats.summary(). presets: list of dict rows."""
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = os.path.join(out_dir, f"{prefix}_{stamp}.md")
    L = [f"# Latency & CPU report ({prefix})", f"_{datetime.datetime.now():%Y-%m-%d %H:%M:%S}_", "",
         "## Environment", ""]
    for k, v in {**env_info(), **meta}.items():
        L.append(f"- **{k}**: {v}")
    if summary:
        L += ["", "## Audio callback (live)", "", "| metric | value |", "|---|---|"]
        for k in ("callbacks", "mean_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms", "load_pct", "xruns", "window_callbacks", "deadline_misses_total",
                  "lifetime_mean_ms", "lifetime_max_ms", "status_counts"):
            if k in summary:
                v = summary[k]
                L.append(f"| {k} | {v:.3f} |" if isinstance(v, float) else f"| {k} | {v} |")
    if ctl_lat:
        a = np.array(ctl_lat)
        L += ["", "## Control event -> applied in audio thread (queue delay)", "",
              f"- events: {len(a)}, mean {a.mean():.3f} ms, max {a.max():.3f} ms",
              "- Not included: time for the web/GPIO input itself to reach the controller."]
    if presets:
        L += ["", "## CPU per preset (offline benchmark)", "",
              "| preset | mean ms | p99 ms | max ms | load % | peak |", "|---|---|---|---|---|---|"]
        for r in presets:
            L.append(f"| {r['preset']} | {r['mean']:.3f} | {r['p99']:.3f} | {r['max']:.3f} "
                     f"| {r['load']:.1f} | {r['peak']:.2f} |")
    for n in notes or []:
        L += ["", n]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return path
