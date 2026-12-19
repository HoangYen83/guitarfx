"""Validated WAV decoding outside the callback; bounded, replaceable loop source."""
import io
import math
import queue
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_SECONDS = 180


def load_wav(source, normalize=True):
    if isinstance(source, (str, Path)) and Path(source).stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("WAV tối đa 32 MiB.")
    try:
        sr, raw = wavfile.read(source)
    except (ValueError, OSError, EOFError) as exc:
        raise ValueError("Không đọc được WAV PCM/float hợp lệ.") from exc
    if not 8000 <= sr <= 192000:
        raise ValueError("Sample rate WAV phải từ 8.000 đến 192.000 Hz.")
    if raw.ndim not in (1, 2) or (raw.ndim == 2 and raw.shape[1] not in (1, 2)):
        raise ValueError("Chỉ hỗ trợ WAV mono hoặc stereo.")
    if not len(raw) or len(raw) / sr > MAX_SECONDS:
        raise ValueError("WAV phải có âm thanh và dài tối đa 180 giây.")
    if raw.dtype == np.uint8:
        data = (raw.astype(np.float64) - 128.0) / 128.0
    elif np.issubdtype(raw.dtype, np.signedinteger):
        data = raw.astype(np.float64) / (float(np.iinfo(raw.dtype).max) + 1)
    elif np.issubdtype(raw.dtype, np.floating):
        data = raw.astype(np.float64)
    else:
        raise ValueError("Định dạng mẫu WAV không hỗ trợ.")
    if not np.isfinite(data).all():
        raise ValueError("WAV chứa NaN/Inf.")
    if data.ndim == 2:
        data = data.mean(axis=1)
    if normalize:
        data = data / (np.max(np.abs(data)) or 1.0) * 0.5
    return sr, data


def prepare_wav(source, target_sr, min_len, normalize=True):
    sr, data = load_wav(source, normalize)
    if sr != target_sr:
        g = math.gcd(target_sr, sr)
        data = resample_poly(data, target_sr // g, sr // g)
    if not np.isfinite(data).all():
        raise ValueError("Không chuyển đổi được dữ liệu WAV.")
    if len(data) < min_len:
        data = np.pad(data, (0, min_len - len(data)))
    # Fade both ends to zero: no abrupt jump at the loop seam.
    fade = min(int(target_sr * .005), len(data) // 2)
    if fade:
        ramp = np.linspace(0, 1, fade)
        data[:fade] *= ramp
        data[-fade:] *= ramp[::-1]
    return np.ascontiguousarray(data, dtype=np.float64)


class LoopSource:
    def __init__(self, sr, block, normalize=True):
        self.sr, self.block, self.normalize = sr, block, normalize
        self.data, self.pos = np.zeros(block), 0
        self.name = "Chưa nạp WAV (im lặng)"
        self.pending = queue.Queue(maxsize=1)
        self.old = None
        self.fade_pos, self.fade_len = 0, max(1, int(sr * .03))
        self.generation = 0

    def submit(self, data, name):
        try:
            self.pending.put_nowait((data, name))
        except queue.Full as exc:
            raise ValueError("Đang chờ áp dụng WAV trước; thử lại sau.") from exc

    def upload(self, raw, name):
        if not raw or len(raw) > MAX_UPLOAD_BYTES:
            raise ValueError("WAV phải từ 1 byte đến 32 MiB.")
        if not name.lower().endswith('.wav'):
            raise ValueError("Chỉ hỗ trợ file .wav; hãy chuyển MP3/FLAC sang WAV trước.")
        data = prepare_wav(io.BytesIO(raw), self.sr, self.block, self.normalize)
        self.submit(data, Path(name).name[:120])

    @staticmethod
    def read(data, pos, frames):
        if pos + frames <= len(data):
            return data[pos:pos + frames], (pos + frames) % len(data)
        return data[(pos + np.arange(frames)) % len(data)], (pos + frames) % len(data)

    def next_block(self, frames):
        try:
            data, name = self.pending.get_nowait()
        except queue.Empty:
            pass
        else:
            self.old = (self.data, self.pos)
            self.data, self.name, self.pos, self.fade_pos = data, name, 0, 0
            self.generation += 1
        y, self.pos = self.read(self.data, self.pos, frames)
        if self.old is not None:
            old_data, old_pos = self.old
            old_y, old_pos = self.read(old_data, old_pos, frames)
            a = np.clip((self.fade_pos + np.arange(1, frames + 1)) / self.fade_len, 0, 1)
            y = old_y * (1-a) + y * a
            self.fade_pos += frames
            self.old = None if self.fade_pos >= self.fade_len else (old_data, old_pos)
        return y

    def state(self):
        return {"name": self.name, "seconds": round(len(self.data)/self.sr, 3),
                "sample_rate": self.sr, "generation": self.generation,
                "pending": not self.pending.empty(), "normalize": self.normalize,
                "max_mib": 32, "max_seconds": MAX_SECONDS}
