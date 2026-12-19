"""Block-based guitar effects (numpy/scipy).

Every effect keeps its own state between calls, so process() can be fed
consecutive blocks exactly the way an audio callback does. Delay lengths are
kept >= the block size, which lets the ring-buffer feedback loops be vectorised
(no per-sample Python loop).

Each effect declares PARAMS = {name: (min, max, step)}. The UI, the rotary
encoders and the preset files all use this one description.
"""
import numpy as np
from scipy.signal import lfilter


def _lowpass(fc, sr):
    """One-pole low-pass coefficients (b, a) for lfilter."""
    a = np.exp(-2.0 * np.pi * fc / sr)
    return np.array([1.0 - a]), np.array([1.0, -a])


class Effect:
    TYPE = ""
    PARAMS = {}      # name -> (min, max, step)
    DEFAULTS = {}

    def __init__(self, sr, block, **kw):
        self.sr, self.block = sr, block
        unknown = set(kw) - set(self.PARAMS)
        if unknown:
            raise ValueError(f"{self.TYPE}: unknown parameter(s) {sorted(unknown)}")
        for k, (lo, hi, _) in self.PARAMS.items():
            setattr(self, k, min(max(float(kw.get(k, self.DEFAULTS[k])), lo), hi))
        self._setup()
        self._update()

    def _setup(self):
        pass

    def _update(self):
        """Recompute values derived from the parameters."""

    def get_params(self):
        return {k: getattr(self, k) for k in self.PARAMS}

    def set_param(self, name, value):
        lo, hi, step = self.PARAMS[name]
        value = min(max(value, lo), hi)
        setattr(self, name, round(round(value / step) * step, 6))
        self._update()

    def nudge(self, name, steps):
        self.set_param(name, getattr(self, name) + steps * self.PARAMS[name][2])

    def process(self, x):
        raise NotImplementedError


class Distortion(Effect):
    """Soft clipping (tanh) followed by a tone (low-pass) control."""
    TYPE = "distortion"
    PARAMS = {"drive": (1.0, 30.0, 0.5), "tone": (500.0, 8000.0, 100.0), "level": (0.0, 1.0, 0.05)}
    DEFAULTS = {"drive": 8.0, "tone": 3000.0, "level": 0.5}

    def _setup(self):
        self.zi = np.zeros(1)

    def _update(self):
        self.coef = _lowpass(self.tone, self.sr)       # one reference -> safe to swap

    def process(self, x):
        b, a = self.coef
        y = np.tanh(self.drive * x)
        y, self.zi = lfilter(b, a, y, zi=self.zi)
        return y * self.level


class Delay(Effect):
    """Echo with feedback, delay time adjustable up to 1 s."""
    TYPE = "delay"
    PARAMS = {"time_ms": (20.0, 1000.0, 10.0), "feedback": (0.0, 0.95, 0.05), "mix": (0.0, 1.0, 0.05)}
    DEFAULTS = {"time_ms": 350.0, "feedback": 0.4, "mix": 0.35}

    def _setup(self):
        self.n = int(self.sr * 1.0) + self.block + 2
        self.buf = np.zeros(self.n)
        self.w = 0
        self._d = None

    def _update(self):
        self.d = max(int(self.sr * self.time_ms / 1000.0), self.block + 1)
        if self._d is None:
            self._d = float(self.d)

    def process(self, x):
        m = len(x)
        t = np.arange(m)
        wi = (self.w + t) % self.n
        if self._d == self.d:
            wet = self.buf[(self.w + t - self.d) % self.n]   # d > block: only older samples
        else:
            # Slew delay length smoothly (~40 ms per 10 ms step) to avoid clicks when tuning time_ms
            step = max(0.25 * m, 1.0)
            nxt = self._d + np.clip(self.d - self._d, -step, step)
            d_arr = np.linspace(self._d, nxt, m + 1)[1:]
            pos = (self.w + t) - d_arr
            i0 = np.floor(pos).astype(np.int64)
            frac = pos - i0
            wet = self.buf[i0 % self.n] * (1.0 - frac) + self.buf[(i0 + 1) % self.n] * frac
            self._d = float(self.d) if abs(self.d - nxt) < 1e-3 else float(nxt)
        self.buf[wi] = x + self.feedback * wet
        self.w = (self.w + m) % self.n
        return (1.0 - self.mix) * x + self.mix * wet


