# Minimal NMOS 6502 core (official opcodes) with cycle counts. Flat 64K memory.
class CPU:
    def __init__(s, mem):
        s.m=mem; s.a=s.x=s.y=0; s.sp=0xFD; s.pc=0; s.c=s.z=s.i=s.d=s.v=s.n=0; s.cyc=0
        s.rhook=None; s.whook=None; s.written=bytearray(65536)
    def rd(s,a):
        a&=0xFFFF
        if s.rhook:
            r=s.rhook(a)
            if r is not None: return r
        return s.m[a]
    def wr(s,a,v):
        a&=0xFFFF; v&=0xFF
        if s.whook and s.whook(a,v): return
        s.m[a]=v; s.written[a]=1
    def rw(s,a): return s.rd(a)|s.rd(a+1)<<8
    def push(s,v): s.wr(0x100+s.sp,v); s.sp=(s.sp-1)&0xFF
    def pop(s): s.sp=(s.sp+1)&0xFF; return s.rd(0x100+s.sp)
    def p(s): return s.n<<7|s.v<<6|0x20|s.d<<3|s.i<<2|s.z<<1|s.c
    def setp(s,v): s.n=v>>7&1;s.v=v>>6&1;s.d=v>>3&1;s.i=v>>2&1;s.z=v>>1&1;s.c=v&1
    def nz(s,v): v&=0xFF; s.n=v>>7; s.z=int(v==0); return v
    def irq(s,vec=0xFFFE):
        s.push(s.pc>>8); s.push(s.pc&0xFF); s.push(s.p()&0xEF); s.i=1; s.pc=s.rw(vec); s.cyc+=7
    def step(s):
        pc=s.pc; op=s.rd(pc); s.pc=(pc+1)&0xFFFF
        e=OPS.get(op)
        if e is None: raise RuntimeError(f"illegal opcode ${op:02X} at ${pc:04X}")
        name,mode,cyc=e
        addr,extra=s.ea(mode)
        s.cyc+=cyc
        getattr(s,'o_'+name)(mode,addr,extra)
        return pc,op
    def ea(s,mode):
        pc=s.pc
        if mode=='imp' or mode=='acc': return None,0
        if mode=='imm': s.pc+=1; return pc,0
        if mode=='zp': s.pc+=1; return s.rd(pc),0
        if mode=='zpx': s.pc+=1; return (s.rd(pc)+s.x)&0xFF,0
        if mode=='zpy': s.pc+=1; return (s.rd(pc)+s.y)&0xFF,0
        if mode=='abs': s.pc+=2; return s.rw(pc),0
        if mode=='abx': s.pc+=2; b=s.rw(pc); a=(b+s.x)&0xFFFF; return a,int((a^b)>>8!=0)
        if mode=='aby': s.pc+=2; b=s.rw(pc); a=(b+s.y)&0xFFFF; return a,int((a^b)>>8!=0)
        if mode=='izx': s.pc+=1; z=(s.rd(pc)+s.x)&0xFF; return s.rd(z)|s.rd((z+1)&0xFF)<<8,0
        if mode=='izy': s.pc+=1; z=s.rd(pc); b=s.rd(z)|s.rd((z+1)&0xFF)<<8; a=(b+s.y)&0xFFFF; return a,int((a^b)>>8!=0)
        if mode=='ind': s.pc+=2; b=s.rw(pc); return s.rd(b)|s.rd((b&0xFF00)|((b+1)&0xFF))<<8,0
        if mode=='rel': s.pc+=1; o=s.rd(pc); o=o-256 if o>127 else o; return (s.pc+o)&0xFFFF,0
    def br(s,cond,a):
        if cond: s.cyc+=1+int((a^s.pc)>>8!=0); s.pc=a
    def val(s,mode,a): return s.a if mode=='acc' else s.rd(a)
    def put(s,mode,a,v):
        if mode=='acc': s.a=v&0xFF
        else: s.wr(a,v)
    def o_LDA(s,m,a,x): s.a=s.nz(s.rd(a)); s.cyc+=x
    def o_LDX(s,m,a,x): s.x=s.nz(s.rd(a)); s.cyc+=x
    def o_LDY(s,m,a,x): s.y=s.nz(s.rd(a)); s.cyc+=x
    def o_STA(s,m,a,x): s.wr(a,s.a)
    def o_STX(s,m,a,x): s.wr(a,s.x)
    def o_STY(s,m,a,x): s.wr(a,s.y)
    def o_TAX(s,m,a,x): s.x=s.nz(s.a)
    def o_TAY(s,m,a,x): s.y=s.nz(s.a)
    def o_TXA(s,m,a,x): s.a=s.nz(s.x)
    def o_TYA(s,m,a,x): s.a=s.nz(s.y)
    def o_TSX(s,m,a,x): s.x=s.nz(s.sp)
    def o_TXS(s,m,a,x): s.sp=s.x
    def o_PHA(s,m,a,x): s.push(s.a)
    def o_PHP(s,m,a,x): s.push(s.p()|0x10)
    def o_PLA(s,m,a,x): s.a=s.nz(s.pop())
    def o_PLP(s,m,a,x): s.setp(s.pop())
    def o_AND(s,m,a,x): s.a=s.nz(s.a&s.rd(a)); s.cyc+=x
    def o_ORA(s,m,a,x): s.a=s.nz(s.a|s.rd(a)); s.cyc+=x
    def o_EOR(s,m,a,x): s.a=s.nz(s.a^s.rd(a)); s.cyc+=x
    def o_BIT(s,m,a,x): v=s.rd(a); s.z=int(s.a&v==0); s.n=v>>7&1; s.v=v>>6&1
    def adc(s,v):
        if s.d:
            lo=(s.a&15)+(v&15)+s.c
            if lo>9: lo+=6
            hi=(s.a>>4)+(v>>4)+(lo>15)
            s.z=int(((s.a+v+s.c)&0xFF)==0); s.n=hi>>3&1
            s.v=int((~(s.a^v)&(s.a^(hi<<4))&0x80)!=0)
            if hi>9: hi+=6
            s.c=int(hi>15); s.a=((hi<<4)|(lo&15))&0xFF
        else:
            r=s.a+v+s.c; s.v=int((~(s.a^v)&(s.a^r)&0x80)!=0); s.c=int(r>0xFF); s.a=s.nz(r)
    def o_ADC(s,m,a,x): s.adc(s.rd(a)); s.cyc+=x
    def o_SBC(s,m,a,x):
        v=s.rd(a); s.cyc+=x
        if s.d:
            r=s.a-v-(1-s.c); lo=(s.a&15)-(v&15)-(1-s.c); hi=(s.a>>4)-(v>>4)
            if lo<0: lo-=6; hi-=1
            if hi<0: hi-=6
            s.v=int(((s.a^v)&(s.a^r)&0x80)!=0); s.c=int(r>=0); s.nz(r); s.a=((hi<<4)|(lo&15))&0xFF
        else: s.adc(v^0xFF)
    def cmp(s,r,v): t=r-v; s.c=int(t>=0); s.nz(t)
    def o_CMP(s,m,a,x): s.cmp(s.a,s.rd(a)); s.cyc+=x
    def o_CPX(s,m,a,x): s.cmp(s.x,s.rd(a))
    def o_CPY(s,m,a,x): s.cmp(s.y,s.rd(a))
    def o_INC(s,m,a,x): s.wr(a,s.nz(s.rd(a)+1))
    def o_DEC(s,m,a,x): s.wr(a,s.nz(s.rd(a)-1))
    def o_INX(s,m,a,x): s.x=s.nz(s.x+1)
    def o_INY(s,m,a,x): s.y=s.nz(s.y+1)
    def o_DEX(s,m,a,x): s.x=s.nz(s.x-1)
    def o_DEY(s,m,a,x): s.y=s.nz(s.y-1)
    def o_ASL(s,m,a,x): v=s.val(m,a); s.c=v>>7; s.put(m,a,s.nz(v<<1))
    def o_LSR(s,m,a,x): v=s.val(m,a); s.c=v&1; s.put(m,a,s.nz(v>>1))
    def o_ROL(s,m,a,x): v=s.val(m,a); r=(v<<1)|s.c; s.c=v>>7; s.put(m,a,s.nz(r))
    def o_ROR(s,m,a,x): v=s.val(m,a); r=(v>>1)|(s.c<<7); s.c=v&1; s.put(m,a,s.nz(r))
    def o_JMP(s,m,a,x): s.pc=a
    def o_JSR(s,m,a,x): r=(s.pc-1)&0xFFFF; s.push(r>>8); s.push(r&0xFF); s.pc=a
    def o_RTS(s,m,a,x): s.pc=((s.pop()|s.pop()<<8)+1)&0xFFFF
    def o_RTI(s,m,a,x): s.setp(s.pop()); s.pc=s.pop()|s.pop()<<8
    def o_BRK(s,m,a,x): s.pc+=1; s.push(s.pc>>8); s.push(s.pc&0xFF); s.push(s.p()|0x10); s.i=1; s.pc=s.rw(0xFFFE)
    def o_BCC(s,m,a,x): s.br(not s.c,a)
    def o_BCS(s,m,a,x): s.br(s.c,a)
    def o_BNE(s,m,a,x): s.br(not s.z,a)
    def o_BEQ(s,m,a,x): s.br(s.z,a)
    def o_BPL(s,m,a,x): s.br(not s.n,a)
    def o_BMI(s,m,a,x): s.br(s.n,a)
    def o_BVC(s,m,a,x): s.br(not s.v,a)
    def o_BVS(s,m,a,x): s.br(s.v,a)
    def o_CLC(s,m,a,x): s.c=0
    def o_SEC(s,m,a,x): s.c=1
    def o_CLI(s,m,a,x): s.i=0
    def o_SEI(s,m,a,x): s.i=1
    def o_CLD(s,m,a,x): s.d=0
    def o_SED(s,m,a,x): s.d=1
    def o_CLV(s,m,a,x): s.v=0
    def o_NOP(s,m,a,x): pass
