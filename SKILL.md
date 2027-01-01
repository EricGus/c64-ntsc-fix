---
name: c64-ntsc-fix
description: Find and patch the timing problems that stop PAL Commodore 64 software (demos, trackmos, games, intros, music disks) from working on NTSC machines, using VICE without a window. Use it whenever someone mentions NTSC fixing, a C64 .d64/.prg/.crt that hangs, crashes, flickers, shows a black screen, misses effects, or has music that plays too fast, sharp or off key on NTSC, "works in PAL but not NTSC", raster IRQ/side border/stable raster problems between 63- and 65-cycle lines, or wants to know whether a C64 program would run on an American C64, even if they never say "NTSC fix". Also useful for the reverse (PAL fixing) and for tracing or measuring C64 raster code in VICE.
---

# NTSC-fixing C64 software

Distilled from eight finished fixes, from one-screen demos to a three-disk trackmo with 26 scenes, and from a cartridge game at the release-candidate stage. Most fixes were 1–5 bytes; in the last one, about a dozen effects had to be reorganized (`references/patterns.md`, 45). The time went into finding them, proving them, and getting them into memory at the right moment, so this skill is mostly about those three.

## Numbers

| | PAL 6569 | NTSC 6567R8 / 8562 | Old NTSC 6567R56A |
|---|---|---|---|
| Lines × cycles | 312 × 63 | 263 × 65 | 262 × 64 |
| Cycles per frame | 19656 | 17095 | 16768 |
| Last line, `$D012` low byte | `$37` | `$06` | `$05` |
| Line timer latch | `$3E` | `$40` | `$3F` |
| Frame timer latch | `$4CC7` | `$42C6` | `$417F` |
| Sprite X range | 0–`$1F7` | 0–`$1FF` | 0–`$1FF` |
| VICE model name | `c64` / `c64c` | `ntsc` / `newntsc` | `oldntsc` |

263 is odd and not a multiple of 8. The side-border write to `$D016` belongs on cycle 56 (as VICE logs it) on both PAL and 65-cycle NTSC.

## Scope

- Agree on the target with the user: usually VICE `ntsc` + `newntsc`. Ask whether PAL must keep working: people can always run the original there, and dropping it makes many fixes simpler, the music above all. The 64-cycle chip is a separate job.
- Fix timing in software that's freely distributed or the user's own. Don't remove copy protection.
- Assume the music needs work too: on NTSC it plays 20% fast *and* 65 cents sharp, so it sounds off key, not just quick. Correcting it is part of the job by default (step 5), unless the user wants it left alone.
- Ask early, along with the target: "Do you have an Ultimate 64 (or a C64 with an Ultimate II+) on your network that I may use for testing?" See "Testing on an Ultimate 64" below. If there is none, or the user would rather not, go on with VICE alone.
- Never modify the original image. Record its checksum, work on copies, and never `validate` a disk whose directory doesn't list all its data: it frees the hidden blocks.

## Workflow

### 1. Build the PAL reference first

Run the original on PAL and take screenshots every few million cycles through the whole thing. List every scene with its time. Without this list a scene that silently shows nothing goes unnoticed; that happened, and the user had to point it out.

```bash
scripts/vice.sh shots c64 DEMO.d64 pal 20000 25000 30000 ...   # thousands of cycles
```

Then let the checker take a first look. It takes a minute or two and often names the first few faults with their addresses:

```bash
python3 scripts/ntsc_check.py DEMO.d64 --seconds 300 --out report.html     # --press SPACE@12,FIRE@20 if it waits for somebody
```

It stops being useful where the NTSC run stops: what comes after that is judged from the PAL run alone, so run it again after each hang you fix. It judges only code that ran, and can't see whether a picture is right. Run it on the finished version too: on a demo we had called finished, it found a scene with closed side borders that everyone had missed.

Games show nothing until somebody plays. Use `--press` with a list of keys and joystick moves, and check in the report's pictures that the game was really reached: a title screen alone gives a clean report. The checker names presses that changed little or nothing.

The checker doesn't change disks. If the last picture in its report asks for another disk, the rest wasn't checked (`references/patterns.md`, 28).