class Chorus(Effect):
    """Short delay whose length is modulated by a sine LFO."""
    TYPE = "chorus"
    PARAMS = {"rate": (0.1, 5.0, 0.1), "depth_ms": (0.0, 6.0, 0.5), "mix": (0.0, 1.0, 0.05)}
    DEFAULTS = {"rate": 0.8, "depth_ms": 3.0, "mix": 0.5}
    BASE_MS = 12.0

    def _setup(self):
        self.base = self.BASE_MS * self.sr / 1000.0
        if self.base - self.PARAMS["depth_ms"][1] * self.sr / 1000.0 <= self.block:
            raise ValueError("block size too large for chorus (use block <= 256 at 48 kHz)")
        self.n = int(self.sr * 0.05) + self.block
        self.buf = np.zeros(self.n)
        self.w = 0
        self.phase = 0.0

    def _update(self):
        self.depth = self.depth_ms * self.sr / 1000.0

    def process(self, x):
        m = len(x)
        t = np.arange(m)
        self.buf[(self.w + t) % self.n] = x
        lfo = np.sin(self.phase + 2.0 * np.pi * self.rate * t / self.sr)
        self.phase = (self.phase + 2.0 * np.pi * self.rate * m / self.sr) % (2.0 * np.pi)
        pos = (self.w + t) - (self.base + self.depth * lfo)
        i0 = np.floor(pos).astype(np.int64)
        frac = pos - i0
        wet = self.buf[i0 % self.n] * (1.0 - frac) + self.buf[(i0 + 1) % self.n] * frac
        self.w = (self.w + m) % self.n
        return (1.0 - self.mix) * x + self.mix * wet


class _Comb:
    def __init__(self, d, g):
        self.d, self.g = d, g
        self.buf = np.zeros(d)
        self.w = 0

    def process(self, x):
        idx = (self.w + np.arange(len(x))) % self.d
        y = x + self.g * self.buf[idx]           # y[n] = x[n] + g*y[n-d]
        self.buf[idx] = y
        self.w = (self.w + len(x)) % self.d
        return y


class _Allpass:
    def __init__(self, d, g):
        self.d, self.g = d, g
        self.buf = np.zeros(d)
        self.w = 0

    def process(self, x):
        idx = (self.w + np.arange(len(x))) % self.d
        vd = self.buf[idx]
        v = x + self.g * vd                      # Schroeder all-pass
        self.buf[idx] = v
        self.w = (self.w + len(x)) % self.d
        return -self.g * v + vd


class Reverb(Effect):
    """Schroeder-style reverb: parallel combs -> series all-passes -> damping."""
    TYPE = "reverb"
    PARAMS = {"room": (0.3, 0.95, 0.05), "damp": (1000.0, 8000.0, 100.0), "mix": (0.0, 1.0, 0.05)}
    DEFAULTS = {"room": 0.8, "damp": 4000.0, "mix": 0.25}
    COMBS = (1116, 1188, 1277, 1356)
    ALLPASS = (556, 441)

    def _setup(self):
        k = self.sr / 44100.0
        self.combs = [_Comb(max(int(d * k), self.block), 0.0) for d in self.COMBS]
        self.aps = [_Allpass(max(int(d * k), self.block), 0.5) for d in self.ALLPASS]
        self.zi = np.zeros(1)

    def _update(self):
        for c in self.combs:
            c.g = self.room
        self.gain = (1.0 - self.room) * 2.0      # keep tail level sane as room grows
        self.coef = _lowpass(self.damp, self.sr)

    def process(self, x):
        wet = sum(c.process(x) for c in self.combs) * 0.25
        for ap in self.aps:
            wet = ap.process(wet)
        b, a = self.coef
        wet, self.zi = lfilter(b, a, wet * self.gain, zi=self.zi)
        return (1.0 - self.mix) * x + self.mix * wet


REGISTRY = {c.TYPE: c for c in (Distortion, Delay, Chorus, Reverb)}
