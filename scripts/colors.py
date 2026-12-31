#!/usr/bin/env python3
"""colors.py MODEL LOG [FROM TO] : on which raster lines do border/background colors really change?

LOG comes from `vice.sh trace MODEL ... "store d020" "store d021"`. FROM/TO are in millions of
cycles. Only stores that change the value count; one row per register and program address:
line x how often, with * where VICE shows the change on screen. A split screen or raster bars
change there on purpose, so compare with the PAL original before calling it a fault.
Background colors count only on lines 51-250: this assumes the top/bottom border is closed.
MODEL: c64 (PAL), ntsc, newntsc, oldntsc. INC/DEC stores are skipped: their value isn't in the log.
"""
import collections, re, sys
HIDDEN = {'c64': lambda l: l < 16 or l > 287}          # what VICE's normal borders cut off
for k in ('ntsc', 'newntsc', 'oldntsc'): HIDDEN[k] = lambda l: 12 <= l < 28
def shown(reg, l):
    if reg != 'd020' and not 51 <= l <= 250: return False      # border covers the background there
    return not HIDDEN[sys.argv[1]](l)
if len(sys.argv) not in (3, 5) or sys.argv[1] not in HIDDEN: sys.exit(__doc__)
lo, hi = (float(x) * 1e6 for x in sys.argv[3:5]) if len(sys.argv) == 5 else (0, 1e18)
hits, last, vis, skipped = collections.defaultdict(collections.Counter), {}, 0, 0
for m in re.finditer(r'\(Trace +store (d02\w)\) +(\d+)/.*?\n\.C:(\w+) .*?(ST[AXY]|INC|DEC) .*?- A:(\w\w) X:(\w\w) Y:(\w\w) SP:\w\w \S+ +(\d+)', open(sys.argv[2], errors='replace').read()):
    if not lo <= int(m[8]) <= hi: continue
    if m[4] in ('INC', 'DEC'): skipped += 1; last.pop(m[1], None); continue
    v = int(m[{'STA': 5, 'STX': 6, 'STY': 7}[m[4]]], 16) & 15
    if last.get(m[1], v) != v: hits[m[1], m[3]][int(m[2])] += 1
    last[m[1]] = v
for (r, pc), c in sorted(hits.items()):
    print(f'${r} from ${pc}:', ' '.join(f"{l}{'*' if shown(r, l) else ''}x{n}" for l, n in sorted(c.items())))
    vis += sum(n for l, n in c.items() if shown(r, l))
print(f'{sum(sum(c.values()) for c in hits.values())} changes, {vis} on visible lines' + (f', {skipped} INC/DEC skipped' if skipped else ''))
