#!/usr/bin/env python3
"""scan_pal.py MEM.bin|FILE.prg [LO HI] : list the places in C64 code that are likely to need an NTSC fix.

MEM.bin is a 64K RAM image taken while the part runs or just after it was loaded (see
`vice.sh dump`); scan the unpacked code, not the packed file. LO/HI are hex; default is all of
RAM. It matches byte patterns, so graphics and music give false hits, and values that are
computed or come from tables are only shown as "check by hand". '!!' = very likely broken on
NTSC, '? ' = depends on the context.
"""
import sys
if len(sys.argv) not in (2, 4): sys.exit(__doc__)
b = open(sys.argv[1], 'rb').read()
if len(b) == 65536: m = b + bytes(8); lo, hi = 0x0200, 0xfffa
else: la = b[0] | b[1] << 8; m = bytes(la) + b[2:] + bytes(65544 - la - len(b) + 2); lo, hi = la, la + len(b) - 2
if len(sys.argv) == 4: lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
out = []
def hit(a, sev, what, why): out.append((a, sev, what, why))
w = lambda a: m[a] | m[a + 1] << 8
IMM = {0xa9: 'LDA', 0xa2: 'LDX', 0xa0: 'LDY'}; ST = {0xa9: 0x8d, 0xa2: 0x8e, 0xa0: 0x8c}
STORE = (0x8d, 0x8e, 0x8c); LOAD = (0xad, 0xae, 0xac); CMPA = (0xcd, 0xec, 0xcc)
def near_bit8(a):
    # is there an immediate $D011 value with bit 7 set close by?
    for i in range(max(lo, a - 14), min(hi, a + 14)):
        if m[i] in IMM and m[i + 2] == ST[m[i]] and w(i + 3) == 0xd011: return m[i + 1] >> 7
    # or read-modify-write after the $D012 store: LDA $D011 / ORA #$80 (AND #$7F) / STA $D011
    for i in range(a + 5, min(hi, a + 16)):
        if m[i] in (0x09, 0x29) and m[i + 2] == 0x8d and w(i + 3) == 0xd011:
            if m[i] == 0x09 and m[i + 1] & 0x80: return 1
            if m[i] == 0x29 and not m[i + 1] & 0x80: return 0
    return None