**If the user is a developer who only wants to know what to change,** run the checker with their label file (`--labels`), go through the findings with them, and explain the fixes from `references/patterns.md`. Don't patch anything unless they ask.

### 2. Find out how code reaches memory

Is the source available? Then a build switch beats patching (`references/patterns.md`, 57). Otherwise: is it one file, or a loader streaming parts? Is it packed? Does it generate or copy code at run time? This decides how patches are delivered, so read `references/delivery.md` before writing the first patch for anything that loads while it runs, or for a cartridge. Check early whether the loader itself handles NTSC; many do.

### 3. Go through the program in order

For each scene that's wrong on NTSC:

1. **Get its real code.** Dump RAM at an address that runs once the part is loaded and unpacked: `scripts/vice.sh dump ntsc DEMO.d64 MCYCLES ADDR part.bin`.
2. **Scan it:** `scripts/scan_pal.py part.bin LO HI`. It knows the common patterns; `!!` lines are the ones to check first. On the project this came from, it flagged 45 of 81 patch places. It can't see cycle-counted delays, runtime-computed lines or overruns.
3. **Find the first difference from PAL.** Trace the same addresses on both (IRQ handlers, `store d012`, `store d011`) and compare with `scripts/frames.py`. Comparing beats reading code when it isn't clear what's intended.
   To find out which of several routines draws a scene, give each its own background color in a test copy (change the value it stores in `$D021`) and look at the screen.
4. **Fix in this order:** hangs, then line timing, then frame overruns, then cosmetics. For overruns read `references/patterns.md`, 45, before writing code: it lists the ways from invisible to visible. Timing can't be judged in a scene that isn't reached.
5. **Prove it** (see below), then go on to the next scene.

Match the symptom with the likely cause:

