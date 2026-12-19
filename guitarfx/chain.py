"""Effect chain running in the audio thread.

All changes arrive through a queue (post) and are applied at the start of the
next block (_drain), so the audio thread is the only one that mutates the
chain: no locks inside the callback. Preset switches are crossfaded.
"""
import queue
import threading
import time

import numpy as np

from . import effects as fx


class Chain:
    def __init__(self, sr, block, store, fade_ms=30.0):
        self.sr, self.block, self.store = sr, block, store
        self.q = queue.SimpleQueue()
        self._lat_cap = 2000
        self._lat_buf = np.zeros(self._lat_cap)
        self._lat_n = 0
        self.bypass = False
        self.volume = 1.0
        self._bp, self._vol = 0.0, 1.0                   # smoothed values
        self._old, self._fade_pos = None, 0
        self._fade_len = max(int(sr * fade_ms / 1000.0), 1)
        self.load_now(store.names()[0])

    # ---- building -------------------------------------------------------
    def build(self, specs):
        slots = []
        for s in specs:
            s = dict(s)
            kind = s.pop("type")
            on = bool(s.pop("enabled", True))
            slots.append([fx.REGISTRY[kind](self.sr, self.block, **s), on])
        return slots

    def load_now(self, name):
        """Immediate load, no crossfade (offline tests / startup only)."""
        self.slots, self.name = self.build(self.store.presets[name]), name
        self._old = None

    # ---- control side (any thread) ---------------------------------------
    def post(self, kind, *args):
        self.q.put((kind, args, time.perf_counter()))

    def snapshot(self, timeout=2.0):
        """Control thread only: capture after all earlier queued edits, never write disk in audio."""
        ready, result = threading.Event(), []
        self.post("snapshot", ready, result)
        if not ready.wait(timeout):
            raise ValueError("Audio chưa chạy hoặc không phản hồi; preset chưa được lưu.")
        return result[0]

    def state(self):
        slots = self.slots
        return {
            "preset": self.name, "bypass": self.bypass, "volume": round(self.volume, 2),
            "slots": [{
                "type": e.TYPE, "enabled": on,
                "params": {k: {"value": round(getattr(e, k), 4), "min": lo, "max": hi, "step": st}
                           for k, (lo, hi, st) in e.PARAMS.items()},
            } for e, on in slots],
        }

    def to_specs(self):
        return [{"type": e.TYPE, "enabled": on, **{k: round(v, 4) for k, v in e.get_params().items()}}
                for e, on in self.slots]

    # ---- audio side -------------------------------------------------------
    def get_ctl_lat(self):
        n = self._lat_n
        return self._lat_buf[:n].tolist() if n < self._lat_cap else self._lat_buf.tolist()

    def _drain(self):
        for _ in range(64):
            try:
                kind, args, t0 = self.q.get_nowait()
            except queue.Empty:
                return
            self._apply(kind, args)
            self._lat_buf[self._lat_n % self._lat_cap] = (time.perf_counter() - t0) * 1000.0
            self._lat_n += 1

    def _apply(self, kind, args):
        if kind == "snapshot":
            ready, result = args
            result.append((self.name, self.to_specs()))
            ready.set()
        elif kind == "swap":
            name, slots = args
            self._old, self._fade_pos = self.slots, 0
            self.slots, self.name = slots, name
        elif kind == "rename":
            self.name = args[0]
        elif kind == "slot_add":
            self.slots.append(args[0])
        elif kind == "slot_remove":
            if 0 <= args[0] < len(self.slots):
                self.slots.pop(args[0])
        elif kind == "slot_move":
            i, d = args
            j = i + d
            if 0 <= i < len(self.slots) and 0 <= j < len(self.slots):
                self.slots[i], self.slots[j] = self.slots[j], self.slots[i]
        elif kind == "nudge":
            i, pname, steps = args
            if 0 <= i < len(self.slots) and pname in self.slots[i][0].PARAMS:
                self.slots[i][0].nudge(pname, steps)
        elif kind == "toggle":
            if 0 <= args[0] < len(self.slots):
                self.slots[args[0]][1] = not self.slots[args[0]][1]
        elif kind == "bypass":
            self.bypass = not self.bypass
        elif kind == "volume":
            self.volume = min(max(self.volume + args[0] * 0.05, 0.0), 1.5)

    @staticmethod
    def _run(slots, x):
        for eff, on in slots:
            if on:
                x = eff.process(x)
        return x

    def process(self, x):
        self._drain()
        n = len(x)
        y = self._run(self.slots, x)
        if self._old is not None:                        # crossfade old -> new preset
            old = self._run(self._old, x)
            a = np.clip((self._fade_pos + np.arange(1, n + 1)) / self._fade_len, 0.0, 1.0)
            y = a * y + (1.0 - a) * old
            self._fade_pos += n
            if self._fade_pos >= self._fade_len:
                self._old = None
        bp = np.linspace(self._bp, 1.0 if self.bypass else 0.0, n + 1)[1:]   # click-free bypass
        self._bp = bp[-1]
        y = bp * x + (1.0 - bp) * y
        g = np.linspace(self._vol, self.volume, n + 1)[1:]                    # click-free volume
        self._vol = g[-1]
        return y * g
