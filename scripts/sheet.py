#!/usr/bin/env python3
"""sheet.py MODEL DISK SNAPDIR LOG OUTDIR FROM TO STEP [NFRAMES] : pictures of whole frames, tiled into sheets.

Every STEP million cycles from FROM to TO it takes NFRAMES (default 2) consecutive frames, always at the same raster
position (after the last visible line), so nothing looks torn just because of when the picture was taken.
  overview of a demo:    FROM TO 3.3 2          one flickering spot:   178.8 178.81 1 48
SNAPDIR holds KCYCLES.vsf files from `vice.sh snaps` (use - to boot each time: slow). LOG is any `vice.sh trace` log of
the same MODEL and start; one hit in it tells where frames begin. Writes OUTDIR/CYCLES.png and, with ffmpeg,
OUTDIR_0.png, OUTDIR_1.png ... of 24 pictures each, 6 per row, in time order. Use a new OUTDIR for each run.
"""
import re, sys, os, glob, shutil, subprocess, tempfile, concurrent.futures as cf
if len(sys.argv) not in (9, 10): sys.exit(__doc__)
model, disk, sd, log, out = sys.argv[1:6]; a, b, st = map(float, sys.argv[6:9]); nf = int(sys.argv[9]) if len(sys.argv) > 9 else 2
cyc, lines, stop = {'ntsc': (65, 263, 14), 'newntsc': (65, 263, 14), 'oldntsc': (64, 262, 14)}.get(model, (63, 312, 302))
per = cyc * lines; out = out.rstrip('/')
if os.path.exists(out): sys.exit(out + ' exists already: choose a new OUTDIR')
for m in re.finditer(r'\) +(\d+)/\$\w+, +(\d+)/\$\w+\n\.C:.*?(\d+)[ \t]*$', open(log, errors='replace').read(), re.M):
    if int(m[3]) > 1000000: ph = (int(m[3]) - int(m[1]) * cyc - int(m[2]) + stop * cyc) % per; break
else: sys.exit('no usable hit in ' + log)
sn = [] if sd == '-' else sorted(int(f[:-4]) for f in os.listdir(sd) if f.endswith('.vsf') and f[:-4].isdigit())
if sd != '-' and not sn: sys.exit('no KCYCLES.vsf in ' + sd)
x64 = os.environ.get('VICE') or shutil.which('x64sc') or (glob.glob('/Applications/vice*/bin/x64sc') or [None])[0]
if not x64: sys.exit('x64sc not found: set VICE=/path/to/x64sc')
os.makedirs(out)
def shot(t):
    with tempfile.TemporaryDirectory() as w:
        d = shutil.copy(disk, w); s = [x for x in sn if x * 1000 < t - 100000]
        c = [x64, '-default', '-model', model, '-warp', '-drive8truedrive', '-sounddev', 'dummy', '-autostartprgmode', '1',
             '-limitcycles', str(t), '-exitscreenshot', os.path.abspath(f'{out}/{t:010d}.png')]
        if s:
            open(w + '/mon', 'w').write('undump "%s"\n' % os.path.abspath(f'{sd}/{s[-1]}.vsf')); c += ['-moncommands', w + '/mon', '-8', d]
        else: c += ['-autostart', d]
        try: subprocess.run(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
        except subprocess.TimeoutExpired: print('timed out at', t, file=sys.stderr)
T = []; x = a
while x < b:
    t = int(x * 1e6); t += (ph - t) % per; T += [t + per * i for i in range(nf)]; x += st
with cf.ThreadPoolExecutor(int(os.environ.get('JOBS', 6))) as e: list(e.map(shot, T))
ok = [f for f in (f'{out}/{t:010d}.png' for t in T) if os.path.exists(f)]
print(f'{len(ok)} of {len(T)} pictures in {out}')
if not shutil.which('ffmpeg'): sys.exit('no ffmpeg: no sheets made')
for i in range(0, len(ok), 24):
    p = ok[i:i + 24]
    with tempfile.TemporaryDirectory() as w:
        for k, f in enumerate(p): shutil.copy(f, f'{w}/{k:03d}.png')
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', '1', '-i', w + '/%03d.png', '-vf',
            f'format=rgb24,tile=6x{(len(p) + 5) // 6}:padding=4:color=gray,scale=1500:-1', '-frames:v', '1', f'{out}_{i // 24}.png'])
    print(f'{out}_{i // 24}.png: {os.path.basename(p[0])[:-4]} to {os.path.basename(p[-1])[:-4]}')
