#!/usr/bin/env python3
"""tune.py : is the music tuned for PAL, and does a corrected player still play the same tune?

  tune.py find IMAGE                                  note tables and which clock they're tuned for, SID writers, CIA timer values
  tune.py compare ORIGINAL PATCHED INIT PLAY [CALLS]  run both players offline, compare frame by frame (addresses in hex)

IMAGE: a 64K RAM dump, or a .prg with load address. Files must be unpacked. Skipped calls (speed correction) are left out of the
comparison and counted. Tables that are computed at run time, or players with illegal opcodes, need a RAM dump or another way.
"""
import sys, os, re, math, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cpu
PAL, NTSC = 985248, 1022727

def load(p):
    b = open(p, 'rb').read()
    if len(b) == 65536: return bytearray(b), 0, 65536
    a = b[0] | b[1] << 8; m = bytearray(65536); d = b[2:][:65536 - a]; m[a:a + len(d)] = d
    return m, a, a + len(d)

def cents_off(freqs, clk):
    """average distance from the nearest equal-tempered note (A = 440 Hz), in cents"""
    x = y = 0
    for v in freqs:
        c = 1200 * math.log2(v * clk / 2**24 / 440); x += math.cos(c * math.pi / 50); y += math.sin(c * math.pi / 50)
    return math.atan2(y, x) * 50 / math.pi

def tables(m, lo, hi):
    out = []; step = 2 ** (1 / 12)
    for h in range(lo, hi - 24):                                  # high bytes: 24 notes, doubling every 12
        if m[h] < 1: continue
        for stride in (1, 2):
            if h + 36 * stride > hi: continue
            H = [m[h + k * stride] for k in range(24)]
            if any(b < a for a, b in zip(H, H[1:])) or not all(abs(H[k + 12] - 2 * H[k]) <= 1 for k in range(12)) or H[23] < 2 * H[0] or len(set(H)) < 6: continue
            for l in ([h - 1, h + 1] if stride == 2 else range(max(lo, h - 256), min(hi - 24, h + 257))):
                if stride == 1 and l == h: continue
                f = [H[k] << 8 | m[l + k * stride] for k in range(24)]
                if all(abs(b / a / step - 1) < .004 for a, b in zip(f, f[1:])): out.append((h, l, stride, f))
    seen = []; res = []
    for h, l, s, f in out:                                        # keep the first hit of every table; overlaps are chance hits
        if any(0 <= h - c < 72 * b for b, c in seen): continue
        seen.append((s, h)); res.append((h, l, s, f))
    return res

def find(p):
    m, lo, hi = load(p); t = tables(m, lo, hi)
    if not t: print('no note table found (computed at run time, packed, or an unusual layout)')
    for h, l, s, f in t:
        p_, n_ = cents_off(f, PAL), cents_off(f, NTSC)
        v = 'tuned for PAL: plays 65 cents sharp on NTSC, scale it' if abs(p_) < 12 else 'tuned for NTSC already' if abs(n_) < 12 else 'unclear (own tuning)'
        print('notes: hi $%04X lo $%04X stride %d (first notes may lie before) | off by %+.0f cents with the PAL clock, %+.0f with NTSC | %s' % (h, l, s, p_, n_, v))
    w = collections.OrderedDict()
    for x in re.finditer(rb'[\x8c-\x8e\x99\x9d]([\x00-\x18])\xd4', bytes(m[lo:hi])): w.setdefault((lo + x.start()) >> 8, []).append(x[1][0])
    print('SID writers by page:', ', '.join('$%02Xxx (%d)' % (k, len(v)) for k, v in w.items()) or 'none')
    for x in re.finditer(rb'[\xa9\xa2\xa0](.)[\x8c-\x8e]([\x04-\x07])([\xdc\xdd])', bytes(m[lo:hi]), re.S):
        n = ' <- PAL, two samples per line; if it plays samples, use #$81 on NTSC' if x[1][0] == 0x7D else ''
        print('timer: $%04X  #$%02X -> $%02X%02X%s' % (lo + x.start(), x[1][0], x[3][0], x[2][0], n))

def run(p, init, play, n):
    c = cpu.CPU(load(p)[0]); hit = [0]
    def wh(a, v):
        if 0xD400 <= a < 0xD419: hit[0] += 1
    c.whook = wh
    def call(a):
        c.a = c.x = c.y = 0; c.sp = 0xF0; c.push(0xFF); c.push(0xFE); c.pc = a; k = 0
        while c.pc != 0xFFFF:
            c.step(); k += 1
            if k > 50000: sys.exit('player does not return (at $%04X)' % c.pc)
    call(init); out = []
    for _ in range(n): hit[0] = 0; call(play); out.append(bytes(c.m[0xD400:0xD419]) if hit[0] else None)
    return out

def compare(a, b, init, play, n=3000):
    A = [x for x in run(a, init, play, n) if x]; raw = run(b, init, play, n + n // 4); B = [x for x in raw if x]; k = min(len(A), len(B))
    cents = []; other = 0; runs = []
    for i in range(k):
        for v in (0, 7, 14):
            x, y = A[i][v] | A[i][v + 1] << 8, B[i][v] | B[i][v + 1] << 8
            if x > 40 and y > 40 and A[i][v + 4] & 0x70:          # audible, not noise or very low values
                c = 1200 * math.log2(y * NTSC / (x * PAL)); cents.append(c)
                if abs(c) > 6:
                    if runs and runs[-1][0] == v // 7 + 1 and i - runs[-1][2] <= 2: runs[-1][2] = i; runs[-1][3] = max(runs[-1][3], abs(c))
                    else: runs.append([v // 7 + 1, i, i, abs(c)])
        other += any(A[i][r] != B[i][r] for r in range(25) if r not in (0, 1, 7, 8, 14, 15))
    if not cents: sys.exit('nothing audible: check INIT and PLAY')
    z = sorted(cents)
    print('%d calls compared; the patched player skipped %d of %d (rate on NTSC %.1f a second, PAL 50.1)' % (k, len(raw) - len(B), len(raw), 59.83 * len(B) / len(raw)))
    print('pitch on NTSC against PAL: median %+.1f cents, worst %+.1f / %+.1f, within 5 cents %.2f%%' % (z[len(z) // 2], z[0], z[-1], 100 * sum(abs(c) <= 5 for c in z) / len(z)))
    print('calls where other SID registers differ:', other)
    for v, i, j, c in sorted(runs, key=lambda r: r[1] - r[2])[:8]: print('  off by up to %.0f cents: voice %d, calls %d-%d (%d)' % (c, v, i, j, j - i + 1))

if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == 'find': find(a[1])
    elif len(a) in (5, 6) and a[0] == 'compare': compare(a[1], a[2], int(a[3], 16), int(a[4], 16), int(a[5]) if len(a) > 5 else 3000)
    else: sys.exit(__doc__)