| Symptom | Look for |
|---|---|
| Freezes, CPU looping in a 3–5 byte loop | A wait for line ≥263, or a `BIT $D011/BPL` wait whose 7 lines are hidden by an IRQ |
| Freezes with music still playing | One link of the IRQ chain set to a line ≥263 |
| Crash or noise after some frames | Frame overrun with nested IRQs (watch SP fall), or a jitter offset past the slide |
| Effect starts far too low, or "won't synchronize" whatever the delay | Work after the effect overruns the frame, so its interrupt starts late: trace the handler's start and end first (patterns.md, 8) |
| Character garbage and a lockup when a scene starts, on real hardware only or only from another start disk | A pointer used before it's set, holding leftovers: it can hit `$FFFE/$FFFF` (patterns.md, 8; `zpinit.py`) |
| Whole picture flickers or a split wanders | Frame timer still `$4CC7`; or the chain runs every other frame because its last line is ≥263 |
| Effect rolls slowly, then breaks | Timer of 8 lines (`$01F7`) or another period that divides 312 but not 263 |
| Blank screen, code running | Side/vertical border closed, sprites off screen, display bit never set |
| Side border closed or ragged | `$D016` write not on cycle 56 on every line, including badlines |
| Extra sprite or bar at the bottom | Sprite Y 0–6 matching again at line 256–262 |
| Full-screen sprite effect black although its code runs steadily | The border closed in the scene's first frame and the display bit is off (patterns 27) |
| Sprite sliver at the edge | X parked at `$1F8`–`$1FF`, or "minus 8" for negative X |
| Strip of the old color at the top or bottom for one frame | Color change outside NTSC's hidden lines (about 13–40): IRQ moved to 256–262, or the music before it took too long |
| Rows jump for one frame | Tables updated while the beam reads them |
| Jerky, or slower than the music, but no crash | IRQ on line 0/1 missed after late work, or a wait that costs a frame: run `gaps.py` |
| Effect or mask missing for single frames | "Off" write from the last frame landing in the new one |
| Part of an object missing, same in every frame | A register the part never sets (`$D010`, `$D01D`, `$D017`): it inherits the last value of the part before, which differs on NTSC |
| Old picture parts or garbage while streaming from disk | The show runs 20% faster than the loader: a load is late, or its request got lost |
| Picture jumps sideways by 8 pixels, or background and sprites are apart by whole columns | VSP/DMA delay scroll: the mid-line `$D011` write is off by cycles (patterns.md, 15) |
| Disk swap or load hangs on real hardware or a U64, but never in VICE | Drive code that depends on the disk's rotational position (patterns.md, 17) |
| Scroller jumps back and forth by about 8 pixels | Fine and coarse scroll changing in different frames (patterns.md, 18) |
| Music fast and off key, speech or drums too high | SID clock and 60 calls a second: expected in all PAL software, see step 5 |
| FLI picture: one row repeated down the screen, or nothing | 23-cycle loop writing `$D011` and `$D018` (patterns.md, 20) |
| A fade, wipe or closing screen flickers, stalls or changes colors in the wrong order | Scene changes: a wait for line ≥256 used as "next frame", or a one-time IRQ at a line ≥263 (patterns.md, 22) |
| A wrong note at a scene change, then rough music though the player is corrected | Music interrupted by the display and called again before it has finished (patterns.md, 36; `scripts/sidcmp.py`) |
| One broken frame every 96 frames or so | Color RAM and buffers changing in different frames when a pause falls between (patterns.md, 37) |
| Crash or hang in some runs only, or only with another drive | Double interrupt whose `NOP`s are too few, or a tune started by music position before it is loaded: test at several drive speeds (patterns.md, 32) |
| Letters or other memory in part of the picture after code was moved | A table's address hidden in an immediate (patterns.md, 34) |
| Music in tune and at the right speed, but warbly, "as if through a fan" | Every sixth call left out: uneven spacing (patterns.md, 51) |
| Sprites or parts of an object vanish or jump about ten times a second | The frame that stands still doesn't restore what the picture needs (patterns.md, 52) |
| Effects hectic, or a scroller that slowly falls behind | Steps that PAL leaves out are made up, or a counter that loses remainders (patterns.md, 54) |
| First scenes load, a later one hangs or brings garbage | A copy of the loader that wasn't prepared for NTSC (patterns.md, 55) |
| Speech or samples buzz, though the words are clear | Uneven sample spacing: a player that counts lines, with badlines in the wrong half (patterns.md, 23) |
| Music stumbles now and then, though every call is right | The next interrupt is set after a long music call and its line has begun: one frame lost (patterns.md, 44) |
| Rows of the picture torn in some frames, registers all right | A second `$D011` write comes just before the badline's fetch (patterns.md, 29) |
| Runs fine, but slides or scrolls look jerky or slow | A guard that skips every second frame, or scaled speeds (patterns.md, 50) |
| Single garbled pictures, often while speech or samples play | The main program is too slow, and its position changes while it draws (patterns.md, 47) |
| Speech rough, cut short or partly repeated | Sample timer of two PAL lines, and a PAL frame's worth of samples (patterns.md, 48) |
| Object looks cut off or too small, in every frame | A row of sprites left out: `scripts/objsize.py` (patterns.md, 43) |
| Works on every second frame | Table indexed by raster line, relying on even or odd lines |
| Game plays 20% too fast, gravity and enemies included | One step per frame, 60 instead of 50 (patterns.md, 58) |
| Torn or shaking strip low in the picture after the game was slowed to 50 steps | The step starts as soon as the frame counter moves, before the picture is finished (patterns.md, 58) |
| A stray sprite on the next screen, only now and then | Sprites switched off while the old screen's interrupt could still run (patterns.md, 59) |

`references/patterns.md` has the code shape, the fix and the traps for each, plus same-size replacements that waste an exact number of cycles. Read it when starting on fixes.

### 4. Prove each fix

