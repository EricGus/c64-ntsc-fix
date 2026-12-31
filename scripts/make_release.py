#!/usr/bin/env python3
"""make_release.py RELEASE.json OUTDIR : a release folder and zip with checksum-verified patchers.

RELEASE.json (paths relative to it):
  {"id": "short-name", "title": "Name of the program", "readme": "text for the README, Markdown",
   "files": [{"original": "a.d64", "fixed": "a_NTSC.d64", "name": "what the original is called"}],
   "extra": [["WRITE-UP.md", "WRITE-UP.md"]], "include_fixed": true}
Makes OUTDIR/ID/ with patch.html (any system, offline), patch.bat (Windows), patch.sh (macOS, Linux), patches/*.bps,
README.md with the SHA-1 checksums and, with include_fixed, ready-to-run/ with the fixed files. Never includes the
originals. A .bps also works with other BPS patchers. It can hold bits of the original: a repacked file most of all.
"""
import sys,json,os,shutil,zlib,base64,hashlib,zipfile
if len(sys.argv)!=3: sys.exit(__doc__)
sha=lambda b:hashlib.sha1(b).hexdigest()
def num(n):
    o=bytearray()
    while True:
        x=n&127; n>>=7
        if n==0: o.append(128|x); return bytes(o)
        o.append(x); n-=1
def make(s,t,K=6):
    ix={}
    for i in range(len(s)-K+1): ix.setdefault(s[i:i+K],[]).append(i)
    o=bytearray(b'BPS1'+num(len(s))+num(len(t))+num(0)); p=a=b=0; lit=bytearray()
    act=lambda c,l:num((l-1)<<2|c); rel=lambda d:num(abs(d)<<1|(d<0))
    def flush():
        if lit: o.extend(act(1,len(lit))+lit); lit.clear()
    def run(x,y,c,d):
        n=0
        while d+n<len(y) and c+n<len(x) and x[c+n]==y[d+n]: n+=1
        return n
    while p<len(t):
        same=run(s,t,p,p); best=0; at=0
        for c in ix.get(t[p:p+K],[])[:300]:
            n=run(s,t,c,p)
            if n>best: best,at=n,c
        r=0
        if p:
            while p+r<len(t) and t[p+r]==t[p-1]: r+=1
        if same>=4 and same>=best-3 and same>=r: flush(); o+=act(0,same); p+=same
        elif r>=K and r>best: flush(); o+=act(3,r)+rel(p-1-b); b=p-1+r; p+=r
        elif best>=K: flush(); o+=act(2,best)+rel(at-a); a=at+best; p+=best
        else: lit.append(t[p]); p+=1
    flush(); o+=zlib.crc32(s).to_bytes(4,'little')+zlib.crc32(t).to_bytes(4,'little'); return bytes(o+zlib.crc32(o).to_bytes(4,'little'))
here=os.path.dirname(os.path.abspath(__file__)); cfg=json.load(open(sys.argv[1],encoding='utf-8')); base=os.path.dirname(os.path.abspath(sys.argv[1]))
path=lambda p:p if os.path.isabs(p) else os.path.join(base,p); rd=lambda p:open(path(p),'rb').read()
out=os.path.join(sys.argv[2],cfg['id'])
if os.path.exists(out) or os.path.exists(out+'.zip'): sys.exit(out+' (or its zip) exists already: move it away first')
E=[]
for f in cfg['files']:
    s,t=rd(f['original']),rd(f['fixed']); o=os.path.basename(f['fixed']); p=make(s,t)
    E.append(dict(src=sha(s),dst=sha(t),out=o,name=f['name'],patch='patches/'+os.path.splitext(o)[0]+'.bps',bps=p,t=t))
if any(c in x for e in E for x in(e['out'],e['name'],cfg['title'],cfg['id']) for c in '\'"\\$`%<>&!|^\n'): sys.exit('no quotes or special characters in names and titles, please')
os.makedirs(out+'/patches')
TAB={'patch.sh':lambda e:"  ['%(src)s', '%(dst)s', '%(out)s', '%(name)s', '%(patch)s'],\n"%e,
 'patch.bat':lambda e:"@{ src='%(src)s'; dst='%(dst)s'; out='%(out)s'; name='%(name)s'; patch='%(patch)s' }\n"%e,
 'patch.html':lambda e:json.dumps({'src':e['src'],'dst':e['dst'],'out':e['out'],'name':e['name'],'data':base64.b64encode(e['bps']).decode()})+',\n'}
for n,row in TAB.items():
    x=open(os.path.join(here,'..','assets',n),encoding='utf-8').read().replace('@TITLE@',cfg['title']).replace('@INPUTS@',', '.join(e['name'] for e in E)).replace('@TABLE@',''.join(map(row,E)))
    open(f'{out}/{n}','w',encoding='utf-8',newline='\r\n' if n=='patch.bat' else '\n').write(x)
os.chmod(out+'/patch.sh',0o755)
for e in E: open(f"{out}/{e['patch']}",'wb').write(e['bps'])
if cfg.get('include_fixed'):
    os.mkdir(out+'/ready-to-run')
    for e in E: open(f"{out}/ready-to-run/{e['out']}",'wb').write(e['t'])
for a,b in cfg.get('extra',[]): shutil.copyfile(path(a),f'{out}/{b}')
r=f"# {cfg['title']}: unofficial NTSC fix\n\n{cfg['readme'].strip()}\n\n## Get the fixed version\n\n"
if cfg.get('include_fixed'): r+="The finished files are in `ready-to-run/`. Or patch your own copy of the original:\n\n"
r+="""- **Any computer:** open `patch.html` in a browser and drop the original on the page. It works offline.
- **Windows 10 or 11:** drag the original onto `patch.bat`.
- **macOS or Linux:** `sh patch.sh ORIGINAL`

If the original came in a zip, unpack it first. The patcher compares your file's SHA-1 with the one below and stops if it differs. It never changes the original, and it checks the result before saving it. Files in `patches/` also work with other BPS patching tools.

## Checksums (SHA-1)

| File | |
|---|---|
"""+''.join(f"| `{e['src']}` | {e['name']} (original) |\n| `{e['dst']}` | {e['out']} (fixed) |\n" for e in E)
r+="\nThe same program can exist as slightly different disk images, for example after somebody saved to the disk. If yours doesn't match, look for another copy.\n"
open(out+'/README.md','w',encoding='utf-8').write(r)
with zipfile.ZipFile(out+'.zip','w',zipfile.ZIP_DEFLATED) as z:
    for d,_,fs in sorted(os.walk(out)):
        for f in sorted(fs): z.write(os.path.join(d,f),os.path.relpath(os.path.join(d,f),sys.argv[2]))
for e in E: print(f"{e['out']}: patch {len(e['bps'])} bytes")
print(out+'.zip',os.path.getsize(out+'.zip'),'bytes')
