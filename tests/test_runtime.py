import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from guitarfx.audio_source import LoopSource, load_wav, prepare_wav
from guitarfx.chain import Chain
from guitarfx.controller import Controller
from guitarfx.report import Stats
from guitarfx.store import PresetStore
from gpio_inputs import MockPedal
from web_ui import start_web


def wav_bytes(data, sr=48000):
    out = io.BytesIO()
    wavfile.write(out, sr, data)
    return out.getvalue()


class RuntimeTests(unittest.TestCase):
    def test_ring_latest_and_lifetime(self):
        stats = Stats(cap=4, budget_ms=3)
        for i in range(6):
            stats.add(i)
        self.assertEqual(stats.values(2).tolist(), [4, 5])
        self.assertEqual(stats.values().tolist(), [2, 3, 4, 5])
        s = stats.summary(3)
        self.assertEqual(s['callbacks'], 6)
        self.assertEqual(s['window_callbacks'], 4)
        self.assertEqual(s['deadline_misses_total'], 2)
        self.assertEqual(s['lifetime_mean_ms'], 2.5)
        self.assertEqual(stats.values(0).tolist(), [])

    def test_wav_validation_and_unsigned_silence(self):
        sr, y = load_wav(io.BytesIO(wav_bytes(np.full(32, 128, dtype=np.uint8))))
        np.testing.assert_array_equal(y, 0)
        for data in (np.array([], dtype=np.int16), np.array([np.nan], dtype=np.float32),
                     np.array([np.inf], dtype=np.float32), np.zeros((30, 3), dtype=np.int16)):
            with self.assertRaises(ValueError):
                load_wav(io.BytesIO(wav_bytes(data)))
        with self.assertRaises(ValueError):
            load_wav(io.BytesIO(b'broken wav'))
        with self.assertRaises(ValueError):
            load_wav(io.BytesIO(wav_bytes(np.zeros(8000*181, dtype=np.int16), 8000)))
        with self.assertRaises(ValueError):
            load_wav(io.BytesIO(wav_bytes(np.zeros(20, dtype=np.int16), 1000)))

    def test_resample_normalization_and_seams(self):
        raw = wav_bytes(np.full((4410, 2), .25, dtype=np.float32), 44100)
        y = prepare_wav(io.BytesIO(raw), 48000, 128, normalize=False)
        self.assertEqual(len(y), 4800)
        self.assertEqual(y[0], 0)
        self.assertEqual(y[-1], 0)
        self.assertAlmostEqual(float(np.mean(y[1000:3000])), .25, places=3)

    def test_source_switch_and_repeat(self):
        source = LoopSource(48000, 128)
        source.submit(np.ones(128)*.3, 'one.wav')
        for _ in range(20):
            out = source.next_block(128)
        np.testing.assert_allclose(out, .3)
        source.submit(np.ones(128)*-.3, 'two.wav')
        first = source.next_block(128)
        self.assertLess(abs(first[0]-.3), .001)
        for _ in range(20):
            out = source.next_block(128)
        np.testing.assert_allclose(out, -.3)
        self.assertEqual(source.name, 'two.wav')
        self.assertEqual(len(source.next_block(400)), 400)

    def test_save_after_switch_and_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'presets.json'
            path.write_text(json.dumps({'clean': [], 'lead': [{'type':'distortion','drive':4}]}))
            chain = Chain(48000, 128, PresetStore(str(path)))
            ctl = Controller(chain)
            ctl.handle('preset_select', name='lead')
            chain.post('nudge', 0, 'drive', 2)
            errors = []
            def save():
                try:
                    ctl.handle('preset_save')
                except Exception as exc:
                    errors.append(exc)
            worker = threading.Thread(target=save)
            worker.start()
            # Wait until swap, edit, and snapshot are all queued (no running audio yet).
            deadline = time.monotonic() + 1
            while chain.q.qsize() < 3 and time.monotonic() < deadline:
                time.sleep(.001)
            chain.process(np.zeros(128))
            worker.join(3)
            self.assertFalse(worker.is_alive())
            self.assertFalse(errors)
            saved = json.loads(path.read_text())
            self.assertEqual(saved['clean'], [])
            self.assertEqual(saved['lead'][0]['drive'], 5)
            with self.assertRaises(ValueError):
                chain.snapshot(timeout=.01)

    def test_mock_button_encoder_and_debounce(self):
        calls = []
        class Capture:
            def handle(self, event, **kw): calls.append((event, kw))
        pedal = MockPedal(Capture())
        try:
            for event in ('preset_next', 'preset_prev', 'bypass_toggle'):
                pedal.handle(event)
            for ident in (1, 2):
                pedal.handle('encoder_press', id=ident)
                for delta in (-1, 1):
                    pedal.handle('encoder_rotate', id=ident, delta=delta)
                    self.assertEqual(calls[-1], ('encoder_rotate', {'id':ident, 'delta':delta}))
            self.assertEqual(len(calls), 9)
            # A second edge immediately after a press is filtered by gpiozero debounce.
            pin = pedal.factory.pin(6)
            pin.drive_low()
            count = len(calls)
            pin.drive_high()
            pin.drive_low()
            self.assertEqual(len(calls), count)
        finally:
            pedal.close()

    def test_http_upload_and_mock_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'presets.json'
            path.write_text('{"clean": [], "other": []}')
            ctl=Controller(Chain(48000,128,PresetStore(str(path))))
            source=LoopSource(48000,128)
            pedal=MockPedal(ctl)
            server=start_web(ctl,0,host='127.0.0.1',source=source,pedal=pedal)
            base=f'http://127.0.0.1:{server.server_port}'
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def post(url, data, **headers):
                return opener.open(urllib.request.Request(base+url,data=data,headers=headers),timeout=5)
            try:
                with post('/api/audio/upload',wav_bytes(np.zeros(4800,dtype=np.int16)), **{'X-Filename':'test.wav'}) as r:
                    self.assertEqual(r.status,202)
                source.next_block(128)
                with opener.open(base+'/api/state') as r:
                    self.assertEqual(json.load(r)['audio_source']['name'],'test.wav')
                with post('/api/event/preset_next',b'{}') as r:
                    self.assertEqual(r.status,200)
                self.assertEqual(ctl.current,'other')
                self.assertEqual(pedal.events,1)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    post('/api/audio/upload',b'not a wav',**{'X-Filename':'bad.wav'})
                self.assertEqual(err.exception.code,400)
                err.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                pedal.close()
