"""Realtime DSP with live input or replaceable WAV source and virtual pedal."""
import argparse
import os
import select
import sys
import time

import numpy as np

from guitarfx.audio_source import LoopSource, prepare_wav
from guitarfx.chain import Chain
from guitarfx.controller import Controller
from guitarfx.report import LatencyMeter, Stats, write_report
from guitarfx.store import PresetStore
from web_ui import start_web

# Kept for existing callers/tests.
_load_loop_wav = prepare_wav


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--device', default=None)
    ap.add_argument('--sr', type=int, default=48000)
    ap.add_argument('--block', type=int, default=128, help='128 @48 kHz = 2.67 ms/block (target < 10 ms)')
    ap.add_argument('--latency', default='low', help="PortAudio suggested latency: low, high or seconds (e.g. 0.003)")
    ap.add_argument('--rt-prio', type=int, default=0, help='optional SCHED_FIFO priority for the audio thread (0 = off, unchanged)')
    ap.add_argument('--web', type=int, default=8000, help='0 = off')
    ap.add_argument('--gpio', choices=['off', 'mock', 'real'], default='off')
    ap.add_argument('--presets', default='presets.json')
    ap.add_argument('--preset', help='initial preset, e.g. ambient')
    ap.add_argument('--wav', help='initial WAV to loop')
    ap.add_argument('--file-mode', action='store_true', help='output only; wait for web upload in silence')
    ap.add_argument('--no-normalize', action='store_true', help='preserve original WAV level')
    ap.add_argument('--seconds', type=float, default=0, help='automatic test duration (0 = interactive)')
    ap.add_argument('--stress-controls', action='store_true', help='exercise presets/bypass/encoders every 2 s')
    ap.add_argument('--label', default='manual')
    ap.add_argument('--report-dir', default='reports')
    args = ap.parse_args()
    if not 8000 <= args.sr <= 192000 or not 0 < args.block < .006 * args.sr:
        ap.error('Cần sr 8000..192000 và 0 < block < 0.006 * sr (chorus).')
    if not np.isfinite(args.seconds) or args.seconds < 0:
        ap.error('--seconds phải hữu hạn và >= 0')
    if args.latency not in ('low', 'high'):
        try:
            args.latency = float(args.latency)
        except ValueError:
            ap.error('--latency phải là low, high hoặc số giây')
    if not 0 <= args.rt_prio <= 99:
        ap.error('--rt-prio phải từ 0 đến 99')

    import sounddevice as sd
    if args.list:
        print(sd.query_devices())
        print('Host APIs:', [h['name'] for h in sd.query_hostapis()])
        return
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    chain = Chain(args.sr, args.block, PresetStore(args.presets))
    if args.preset:
        if args.preset not in chain.store.names():
            ap.error('Preset không tồn tại')
        chain.load_now(args.preset)
    ctl = Controller(chain)
    budget = args.block / args.sr * 1000
    stats = Stats(budget_ms=budget)
    lat = LatencyMeter(args.sr)
    rt = {}
    source = LoopSource(args.sr, args.block, not args.no_normalize) if args.wav or args.file_mode else None
    if args.wav:
        source.submit(prepare_wav(args.wav, args.sr, args.block, not args.no_normalize), args.wav)
    initial_preset = chain.name
    initial_specs = chain.to_specs()
    server = pedal = None
    gpio = []
    failures = []
    stream = None
    started = cpu_started = None
    finished = False
    meta = {'sample_rate': args.sr, 'block': args.block, 'budget_ms': budget,
            'gpio': args.gpio, 'mode': 'wav' if source else 'live input',
            'initial_preset': initial_preset, 'initial_chain': initial_specs,
            'label': args.label, 'stress_controls': args.stress_controls,
            'requested_seconds': args.seconds, 'suggested_latency': args.latency}

    def stats_fn():
        result = stats.summary(budget, last=400)
        result['budget_ms'] = budget
        result['latency'] = lat.summary(last=400)
        return result

    def enable_rt():
        # Runs once, inside the PortAudio callback thread: Linux applies pid 0 to this thread.
        if not args.rt_prio:
            rt['audio_thread'] = 'default scheduling (--rt-prio 0)'
            return
        try:
            os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(args.rt_prio))
            rt['audio_thread'] = f'SCHED_FIFO priority {args.rt_prio}'
        except (AttributeError, OSError) as exc:
            rt['audio_thread'] = f'default scheduling ({exc}); run with sudo or add rtprio limit'

    def process(x, outdata):
        outdata[:] = np.clip(chain.process(x), -1, 1)[:, None]

    def out_callback(outdata, frames, time_info, status):
        t0 = time.perf_counter()
        if not rt:
            enable_rt()
        try:
            process(source.next_block(frames), outdata)
            lat.add(time_info, frames, duplex=False)
        except Exception as exc:
            outdata.fill(0)
            failures.append(str(exc))
            raise sd.CallbackAbort from exc
        finally:
            stats.add((time.perf_counter() - t0) * 1000, str(status) if status else False)

    def io_callback(indata, outdata, frames, time_info, status):
        t0 = time.perf_counter()
        if not rt:
            enable_rt()
        try:
            process(indata[:, 0].astype(np.float64), outdata)
            lat.add(time_info, frames, duplex=True)
        except Exception as exc:
            outdata.fill(0)
            failures.append(str(exc))
            raise sd.CallbackAbort from exc
        finally:
            stats.add((time.perf_counter() - t0) * 1000, str(status) if status else False)

    def report():
        elapsed = time.perf_counter() - started if started else 0
        info = dict(meta, elapsed_seconds=round(elapsed, 3), completed=finished,
                    final_preset=chain.name, final_chain=chain.to_specs(),
                    source=source.state() if source else 'audio input',
                    control_events=list(ctl.history), callback_errors=list(failures),
                    audio_thread=rt.get('audio_thread', 'not started'))
        if elapsed:
            info['process_cpu_pct_one_core'] = round((time.process_time() - cpu_started)/elapsed*100, 3)
        summary = stats.summary(budget)
        return write_report('live', info, summary, chain.get_ctl_lat(),
                            out_dir=args.report_dir, notes=[
            lat.markdown(args.block, stats.deadline_misses, stats.xruns),
            'Callback timing includes source extraction, DSP and output copy. Percentiles cover the retained window; lifetime mean/max and misses cover the run.',
            'load_pct is callback budget usage, not whole-system CPU. process_cpu_pct_one_core uses process CPU time / wall time.',
            'In WAV mode the ADC is virtual: one block of capture time is added to the measured ALSA output queue. '
            'A real codec adds its converter group delay (typically < 1 ms); measure_latency.py checks that with a cable.',
            'xruns counts callbacks with status flags; see status_counts.'])

    try:
        if args.gpio == 'mock':
            from gpio_inputs import MockPedal
            pedal = MockPedal(ctl)
        elif args.gpio == 'real':
            from gpio_inputs import start_gpio
            gpio = start_gpio(ctl)
        if args.web:
            server = start_web(ctl, args.web, stats_fn=stats_fn, source=source, pedal=pedal)
            print(f'Pedal UI: http://<IP-Pi>:{args.web}', flush=True)
        if source:
            stream = sd.OutputStream(device=device, samplerate=args.sr, blocksize=args.block,
                                     channels=2, dtype='float32', latency=args.latency, callback=out_callback)
        else:
            stream = sd.Stream(device=device, samplerate=args.sr, blocksize=args.block,
                               channels=(1, 2), dtype='float32', latency=args.latency, callback=io_callback)
        output_device = stream.device if source else stream.device[1]
        dev = sd.query_devices(output_device)
        meta.update(output_device=dict(dev), host_api=sd.query_hostapis(dev['hostapi'])['name'],
                    reported_latency_ms=(stream.latency * 1000 if source else [v*1000 for v in stream.latency]))
        if not source:
            meta['input_device'] = dict(sd.query_devices(stream.device[0]))
        started, cpu_started = time.perf_counter(), time.process_time()
        with stream:
            print(f'Preset: {chain.name}. n / p / b / r / q rồi Enter. Ctrl+C cũng lưu báo cáo.', flush=True)
            stress_at, stress_step = started + 2, 0
            stdin_open = not args.seconds
            while stream.active:
                now = time.perf_counter()
                if args.seconds and now - started >= args.seconds:
                    break
                if args.stress_controls and now >= stress_at:
                    actions = [('preset_next', {}), ('bypass_toggle', {}),
                               ('bypass_toggle', {}), ('encoder_rotate', {'id': 1, 'delta': 1}),
                               ('encoder_rotate', {'id': 2, 'delta': -1}),
                               ('encoder_rotate', {'id': 2, 'delta': 1})]
                    event, kw = actions[stress_step % len(actions)]
                    (pedal or ctl).handle(event, **kw)
                    stress_step += 1
                    stress_at = now + 2
                if stdin_open and select.select([sys.stdin], [], [], .05)[0]:
                    line = sys.stdin.readline()
                    if not line:
                        stdin_open = False
                        continue
                    cmd = line.strip().lower()
                    if cmd == 'q':
                        break
                    if cmd == 'r':
                        print('Report:', report(), flush=True)
                    elif cmd in ('n', 'p', 'b'):
                        (pedal or ctl).handle({'n': 'preset_next', 'p': 'preset_prev', 'b': 'bypass_toggle'}[cmd])
                elif not stdin_open:
                    time.sleep(.05)
            if failures:
                raise RuntimeError('Audio callback failed: ' + failures[-1])
            if not stream.active:
                raise RuntimeError('Audio stream stopped unexpectedly')
            finished = True
    except KeyboardInterrupt:
        finished = True
    finally:
        if stream is not None:
            stream.close()
        if server:
            server.shutdown()
            server.server_close()
        if pedal:
            pedal.close()
        for obj in gpio:
            obj.close()
        if started is not None:
            print('Report:', report(), flush=True)


if __name__ == '__main__':
    main()
