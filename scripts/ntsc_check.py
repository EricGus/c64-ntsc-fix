#!/usr/bin/env python3
"""ntsc_check.py : will this PAL Commodore 64 program work on NTSC machines, and if not, where does it need work?

  python3 ntsc_check.py PROGRAM.prg|DISK.d64 [options]

It runs the program in VICE as a PAL and as an NTSC C64, compares what the code really did, and writes a report
(PROGRAM_ntsc-report.html, with pictures) that says what breaks, where, why, and what usually helps. It changes nothing.

  --seconds N     how much of the program to run, in C64 seconds (default 120)
  --labels FILE   label file of your assembler (VICE format, or lines like  name = $c000); names then appear in the report
  --press LIST    keys to press and when, in seconds:  SPACE@12,D@20,FIRE@30  (also RETURN, F1 ...; joystick in port 2:
                  FIRE JOYUP JOYDOWN JOYLEFT JOYRIGHT; in port 1: FIRE1 JOYUP1 ...)
  --disk LIST     disks to put into the drive and when:  side2.d64@150,side3.d64@400  (seconds; after the program has asked)
  --pal FILE      to check a finished fix: this original runs as PAL, PROGRAM as NTSC. --pal-disk LIST: its other disks
  --quick         skip the second run, which finds code that runs only on NTSC (half the time)
  --out FILE      where to write the report        --json FILE   the findings as data, for scripts
  --vice PATH     the x64sc program, if it isn't found (or set VICE)
  --model NAME    ntsc (default), newntsc or oldntsc

Needs Python 3.7+ and VICE 3.6+ with its ROMs, nothing else. Exit code: 0 nothing serious found, 1 something will break
or probably does, 2 the check itself failed. It judges only code that ran: "nothing found" is not a promise.
"""
import argparse, base64, bisect, collections, html, json, math, multiprocessing, os, re, shutil, socket, struct, subprocess, sys, tempfile, time, zlib

HISTORY = 40000
MACHINES = {'c64': (312, 63, 985248), 'ntsc': (263, 65, 1022727), 'newntsc': (263, 65, 1022727), 'oldntsc': (262, 64, 1022727)}
WATCH = ['d011', 'd012', 'd015', 'd018', 'd01a', 'dc04 dc07', 'dc0d', 'dd04 dd07', 'dd0d', 'd404', 'd40b', 'd412', 'd418', 'fffe ffff']
PALETTE = bytes.fromhex('000000ffffff883932 67b6bd8b3f9655a04940318dbfce728b5429574200b86962505050787878 94e0897869c49f9f9f'.replace(' ', ''))

# ---------------------------------------------------------------- 6502 disassembly
N = ('BRK ORA JAM SLO NOP ORA ASL SLO PHP ORA ASL ANC NOP ORA ASL SLO BPL ORA JAM SLO NOP ORA ASL SLO CLC ORA NOP SLO NOP ORA ASL SLO '
     'JSR AND JAM RLA BIT AND ROL RLA PLP AND ROL ANC BIT AND ROL RLA BMI AND JAM RLA NOP AND ROL RLA SEC AND NOP RLA NOP AND ROL RLA '
     'RTI EOR JAM SRE NOP EOR LSR SRE PHA EOR LSR ALR JMP EOR LSR SRE BVC EOR JAM SRE NOP EOR LSR SRE CLI EOR NOP SRE NOP EOR LSR SRE '
     'RTS ADC JAM RRA NOP ADC ROR RRA PLA ADC ROR ARR JMP ADC ROR RRA BVS ADC JAM RRA NOP ADC ROR RRA SEI ADC NOP RRA NOP ADC ROR RRA '
     'NOP STA NOP SAX STY STA STX SAX DEY NOP TXA ANE STY STA STX SAX BCC STA JAM SHA STY STA STX SAX TYA STA TXS TAS SHY STA SHX SHA '
     'LDY LDA LDX LAX LDY LDA LDX LAX TAY LDA TAX LXA LDY LDA LDX LAX BCS LDA JAM LAX LDY LDA LDX LAX CLV LDA TSX LAS LDY LDA LDX LAX '
     'CPY CMP NOP DCP CPY CMP DEC DCP INY CMP DEX SBX CPY CMP DEC DCP BNE CMP JAM DCP NOP CMP DEC DCP CLD CMP NOP DCP NOP CMP DEC DCP '
     'CPX SBC NOP ISC CPX SBC INC ISC INX SBC NOP SBC CPX SBC INC ISC BEQ SBC JAM ISC NOP SBC INC ISC SED SBC NOP ISC NOP SBC INC ISC').split()
def mode(op):
    lo, hi = op & 31, op >> 5
    if op == 0x20: return 'abs'
    if op == 0x6c: return 'ind'
    if op in (0x96, 0x97, 0xb6, 0xb7): return 'zpy'
    if op in (0x9e, 0x9f, 0xbe, 0xbf): return 'aby'
    if lo in (0, 2): return 'imm' if hi >= 4 and (lo == 0 or op in (0x82, 0xa2, 0xc2, 0xe2)) else 'imp'
    return ('', 'izx', '', 'izx', 'zp', 'zp', 'zp', 'zp', 'imp', 'imm', 'imp', 'imm', 'abs', 'abs', 'abs', 'abs', 'rel', 'izy', 'imp', 'izy',
            'zpx', 'zpx', 'zpx', 'zpx', 'imp', 'aby', 'imp', 'aby', 'abx', 'abx', 'abx', 'abx')[lo]
MODE = [mode(i) for i in range(256)]
SIZE = {'imp': 1, 'abs': 3, 'abx': 3, 'aby': 3, 'ind': 3}
LEN = [SIZE.get(m, 2) for m in MODE]
FORM = {'imp': '', 'imm': ' #$%02X', 'zp': ' $%02X', 'zpx': ' $%02X,X', 'zpy': ' $%02X,Y', 'izx': ' ($%02X,X)', 'izy': ' ($%02X),Y',
        'abs': ' $%04X', 'abx': ' $%04X,X', 'aby': ' $%04X,Y', 'ind': ' ($%04X)', 'rel': ' $%04X'}
def dis(pc, b):
    m = MODE[b[0]]; f = FORM[m]
    if not f: return N[b[0]]
    v = b[1] if LEN[b[0]] == 2 else b[1] | b[2] << 8
    if m == 'rel': v = (pc + 2 + (v ^ 128) - 128) & 0xffff
    return N[b[0]] + f % v
STORES = {op for op in range(256) if N[op] in ('STA', 'STX', 'STY', 'SAX', 'INC', 'DEC', 'ASL', 'LSR', 'ROL', 'ROR', 'DCP', 'ISC', 'SLO', 'SRE', 'RLA', 'RRA') and MODE[op] in ('abs', 'abx', 'aby')}
# how many cycles after its start an instruction writes (for RMW the last write)
WRITE_AT = {op: (5 if MODE[op] == 'abs' else 6) if N[op] not in ('STA', 'STX', 'STY', 'SAX') else 3 if MODE[op] == 'abs' else 4 for op in STORES}

# ---------------------------------------------------------------- running VICE
def find_vice(p):
    import glob
    if p and not os.path.isfile(p): raise SystemExit('no such file: ' + p)
    for c in [p, os.environ.get('VICE'), shutil.which('x64sc')] + sorted(glob.glob('/Applications/vice*/bin/x64sc'), reverse=True) + \
            [os.path.join(d, 'x64sc.exe') for r in ('C:/', os.environ.get('ProgramFiles', 'C:/Program Files')) for d in glob.glob(r + '/*VICE*/bin')]:
        if c and os.path.isfile(c): return c
    raise SystemExit('VICE (x64sc) not found. Say where it is: --vice /path/to/x64sc')

def free_port():
    k = socket.socket(); k.bind(('127.0.0.1', 0)); p = k.getsockname()[1]; k.close(); return p