T="""
00 BRK imp 7|01 ORA izx 6|05 ORA zp 3|06 ASL zp 5|08 PHP imp 3|09 ORA imm 2|0A ASL acc 2|0D ORA abs 4|0E ASL abs 6
10 BPL rel 2|11 ORA izy 5|15 ORA zpx 4|16 ASL zpx 6|18 CLC imp 2|19 ORA aby 4|1D ORA abx 4|1E ASL abx 7
20 JSR abs 6|21 AND izx 6|24 BIT zp 3|25 AND zp 3|26 ROL zp 5|28 PLP imp 4|29 AND imm 2|2A ROL acc 2|2C BIT abs 4|2D AND abs 4|2E ROL abs 6
30 BMI rel 2|31 AND izy 5|35 AND zpx 4|36 ROL zpx 6|38 SEC imp 2|39 AND aby 4|3D AND abx 4|3E ROL abx 7
40 RTI imp 6|41 EOR izx 6|45 EOR zp 3|46 LSR zp 5|48 PHA imp 3|49 EOR imm 2|4A LSR acc 2|4C JMP abs 3|4D EOR abs 4|4E LSR abs 6
50 BVC rel 2|51 EOR izy 5|55 EOR zpx 4|56 LSR zpx 6|58 CLI imp 2|59 EOR aby 4|5D EOR abx 4|5E LSR abx 7
60 RTS imp 6|61 ADC izx 6|65 ADC zp 3|66 ROR zp 5|68 PLA imp 4|69 ADC imm 2|6A ROR acc 2|6C JMP ind 5|6D ADC abs 4|6E ROR abs 6
70 BVS rel 2|71 ADC izy 5|75 ADC zpx 4|76 ROR zpx 6|78 SEI imp 2|79 ADC aby 4|7D ADC abx 4|7E ROR abx 7
81 STA izx 6|84 STY zp 3|85 STA zp 3|86 STX zp 3|88 DEY imp 2|8A TXA imp 2|8C STY abs 4|8D STA abs 4|8E STX abs 4
90 BCC rel 2|91 STA izy 6|94 STY zpx 4|95 STA zpx 4|96 STX zpy 4|98 TYA imp 2|99 STA aby 5|9A TXS imp 2|9D STA abx 5
A0 LDY imm 2|A1 LDA izx 6|A2 LDX imm 2|A4 LDY zp 3|A5 LDA zp 3|A6 LDX zp 3|A8 TAY imp 2|A9 LDA imm 2|AA TAX imp 2|AC LDY abs 4|AD LDA abs 4|AE LDX abs 4
B0 BCS rel 2|B1 LDA izy 5|B4 LDY zpx 4|B5 LDA zpx 4|B6 LDX zpy 4|B8 CLV imp 2|B9 LDA aby 4|BA TSX imp 2|BC LDY abx 4|BD LDA abx 4|BE LDX aby 4
C0 CPY imm 2|C1 CMP izx 6|C4 CPY zp 3|C5 CMP zp 3|C6 DEC zp 5|C8 INY imp 2|C9 CMP imm 2|CA DEX imp 2|CC CPY abs 4|CD CMP abs 4|CE DEC abs 6
D0 BNE rel 2|D1 CMP izy 5|D5 CMP zpx 4|D6 DEC zpx 6|D8 CLD imp 2|D9 CMP aby 4|DD CMP abx 4|DE DEC abx 7
E0 CPX imm 2|E1 SBC izx 6|E4 CPX zp 3|E5 SBC zp 3|E6 INC zp 5|E8 INX imp 2|E9 SBC imm 2|EA NOP imp 2|EC CPX abs 4|ED SBC abs 4|EE INC abs 6
F0 BEQ rel 2|F1 SBC izy 5|F5 SBC zpx 4|F6 INC zpx 6|F8 SED imp 2|F9 SBC aby 4|FD SBC abx 4|FE INC abx 7
"""
OPS={}
for e in T.replace('\n','|').split('|'):
    e=e.strip()
    if e: o,n,m,c=e.split(); OPS[int(o,16)]=(n,m,int(c))
