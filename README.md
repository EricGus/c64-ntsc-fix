# c64-ntsc-fix

A skill for [Claude Code](https://claude.com/claude-code) that finds and fixes the timing problems that stop PAL (European) Commodore 64 software from working on NTSC (American) machines, and puts its music back at the original pitch and speed.

It holds a workflow, a catalog of bug patterns with fixes, and small tools for measuring C64 code in the VICE emulator. The tools also work by hand, without Claude.

**Status:** in development. It has been used on eight demos and one cartridge game so far; see [references/cases.md](references/cases.md).

## Install

Copy this folder to `~/.claude/skills/c64-ntsc-fix`, start a new Claude Code session, and ask for something like "make this demo run on NTSC: /path/to/demo.d64".

## Needs

- [VICE](https://vice-emu.sourceforge.io/) 3.x (`x64sc`), with its C64 ROMs. Set `VICE=/path/to/x64sc` if it isn't found.
- zsh and Python 3 (no extra packages)
- ffmpeg, only for picture sheets
- [ACME](https://sourceforge.net/projects/acme-crossass/) or another 6502 assembler, for writing patches
- Optional: an Ultimate 64 with its web API on, for tests on real hardware. It can also stream its picture and sound to the tools

Developed on macOS. Other systems haven't been tested.

## Checking your own program

For PAL developers: `scripts/ntsc_check.py` tells you whether a program works on NTSC, and if not, where and why. It needs only Python 3 and VICE, not Claude.

    python3 scripts/ntsc_check.py mydemo.prg --labels mydemo.lbl
    python3 scripts/ntsc_check.py side1.d64 --disk side2.d64@150          # change disks after 150 seconds
    python3 scripts/ntsc_check.py fixed.d64 --pal original.d64            # check a finished fix

It runs the program as a PAL and as an NTSC C64, compares what the code did, and writes a page with the findings, advice and pictures side by side. It doesn't change your program. The exit code is 0 or 1, so a build script can use it.

It's meant for demos and other programs that run by themselves. For something that waits for a key, add `--press SPACE@12`. It judges only what ran, so "no problems found" isn't a promise, and it does give false alarms now and then.

## What's inside

| | |
|---|---|
| `SKILL.md` | The workflow. Start here |
| `references/patterns.md` | Bug patterns: what the code looks like, the fix, the traps |
| `references/delivery.md` | Getting patches into packed or streamed programs |
| `references/cases.md` | What was fixed so far, and what each job taught |
| `scripts/` | Tools. Each one explains itself in its first lines |
| `assets/` | Ready-made 6502 routines for common fixes, and templates for the patchers that go with a release |
| `tests/check.sh` | Checks the tools, and looks for private details before publishing |

## Sources

Mostly our own fixing jobs, tested in VICE and on hardware. The FLI section and some of the cycle tricks come from "NTSC-PAL fixing" by Russell Reed, Robin Harbron and Stephen Judd in the magazine C=Hacking (issues 17, 1998, and 18, 1999), and were checked in VICE. It's still a good introduction to the subject.

Where the cycles go in a line, and what sprites cost, follows Marko Mäkelä (C=Hacking 10, 1995), Pasi Ojala (issues 3, 5, 6 and 7, 1992–1994) and Christian Bauer's description of the VIC-II (1996). Ojala's example programs served as test pieces. The explanation of `$D011` is based on a post by Andreas Boose, reprinted in Commodore CEE 5 (1995). Some hints on timers, sound and finding routines come from Lemon64 forum threads (posts by encore, iAN CooG, Krill, mathop, mrsid) and from Alwyzstnd's NTSC fixing article in Scene World 3 (2002). The notes on the Metal Warrior games are from an interview with Lasse Öörni (Cadaver) in Scene World 5 (2002). The 50 Hz timer method is from the Chipdisk NAC tutorial by the c64scene-ar group, and the short machine detection is a well-known scene routine.

## What it doesn't do

- It doesn't include any demos, games or ROMs.
- It doesn't remove copy protection. It's meant for freely distributed software and your own.
- VICE isn't a real C64. Test on real hardware before you call a fix finished.

## Credits

Made by [EricGus](https://github.com/EricGus) (idea, choice of demos, testing on real hardware) and [Claude](https://github.com/claude), an AI by Anthropic (analysis, code and patches).

## License

MIT, see [LICENSE](LICENSE).
