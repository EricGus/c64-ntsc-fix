#!/usr/bin/env python3
"""everyframe.py : take EVERY displayed frame of a scene on PAL and NTSC, and check that each NTSC frame is some PAL frame.

  everyframe.py cap MODEL DISK|PRG OUT.zip START FRAME COUNT [--after MCYCLES] [--limit MCYCLES] [--border N] [--poke ADDR=VAL,...] [--press KEY@SECONDS,...]
        Runs VICE. From the first time START runs, takes a picture each time FRAME runs, COUNT times, with the zero page.
        START, FRAME: addresses (hex). FRAME must run once per frame, below the part to be judged: the interrupt in the lower
        border, or the first one above the picture (then each picture is the frame before). It warns if the beam was inside the
        picture. --after: ignore START before that time; needed if another part has other code at the same address.
        --press: keys as in ntsc_check.py (RETURN@16,FIRE@24); START counts only after the last of them.
  everyframe.py cmp PAL.zip[,PAL2.zip] NTSC.zip [--step LO[,HI]] [--window N] [--box X,Y,W,H] [--ok PIXELS] [--ignore COLORS]
        If a fix keeps PAL's steps (50 updates in 60 frames), every NTSC frame must equal a PAL frame near the same step.
        --step: zero-page address(es) of a counter that goes up once per step; without it, frames are paired by order (5 in 6).
        Lists frames that equal none, with their lines. TORN: the upper part is one PAL frame and the lower part another.
        Several PAL recordings: if a pattern may start in one of two phases on PAL too, record the second with --poke at START.
        --ignore 1,15 leaves out pixels that have one of these colors in either picture, for snow and the like. Exit code 1 if anything was found.
  everyframe.py pic PAL.zip NTSC.zip OUT.png NTSCFRAME...  [--step ...]   PAL partner, NTSC, difference, one column per frame

Needs only Python 3 and VICE 3.6+. Pictures are 320x200 plus the border (default 20). It cannot judge effects that depend on how
many steps a slow main program leaves out (plasmas, 3D): there both are right and still differ. PAL can be torn too: compare
rates, and never count a recording compared with itself as proof.
"""
import argparse, collections, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, zipfile, zlib
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ntsc_check as n

