#!/bin/zsh
# vice.sh : run VICE x64sc headlessly at full speed. Used for C64 NTSC-fixing.
#   vice.sh trace MODEL DISK MCYCLES OUT.log POINT...     log every hit of the points
#        POINT is an address ("e1b0"), or quoted "store d011" / "load e787 e7f7"
#   vice.sh shots MODEL DISK PREFIX KCYCLES...            one PNG per time (PREFIX_KCYCLES.png)
#   vice.sh dump  MODEL DISK MCYCLES ADDR OUT.bin         64K of RAM each time ADDR runs (last hit wins)
#   vice.sh snaps MODEL DISK DIR ADDR KCYCLES...          snapshots DIR/KCYCLES.vsf, each taken at the last hit of ADDR
#        before that time (ADDR: something that runs every frame). sheet.py uses them; so does SNAP.
# SNAP=file.vsf vice.sh trace|shots|dump ...  continues from a snapshot instead of booting. Times still count from
# power-on. DISK must be the disk that is in the drive at that moment (disk 2 after a swap), unchanged since the snapshot.
# FULL=1 vice.sh shots ...  shows the full border, about what a real monitor shows. The normal picture is narrower.
# MODEL: c64 (PAL), ntsc (6567R8), newntsc (8562), oldntsc (6567R56A). Times count from power-on,
# in millions (MCYCLES) or thousands (KCYCLES) of CPU cycles. ~1M cycles = 1 second of demo time.
# Set VICE=/path/to/x64sc if it is not found. Every run ends by itself (-limitcycles, timeout).
set -u
X=${VICE:-$(command -v x64sc || print -l /Applications/vice*/bin/x64sc(N) | head -1)}
[[ -x $X ]] || { echo "x64sc not found: set VICE=/path/to/x64sc" >&2; exit 1; }
[[ $# -ge 5 ]] || { sed -n '2,15p' "$0"; exit 1; }
cmd=$1 m=$2 d=${3:A}; shift 3
[[ $cmd != (trace|dump) || $1 = [1-9]* ]] || { echo "MCYCLES must be 1 or more" >&2; exit 1; }
[[ -f $d ]] || { echo "no such disk: $d" >&2; exit 1; }
T=(); (( $+commands[timeout] )) && T=(timeout ${LIMIT:-300}); (( $+commands[gtimeout] && ! $#T )) && T=(gtimeout ${LIMIT:-300})
# work on a copy: a demo may write to its disk
w=$(mktemp -d); trap 'rm -rf "$w"' EXIT; cp "$d" "$w/${d:t}"; d="$w/${d:t}"
S=${SNAP:+${SNAP:A}}; [[ -z $S || -f $S ]] || { echo "no such snapshot: $S" >&2; exit 1; }
if [[ -n $S ]]; then echo "undump \"$S\"" > "$w/mon0"; B=(-8 "$d"); else : > "$w/mon0"; B=(-autostart "$d"); fi
# run MONFILE options... : MONFILE may be /dev/null
run() { local f=$(mktemp "$w/m.XXXXXX"); cat "$w/mon0" "$1" > $f; shift
  local M=(); [[ -s $f ]] && M=(-moncommands $f)
  $T "$X" -default -model $m -warp -drive8truedrive -sounddev dummy -autostartprgmode 1 $M "$@" $B >/dev/null 2>&1; local r=$?
  # -limitcycles ends with 0 or 1; more means it was killed, crashed or timed out, and the results are incomplete
  (( r > 1 )) && echo "WARNING: VICE ended early (status $r): results are incomplete, run it again (LIMIT=seconds allows more time)" >&2; true }
case $cmd in
trace) c=$1; o=${2:A}; shift 2; rm -f "$o"        # VICE appends to an existing log
  for p in "$@"; do [[ $p = *\ * ]] && echo "trace $p" || echo "trace exec $p"; done > "$w/mon"
  run "$w/mon" -limitcycles ${c}000000 -monlog -monlogname "$o"
  echo "$(grep -c '^\.C:' "$o") hits in $o";;
shots) p=$1; shift; n=0; B=(${FULL:+-VICIIborders} ${FULL:+1} $B)
  for c in "$@"; do run /dev/null -limitcycles ${c}000 -exitscreenshot "${p:A}_$c.png" & (( ++n % ${JOBS:-6} )) || wait; done; wait
  ls "$p"_*.png;;
dump) c=$1 a=$2 o=${3:A}; rm -f "$o"
  printf 'bank ram\ntrace exec %s\ncommand 1 "bsave \\"%s\\" 0 0000 ffff"\n' $a "$w/ram" > "$w/mon"
  run "$w/mon" -limitcycles ${c}000000
  [[ -f $w/ram ]] && mv "$w/ram" "$o" && ls -l "$o" || { echo "\$$a never ran by ${c}M cycles"; exit 1; };;
snaps) p=${1:A} a=$2; shift 2; mkdir -p "$p"; n=0
  for c in "$@"; do rm -f "${p:?}/${c:?}.vsf"
    printf 'trace exec %s\ncommand 1 "dump \\"%s\\""\n' $a "$p/$c.vsf" > "$w/s$c"
    run "$w/s$c" -limitcycles ${c}000 & (( ++n % ${JOBS:-6} )) || wait; done; wait
  for c in "$@"; do [[ -f $p/$c.vsf ]] || echo "no snapshot $c: \$$a never ran by then" >&2; done; ls "$p" | wc -l;;
*) echo "unknown command $cmd" >&2; exit 1;;
esac