- **Bytes in place?** Dump RAM and compare with every patch before debugging its effect. Patches that silently weren't applied cost hours.
- **Timing steady?** The key write should have one line and cycle per event, over hundreds of frames, and match PAL's cycle.
- **Visible?** Look at screenshots, 6 or more in a row about 17 (NTSC) thousand cycles apart, and compare with the PAL scene. "The code runs" or "it reaches the next part" isn't evidence that anything is on screen. Single screenshots can't show flicker. Repeat one look at every scene with `FULL=1`: real monitors show more of the side borders than VICE's normal window, and unfinished columns there are visible. A flaw in one frame out of seven gets through a six-frame check, so take 24–48 frames of anything with sprites or splits (`sheet.py ... 1 48`). When a frame looks odd, find the same moment on PAL with `timemap.py` before deciding whether it's a fault.
- **Color changes hidden?** `scripts/colors.py` lists the lines where border and background really change, and marks the visible ones. Compare with PAL: a split that the original has too isn't your bug.
- **As smooth as PAL?** `motion.py` on both machines for each scene that slides or scrolls: same pixels per second, no 0 2 0 2, no lines that flash (patterns.md, 50).
- **Same step, same picture?** If music and movement keep PAL's pace, compare step N on both machines by script, in every step of critical stretches: pixels should be identical (patterns.md, 47).
- **Every frame equal to PAL?** `scripts/everyframe.py` takes every displayed frame of a scene on both machines and lists the NTSC frames that equal no PAL frame, torn ones marked. Use it for every scene whose picture is calculated, before the user sees it: timing measurements and single pictures once passed a scene that was wrong in 95% of its frames (patterns.md, 56). In a game that means every screen, not only the levels: title, map, level card, game over. `--press` gets there.
- **Whole scene, every frame.** Judge differences by where they are, not by how many, and count faults instead of listing typical values: the target is 0. "At most 155 wrong pixels of 48,000" was one visibly broken row, and "mostly on cycle 52" was a torn edge.
- **Shapes complete?** Put the same moment of every scene from NTSC and PAL next to each other (pick it by load number plus music calls) and compare each object's outline. A TIE fighter without a quarter of its body passed all flicker checks, because it was missing in every frame; the user found it on real hardware.
- **Slow loading survived?** If parts load while something is on screen, measure request-to-done against the next deadline on both machines. Then build a test version that starts each load 1–4 million cycles late and look at the picture. Real and FPGA drives can be slower than VICE's.
- **Samples even?** For every speech or drum player, count the cycle distances between the output writes on both machines. PAL's pattern is the target.
- **Music evenly spaced?** The second line of `gaps.py`. One call in six left out gives 17 and 33 ms instead of 20, and can sound warbly (patterns.md, 51).
- **No frames lost?** Log the music call through the whole program on both machines and run `gaps.py`. NTSC should have gaps only where PAL has them. This also shows hangs, and it finds flaws that screenshots don't.
- **Independent of leftovers?** After reordering a scene's work, run it with the worst values the scene before could leave (`FF` in its pointers and counters, by a monitor command at the scene's start). `scripts/zpinit.py` lists pointers used before they are set. One such fault passed every VICE run and crashed on a real C64.
- **Every moment of pressing?** Where a press leaves a screen, try it at 20 or more different moments within a frame; some faults need an unlucky one (patterns.md, 59).
- **Every way of starting?** From each disk that can boot, not only the one you work on (patterns.md, 28).
- **Nothing else broken?** Run from the start through all the earlier scenes. A patch or helper can occupy memory another scene uses.

#### Before a test disk goes to the user

Every item is a fault that once got out. It takes a few minutes, run side by side.

1. `ntsc_check.py FIXED --pal ORIGINAL`, over the whole length. It finds late interrupts, called-off badlines, drifting loops and lost music calls.
2. All frames of the new scene, its first second and its change to the next one, with the full border (`FULL=1`).
3. Every object's size against PAL (`objsize.py`), at the extremes of its path.
4. Drive at 297, 300 and 303 rpm on `ntsc`, and once on `newntsc`. The next scene must *start*.
5. From every disk that can start it, together with the exact other disks the user has.
6. Pointers set before use (`zpinit.py`) if the order of work changed.
7. Say plainly what was only tested in VICE, and what to look at on the real screen.

#### Scene changes get their own pass

Check every change between scenes separately, after the scenes themselves work: fades, wipes, screens that open or close, title to game, level to level, game over. They are easy to miss, because they last a second and the scenes on both sides look fine. One demo was called finished three times, and had run on real hardware, with four broken changes in it; the user saw two of them.

