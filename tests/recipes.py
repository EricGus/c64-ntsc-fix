#!/usr/bin/env python3
"""runs assets/recipes.asm in the 6502 core, with interrupts at random moments. Needs acme"""
import sys,os,random,subprocess,tempfile
sys.dont_write_bytecode=True; here=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,here+'/../scripts'); from cpu import CPU
T=tempfile.mkdtemp(); src=T+'/t.asm'
open(src,'w').write('\t!to "%s/t.bin",plain\n\t!source "%s/../assets/recipes.asm"\nplayer inc $f8\n\tbne +\n\tinc $f9\n+\trts\njob inc $fa\n\tldx #200\n-\tdex\n\tbne -\n\tdec $fa\n\tinc $fb\n\trts\n'%(T,here))
subprocess.run(['acme','-l',T+'/t.sym',src],check=True,stdout=subprocess.DEVNULL)
S={l.split()[0]:int(l.split('$')[1].split()[0],16) for l in open(T+'/t.sym') if '$' in l}; code=open(T+'/t.bin','rb').read()
def new():
    m=bytearray(65536); m[0x1000:0x1000+len(code)]=code; m[0xf0]=5; c=CPU(m); c.sp=0xfd; return m,c
def call(c,pc,a=0,x=0):
    c.a,c.x=a,x; c.push(0x02); c.push(0xff); c.pc=pc
    while c.pc!=0x300: c.step()
bad=[]
m,c=new()
for i in range(600): call(c,S['music'])
if m[0xf8]|m[0xf9]<<8!=500: bad.append('music')
for n in range(400):
    call(c,S['wrap'],n&255,n>>8)
    if (c.a,bool(c.c))!=((n&255,False) if n<263 else (n-263,True)): bad.append('wrap %d'%n); break
R=random.Random(2)
for _ in range(3000):
    w=R.randrange(65536); p=R.choice((w,max(0,w-1),min(65535,w+1),R.randrange(65536))); m[S['want']]=w&255; m[S['want']+1]=w>>8; call(c,S['reached'],p&255,p>>8)
    if bool(c.c)!=(p>=w): bad.append('reached'); break
# interrupts at random moments: each due step is done exactly once, and never two jobs inside each other
for seed in range(20):
    m,c=new(); R=random.Random(seed); c.pc=0x400; m[0x400:0x403]=b'\x4c\0\x04'; c.i=0; n=0; gap=R.randrange(100,2600); last=0; deep=0
    while n<240 or c.pc!=0x400:
        if c.pc==0x400 and n>=240: break
        if not c.i and n<240 and c.cyc-last>=gap:
            last=c.cyc; gap=R.randrange(100,2600); n+=1; f=(c.n<<7|c.v<<6|32|c.d<<3|c.i<<2|c.z<<1|c.c); c.push(c.pc>>8); c.push(c.pc&255); c.push(f); c.i=1; c.pc=S['frame']
        c.step(); deep=max(deep,m[0xfa])
        if c.pc==0x400 and m[0xf1]: deep=99                      # back in the main program with a step left over
    if m[0xfb]!=200 or deep!=1 or m[0xf1] or m[0xf2]: bad.append('work, seed %d: %d jobs, depth %d, left %d'%(seed,m[0xfb],deep,m[0xf1])); break
# the shared interrupt entry: the timer calls the player and allows interrupts, the raster goes through IVEC; registers survive
for d019 in (0,0x81):
    m,c=new(); m[0xd019]=d019; m[S['IVEC']]=0; m[S['IVEC']+1]=5; m[0x500:0x505]=bytes((0xe6,0xfc,0x4c,S['leave_i']&255,S['leave_i']>>8)); c.a,c.x,c.y=1,2,3
    c.push(3); c.push(0); c.push(0x24); c.i=1; c.pc=S['even']; seen=1
    while c.pc!=0x300:
        if c.pc==S['player']: seen=c.i
        c.step()
    if (c.a,c.x,c.y,m[0xf8],m[0xfc],seen)!=((1,2,3,1,0,0) if not d019 else (1,2,3,0,1,1)): bad.append('even %02x'%d019)
import shutil; shutil.rmtree(T); print(bad or 'recipes ok'); sys.exit(bool(bad))
