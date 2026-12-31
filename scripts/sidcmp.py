#!/usr/bin/env python3
"""sidcmp.py PAL.log NTSC.log ENTRY[,ENTRY...] [LOWEST_PC] : what each music call leaves in the SID, PAL against NTSC.

Finds what `tune.py compare` can't: a correct player that is cut off, called again before it has finished, or fed by a
part that isn't loaded yet. Make both logs with (addresses in hex; ENTRY = the player's own entry, not a wrapper around
it that leaves out calls):

    vice.sh trace c64  ORIGINAL.d64 MCYCLES pal.log  ENTRY 'store d400 d418'
    vice.sh trace ntsc FIXED.d64    MCYCLES ntsc.log ENTRY 'store d400 d418'

Writes from code below LOWEST_PC (default 1000) are ignored. With several entries the calls are lined up at every change
from one entry to the next, else at the first calls that agree. Pitch may differ by 9 cents after allowing for the clock;
everything else must be equal. Also listed, for both machines: calls that write few registers, calls that last long, and
calls interrupted between two writes to the same voice (half a new pitch for a moment: sounds rough).
"""
import collections, math, re, sys
if len(sys.argv) < 4: sys.exit(__doc__)
ENTRIES = [e.lower().lstrip('$').zfill(4) for e in sys.argv[3].split(',')]; LOW = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0x1000
K = 985248 / 1022727

def calls(name):
    out, regs, cur, head = [], [0] * 25, None, None
    for l in open(name, errors='replace'):
        g = re.match(r'#\d+ \(Trace +(\w+) (\w+)\)', l)
        if g: head = g; continue
        if not head or not l.startswith('.C:'): continue
        what, addr, pc, t = head[1], head[2].lower(), int(l[3:7], 16), int(l.split()[-1]); r = re.search(r'A:(\w\w) X:(\w\w) Y:(\w\w)', l)
        op = l[9:11].upper(); head = None
        if what == 'exec' and addr in ENTRIES:
            if cur: out.append((cur[0], cur[1], tuple(regs), cur[2]))
            cur = (t, addr, [])
        elif what == 'store' and addr[:2] == 'd4' and int(addr, 16) < 0xd419 and pc >= LOW:
            v = int(r[2 if op in ('8E', '86', '96') else 3 if op in ('8C', '84', '94') else 1], 16)
            regs[int(addr, 16) - 0xd400] = v
            if cur: cur[2].append((t - cur[0], int(addr, 16) - 0xd400))
    return [c for c in out if c[3]]

def diff(a, b):
    o = []
    for r in range(25):
        if r in (0, 7, 14):
            x, y = a[r] | a[r + 1] << 8, b[r] | b[r + 1] << 8
            if max(x, y) > 60:
                c = 1200 * math.log2(max(y, 1) / max(x, 1) / K)
                if abs(c) > 9 and abs(y - x * K) > 2: o.append('voice %d pitch %04x/%04x (%+.0f cents)' % (r // 7 + 1, x, y, c))
        elif r not in (1, 8, 15) and a[r] != b[r]: o.append('$D4%02X %02x/%02x' % (r, a[r], b[r]))
    return o

def health(name, L):
    n = sorted(len(c[3]) for c in L); mid = n[len(n) // 2]; d = sorted(c[3][-1][0] for c in L)[len(L) // 2]
    few = [c[0] for c in L if len(c[3]) < mid * .4]; late = [c[0] for c in L if c[3][-1][0] > d + 1500]; split = []
    for c in L:
        for a, b in zip(c[3], c[3][1:]):
            if b[0] - a[0] > 300 and a[1] // 7 == b[1] // 7 and a[1] < 21: split.append(c[0]); break
    print('%s: %d calls, usually %d writes in %d cycles' % (name, len(L), mid, d))
    for t, v in (('few writes (cut off, or a pause in the tune)', few), ('long', late), ('interrupted inside a voice', split)):
        if v: print('  %s: %d, first at cycle %s' % (t, len(v), ', '.join(map(str, v[:4]))))

P, N = calls(sys.argv[1]), calls(sys.argv[2])
if not P or not N: sys.exit('no music calls with SID writes in one of the logs')
health('PAL', P); health('NTSC', N)
cut = lambda L: [0] + [i for i in range(1, len(L)) if L[i][1] != L[i - 1][1]] + [len(L)]
p, n = cut(P), cut(N)
if len(p) != len(n): print('The number of changes between entries differs (%d and %d): lined up from the last one' % (len(p) - 2, len(n) - 2))
q = min(len(p), len(n)); p, n = p[-q:], n[-q:]; bad = 0
for s in range(q - 1):
    a, b, m = p[s], n[s], min(p[s + 1] - p[s], n[s + 1] - n[s])
    if s == 0 and q > 2: a, b = p[1] - m, n[1] - m                               # the first tune: line up its end
    elif s == 0:
        a, b = next(((x, y) for t in range(120) for x in range(t + 1) for y in [t - x] if x + 20 < len(P) and y + 20 < len(N)
                     and not any(diff(P[x + k][2], N[y + k][2]) for k in range(20))), (0, 0)); m = min(len(P) - a, len(N) - b)
    D = [(k, d) for k in range(m) for d in [diff(P[a + k][2], N[b + k][2])] if d]; bad += len(D)
    print('entry $%s: %d calls compared, %d differ' % (P[a][1].upper(), m, len(D)))
    for k, d in D[:6]: print('  call %d, cycle %d / %d: %s' % (k, P[a + k][0], N[b + k][0], ', '.join(d[:5])))
sys.exit(bad > 0)
