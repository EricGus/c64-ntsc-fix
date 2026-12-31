#!/usr/bin/env python3
"""gaps.py ADDR LOG... : frames lost by a routine that should run once per frame (usually the music call).

LOG comes from `vice.sh trace MODEL ... ADDR`. The frame length is worked out from each log, so PAL and
NTSC logs can be mixed. Prints where the routine paused for more than 1.5 frames (time in thousands of
cycles, length in frames) and where it ran twice in a frame. Runs of the same gap are put together.
The second line shows how evenly the calls are spaced, in milliseconds: 17 17 17 17 33 can sound warbly (patterns.md, 51).
Compare with a PAL log of the original: a gap that PAL has too is a loading or scene change; a gap, or a
row of 2.0s, that only NTSC has is a scene losing frames. Look at the total too: far fewer calls = it hung.
"""
import re, sys, statistics
if len(sys.argv) < 3: sys.exit(__doc__)
ad = sys.argv[1].lower().lstrip('$').zfill(4)
for f in sys.argv[2:]:
    t = [int(q[1]) for q in re.finditer(r'^\.C:' + ad + r'\b.*?(\d+)[ \t]*$', open(f, errors='replace').read(), re.M)]
    if len(t) > 1 and t[-1] < t[-2]: t.pop()   # last line cut off: the run was killed
    if len(t) < 10: print(f'{f}: only {len(t)} calls of ${ad}'); continue
    d = [b - a for a, b in zip(t, t[1:])]; md = statistics.median(d)
    per = min((19656, 17095, 16768), key=lambda p: abs(p - md)); even = abs(md - 20514) < 300   # a timer: five calls in six NTSC frames
    if even: per = 20514
    print(f'{f}: {len(t)} calls, {t[0]//1000}-{t[-1]//1000}k, frame {per}' + (' (evenly spaced by a timer)' if even else '' if abs(per - md) < 300 else f' (?? the usual distance is {md:.0f}: not a once-per-frame routine)'))
    hz = 985248 if per == 19656 else 1022727; ms = [1000 * x / hz for x in d if x < 2.5 * per]; mid = statistics.median(ms); c = {}
    for x in ms: c[round(x)] = c.get(round(x), 0) + 1
    print('   spacing in ms: ' + ', '.join(f'{k}: {v}' for k, v in sorted(c.items()) if v > len(ms) / 100) + f'   ({100 * sum(abs(x - mid) < 1.5 for x in ms) / len(ms):.0f}% within 1.5 of {mid:.1f})')
    rows = []
    for a, x in zip(t, d):
        n = x / per; kind = 'gap' if n > 1.5 else 'twice' if n < .5 else None
        if not kind: continue
        r = rows[-1] if rows else None
        if r and r[0] == kind and a - r[2] < 12 * per and abs(n - r[4]) < .4: r[2] = a; r[3] += 1
        else: rows.append([kind, a, a, 1, n])
    for k, a, b, c, n in rows:
        print(f'   {k:5} {a//1000}k' + (f'-{b//1000}k  {c} times' if c > 1 else '') + f'  {n:.2f} frames' + ('   <-- keeps losing frames' if c > 3 and k == 'gap' else ''))