def cap(o):
    d = tempfile.mkdtemp(prefix='everyframe_'); prog = shutil.copy(o.disk, d); port = n.free_port(); hz = n.MACHINES[o.model][2]
    p = subprocess.Popen([os.path.abspath(n.find_vice(None)), '-default', '-model', o.model, '-warp', '-drive8truedrive', '-sounddev', 'dummy', '-autostartprgmode', '1', '-binarymonitor',
        '-binarymonitoraddress', 'ip4://127.0.0.1:%d' % port, '-limitcycles', '%d' % (o.limit * 1e6), '-autostart', prog], cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(150):
            try: s = socket.create_connection(('127.0.0.1', port), 2); break
            except OSError: time.sleep(.2)
        else: sys.exit('VICE did not start')
        time.sleep(2); s.settimeout(300); v = n.Vice.__new__(n.Vice); v.c = s; v.buf = bytearray(); v.rid = 0; v.jammed = v.stopped = False; cmd = v.cmd
        stop = lambda a: cmd(0x12, struct.pack('<HHBBBB', a, a, 1, 1, 4, 0))[:4]
        def go():
            v.stopped = False; cmd(0xaa)
            while not v.stopped: v.poll()
        def line(): q = cmd(0x31, b'\0'); return next((q[i + 2] | q[i + 3] << 8 for i in range(2, len(q) - 3, 4) if q[i + 1] == 0x35), None)
        clock = lambda: struct.unpack_from('<Q', cmd(0x86, struct.pack('<BI', 0, 1)), 4 + 35)[0]
        try:
            for t, k in o.press:
                while clock() < t * hz: cmd(0xaa); time.sleep(.002)
                if not n.press(v, k, hz): print('%s at %g s: nothing read it' % (k, t))
            cp = stop(o.start); go()
            while clock() < o.after * 1e6: go()
            cmd(0x13, cp)
            for a, v in o.poke: cmd(2, struct.pack('<BHHBHB', 0, a, a, 0, 0, v))
            first = clock(); stop(o.frame); meta = dict(model=o.model, first=first, border=o.border); at = []
            with zipfile.ZipFile(o.out, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                got = 0
                try:
                    for i in range(o.count):
                        go(); at.append(line()); b = cmd(0x84, b'\1\0'); k = struct.unpack_from('<I', b)[0]; W, H, ox, oy, iw, ih, _ = struct.unpack_from('<HHHHHHB', b, 4); a = b[-W * H:]; B = o.border
                        z.writestr('%05d' % i, b''.join(a[y % H * W + ox - B:y % H * W + ox + iw + B] for y in range(oy - B, oy + ih + B)) + cmd(1, struct.pack('<BHHBH', 0, 0, 255, 0, 0))[2:258]); got += 1
                        meta.update(w=iw + 2 * B, h=ih + 2 * B)
                except EOFError: pass
                z.writestr('meta', json.dumps(dict(meta, at=at)))
        except EOFError: sys.exit('VICE ended before $%04X ran (after %g million cycles). Raise --limit?' % (o.start, o.after))
        print('%s: %d frames from %.2f million cycles on' % (o.out, got, first / 1e6))
        mid = [x for x in at if x is not None and 51 < x < 251]                    # the lines above are from this frame, those below from the one before
        if len(mid) > .02 * len(at): print('WARNING: %d of these pictures were taken while the beam was inside the picture (lines %d-%d), so they mix two frames and show tears that nobody sees.\n'
            '  Use an address that runs below line 250, or the first interrupt of the frame, above the picture: that gives the whole frame before it.' % (len(mid), min(mid), max(mid)))
        return got < o.count
    finally:
        try: os.killpg(p.pid, 9)                                            # x64sc can be a script that starts the real program
        except OSError: pass
        p.wait(); shutil.rmtree(d, ignore_errors=True)

def presses(x):
    L = []
    for q in x.split(','):
        k, _, t = q.upper().partition('@')
        try: L.append((float(t), k))
        except ValueError: raise argparse.ArgumentTypeError('not understood: ' + q)
        if k not in n.JOY and k not in n.KEYS: raise argparse.ArgumentTypeError('unknown key: ' + k)
    return sorted(L)

class Film:
    def __init__(s, path, box=None, ignore=()):
        s.z = zipfile.ZipFile(path); s.m = json.loads(s.z.read('meta')); s.w, s.h = s.m['w'], s.m['h']; s.n = sum(x != 'meta' for x in s.z.namelist()); s.box = box or (0, 0, s.w, s.h)
        s.keep = bytes(0 if i in ignore else 255 for i in range(256)) if ignore else None; s.cache = collections.OrderedDict()
    def raw(s, i): return s.z.read('%05d' % i)
    def steps(s, at):
        q = [s.raw(i)[-256:] for i in range(s.n)]; v = [z[at[0]] | (z[at[1]] << 8 if len(at) > 1 else 0) for z in q]
        if len(at) > 1: return v
        out = v[:1]                                                         # one byte: count its overflows
        for a, b in zip(v, v[1:]): out.append(out[-1] + (b - a) % 256)
        return out
    def rows(s, i, dy=0):
        """the box as one number per line, for quick comparing"""
        if (i, dy) not in s.cache:
            x, y, w, h = s.box; a = s.raw(i); cut = lambda a: [int.from_bytes(a[r % s.h * s.w + x:r % s.h * s.w + x + w], 'big') for r in range(y + dy, y + dy + h)]
            s.cache[i, dy] = list(zip(cut(a), cut(a.translate(s.keep)) if s.keep else [-1] * h))
            if len(s.cache) > 400: s.cache.popitem(last=False)
        return s.cache[i, dy]
def diff(a, b, w): return [0 if p == q else w - ((p ^ q) & m & k).to_bytes(w, 'big').count(0) for (p, m), (q, k) in zip(a, b)]

class Pair:
    def __init__(s, o):
        ig = {int(x) for x in o.ignore.split(',')} if o.ignore else (); s.P, s.q = [Film(f, o.box, ig) for f in o.pal.split(',')], Film(o.ntsc, o.box, ig); s.p = s.P[0]
        if any((p.w, p.h) != (s.q.w, s.q.h) for p in s.P): sys.exit('the recordings have different borders')
        s.win = o.window or (6 if o.step else 12)
        s.A = [p.steps(o.step) if o.step else list(range(p.n)) for p in s.P]; s.b = s.q.steps(o.step) if o.step else [i * 5 / 6 for i in range(s.q.n)]
        s.dy = 0
        test = range(0, s.q.n, max(1, s.q.n // 12)); s.dy = min((0, 1, -1, 2, -2), key=lambda d: sum(s.best(i, d)[0] for i in test))   # the picture may sit a line higher or lower
    def near(s, i):
        for p, a in zip(s.P, s.A):
            for j, x in enumerate(a):
                if abs(x - s.b[i]) <= s.win: yield p, j
    def best(s, i, dy=None):
        q = s.q.rows(i, s.dy if dy is None else dy); w = s.q.box[2]; L = []
        for p, j in s.near(i):
            d = diff(p.rows(j), q, w); L.append((sum(d), (p, j), d))
            if not L[-1][0]: break
        return min(L, key=lambda x: x[0]) + (L,) if L else (0, None, [], [])
def tear(L, total):
    """upper part from one frame, lower part from another? (line, frame above, frame below)"""
    up = low = None; h = len(L[0][2]); pre = []
    for _, j, d in L:
        c = [0]
        for x in d: c.append(c[-1] + x)
        pre.append((j, c))
    best = min(((min(c[y] for _, c in pre) + min(c[h] - c[y] for _, c in pre)), y) for y in range(8, h - 8))
    if total < 40 or best[0] > .3 * total: return None                      # a few pixels prove nothing
    y = best[1]; return y, min(pre, key=lambda c: c[1][y])[0], min(pre, key=lambda c: c[1][h] - c[1][y])[0]

def cmp(o):
    P = Pair(o); bad = []; same = lone = 0
    for i in range(P.q.n):
        v, j, d, L = P.best(i)
        if j is None: lone += 1; continue
        j = j[1]
        if v <= o.ok: same += 1; continue
        bad.append((i, v, j, next(y for y, x in enumerate(d) if x), max(y for y, x in enumerate(d) if x), tear(L, v)))
    t = sum(x[5] is not None for x in bad); k = P.q.n - lone; y0 = P.q.box[1]
    print('%d NTSC frames compared with %d of PAL: %d equal (%.1f%%), %d different, %d of them torn%s' % (k, sum(p.n for p in P.P), same, 100 * same / max(1, k), len(bad), t, ', %d outside the PAL recording' % lone if lone else ''))
    R = []
    for x in bad:                                                           # frames that follow each other are one entry
        if R and x[0] - R[-1][-1][0] <= 2 and bool(x[5]) == bool(R[-1][-1][5]): R[-1].append(x)
        else: R.append([x])
    for r in sorted(R, key=lambda r: -max(x[1] for x in r))[:o.top]:
        x = max(r, key=lambda x: x[1]); print('  NTSC frame %5d%s  %5d pixels, lines %d-%d of the picture%s  (PAL %d)' % (r[0][0], '-%d' % r[-1][0] if len(r) > 1 else '', x[1], x[3] + y0, x[4] + y0, ', TORN at %d' % (x[5][0] + y0) if x[5] else '', x[2]))
    if len(R) > o.top: print('  ... and %d more places (--top)' % (len(R) - o.top))
    if k and len(bad) > .5 * k: print('  Most frames differ: is --step right, are both recordings the same scene, or does the effect depend on left-out steps? Try --box.')
    return bool(bad) or not k

def pic(o):
    P = Pair(o); w, h = P.q.w, P.q.h; pal = [n.PALETTE[3 * c:3 * c + 3] for c in range(16)] + [b'\xff\0\xff'] * 240; img = [[] for _ in range(3)]
    for i in o.frames:
        p, j = P.best(i)[1] or (P.p, 0); b = P.q.raw(i); b = b''.join(b[(y + P.dy) % h * w:(y + P.dy) % h * w + w] for y in range(h)); a = p.raw(j)[:w * h]
        for r, (x, tab) in enumerate(((a, pal), (b, pal), (bytes(p != q for p, q in zip(a, b)), [b'\x28' * 3, b'\xff' * 3]))): img[r].append([b''.join(tab[c] for c in x[y * w:y * w + w]) for y in range(h)])
        print('NTSC frame %d next to PAL frame %s' % (i, j))
    raw = b''.join(b'\0' + b'\0\0\0\0\0\0'.join(c[y] for c in row) for row in img for y in range(h)); W = len(o.frames) * (w + 2) - 2; z = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    open(o.out, 'wb').write(b'\x89PNG\r\n\x1a\n' + z(b'IHDR', struct.pack('>IIBBBBB', W, 3 * h, 8, 2, 0, 0, 0)) + z(b'IDAT', zlib.compress(raw)) + z(b'IEND', b''))

if __name__ == '__main__':
    A = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); S = A.add_subparsers(dest='do', required=True); hx = lambda x: int(x.lstrip('$'), 16)
    c = S.add_parser('cap'); c.add_argument('model', choices=list(n.MACHINES)); c.add_argument('disk'); c.add_argument('out'); c.add_argument('start', type=hx); c.add_argument('frame', type=hx); c.add_argument('count', type=int)
    c.add_argument('--after', type=float, default=0); c.add_argument('--limit', type=float, default=700); c.add_argument('--border', type=int, default=20); c.add_argument('--press', type=presses, default=[]); c.add_argument('--poke', type=lambda x: [tuple(hx(v) for v in q.split('=')) for q in x.split(',')], default=[])
    for name in ('cmp', 'pic'):
        c = S.add_parser(name); c.add_argument('pal'); c.add_argument('ntsc')
        if name == 'pic': c.add_argument('out'); c.add_argument('frames', type=int, nargs='+')
        else: c.add_argument('--ok', type=int, default=0); c.add_argument('--top', type=int, default=20)
        c.add_argument('--step', type=lambda x: [hx(v) for v in x.split(',')]); c.add_argument('--window', type=int); c.add_argument('--box', type=lambda x: tuple(map(int, x.split(',')))); c.add_argument('--ignore')
    o = A.parse_args(); sys.exit(dict(cap=cap, cmp=cmp, pic=pic)[o.do](o))
