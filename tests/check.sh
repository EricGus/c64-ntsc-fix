#!/bin/zsh
# check.sh : quick check of the skill. Needs neither VICE nor any C64 software. Run it after every change
# and before publishing. Extra private words to look for: PRIVATE='name|host' tests/check.sh
cd ${0:A:h}/.. || exit 1; bad=0; fail(){ echo "FAIL: $1"; bad=1 }
for f in scripts/*.sh tests/*.sh; do zsh -n $f || fail "$f: syntax"; done
for f in scripts/*.py; do python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" $f || fail "$f: syntax"; done
for f in scripts/*; do [[ -d $f ]] || grep -q "scripts/${f:t}" SKILL.md || fail "$f is not mentioned in SKILL.md"; done
for r in $(grep -oh '\(scripts\|references\|tests\)/[a-z0-9_]*\.[a-z]*' *.md references/*.md | sort -u); do [[ -f $r ]] || fail "$r is mentioned but missing"; done
# private details: home folders, mail addresses, local network addresses, MAC addresses
grep -rnIE --exclude=check.sh --exclude-dir=.git "/(Users|home|Volumes)/[A-Za-z]|[A-Za-z0-9._]+@[A-Za-z0-9.-]+\.(com|org|net|io|dev|edu|gov|de|uk|se|eu|me)\b|\b(192\.168|10\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]+\.[0-9]+|([0-9A-F]{2}:){5}[0-9A-F]{2}${PRIVATE:+|\b($PRIVATE)\b}" . && fail "private details, see above"
# nothing that belongs to somebody else
find . \( -iname '*.d64' -o -iname '*.g64' -o -iname '*.crt' -o -iname '*.prg' -o -iname '*.sid' -o -iname '*.rom' -o -iname '*.vsf' -o -iname '*.log' \) | grep . && fail "C64 files or logs, see above"
# the 6502 core: 5 * 7 by adding, in a loop
python3 - <<'P' || fail "cpu.py"
import sys; sys.path.insert(0,'scripts'); sys.dont_write_bytecode=True; import cpu
m=bytearray(65536); p=bytes.fromhex('a900a205186907cad0fa85028d0004'); m[0x1000:0x1000+len(p)]=p; c=cpu.CPU(m); c.pc=0x1000
while c.pc!=0x1000+len(p): c.step()
m[0x1100:0x1105]=bytes.fromhex('38a9ff6b80'); c.pc=0x1100                  # ARR: SEC, LDA #$FF, ARR #$80 gives $C0, carry set, overflow set
for _ in range(3): c.step()
sys.exit(m[0x400]!=35 or (c.a,c.c,c.v,c.n)!=(0xC0,1,1,1))
P
# the scanner must see an FLI loop and an impossible raster line, and no FLI in a plain setup
T=$(mktemp); python3 - $T <<'P'
import sys; open(sys.argv[1],'wb').write(bytes.fromhex('0010'+'a200bd00118d18d0bd07128d11d0e8e0d4d0ef'+'60'*40+'a91b8d11d0a9158d18d0'+'60'*40+'a99b8d11d0a92f8d12d060'))
P
O=$(python3 -B scripts/scan_pal.py $T); [[ $(grep -c 'FLI' <<<$O) = 1 ]] && grep -q 'line 303' <<<$O || fail "scan_pal.py"; rm -f $T
# a PAL note table must be recognized as one, and an NTSC table as that
for hz in 985248 1022727; do T=$(mktemp); python3 - $hz > $T <<'P'
import sys,subprocess,tempfile,os
hz=float(sys.argv[1]); m=bytearray(65536)
for i in range(96):
    f=min(65535,round(440*2**((i-57)/12)*16777216/hz)); m[0x1800+i]=f&255; m[0x1860+i]=f>>8
m[0x1000:0x100c]=bytes.fromhex('b900188d00d4b960188d01d4'); f=tempfile.mktemp(); open(f,'wb').write(m)
print(subprocess.run([sys.executable,'-B','scripts/tune.py','find',f],capture_output=True,text=True).stdout); os.remove(f)
P
  if [[ $hz = 985248 ]]; then grep -qi 'PAL' $T && ! grep -qi 'NTSC already' $T || fail "tune.py: PAL table"; else grep -qi 'NTSC already' $T || fail "tune.py: NTSC table"; fi
  rm -f $T; done
# the music comparison: equal logs pass, a cut-off call is reported
T=$(mktemp -d); python3 - $T <<'P'
import sys
def log(name,cut):
    n=0; o=[]
    def ev(k,a,pc,v,t):
        global_n[0]+=1; o.append('#%d (Trace %5s %s)    1/$001,  1/$01\n.C:%s  8D %s %s    STA $%s      - A:%02X X:00 Y:00 SP:ff ..-..IZC %d\n'%(global_n[0],k,a,pc,a[2:],a[:2],a,v,t))
    global_n=[0]
    for i in range(60):
        t=i*17095; ev('exec','1000','1000',0,t)
        for r in range(3 if cut and i==40 else 21): ev('store','d4%02x'%r,'1100',(i*3+r)&15 if r%7 not in(0,1) else 32,t+10*r+9)
    open(name,'w').write(''.join(o))
d=sys.argv[1]; log(d+'/a',0); log(d+'/b',1)
P
O=$(python3 -B scripts/sidcmp.py $T/a $T/b 1000); [[ $O = *'few writes'*': 1,'* ]] || fail "sidcmp.py"; rm -r $T
# the pointer search: step 2 writes through $68, set in step 1, and through $6A, which it sets itself
python3 -B - <<'P' || fail "zpinit.py"
import sys,os,tempfile; sys.path.insert(0,'scripts'); import zpinit as z
def log(start,*ev):
    f=tempfile.mktemp(); t='#1 (Trace  exec %04x)\n.C:%04x  EA          NOP\n'%(start,start)
    for k,a,pc,b in ev: t+='#2 (Trace  %s %04x)\n.C:%04x  %-11s XXX\n'%(k,a,pc,b)
    open(f,'w').write(t); return f
L=[log(0x1000,('store',0x68,0x1002,'85 68'),('store',0x69,0x1004,'85 69')),
   log(0x2000,('store',0x6a,0x2002,'85 6A'),('store',0x6b,0x2004,'85 6B'),('load',0x68,0x2006,'91 68'),('load',0x69,0x2006,'91 68'),('load',0x6a,0x2008,'91 6A'),('load',0x68,0x200a,'B1 68'))]
r=z.check([(0x1000,1,''),(0x2000,2,'')],L); [os.remove(f) for f in L]
sys.exit([(k,pc,p) for k,pc,p,_,_ in r]!=[(1,'2006',0x68),(1,'2006',0x69)])
P
# the checker, on two made-up recordings: an interrupt on line 300 that stops NTSC must be found, and two equal runs must be clean
python3 -B - <<'P' || fail "ntsc_check.py"
import sys,struct,zlib; sys.path.insert(0,'scripts'); import ntsc_check as n
def run(model,line,stop,steady=0):
    L,C,hz=n.MACHINES[model]; rom=bytes(65536); ev=[(7*hz,50,0,0x2006,bytes.fromhex('8d1ad0'),0xd01a,1,0xf0)]; W=[]; shot=struct.pack('<IHHHHHHB',13,384,272,0,0,384,272,8)+bytes(4)+bytes(384*272)
    for t in range(40):
        raw=b''
        for i in range(4000):
            pc=0x1000+(0 if stop and t>=9 else i%200+(i%15+200 if steady==2 and t==30 and i>3900 else 0) if steady else t*40+i%40); raw+=n.HIST.pack(pc,0,0,0,0xf0,0x20,0x2f,0x35,t*hz+i*4+1,b'\xea\0\0\0')
        w=n.window(raw,bytes(65536),rom); w.update(clk=t*hz+20000,ram=zlib.compress(bytes(65536)),io=bytes(47),shot=zlib.compress(shot)); W.append(w)
    for f in range(8*hz//(L*C),(9 if stop else 40)*hz//(L*C)):
        c=f*L*C+50*C+10; ev.append((c,50,10,0x2000,bytes.fromhex('8d11d0'),0xd011,0x9b if line>255 else 0x1b,0xf0)); ev.append((c+6,50,16,0x2003,bytes.fromhex('8d12d0'),0xd012,line&255,0xf0))
    return dict(model=model,lines=L,cpl=C,hz=hz,phase=0,ev=ev,win=W,end=40*hz,detects=set())
def got(line,stop): return sorted((i['kind'],i['severity']) for i in n.examine(run('c64',line,False),run('ntsc',line,stop),([],[])).list)
bad,ok=got(300,True),got(100,False); print(bad,ok) if ok or ('line',0) not in bad or ('hang',0) not in bad else None
one=[i['kind'] for i in n.examine(run('c64',100,False,2),run('ntsc',100,False,1),([],[])).list]; print('steady program:',one) if one else None   # rare code on PAL only is no hang
sys.exit('hang' in one or bool(ok) or ('line',0) not in bad or ('hang',0) not in bad)
P
# vector, drift and dropped music calls: a run with one of each against a good one, and two good ones
python3 -B - <<'P' || fail "ntsc_check.py: vector, drift, dropped frames"
import sys,struct,zlib; sys.path.insert(0,'scripts'); import ntsc_check as n
def run(model,bad):
    L,C,hz=n.MACHINES[model]; W=[]; ev=[]; fr=L*C; shot=zlib.compress(struct.pack('<IHHHHHHB',13,384,272,0,0,384,272,8)+bytes(4)+bytes(384*272)); g=C-1 if bad else C
    for t in range(40):
        raw=b''.join(n.HIST.pack(0x1000+t*40+i%40,0,0,0,0xf0,0x20,0x2f,0x35,t*hz+i*4+1,b'\xea\0\0\0') for i in range(4000))+b''.join(n.HIST.pack(0x3000,0,0,0,0xf0,0x20,0x2f,0x35,t*hz+20000+i*g,b'\x8d\x16\xd0\0') for i in range(40))
        w=n.window(raw,bytes(65536),bytes(65536)); w.update(clk=t*hz+30000,ram=zlib.compress(bytes(65536)),io=bytes(47),shot=shot); W.append(w)
    for k in range(39*50):
        if bad and 1000<k<1020 and k%2: continue
        ev.append((int(k*hz/50),50,10,0x2000,bytes.fromhex('8d04d4'),0xd404,0x41,0xf0))
    if bad: ev.append((20*hz,240,10,0x29f9,bytes.fromhex('916a'),0xffff,0xb9,0xf0))
    ev.sort(); return dict(model=model,lines=L,cpl=C,hz=hz,phase=0,ev=ev,win=W,end=40*hz,detects=set())
k=lambda bad: {i['kind'].split()[0] for i in n.examine(run('c64',False),run('ntsc',bad),([],[]),True).list}
a,b=k(True),k(False); ok={'vector','drift','burst'}<=a and not {'vector','drift','burst'}&b
if not ok: print(a,b)
sys.exit(not ok)
P
# sprite pointers: a scroll that PAL finishes before the sprites are set up, and NTSC after it; the other way round nothing may be found
python3 -B - <<'P' || fail "ntsc_check.py: sprite pointers"
import sys; sys.path.insert(0,'scripts'); import ntsc_check as n
def run(model,late):
    L,C,hz=n.MACHINES[model]; raw=b''; io=bytearray(47); io[0x15]=255; io[0x18]=0x14
    for f in range(9):
        w=[(0x2000,f)]; w.insert(late,(0x1000,99)) if f%2 else None
        for i,(pc,a) in enumerate(w): raw+=n.HIST.pack(pc,a,0,0,0xf0,0x20,0x2f,0x35,(f+1)*L*C+i*900,b'\x8d\xff\x07\0')
    w=n.window(raw,bytes(65536),bytes(65536)); w.update(clk=20*L*C,io=bytes(io)); return dict(model=model,lines=L,cpl=C,hz=hz,phase=0,win=[w])
def got(p,q): r=n.Report(run('c64',p),run('ntsc',q),([],[])); n.check_pointers(r); return [k for k in r.items]
sys.exit(got(0,1)!=[('pointer',0x1000)] or got(0,0)!=[] or got(1,1)!=[])
P
# late interrupts, badlines called off, NOPs that are too few, and lines set only for a moment: one of each, then a clean run
python3 -B - <<'P' || fail "ntsc_check.py: late, badline, slide"
import sys; sys.path.insert(0,'scripts'); import ntsc_check as n
def run(model,bad):
    L,C,hz=n.MACHINES[model]; fr=L*C; ev=[(0,0,0,0x2000,b'\x8d\x1a\xd0',0xd01a,1,0xf0),(1,0,1,0x2000,b'\x8d\x11\xd0',0xd011,0x1b,0xf0)]; t=lambda f,l,c: f*fr+l*C+c; W=lambda f,l,c,pc,a,v: ev.append((t(f,l,c),l,c,pc,bytes((0x8d,a&255,a>>8)),a,v,0xf0))
    skip=0
    for f in range(1,200):
        if skip: skip=0; continue
        W(f,100,20,0x2010,0xd012,250); late=bad and f%40==0; W(f,250,30,0x2020,0xd012,100); skip=late                # the frame after a late one is lost
        W(f,150,5,0x2030,0xd011,0x1b|0); W(f,155,(12 if bad and f%5==0 else 56),0x2034,0xd011,0x1c); W(f,156,50,0x2038,0xd011,0x1b)
        W(f,30,5,0x2040,0xd011,0x9b); W(f,34,5,0x2044,0xd011,0x1b)                                                       # bit 7 for four lines: harmless
    ev.sort(); raw=b''.join(n.HIST.pack(0x3000+i,0,0,0,0xf0,0,0x2f,0x35,9+2*i,b'\xea\0\0\0') for i in range(6))+(n.HIST.pack(0x3006,0,0,0,0xf0,0,0x2f,0x35,30,b'\x4c\x06\x30\0') if bad else b'')
    w=n.window(raw,bytes(65536),bytes(65536)); w.update(clk=20000,io=bytes(47)); return dict(model=model,lines=L,cpl=C,hz=hz,phase=0,ev=ev,win=[w],end=200*fr)
def got(bad):
    r=n.Report(run('c64',False),run('ntsc',bad),([],[])); r.fixed=True; r.path=[]; n.check_late(r); n.check_badlines(r); n.check_slide(r); n.check_lines(r,[],None); return {k[0] for k in r.items}
a,b=got(True),got(False)
if a!={'late','badline','slide'} or b: print(a,b); sys.exit(1)
P
# code that ran on NTSC only, and speech that must not be taken for lost music calls
python3 -B - <<'P' || fail "ntsc_check.py: only, speech"
import sys,zlib; sys.path.insert(0,'scripts'); import ntsc_check as n
ram=bytearray(65536); ram[0x2000:0x2009]=b'\xa5\x3c\xf0\x04\xe6\x3d\x90\x01\x60'; w=dict(ram=zlib.compress(bytes(ram)),clk=0)
def only(extra,ntram=None,fixed=False):
    a=bytearray(65536); a[0x2000]=a[0x2002]=a[0x2008]=1; b=bytearray(a)
    for x in extra: b[x]=1
    q=w if ntram is None else dict(ram=zlib.compress(bytes(ntram)),clk=0); r=n.Report(dict(win=[w]),dict(win=[q]),([],[])); r.fixed=fixed; n.check_only(r,a,b); return [k for k in r.items]
patched=bytearray(ram); patched[0x2004:0x2006]=b'\xc6\x3e'
if only([0x2004,0x2006])!=[('only',0x2004)] or only([]) or only([0x5000]) or only([0x2004],patched,True): print('only'); sys.exit(1)
def run(speech):
    ev=[(f*17095,0,0,0x1000,b'\x8d\x04\xd4',0xd404,0,0) for f in range(600)]
    if speech: ev+=[(200*17095+i*130,0,0,0x58,b'\x8d\x18\xd4',0xd418,0,0) for i in range(8000)]
    return dict(ev=sorted(ev))
if n.music_calls(run(True))!=n.music_calls(run(False)): print('speech'); sys.exit(1)
P
# uneven music calls, and a second copy of the loader that stayed PAL (twice: only one is prepared, then both)
python3 -B - <<'P' || fail "ntsc_check.py: flutter, loader"
import sys,zlib; sys.path.insert(0,'scripts'); import ntsc_check as n
def mach(k,times): hz=(985248,1022727)[k]; return dict(ev=[(int(t),0,0,0x1000,b'\x8d\x04\xd4',0xd404,0,0) for t in times],win=[],end=60*hz,hz=hz,lines=(312,263)[k],cpl=(63,65)[k],phase=0)
def flutter(times): r=n.Report(mach(0,[i*19656 for i in range(3000)]),mach(1,times),([],[])); r.path=[]; n.check_flutter(r); return len(r.items)
if flutter([i*17095 for i in range(3500) if i%6])!=1 or flutter([i*20514 for i in range(2900)]) or flutter([i*17095 for i in range(3500)]): print('flutter'); sys.exit(1)
body=bytes(range(1,31)); P=body+b'\x0d\0\xdd'+body; N=body+b'\x1d\xc9\xdc'+body
def run(k,A,B):
    W=[]
    for t,(at,x) in enumerate(((0x200,A),(0x3c00,B))):
        m=bytearray(65536); m[0x200:0x200+63]=A; m[at:at+63]=x; W.append(dict(clk=(t+1)*10**6,ram=zlib.compress(bytes(m)),code={at+30:x[30:33]}))
    d=mach(k,[]); d['win']=W; return d
def loader(A,B): r=n.Report(run(0,P,P),run(1,A,B),([],[])); r.path=[]; n.check_loader(r); return [i['pc'] for i in r.items.values()]
if loader(N,P)!=[0x3c1e] or loader(N,N) or loader(P,P): print('loader',loader(N,P),loader(N,N),loader(P,P)); sys.exit(1)
P
# every frame against PAL: ten steps of a moving bar, five in six frames; one NTSC frame wrong, one torn
T=$(mktemp -d); python3 -B - $T <<'P'
import sys,zipfile,json
def pic(s,s2=None): return b''.join(bytes(1 if (y//4+x+3*(s if y<20 or s2 is None else s2))%16<5 else 0 for x in range(64)) for y in range(40))
def film(f,L):
    with zipfile.ZipFile(f,'w') as z:
        for i,(s,p) in enumerate(L): z.writestr('%05d'%i,p+bytes((0,s))+bytes(254))
        z.writestr('meta',json.dumps(dict(w=64,h=40)))
q=[(i*5//6,pic(i*5//6)) for i in range(24)]; film(sys.argv[1]+'/p',[(s,pic(s)) for s in range(20)]); film(sys.argv[1]+'/ok',q)
q[9]=(q[9][0],bytes(2560)); q[15]=(q[15][0],pic(12,13)); film(sys.argv[1]+'/bad',q)
P
python3 -B scripts/everyframe.py cmp $T/p $T/ok --step 1 --window 2 | grep -q '24 equal (100.0%), 0 different' || fail "everyframe.py: good film"
O=$(python3 -B scripts/everyframe.py cmp $T/p $T/bad --step 1 --window 2); [[ $O = *'22 equal'*'2 different, 1 of them torn'*'frame     9 '* && $O = *'TORN at 20'* ]] || fail "everyframe.py: bad film: $O"
python3 -B scripts/everyframe.py pic $T/p $T/bad $T/a.png 9 15 --step 1 >/dev/null && [[ $(head -c 4 $T/a.png | xxd -p) = 89504e47 ]] || fail "everyframe.py pic"
# spacing of calls
python3 - $T <<'P'
import sys
for f,L in (('skip',[i*17095 for i in range(600) if i%6]),('even',[i*20514 for i in range(500)])): open(sys.argv[1]+'/'+f,'w').write(''.join('.C:1000  EA          NOP            - A:00 X:00 Y:00 SP:ff ..-..IZC %d\n'%t for t in L))
P
O=$(python3 -B scripts/gaps.py 1000 $T/skip $T/even); [[ $O = *'17: 400, 33: 99'*'evenly spaced'*'20: 499 '*'100%'* ]] || fail "gaps.py: $O"; rm -rf $T
# movement: scenes that run at another pace, late interrupts, steps and flashes in pictures
python3 -B - <<'P' || fail "ntsc_check.py pace/late, motion.py"
import sys; sys.path.insert(0,'scripts'); import ntsc_check as n, motion as m
FR=(19656,17095); by=b'\x8d\x11\xd0'
def mach(k,gap,frames,extra=()):
    ev=[(f*FR[k],0,0,0x2000,by,0xd011,0,0) for f in range(100,100+frames,gap)]+list(extra); hz=(985248,1022727)[k]
    return dict(ev=sorted(ev),win=[],end=60*hz,hz=hz,lines=(312,263)[k],cpl=(63,65)[k],phase=0)
def pace(gap,frames):
    r=n.Report(mach(0,1,500),mach(1,gap,frames),{}); r.path=[]; n.context=lambda *a:''; n.check_pace(r); return [i['title'] for i in r.items.values()]
if pace(1,600) or 'every second' not in ''.join(pace(2,600)) or 'longer' not in ''.join(pace(1,1200)): print('pace',pace(1,600),pace(2,600),pace(1,1200)); sys.exit(1)
def late(bad):
    n.compares=lambda R:[(f*17095+(5000 if f in bad else 0),0x3000,by,4,17095*(1.05 if f in bad else .1)) for f in range(200)] if R['lines']==263 else []
    r=n.Report(mach(0,1,500),mach(1,1,500),{}); n.check_late(r); return len(r.items)
if late({50,90,130})!=1 or late(set(range(50,60))): print('late',late({50,90,130}),late(set(range(50,60)))); sys.exit(1)
import random; random.seed(1); w=200; tex=[bytes(random.choice((0,255)) for _ in range(400)) for _ in range(8)]
pic=lambda o,bad=None:(w,8,b''.join(bytes(w) if y==bad else tex[y][o:o+w] for y in range(8)))
if m.steps([pic(o) for o in (20,20,22,23)],0,8)!=[0,-2,-1]: print('steps',m.steps([pic(o) for o in (20,20,22,23)],0,8)); sys.exit(1)
if m.flashes([pic(20),pic(20,3),pic(20),pic(20)])!=[(1,3)] or m.flashes([pic(20),pic(22),pic(24)]): print('flashes'); sys.exit(1)
P
# games: how often the joystick is read, and presses that did nothing
python3 -B - <<'P' || fail "ntsc_check.py: steps, press"
import sys; sys.path.insert(0,'scripts'); import ntsc_check as n
n.context=lambda *a:''
def mach(k,rate,port=0xdc00,press=()):
    hz=(985248,1022727)[k]; W=[]
    for t in range(40):
        code={0x1000+i:b'\xea' for i in range(100)}
        if t>=10: code.update({0x2000+i:b'\xea' for i in range(50)})
        W.append(dict(clk=t*hz+99000,code=code,polls={(port,0x4a00):[int(t*hz+i*hz/rate)+d for i in range(6) for d in (0,40)]},keys=True))   # two reads per look
    return dict(win=W,end=40*hz,hz=hz,lines=(312,263)[k],cpl=(63,65)[k],phase=0,press=list(press))
def steps(p,q,port=0xdc00): r=n.Report(mach(0,p,port),mach(1,q,port),([],[])); n.check_steps(r); return [(i['severity'],i['title']) for i in r.items.values()],len(r.good)
if steps(50.1,59.8)!=([(1,'The game runs 19% too fast')],0) or steps(50.1,49.9)!=([],1) or steps(50.1,59.8,0xdc01)[0][0][0]!=2 or 'slowly' not in steps(50.1,40)[0][0][1]: print(steps(50.1,59.8),steps(50.1,49.9),steps(50.1,40)); sys.exit(1)
r=n.Report(mach(0,50,press=[(9.5,'FIRE',3),(20.5,'F7',4),(30.5,'FIRE1',0)]),mach(1,50),([],[])); n.check_press(r)
if [x.split()[0] for x in r.dead]!=['F7','FIRE1'] or 'nothing read' not in r.dead[1]: print(r.dead); sys.exit(1)
P
# a tune that is 33 cents low on PAL: corrected it must pass, uncorrected it must be found
python3 -B - <<'P' || fail "ntsc_check.py: odd tuning"
import sys,zlib; sys.path.insert(0,'scripts'); import ntsc_check as n
def mach(k,factor):
    m=bytearray(65536); f=[round(factor*440*2**((i-57-.33)/12)*16777216/985248) for i in range(95)]; m[0x1800:0x185f]=bytes(x>>8 for x in f); m[0x185f:0x18be]=bytes(x&255 for x in f)
    w=dict(clk=9*10**6,ram=zlib.compress(bytes(m)),code={0x1000:b'\x8d\x01\xd4'},tab=set(range(0x1830,0x1860)),stores=[(0,0x1000,b'\x8d\x01\xd4',0xd401,f[40]>>8)])
    return dict(win=[w],ev=[],end=6*10**7,hz=(985248,1022727)[k],lines=(312,263)[k],cpl=(63,65)[k],phase=0,model=('c64','ntsc')[k])
def got(x): r=n.Report(mach(0,1),mach(1,x),([],[])); r.fixed=True; r.path=[]; n.check_music(r,None); return [i['title'] for i in r.items.values()]
if got(.96335) or got(1)!=['Music is tuned for PAL']: print(got(.96335),got(1)); sys.exit(1)
P
# the size comparison: a disk against itself, and against one that has lost its lower part
if (( $+commands[ffmpeg] )); then T=$(mktemp -d); python3 -B - $T <<'P'
import sys,zlib,struct
def png(f,cut):
    r=b''.join(b'\0'+bytes(255 if (x-50)**2+(y-50)**2<900 and y<cut else 0 for x in range(100)) for y in range(100)); z=lambda t,d: struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
    open(f,'wb').write(b'\x89PNG\r\n\x1a\n'+z(b'IHDR',struct.pack('>IIBBBBB',100,100,8,0,0,0,0))+z(b'IDAT',zlib.compress(r))+z(b'IEND',b''))
png(sys.argv[1]+'/a.png',99); png(sys.argv[1]+'/b.png',68)
P
  python3 -B scripts/objsize.py $T/a.png -- $T/a.png | grep -q '^same size' && ! python3 -B scripts/objsize.py $T/a.png -- $T/b.png >/dev/null || fail "objsize.py"; rm -rf $T
else echo "note: ffmpeg not found, objsize.py not tested"; fi
# the ready-made routines, with interrupts at random moments
if (( $+commands[acme] )); then python3 -B tests/recipes.py >/dev/null || fail "assets/recipes.asm"; else echo "note: acme not found, recipes.asm not tested"; fi
# a made-up recording: one glitch at frame 40, and a tone of 1000 Hz
T=$(mktemp -d); python3 -B - $T <<'P'
import sys,json,math,struct,wave; T=sys.argv[1]; a=bytes(192*240); b=a[:19200]+b'\x66'*384+a[19584:]
open(T+'/video.raw','wb').write(a*40+b+a*59); json.dump(dict(height=240,fps=59.826,numbers=list(range(100))),open(T+'/meta.json','w'))
o=wave.open(T+'/audio.wav','wb'); o.setnchannels(2); o.setsampwidth(2); o.setframerate(47940)
o.writeframes(b''.join(struct.pack('<hh',*[int(9000*math.sin(2*math.pi*1000*i/47940))]*2) for i in range(48000))); o.close()
P
python3 -B scripts/u64cap.py look $T | grep -q '0.67 s: 2 rows, 100-101' || fail "u64cap.py look"
python3 -B scripts/u64cap.py pitch $T 0.2 990 | grep -Eq '^(999\.[5-9]|1000\.[0-5]) Hz' || fail "u64cap.py pitch"
python3 -B scripts/u64cap.py pic $T 0.6 $T/p.png 6 >/dev/null && [[ $(head -c 24 $T/p.png | tail -c 8 | xxd -p) = 00000600000001e0 ]] || fail "u64cap.py pic"
rm -rf $T
# a release from made-up files: both patchers must give the exact result, and refuse a wrong file
T=$(mktemp -d); python3 -B - $T <<'P'
import sys,random,json; T=sys.argv[1]; R=random.Random(1); a=bytes(R.randrange(256) for _ in range(9000)); b=a[:500]+b'new code'+a[4000:7000]+bytes(300)+a[900:3000]+a[8000:]
open(T+'/a.bin','wb').write(a); open(T+'/b.bin','wb').write(b); json.dump(dict(id='r',title='Test',readme='x',files=[dict(original='a.bin',fixed='b.bin',name='a.bin')]),open(T+'/r.json','w'))
P
python3 -B scripts/make_release.py $T/r.json $T/out >/dev/null && mkdir "$T/in dir" && cp $T/a.bin "$T/in dir/" && sh $T/out/r/patch.sh "$T/in dir/a.bin" >/dev/null && cmp -s $T/b.bin "$T/in dir/b.bin" || fail "make_release.py or patch.sh"
sh $T/out/r/patch.sh $T/r.json >/dev/null && fail "patch.sh accepts a wrong file"
if (( $+commands[node] )); then node - $T <<'P' || fail "patch.html"
const fs=require('fs'),T=process.argv[2],s=fs.readFileSync(T+'/out/r/patch.html','utf8').match(/<script>([^]*)<\/script>/)[1].replace("typeof document!=='undefined'",'false');
const fix=new Function(s+';return fix')(),r=fix(new Uint8Array(fs.readFileSync(T+'/a.bin')));
process.exit(r.data&&Buffer.compare(Buffer.from(r.data),fs.readFileSync(T+'/b.bin'))===0&&fix(new Uint8Array(3)).bad?0:1)
P
else echo "note: node not found, patch.html not tested"; fi
rm -rf $T
(( bad )) || echo "all checks passed"; exit $bad
