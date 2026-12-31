#!/usr/bin/env python3
"""u64cap.py : record the picture and sound of an Ultimate 64 over the network, and check them.
  export U64=ADDRESS                     as for u64.sh. Never write it into a file you deliver.
  u64cap.py record SECONDS DIR           video and audio into DIR (about 3 MB a second). Changes nothing in the
                                         machine: the running program goes on, both streams are stopped at the end
  u64cap.py look DIR                     lost frames, still stretches, and one-frame glitches with their times
  u64cap.py pic DIR SECOND OUT.png [N]   N consecutive frames (default 1) from that time on, 4 side by side
  u64cap.py pitch DIR SECOND HZ          the frequency really played within 2 semitones of HZ, in the 0.1 s from that time on;
                                         overtones of lower notes count too, so pick a moment when the note sounds
The machine sends UDP to ports 11000 (video) and 11001 (audio) of this computer; a firewall may ask.
A "glitch" is a row that changes for one frame and then changes back. Flashes made on purpose are
listed too, so look at the picture, or compare with the PAL original.
Tested in NTSC mode only. This is the machine's digital picture: no monitor, no RF, no composite colors."""
import array, collections, json, math, os, socket, struct, sys, threading, time, urllib.request, wave, zlib
PAL = bytes.fromhex('000000ffffff81333875cec88e3c9756ac4d2e2c9bedf1718e5029553800c46c714a4a4a7b7b7ba9ff9f706debb2b2b2')

def record(sec, d):
    host = os.environ.get('U64') or sys.exit('set U64 to the address of the machine')
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((host, 80)); me = s.getsockname()[0]; s.close()
    def put(p):
        r = json.load(urllib.request.urlopen(urllib.request.Request(f'http://{host}/v1/streams/{p}', method='PUT'), timeout=8))
        if r.get('errors'): sys.exit(f'{p.split("?")[0]}: {r["errors"]}')
    got, socks, stop = ([], []), [], []
    for port in (11000, 11001):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
        s.bind(('', port)); s.settimeout(.5); socks.append(s)
    def rx(s, l):
        while not stop:
            try: l.append(s.recv(2048))
            except socket.timeout: pass
    th = [threading.Thread(target=rx, args=x) for x in zip(socks, got)]
    for t in th: t.start()
    try:
        put(f'video:start?ip={me}'); put(f'audio:start?ip={me}'); time.sleep(sec)
    finally:
        for p in ('video:stop', 'audio:stop'):
            try: put(p)
            except (OSError, SystemExit) as e: print(f'WARNING: {p} failed, stop it in the menu of the machine: {e}')
        stop.append(1)
        for t in th: t.join()
    video = [p for p in got[0] if len(p) == 780]; audio = [p for p in got[1] if len(p) == 770]   # each stream opens with a stub
    if not video: sys.exit('no video arrived: firewall, or the machine is on another network?')
    frames, order = {}, []
    for p in video:                                       # header: packet, frame, line, width, lines, bits, encoding
        _, f, line, w, n, bits, enc = struct.unpack('<HHHHBBH', p[:12])
        if (w, bits, enc) != (384, 4, 0): sys.exit(f'unknown video format {w}, {bits}, {enc}')
        if f not in frames: frames[f] = {}; order.append(f)
        frames[f][line & 0x7fff] = p[12:]
    full = max(map(len, frames.values())); h = full * n; ok = [f for f in order if len(frames[f]) == full]
    os.makedirs(d, exist_ok=True); fps, rate = (59.826, 47940) if h < 260 else (50.125, 47983)
    with open(d + '/video.raw', 'wb') as o:
        for f in ok: o.write(b''.join(frames[f][k] for k in sorted(frames[f])))
    first = ok[0]; json.dump(dict(height=h, fps=fps, numbers=[(f - first) & 0xffff for f in ok]), open(d + '/meta.json', 'w'))
    lost = sum((struct.unpack('<H', b[:2])[0] - struct.unpack('<H', a[:2])[0] - 1) & 0xffff for a, b in zip(audio, audio[1:]))
    with wave.open(d + '/audio.wav', 'wb') as o:
        o.setnchannels(2); o.setsampwidth(2); o.setframerate(rate); o.writeframes(b''.join(p[2:] for p in audio))
    print(f'{len(ok)} frames of 384x{h} ({"NTSC" if h < 260 else "PAL"}), {len(order) - len(ok)} incomplete; {len(audio)} audio packets, {lost} lost')