class Vice:
    """one emulated C64, steered through VICE's binary monitor"""
    def __init__(s, exe, model, prog, seconds, disks=(), save=None):
        s.dir = tempfile.mkdtemp(prefix='ntsc_check_'); s.model = model
        prog = shutil.copy(prog, os.path.join(s.dir, 'program' + os.path.splitext(prog)[1].lower()))   # it may write to its disk
        s.disks = [(t, shutil.copy(d, os.path.join(s.dir, 'disk%d%s' % (i, os.path.splitext(d)[1].lower())))) for i, (t, d) in enumerate(disks)]
        port, s.text = free_port(), free_port() if disks else 0
        mon = os.path.join(s.dir, 'mon'); s.log = os.path.join(s.dir, 'log')
        s.map = os.path.join(s.dir, 'map')
        with open(mon, 'w') as f:                                           # save: (address, hits), when to store which addresses ran so far
            if save: f.write('trace exec %04x\nignore 1 %x\ncommand 1 "memmapsave \\"%s\\" 1 ; delete 1"\n' % (save[0], save[1] - 1, s.map))
            else: f.write(''.join('trace store %s\n' % a for a in WATCH) + 'trace load 02a6\n')
        s.cycles = int(seconds * MACHINES[model][2])
        s.p = subprocess.Popen([os.path.abspath(exe), '-default', '-model', model, '-warp', '-seed', '1', '-jamaction', '2', '-sounddev', 'dummy', '-drive8truedrive', '-autostartprgmode', '1',
            '-moncommands', mon, '-monlog', '-monlogname', s.log, '-monchislines', str(HISTORY), '-binarymonitor', '-binarymonitoraddress',
            'ip4://127.0.0.1:%d' % port, '-VICIIborders', '1', '-limitcycles', str(s.cycles)] + (['-remotemonitor', '-remotemonitoraddress', 'ip4://127.0.0.1:%d' % s.text] if disks else []) + ['-autostart', prog], cwd=s.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        s.rid = 0; s.jammed = s.stopped = False
        for _ in range(150):
            try: s.c = socket.create_connection(('127.0.0.1', port), 2); break
            except OSError:
                if s.p.poll() is not None: break
                time.sleep(.1)
        else: s.close()
        if not hasattr(s, 'c'): s.close(); raise RuntimeError('VICE did not start (%s). Is it version 3.6 or newer, with its ROMs?' % model)
        s.c.settimeout(60); s.buf = bytearray()
    def read(s, n):
        while len(s.buf) < n:
            d = s.c.recv(1 << 20)
            if not d: raise EOFError
            s.buf += d
        d = bytes(s.buf[:n]); del s.buf[:n]; return d
    def cmd(s, k, body=b''):
        s.rid += 1; s.c.sendall(struct.pack('<BBIIB', 2, 2, len(body), s.rid, k) + body)
        while True:
            h = s.read(12); _, _, n, kind, err, r = struct.unpack('<BBIBBI', h); b = s.read(n)
            if kind == 0x62: s.stopped = True
            if kind == 0x61: s.jammed = True                                # the processor hit a JAM instruction; VICE waits
            if r == s.rid:
                if err: raise RuntimeError('VICE refused command $%02X (error $%02X)' % (k, err))
                return b
    def poll(s):
        """has a checkpoint stopped the machine? Asking for the checkpoint list would stop it, so just look at what came in"""
        import select
        while not s.stopped and (s.buf or select.select([s.c], [], [], .002)[0]):
            h = s.read(12); s.read(struct.unpack_from('<I', h, 2)[0])
            if h[6] == 0x62: s.stopped = True
            if h[6] == 0x61: s.jammed = True
    def mem(s, a, b, bank=0): return s.cmd(1, struct.pack('<BHHBH', 0, a, b, 0, bank))[2:]
    def swap(s, disk):
        """put another disk in. Only VICE's text monitor can do that. It also sends the whole log there, and VICE dies if
        the connection closes, so keep it open and read everything until the end"""
        import threading
        if not hasattr(s, 't'):
            s.t = socket.create_connection(('127.0.0.1', s.text), 5); s.t.settimeout(None)
            def drain():
                try:
                    while s.t.recv(1 << 20): pass
                except OSError: pass
            threading.Thread(target=drain, daemon=True).start()
        s.t.sendall(('attach "%s" 8\n' % disk.replace('\\', '/')).encode()); time.sleep(.2); s.t.sendall(b'x\n'); time.sleep(.1); s.cmd(0xaa)
    def close(s, keep=False):
        try: s.c.settimeout(3); s.cmd(0xbb)                                 # ask VICE to quit
        except Exception: pass
        try: s.c.close()
        except (AttributeError, OSError): pass
        try: s.p.wait(3)
        except subprocess.TimeoutExpired: pass
        if s.p.poll() is None or os.name == 'posix':                        # x64sc can be a script that starts the real program
            try: os.killpg(s.p.pid, 9) if os.name == 'posix' else s.p.kill()
            except OSError: pass
        s.p.wait()
        if not keep: shutil.rmtree(s.dir, ignore_errors=True)

HIST = struct.Struct('<x2x' + 'xxH' * 8 + 'Q' + 'x4s')         # PC A X Y SP FL $00 $01, clock, instruction bytes
LOGRE = re.compile(r'^\.C:([0-9a-f]{4})  ((?:[0-9A-F]{2} ){1,3}).*?A:(..) X:(..) Y:(..) SP:(..) \S+ +(\d+)$')
HEADRE = re.compile(r'^#(\d+) \(Trace +(\w+) (\w+)\) +(\d+)/\$\w+, +(\d+)/')

def window(raw, ram, rom):
    """boil one history dump down to what the checks need"""
    code = {}; stores = []; ptr = []; reads = []; jam = None; tab = set(); polls = collections.defaultdict(list); keys = False; bus = 0; timer = set(); first = last = None; prev = None; pend = None
    for pc, a, x, y, sp, fl, p0, p1, clk, b in HIST.iter_unpack(raw):
        if clk == 0: continue
        if first is None: first = clk
        last = clk; op = b[0]
        if N[op] == 'JAM': jam = pc; break
        if pend:                                                            # the instruction after LDA $D012 may be the compare
            if op in (0xc9, 0xe0, 0xc0): pend[2] = b[1]
            pend = None
        if 0xed00 <= pc < 0xeec0 and p1 & 2: bus += 1                       # the KERNAL talks to the drive
        if pc >= 0xa000 and p1 & 2 and (pc >= 0xe000 or pc < 0xc000 and p1 & 1) and rom[pc:pc + LEN[op]] == b[:LEN[op]]: prev = b; continue
        if pc not in code: code[pc] = b[:LEN[op]]
        if LEN[op] == 2 and op in (0xa5, 0xa6, 0xa4) and b[1] in (0xc5, 0xc6, 0xcb): keys = True
        if LEN[op] != 3: prev = b; continue
        ad = b[1] | b[2] << 8; m = MODE[op]
        if m == 'abx': ad += x
        elif m == 'aby': ad += y
        ad &= 0xffff
        if ad in (0xdc00, 0xdc01) and op not in STORES or op == 0x20 and ad == 0xffe4: keys = True
        if ad in (0xdc00, 0xdc01) and op not in STORES and p1 & 3 and p1 & 4: polls[ad, pc].append(clk)
        if ad == 0xdd00 and op not in STORES: bus += 1
        if ad in (0xdc04, 0xdc05, 0xdc06, 0xdc07, 0xdd04, 0xdd05, 0xdd06, 0xdd07) and op not in STORES: timer.add(ad)
        if op in STORES:
            if (0xd000 <= ad < 0xd420 or ad in (0xdc04, 0xdc05, 0xdc06, 0xdc07, 0xdd04, 0xdd05, 0xdd06, 0xdd07)) and p1 & 3 and p1 & 4:
                v = {'STA': a, 'STX': x, 'STY': y}.get(N[op], -1); stores.append((clk + WRITE_AT[op], pc, b[:3], ad, v))
            elif ad & 0x3f8 == 0x3f8 and ad < 0xfffa: ptr.append((clk + WRITE_AT[op], pc, ad, {'STA': a, 'STX': x, 'STY': y}.get(N[op], -1)))   # may be a sprite pointer
        elif ad in (0xd011, 0xd012) and p1 & 3 and p1 & 4 and m == 'abs':
            pend = [clk, pc, None, ad, b[:3]]
            if N[op][:2] == 'CP' or N[op] == 'CMP': pend[2] = {'CMP': a, 'CPX': x, 'CPY': y}[N[op]]; reads.append(pend); pend = None
            else: reads.append(pend)
        elif m in ('abx', 'aby') and N[op] in ('LDA', 'LDX', 'LDY', 'ADC', 'SBC', 'LAX'): tab.add(ad)
        prev = b
    return dict(first=first, last=last, code=code, stores=stores, ptr=ptr, reads=[tuple(r) for r in reads], tab=tab, keys=keys, polls=dict(polls), bus=bus, timer=timer, jam=jam)

def work(job):
    """run one machine; returns everything the comparison needs"""
    exe, model, prog, seconds, fire, disks = job
    try: v = Vice(exe, model, prog, seconds, disks)
    except Exception as e: return dict(error=str(e))
    try: return drive(v, model, seconds, fire)
    except Exception as e: return dict(error='%s: %s' % (model, e))
    finally: v.close()

def cover(job):
    """a second run, only to learn which addresses ran as code (one byte per address, bit 0 = ran from RAM); None if VICE can't tell"""
    exe, model, prog, seconds, fire, disks, save = job; v = None
    try:
        v = Vice(exe, model, prog, seconds, disks, save)
        if fire or disks: drive(v, model, seconds, fire)
        else: v.p.wait(60 + seconds)
    except Exception: pass                                                  # drive() finds no log in this run: expected
    try:
        with open(next(f for f in (v.map + '.pcx', v.map) if os.path.isfile(f)), 'rb') as f: d = f.read()
        out = bytearray(); i = 128
        while len(out) < 65536:
            if d[i] >= 0xc0: out += bytes([d[i + 1]]) * (d[i] & 63); i += 2
            else: out.append(d[i]); i += 1
        return bytes(out[:65536])
    except Exception: return None
    finally:
        if v: v.close()

def when(R, t):
    """a moment near t that a second run can find again: (address, how many times it had run by then)"""
    C = collections.defaultdict(list); B = collections.defaultdict(set)
    for e in R['ev']:
        B[e[3]].add(e[4])
        if e[0] <= t: C[e[3]].append(e[0])
    good = [(c[-1] < t - R['hz'], -len(c), pc) for pc, c in C.items() if len(c) > 50 and len(B[pc]) == 1 and next(iter(B[pc]))[0] in (0x8d, 0x8e, 0x8c) and len(c) < 100 * R['end'] / R['hz']]
    return (min(good)[2], len(C[min(good)[2]])) if good and not min(good)[0] else None

def drive(v, model, seconds, fire):
    lines, cpl, hz = MACHINES[model]; W = []; rom = None; clk = 0; step = max(1.0, seconds / 110) * hz; fire = sorted([(t, k, None) for t, k in fire] + [(t, None, d) for t, d in v.disks], key=lambda x: x[0]); pressed = []; pace = 25e6
    rom = v.mem(0, 0xffff, 2)
    try:
        while True:
            h = v.cmd(0x86, struct.pack('<BI', 0, HISTORY)); n = struct.unpack_from('<I', h)[0]; raw = h[4:4 + n * HIST.size]
            now = struct.unpack_from('<Q', h, len(h) - 13)[0] if n else 0
            crash = v.jammed or n and N[h[4 + (n - 1) * HIST.size + HIST.size - 4]] == 'JAM'
            if now - clk >= step * .5 or crash and now:
                ram = v.mem(0, 0xffff, 1); io = v.mem(0xd000, 0xd02e); d = v.cmd(0x84, b'\1\0'); v.cmd(0xaa)
                pace = max(3e6, .5 * pace + .5 * (now - clk) / max(.02, time.time() - t)) if clk else pace
                clk = now; t = time.time()
                w = window(raw, ram, rom); w.update(clk=now, ram=zlib.compress(ram, 1), io=io, shot=zlib.compress(d, 1)); W.append(w)
                if crash:
                    q = v.cmd(0x31, b'\0'); w['jam'] = next(q[i + 2] | q[i + 3] << 8 for i in range(2, len(q) - 3, 4) if q[i + 1] == 3); break
            else: v.cmd(0xaa); t = time.time() if not clk else t
            if fire and now > fire[0][0] * hz:
                _, key, disk = fire.pop(0)
                if key: pressed.append((round(now / hz, 1), key, press(v, key, hz)))
                else: v.swap(disk)
            wait = (clk + step - now) / pace
            time.sleep(min(.5, max(.01, (fire[0][0] * hz - now) / pace / 2 if fire and fire[0][0] * hz < clk + step else wait)))
    except (EOFError, ConnectionError, BrokenPipeError): pass
    if W and W[-1]['jam'] is not None: v.close(keep=True)
    else:
        try: v.p.wait(20)
        except subprocess.TimeoutExpired: pass
    ev, sees = parse(v.log, rom)
    if not W: raise RuntimeError('VICE ended at once. Is this really a C64 program or disk?')
    if clk < v.cycles * .8 and W[-1]['jam'] is None: raise RuntimeError('VICE ended early, at %.0f of %.0f seconds' % (clk / hz, seconds))
    ph = 0
    for e in ev[:1]: ph = (e[1] * cpl + e[2] - e[0]) % (lines * cpl)
    return dict(model=model, lines=lines, cpl=cpl, hz=hz, phase=ph, ev=ev, win=W, end=clk, detects=sees, press=pressed)

KEYS = {k: (r, c) for r, row in enumerate(('DEL RETURN RIGHT F7 F1 F3 F5 DOWN', '3 W A 4 Z S E SHIFT', '5 R D 6 C F T X', '7 Y G 8 B H U V', '9 I J 0 M K O N',
    '+ P L - . : @ COMMA', 'POUND * ; HOME RSHIFT = UP /', '1 LEFTARROW CTRL 2 SPACE CBM Q STOP')) for c, k in enumerate(row.split())}
JOY = {k + e: (a, b) for k, b in (('FIRE', 4), ('JOYUP', 0), ('JOYDOWN', 1), ('JOYLEFT', 2), ('JOYRIGHT', 3)) for e, a in (('', 0xdc00), ('1', 0xdc01))}
def press(v, key, hz):
    """hold a key or a joystick switch for 0.15 seconds; returns how often the program saw it. VICE's monitor can only fill the KERNAL's keyboard buffer,
    which many programs never look at, and its simulated joystick also pulls the unused lines low, which games that compare the whole byte don't take for a
    joystick. So stop at every read of the port and change what the program gets to see"""
    now = lambda: struct.unpack_from('<Q', v.cmd(0x86, struct.pack('<BI', 0, 1)), 4 + 35)[0]
    port, col = JOY[key] if key in JOY else (0xdc01, KEYS[key][1]); row = None if key in JOY else KEYS[key][0]; seen = 0
    cp = struct.unpack_from('<I', v.cmd(0x12, struct.pack('<HHBBBBB', port, port, 1, 1, 1, 0, 0)))[0]; start = now(); quiet = 0
    while quiet < 20:
        v.stopped = False; v.cmd(0xaa); t = time.time()
        while not v.stopped and time.time() - t < .02: v.poll()
        if not v.stopped: quiet += 1
        h = v.cmd(0x86, struct.pack('<BI', 0, 1)); pc, a, x, y, sp, fl, p0, p1, clk, b = HIST.unpack_from(h, 4)
        if clk > start + .15 * hz: break
        n = N[b[0]]; reg = {'LDA': 0, 'AND': 0, 'LAX': 0, 'LDX': 1, 'LDY': 2, 'BIT': 0}.get(n)
        if not v.stopped or reg is None or MODE[b[0]] != 'abs' or b[1:3] != struct.pack('<H', port) or row is not None and v.mem(0xdc00, 0xdc00)[0] >> row & 1: continue
        q = v.cmd(0x31, b'\0'); R = {q[i + 1]: q[i + 2] | q[i + 3] << 8 for i in range(2, 2 + 4 * 8, 4)}; seen += 1
        if n == 'BIT': val = R[0]; f = R[5] & 0xfd | (0 if val & v.mem(port, port)[0] & ~(1 << col) else 2)
        else: val = R[reg] & ~(1 << col); f = R[5] & 0x7d | val & 0x80 | (0 if val else 2)
        v.cmd(0x32, struct.pack('<BHBBHBBH', 0, 2, 3, reg, val, 3, 5, f))
    v.cmd(0x13, struct.pack('<I', cp)); return seen

def parse(path, rom):
    """the log of writes to the watched registers: (clock, line, cycle, pc, bytes, address, value, SP)"""
    ev = []; sees = set(); head = None
    with open(path, errors='replace') as f:
        for l in f:
            if l[:1] == '#': head = HEADRE.match(l); continue
            if head is None or l[:3] != '.C:': continue
            m = LOGRE.match(l)
            if not m: head = None; continue
            pc = int(m[1], 16); b = bytes.fromhex(m[2]); k = head; head = None
            if (pc >= 0xe000 or 0xa000 <= pc < 0xc000) and rom[pc:pc + len(b)] == b: continue
            if k[2] == 'load':
                if len(b) == 3 and b[1:] == b'\xa6\x02': sees.add(pc)      # not just code that happens to lie there
                continue
            if len(b) < 2: continue
            a, x, y = int(m[3], 16), int(m[4], 16), int(m[5], 16); mo = MODE[b[0]]
            ad = b[1] | b[2] << 8 if len(b) == 3 else int(k[3], 16)
            if mo == 'abx': ad += x
            elif mo == 'aby': ad += y
            ev.append((int(m[7]), int(k[4]), int(k[5]), pc, b, ad, {'STA': a, 'STX': x, 'STY': y, 'SAX': a & x}.get(N[b[0]], -1), int(m[6], 16)))
    ev.sort(key=lambda e: e[0])
    return ev, sees

# ---------------------------------------------------------------- the checks
SEV = ['will break', 'probably', 'worth a look']
class Report:
    def __init__(s, pal, nt, labels): s.pal, s.nt, s.labels = pal, nt, labels; s.items = {}; s.good = []; s.idle = ''
    def add(s, sev, kind, pc, title, why, advice, when=None, detail=''):
        k = (kind, pc); i = s.items.get(k)
        if i is None: i = s.items[k] = dict(severity=sev, kind=kind, pc=pc, title=title, why=why, advice=advice, times=[], detail=detail)
        i['severity'] = min(i['severity'], sev)
        if when is not None and all(abs(when - t) > 3 for t in i['times']): i['times'].append(round(when, 1))
    def sort(s): s.list = sorted(s.items.values(), key=lambda i: (i['severity'], i['times'][0] if i['times'] else 0))
    def name(s, a):
        if a is None: return ''
        i = bisect.bisect_right(s.labels[0], a) - 1
        if i >= 0 and a - s.labels[0][i] < 256: d = a - s.labels[0][i]; return s.labels[1][i] + ('+%d' % d if d else '') + ' ($%04X)' % a
        return '$%04X' % a

def lineof(R, clk): p = (clk + R['phase']) % (R['lines'] * R['cpl']); return p // R['cpl'], p % R['cpl']

def compares(R):
    """raster lines that interrupts were set to: yields (clock, pc, bytes, line, how long it stayed)"""
    lo = hi = None; on = False; cur = None
    for e in R['ev']:
        ad = e[5]
        if ad == 0xd01a: on = bool(e[6] & 1) if e[6] >= 0 else on; continue
        if ad not in (0xd011, 0xd012) or e[6] < 0: continue
        if e[4][:1] in (b'\x91', b'\x81'): continue        # STA (zp),Y runs over whole areas: RAM below the registers, not an interrupt line
        if ad == 0xd012: lo = e[6]
        else: hi = e[6] >> 7
        if lo is None or hi is None: continue
        if cur and on: yield cur + (e[0] - cur[0],)
        cur = (e[0], e[3], e[4], hi << 8 | lo)
    if cur and on: yield cur + (R['end'] - cur[0],)

def milestones(R):
    M = collections.OrderedDict()
    for e in R['ev']: M.setdefault((e[3], e[4]), e[0])
    for w in R['win']:
        for pc, b in w['code'].items(): M.setdefault((pc, b), w['first'])
    return M

def align(P, Q):
    """common first times on both machines, in the same order: maps PAL time to NTSC time"""
    a, b = milestones(P), milestones(Q); pts = sorted((t, b[k]) for k, t in a.items() if k in b)
    tails = []; idx = []; back = []
    for i, (_, y) in enumerate(pts):                                        # longest increasing run
        j = bisect.bisect_right(tails, y); back.append(idx[j - 1] if j else -1)
        if j == len(tails): tails.append(y); idx.append(i)
        else: tails[j] = y; idx[j] = i
    path = []; i = idx[-1] if idx else -1
    while i >= 0: path.append(pts[i]); i = back[i]
    return a, b, path[::-1]

def mapped(path, t):
    i = bisect.bisect_right(path, (t, 1 << 62))
    if not path: return t
    if i == 0: return path[0][1] - (path[0][0] - t)
    if i == len(path): return path[-1][1] + (t - path[-1][0])
    (a, c), (b, d) = path[i - 1], path[i]; return c + (d - c) * (t - a) / max(1, b - a)

def mapped_back(path, t):
    k = bisect.bisect_right([n for _, n in path], t) - 1
    return t if k < 0 else path[k][0] + t - path[k][1]

def loops(w):
    """polling loops on the raster in one window: {pc: (reads, longest time in one go, value waited for)}"""
    by = collections.defaultdict(list)
    for r in w['reads']: by[r[1]].append(r)
    out = {}
    for pc, L in by.items():
        run = L[0][0]; best = 0; ends = []
        for p, q in zip(L, L[1:]):
            if q[0] - p[0] > 60: ends.append((p, p[0] - run)); run = q[0]
            best = max(best, q[0] - run)
        out[pc] = (len(L), best, ends, L)
    return out

def check_progress(rep, a, b, path):
    P, Q = rep.pal, rep.nt
    jam = next((w for w in Q['win'] if w['jam'] is not None), None)
    if jam and not any(w['jam'] is not None for w in P['win'] if w['clk'] < mapped_back(path, jam['clk']) + 6 * P['hz']):
        rep.add(0, 'hang', jam['jam'], 'Crashes at about %.0f seconds on NTSC' % (jam['clk'] / Q['hz']), 'On NTSC the processor ran into an illegal instruction and stopped. On PAL it does not. Everything after that point could not be compared.',
            'The program ran off into data. Usual causes: a raster routine that jumps into a delay by the number of cycles and jumps too far, interrupts that pile up, or a loader that is too slow or too fast. Look at the other findings just before this moment.', jam['clk'] / Q['hz'])
        t = [x for x in path if x[1] <= jam['clk']]; i = rep.items['hang', jam['jam']]
        if sum(x['bus'] > 500 for x in Q['win'] if jam['clk'] - 4 * Q['hz'] < x['clk'] <= jam['clk']) > 1:
            i['title'] = 'Crashes while loading, at about %.0f seconds on NTSC' % (jam['clk'] / Q['hz'])
            i['advice'] = 'It was talking to the disk drive just before. A loader that moves bits by counted cycles has 3.7% less time on NTSC, so the first block arrives damaged and the unpacker runs off. Look for the time from each clock edge ($DD00 write) to the next read, and make the short steps one or two cycles longer. Compare the loaded memory with PAL.'
        return t[-1] if t else (0, 0)
    if not path: rep.add(0, 'hang', None, 'The program does not get going on NTSC', 'None of the code seen on PAL ran on NTSC.', 'Check the loader and the start-up code first.'); return None
    tp, tn = path[-1]; missing = [k for k, t in a.items() if k not in b and t > tp - 2 * P['hz']]; late = max(a.values())
    newest = max(b.values())
    if len(missing) < 12 or late - tp < 3 * P['hz'] or Q['end'] - newest < 5 * Q['hz']: return None
    # a one-screen program that still runs what PAL runs hasn't stopped: the rest is rarely used code, often in the music player
    now = set().union(*(x['code'] for x in Q['win'][-4:])); pal = set().union(*(x['code'] for x in P['win'][-4:]))
    if pal and len(now & pal) >= .9 * len(pal): return None
    w = Q['win'][-1]; where = None; span = w['last'] - w['first']
    hot = collections.Counter()
    for pc, (n, best, ends, L) in loops(w).items(): hot[pc] = best
    if hot and hot.most_common(1)[0][1] > Q['lines'] * Q['cpl'] * 1.05: where = hot.most_common(1)[0][0]
    if where:
        v = next((r[2] for r in w['reads'] if r[1] == where and r[2] is not None), None)
        why = 'On NTSC the processor is stuck in the loop at %s, which waits for a raster line%s. ' % (rep.name(where), '' if v is None else ' (compares with $%02X: line %d or %d)' % (v, v, 256 + v))
        adv = 'NTSC has lines 0-262 only. Wait for a line that exists on both machines, for example 250, or better: a raster interrupt.'
    else:
        why = 'On NTSC the program reaches %.0f seconds and then nothing new happens, while on PAL %d more pieces of code start. ' % (tn / Q['hz'], len(missing))
        adv = 'Usually a raster interrupt set to a line that does not exist on NTSC, so the chain of interrupts stops, or a wait for something the lost interrupt should have done. Look at the other findings around this time first.'
        cs = sorted(w['code'])
        if cs: where = cs[0] if len(cs) < 40 else None
    rep.add(0, 'hang', where, 'Stops at %.0f seconds on NTSC' % (tn / Q['hz']), why + 'Everything after that point could not be compared.', adv, tn / Q['hz'], code(w, where))
    return tp, tn

def code(w, pc, n=3):
    if pc is None: return ''
    L = sorted(w['code']); i = bisect.bisect_left(L, pc)
    return '\n'.join('%s $%04X  %s' % ('>' if a == pc else ' ', a, dis(a, w['code'][a])) for a in L[max(0, i - n):i + n + 2] if abs(a - pc) < 24)

def context(R, clk, pc):
    best = None
    for w in R['win']:
        if pc in w['code'] and (best is None or abs(w['clk'] - clk) < abs(best['clk'] - clk)): best = w
    return code(best, pc) if best else ''

def changed(rep, w, pc):
    """does the NTSC run have other code at this place at the same moment? Then the program takes care of it"""
    t = mapped(rep.path, w['clk']); a = zlib.decompress(w['ram'])[max(0, pc - 6):pc + 4]
    return any(pc in q['code'] and zlib.decompress(q['ram'])[max(0, pc - 6):pc + 4] != a or zlib.decompress(q['ram'])[max(0, pc - 6):pc + 4] != a and
               sum(x != y for x, y in zip(zlib.decompress(q['ram'])[max(0, pc - 40):pc + 40], zlib.decompress(w['ram'])[max(0, pc - 40):pc + 40])) < 24
               for q in rep.nt['win'] if abs(q['clk'] - t) < 6 * rep.nt['hz'])

def check_lines(rep, path, stop):
    P, Q = rep.pal, rep.nt; L = Q['lines']; ok = collections.defaultdict(set); gone = set(); judged = set()
    # replaced before the beam could have got there, even with 312 lines: not meant as an interrupt (code that rewrites $D011 on every line)
    brief = lambda R, clk, ln, dur: dur < 200 or dur < .9 * R['cpl'] * ((ln - lineof(R, clk)[0]) % 312)
    for clk, pc, by, ln, dur in compares(Q):
        if brief(Q, clk, ln, dur): continue
        ok[pc].add(ln)
        if L <= ln < 312: rep.add(0, 'line', pc, 'Raster interrupt on line %d' % ln, 'NTSC has only lines 0-%d. This interrupt never comes, so whatever it should do or start does not happen.' % (L - 1),
            'If the work is not tied to a place on the screen, use a line both machines have: 250 or so, or 14-40 (hidden on NTSC). Remember to clear bit 7 of $D011.', clk / Q['hz'], context(Q, clk, pc))
    for clk, pc, by, ln, dur in compares(P):
        if not L <= ln < 312 or pc in ok or brief(P, clk, ln, dur): continue
        w = min((x for x in P['win'] if x['clk'] >= clk), key=lambda x: x['clk'], default=P['win'][-1])
        if not stop and changed(rep, w, pc): judged.add((pc, by)); continue
        if rep.fixed and (pc, by) in judged: continue                       # a program that starts over: the same code was fine the first time
        past = any(t > clk + P['hz'] for t, _ in path[-20:-10])             # NTSC got well past this without it: maybe on purpose
        if past and rep.fixed: gone.add(ln); judged.add((pc, by)); continue
        rep.add(0 if stop and not past else 2, 'line', pc, 'Raster interrupt on line %d' % ln, ('The NTSC run went on without setting this one. That is fine if the program has its own way for NTSC. If not, something is skipped here: NTSC has only lines 0-%d.' if past else 'Seen in the PAL run only; the NTSC run did not get here. NTSC has only lines 0-%d, so this interrupt would never come.') % (L - 1),
            'If the work is not tied to a place on the screen, use a line both machines have: 250 or so, or 14-40 (hidden on NTSC). Remember to clear bit 7 of $D011.', clk / P['hz'], context(P, clk, pc))
    if gone: rep.good.append('The original uses interrupts on lines NTSC does not have (%s). The fixed version runs on without them.' % (', '.join(map(str, sorted(gone))) if len(gone) < 7 else '%d of them, %d-%d' % (len(gone), min(gone), max(gone))))

def check_waits(rep, stop):
    P, Q = rep.pal, rep.nt; L = Q['lines']; long = set(); hang = rep.items.get(('hang', next((k[1] for k in rep.items if k[0] == 'hang'), None)))
    for w in P['win']: long |= {pc for pc, x in loops(w).items() if x[1] > 312 * 63}
    goes = max([w['first'] for w in Q['win'] if w['code']] or [0]) if not stop else 0
    for w in Q['win']:
        for pc, (n, best, ends, _) in loops(w).items():
            if pc not in long and not (hang and hang['pc'] and abs(hang['pc'] - pc) < 24) and best > L * Q['cpl'] * 1.05:
                once = goes > w['clk'] + 3 * Q['hz'] and sum(pc in x['code'] for x in Q['win']) == 1    # it got out again and never came back
                rep.add(2 if once else 0, 'wait', pc, 'Long wait for a raster line, once' if once else 'Endless or very long wait for a raster line', 'On NTSC this loop ran for more than a whole frame without finding its line.' + (' The program went on afterward; some programs test the machine this way.' if once else ''),
                    'Wait for a line below 263, and make sure no interrupt hides the few lines it accepts.', w['clk'] / Q['hz'], code(w, pc))
    per = collections.defaultdict(list)
    for w in P['win']:
        for pc, (n, best, ends, _) in loops(w).items():
            for r, d in ends:
                if d > 40 and r[2] is not None and r[3] == 0xd012: per[pc].append((lineof(P, r[0] + 3)[0], r[2], w))
    for pc, E in per.items():
        hit = [e for e in E if e[0] >= L and e[0] & 255 == e[1]]
        if len(hit) < 2 or len(hit) < .8 * len(E): continue
        ln, v, w = hit[0]
        if any(pc in x['code'] and x['code'][pc] != w['code'].get(pc) for x in Q['win']): continue
        low = 'A loop that looks only at $D012 then matches line %d, much later in the picture' % (ln - 256)
        if hang and hang['pc'] and abs(hang['pc'] - pc) < 24: hang['title'] += ', waiting for line %d' % ln; continue
        rep.add(1, 'wait', pc, 'Waits for line %d' % ln, 'NTSC has only lines 0-%d. %s; one that also checks bit 7 of $D011 never ends.' % (L - 1, low),
            'Wait for a line both machines have. For "once per frame" 250 is a good choice.', w['clk'] / P['hz'], code(w, pc))

def check_timers(rep, stop):
    P, Q = rep.pal, rep.nt; frame = 312 * 63
    def latches(R):
        out = collections.OrderedDict(); part = {}; cur = {}; irq = {0xdc: 0, 0xdd: 0}
        read = [(w['clk'], a & 0xfffe) for w in R['win'] for a in w['timer']]
        def done(base, now):
            if base in cur and now - cur[base][2] > 40000:
                b, v, clk, pc, used = cur.pop(base)
                if pc not in out or used and not out[pc][3]: out[pc] = (b, v, clk, used or any(clk < t < now and a == base for t, a in read))
        for e in R['ev']:
            if e[5] & 0xfe00 != 0xdc00 or e[6] < 0: continue
            if e[5] & 15 == 13:
                h = e[5] >> 8; irq[h] = irq[h] | e[6] & 3 if e[6] & 128 else irq[h] & ~e[6]
                for b, c in cur.items():
                    if b >> 8 == h and irq[h] >> (b >> 1 & 1) & 1: c[4] = True
                continue
            base = e[5] & 0xfffe; part[e[5]] = e[6]
            if base in part and base + 1 in part:
                v = part[base] | part[base + 1] << 8
                if base in cur and cur[base][1] == v: continue
                done(base, e[0]); cur[base] = [base, v, e[0], e[3], bool(irq[base >> 8] >> (base >> 1 & 1) & 1)]
        for b in list(cur): done(b, 1 << 62)
        return out
    q = latches(Q); final = {pc: v for pc, v in latches(P).items()}
    for pc, (base, v, clk, used) in list(q.items()) + [(k, x) for k, x in final.items() if stop and k not in q]:
        c = v + 1; R = Q if pc in q else P
        if pc in final and pc in q and final[pc][1] != v: continue          # the program sets another value on NTSC: it knows
        what = None
        if any(abs(c * n - frame) <= n + 1 for n in (1, 2, 3, 4)):
            n = min((1, 2, 3, 4), key=lambda n: abs(c * n - frame)); what = 'one PAL frame' if n == 1 else '1/%d of a PAL frame' % n
            why = 'The timer runs %d cycles, exactly %s. An NTSC frame has %d cycles, so an effect driven by it wanders over the screen.' % (c, what, Q['lines'] * Q['cpl'])
            adv = 'For anything that must stand still on the screen use %d ($%04X) on NTSC. If it only plays music, leave it: the tune then keeps nearly its PAL speed.' % (Q['lines'] * Q['cpl'] // n - 1, Q['lines'] * Q['cpl'] // n - 1)
        elif c % 63 == 0 and c // 63 <= 16:
            n = c // 63; what = '%d PAL line%s' % (n, '' if n == 1 else 's')
            why = 'The timer runs %d cycles, exactly %s of 63 cycles. NTSC lines have %d, so whatever it times drifts to the left line by line.' % (c, what, Q['cpl'])
            adv = 'Use %d ($%04X) on NTSC%s.' % (n * Q['cpl'] - 1, n * Q['cpl'] - 1, '' if 263 % n == 0 and n == 1 else ', and restart it every frame: 263 lines cannot be divided evenly')
            if c == 126: adv += ' If it plays samples, this also corrects their pitch.'
        if what and any(k[0] == 'timer' and abs(k[1] - pc) < 24 for k in rep.items): continue
        if what and not used: why += ' Nothing was seen using it, though.'
        if what: rep.add(1 if used else 2, 'timer', pc, 'Timer $%04X set to %s' % (base, what), why, adv, clk / R['hz'], context(R, clk, pc))

def runs(R):
    """rows of writes to one register that come once per line: {(address, first pc): [(gap, count, clock)]}"""
    out = collections.defaultdict(list)
    for w in R['win']:
        by = collections.defaultdict(list)
        for s in w['stores']:
            if s[3] in (0xd011, 0xd016, 0xd017, 0xd018, 0xd020, 0xd021): by[s[3]].append(s)
        for ad, S in by.items():
            i = 0
            while i < len(S) - 1:
                g = S[i + 1][0] - S[i][0]; j = i + 1
                while j < len(S) - 1 and S[j + 1][0] - S[j][0] == g: j += 1
                if j - i >= 5 and 60 <= g <= 67: out[ad, S[i][1]].append((g, j - i + 1, S[i][0], w))
                i = j
    return out

def check_line_loops(rep, stop):
    P, Q = rep.pal, rep.nt; a, b = runs(P), runs(Q); done = set()
    for (ad, pc), L in b.items():
        bad = [x for x in L if x[0] == 63]
        if not bad or len(bad) < .5 * len(L): continue
        if not any(x[0] == 63 for k, X in a.items() if k[0] == ad for x in X): continue
        g, n, clk, w = max(bad, key=lambda x: x[1])
        if any(abs(pc - o) < 48 and ad == d for d, o in done): continue
        done.add((ad, pc))
        rep.add(0, 'loop', pc, 'Raster loop of 63 cycles per line ($%04X)' % ad, 'It writes $%04X every 63 cycles, %d lines in a row, on NTSC as well. NTSC lines have %d cycles, so each write lands %d cycles further left than the one before and the effect falls apart.' % (ad, n, Q['cpl'], Q['cpl'] - 63),
            'Make each line %d cycles longer on NTSC, after the write. With sprites on the line one cycle more can be enough. Reserve the space now: a dummy CMP #$EA (2 cycles) becomes two NOPs (4) by changing one byte.' % (Q['cpl'] - 63), clk / Q['hz'], code(w, pc, 4))
    if not stop: return
    for (ad, pc), L in sorted(a.items(), key=lambda x: x[1][0][2]):
        bad = [x for x in L if x[0] == 63 and x[2] > stop[0]]
        if not bad or any(abs(pc - o) < 256 and ad == d for d, o in done): continue
        g, n, clk, w = max(bad, key=lambda x: x[1]); done.add((ad, pc))
        rep.add(1, 'loop', pc, 'Raster loop of 63 cycles per line ($%04X)' % ad, 'Seen in the PAL run only; the NTSC run did not get here. It writes $%04X every 63 cycles, %d lines in a row. NTSC lines have %d cycles.' % (ad, n, Q['cpl']),
            'Make each line %d cycles longer on NTSC, after the write. With sprites on the line one cycle more can be enough.' % (Q['cpl'] - 63), clk / P['hz'], code(w, pc, 4))

def steadiness(R):
    """how much the horizontal position of each register write moves from frame to frame: {(pc, bytes, address): (spread, frames, clock)}"""
    out = {}
    for w in R['win']:
        by = collections.defaultdict(list); fr = R['lines'] * R['cpl']
        for clk, pc, b, ad, v in w['stores']:
            if ad < 0xd030: by[pc, b, ad].append(clk)
        for k, C in by.items():
            if len(C) < 3: continue
            F = [(c + R['phase']) // fr for c in C]
            if len(set(F)) != len(F) or F[-1] - F[0] != len(F) - 1: continue    # only writes that happen exactly once per frame
            pos = [(c + R['phase']) % fr for c in C]; s = max(pos) - min(pos)
            if k not in out or len(F) > out[k][1]: out[k] = (s, len(F), C[0], pos, w)
    return out

def check_steady(rep):
    P, Q = rep.pal, rep.nt; a, b = steadiness(P), steadiness(Q); groups = {}
    for k, (s, n, clk, pos, w) in sorted(b.items(), key=lambda x: x[1][2]):
        if k not in a or a[k][0] > 2 or s < 8 or n < 4 or k[2] not in (0xd011, 0xd016, 0xd018, 0xd020, 0xd021): continue
        if any(abs(k[0] - o) < 256 for o in groups): continue
        if any(k[0] - 48 < x < k[0] for x in loops(w)): continue                 # right after a polling loop: a wobble is normal
        if len(groups) >= 3: break
        groups[k[0]] = 1
        rep.add(2, 'steady', k[0], 'Raster timing becomes unsteady ($%04X)' % k[2], 'On PAL this write happens at the same cycle in every frame. On NTSC it moves by up to %d cycles.' % s,
            'Look at the code that makes the raster stable: a delay counted for 63-cycle lines, a timer used to remove jitter, or an interrupt that sometimes starts late.', clk / Q['hz'], code(w, k[0], 4))

def rhythm(R):
    """code that sets the next raster line, once per frame: {(pc, bytes): [clocks]}"""
    by = collections.defaultdict(list)
    for e in R['ev']:
        if e[5] == 0xd012: by[e[3], e[4]].append(e)
    return by

def check_frames(rep):
    P, Q = rep.pal, rep.nt; a, b = rhythm(P), rhythm(Q); res = []; skips = []
    def stat(R, E):
        fr = R['lines'] * R['cpl']; one = miss = 0
        for x, y in zip(E, E[1:]):
            d = (y[0] - x[0]) / fr
            if .5 < d < 1.5: one += 1
            elif 1.5 <= d < 4.5: miss += 1
        return one, miss
    for k, E in b.items():
        if k not in a: continue
        o1, m1 = stat(P, a[k]); o2, m2 = stat(Q, E)
        if o1 < 50 or m1 > .02 * o1 or o1 < .8 * len(a[k]) or o2 + m2 < 25: continue
        r = m2 / (o2 + m2)
        fr = Q['lines'] * Q['cpl']; M = [x[0] / fr for x, y in zip(E, E[1:]) if 1.5 <= (y[0] - x[0]) / fr < 4.5]
        six = sum(5.8 < y - x < 6.2 for x, y in zip(M, M[1:])) >= .7 * (len(M) - 1)
        if six and .1 < r < .3: skips.append(k[0]); continue                 # every sixth frame: the usual correction of the speed
        if r > .04 and m2 >= 5: res.append((r, k, E, m2))
    if skips: rep.good.append('Some interrupts leave out exactly every sixth frame on NTSC (%s). That is the usual way to keep PAL speed, so it was not counted as a fault.' % ', '.join(rep.name(x) for x in sorted(set(skips))[:3]))
    used = []; slow = []; ma, mb = music_calls(P), music_calls(Q); speed = lambda C, R: 50 * R['hz'] / sorted(C[i + 50] - C[i] for i in range(len(C) - 50))[(len(C) - 50) // 2]
    for r, k, E, m2 in sorted(res, key=lambda x: -x[0]):
        if any(abs(k[0] - u) < 1024 for u in used): continue
        if rep.fixed and r < .6 and len(ma) > 500 and len(mb) > 500 and abs(speed(ma, P) - speed(mb, Q)) < 1.5:
            slow.append(k[0]); used.append(k[0]); continue                   # a fix whose music keeps PAL's pace: these frames are left out on purpose
        used.append(k[0]); clk = next(x[0] for x, y in zip(E, E[1:]) if (y[0] - x[0]) > 1.5 * Q['lines'] * Q['cpl'])
        rep.add(0 if r > .3 else 1, 'frames', k[0], 'Runs at half speed on NTSC' if r > .9 else 'Misses frames on NTSC', 'On PAL this interrupt comes in every frame. On NTSC it comes only in every second one, and everything it drives, often the music too, runs at half speed. An NTSC frame is %d cycles shorter: the work no longer fits, or the chain of interrupts ends after its first line has passed.' % (19656 - Q['lines'] * Q['cpl']) if r > .9 else 'On PAL this interrupt comes in every frame. On NTSC it skips %d%% of them. An NTSC frame is %d cycles shorter, so work that just fits on PAL runs past the line of the next interrupt.' % (round(100 * r), 19656 - Q['lines'] * Q['cpl']),
            'Make the work shorter, spread it over two frames, or start it earlier. If the interrupt sits on line 0 or 1, moving it to 14-20 is often enough.', clk / Q['hz'], context(Q, clk, k[0]))
    if slow: rep.good.append('Some interrupts of this fixed version leave out frames while the music keeps PAL speed (%s). Check that the movement there looks right.' % ', '.join(rep.name(x) for x in slow))
    # interrupts piling up: the stack gets deeper and deeper
    def low(R):
        d = collections.defaultdict(list)
        for e in R['ev']:
            if e[5] == 0xd012: d[e[3], e[4]].append((e[7], e[0]))
        return d
    p, q = low(P), low(Q)
    for k in q:
        if k not in p or len(p[k]) < 20 or len(q[k]) < 20: continue
        x, y = min(s for s, _ in p[k]), min(q[k])
        if x - y[0] >= 40: rep.add(0, 'stack', None, 'Interrupts pile up on NTSC', 'The stack gets %d bytes deeper than on PAL (at %s): interrupts start before the earlier ones have ended. This ends in a crash or in garbage.' % (x - y[0], rep.name(k[0])),
            'Same causes as missed frames: too much work for one NTSC frame.', y[1] / Q['hz'], context(Q, y[1], k[0])); break

def note_tables(m, used):
    out = []; step = 2 ** (1 / 12)
    for h in range(0x200, 0xffd0):
        if not m[h + 23] or m[h + 12] < 2 or m[h + 23] < 2 * m[h] or m[h + 23] > 2 * m[h + 12] + 1: continue
        for st in (1, 2):
            if h + 24 * st > 65536: continue
            H = m[h:h + 24 * st:st]
            if H[0] < 1 or len(set(H)) < 6 or any(y < x for x, y in zip(H, H[1:])) or not all(abs(H[k + 12] - 2 * H[k]) <= 1 for k in range(12)): continue
            for l in ((h - 1, h + 1) if st == 2 else range(max(0, h - 256), min(65536 - 24, h + 257))):
                if st == 1 and l == h: continue
                f = [H[k] << 8 | m[l + k * st] for k in range(24)]
                if all(abs(y / x / step - 1) < .004 for x, y in zip(f, f[1:])):
                    if not any(h + k * st in used for k in range(-24, 60)): continue
                    if not any(o[1] == st and 0 <= h - o[0] < 72 * st for o in out): out.append((h, st, f))
    return out

def off(f, clk):
    x = y = 0
    for v in f: c = 1200 * math.log2(v * clk / 2 ** 24 / 440); x += math.cos(c * math.pi / 50); y += math.sin(c * math.pi / 50)
    return math.atan2(y, x) * 50 / math.pi

def notes(w):
    """frequencies sent to the SID, per player (page of the code): {page: {value}}"""
    lo = {}; hi = {}; out = collections.defaultdict(collections.Counter)
    for clk, pc, b, ad, v in w['stores']:
        if 0xd400 <= ad <= 0xd40f and v >= 0 and (ad - 0xd400) % 7 < 2:
            o, part = divmod(ad - 0xd400, 7); (hi if part else lo)[o] = (clk, v)
            if o in lo and o in hi and abs(lo[o][0] - hi[o][0]) < 60: out[pc >> 12][hi[o][1] << 8 | lo[o][1]] += 1
    return out

def grid(F, clk):
    """how far notes are from A = 440 Hz tuning, in cents, and how well they agree (1 = perfectly)"""
    x = y = 0
    for v in F: c = 1200 * math.log2(v * clk / 2 ** 24 / 440); x += math.cos(c * math.pi / 50); y += math.sin(c * math.pi / 50)
    return math.atan2(y, x) * 50 / math.pi, math.hypot(x, y) / len(F)

def check_music(rep, stop):
    P, Q = rep.pal, rep.nt; done = set(); tuned = {}; heard = {}; same = lambda x, y: abs((x - y + 50) % 100 - 50) < 8
    if getattr(rep, 'fixed', False):                                        # a tune need not be tuned to 440 Hz: does it sound as on PAL?
        for w in P['win']:
            if any(0xd400 <= s[3] <= 0xd418 for s in w['stores']):
                for h, st, f in note_tables(zlib.decompress(w['ram']), w['tab']): heard.setdefault((h, tuple(f)), off(f, P['hz']))
    for R, w in [(Q, w) for w in Q['win']] + ([(P, w) for w in P['win'] if w['clk'] > stop[0]] if stop else []):
        if not any(0xd400 <= s[3] <= 0xd418 for s in w['stores']): continue
        key = frozenset(s[1] >> 8 for s in w['stores'] if 0xd400 <= s[3] <= 0xd401 or s[3] in (0xd407, 0xd408, 0xd40e, 0xd40f))
        if not key or key in done and len(done) > 40: continue
        ram = zlib.decompress(w['ram']); sig = (key, zlib.crc32(ram[min(key) << 8:(min(key) << 8) + 2048]))
        if sig in done: continue
        done.add(sig); done.add(key)
        for h, st, f in note_tables(ram, w['tab']):
            a, b = off(f, P['hz']), off(f, Q['hz'])
            old = [(x, g) for (k, g), x in heard.items() if abs(k - h) < 24 * st]
            if any(g == tuple(f) for _, g in old) and abs(b) >= 12: a = 0    # the original's own table, whatever it is tuned to
            elif any(same(x, b) for x, _ in old): a, b = 99, 0
            tuned.setdefault((h, tuple(f)), ('pal' if abs(a) < 12 else 'ntsc' if abs(b) < 12 else '?', w['clk'] / R['hz']))
    pools = {}
    for R, w in [(Q, w) for w in Q['win']] + ([(P, w) for w in P['win'] if w['clk'] > stop[0]] if stop else []):
        for page, c in notes(w).items():
            x = pools.setdefault((page, w['clk'] // (20 * R['hz'])), [set(), w['clk'] / R['hz'], w]); x[0].update(v for v in c if 0x200 < v < 0xf000)
    for (page, _), (F, t, w) in sorted(pools.items(), key=lambda x: x[1][1]):
        if len(F) < 10 or any(abs(t - x[1]) < 25 for x in tuned.values()): continue
        a, k = grid(F, P['hz'])
        if abs(a) < 10 and k > .75:
            pc = next(s[1] for s in w['stores'] if s[1] >> 12 == page and s[3] in (0xd401, 0xd408, 0xd40f))
            if ('pitch', pc) not in rep.items and not any(k[0] == 'pitch' and abs(k[1] - pc) < 0x400 for k in rep.items): rep.add(1, 'pitch', pc, 'Music is tuned for PAL', 'The notes sent to the SID here are in tune with the PAL clock. The SID runs 3.8% faster on NTSC, so they sound 65 cents (more than half a semitone) too high, which listeners hear as "off key".',
                'Use a second note table on NTSC: every 16-bit value times 0.9634. Slides and vibrato depths need the same factor. Many music editors can export an NTSC version.', t, code(w, pc))
    for (h, f), (t, clk) in tuned.items():
        if t == 'pal' and not any(k[0] == 'pitch' and abs(k[1] - h) < 0x400 for k in rep.items): rep.add(1, 'pitch', h, 'Music is tuned for PAL', 'The SID runs 3.8% faster on NTSC, so this note table plays 65 cents (more than half a semitone) too high. Every note is off, which listeners hear as "off key".',
            'Use a second note table on NTSC: every 16-bit value times 0.9634. Slides and vibrato depths need the same factor. Many music editors can export an NTSC version.', clk)
    rates = {}
    for R in (P, Q):
        by = collections.defaultdict(list)
        for e in R['ev']:
            if 0xd404 <= e[5] <= 0xd418: by[e[3], e[4]].append(e[0])
        for k, C in by.items():
            g = [y - x for x, y in zip(C, C[1:]) if 5000 < y - x < 60000]
            if len(g) >= 150 and len(g) > .7 * len(C): rates.setdefault(k, {})[R['model']] = (len(g) * R['hz'] / sum(g), C[0])
    used = []
    for k, r in sorted(rates.items(), key=lambda x: x[1].get(Q['model'], (0, 0))[1]):
        if len(r) < 2 or any(abs(k[0] - u) < 0x800 for u in used): continue
        p, q = r['c64'][0], r[Q['model']][0]
        if q / p > 1.1 and q > 55:
            used.append(k[0]); rep.add(1, 'speed', k[0], 'Music plays %d%% too fast' % round(100 * (q / p - 1)), 'The player is called %.0f times a second on PAL and %.0f on NTSC.' % (p, q),
                'Best: call the player from a CIA timer, latch $5021 on NTSC, which gives five evenly spaced calls in six frames. Simpler: skip every sixth call, but that can sound warbly.', r[Q['model']][1] / Q['hz'])

def picture(w, mx=32, my=36):
    d = zlib.decompress(w['shot']); n = struct.unpack_from('<I', d)[0]; W, H, ox, oy, iw, ih = struct.unpack_from('<6H', d, 4); px = d[4 + n + 4 - 0:] if False else d[len(d) - W * H:]
    x0, y0 = max(0, ox - mx), max(0, oy - my); x1, y1 = min(W, ox + iw + mx), min(H, oy + ih + my)
    return x1 - x0, y1 - y0, [bytes(px[y * W + x0:y * W + x1]) for y in range(y0, y1)]

def busy(w):
    if 'busy' not in w:
        a, h, rows = picture(w); c = collections.Counter()
        for r in rows[36:-36]: c.update(r[32:-32])
        w['busy'] = 1 - max(c.values()) / sum(c.values())
    return w['busy']

def cells(w):
    if 'cells' not in w:
        a, h, rows = picture(w); rows = rows[36:-36]; w['cells'] = [collections.Counter(b''.join(r[x:x + 16] for r in rows[y:y + 16])).most_common(2) for y in range(0, len(rows) - 15, 16) for x in range(32, 337, 16)]
        w['cells'] = [tuple(sorted(c & 15 for c, _ in x)) for x in w['cells']]
    return w['cells']

def like(w, q):
    a, b = cells(w), cells(q); m = collections.Counter(a).most_common(1)[0][0]; n = [(x, y) for x, y in zip(a, b) if x != m or y != m]
    return sum(x == y for x, y in n) / len(n) if n else 1.0

def partner(rep, w):
    """the NTSC picture that goes with a PAL one: near the matched time, the most similar"""
    Q = rep.nt; t = min(mapped(rep.path, w['clk']), Q['end']); near = [q for q in Q['win'] if abs(q['clk'] - t) < 8 * Q['hz']]
    wide = [q for q in Q['win'] if abs(q['clk'] - t) < 45 * Q['hz'] or abs(q['clk'] - w['clk']) < 45 * Q['hz']]
    for L, k in ((near, .3), (wide, .45)):
        if L:
            b = max(L, key=lambda q: (like(w, q), -abs(q['clk'] - t)))
            if like(w, b) >= k: return b, True
    return nearest(Q, t), False

def nearest(R, t): return min(R['win'], key=lambda w: abs(w['clk'] - t))

def check_blank(rep, path, stop):
    P, Q = rep.pal, rep.nt; run = []; seen = set()
    def flush():
        if len(run) >= 2 and len(seen) >= 2: rep.add(1, 'blank', None, 'Nothing on the screen on NTSC', 'From about %.0f to %.0f seconds PAL shows a picture while the NTSC screen stays empty, although the program runs on.' % (run[0] / P['hz'], run[-1] / P['hz']),
            'Look at this scene in the pictures. Typical causes: the display or the sprites are switched on by an interrupt that never comes, or a wait never ends.', run[0] / P['hz'])
        run.clear(); seen.clear()
    for w in P['win']:
        t = mapped(path, w['clk'])
        if t > Q['end'] or stop and t > stop[1]: break
        near = [x for x in Q['win'] if abs(x['clk'] - t) < 2.5 * Q['hz']]
        if near and busy(w) > .06 and max(map(busy, near)) < .004 and not partner(rep, w)[1]: run.append(w['clk']); seen.update(x['clk'] for x in near)   # one black moment is not enough
        else: flush()
    flush()

def check_sprites(rep):
    P, Q = rep.pal, rep.nt; low = collections.Counter(); far = collections.Counter(); T = {}
    for w in Q['win']:
        io = w['io']
        for i in range(8):
            if not io[0x15] >> i & 1: continue
            x = io[2 * i] | (io[0x10] >> i & 1) << 8; y = io[2 * i + 1]
            if 0 < y < 7 and x < 0x158: low[i] += 1; T.setdefault('low', w['clk'])
            if 0x1f8 <= x and 29 < y < 250: far[i] += 1; T.setdefault('far', w['clk'])
    if sum(low.values()) >= 3: rep.add(2, 'spy', None, 'Sprites parked at the very top', 'Sprites %s stand at Y positions 1-6. On NTSC they can appear a second time at lines 257-262, at the bottom of the picture.' % ', '.join(map(str, sorted(low))), 'Park unused sprites at Y=0 with X out of sight, or switch them off in $D015.', T['low'] / Q['hz'])
    if sum(far.values()) >= 3: rep.add(2, 'spx', None, 'Sprites at X $1F8-$1FF', 'PAL never shows sprites %s at these positions, NTSC does: a sliver appears at the left edge.' % ', '.join(map(str, sorted(far))), 'Park sprites at an X position like $158-$1E0 instead. For negative positions subtract from $200 on NTSC, not from $1F8.', T['far'] / Q['hz'])

def pointer_order(R):
    """which routine writes a sprite pointer right after which other one: {(first pc, second pc): [(clock, address, first value, second value, window)]}"""
    out = collections.defaultdict(list)
    for w in R['win']:
        base = {s[4] for s in w['stores'] if s[3] == 0xd018 and s[4] >= 0} | {w['io'][0x18]}
        if not w['io'][0x15] and not any(s[3] == 0xd015 and s[4] for s in w['stores']): continue            # no sprites
        base = {(v >> 4) * 0x400 + 0x3f8 for v in base}; prev = {}                                          # in any of the four VIC banks
        for clk, pc, ad, v in w['ptr']:
            if ad & 0x3ff8 not in base: continue
            p = prev.get(ad); prev[ad] = (clk, pc, v)
            if p and p[1] != pc and clk - p[0] < R['lines'] * R['cpl']: out[p[1], pc].append((clk, ad, p[2], v, w))
    return out

def check_pointers(rep):
    P, Q = rep.pal, rep.nt; a, b = pointer_order(P), pointer_order(Q); found = {}
    for (x, y), L in sorted(b.items(), key=lambda i: i[1][0][0]):
        bad = [e for e in L if e[2] != e[3]]
        if (x, y) in a or len(a.get((y, x), ())) < 3 or len(bad) < 2: continue                              # PAL must always do it the other way round
        found.setdefault(y, (x, bad[0]))
    if len(found) > 3:                                                                                      # everything is mixed up: one cause, one finding
        y, (x, (clk, ad, old, new, w)) = next(iter(found.items()))
        rep.add(1, 'pointer', y, 'Sprites are set up in the wrong order', 'On PAL the routines that set the sprite pictures always run in the same order. On NTSC that order is mixed up in %d places, so sprites vanish or show wrong pictures.' % len(found),
            'Usually two interrupt sources drift against each other, for example a timer set to one PAL frame and a chain of raster interrupts. See the other findings.', clk / Q['hz'], code(w, y, 4)); return
    for y, (x, (clk, ad, old, new, w)) in found.items():
        rep.add(1, 'pointer', y, 'Sprite picture overwritten too late ($%04X)' % ad, 'On PAL this write comes before the one at %s. On NTSC it can come after it, so a sprite shows a wrong picture, perhaps only for a frame now and then or while the wrong picture happens to have pixels. First seen on line %d.' % (rep.name(x), lineof(Q, clk)[0]),
            'The code is probably still busy when the next frame starts. If it moves screen memory, leave out the invisible row that holds the sprite pointers (screen + $3E8 to $3FF). Otherwise make it shorter or start it earlier.', clk / Q['hz'], code(w, y, 4))

def check_vector(rep):
    """the interrupt vector hit by code that writes through a pointer or an index, and never does that on PAL"""
    ok = {e[3] for e in rep.pal['ev'] if e[5] >= 0xfffe}; Q = rep.nt
    for e in Q['ev']:
        if e[5] < 0xfffe or e[3] in ok or MODE[e[4][0]] not in ('izy', 'izx', 'abx', 'aby'): continue
        if any(x[5] >= 0xfffe and x[3] == e[3] and x[0] != e[0] and abs(x[0] - e[0]) < 3000 for x in Q['ev']): continue   # a loop that fills or clears memory
        rep.add(1, 'vector', e[3], 'Writes over the interrupt vector ($%04X)' % e[5], 'On NTSC this instruction, which writes through a pointer or an index, hits $%04X. On PAL it never does. The next interrupt then jumps to a wrong address.' % e[5],
            'The pointer or index is out of range, or was used before it was set and still holds a leftover. Check the first frame of the scene and what sets the pointer.', e[0] / Q['hz'], context(Q, e[0], e[3]))

def check_drift(rep):
    """line loops that were already changed, but miss the length of the line by a cycle"""
    a, b = runs(rep.pal), runs(rep.nt); Q = rep.nt; done = []
    for (ad, pc), L in sorted(b.items(), key=lambda x: x[1][0][2]):
        bad = [x for x in L if x[0] in (Q['cpl'] - 1, Q['cpl'] + 1) and x[1] >= 8]
        if not bad or len(bad) < .5 * len(L) or any(x[0] in (62, 64) for x in a.get((ad, pc), ())) or any(ad == d and abs(pc - o) < 48 for d, o in done): continue
        g, n, clk, w = max(bad, key=lambda x: x[1]); done.append((ad, pc))
        rep.add(1, 'drift', pc, 'Raster loop of %d cycles per line ($%04X)' % (g, ad), 'It writes $%04X every %d cycles, %d lines in a row. NTSC lines have %d, so the writes drift by one cycle per line.' % (ad, g, n, Q['cpl']),
            'The loop is one cycle off. A branch that crosses a memory page, or no longer does after the code moved, is a common reason.', clk / Q['hz'], code(w, pc, 4))

def music_calls(R):
    """when the music player ran: the first write of each group to the voices' control registers or the volume"""
    out = []; last = -9999; T = collections.defaultdict(list)
    for e in R['ev']:
        if e[5] == 0xd418: T[e[3]].append(e[0])
    digi = {pc for pc, t in T.items() if len(t) > 500 and sorted(y - x for x, y in zip(t, t[1:]))[len(t) // 2] < 3000}   # samples, not music
    for e in R['ev']:
        if e[3] in digi: continue
        if e[5] in (0xd404, 0xd40b, 0xd412, 0xd418):
            if e[0] - last > 4000: out.append(e[0])
            last = e[0]
    return out

def check_bursts(rep):
    """music calls lost within a second or two, too few to matter over the whole program"""
    P, Q = rep.pal, rep.nt; a, b = music_calls(P), music_calls(Q); found = []
    if len(a) < 500 or len(b) < 500: return
    rate = lambda C, R, t: bisect.bisect_left(C, t + R['hz'] / 2) - bisect.bisect_left(C, t - R['hz'] / 2)
    def usual(C, R):
        L = [rate(C, R, t * R['hz']) for t in range(int(C[0] / R['hz']) + 1, int(C[-1] / R['hz']))]; m = sorted(L)[len(L) // 2]
        return m, sum(abs(x - m) <= 2 for x in L) / len(L)
    (mp, sp), (mq, sq) = usual(a, P), usual(b, Q)
    if sp < .8 or sq < .8 or mp < 40 or mq < 40: return                      # this player does not write in every call
    first = next((t for t in b if all(rate(b, Q, t + d * Q['hz'] / 2) >= mq - 2 for d in range(1, 5))), b[-1])   # the music has really started
    for k in range(int(4 * first / Q['hz']) + 4, int(4 * min(b[-1], Q['end']) / Q['hz']) - 4):
        t = k * Q['hz'] / 4; n = mq - rate(b, Q, t)
        if n < 4 or n > .6 * mq: continue
        u = mapped_back(rep.path, t)
        if min(rate(a, P, x + d * P['hz'] / 4) for x in ((u, t * P['hz'] / Q['hz']) if P.get('press') else (u,)) for d in range(-12, 13)) <= mp - 3: continue                     # PAL has a gap there too
        if found and t - found[-1][1] < 2 * Q['hz']: found[-1][1] = t; found[-1][2] = max(n, found[-1][2])
        else: found.append([t, t, n])
    for t, _, n in found[:4]:
        i = max(range(max(1, bisect.bisect_left(b, t - Q['hz'])), bisect.bisect_left(b, t + Q['hz'])), key=lambda i: b[i] - b[i - 1])
        rep.add(2, 'burst %d' % (t / Q['hz']), None, 'Loses about %d frames at %.0f seconds' % (n, t / Q['hz']), 'The music player is called %d times a second, but only %d times in this second. PAL has no such gap here, so the music stumbles, and probably the picture too.' % (mq, mq - n),
            'Probably a change between two scenes. Look for an interrupt on line 0 or 1 that is set after long work (moving it to 14-20 is often enough), and for interrupts switched off too long.', b[i - 1] / Q['hz'])

def check_flutter(rep):
    """the player is called 50 times a second, but by leaving out every sixth frame: 17, 17, 17, 17, 33 ms. That can be heard as a flutter"""
    P, Q = rep.pal, rep.nt; a, b = music_calls(P), music_calls(Q)
    def uneven(C, R, u):
        """stretches of 5 seconds from time u on, with 45-53 calls a second of which 8-30 % come after a double wait, spread evenly"""
        fr = R['lines'] * R['cpl']; out = []
        g = [((y - x) / fr, x) for x, y in zip(C, C[1:])]; t = [x for _, x in g]; c = 0
        while c < R['end']:
            L = [d for d, _ in g[bisect.bisect_left(t, c):bisect.bisect_left(t, c + 5 * R['hz'])]]; two = [i for i, d in enumerate(L) if 1.6 < d < 2.4]
            if 225 <= len(L) <= 265 and .08 * len(L) < len(two) < .3 * len(L) and sum(.8 < d < 1.2 for d in L) > .65 * len(L) and max(y - x for x, y in zip(two, two[1:])) <= 12: out.append(c)
            c += 5 * R['hz']
        return out
    bad = uneven(b, Q, 0)
    if len(bad) < 2 or len(uneven(a, P, 0)) > .3 * len(bad): return
    rep.add(2, 'flutter', None, 'Music calls are unevenly spaced', 'The speed of the music is right, but the player is left out in every sixth frame: its calls come after 17, 17, 17, 17 and then 33 milliseconds, on PAL always after 20. Chords and fast arpeggios can sound warbly, as if heard through a fan. This was seen in %d stretches of 5 seconds.' % len(bad),
        'Listen first: many tunes sound fine this way. Otherwise call the player from a CIA timer, 20514 cycles (latch $5021): exactly five calls in six NTSC frames, 20 ms apart. Raster interrupts must be able to break into it, but not between the two halves of a pitch.', bad[0] / Q['hz'])

def check_loader(rep):
    """fast loaders patch their transfer loop for NTSC, but often only the copy they install. Other copies in the program stay PAL"""
    P, Q = rep.pal, rep.nt; ops = (0x0d, 0x2d, 0x4d, 0x6d); N0 = 20; found = {}; done = {}; fine = set()
    alike = lambda x, y: sum(p != q for p, q in zip(x, y)) <= 14            # the other accesses close by are changed too
    def ran(R):
        """accesses in PAL's form that really ran: (clock, address, surroundings). An installer's own image never runs"""
        for w in R['win']:
            L = [pc for pc, b in w['code'].items() if b[0] in ops and b[1:] == b'\x00\xdd' and pc >= N0]
            if L:
                m = zlib.decompress(w['ram'])
                for pc in L:
                    if m[pc:pc + 3] == w['code'][pc]: yield w['clk'], pc, m[pc - N0:pc + 3 + N0]
    pal = list(ran(P))
    if not pal: return
    nt = [(w['clk'], zlib.decompress(w['ram'])) for w in Q['win']]
    ready = lambda m, pc, v: m[pc:pc + 3] != v[N0:N0 + 3] and m[pc + 2] in (0xdc, 0xdd) and alike(m[pc - N0:pc + 3 + N0], v)
    for v, pc in {(v, pc) for _, pc, v in pal}:                             # which of PAL's places have another access on NTSC?
        t = next((t for t, m in nt if ready(m, pc, v)), None)
        if t is not None: done[v] = (pc, t)
    if not done: return                                                     # this loader changes nothing for NTSC: nothing to compare with
    match = lambda v: next((done[x] for x in done if x[N0] == v[N0] and sum(p != q for p, q in zip(x, v)) <= 10), None)   # the code holds its own addresses
    for clk, pc, v in ran(Q):
        d = match(v)
        if d and (pc != d[0] or clk > d[1]): found.setdefault(pc >> 8, (clk, pc, d[0], Q))
    for clk, pc, v in pal:                                                  # what NTSC didn't get to
        if any(t > clk + P['hz'] for t, _ in rep.path[-20:-10]): fine.add(pc >> 8)   # it went on past this: the program has its own way
        if pc >> 8 in fine: continue                                        # (also when it starts over)
        d = match(v)
        if d and pc != d[0] and pc >> 8 not in found and not any(ready(m, pc, v) for _, m in nt): found[pc >> 8] = (clk, pc, d[0], P)
    for page, (clk, o, k, R) in sorted(found.items(), key=lambda x: x[1][0]):
        rep.add(1, 'loader', o, 'A copy of the disk loader is not ready for NTSC', 'The loader changes its accesses to $DD00 on NTSC (at %s, for example), because the processor there is 3.8%% faster and the drive is not. Another copy of the same code, here, still has the PAL form%s. Loading with it gives wrong bytes or hangs.' % (rep.name(k), '' if R is Q else ' (seen in the PAL run; NTSC did not get here)'),
            'Make the same changes in every copy: in the ones loaded from disk, and in one kept for a restart of the program. Bitfire has five places per copy, marked bitfire_ntsc0 to bitfire_ntsc3 and ntsc3_op.', clk / R['hz'], context(R, clk, o))

def spans(R):
    """stretches in which one instruction ran in a steady rhythm: {(pc, bytes): [(first clock, last clock, commonest gap in frames, times)]}"""
    fr = R['lines'] * R['cpl']; by = collections.defaultdict(list); out = {}
    for e in R['ev']:
        if not 0xd400 <= e[5] < 0xd800: by[e[3], e[4]].append(e[0])        # sound: which notes are played says nothing about a scene
    for k, t in by.items():
        S = []; i = 0
        for j in range(1, len(t) + 1):
            if j < len(t) and t[j] - t[j - 1] <= 50 * fr: continue
            if j - i >= 100:
                g, c = collections.Counter(round((y - x) / fr) for x, y in zip(t[i:j], t[i + 1:j])).most_common(1)[0]
                if g and c >= .8 * (j - i - 1): S.append((t[i], t[j - 1], g, j - i))
            i = j
        if S: out[k] = S
    return out

def check_pace(rep):
    """scenes that run on NTSC without a fault, but slower than on PAL: steps in every second frame only, or a scene that lasts longer"""
    P, Q = rep.pal, rep.nt; a, b = spans(P), spans(Q); half = []; slow = []
    for k in a:
        if len(a[k]) != len(b.get(k, ())): continue
        for x, y in zip(a[k], b[k]):
            if x[1] > P['end'] - 3 * P['hz'] or y[1] > Q['end'] - 3 * Q['hz']: continue                         # cut off by the end of the run
            if rep.path and abs(mapped(rep.path, x[0]) - y[0]) > 8 * Q['hz']: continue                              # another scene that uses the same address
            dp, dn = (x[1] - x[0]) / P['hz'], (y[1] - y[0]) / Q['hz']
            if x[2] == 1 and y[2] == 2: half.append((y[0], y[1], k, dp, dn))
            elif dn > 1.2 * dp and dn > dp + 2: slow.append((y[0], y[1], k, dp, dn))
    seen = [(i['times'][0] * Q['hz'] - Q['hz'], i['times'][-1] * Q['hz'] + 60 * Q['hz']) for i in rep.items.values() if i['times'] and 'half speed' in i['title']]
    for L, t in ((half, 'Moves only in every second frame'), (slow, 'Scene lasts longer than on PAL')):
        for y0, y1, k, dp, dn in sorted(L, key=lambda z: z[0] - z[1]):
            if any(y0 < v and y1 > u for u, v in seen): continue             # one hint per scene
            seen.append((y0, y1))
            rep.add(2, 'pace %d' % (y0 / Q['hz']), k[0], t, 'This code runs for %.0f seconds on PAL and %.0f on NTSC%s.' % (dp, dn, ', in every frame there, but only in every second one here: movement gets jerky' if L is half else ''),
                'If the frame has no room for the whole job, let each step move twice as far, or split the job so that something moves in every frame. If it is meant to be so, write it down as a known difference.', y0 / Q['hz'], context(Q, y0 + (y1 - y0) / 2, k[0]))

def check_late(rep):
    """an interrupt set so late that its line has already begun: it comes a whole frame later, and a frame is lost"""
    P, Q = rep.pal, rep.nt
    def table(R):
        d = collections.defaultdict(list); fr = R['lines'] * R['cpl']
        for clk, pc, by, ln, dur in compares(R):
            if ln < R['lines']: d[pc, by].append((dur / fr, clk, ln))
        return d
    a, b = table(P), table(Q); known = {k[1] for k in rep.items if k[0] == 'frames'}
    for k, L in sorted(b.items(), key=lambda x: x[1][0][1]):
        usual = sorted(L)[len(L) // 2][0]
        if len(L) < 20 or usual > .6: continue
        late = sorted((x for x in L if x[0] > usual + .6), key=lambda x: x[1]); fr = Q['lines'] * Q['cpl']; rows = []
        for x in late:
            if rows and .8 * fr < x[1] - rows[-1][-1][1] < 1.2 * fr: rows[-1].append(x)
            else: rows.append([x])
        bad = [x for r in rows if len(r) < 5 for x in r if usual + .85 < x[0] < usual + 1.3]                     # frame after frame: that is its normal rhythm, nothing is lost
        if not bad or len(bad) > .5 * len(L) or any(x[0] > usual + .85 for x in a.get(k, ())): continue
        if any(o is not None and abs(o - k[0]) < 1024 for o in known): continue
        rep.add(1 if len(bad) > 2 else 2, 'late', k[0], 'Interrupt set too late, %d time%s' % (len(bad), '' if len(bad) == 1 else 's'), 'This code sets the next interrupt to line %d. On NTSC that line has sometimes begun already (the first time at line %d), so the interrupt comes a whole frame later. That frame, and often a call of the music, is lost.%s' %
            (bad[0][2], lineof(Q, bad[0][1])[0], ' On PAL it never happens.' if k in a else ''), 'Set the next line before the music call or other long work, not after it, or use a later line: 14-40 instead of 0, for example.', bad[0][1] / Q['hz'], context(Q, bad[0][1], k[0]))

def check_badlines(rep):
    """a second write to $D011 that now and then comes just before the VIC takes the line, instead of after it: the row is lost"""
    def table(R):
        d = collections.defaultdict(list); old = None
        for e in R['ev']:
            if e[5] != 0xd011 or e[6] < 0: continue
            if old is not None and old & 16 and 48 <= e[1] <= 247 and old & 7 == e[1] & 7 != e[6] & 7: d[e[3], e[4]].append((e[2], e[0], e[1]))
            old = e[6]
        return d
    a, b = table(rep.pal), table(rep.nt); Q = rep.nt
    for k, L in sorted(b.items(), key=lambda x: x[1][0][1]):
        early = [x for x in L if 9 <= x[0] <= 13]; after = sum(x[0] >= 50 for x in L)
        if len(early) < 3 or after < 20 or not .01 * len(L) < len(early) < .95 * len(L) or any(x[0] <= 13 for x in a.get(k, ())): continue
        rep.add(1, 'badline', k[0], 'Rows of the picture get lost ($D011)', 'This write normally comes after the VIC has fetched the row. On NTSC %d of %d come at cycle %d, just before that. The fetch is called off and everything below shows the wrong memory: the picture is torn in some frames.' % (len(early), len(L), early[0][0]),
            'Two cycles more in front of the write (a NOP) are often enough. Then count the cycles again: there must be one group, as on PAL.', early[0][1] / Q['hz'], context(Q, early[0][1], k[0]))

def check_slide(rep):
    """the double interrupt that makes the raster stable: NOPs, then JMP to itself. The JMP takes 3 cycles and must never be reached"""
    def hit(R):
        c = {}
        for w in R['win']: c.update(w['code'])
        return {pc: w for w in R['win'] for pc, b in w['code'].items() if b[0] == 0x4c and b[1] | b[2] << 8 == pc and all(c.get(pc - i) == b'\xea' for i in range(1, 5))}
    p, q = hit(rep.pal), hit(rep.nt)
    for pc in sorted(set(q) - set(p)):
        w = q[pc]; rep.add(1, 'slide', pc, 'Too few NOPs in front of a raster interrupt', 'The code waits for the next interrupt in a row of NOPs that ends with a JMP to itself. On NTSC the wait is two cycles longer and sometimes reaches the JMP, which takes three cycles instead of two. The timing after it is then one cycle off, in some frames or some runs only.',
            'Add two NOPs before the JMP.', w['clk'] / rep.nt['hz'], code(w, pc, 4))

def check_only(rep, a, b):
    """code that ran on NTSC and never on PAL, though PAL got further in the program: often the branch for being too late"""
    P, Q = rep.pal, rep.nt; new = [x for x in range(2, 0x10000) if b[x] & 1 and not a[x] & 1]
    if not new: return
    rams = lambda R: [zlib.decompress(w['ram']) for w in R['win'][::max(1, len(R['win']) // 30)] + R['win'][-1:]]
    A, B = rams(P), rams(Q); new = [x for x in new if B[-1][x] and {m[x:x + 2] for m in A} & {m[x:x + 2] for m in B}]
    if rep.fixed: new = [x for x in new if all(m[x:x + 2] in {n[x:x + 2] for n in A} for m in B)]                # not the additions of the fix
    reach = set()                                                           # a real branch starts next to code that PAL ran too, or is its target
    for m in {A[-1], B[-1]}:
        for x in range(2, 0xfffd):
            if a[x] & 1:
                reach.update((x + 1, x + 2, x + 3))
                if MODE[m[x]] == 'rel': reach.add(x + 2 + (m[x + 1] ^ 128) - 128)
                elif N[m[x]] in ('JMP', 'JSR') and MODE[m[x]] == 'abs': reach.add(m[x + 1] | m[x + 2] << 8)
    G = []
    for x in new:
        if G and x - G[-1][-1] <= 3: G[-1].append(x)
        else: G.append([x])
    G = [g for g in G if g[0] in reach]
    if not G or len(G) > 40: return                                         # that many: the runs simply went different ways
    moved = lambda x: len({m[x:x + 3] for m in B if m[x]}) > 1               # several parts use this place: what lies there now is not what ran
    if rep.fixed: G = [g for g in G if not moved(g[0])]
    if not G: return
    m = B[-1]; text = '; '.join('$%04X %s' % (g[0], '(replaced later)' if moved(g[0]) else dis(g[0], m[g[0]:g[0] + 3])) for g in G[:6])
    rep.add(2, 'only', G[0][0], 'Code that runs only on NTSC', 'PAL never came here, although it got at least as far in the program: %s%s. Often this is what the program does when it is too late: work that did not finish in time.' % (text, ' and %d more places' % (len(G) - 6) if len(G) > 6 else ''),
        'Look at the branch just before it: what does it test? If it asks whether some work is done, the work is too long for NTSC frames. Then check what the program goes on to change while that work is still running.')

def check_steps(rep):
    """how often a game looks at the joystick is how often it takes a step. 60 times a second instead of 50: it plays 20 % faster"""
    P, Q = rep.pal, rep.nt
    def rate(R):
        """(port, address) of the read: (looks per second, share of the windows in which it ran in a steady rhythm of 1 to 4 frames)"""
        G = collections.defaultdict(list); W = collections.Counter(); fr = R['lines'] * R['cpl']
        for w in R['win']:
            for k, t in w.get('polls', {}).items():
                u = [x for i, x in enumerate(t) if not i or x - t[i - 1] > 2000]       # a scan of the keyboard reads several times: one look
                g = [y - x for x, y in zip(u, u[1:])]
                if len(g) >= 2 and all(.5 * fr < x < 4.5 * fr for x in g): G[k] += g; W[k] += 1
        return {k: (len(g) * R['hz'] / sum(g), W[k] / len(R['win'])) for k, g in G.items() if W[k] >= 8}
    a, b = rate(P), rate(Q); L = [(k[0], -b[k][1], k[1], a[k][0], b[k][0]) for k in b if k in a and min(a[k][1], b[k][1]) > (.15 if k[0] == 0xdc00 else .4)]
    if not L: return
    port, _, pc, p, q = min(L); first = next(w['clk'] for w in Q['win'] if (port, pc) in w['polls']) / Q['hz']
    if 1.1 < q / p < 1.3:
        rep.add(1 if port == 0xdc00 else 2, 'steps', pc, 'The game runs %d%% too fast' % round(100 * (q / p - 1)) if port == 0xdc00 else 'Steps run %d%% faster than on PAL' % round(100 * (q / p - 1)),
            'The program looks at the %s %.0f times a second on PAL and %.0f on NTSC, so it takes that many more steps: everything that moves is faster, gravity included, and a game gets harder. If it only waits for somebody to press something here, this does not matter.' % ('joystick' if port == 0xdc00 else 'keyboard or joystick', p, q),
            'Let the program take 50 steps in 60 frames: count frames in the interrupt, leave out every sixth, and let the main program wait for that count. The wait must also last until the picture is finished, as on PAL.', first, context(Q, first * Q['hz'], pc))
    elif q / p < .9: rep.add(1, 'steps', pc, 'The game runs %d%% too slowly' % round(100 * (1 - q / p)), 'The program looks at the joystick or keyboard %.0f times a second on PAL and only %.0f on NTSC: it takes fewer steps.' % (p, q), 'One step probably takes longer than an NTSC frame (17095 cycles, PAL has 19656). Steps that come late have to catch up in the next frames.', first)
    elif .96 < q / p < 1.045: rep.good.append('The program takes its steps at the PAL speed (it reads the joystick or keyboard %.0f times a second on both).' % q)

def check_press(rep):
    """a press that nothing looked at, or that changed next to nothing: then the report covers less than it seems"""
    rep.dead = []
    for R in (rep.pal, rep.nt):
        for t, k, seen in R.get('press', ()):
            t0 = t * R['hz']; where = '%s at %g s (%s)' % (k, t, 'PAL' if R is rep.pal else 'NTSC')
            if not seen: rep.dead.append(where + ': nothing read it'); continue
            a = set().union(*(w['code'] for w in R['win'] if t0 - 3 * R['hz'] < w['clk'] <= t0 + .05 * R['hz'])); b = [set(w['code']) for w in R['win'] if t0 + .6 * R['hz'] < w['clk'] < t0 + 4 * R['hz']]
            if a and len(b) > 1 and max(len(x - a) / max(1, len(x)) for x in b) < .035: rep.dead.append(where + ': read, but hardly any new code ran afterward')

def check_detect(rep):
    D = rep.nt['detects'] | rep.pal['detects']
    if D: rep.good.append('It reads $02A6 (%s), so it seems to look at the machine type. That byte is only right if nothing has overwritten it since the start; measuring the last raster line is safer.' % ', '.join(rep.name(a) for a in sorted(D)[:3]))

def check_idle(rep, a):
    """does it sit and wait for a key? Then most of the program was never seen"""
    P = rep.pal; t = sorted(a.values()) or [0]; last = t[-min(len(t), 10)]; tail = [w for w in P['win'] if w['clk'] > last]
    if P['end'] - last > .4 * P['end'] and sum(w['keys'] for w in tail) > .5 * len(tail):
        rep.idle = 'On PAL nothing new happens after %.0f seconds, and the program keeps looking at the keyboard or joystick. It probably waits for someone to press something, so most of it may not have been checked. Run again with --press, for example --press SPACE@%.0f' % (last / P['hz'], last / P['hz'] + 3)
    elif P['end'] - last > .3 * P['end'] and sum(w['bus'] > 500 for w in tail) > .5 * len(tail):
        rep.idle = 'On PAL nothing new happens after %.0f seconds, and the program keeps asking the disk drive. It may be waiting for another disk, so most of it may not have been checked. Look at the last picture. If it asks for a disk, run again with --disk, for example --disk side2.d64@%.0f' % (last / P['hz'], last / P['hz'] + 5)

def examine(P, Q, labels, fixed=False):
    rep = Report(P, Q, labels); rep.fixed = fixed; a, b, path = align(P, Q); rep.path = path; stop = check_progress(rep, a, b, path)
    check_lines(rep, path, stop); check_waits(rep, stop); check_timers(rep, stop); check_line_loops(rep, stop); check_steady(rep); check_frames(rep)
    check_music(rep, stop); check_blank(rep, path, stop); check_sprites(rep); check_pointers(rep); check_vector(rep); check_drift(rep); check_bursts(rep); check_flutter(rep); check_loader(rep); check_pace(rep); check_late(rep); check_badlines(rep); check_slide(rep); check_detect(rep); check_idle(rep, a); check_steps(rep); check_press(rep)
    rep.stop = stop
    rep.sort()
    return rep

# ---------------------------------------------------------------- output
def png(w):
    a, h, rows = picture(w, 48); z = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return 'data:image/png;base64,' + base64.b64encode(b'\x89PNG\r\n\x1a\n' + z(b'IHDR', struct.pack('>IIBBBBB', a, h, 8, 3, 0, 0, 0)) + z(b'PLTE', PALETTE) +
        z(b'IDAT', zlib.compress(b''.join(b'\0' + bytes(p & 15 for p in r) for r in rows), 9)) + z(b'IEND', b'')).decode()

CSS = '''body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:960px;padding:24px;color:#1d1d1f;background:#fff}h1{font-size:1.6em;margin:0}h2{margin:1.8em 0 .4em;font-size:1.2em}
.sum{font-size:1.1em;margin:.6em 0 0}.f{border:1px solid #d5d5da;border-left:6px solid #888;border-radius:6px;padding:12px 16px;margin:12px 0}.s0{border-left-color:#c62828}.s1{border-left-color:#e08a00}.s2{border-left-color:#5a7fb0}
.f h3{margin:0;font-size:1.05em}.m{color:#5c5c66;font-size:.9em}pre{background:#f4f4f7;padding:8px 12px;border-radius:4px;overflow-x:auto;font-size:.88em}.p{display:grid;grid-template-columns:1fr 1fr;gap:4px 12px;margin:0 0 18px}.p img{width:100%;image-rendering:pixelated}
@media(prefers-color-scheme:dark){body{background:#17171a;color:#e8e8ec}.f{border-top-color:#3a3a42;border-right-color:#3a3a42;border-bottom-color:#3a3a42}pre{background:#222228}.m{color:#a5a5b0}}'''

def summary(rep):
    c = collections.Counter(i['severity'] for i in rep.list)
    if not rep.list: return 'No problems found in the part that ran' + (', but that was probably only the start.' if rep.idle else '.')
    head = 'This program does not work on NTSC as it is.' if c[0] else 'This program runs on NTSC, but probably not as intended.' if c[1] else 'This program seems to work on NTSC. A few things are worth a look.'
    return head + ' Findings: ' + ', '.join('%d %s' % (c[k], SEV[k]) for k in range(3) if c[k]) + '.'

LIMITS = ['Only code that ran in the first %s seconds was judged. Scenes, levels and menus that were not reached were not checked%s.',
          'The checker cannot tell whether a picture looks right or music sounds right. Compare the pictures below, and listen.',
          'VICE is very good, but it is not a real C64. Loaders and disk swaps above all should be tried on real NTSC hardware.']

def write_html(rep, prog, seconds, path):
    e = html.escape; P, Q = rep.pal, rep.nt; o = ['<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NTSC check: %s</title><style>%s</style>' % (e(prog), CSS),
        '<h1>NTSC check: %s</h1><p class="sum">%s</p>' % (e(prog), e(summary(rep)))]
    for s in range(3):
        L = [i for i in rep.list if i['severity'] == s]
        if L: o.append('<h2>%s</h2>' % SEV[s].capitalize())
        for i in L:
            t = ', '.join('%g s' % x for x in i['times'][:6]); w = ' · '.join(x for x in ((('note table at ' if i['kind'] == 'pitch' and not i['detail'] else 'code at ') + rep.name(i['pc'])) if i['pc'] is not None else '', 'first seen at ' + t if t else '') if x)
            o.append('<div class="f s%d"><h3>%s</h3><div class="m">%s</div><p>%s</p><p><b>What helps:</b> %s</p>%s</div>' % (s, e(i['title']), e(w), e(i['why']), e(i['advice']), '<pre>%s</pre>' % e(i['detail']) if i['detail'] else ''))
    if rep.good: o.append('<h2>Also noticed</h2>' + ''.join('<p>%s</p>' % e(x) for x in rep.good))
    o.append('<h2>What this check does not tell you</h2><ul>%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in limits(rep, seconds)))
    o.append('<h2>PAL and NTSC side by side</h2><p class="m">The same moments of the program, as well as they could be matched. Times are seconds since power-on.</p>')
    n = 14; T = [P['win'][round(k * (len(P['win']) - 1) / (n - 1))] for k in range(n)] if len(P['win']) > n else P['win']; last = None
    for w in T:
        t = mapped(rep.path, w['clk']); q, same = partner(rep, w)
        o.append('<div class="p"><img alt="PAL" src="%s"><img alt="NTSC" src="%s"><div class="m">PAL, %.0f s</div><div class="m">NTSC, %.0f s%s</div></div>' % (png(w), png(q), w['clk'] / P['hz'], q['clk'] / Q['hz'], ' (stopped)' if rep.stop and t > rep.stop[1] + Q['hz'] else ''))
    with open(path, 'w', encoding='utf-8') as f: f.write('\n'.join(o) + '</html>\n')

def limits(rep, seconds):
    j = rep.pal['win'][-1]['jam']
    return (['On PAL the program crashed after %.0f seconds (at %s), so nothing after that was compared. If it was made for NTSC only, that is no surprise.' % (rep.pal['end'] / rep.pal['hz'], rep.name(j))] if j is not None else []) + ([rep.idle] if rep.idle else []) + (['These presses changed little or nothing, so parts of the program may be missing here: %s. Look at the pictures, and try another key or moment.' % '; '.join(rep.dead)] if getattr(rep, 'dead', None) else []) + [LIMITS[0] % ('%g' % seconds, ', and nothing after the point where NTSC stops could be compared' if rep.stop else '')] + LIMITS[1:]

def load_labels(path):
    d = {}
    if path:
        for l in open(path, errors='replace'):
            m = re.match(r'\s*al\s+(?:C:)?([0-9a-fA-F]{1,6})\s+\.?(\S+)', l) or re.match(r'\s*(?:\.label\s+)?([A-Za-z_@.][\w@.]*)\s*(?::?=|\.?equ)\s*\$([0-9a-fA-F]{1,4})\b', l)
            if m: a, n = (m[1], m[2]) if l.split()[0] == 'al' else (m[2], m[1]); d.setdefault(int(a, 16) & 0xffff, n)
        if not d: print('note: no labels understood in ' + path, file=sys.stderr)
    k = sorted(a for a in d if a >= 0x200 and not 0xd000 <= a < 0xe000); return k, [d[a] for a in k]

def main():
    p = argparse.ArgumentParser(usage=__doc__, add_help=False); A = p.add_argument
    A('program'); A('--seconds', type=float, default=120); A('--labels'); A('--press', default=''); A('--disk', default=''); A('--pal'); A('--pal-disk', default=''); A('--out'); A('--json'); A('--vice'); A('--model', default='ntsc', choices=['ntsc', 'newntsc', 'oldntsc']); A('--quick', action='store_true'); A('--raw', help=argparse.SUPPRESS)
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'): print(__doc__); return 0 if len(sys.argv) > 1 else 2
    a = p.parse_args()
    if not os.path.isfile(a.program): print('no such file: ' + a.program, file=sys.stderr); return 2
    if a.seconds < 10: print('--seconds must be 10 or more: starting and loading take a few seconds', file=sys.stderr); return 2
    with open(a.program, 'rb') as f: d = f.read(3)
    if len(d) < 3 or a.program.lower().endswith(('.txt', '.zip', '.lnx', '.asm')): print('this is not a C64 program or disk image: ' + a.program, file=sys.stderr); return 2
    exe = find_vice(a.vice); labels = load_labels(a.labels); fire = []; t0 = time.time()
    for x in filter(None, a.press.upper().replace(' ', '').split(',')):
        k, _, t = x.partition('@')
        if k not in JOY and k not in KEYS or not re.match(r'^[\d.]+$', t): print('--press: not understood: %s (example: SPACE@12,FIRE@30)' % x, file=sys.stderr); return 2
        fire.append((float(t), k))
    disks = {}
    for opt, t in (('--disk', a.disk), ('--pal-disk', a.pal_disk or a.disk)):
        disks[opt] = []
        for x in filter(None, t.split(',')):
            f, _, sec = x.rpartition('@')
            if not os.path.isfile(f) or not re.match(r'^[\d.]+$', sec): print('%s: no such file or no time: %s (example: side2.d64@150)' % (opt, x), file=sys.stderr); return 2
            disks[opt].append((float(sec), os.path.abspath(f)))
    if a.pal and not os.path.isfile(a.pal): print('no such file: ' + a.pal, file=sys.stderr); return 2
    print('Running %s for %g seconds as PAL and as NTSC ...' % (os.path.basename(a.program), a.seconds), file=sys.stderr)
    with multiprocessing.Pool(2) as pool: R = pool.map(work, [(exe, 'c64', os.path.abspath(a.pal or a.program), a.seconds, fire, disks['--pal-disk']), (exe, a.model, os.path.abspath(a.program), a.seconds, fire, disks['--disk'])])
    for r in R:
        if 'error' in r: print('The check failed: ' + r['error'], file=sys.stderr); return 2
    if a.raw:
        import pickle
        with open(a.raw, 'wb') as f: pickle.dump(R, f)
    if not milestones(R[0]): print('The check failed: none of the program\'s own code was seen running on PAL. Is it a BASIC program, or does it need another way to start?', file=sys.stderr); return 2
    rep = examine(R[0], R[1], labels, bool(a.pal))
    t = .95 * R[0]['end']; save = (when(R[0], t), when(R[1], min(.95 * R[1]['end'], mapped(rep.path, .96 * t))))
    if not a.quick and all(save) and not any(i['severity'] == 0 for i in rep.list):      # after a crash it would only list garbage
        print('Second run: which code runs only on NTSC ...', file=sys.stderr)
        with multiprocessing.Pool(2) as pool: M = pool.map(cover, [(exe, 'c64', os.path.abspath(a.pal or a.program), a.seconds, fire, disks['--pal-disk'], save[0]), (exe, a.model, os.path.abspath(a.program), a.seconds, fire, disks['--disk'], save[1])])
        if all(M): check_only(rep, *M); rep.sort()
    prog = os.path.basename(a.program); out = a.out or os.path.splitext(a.program)[0] + '_ntsc-report.html'
    write_html(rep, prog, a.seconds, out); print(summary(rep) + '\n')
    for i in rep.list: print('[%s] %s%s%s\n    %s\n    What helps: %s\n' % (SEV[i['severity']], i['title'], ' at ' + rep.name(i['pc']) if i['pc'] is not None else '', ' (%g s)' % i['times'][0] if i['times'] else '', i['why'], i['advice']))
    for x in rep.good: print('Also: ' + x)
    print('Not checked: ' + '\n'.join(limits(rep, a.seconds)[:-2]) + '\nReport with pictures: ' + out)
    if a.json:
        with open(a.json, 'w') as f: json.dump(dict(program=prog, seconds=a.seconds, model=a.model, summary=summary(rep), findings=[dict(i, severity=SEV[i['severity']], where=rep.name(i['pc'])) for i in rep.list]), f, indent=1)
    print('(%.0f seconds)' % (time.time() - t0), file=sys.stderr)
    return 1 if any(i['severity'] < 2 for i in rep.list) else 0

if __name__ == '__main__': sys.exit(main())