for a in range(lo, hi):
    op = m[a]
    # raster compare values
    if op in IMM and m[a + 2] == ST[op] and w(a + 3) == 0xd012:
        v = m[a + 1]; b8 = near_bit8(a)
        if b8 and v >= 7: hit(a + 1, '!!', f'raster IRQ line {256+v}', 'NTSC lines end at 262: this IRQ never comes. Off-screen work: line 13-40 with bit 7 clear. Else a visible line')
        elif v < 0x38 and v >= 7 and b8 is None: hit(a + 1, '? ', f'raster IRQ line {v} or {256+v}', 'if bit 7 of $D011 is set here, the line does not exist on NTSC')
        elif v >= 0xf0 and not b8: hit(a + 1, '? ', f'raster IRQ line {v}', f'only {262-v} lines before the frame ends: long work here runs into the next frame and hides 256-262 from waits')
        elif v < 7 and not b8: hit(a + 1, '? ', f'raster IRQ line {v}', 'if music/logic before it ends after this line, it is missed and every other frame is lost: line 14-20')
    elif op in STORE and w(a + 1) == 0xd012 and not (m[a - 2] in IMM and ST[m[a - 2]] == op):
        hit(a, '? ', 'raster line from a variable/table', 'check that it stays below 263, and that $D011 bit 7 is not stale when $D012 is written')
    # polling waits
    if op in (0x2c, 0xad, 0xae, 0xac) and w(a + 1) == 0xd011:
        for j in (a + 3, a + 4):
            if m[j] in (0x10, 0x30) and m[j + 1] >= 0xf5:
                bpl = m[j] == 0x10
                hit(j, '!!' if bpl else '? ', 'wait for line 256+ (BPL)' if bpl else 'wait for the top of the frame (BMI)',
                    'only 7 such lines on NTSC: any IRQ at 24x-255 can hide all of them, forever. Skip it, or see patterns.md 2' if bpl else 'usually fine')
                break
    if op == 0xc9 and (m[a - 3] in LOAD and w(a - 2) == 0xd012 or m[a + 2] in CMPA and w(a + 3) == 0xd012):
        hit(a + 1, '? ', f'compare with line {m[a+1]} (or {256+m[a+1]})', 'a wait for 263+ hangs')
    if op in IMM and m[a + 2] in CMPA and w(a + 3) == 0xd012:
        hit(a + 1, '? ', f'wait for line {m[a+1]} (or {256+m[a+1]})', 'a wait for 263+ hangs')
    if op == 0xc9 and m[a+1] < 0x38 and m[a+1] >= 7 and m[a+2] in (0xd0, 0x90) and m[a+3] >= 0xf0 and any(m[i] in LOAD and w(i+1) == 0xd012 for i in range(a - 6, a)):
        hit(a + 1, '!!', f'wait loop on low byte {m[a+1]:#04x}', f'if this means line {256+m[a+1]}, it hangs on NTSC')
    if op in (0xec, 0xcd, 0xcc) and w(a + 1) == 0xd012 and m[a - 1] in (0xe8, 0xc8) :
        hit(a, '!!', 'line-sync step (half-variance)', 'each step is 63 cycles: add 2 per step, keep the jitter logic')
    # timers
    if op in IMM and m[a + 2] == ST[op] and m[a + 4] in (0xdc, 0xdd) and m[a + 3] in (4, 5, 6, 7):
        v, r = m[a + 1], w(a + 3)
        if r & 1 == 0 and v in (0x3e, 0x3f): hit(a + 1, '!!', f'line timer {v:#04x} -> ${r:04x}', 'PAL 63-cycle line. NTSC: +2 ($40/$41)')
        elif r & 1 == 0 and v in (0xc6, 0xc7, 0xc8): hit(a + 1, '!!', f'frame timer low byte {v:#04x} -> ${r:04x}', 'PAL frame 19656 ($4CC7). NTSC: $42C6')
        elif r & 1 and v in (0x4c, 0x4b): hit(a + 1, '!!', f'frame timer high byte {v:#04x} -> ${r:04x}', 'PAL frame 19656 ($4CC7). NTSC: $42C6')
        elif r & 1 == 0 and (v + 1) % 63 == 0: hit(a + 1, '? ', f'timer low byte {v:#04x} -> ${r:04x}', 'a multiple of 63: lines')
        elif r & 1 == 0 and v == 0xf7: hit(a + 1, '? ', f'timer low byte $F7 -> ${r:04x}', '$01F7 = 8 lines of 63. 263 is not a multiple of 8: must be re-aligned every frame')
    if op in (0xed, 0x4d, 0x6d) and w(a + 1) in (0xdc04, 0xdc06, 0xdd04, 0xdd06):
        hit(a, '!!', f'jitter correction from ${w(a+1):04x}', 'stable raster: needs a 65-cycle timer and a new constant (often +2); offset must stay inside the slide')
    # 312-line arithmetic
    if op in (0xc9, 0xe9, 0xe0, 0xc0) and m[a + 1] == 0x38 and any(m[i] in (0xc9, 0xe9, 0xe0, 0xc0) and m[i+1] == 0x38 for i in list(range(a - 12, a)) + list(range(a + 1, a + 12))):
        hit(a + 1, '!!', 'constant $38 = 312-256, twice', 'frame wrap of a multiplexer/scroller. NTSC: $07')
    if op in LOAD and w(a + 1) == 0xd012 and any(m[i] == 0x6c for i in range(a, a + 14)):
        hit(a, '!!', 'jump table indexed by raster line', '263 lines is odd: parity flips every frame, and tables end at 312')
    # FLI: $D011 and $D018 written together, in a loop or again and again
    P = lambda i: m[i] in (0x8d, 0x8e, 0x8c, 0x99, 0x9d) and w(i + 1)
    if P(a) == 0xd011 and any(P(i) == 0xd018 for i in range(a - 9, a + 10)):
        loop = any(m[i] in (0xd0, 0x10, 0x30, 0x90) and m[i + 1] > 0x7f and i + 2 + m[i + 1] - 256 < a - 2 and i + 2 + m[i + 1] - 256 > a - 40 for i in range(a + 3, a + 24))
        again = any(P(i) == 0xd011 for i in range(a + 8, a + 28)) and any(P(i) == 0xd018 for i in range(a + 8, a + 28))
        if loop or again: hit(a, '!!', 'FLI loop' if loop else 'FLI, unrolled', '23 free cycles per line on PAL, 25 on NTSC: +2 after this write, then adjust the delay before it (patterns.md 20)')
    # borders, sprites
    if op in (0x8d, 0x8e, 0x8c, 0xce, 0xee, 0x99, 0x9d) and w(a + 1) == 0xd016:
        hit(a, '? ', '$D016 write', 'if it opens the side border: it must still land on cycle 56 of the line')
    if op in IMM and m[a + 2] == ST[op] and m[a + 4] == 0xd0 and m[a + 3] < 16 and m[a + 3] & 1 and m[a + 1] < 7:
        hit(a + 1, '? ', f'sprite Y = {m[a+1]}', 'shows at line 256+Y too on NTSC')
seen = set(); n = {}
for a, s, x, y in sorted(out):
    if (a, x) in seen: continue
    seen.add((a, x)); n[x[:16]] = n.get(x[:16], 0) + 1
    if n[x[:16]] <= 12: print(f'${a:04X} {s} {x:44} {y}')
    elif n[x[:16]] == 13: print(f'      ... more like "{x}" not shown: narrow LO HI')
