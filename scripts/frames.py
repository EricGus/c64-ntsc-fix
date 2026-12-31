#!/usr/bin/env python3
"""frames.py LOG FROM TO BREAKADDR : a VICE trace log as one text line per frame.

LOG comes from `vice.sh trace`. FROM/TO are in millions of cycles. A new line starts at every
hit of BREAKADDR (use something that runs once a frame). Each event is pc@line.cycle, or
reg<value@line.cycle for a store (the value is A: wrong for STX/STY). Compare a PAL and an
NTSC log at matching places in the demo: a write that should sit still must keep its cycle.
"""
import re, sys
if len(sys.argv) != 5: sys.exit(__doc__)
t = open(sys.argv[1], errors='replace').read(); a, b = (float(x) * 1e6 for x in sys.argv[2:4])
for m in re.finditer(r'\((?:Trace|Stop on) +(\w+) (\w+)[^)]*\) +(\d+)/\$\w+, +(\d+)/\$\w+\n\.C:(\w+).*? - A:(\w\w) X:(\w\w) Y:(\w\w) SP:(\w\w) \S+ +(\d+)', t):
    if not a <= int(m[10]) <= b: continue
    if m[5] == sys.argv[4].lower(): print()
    print(f'{m[5] if m[1] == "exec" else m[2] + ("<" if m[1] == "store" else ">") + m[6]}@{m[3]}.{m[4]}', end=' ')
print()
