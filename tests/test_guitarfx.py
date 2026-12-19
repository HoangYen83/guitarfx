import json
import os
import tempfile
import threading
import time
import unittest

import numpy as np

from guitarfx import effects as fx
from guitarfx.chain import Chain
from guitarfx.controller import Controller
from guitarfx.store import PresetStore


class TestEffectsAndChain(unittest.TestCase):
    SR = 48000
    BLOCK = 128

    def _make_store(self, tmpdir):
        path = os.path.join(tmpdir, "presets.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "clean": [],
                "lead": [
                    {"type": "distortion", "drive": 10.0, "tone": 3000.0, "level": 0.5},
                    {"type": "delay", "time_ms": 200.0, "feedback": 0.3, "mix": 0.4},
                ],
            }, f)
        return PresetStore(path), path

    def test_all_effects_finite_output(self):
        rng = np.random.default_rng(0)
        x = rng.uniform(-0.5, 0.5, self.BLOCK)
        for kind, cls in fx.REGISTRY.items():
            eff = cls(self.SR, self.BLOCK)
            y = eff.process(x)
            self.assertEqual(y.shape, (self.BLOCK,), kind)
            self.assertTrue(np.all(np.isfinite(y)), kind)

    def test_delay_smooth_time_change(self):
        d = fx.Delay(self.SR, self.BLOCK, time_ms=200.0, feedback=0.5, mix=1.0)
        # Prime buffer with a smooth sine wave
        t = np.arange(self.SR // 2) / self.SR
        sig = 0.5 * np.sin(2 * np.pi * 220.0 * t)
        for i in range(0, len(sig) - self.BLOCK, self.BLOCK):
            d.process(sig[i:i + self.BLOCK])
        # Change delay time while running; output must remain bounded and smooth
        d.set_param("time_ms", 250.0)
        y = d.process(np.zeros(self.BLOCK))
        self.assertTrue(np.all(np.isfinite(y)))
        self.assertLess(np.max(np.abs(y)), 1.0)

    def test_chorus_rejects_large_block(self):
        with self.assertRaises(ValueError):
            fx.Chorus(self.SR, 512)

    def test_chain_crossfade_bypass_and_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, _ = self._make_store(tmp)
            chain = Chain(self.SR, self.BLOCK, store)
            ctl = Controller(chain)
            x = np.ones(self.BLOCK) * 0.2

            ctl.handle("preset_select", name="lead")
            y = chain.process(x)
            self.assertEqual(chain.name, "lead")
            self.assertEqual(len(chain.slots), 2)
            self.assertTrue(np.all(np.isfinite(y)))

            # Add, move, and remove slot via controller
            ctl.handle("slot_add", kind="reverb")
            chain.process(x)
            self.assertEqual([e.TYPE for e, _ in chain.slots], ["distortion", "delay", "reverb"])

            ctl.handle("slot_move", slot=2, delta=-1)
            chain.process(x)
            self.assertEqual([e.TYPE for e, _ in chain.slots], ["distortion", "reverb", "delay"])

            ctl.handle("slot_remove", slot=1)
            chain.process(x)
            self.assertEqual([e.TYPE for e, _ in chain.slots], ["distortion", "delay"])

            # Control latency snapshot and bypass smoothing
            ctl.handle("bypass_toggle")
            y_bp = chain.process(x)
            self.assertTrue(chain.bypass)
            self.assertTrue(np.all(np.isfinite(y_bp)))
            self.assertGreater(len(chain.get_ctl_lat()), 0)

    def test_preset_store_crud_and_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, path = self._make_store(tmp)
            chain = Chain(self.SR, self.BLOCK, store)
            ctl = Controller(chain)

            # Save waits for an audio-thread snapshot; process one block after it queues.
            def tick():
                deadline = time.monotonic() + 1
                while chain.q.empty() and time.monotonic() < deadline:
                    time.sleep(.001)
                chain.process(np.zeros(self.BLOCK))
            worker = threading.Thread(target=tick)
            worker.start()
            ctl.handle("preset_save_as", name="rock")
            worker.join()
            chain.process(np.zeros(self.BLOCK))
            self.assertEqual(chain.name, "rock")
            self.assertIn("rock", store.names())

            ctl.handle("preset_rename", name="metal")
            chain.process(np.zeros(self.BLOCK))
            self.assertEqual(chain.name, "metal")
            self.assertIn("metal", store.names())
            self.assertNotIn("rock", store.names())

            ctl.handle("preset_delete")
            chain.process(np.zeros(self.BLOCK))
            self.assertNotIn("metal", store.names())
            self.assertTrue(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