SIZE={'imp':1,'acc':1,'imm':2,'zp':2,'zpx':2,'zpy':2,'izx':2,'izy':2,'rel':2,'abs':3,'abx':3,'aby':3,'ind':3}
def dis(mem,a):
    op=mem[a]; e=OPS.get(op)
    if not e: return f".byte ${op:02X}",1
    n,m,_=e; b1=mem[(a+1)&0xFFFF]; w=b1|mem[(a+2)&0xFFFF]<<8
    f={'imp':'','acc':' A','imm':f' #${b1:02X}','zp':f' ${b1:02X}','zpx':f' ${b1:02X},X','zpy':f' ${b1:02X},Y',
       'izx':f' (${b1:02X},X)','izy':f' (${b1:02X}),Y','abs':f' ${w:04X}','abx':f' ${w:04X},X','aby':f' ${w:04X},Y',
       'ind':f' (${w:04X})','rel':f' ${(a+2+(b1-256 if b1>127 else b1))&0xFFFF:04X}'}[m]
    return n+f,SIZE[m]
# --- common undocumented opcodes ---
def _lax(s,m,a,x): s.a=s.x=s.nz(s.rd(a)); s.cyc+=x
def _sax(s,m,a,x): s.wr(a,s.a&s.x)
def _dcp(s,m,a,x): v=(s.rd(a)-1)&0xFF; s.wr(a,v); s.cmp(s.a,v)
def _isc(s,m,a,x): v=(s.rd(a)+1)&0xFF; s.wr(a,v); s.adc(v^0xFF) if not s.d else None
def _slo(s,m,a,x): v=s.rd(a); s.c=v>>7; v=(v<<1)&0xFF; s.wr(a,v); s.a=s.nz(s.a|v)
def _sre(s,m,a,x): v=s.rd(a); s.c=v&1; v>>=1; s.wr(a,v); s.a=s.nz(s.a^v)
def _rla(s,m,a,x): v=s.rd(a); r=((v<<1)|s.c)&0xFF; s.c=v>>7; s.wr(a,r); s.a=s.nz(s.a&r)
def _rra(s,m,a,x): v=s.rd(a); r=(v>>1)|(s.c<<7); s.c=v&1; s.wr(a,r); s.adc(r)
def _anc(s,m,a,x): s.a=s.nz(s.a&s.rd(a)); s.c=s.n
def _alr(s,m,a,x): v=s.a&s.rd(a); s.c=v&1; s.a=s.nz(v>>1)
def _sbx(s,m,a,x): t=(s.a&s.x)-s.rd(a); s.c=int(t>=0); s.x=s.nz(t)
def _arr(s,m,a,x):                       # binary mode only
    if s.d: raise RuntimeError('ARR in decimal mode is not supported')
    v=s.a&s.rd(a); s.a=s.nz(v>>1|s.c<<7); s.c=s.a>>6&1; s.v=s.c^(s.a>>5&1)
