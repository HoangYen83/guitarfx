"""Proof pieces for the < 10 ms target that do not need audio hardware.

1. DSP algorithmic latency is 0 samples: an impulse at sample 0 appears at output
   sample 0 for every preset and for every single effect.
2. LatencyMeter turns PortAudio timestamps into the end-to-end figure correctly.
3. The callback budget at the default block (128 @ 48 kHz) holds the heaviest preset with margin.
"""
import time
import types
import unittest
from pathlib import Path

import numpy as np

from guitarfx import effects as fx
from guitarfx.chain import Chain
from guitarfx.report import LatencyMeter
from guitarfx.store import PresetStore

ROOT = Path(__file__).resolve().parents[1]
SR, BLOCK = 48000, 128


def impulse():
    x = np.zeros(BLOCK)
    x[0] = 0.5
    return x


def tinfo(now, dac, adc=0.0):
    return types.SimpleNamespace(currentTime=now, outputBufferDacTime=dac, inputBufferAdcTime=adc)


class DspLatency(unittest.TestCase):
    def test_every_effect_responds_in_same_sample(self):
        for kind, cls in fx.REGISTRY.items():
            y = cls(SR, BLOCK).process(impulse())
            self.assertGreater(abs(y[0]), 1e-3, kind)

    def test_every_preset_responds_in_same_sample(self):
        chain = Chain(SR, BLOCK, PresetStore(str(ROOT / "presets.json")))
        for name in chain.store.names():
            chain.load_now(name)
            y = chain.process(impulse())
            self.assertGreater(abs(y[0]), 1e-3, name)


class Meter(unittest.TestCase):
    def test_virtual_adc_adds_one_block(self):
        m = LatencyMeter(SR)
        for i in range(100):
            m.add(tinfo(10 + i, 10 + i + 0.004), BLOCK, duplex=False)
        s = m.summary()
        self.assertAlmostEqual(s["out_mean_ms"], 4.0, places=6)
        self.assertAlmostEqual(s["e2e_max_ms"], 4.0 + BLOCK / SR * 1000, places=6)
        self.assertTrue(s["pass"])
        self.assertIn("PASS", m.markdown(BLOCK, deadline_misses=0, xruns=0))
        self.assertIn("FAIL", m.markdown(BLOCK, deadline_misses=1, xruns=0))

    def test_duplex_uses_adc_timestamp(self):
        m = LatencyMeter(SR)
        m.add(tinfo(5.0, 5.004, adc=4.993), BLOCK, duplex=True)
        self.assertAlmostEqual(m.summary()["e2e_max_ms"], 11.0, places=6)
        self.assertFalse(m.summary()["pass"])

    def test_missing_timestamps_are_not_counted_as_pass(self):
        m = LatencyMeter(SR)
        m.add(tinfo(0.0, 0.0), BLOCK, duplex=False)
        self.assertEqual(m.summary(), {"valid": 0, "invalid": 1})
        self.assertIn("not proven", m.markdown(BLOCK, 0, 0))


class Budget(unittest.TestCase):
    def test_heaviest_preset_well_inside_block_budget(self):
        chain = Chain(SR, BLOCK, PresetStore(str(ROOT / "presets.json")))
        chain.load_now("ambient")
        x = np.random.default_rng(0).uniform(-.3, .3, BLOCK)
        times = []
        for _ in range(500):
            t0 = time.perf_counter()
            chain.process(x)
            times.append((time.perf_counter() - t0) * 1000)
        self.assertLess(np.percentile(times, 99), BLOCK / SR * 1000 * 0.8)


if __name__ == "__main__":
    unittest.main()
