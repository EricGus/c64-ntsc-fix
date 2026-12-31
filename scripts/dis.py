#!/usr/bin/env python3
"""dis.py MEM.bin START END [START END ...] : disassemble ranges (hex) of a 64K RAM image.
MEM.bin may also be a .prg: it is then placed at its own load address."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cpu import dis
if len(sys.argv) < 4: sys.exit(__doc__)
b = open(sys.argv[1], 'rb').read(); mem = bytearray(65539)
if len(b) == 65536: mem[:65536] = b
else: la = b[0] | b[1] << 8; mem[la:la + len(b) - 2] = b[2:]
for lo, hi in zip(sys.argv[2::2], sys.argv[3::2]):
    a, end = int(lo, 16), int(hi, 16)
    while a < end:
        t, n = dis(mem, a); print(f"{a:04X}  {' '.join(f'{mem[a+i]:02X}' for i in range(n)):9} {t}"); a += n
    print()