def _nopx(s,m,a,x): s.cyc+=x
for n,f in dict(LAX=_lax,SAX=_sax,DCP=_dcp,ISC=_isc,SLO=_slo,SRE=_sre,RLA=_rla,RRA=_rra,ANC=_anc,ALR=_alr,SBX=_sbx,ARR=_arr,NOPX=_nopx).items():
    setattr(CPU,'o_'+n,f)
U="""A7 LAX zp 3|B7 LAX zpy 4|AF LAX abs 4|BF LAX aby 4|A3 LAX izx 6|B3 LAX izy 5|87 SAX zp 3|97 SAX zpy 4|8F SAX abs 4|83 SAX izx 6
C7 DCP zp 5|D7 DCP zpx 6|CF DCP abs 6|DF DCP abx 7|DB DCP aby 7|C3 DCP izx 8|D3 DCP izy 8
E7 ISC zp 5|F7 ISC zpx 6|EF ISC abs 6|FF ISC abx 7|FB ISC aby 7|E3 ISC izx 8|F3 ISC izy 8
07 SLO zp 5|17 SLO zpx 6|0F SLO abs 6|1F SLO abx 7|1B SLO aby 7|03 SLO izx 8|13 SLO izy 8
47 SRE zp 5|57 SRE zpx 6|4F SRE abs 6|5F SRE abx 7|5B SRE aby 7|43 SRE izx 8|53 SRE izy 8
27 RLA zp 5|37 RLA zpx 6|2F RLA abs 6|3F RLA abx 7|3B RLA aby 7|23 RLA izx 8|33 RLA izy 8
67 RRA zp 5|77 RRA zpx 6|6F RRA abs 6|7F RRA abx 7|7B RRA aby 7|63 RRA izx 8|73 RRA izy 8
0B ANC imm 2|2B ANC imm 2|4B ALR imm 2|6B ARR imm 2|CB SBX imm 2|EB SBC imm 2
1A NOP imp 2|3A NOP imp 2|5A NOP imp 2|7A NOP imp 2|DA NOP imp 2|FA NOP imp 2|80 NOPX imm 2|04 NOPX zp 3|44 NOPX zp 3|64 NOPX zp 3
14 NOPX zpx 4|34 NOPX zpx 4|54 NOPX zpx 4|74 NOPX zpx 4|D4 NOPX zpx 4|F4 NOPX zpx 4|0C NOPX abs 4|1C NOPX abx 4|3C NOPX abx 4|5C NOPX abx 4|7C NOPX abx 4|DC NOPX abx 4|FC NOPX abx 4"""
for e in U.replace('\n','|').split('|'):
    o,n,m,c=e.split(); OPS[int(o,16)]=(n,m,int(c))
