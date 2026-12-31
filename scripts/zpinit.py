#!/usr/bin/env python3
"""zpinit.py : finds zero page pointers that a scene writes (or jumps) through before it has set them.

  zpinit.py MODEL DISK STEPS [WINDOW]

STEPS is a text file, one scene start per line and in order: ADDR KCYCLES [note]. ADDR is the address that starts
the scene (best: the JSR in the main script, not the routine), KCYCLES about when it runs, in thousands of cycles
(both from a trace log). For each start VICE runs from power-on, and all zero page loads and stores are logged from
there on for WINDOW thousand cycles (default 150, about 9 frames; more makes big logs).

A pointer is reported if its last store was in an earlier step's window, or in none. That is a place to look at,
not yet a fault: a scene may set a pointer after its window has ended, or share one on purpose. To test a finding,
put FF FF FF FF into it at the scene's start and run on. Pointers used only later in a scene aren't seen.
VICE=/path/to/x64sc if it isn't found, JOBS=n for the runs at the same time (default 6)."""
import sys,os,re,glob,shutil,subprocess,tempfile
from concurrent.futures import ThreadPoolExecutor
WRITE={0x91:'STA (zp),Y',0x81:'STA (zp,X)',0x6C:'JMP (zp)'}
def events(path,start):
    """(kind, address, pc, opcode, operand) of every logged access after START ran"""
    on=False; head=None
    for l in open(path,errors='replace'):
        g=re.match(r'#\d+ \(Trace\s+(\w+)\s+(\w+)\)',l)
        if g: head=(g[1],int(g[2],16)); continue
        if head and l.startswith('.C:'):
            kind,adr=head; head=None
            if kind=='exec': on=on or adr==start; continue
            b=l[9:17].split()
            if on: yield kind,adr,l[3:7],int(b[0],16),int(b[1],16) if len(b)>1 and re.fullmatch('[0-9A-Fa-f]{2}',b[1]) else None
def check(steps,logs):
    """[(step number, pc, pointer byte, instruction, (step number, pc) of the last store or None)]"""
    last={}; out=[]; seen=set()
    for k,(s,p) in enumerate(zip(steps,logs)):
        for kind,adr,pc,op,arg in events(p,s[0]):
            if kind=='store': last[adr]=(k,pc)
            elif op in WRITE and (adr==arg or op==0x81):
                for z in ((adr,(adr+1)&255) if op!=0x81 else (adr,)):
                    if last.get(z,(-1,))[0]!=k and (k,pc,z) not in seen: seen.add((k,pc,z)); out.append((k,pc,z,WRITE[op],last.get(z)))
    return out
def main():
    if len(sys.argv)<4: sys.exit(__doc__)
    model,disk,win=sys.argv[1],os.path.abspath(sys.argv[2]),int(sys.argv[4]) if len(sys.argv)>4 else 150
    x=os.environ.get('VICE') or shutil.which('x64sc') or next(iter(glob.glob('/Applications/vice*/bin/x64sc')),None)
    if not x: sys.exit('x64sc not found: set VICE=/path/to/x64sc')
    if not os.path.isfile(disk): sys.exit('no such disk: '+disk)
    steps=[(int(a[0],16),int(a[1]),' '.join(a[2:])) for a in (l.split() for l in open(sys.argv[3])) if a]
    with tempfile.TemporaryDirectory() as w:
        def one(k):
            d='%s/%d'%(w,k); os.mkdir(d); c=shutil.copy(disk,d)
            open(d+'/mon','w').write('trace exec %04x\ntrace load 0002 00ff\ntrace store 0002 00ff\ndisable 2\ndisable 3\ncommand 1 "enable 2 ; enable 3"\n'%steps[k][0])
            try: r=subprocess.run([x,'-default','-model',model,'-warp','-drive8truedrive','-sounddev','dummy','-autostartprgmode','1','-moncommands',d+'/mon',
                '-limitcycles',str((steps[k][1]+win)*1000),'-monlog','-monlogname',d+'/log','-autostart',c],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=300).returncode
            except subprocess.TimeoutExpired: r=9
            return d+'/log' if r<2 and os.path.exists(d+'/log') else None
        with ThreadPoolExecutor(int(os.environ.get('JOBS',6))) as e: logs=list(e.map(one,range(len(steps))))
        for k,p in enumerate(logs):
            if p is None or next(events(p,steps[k][0]),None) is None:
                print('step %d ($%04X at %d): NOT CHECKED, it did not run in time or VICE ended early. Correct the time.'%(k+1,steps[k][0],steps[k][1])); logs[k]=os.devnull
        R=check(steps,logs)
    G={}
    for k,pc,z,ins,l in R: G.setdefault((k,z,ins,l),[]).append(pc.upper())
    for (k,z,ins,l),pcs in G.items():
        print('step %d ($%04X %s): %s with $%02X at $%s, last set %s'%(k+1,steps[k][0],steps[k][2],ins,z,' $'.join(pcs),'in step %d at $%s'%(l[0]+1,l[1].upper()) if l else 'before the first step, or never'))
    print('%d of %d steps checked, %d findings'%(sum(p!=os.devnull for p in logs),len(steps),len(G)))
if __name__=='__main__': main()
