"""Optional hardware integration test. Run from project root with no other audio stream.
Uses a temporary preset store, so user presets are never changed.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def main():
    root = Path(__file__).resolve().parents[1]
    report_dir = root/'reports'/'web_integration'
    report_dir.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = 'http://127.0.0.1:18000'
    with tempfile.TemporaryDirectory(prefix='guitarfx-web-') as tmp:
        presets = Path(tmp)/'presets.json'
        presets.write_bytes((root/'presets.json').read_bytes())
        with (report_dir/'latest.log').open('w') as log:
            proc = subprocess.Popen([
                sys.executable, str(root/'realtime.py'), '--file-mode', '--gpio', 'mock',
                '--preset', 'lead', '--block', '128', '--web', '18000', '--seconds', '15',
                '--presets', str(presets), '--report-dir', str(report_dir), '--label', 'web-integration'
            ], cwd=root, stdout=log, stderr=subprocess.STDOUT)
            def state():
                with opener.open(base+'/api/state', timeout=2) as response:
                    return json.load(response)
            def post(path, data, headers=None):
                req = urllib.request.Request(base+path, data=data, headers=headers or {})
                with opener.open(req, timeout=5) as response:
                    return response.status, json.load(response)
            def event(event_name, **kw):
                return post('/api/event/'+event_name,json.dumps(kw).encode(),{'Content-Type':'application/json'})
            def wait_for(predicate, seconds=5):
                deadline=time.monotonic()+seconds
                while time.monotonic()<deadline:
                    if proc.poll() is not None:
                        raise RuntimeError('Engine exited; see '+str(report_dir/'latest.log'))
                    try:
                        s=state()
                    except (urllib.error.URLError, TimeoutError):
                        time.sleep(.05)
                        continue
                    if predicate(s):
                        return s
                    time.sleep(.05)
                raise TimeoutError('State did not become ready')
            try:
                wait_for(lambda s:s['stats']['callbacks']>0,seconds=10)
                raw=(root/'out'/'input.wav').read_bytes()
                assert post('/api/audio/upload',raw,{'X-Filename':'first.wav'})[0]==202
                wait_for(lambda s:s['audio_source']['generation']==1)
                event('encoder_rotate',id=1,delta=1)
                event('preset_save_as',name='web-smoke')
                saved=json.loads(presets.read_text())
                assert saved['web-smoke'][0]['type']=='distortion'
                # Save immediately after a queued preset switch.
                event('preset_select',name='ambient')
                event('preset_save')
                assert [s['type'] for s in json.loads(presets.read_text())['ambient']]==['chorus','delay','reverb']
                event('preset_next')
                event('bypass_toggle')
                event('bypass_toggle')
                assert post('/api/audio/upload',raw,{'X-Filename':'second.wav'})[0]==202
                wait_for(lambda s:s['audio_source']['generation']==2)
                try:
                    post('/api/audio/upload',b'broken',{'X-Filename':'broken.wav'})
                    raise AssertionError('Invalid WAV accepted')
                except urllib.error.HTTPError as exc:
                    assert exc.code==400
                    exc.close()
                s=state()
                assert s['audio_source']['name']=='second.wav'
                assert s['mock_events']>=4
                assert s['stats']['callbacks']>0
                code=proc.wait(timeout=30)
                assert code==0, 'Engine failed; see latest.log'
                print('PASS: real stream + WAV upload/switch + mock controls + synchronized preset save + invalid file rejection')
                print('Reports:',report_dir)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


if __name__=='__main__':
    main()