1. **List them.** Every load, every jump to a new part, every place where the music call pauses on PAL. In a game, play or script your way to each kind of change (`--press` in the checker), including the rare ones: high score, continue, ending.
2. **Look at every single frame** from about a second before to a second after, on NTSC and PAL: `sheet.py ... 1 60`, with `timemap.py` to find the moment on the other machine. Every fourth frame isn't enough: flashes last one frame. Look for a frame that belongs to neither scene, colors changing in another order, steps that stand still or repeat, and a border or top strip in the wrong color.
3. **Compare the music gaps with the PAL original,** not with your previous version. A gap that was there last time too is still a fault if PAL doesn't have it. A one-second stop of the music was once waved through that way.
4. **Read the code of the change** for the usual causes: `references/patterns.md`, section 22.
5. Repeat for all of them after the last patch, on both 65-cycle models.

### 5. Correct the music

A fix isn't finished without this step. Three demos were first delivered with fast, sharp music and had to be redone; the user heard a clear improvement in all three on a real NTSC machine.

Do this once every scene runs, and keep the disk from before as its own version, so there's always a known-good one to go back to.

1. **Find every tune and sample.** Parts of a demo often bring their own tune, and even different players. `scripts/tune.py find part.bin` shows each note table, whether it's tuned for the PAL clock, who writes to the SID, and sample timers left at PAL values.
2. **Correct the pitch in all of them.** Scenes can't depend on it, so there's no reason to skip one.
3. **Correct the speed where the scene allows it,** from a timer if there is room, so the calls are evenly spaced (patterns.md, 51). Check whether a tune has an ending or a beat that belongs to a moment on screen, and whether any scene reads the player's state or a frame counter. Leave short timed pieces alone.
4. **Compare with the original player:** `scripts/tune.py compare`. Then look at every scene again, up to its end and through the credits: shorter music calls shift the timing, and in one demo that broke a scene that had worked. Trace the SID over a full run, because a tune that's missing from the list only shows up there. That checks the player alone. Then run `scripts/sidcmp.py` on traces of the whole program: every call must leave the same registers as on PAL, in every scene.
5. **Let the user listen.** Numbers can't judge this. With several tunes, first make test versions of one (as it was, pitch only, pitch and speed) and ask which sounds right. On a real NTSC machine a user picked pitch and speed.

How to do each step, and the traps: `references/patterns.md`, section 19. Tell the user what remains: scenes still run at 60 Hz, so tunes are faded or cut a little earlier in the song than on PAL.

Before delivery: a full run on `ntsc` and `newntsc` with `gaps.py`, `ntsc_check.py FIXED --pal ORIGINAL` over the whole length, with `--disk` for the other sides (it finds overwritten interrupt vectors, line loops that are off by one cycle, and music calls lost in a short burst), repeated after the very last patch, a `sheet.py` overview of the whole program at times not looked at before, a full PAL run compared with the original (loads in the same order, including any restart), a clean rebuild giving the same file, and the original's checksum. Tell the user what wasn't tested, normally real hardware and sound by ear.

### 6. Package it with a patcher

Once the user accepts the fix, make a release with `scripts/make_release.py` (its first lines describe the small JSON file it needs). It gives patchers for the browser, Windows, and macOS/Linux that work only on the exact original (SHA-1), never overwrite anything, and check their result. The README lists both checksums.

- `include_fixed` adds the finished disks. Ask the user: some prefer patch-only releases, so that nobody else's program is handed out.
- A patch isn't automatically free of the original's data. Files that had to be repacked end up in it in a new form; the tool prints the patch size, and a large one for a small fix is the sign. Say so if the user wants patch-only.
- Keep the original's exact source and checksum in the README text. Write there what was tested and what wasn't, that the fix is unofficial, and who made the original.
- Test the finished zip: right file, wrong file, already fixed file. `patch.bat` needs a try on a real Windows PC.

### 7. Keep what was learned