def load(d):
    m = json.load(open(d + '/meta.json')); size = 192 * m['height']; b = open(d + '/video.raw', 'rb').read()
    return m, [b[i:i + size] for i in range(0, len(b), size)]

def look(d):
    m, fr = load(d); num, h, fps = m['numbers'], m['height'], m['fps']; at = lambda i: f'{num[i] / fps:.2f}'
    print(f'{len(fr)} frames, {num[-1] + 1 - len(fr)} lost on the network, {len(set(fr))} different pictures')
    runs, start = [], 0
    for i in range(1, len(fr) + 1):
        if i == len(fr) or fr[i] != fr[start]:
            if i - start >= 30: runs.append(f'{at(start)}-{at(i - 1)}')
            start = i
    print('still for half a second or more (s):', ', '.join(runs) or 'never')
    bad = []
    for i in range(1, len(fr) - 1):
        a, b, c = fr[i - 1:i + 2]
        if a == b or b == c or num[i + 1] - num[i - 1] != 2: continue
        rows = [r for r in range(h) if a[r * 192:r * 192 + 192] == c[r * 192:r * 192 + 192] != b[r * 192:r * 192 + 192]]
        cut = sum(a[r * 192:r * 192 + 192] != c[r * 192:r * 192 + 192] for r in range(h)) > h // 2
        if rows: bad.append((i, rows, cut))
    print(f'one-frame glitches: {len(bad)}')
    for i, r, cut in bad[:25]: print(f'  {at(i)} s: {len(r)} rows, {r[0]}-{r[-1]} from the top' + (' (most of the picture changes here: probably a new scene or fast motion)' if cut else ''))
    if len(bad) > 25: print('  ... many: probably an effect that alternates pictures')

def pic(d, sec, out, n=1):
    m, fr = load(d); h = m['height']; i = min(range(len(fr)), key=lambda i: abs(m['numbers'][i] / m['fps'] - sec)); fr = fr[i:i + n]
    cols = min(4, len(fr)); rgb = [bytes(PAL[(x & 15) * 3:(x & 15) * 3 + 3] + PAL[(x >> 4) * 3:(x >> 4) * 3 + 3]) for x in range(256)]
    data = bytearray()
    for r in range(0, len(fr), cols):
        for y in range(h):
            data.append(0)                                # PNG: no filter
            for c in range(cols):
                data += b''.join(rgb[x] for x in fr[r + c][y * 192:y * 192 + 192]) if r + c < len(fr) else bytes(1152)
    ch = lambda t, b: struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b))
    size = struct.pack('>IIBBBBB', 384 * cols, h * -(-len(fr) // cols), 8, 2, 0, 0, 0)
    open(out, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', size) + ch(b'IDAT', zlib.compress(bytes(data))) + ch(b'IEND', b''))
    print(f'{out}: {len(fr)} frame(s) from {m["numbers"][i] / m["fps"]:.2f} s')

def pitch(d, sec, hz):
    w = wave.open(d + '/audio.wav'); rate = w.getframerate(); n = rate // 10; w.setpos(min(int(sec * rate), max(0, w.getnframes() - n)))
    x = array.array('h', w.readframes(n)); x = [(x[i] + x[i + 1]) * (1 - math.cos(math.pi * i / n)) for i in range(0, len(x) - 1, 2)]
    def power(f):
        k = 2 * math.cos(2 * math.pi * f / rate); a = b = 0
        for v in x: a, b = v + k * a - b, a
        return a * a + b * b - k * a * b
    best = max((hz * 2 ** (c / 1200) for c in range(-200, 201, 10)), key=power)
    best = max((best * 2 ** (c / 1200) for c in range(-10, 11)), key=power)
    if power(best) < 1e9: sys.exit('nothing to hear near that frequency')
    print(f'{best:.1f} Hz, {1200 * math.log2(best / hz):+.0f} cents from {hz:g}')

a = sys.argv[1:]
try:
    if a[0] == 'record': record(float(a[1]), a[2])
    elif a[0] == 'look': look(a[1])
    elif a[0] == 'pic': pic(a[1], float(a[2]), a[3], int(a[4]) if len(a) > 4 else 1)
    elif a[0] == 'pitch': pitch(a[1], float(a[2]), float(a[3]))
    else: raise IndexError
except (IndexError, ValueError) as e: sys.exit(__doc__ if isinstance(e, IndexError) else f'{e}\n{__doc__}')
