#!/usr/bin/env python3
"""objsize.py PAL_PICTURE... -- NTSC_PICTURE... [--min 60] : is an object on black complete? Compares its size on both machines.

For big sprite objects and figures that move or turn on a black screen. Take pictures of many frames (sheet.py or vice.sh),
some seconds of the same scene on each machine; the frames needn't match. Only frames that show the whole object count.
Prints height and number of lit pixels, and per picture: empty lines inside, sudden jumps of the outline, and a flat end,
which is what a missing row of sprites leaves behind. A check for gaps and jumps alone once passed a star without its
bottom two rows. Needs ffmpeg. --min: brightness (0-255) that counts as lit."""
import sys,subprocess
def load(f):
    r=subprocess.run(['ffmpeg','-loglevel','error','-i',f,'-f','rawvideo','-pix_fmt','gray','-'],capture_output=True).stdout
    p=subprocess.run(['ffprobe','-v','error','-show_entries','stream=width,height','-of','csv=p=0',f],capture_output=True,text=True).stdout.split(',')
    w,h=int(p[0]),int(p[1]); return [r[y*w:y*w+w] for y in range(h)]
def measure(files,lim):
    H=[];A=[];flat=[];odd=[]
    for f in files:
        c=[sum(v>=lim for v in r) for r in load(f)]; ys=[y for y,n in enumerate(c) if n]
        if not ys or ys[0]<3 or ys[-1]>len(c)-4: continue
        c=c[ys[0]:ys[-1]+1]; H.append(len(c)); A.append(sum(c)); top=max(c)
        if max(c[0],c[-1])>.25*top: flat.append(f)
        j=[y for y in range(1,len(c)) if abs(c[y]-c[y-1])>.3*top]
        if 0 in c or any(b-a<12 for a,b in zip(j,j[1:])): odd.append(f)
    return H,A,flat,odd
def main(a):
    lim=60
    if '--min' in a: i=a.index('--min'); lim=int(a[i+1]); del a[i:i+2]
    if '--' not in a: sys.exit(__doc__)
    i=a.index('--'); R=[]
    for n,fs in (('PAL',a[:i]),('NTSC',a[i+1:])):
        H,A,flat,odd=measure(fs,lim)
        if not H: sys.exit(n+': no picture shows the whole object')
        print('%-4s %d of %d pictures: height %d-%d, lit pixels %d on average, flat end in %d, gaps or jumps in %d'%(n,len(H),len(fs),min(H),max(H),sum(A)//len(A),len(flat),len(odd))); R.append((max(H),sum(A)/len(A),len(flat)/len(H),flat+odd))
    (h,p,f,_),(k,q,g,o)=R; bad=[]
    if abs(k-h)>.06*h: bad.append('the tallest is %d lines, PAL has %d'%(k,h))
    if abs(q-p)>.05*p: bad.append('%+.0f%% pixels'%(100*q/p-100))
    if g>f+.1: bad.append('flat ends that PAL does not have')
    print('DIFFERENT: '+', '.join(bad) if bad else 'same size'); [print('  look at',x) for x in o[:6]]; return bool(bad)
if __name__=='__main__': sys.exit(main(sys.argv[1:]))