When the fix is accepted, offer to update this skill: a general lesson into `patterns.md` or `delivery.md`, a short entry into `cases.md`, a tool that was needed twice into `scripts/`. Then run `tests/check.sh`. The skill is meant to be shared, so no names, addresses, local paths or C64 files.

## Working with VICE

`scripts/vice.sh` handles the usual cases: it works on a copy of the disk, ends by itself and leaves no processes behind. Why it's built this way:

- `dump` writes 64K at every hit until MCYCLES and keeps the last one: choose an address that runs once per frame or less, since in a tight loop it takes forever. For the state at a program's start, use the start address.
- `trace` points write to a log without stopping. `break` in a `-moncommands` file halts the machine for good, conditions there were ignored, and talking to the remote monitor under warp is slow and loses sync.
- VICE appends to an existing log, so stale hits mix in. The script deletes it first.
- `-exitscreenshot` can stop in the middle of a frame. If something looks torn, check the frames on either side before believing it. For comparing consecutive frames use `snaps` and `sheet.py`, which stop at the same spot in every frame.
- Two runs can differ by some frames, so the same cycle count isn't exactly the same moment.
- Tracing CPU reads doesn't show VIC reads. Screen, bitmap, character and sprite data are "used" even if no code touches them.
- Runs are independent: do several times or models in parallel (6–8 at once on a 10-core machine). A 370-million-cycle run took about 40 s.
- Avoid rapid series of runs that last only a few seconds, above all from snapshots: VICE itself crashed that way and put crash dialogs on the user's screen. Longer runs from the start, with tracing that begins at a rarely executed address, give the same data.
- For long programs take snapshots every 10 million cycles once (`vice.sh snaps`); `sheet.py` and `SNAP=` then start near the spot. Take them again after every change to the disk.
- Programs that wait for a key read from `$DC01`: the KERNAL's keyboard buffer doesn't help. `--press` in `ntsc_check.py` and `everyframe.py` changes what the program reads from the port, keys and joystick alike. VICE's own way to set a joystick from the monitor did nothing with the default settings. Otherwise build a test version with the read replaced (`JSR getkey` → `LDA #code / NOP`), and run the final file once with the key forced in the monitor (`trace exec ADDR`, `command 1 "r a=04"`).
- Two disks: also test a live swap in one uninterrupted run. In a `-moncommands` file, `command N "detach 8"` and later `command M "attach \"/full/path\" 8"` on music-call traces with `ignore` do it. Check too whether disk 2 has its own start file.
- Two disks, for quick work: take a snapshot at the "flip disk" screen, then continue from it with `SNAP=... vice.sh ... DISK2`. Restoring a snapshot with the wrong disk gives black pictures, not an error.
- `WARNING: VICE ended early` means a run was killed or timed out. Repeat it; a cut-off log looks like a hang.
- Limit trace points: a store point on a busy register gives huge logs.

If you do start VICE some other way, stop those processes by their PID afterwards. Leftover instances in warp mode use a whole core each, and users notice.

## When the user reports a fault VICE doesn't show

- Ask for a short video, not only photos: it shows what the last good moment was. Tile it into a contact sheet with ffmpeg.
- Find out which version was running. The picture often tells: compare a detail that changed between versions, such as a height. Then test exactly that combination of disks.
- Run your older versions too. One that fails the same way in VICE gives a trace of the fault, and the first differing write between a failing and a working run leads to the cause.
- Force the suspected bad state into the current version. If that gives the user's picture, and the fixed version survives it, the cause is proven without the hardware.

## Testing on an Ultimate 64

VICE misses things a real machine shows: disk swaps and drive timing, how it looks on a CRT, how the music sounds. In one project a disk swap that always worked in VICE hung every time on the user's U64. If the user has one and agrees to its use:

