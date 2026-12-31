#!/usr/bin/env python3
"""timemap.py LOAD MUSIC FROM.log TO.log MCYCLES... : the same moment of a demo on the other machine.

Both logs come from `vice.sh trace MODEL ... LOAD MUSIC`: LOAD is the loader's "load next part" entry, MUSIC
runs once per frame. A moment is described as "N frames after load L", which holds on PAL and NTSC, while
cycle counts drift apart. Use - for LOAD if the program doesn't load: frames then count from the first call.
It finds the right scene, not the exact frame: waits for the disk or the raster shift it (about 20 frames in one test).
Look at a second or so around the result.
"""
import re, sys, bisect
if len(sys.argv) < 6: sys.exit(__doc__)
ld, mu = (x.lower().lstrip('$').zfill(4) for x in sys.argv[1:3])
def ev(f):
    e = [(q[1], int(q[2])) for q in re.finditer(r'^\.C:(\w{4})\b.*?(\d+)[ \t]*$', open(f, errors='replace').read(), re.M)]
    if len(e) > 1 and e[-1][1] < e[-2][1]: e.pop()   # last line cut off: the run was killed
    return [c for a, c in e if a == ld], [c for a, c in e if a == mu]
(la, ma), (lb, mb) = ev(sys.argv[3]), ev(sys.argv[4])
if not ma or not mb: sys.exit(f'no calls of ${mu} in one of the logs')
if len(la) != len(lb): print(f'note: {len(la)} loads against {len(lb)}: times after the shorter one\'s last load are unreliable')
for x in sys.argv[5:]:
    t = float(x) * 1e6; i = bisect.bisect_right(la, t) - 1
    if i >= len(lb): print(f'{x}M: load {i+1} never happens in {sys.argv[4]}'); continue
    s, e = (la[i], lb[i]) if i >= 0 else (0, 0)
    k = bisect.bisect_right(ma, t) - bisect.bisect_right(ma, s); j = bisect.bisect_right(mb, e) + k - 1
    end = lb[i + 1] if 0 <= i < len(lb) - 1 else None
    r = e if k == 0 else mb[min(j, len(mb) - 1)]
    print(f'{x}M = load {i+1} + {k} frames -> {r/1e6:.3f}M' + ('   (the other machine is already past its next load)' if end and r > end else '') + ('   (log ends before)' if k and j >= len(mb) else ''))
