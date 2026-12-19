"""Reproducible realtime matrix and soak test; never changes kernel/governor."""
import argparse
import datetime
import json
import re
from pathlib import Path
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--wav', default='out/input.wav')
    ap.add_argument('--seconds', type=float, default=60, help='seconds per preset/block combination')
    ap.add_argument('--soak-seconds', type=float, default=900)
    ap.add_argument('--soak-block', type=int, choices=[64,128,256], default=128)
    ap.add_argument('--blocks', type=int, nargs='+', default=[64,128,256])
    ap.add_argument('--latency', default='low', help='passed to realtime.py --latency')
    ap.add_argument('--rt-prio', default='0', help='passed to realtime.py --rt-prio (0 = off)')
    ap.add_argument('--device')
    ap.add_argument('--presets', default='presets.json')
    args=ap.parse_args()
    if args.seconds <= 0 or args.soak_seconds < 0:
        ap.error('seconds > 0, soak-seconds >= 0')
    wav=Path(args.wav).resolve()
    if not wav.is_file():
        ap.error('WAV does not exist')
    names=list(json.loads(Path(args.presets).read_text()))
    if not names:
        ap.error('No presets')
    folder=Path('reports')/('matrix_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
    folder.mkdir(parents=True)
    rows=[]
    jobs=[(name,block,args.seconds,False) for block in args.blocks for name in names]
    if args.soak_seconds:
        jobs.append(('ambient' if 'ambient' in names else names[-1],args.soak_block,args.soak_seconds,True))
    def summary():
        lines=['# Pi realtime benchmark', '', f'WAV: `{wav}`', '',
               'Kernel/governor unchanged. Matrix uses fixed presets; soak exercises controls.', '',
               '| Preset | Block | Seconds | Stress | Exit | E2E max ms | < 10 ms | Report |',
               '|---|---:|---:|---|---:|---:|---|---|']
        for name,block,duration,stress,code,log,e2e,verdict,rep in rows:
            lines.append(f'| {name} | {block} | {duration} | {stress} | {code} | {e2e} | {verdict} | [{rep}]({rep}) |')
        lines += ['',f'Completed jobs: {len(rows)}/{len(jobs)}',
                  'PASS = max end-to-end latency < 10 ms, 0 deadline misses and 0 xruns for the whole run.',
                  'E2E = 1 block of (virtual) ADC capture + ALSA output queue measured from PortAudio timestamps.']
        (folder/'SUMMARY.md').write_text('\n'.join(lines)+'\n')
    summary()
    for i,(name,block,duration,stress) in enumerate(jobs):
        label=f'{i+1:02d}_block{block}'+('_stress' if stress else '')
        cmd=[sys.executable,'realtime.py','--wav',str(wav),'--presets',args.presets,
             '--preset',name,'--block',str(block),'--seconds',str(duration),
             '--web','0','--gpio','mock','--label',label,'--report-dir',str(folder)]
        if args.device:
            cmd += ['--device',args.device]
        if stress:
            cmd += ['--stress-controls']
        cmd += ['--latency', args.latency, '--rt-prio', args.rt_prio]
        print(f'{i+1}/{len(jobs)}: {name} block={block} seconds={duration} stress={stress}',flush=True)
        log=label+'.log'
        with (folder/log).open('w') as out:
            try:
                result=subprocess.run(cmd,stdout=out,stderr=subprocess.STDOUT,timeout=duration+60)
                code=result.returncode
            except subprocess.TimeoutExpired:
                code=124
        e2e,verdict,rep='-','not proven',log
        m=re.search(r'Report: (\S+live_\S+\.md)',(folder/log).read_text())
        if m and Path(m.group(1)).is_file():
            text=Path(m.group(1)).read_text()
            rep=Path(m.group(1)).name
            e=re.search(r'end-to-end: .*max ([\d.]+) ms',text)
            v=re.search(r'verdict: \*\*(\w+)\*\*',text)
            e2e=e.group(1) if e else '-'
            verdict=v.group(1) if v else 'not proven'
        rows.append((name,block,duration,stress,code,log,e2e,verdict,rep))
        summary()
        if code:
            raise SystemExit(f'Failed: see {folder/log}')
    print('Completed:',folder,flush=True)


if __name__=='__main__':
    main()