- They turn on the web API (network services in the U64's menu) and give you its address. Check it with `scripts/u64.sh info`.
- Set it to NTSC, or ask which mode it is in: a PAL-mode test proves nothing.
- `scripts/u64.sh` starts disks and PRGs, swaps disks and reads RAM, also while a program hangs, which shows where it is stuck.
- It is their machine, and they may be using it. A yes for one test isn't a yes for the next program: ask before each new thing you start, since that reboots it. Reading RAM and the screen of a test you started is fine.
- Leave no traces: images go in as temporary copies, never touch the card or saved settings.
- Get as far as you can in VICE first; use the U64 to confirm, or for what VICE can't reproduce. For music, offer the same scene as two short test disks, A and B.
- `scripts/u64cap.py` records the machine's own picture and sound over the network, without disturbing the program. `look` lists one-frame glitches and lost frames with their times, `pic` shows consecutive frames, `pitch` measures a note. Use it to check flicker, splits, scrollers and tuning before asking the user, and to capture what they describe. For a glitch it lists, look at the frames around it, and at the PAL original, before calling it a bug.
- `u64.sh read` stops the CPU for a moment and can cause a glitch of its own. Don't read RAM while recording.
- The recording is digital. How it looks on a CRT, and whether the music sounds right, is still the user's call: tell them what to watch and listen for, and when.
- Keep the address out of anything you deliver or publish, scripts and write-ups included.

## Bundled files

- `scripts/vice.sh` — trace, screenshots, RAM dumps, snapshots. Needs x64sc and zsh; set `VICE=` if it isn't found.
- `scripts/ntsc_check.py` — runs a program as PAL and as NTSC, compares, and writes a report on what breaks, where and why. Works without Claude. `--disk side2.d64@100` changes disks on the way; `--pal ORIGINAL` checks a finished fix against the untouched original. A second run lists code that ran only on NTSC, often the "too late" branch (`--quick` skips it). Also reports games that take their steps too fast.
- `scripts/everyframe.py` — takes every displayed frame of a scene on PAL and NTSC and finds the NTSC frames that equal none of PAL's, or are torn; makes side-by-side pictures. `--press` plays up to the scene. It warns if the pictures were taken in mid-picture.
- `scripts/scan_pal.py` — finds likely PAL-only code in a RAM dump or `.prg`.
- `scripts/gaps.py` — lost frames and the spacing of calls, from a log of the music call. Compare with PAL.
- `scripts/sheet.py` — whole-frame pictures tiled into sheets: overview or many consecutive frames (sheets need ffmpeg).
- `scripts/timemap.py` — finds the same scene on the other machine, by load number and frames.
- `scripts/objsize.py` — is an object on black complete? Compares height, pixels and ends with PAL.
- `scripts/motion.py` — measures sideways movement in consecutive pictures (steps, pixels per second) and finds lines that flash for one frame. Run it on PAL and NTSC and compare (needs ffmpeg).
- `scripts/frames.py` — turns a trace log into one line per frame.
- `scripts/zpinit.py` — pointers a scene writes through before setting them, from a list of scene starts.
- `scripts/colors.py` — raster lines of real color changes, from a trace log.
- `scripts/tune.py` — finds note tables tuned for PAL and sample timers; compares a corrected player with the original.
- `scripts/sidcmp.py` — what each music call leaves in the SID, PAL against NTSC, in the running program: finds calls cut off or overlapping.
- `scripts/make_release.py` — release folder and zip with checksum-verified patchers (templates in `assets/`).
- `scripts/u64.sh` — starts tests on an Ultimate 64, swaps disks, reads RAM and screen.
- `scripts/u64cap.py` — records an Ultimate 64's picture and sound over the network; finds one-frame glitches, measures notes.
- `scripts/dis.py`, `scripts/cpu.py` — disassembler and a small 6502 core. The core is handy for unpacking files, testing a relocator, or finding all the data a music player reads.
- `assets/recipes.asm` — tested routines to copy into a fix: frame interrupt, music at PAL speed (simple and evenly spaced), background job, line wrap, music position (needs ACME).
- `references/patterns.md` — bug patterns and fixes.
- `references/cases.md` — finished jobs and what each taught. Add an entry after every fix.
- `tests/check.sh` — run it after changing the skill (`tests/recipes.py` is a part of it).
- `references/delivery.md` — getting patches into packed, streamed or generated code; finding free memory; keeping PAL intact.
