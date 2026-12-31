#!/bin/zsh
# u64.sh : test on a real Ultimate 64 (or Ultimate II+) through its web API. ONLY with the user's OK (see SKILL.md).
#   export U64=ADDRESS            host name or IP the user gave. Never write it into a file you deliver.
#   u64.sh info                   is it there? model and firmware (harmless)
#   u64.sh screen                 text screen at $0400 (harmless)
#   u64.sh read ADDR LEN          RAM as hex, ADDR in hex, LEN decimal (harmless; also while a program hangs)
#   u64.sh start IMAGE.d64        REBOOTS, mounts a temporary copy in drive 8, LOAD"*",8,1 and RUN. With a Retro Replay it may stop in the
#                                 freezer menu (seen 3 times, cause unknown): it says STOP, then try again
#   u64.sh run FILE.prg           RESETS and runs the file (skips a cartridge's menu)
#   u64.sh swap IMAGE.d64         takes the disk out, waits 4 s, puts this one in (a temporary copy)
#   u64.sh write ADDR HEX         writes RAM
# Images are uploaded with mode=unlinked: the user's card and saved settings stay as they are.
set -u; : ${U64:?set U64 to the address of the machine}; V=http://$U64/v1
rd(){ curl -s -m 6 "$V/machine:readmem?address=$1&length=$2" }
put(){ curl -s -m 15 -X PUT "$V/$1" | tr -d '\n '; echo }
wm(){ put "machine:writemem?address=$1&data=$2" >/dev/null }
scr(){ rd 0400 1000 | python3 -c "
import sys
b=sys.stdin.buffer.read()
f=lambda c:chr((c&127)+64) if 1<=(c&127)<=26 else chr(c&127) if 32<=(c&127)<64 else '.' if c&127 else '@'
for r in range(25):
    s=''.join(f(c) for c in b[r*40:r*40+40]).rstrip()
    if s: print(s)" }
keys(){ wm 0277 $1; wm 00C6 $(printf %02X $(( ${#1}/2 ))) }      # at most 10 keys, PETSCII in hex
mount(){ curl -s -m 20 -X POST -H 'Content-Type: application/octet-stream' --data-binary @"$1" "$V/drives/a:mount?type=${1:e:l}&mode=unlinked" | tr -d '\n '; echo }
wait_for(){ for i in $(seq $2); do sleep 1; scr 2>/dev/null | grep -q "$1" && return 0; done; return 1 }
basic(){ put machine:reboot; sleep 3                                # machine:reset left it hanging twice
  wait_for 'BASIC BYTES FREE\|F3 - NORMAL RESET' 30 || { echo "STOP: no start screen"; scr; exit 1 }
  scr | grep -q 'F3 - NORMAL RESET' && { sleep 2; keys 86; wait_for 'BASIC BYTES FREE' 10 || { echo "STOP: no BASIC"; exit 1 } }; sleep 1 }   # a cartridge menu
first(){ python3 - "$1" <<'P'
import sys                      # size and end address of the first file; 0 0 if it isn't a plain one
d=open(sys.argv[1],'rb').read()
sec=lambda t,s: d[(sum(21 if x<18 else 19 if x<25 else 18 if x<31 else 17 for x in range(1,t))+s)*256:][:256]
try:
    e=next(e for e in (sec(18,1)[i:i+32] for i in range(0,256,32)) if e[2]&7==2); t,s=e[3],e[4]; b=b''; n=0
    while t and n<700: x=sec(t,s); b+=x[2:] if x[0] else x[2:x[1]+1]; t,s=x[0],x[1]; n+=1
    print(len(b),b[0]+256*b[1]+len(b)-2)
except Exception: print(0,0)
P
}
file(){ [[ -f $1 ]] || { echo "no such file: $1"; exit 1 } }
case ${1:-} in
info) curl -s -m 5 $V/info;; screen) scr;; read) rd $2 $3 | xxd -p;; write) wm $2 $3;;
start) file "$2"; case ${2:e:l} in d64) n=($(first "$2"));; *) n=(0 0);; esac; basic; mount "$2"; keys 4CCF222A222C382C310D           # lO"*",8,1
  # Every read stops the C64 for a moment. During a KERNAL load it may then take a byte for the last one (seen: 298 of 9266 bytes). So wait first
  (( n[1] )) && sleep $(( n[1]/370 + 6 ))
  for i in $(seq 15); do scr | grep -A3 LOADING | grep -q READY && break; sleep 5; done
  scr | grep -A3 LOADING | grep -q READY || { echo "STOP: not loaded (or it starts by itself)"; scr; exit 1 }
  e=$(rd 00AE 2 | python3 -c "import sys; b=sys.stdin.buffer.read(); print(b[0]+256*b[1])")
  (( n[1] && e != n[2] )) && { echo "STOP: loaded up to $e, but the file ends at ${n[2]}. Try again"; exit 1 }
  sleep 1; keys 52554E0D; echo "running since $(date +%T)";;
run) file "$2"; curl -s -m 20 -X POST -H 'Content-Type: application/octet-stream' --data-binary @"$2" "$V/runners:run_prg"; echo;;
swap) file "$2"; put drives/a:remove; sleep 4; mount "$2"; echo "swapped at $(date +%T)";;
*) sed -n '2,13p' "$0"; exit 1;;
esac
