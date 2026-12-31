#!/usr/bin/env python3
"""motion.py : how fast and how smoothly things move sideways, measured in the picture. Compare PAL and NTSC with it.
  motion.py MODEL PROGRAM ADDR FROM [COUNT]
MODEL   c64 (PAL), ntsc, newntsc
ADDR    an instruction that runs once per frame during the scene (hex), best in the border: at its hits number
        FROM, FROM+1, ... a picture is taken, COUNT in all (default 40, at most 90)
Prints for every strip of 8 lines: the steps in pixels from frame to frame, and the speed in pixels per second.
Steps like 1 1 2 1 are smooth; 0 2 0 2 means it moves only in every second frame. "?" = the strip changed in another way.
Below that: lines that look different for a single frame, usually a flicker nobody intended.
--keep DIR keeps the pictures, --lines A-B measures only these picture lines, --limit SECONDS ends the run (default 600).
Needs VICE and ffmpeg. Finds sideways movement of up to 10 pixels per frame, on a background of one color."""
import argparse, collections, glob, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ntsc_check import MACHINES, find_vice

def capture(model, prog, addr, first, count, limit, out):
    d = tempfile.mkdtemp(prefix='motion_')
    try:
        q = shutil.copy(prog, os.path.join(d, 'program' + os.path.splitext(prog)[1].lower())); mon = os.path.join(d, 'mon')
        with open(mon, 'w') as f:                                           # highest hit first: a deleted point then never disturbs a waiting one
            for n, h in enumerate(reversed(range(first, first + count)), 1):
                f.write('trace exec %04x\nignore %d %x\ncommand %d "screenshot \\"%s\\" 2 ; delete %d"\n' % (addr, n, h - 1, n, os.path.join(out, '%06d.png' % h), n))
        subprocess.run([find_vice(None), '-default', '-seed', '1', '-drive8truedrive', '-model', model, '-warp', '-sounddev', 'dummy', '-autostartprgmode', '1', '-VICIIborders', '1',
            '-moncommands', mon, '-limitcycles', str(int(limit * MACHINES[model][2])), '-autostart', q], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    finally: shutil.rmtree(d, ignore_errors=True)
    return sorted(glob.glob(os.path.join(glob.escape(out), '*.png')))

def load(f):
    d = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', f, '-f', 'image2pipe', '-c:v', 'pgm', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
    h = d.split(b'\n', 3); w, n = map(int, h[1].split()); return w, n, h[3]

def best(pics, y0, y1):
    """the likeliest sideways step of the strip between each two pictures, and which part of it fits"""
    w = pics[0][0]; out = []
    for (_, _, a), (_, _, b) in zip(pics, pics[1:]):
        A, B = [[p[y * w:(y + 1) * w] for y in range(y0, y1)] for p in (a, b)]; back = collections.Counter(b''.join(B)).most_common(1)[0][0]
        pts = [(r, x) for r, l in enumerate(B) for x in range(20, w - 20) if l[x] != back]
        if A == B or not pts: out.append((0, 1 if A == B else 0)); continue
        hit = {s: sum(B[r][x] == A[r][x + s] for r, x in pts) for s in range(-10, 11)}
        s = max(hit, key=lambda s: (hit[s], -abs(s))); out.append((-s, hit[s] / len(pts)))
    return out

def shown(B):
    """None if something changed, but not by moving sideways. Letters enter and leave at the edges, so a step need not fit completely"""
    return [s if q >= (.8 if s else .97) else None for s, q in B]

def steps(pics, y0, y1): return shown(best(pics, y0, y1))

def flashes(pics):
    """picture lines that look different for one frame only: [(picture number, line)]"""
    w, h, _ = pics[0]; out = []; far = lambda a, b: sum(x != y for x, y in zip(a, b))
    for t in range(1, len(pics) - 1):
        p, q, r = (pics[t + d][2] for d in (-1, 0, 1))
        for y in range(h):
            a, b, c = (z[y * w:(y + 1) * w] for z in (p, q, r))
            if a == b or b == c: continue
            d = min(far(a, b), far(b, c))
            if d >= 20 and far(a, c) <= d / 2: out.append((t, y))
    return out

def main():
    p = argparse.ArgumentParser(usage=__doc__, add_help=False); A = p.add_argument
    A('model', choices=list(MACHINES)); A('program'); A('addr'); A('first', type=int); A('count', type=int, nargs='?', default=40); A('--keep'); A('--lines', default=''); A('--limit', type=float, default=600)
    if len(sys.argv) < 5: print(__doc__); return 2
    a = p.parse_args(); out = a.keep or tempfile.mkdtemp(prefix='motion_')
    if not 2 <= a.count <= 90: print('COUNT must be 2-90', file=sys.stderr); return 2
    os.makedirs(out, exist_ok=True)
    if glob.glob(os.path.join(glob.escape(out), '*.png')): print('there are pictures in %s already: use an empty folder' % out, file=sys.stderr); return 2
    try:
        F = capture(a.model, a.program, int(a.addr, 16), a.first, a.count, a.limit, os.path.abspath(out))
        if len(F) < a.count: print('only %d of %d pictures: does $%s run that often within %g seconds?' % (len(F), a.count, a.addr, a.limit), file=sys.stderr); return 1
        with ThreadPoolExecutor(6) as ex: L = list(ex.map(load, F))
    finally:
        if not a.keep: shutil.rmtree(out, ignore_errors=True)
    w, h, _ = L[0]; lo, hi = map(int, a.lines.split('-')) if a.lines else (0, h); m = MACHINES[a.model]; fps = m[2] / (m[0] * m[1])
    for y in range(lo, min(h, hi + 1) - 7, 8):
        B = best(L, y, y + 8); S = shown(B); k = [s for s, q in B if q >= .6]
        if any(S) or None in S: print('lines %3d-%3d  %s px/s  %s' % (y, y + 7, '%5.0f' % (sum(k) / len(k) * fps) if any(k) and len(k) > .5 * len(S) else '    ?', ' '.join('?' if s is None else str(s) for s in S)))
    f = flashes(L)
    if f: print('Lines that look different for one frame only, %d times. Picture:lines  %s%s' % (len(f), '  '.join('%d:%s' % (a.first + t, ','.join(str(y) for u, y in f if u == t)) for t in sorted({t for t, _ in f})[:20]), ' ...' if len({t for t, _ in f}) > 20 else ''))
    return 0

if __name__ == '__main__': sys.exit(main())
