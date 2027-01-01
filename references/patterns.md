# PAL-to-NTSC bug patterns

Contents: 1 Lines that don't exist · 2 Hidden lines · 3 Timers · 4 Stable raster · 5 Per-line loops and cycle padding · 6 Side borders · 7 Sprites · 8 Frame overrun · 9 Races · 10 False raster match · 11 312-line arithmetic · 12 Long unrolled code · 13–18 see headings (15 also: what `$D011` does) · 19 Music pitch and speed · 20 FLI pictures · 21 Fast loaders · 22 Scene changes · 23 Samples timed by raster lines · 24 Rebuilding a line loop, work that no longer fits · 25 Parts packed in the demo's own format · 32 Faults in some runs only · 33 Preparing frames ahead · 34 Hidden addresses in moved code · 35 Sprite boxes at the picture's edges · 36 Music that overlaps itself · 37 Pauses and double buffers · 38 Drawing as an interruptible job · 39 Values kept inside code · 40 Gray block at a row's left · 41 Exact music positions · 42 Generated code: calculate ahead · 43 Sprite rows across the frame's end · 44 Next interrupt set after the music · **45 Which way when the work doesn't fit (start here for overruns)** · **46 Ready-made routines** · **47 Main program too slow: state changes while it draws** · 48 Speech from a timer interrupt · 49 One file for PAL and NTSC · **50 It works, but not as smoothly** · 51 Evenly spaced music · 52 The frame that stands still · 53 Calculate early · 54 Steps left out on purpose · 55 More than one copy · **56 Every frame against PAL** · 57 Source available · **58 Games: 50 steps in 60 frames** · 59 Presses at any moment

Cycle numbers are for 65-cycle NTSC. Examples come from one real project; treat constants as starting points and measure.

## 1. Lines that don't exist

`LDA #$2F / STA $D012` with `$D011` bit 7 set = line 303. The IRQ never fires and the chain stops. Where to move it depends on what it does:

- **Off-screen work** (border/background color, buffer swap): PAL lines 288–311 are hidden, but NTSC 256–262 and 0–12 are still visible bottom border. The hidden part is about lines 13–40 of the *next* frame, with bit 7 clear; VICE's normal borders cut off only 12–27. Line 16 worked.
- **Work nobody sees** (music, counters, preparing the next frame): 256–260 (`$00`–`$04`), or an earlier line if it's long.

Bit 7 is often set with `LDA $D011 / ORA #$80 / STA $D011`, so look past the `$D012` write. Check that the next IRQ in the chain still comes *after* the moved one: a handler at 258 that runs past 262 delays anything at line 0.

**"Too late?" tests** move along with the line. Code such as "if line ≥300, change the color now, else set the IRQ", or a main loop that may swap buffers only between lines 252 and 296, has to be redone for the new target. With the target in the next frame there are three cases: 256–262 (bit 7 set), 0 up to the target, and 251–255. That last group has bit 7 clear and a large low byte, so a plain `CMP #target / BCS` takes it for "already past" and recolors the bottom border.

The line may be computed: raster bars, multiplexers and row lists build it at run time. Clamp it, or end the list early, in a small helper. Search generated code too, and patch it after generation or patch the generator.

## 2. Hidden lines

`BIT $D011 / BPL *-3` waits for line ≥256. NTSC has 7 such lines, and a music IRQ at about 250–255 covers them all, forever or for many frames. It also comes as `LDA $D011 / BPL`, or as "wait for a new frame, then for 256+".

- Not needed for sync: turn the branch into `NOP NOP`.
- Needed: poll `$D012` for a visible line. Changing `BIT $D011` to `BIT $D012` is one byte: the wait then ends at line 128 or later. This only suits code that starts the wait in the upper half of the frame. In the usual pair `BIT/BPL` + `BIT/BMI` ("wait for the lower border, then for the top"), code that arrives at line 256–262 finds bit 7 of `$D012` clear and waits a whole extra frame. If it always arrives that late, NOP the `BPL` and keep the `BMI`. Measure with `gaps.py` after a blanket change like this.
- During setup: leave IRQs off (`CLI` → `NOP`) until the wait is over.

"It only took longer" can still break things: a setup that took 25 frames lost an open border.

## 3. Timers

| Period | PAL latch | NTSC latch |
|---|---|---|
| 1 line | `$003E` | `$0040` |
| 8 lines | `$01F7` | `$0207` |
| 1 frame | `$4CC7` | `$42C6` |

Latch = cycles − 1. Look at both CIAs, and at timers driving NMIs. Any period that divides 312 lines but not 263 needs restarting every frame, from a point on a fixed cycle (the end of a stable IRQ); keep the first IRQ after setup from being the one that depends on the timer. New CIAs fire a cycle apart from old ones, and some demos correct for it: move that correction along with the timer start.

**A timer on every second line** (126 → 130 cycles) keeps to the same lines on PAL, where the line count is even. On NTSC it swaps between odd and even lines from frame to frame (checked in VICE), so it runs into the badlines in every other frame, however well it was started. Restart it every frame, or use raster interrupts.

A timer reportedly begins to count about 2 cycles after the write that starts it. Measure where the first interrupt lands instead of adding up cycles.

## 4. Stable raster

**Timer method:** `LDA #const / SEC / SBC $DC04` and then a jump into a slide. After changing the latch to `$40`, the constant changes too. Log where the handler leaves the slide over a few hundred frames, compare with PAL, and shift the constant. Offsets have to stay within the slide: one that ran past it skipped `TXA/PHA` and the RTI returned to garbage.

**Table method:** `LDX $DC04 / LDA table,X / STA branch+1` with a table of branch distances. Changing the latch to `$40` was enough in one demo; the table compensates for the longer line. Check that the largest timer value read stays inside the table: PAL never reads entries `$3F` and `$40`.

**Sync that starts the timer** (the half-variance loop: `INX / CPX $D012 / BEQ` with delays): each step is one line, so add 2 cycles per step. Keep the relation between compare and branch. If there's no room, rewrite the routine; it runs once.

**Double IRQ:** the second IRQ comes 1–2 lines later, and delays after it that count lines need +2 per line. The final `$D012` compare must straddle the line's end again.

An SEI window elsewhere (main code or the end of another IRQ) delays the handler beyond what the slide can absorb. Keep guards interrupt-safe.

## 5. Per-line loops and cycle padding

**Where the two cycles are.** Cycles 1–55 of a line do the same on every chip: sprites 3–7, refresh, 40 characters. The extra ones (1 on the 6567R56A, 2 on the 6567R8) sit after that, just before sprite 0 is fetched. So a write in the picture or at the right border keeps its PAL cycle number, and the padding belongs between that write and the next line's first timed one.

**How many to add:**
- No DMA in the line: +2.
- A badline or sprites in the line: the stall can swallow one or more, so try +1, +2 and +3. With all eight sprites on, +1 was right in the published 65-cycle version of a border routine (C=Hacking 10) and in our port of a sprite stretcher; +2 failed there. That border routine needed +4 around its badlines.
- Count lines, not passes. A jump that skips over a badline spans two lines and needs its own +2, even though the padded loop runs only once (C=Hacking 7's tech-tech: +2 in the loop alone still drifted; `JMP loop` moved to a `NOP` one byte earlier fixed it).

Same-size replacements:

| Bytes | Before | After | Gain |
|---|---|---|---|
| 1→1 | `CLC`, `NOP` (2) | none without side effects | |
| 2 | `EA EA` (4) | `48 68` PHA/PLA (7) | +3 |
| 2 | `EA EA` (4) | `B1 zp` (5; 6 on page cross), `A1 zp` (6) | +1, +2 |
| 2 | `24 zp` (3) | `B5 zp` (4), `B1 zp` (5), `A1 zp` (6) | +1, +2, +3 |
| 2 | `04 zp` (3) | `14 zp` NOP zp,X (4) | +1, no side effects |
| 2 | `A5 zp` (3) → 3 bytes | `AD zp 00` (4) | +1 (relocated code) |
| 4 | 4 × `EA` (8) | `A5 zp 48 68` (10) | +2 |
| 5 | 5 × `EA` (10) | `AD zp 00 48 68` (11) | +1 |

| 2 | `C9 nn`, `E0 nn` (2) as a dummy | `EA EA` (4), `24 zp` (3) | +2, +1 |
| 3 | `STA abs` (4) | `STA abs-Y,Y` (5) with a known, fixed Y; the same with X | +1, no side effects |
| 5 → 3 | `LDA #1 / STA $D019` (6) | `LSR $D019` (6) | 0, frees 2 bytes |

The indexed store is the handiest one in raster loops that hold `LDY #$FF`: `STA $D017` → `STA $CF18,Y`. `LSR $D019` acknowledges because the CPU writes the old value back before the shifted one; A must not be needed as 1 afterwards. It relies on the 6510: a SuperCPU in native mode doesn't write the old value back, so keep the `STA` if accelerators matter.

**Branch into an operand:** if a `BIT $EA` (`24 EA`) stands right before a loop, let the loop's branch go one byte further back, into the `EA`: it runs as a `NOP`, +2 per pass for one changed byte. Works with any instruction ending in `EA`.

One byte is enough when a dummy `BIT zp` (3) precedes: opcode `24` → `46` (`LSR zp`, 5) gives +2, if nothing else uses that address and carry doesn't matter.

LDA variants clobber A and flags; PHA/PLA changes N/Z and needs stack room; `(zp),Y` and `(zp,X)` read from wherever the pointer says, so be sure that's not I/O. Outside a badline or sprite DMA these counts hold; inside, measure.

When the code around allows it: `ADC #n` (2) → `ADC zp` (3), `STX $D016` (4) → `SAX (zp,X)` (6, writes A AND X), 2 × `EA` before a register is reloaded → `A1 zp` (+2). Dead instructions are the cheapest source of cycles: `LDY abs,X` whose result is overwritten → 3 × `EA` (+2).

A delay loop `DEX/BNE` or `DEY/BNE` changes in steps of 5, so combine it with the above.

## 6. Side borders

The `$D016` write that drops to 38 columns belongs on cycle 56 on every line. The line grew by 2, so decide where the 2 cycles go relative to the write. With VICE pokes, find which cycle opens the border, then arrange for it.

- Unrolled code (`STX $D016` per line): the extra `NOP` goes *before* the store that has to hold cycle 56 relative to the previous one. Putting it after gives right line lengths and closed borders. Try both and look.
- Loops with RMW (`DEC/INC $D016`) or with sprites on every line get re-synchronized by the DMA stall. These may need +1, not +2 (section 5).
- **Sprite DMA** costs 2 cycles per sprite plus up to 3 before each group. A gap of one sprite saves nothing: 0, 2, 4, 6, 7 cost as much as all eight. Switching sprites on or off therefore changes the timing in steps.
- A single sprite plus `INC`/`DEC abs` just before its DMA is an old way to get a stable raster: the write cycles run on into the stall and absorb the jitter. If a routine has a lone, invisible sprite and a dummy `INC`, leave both alone and pad after them.
- Badlines: the store has to be held by the stall and come out right after it. Lines next to a badline may need their cycles in other places than ordinary lines.
- Check *all* lines and the restoring write, not a sample. One bad line leaves a tick at the edge.

## 7. Sprites

- Y is compared with 8 bits: Y=0–6 shows again at 256–262. Move to Y≥7, or blank the sprite (color, pointer, enable) around the wrap. On 8562/8565 chips, color writes in the visible area leave faint gray dots; prefer writing them in the border blanking or using the enable bit.
- X `$1F8`–`$1FF` exists on NTSC. Park at about `$190` instead. "Negative" X continues from `$1FF`, so `SBC #$08`-style corrections become `#$00`; sprites at the left edge may need +8.
- Multiplexers: work out rows × height against 263, not 312. A chain that runs past 262 waits a whole frame and skips whatever comes last, often the border-opening write. Add a wrap check that finishes the chain.

- **Pointer switch between rows** (`$D018` or sprite pointers): it has to come after the sprite fetches of the row's last line. With 2 more cycles per line it comes too early and leaves stray lines. Two cycles more in front of it are enough; a wait loop is too slow for badlines.
- **Rows for PAL's lower border.** A row at Y=4–6 meant for line 260+ also matches on NTSC and runs on across the frame's end. While it runs, a new row's Y match is ignored, so the top row is missing and leaves an uncovered strip. Use the rows that fit (6 × 42 = 252 lines) and put the left-over lines at 17–27, which aren't visible. Rows that follow each other directly also steal the cycles that keep the Y writes from being too early.
- The bottom of VICE's NTSC picture is lines 0–11 of the next frame. A color reset or wipe end on line 0 shows there as a strip: do it on line 14.

## 8. Frame overrun

There are 2561 fewer cycles per frame and 60 music calls. Signs: SP keeps falling, or handlers start late.

**Rule this out before sweeping delays.** An overrun can look exactly like bad synchronization. Trace the handler's first and last address on both machines: does it start on its line, and does it end before that line comes round again? The author of a 1992 sprite stretcher (C=Hacking 5) wrote that he couldn't get an NTSC version to synchronize. In fact its calculation ended at line 161, long after the interrupt at line 51, so the effect began 113 lines too low. 168 timing variants all failed; with a faster calculation, five entry delays worked at once.

- **Busy flag** around the per-frame work: if it's still set, ack the IRQ and skip. Keep it set until the RTI itself; clearing it a few instructions earlier leaves a window in which nesting creeps up every frame. If the interrupted code saved registers in fixed zero-page places, put those on the stack.
- **Work budget:** if it overruns on most frames, do fewer steps per frame. Scale speeds to match (16-bit speeds need 16-bit scaling), and change scene lengths if the duration should stay.
- **Order of work:** From the picture's end to the next frame's first visible line there are about 77 lines on PAL and 40 on NTSC (in VICE). If one IRQ at 250 does music and then the picture, a slow music call (40 lines happen) pushes the swap and color change into the visible top border. Do the picture first, then `CLI` and the music, so that a later IRQ can cut in. Values the music hands to the picture arrive one frame later. Exception: on frames with a very long picture update, keep the music first, or its beat slips.
- Move a late music IRQ earlier (for example 250 → 220) if its tail delays the first IRQ of the next frame.

- **The next IRQ is on line 0 or 1.** On PAL, music and logic started around 250 end before line 311. On NTSC they end on lines 0–12, after the compare, so the IRQ is missed and comes a frame later: every other frame is lost, or one in five if only slow music calls do it. Nothing crashes and single screenshots look fine. Move that IRQ to line 14–20. This was the most common flaw of one demo (five scenes). If it has to be on line 0, set it up first and run the music after `CLI`.
- **Changing the order of draw and erase leaves one frame uncovered.** If the original draws first and erases the old object later, and the fix erases first, the first frame erases through pointers nobody has set. They hold leftovers of the previous scene, harmless in most runs and aimed at `$FFFF` in one, which destroys the interrupt vector. This passed every VICE run and crashed on a real C64. After reordering anything, look at the first frame alone: set such pointers to spare bytes in the scene's init. To test, write the worst values into them (`> 0068 ff ff ff ff` at the init) and run on. `scripts/zpinit.py` searches a whole program for such pointers.
- **Interruptible work inside an IRQ** that can take longer than a frame starts inside itself: `LSR flag / BCC skip`, work, `INC flag`. Give the flag its own byte that nothing else uses (loaders change low zero page) and initialize it.
- **Late cleanup.** A "sprites off" or "display off" after the last row can land in the next frame, after that frame has switched things on again: the effect vanishes for a single frame now and then. Remove it if it only guarded against PAL's second match at line 256+Y, or do it before the wrap.

- **One interrupt chain that fills PAL's frame** (say lines 2 to 274): let the lower border effect run on into lines 0-3 of the next frame, turn the final wait (line 266) into its NTSC line (3), and start the top part around line 8. Make room by moving work that isn't tied to the beam (sound, text updates) into a quiet stretch between two interrupts. Measure first when each block starts and ends, including the slowest frame.
- **A raster loop that runs past line 262** (color bars or border sprites from 209 to 294, for example) hands back free time: shorten its count to end at the frame's last line, and add the difference to the base of every table read with that index (`LDX #$55` → `#$35`, `LDA $7F02,X` → `$7F22,X`). That gave room for two of three missing routines in one published fix.
- **Dead time inside raster loops:** the `NOP`s that pad a one-line loop can do work, such as clearing a table one byte per line (`STA table,Y` = 5 cycles). Check for self-modifying code before moving anything.
- **Tight before you touch it.** Measure the slowest frame before adding cycles; the +2 per line of a border fix alone is about 100. One case had 205 cycles left in frames where a logo moved by a whole character. A few hundred more made one frame overrun, and the drawing went wrong from there on although every raster write stayed exact. Cheapest gain in a copy loop: `LDA (zp),Y / STA (zp),Y` → self-modified `abs,Y`, 16 → 14 cycles a byte.
- **Two loops over the same bytes** (copy, then OR something in) can become one.
- **Fixed-point steps:** a loop that splits a sum into whole and fraction (`AND #7`, three `LSR`, `ADC`) gets much faster if both parts are split once, before the loop. Keep the fraction in the *top* bits of a byte: `LDA f / ADC #frac / STA f / TYA / ADC #int / TAY`, and the carry does the rest. That saved 25 lines a frame. Check that the results are identical by running both versions in `cpu.py` through the whole animation.
- **Which routine is too much?** Turn its `JSR` into `BIT` (`20` → `2C`) in a test build, one at a time. If the picture becomes steady without the music, only time is missing, not timing. Fix the timing first with the heavy calls off, then find them a place. (`2C` reads the address: avoid it where that is I/O.)
- **Sprites in the lower border run on past line 262.** The setup for the upper border's sprites then cuts them off. Do it as late as its deadline allows, after the work that doesn't touch sprites.

## 9. Races

PAL has 49 more lines after the picture. Log the table writes and the reads by raster line and count reads that fall inside an update. Fixes: update in the opposite order from the beam, update rows right after they were shown, or flip buffers at a line that's clear of both (one flip had to move from line 0 to 24 because the update got there late).

## 10. False raster match

`$D012` and bit 7 of `$D011` are two writes. In between, the comparison uses a mixed value and can match the current line, mostly near the wrap. Write `$D019` to acknowledge after both, or write them in the order that can't match.

## 11. 312-line arithmetic

- `$38` = 312−256 in `CMP`/`SBC` → `$07`.
- 13 × 24 = 312 → 11 rows (264); 39 × 8 = 312 → see timers.
- Tables indexed by raster line: too long is harmless, but parity isn't. A 2-line loop sees the other parity each frame: use `line AND #$FE`. Sample players that count lines need +2 per line, and their pitch stays close (15.73 against 15.63 kHz line rate).

## 12. Long unrolled code

Speedcode of one block per line, without spare bytes, can't be patched in place. Write a relocator that runs once, before the part starts: copy (backwards if moving up over itself), insert at marked places or before each `STX $D016`, then fix every address pointing into the moved code: its own jumps, address tables, and stores that modify it. Check it in the 6502 emulator (`scripts/cpu.py`): compare the result with one computed in Python. If a generator builds the code at run time, patch the generator instead, and check that the longer result still fits.

## 13. Loading while the show runs

A scroller or animation that streams its data asks for the next piece at fixed frames, so NTSC leaves the loader 17% less time. Typical shape: the IRQ does `INC flag`, the main loop does `LDA flag / BEQ / JSR load / LDA #0 / STA flag`. When a load is late, two things go wrong: old or half-unpacked memory is shown, and the `STA flag` erases a request made meanwhile, so everything afterwards is one piece off.

Fix: count requests down (`DEC flag`, same size with two NOPs) and pause the show before the step that needs the piece still loading. Traps:
- Pause *before* the step that makes the request, because that same step often starts using the new piece.
- Don't wait inside the IRQ: the loader runs in the main program and would never finish. Skip the frame's work instead, all of it together, including texts that move in time with the picture.
- Don't pause after the last load, or the ending waits for a request that never comes.
- Streaming can lose whole drive turns: with 60 interrupts a second a block takes longer to receive, and if it just misses the next sector the wait is 200 ms. Trace the time between blocks (47 ms against 247 ms, for example). If the transfer can't be faster, let the animation slow down a little while the steps left don't cover the blocks left. That looks better than a full stop at the end.
- After `CMP #n / BCS`, the zero flag still belongs to the compare. A `BNE` after the following `STA` tests that, not the stored value.

## 14. Inherited registers

A part that never writes `$D010`, `$D017`, `$D01B`–`$D01D` or `$D015` works on PAL because the previous part happens to end with the right value. On NTSC that part can end on another multiplexer step. Compare all of `$D000`–`$D02E` with PAL when an object is incomplete. Fix: replace a repeated write in the part's setup (a second `STA $D020`, for example) with the missing one.

A one-time clear has the same problem. If the setup runs a little later than on PAL, it can land in the next frame, before that frame's multiplexer writes the register again. Clear it on every frame in which the object is off.

## 15. Sideways scroll by VSP (DMA delay)

A `$D011` write in the middle of a line starts a badline late and shifts the whole picture right by one column (8 pixels) per cycle. Fine scroll comes from `$D016`. Signs of an unfixed one: 8-pixel jumps, and a background that sits some columns away from the sprites. It looks plausible in a single screenshot, so compare the position with PAL and look at consecutive frames.

Fix all three parts, usually with same-size padding (`NOP NOP` → `CMP ($C1,X)` = `C1 C1`, 4 → 6 cycles):
- the double-IRQ stabilization before it (+2, so the last `CPY $D012` straddles the line end again),
- every one-line loop between there and the write (+2 per line),
- the last stretch to the write (+2 per line end crossed).

Proof: log line and cycle of the write on both systems and compare the sequence in order. On NTSC the same cycle numbers as PAL give the same column (all 3282 frames matched in one scene).

**What `$D011` does,** for telling these effects apart. A badline exists while the low 3 bits of `$D011` equal those of the raster line (lines 48–247). It starts the 40-cycle fetch, and at the start of a line it also resets the row counter.
- FLD: never let them match, and the picture moves down.
- Line crunch: a match that is taken back before the line's picture starts. A whole character row shrinks to one line.
- FLI: a match made after the line has started. New colors are fetched, but the row counter runs on.
- VSP: a match made in the middle of the line. The fetch starts late and the picture shifts.

All but FLD depend on the exact cycle of the write.

## 16. Your own lock code

Count branch distances in hand-assembled patches by disassembling them in a RAM dump. One lock branched a byte short, into the operand of the instruction before its `RTS`. That byte was `PHP`, so the crash came only the first time the lock was needed.

## 17. Disk swap or load hangs on real hardware or a U64, never in VICE

Suspect a dependence on the disk's rotational position before suspecting the swap or the menu. One Bitfire-type loader marked the directory sector as wanted and then did two warm-up reads of any sector; if the warm-up met that sector, the mark was gone and the drive waited forever (about 1 in 10 positions).

- VICE and the U64 both stop the disk when the motor is off, so the position repeats exactly: "always works" in one place and "always fails" in the other are both one single sample. Waiting longer before the request changes nothing.
- To sweep positions in VICE: snapshot before the request, switch the motor on in the monitor (`> 8:1c00 xx`, current value OR 4), delay the request in steps of 5 ms, and count passes with `trace exec 8:addr`.
- Drive RAM is `8:addr` in the monitor (`m`, `>`, `trace`).
- A U64 with its web API on can be tested remotely, with the user's OK (`scripts/u64.sh`, and SKILL.md, "Testing on an Ultimate 64"): `machine:reset`, `drives/a:mount` (POST an image with `mode=unlinked` to leave the card alone), `machine:readmem`/`writemem` (keyboard buffer `$0277`, count `$C6`).
- Packed start file: no need to repack. Append a routine, point the BASIC `SYS` at it, let it copy a stub to the tape buffer, and redirect the unpacker's final `JMP` to that stub, which corrects the unpacked code.

## 18. Scroller jumps by 8 pixels for one frame

The coarse position (VSP, screen pointer, column copy) and the fine one (`$D016`) change in different frames. On PAL the engine finishes in the lower border; on NTSC it finishes after line 0, behind an early `$D016` write. Checking coarse steps and raster timing alone misses it, as each is steady.

- Measure the sum: per frame, coarse x 8 + (`$D016` AND 7), as shown on screen. Compare the whole sequence with PAL, frame by frame, and look at the histogram of steps: +7/-9 pairs are the fault.
- Fix by writing `$D016` again from the same variable just before the picture starts.
- Then check the new column's data against the beam (row r is drawn from line 51+8r). If it is late, copy what is shown first or is slowest to recover (screen and color) before the bitmap.
- Sprites that move with the scroller need the X wrap check: a table or subtraction of 8 for X >= `$1E0` is PAL-only.
- Compare consecutive frames with PAL pixel by pixel, mapping colors by majority, and explain every remaining difference by its place in the picture.

## 19. Music in PAL pitch and speed

Two separate faults. The SID runs from the system clock, so every note is 3.8% (65 cents) high. The player runs once per frame, so the tune is 19% fast. Intervals stay right, but the tune sits between two keys, and listeners call it "off key" even when they can't say why.

- **Pitch:** multiply the 16-bit note table by 985248/1022727 = 0.96335. Slide steps and vibrato depths need it too, or vibrato is off by 8 cents and more. A slide value like `$5500` can mean "at once": leave it. Filter values don't depend on the clock.
- **Shared speed tables (GoatTracker):** an entry can be a vibrato (scale the depth only), a slide (scale the word) or a tempo pair (leave it). Run the player in `cpu.py` and log which instruction reads each entry.
- **Speed, simple way:** skip every 6th player call: 49.86 a second, 0.5% under PAL. The calls are then unevenly spaced, which some tunes betray: section 51. Put it inside the player, because parts often call the player directly instead of through the shared wrapper. A frame counter in the wrapper then still counts frames, and scenes that wait for it aren't affected.
- **Speed, better way:** let a CIA timer call the player, latch `$5021` (20514 cycles: exactly five calls in six NTSC frames, so music and movement stay in step). For a tune alone `$4FB3` (20404 cycles = 50.12 Hz, measured) is closer to PAL's speed, or `$4FB3` / n for n calls a frame. The calls are then evenly spaced, which skipping can't do. It only suits programs with room for it: the call wanders through the frame, so it collides with raster interrupts unless they may interrupt it (`CLI` at its start) or run as NMIs. Good for title screens and music collections, and with the shared entry of section 51 also for demo scenes; risky only for effects that need every cycle.
- **Sound at the right speed can still differ:** hard restart and fast arpeggios count in frames, which are shorter on NTSC. If a tune has weak or missing note starts after correction, compare the frames between gate-off and gate-on with PAL.
- **Games:** skipping all game logic every 6th frame, music included, brings the whole game back to PAL speed (section 58 for how); Metal Warrior 4 does this by its author's own design. Scrolling may look uneven, so ask the user which they prefer.
- **Which speed for which tune:** faded or cut at a scene change: 1 in 6. With an ending that must fit the scene: work out calls needed / seconds available, usually 1 in 8 or 9. Short jingles and openings timed to the picture: pitch only.
- **Room for the skip code:** write four `LDA abs,X`-style copies to `$D415`–`$D418` as a loop (frees 13 bytes), or use the unused bytes between a player's per-voice variables (stride 7), or empty space at the end of the file. The counter byte must not lie in the code's path; one test crashed because of that.
- **Samples:** their pitch comes from the timer. 126 cycles on PAL (latch `$7D`, two per line) become 130 on NTSC (latch `$81`), 11 cents from PAL. Search every part for the latch: after fixing the first sample player, two later samples stayed wrong for a whole version.
- **Checking:** compare frame by frame, pitch per note, with all other registers equal. A median hides an unpatched tune. In a whole-demo trace, realign after every load and pause, because a slipped frame looks like wrong notes. Expect leftovers in fast slides, and in long ones whose step is a small whole number.
- **Notes past the end of the table:** drum sounds may use a note number beyond the last note. With the high bytes stored before the low bytes, note 96 + k then gets the *low* byte of note k as its high byte. Scaling the table turns that into a random pitch: a low thump became a high blip for one frame. Log the index of every table read in `cpu.py`, set those low bytes to the scaled value if note k is never played, and otherwise favor the one that is heard more.
- **Players that take slide or pulse speeds from the note table** (`LDA table,Y` with a speed index) get the right slides for free when the table is scaled, and pulse sweeps 4% smaller, which is inaudible.
- **Patching the table at start-up:** the factor is 1 - 1/32 - 1/256 - 1/1024 - 1/2048. Round each part to nearest: cutting off was up to 9.5 cents wrong in the lowest octave.
- **Drums and effects often write their pitch directly,** past the note table (`LDA value / STA $D401`). `tune.py compare` shows them as short runs that stay 65 cents sharp. Noise can stay; a pitched kick or a long low tone can't.
- **Music and picture on one frame counter:** if one routine calls the player and also counts the frames that drive the picture, skip the whole routine every 6th frame, and both return to PAL speed in step. Keep whatever the main program expects of it on every frame (such as setting up the next raster interrupt or the border color).
- **"Scenes are timed to the music" needs measuring.** List scene changes in seconds after the music starts, on both machines (`trace` on the loader and the player's init). In one demo the scenes already ran at PAL times on NTSC and only the music was ahead, so correcting its speed brought them together.
- **Music collections and jukeboxes:** many tunes may share one note table and still have their own slide and vibrato tables, in more than one code shape. Correct what a search finds, then play every tune offline and list each note still more than 20 cents off with the address that wrote it; that finds the shape the search missed. One tune may be recorded register data without any note table: scale its pitch bytes frame by frame. Look at *how many* notes were compared, too: a tune with 9 notes in 800 frames was silent because the offline player lacked the zero-page pointers the program sets up. If the player shows a clock, pause it on the skipped frames.
- **Scaling a command table blindly is a trap.** Entry 0 of one player's slide commands doubled as the hard-restart envelope. Log which entries the tune uses first.
- **Unused bytes inside a tune:** play it in `cpu.py` from its *init*, not from a dump taken later. Bytes that looked free were pattern data read only in the first 20 seconds.
- **The skipped call is a timing change in every scene.** One interrupt in six is now much shorter, and that can expose a race. A sprite scene ended with its picture vanishing: a raster interrupt was still pending at `CLI`, the sprite list ran early, finished before line 16, and the code took that for a new frame. Acknowledging (`ASL $D019`) right after setting the new line fixed it. So look at every scene again, its *end* included, and look for player calls unusually close together, or a stack deeper than before.
- **Limits:** the skipped frame makes timing slightly uneven and can change how a note starts. A user heard "a couple of harsh notes" once in a whole demo and was happy with the rest.

## 20. FLI pictures

FLI forces a badline on every line by writing `$D011`, and picks another screen with `$D018`. The badline takes 40 cycles, so the loop has 23 left on PAL and 25 on NTSC. Unfixed, one row repeats down the whole screen, or nothing shows.

`LDA t1,X / STA $D018 / LDA t2,X / STA $D011 / INX / CPX #n / BNE`

1. Add 2 cycles per line, at the loop's end (`NOP` before the `BNE`, branch corrected) or at its start.
2. Adjust the delay in front of the loop: sweep it in single cycles, at least -15 to +15, and look at the pictures. Only one to three neighboring values are clean. A `DEY/BNE` delay moves in steps of 5 and can skip them, so combine it with 2 to 6 cycles of padding.
3. If no value is clean *and steady*, move the 2 cycles to the other end of the loop and sweep again. Two pictures behaved in opposite ways: one worked only with the `NOP` at the end (delay -15), the other only at the start (delay +10).
4. Compare 24 consecutive frames (for IFLI, frame n with n+2). In the second picture two values looked perfect in single screenshots and showed a broken frame every few frames. Probably the clean range was narrower than the interrupt's jitter.

- **A steady write proves nothing here.** The badline locks the loop: the `$D011` write sat on cycle 14 in every variant, good and bad, and on PAL. What differs is the first lines, before it locks. Judge by the picture: stripes or a shifted copy at the left edge mean the delay is off.
- Colors right but one line off: rotate the eight `$D018` values by one. A published viewer for both systems has a different table for each (C=Hacking 21; not tried).
- Unrolled versions are normally written by a generator during setup. Fix it there, once.
- No room for the `NOP`: move the code after the loop up by a byte and drop something redundant there, such as a second `STA $0315` of the same value. Or branch into an operand (section 5).
- For a patched test version, dump at the program's *start*. A picture viewer may change its own tables while it runs, and a later dump then shows garbage that looks like a timing fault.
- **IFLI** shows two such pictures in turn, and both need the fix. Some copy color RAM on every frame in the border, which can take longer than NTSC's border lasts.
- Interrupts for FLI may come from a CIA running at one frame (section 3), with the timer's low byte used to remove jitter.
- The three left columns are always spoiled by FLI, on PAL too.

## 21. Fast loaders

The drive runs at 1 MHz everywhere and the computer doesn't, so a loader that sends bits by counted cycles can drift out of step. Where the computer's side has no cycles to spare, change the drive's side of the transfer. (From C=Hacking 17.)

Loaders that wait for each other on every clock edge can fail too. The drive needs a fixed time from the edge until its next bits are on the line, and the computer reads after a counted delay without checking. A delay that just fits on PAL is 3.7% shorter on NTSC. Sign: the first block arrives damaged and the unpacker crashes, a few seconds after the start.

- What counts is the time from the *write* of one edge to the *next read*, for every step, the one from the last read of a byte to the first of the next included. Find the short step by lengthening one at a time on NTSC.
- Same-size ways to gain a cycle: `NOP` → `PHP` or `PLP` as a pair (+1, +2), `STA abs` → `STA abs,X` (+1), `LDX #` moved out of the loop. If code shifts, check the branch back to the loop.
- Counting load calls isn't proof. Compare loaded memory with the unpacked files.
- Search all parts for a second copy of the transfer routine; scenes that stream from disk often have their own. If the repair relies on a register or flag set before the loop, check every way into every copy.

## 22. Scene changes

Transitions have their own small routines, often used once, so fixing the scenes doesn't fix them. How to check them: SKILL.md, step 4. What was behind the broken ones so far:

- **"Next frame" written as "wait for line 256+".** A closing screen did one step per `BIT $D011 / BPL`. The music IRQ covered NTSC's seven lines on most frames, so steps, and the `$D011` writes that hide the rest of the picture, were left out: strong flicker. If the code already waited for the lower half, wait for the new frame instead: `LDA $D012 / BMI *-3` (5 bytes, same size as the original pair). Then check that the write that opens and the one that closes the picture happen in *every* frame.
- **A one-time IRQ at a line ≥263** that runs the fade or hands over to the next part. Nothing hangs, because something else ends the scene later, but the fade runs in the wrong order or not at all, and the music stops if the same handler calls it. Move it into the hidden lines (about 14-40) and clear bit 7: `ORA #$80` → `AND #$7F`. Check that the handler before it is finished by then.
- **Colors changed "while nobody looks".** After moving such an IRQ, a change of color RAM or background may fall into the picture. Do it behind the beam: wait until the raster has passed the area, then recolor. Split it into two parts if it takes longer than what is left of the frame.
- **A list of bars that is cut off at the last line.** The last entry often holds the color for the top of the next frame, and an early entry may do the music call or build the next list. The entry you cut at has to take over those jobs: copy the last entry's color to it, and make sure the call and the rebuild still happen, also when the cut hits the first entry. Signs: the top of the screen flips between two colors, bars stand still for some frames, single music calls are missing.
- **One heavy step in an otherwise light IRQ.** A fade in four steps recolored 17 × 16 characters and masked sprites on every eighth frame, 47-70 lines from line 255. PAL has 100 lines before the next interrupt, NTSC 50. Result: one garbage frame per step, and a skipped music call. While the object stands still, run that IRQ right below it (line 192 here) and go back to the old line when it starts to move. The state variable of the fade tells you when.
- **Leftovers from the scene before:** pending interrupts, `$D010`/`$D015`/`$D01D`, a frame timer still running at PAL length (sections 3, 14).

- **A scroll that shifts more than the visible rows:** screen base + $3F8 to $3FF are sprite pointers, and row 25 (from + $3E8) covers them. A scroll that includes that row corrupts them; PAL often finishes before the next sprites are set up, NTSC may not. The symptom is a sprite with a garbage picture for one frame in eight, visible only while the garbage happens to have pixels. `ntsc_check.py` reports it ("Sprite picture overwritten too late") if the write uses an absolute address, not `(zp),Y`. To check by hand, use `trace ... "store 43f8 43ff"`, and compare the writers' lines with PAL.
- **Look at the first seconds frame by frame too,** for at least two full scroll periods (16 frames), also in a one-screen demo.

## 23. Samples timed by raster lines

A player that outputs one sample every 2 lines and jumps through a table indexed by line, with a shorter path for badlines, needs an even number of lines per frame. With 263 the badline falls into the other half of the pair in every second frame. The speech still sounds right, but buzzes. Rounding the line (`AND #$FE`) stops the crash and hides the fault.

- **Measure it:** trace the writes that output samples (`$D418`, or the frequency registers for players that use the oscillator) and count the distances. PAL had a single value (126 cycles) for 19,200 samples; NTSC had 130, 87 and 173. Check *every* voice: a fix that evened out one voice pushed the other two into the badline. Compare the sample values with PAL as well.
- **Fix:** make all frames alike. Play a whole number of samples per frame (131 × 2 lines = 262) and spread the 65 cycles of the odd line over samples in lines without badlines: 13 table entries that lead to `NOP / JMP normal` (5 cycles each). Simulate the line and cycle of each table read for some frames first; choose entries that still work if the start is some cycles off.
- **Hear it:** record both machines with `-sounddev wav -soundarg FILE` (without warp), compare the spectrum, and let the user listen to PAL, before and after in one file. Before sending it, measure the peak level of every part: the right length proves nothing. Without warp the program may start only about 30 seconds in (VICE types and loads first), and a sample cut from before that is silent. That was sent to a user once. Start each part at the first loud sample.

## 24. A line loop that must be rebuilt, and work that no longer fits

From a full-screen zoomer that wrote `$D011`, `$D016`, `$D017` and `$D018` on every line and calculated the next picture in the border.

- **Get the exact cycles first.** Trace every instruction of the loop for a few lines, on PAL and NTSC, and write them side by side. Tune only when all sprites are on: a missing one changes the length of the fetches and everything measured with it.
- **Writes tied to the end of the line move, writes tied to the picture don't.** The border write stayed on its cycle; the `$D011` write that belongs to the last cycle of the line moved by two. The extra cycles go between those two, for instance with a 5-cycle store: `STA $D018-$E8,Y` with Y=$E8.
- **Sprite fetches can hide leftover jitter or keep it.** A loop often runs steadily one cycle off. Check that the start cycle is a single value over the whole scene.
- **Sweep the delay before the `LDA $D012 / CMP $D012` sync** and take the value where both incoming positions give the same result.
- **Work that doesn't fit:** let it run behind the interrupts. The frame interrupt saves the registers on the stack, allows interrupts, plays the music, shows a finished result, and only then starts the next calculation unless one is still running. Inputs and results need their own copies. Show a result right away if it's finished with enough time left before the picture: that raised one scene from 30 to 45 pictures a second.
- **Then trade picture lines for speed, by measuring.** Each line given up returns 65 cycles per frame. 196 → 176 lines brought the full PAL rate back. Skip columns that lie outside the visible picture. The skipped music call (section 19) leaves a light frame in every six, which absorbs overruns.
- **A picture that ends earlier uncovers bad lines** (up to line 247). Let them fetch a blank screen, if need be from another bank.

More from a second scene of the same kind, with figures in front of the pattern:

- **Two copies with an instant swap.** If the chip reads a pattern row only once per frame, keep two rows in two screens. Prepare the hidden one at any time and select it with one `$D018` write before the bad line. Sprite pointers move with the screen: switch back after the row was read, or fill in both.
- **Count movement separately from pictures.** The frame interrupt adds 1 to a "due" counter, and the calculation catches up on movement before it draws. Speed then stays right when a picture is left out.
- **Leave time for the loader.** A calculation that restarts whenever it's finished takes all the time, and a loader in the main program never gets done. The scene looks perfect and never ends. Give the loader whole frames (one in six was enough here), more while the main program has other work, and take the share back afterwards. Always follow a scene to its end and compare its length with PAL.
- **Fewer lines: check the tallest figure, not only the center.** Compute first and last line for every entry of the size table. A negative first line drew over the frame for one or two frames at a time. Scale the size table if the whole figure should stay visible.
- **Rows uncovered below the picture** show color memory left by the scene before. Set it.
- **Enable sprites early enough** on the line before their Y line, or the first fetch is missing and the loop is some cycles off.
- **Timing loops must not depend on where they lie.** A taken branch across a page boundary costs a cycle. A loop tuned that way breaks when a later edit elsewhere moves the code, and every line drifts by one. Let the build stop if a timing loop crosses a page.
- **After the last edit, count faults; don't list typical values.** Trace all border writes of the scene and count those off their cycle; the number must be 0. A list of the most common columns was once misread as steady, and torn edges reached the user. Take the final pictures from every phase of the scene, short openings included.

From a plasma with a figure in front, where the calculation had almost no time left:

- **A frame-end interrupt that opens the border needs its own time slot.** When the picture ends earlier than on PAL, the code that follows the picture no longer reaches line 249 by itself. Use a small interrupt there, and let the long work run behind it.
- **Changeovers: the new part may wait for a line in which the old part always calculates.** Such a wait hangs or fires a frame late. Tell the old part to skip its last calculation (set its "busy" flag), then use the free frame.
- **Replace a division by a table** if the input has few values. Prove the table by running the original routine in `cpu.py` for every input, and compare.
- **Decide before the work starts, not after.** Read the line first: if the calculation can't end before the next picture, skip it for this frame. A calculation interrupted by its own successor corrupts shared zero page. Measure the latest safe start line; a guess that was two lines too careful dropped 15% of the updates.
- **Take out leftover jitter where the sprites stop the CPU.** `LDA $D012 / CMP $D012 / BEQ *+2` works only if the second read falls exactly where one frame reads just before the stop and the other just after it. Sweep the delay, count the cycles over the whole scene.
- **One line may need another cycle than the rest** (the corner of a frame, for instance). Delay only that line and take the cycle back in the next one. Shifting everything broke lines elsewhere, and only in some frames.

From a full-width plasma that kept every line in display state without a bad line:

- **Check the sync right behind it.** A bad line or sprite fetch a little later can swallow a one-cycle wobble, so the picture code looks steady with a sync that doesn't work, until something else changes. If no delay gives a single value, the check itself lies in a sprite fetch: move it to a line without one.
- **One-cycle bad-line condition.** Some effects write `$D011` for the next line so late that the old value still matches at the very start of that line. This keeps the display on without a fetch. The write belongs to the line's end: move it with the line length (+2).
- **There the row counter moves on every line**, 40 characters each time, modulo 1024. The number of lines decides which text rows appear below the picture. Choose it so that they fall into an area you can blank.
- **Never write `$D017` on cycle 15.** Clearing it there scrambles the sprite's data counter: single rows appear shifted by 8 pixels. When line code is stretched to 65 cycles, compare these writes with PAL too, not only the border write.
- **Leftover variables in the first frame.** Code moved behind the picture runs one frame too late for the first picture. An index that wasn't brought into range yet can cross a page and lengthen a line. Do it during setup, and look at every one of the first frames.

From a cloth drawn by code that rewrites its own 128-line display routine:

- **Display code that is changed in place needs a second copy** once drawing no longer fits between two pictures. Build two display routines and two sets of drawing code during setup, show one, draw into the other behind the interrupts, and switch when it's finished. No lines had to be given up.
- **A loop that forces a bad line on every line locks onto any start.** It's perfectly steady even when it runs a line late with the bank switched in the middle of the line. "Steady" proves nothing there: compare the cycles with PAL's, and compare pixels with PAL frames of the same step.
- **Both paths to two buffers must take the same time.** `BNE` taken or not is one cycle, and it shows as wobble between even and odd pictures.
- **Interrupts that save registers in fixed zero-page bytes** may overlap on NTSC, perhaps in a single frame at the end of a scene. The main program then loses a register and waits forever. Give each its own bytes, or use the stack.
- **Moved code: look for jumps from outside.** If rebuilt code gets shorter, jumps into its old addresses still assemble and run, only wrong. Search the whole part for addresses in the moved range.
- **When a partly converted program stops, find out why.** "The next scene isn't converted" sounded right and was wrong: the program still waited in the finished scene. Trace the call of the next part.

From a rotating tube drawn the same way, with two tune changes and three loads behind it:

- **Loads during a heavy effect can fail on time, not on data.** Drawing behind the interrupts takes the main program's time first, and the loader and unpacker live there. One load took 11.3 million cycles instead of 3.3, another 16 million for unpacking alone. Compare when each load ends with PAL, not only whether it ends.
- **Then carry the data instead of loading it.** Code that is generated at run time leaves empty space in the packed part. Put the next tune in there unpacked and move it when its place is free. A few more sectors in an earlier, quieter load cost almost nothing. Reading early and unpacking later didn't help: the unpacking was the expensive half.
- **Change tunes in the interrupt, at a music time.** The main program may be late. First prove that the new tune is complete by then: trace the write of its last byte.
- **Make up lost time inside the effect.** Longer preparations add up. Shorten a hold phase by a few steps so that the next scene starts with its music.
- **Test drawing code offline.** Run the original routine and the new one in `cpu.py` with the same inputs, step by step, and compare the results of every line. It takes seconds, finds crashes that huge traces hide, and is stricter than pictures, which may show different steps. Allow for symmetric patterns: two different row numbers can hold the same picture.
- **A template copied from a similar effect needs every byte checked**, above all branch distances.

From an outline drawn into a bitmap between two pictures, with 274 lines of work at its largest:

- **Calculate one step ahead.** Split the work into "move" and "draw". Draw right after the picture, then calculate the next step behind the interrupts, across the next picture if needed. Drawing needs its own copy of the old positions to erase them. The frame with the skipped music call catches up. Before starting late, check the line: if it can't finish before the picture, leave it for the next frame.
- **Filler instructions must not touch memory the main work uses.** An interrupt loop that burns cycles with `INC zp` is harmless until it interrupts that work. Use a pair that cancels out, or plain reads.
- **An operand may be a variable.** Before changing any `#value`, look for a store to its address.
- **A loop may run longer than its figure.** Ending it earlier frees lines. Set `$D011` back at once, not at the end of the interrupt, and never in the first line of a text row.
- **A moving edge below line 262** can go over the end of the frame: line n becomes n-263. Move the frame interrupt behind it.
- **Let a program look at the pictures.** Counting horizontal lines in 35 pictures found a half-missing line that perfect traces and a look at them had both missed.

From a plasma of 12 character rows, recalculated in every PAL frame, 20% too much for NTSC:

- **Let parts of the picture take turns to pause.** The music pauses in one frame of six, and an effect that does the same has five frames that are too full and one that is empty. If 12 rows move, let 2 other rows pause in every frame: each row still moves in 5 of 6 frames, which is PAL's speed, and every frame has the same work. Neighboring rows are at most one step apart, which nobody sees in soft shapes. It doesn't suit sharp edges that cross the rows.
- **Ask what the display destroys.** If color RAM is rewritten in the middle of a row, every row has to be written again before the next picture, even when nothing moves. Skipping a frame then shows wrong colors although every trace looks right. Give pausing rows a short routine that only restores those bytes.
- **Count page crossings in unrolled table reads.** `LDA table+offset,Y` costs one cycle more when the low byte of the address plus Y passes 255. With offsets and index spread over the whole page that is half of all reads on average and nearly all at the worst moment. If the table repeats after 256 bytes and is stored twice, add a constant to the index and take it off all offsets: same data, fewer crossings. Pick the constant for each row by brute force and minimize the worst frame, not the average.
- **Stop straight-through code with an RTS** at the row that pauses, and a NOP there in all other frames. It's cheaper than calling each row.
- **Check when each row is needed, not only when the work ends.** The lowest row has until just before its own first line.
- **Enlarge a picture and put it beside PAL's** at the same step. Blocks in a dithered area are easy to miss in small pictures.

From a test on a real C64 with a 1702 monitor, where two scenes that looked perfect in VICE had a stripe at the right edge:

- **"Outside the picture" must mean outside the monitor's picture.** VICE's normal window is 384 pixels wide. A 6567 puts out about 418, and monitors show part of the rest. Columns that aren't calculated show up as a stripe or as garbage. Use `-VICIIborders 1` (`FULL=1` in `vice.sh`). The last 8 pixels at X 384-391 can be unfinished in the original too, because PAL never shows them: let them repeat their neighbor.
- **Save lines, not columns.** A picture a few lines shorter just looks smaller. A missing column looks broken.
- **Center the shortened picture.** Compare the borders above and below with PAL's. A picture built on forced bad lines moves only in steps of 8 lines, and the vertical scroll must not match any line between 48 and the new start.
- **Changing the height changes the text position below.** The row counter goes on counting inside such a picture, so other characters appear underneath. If they can't be cleared, give them the background color.
- **After moving a picture, check the handover** to the scenes before and after it, including the first frame, which often uses fixed values instead of the tables.
- **A result that's too good is a fault.** 79 pictures a second with 60 frames meant that tables were written twice.

From a window drawn with character fetches forced in the middle of the line, and an outline that is erased, moved and drawn in one frame:

- **The opcode after the `$D011` write is visible.** When a fetch is forced in the middle of a line, the chip can't read the first three characters. It takes `$FF` for the screen byte and the low digit of the byte on the CPU's bus for the color, which is the opcode of the next instruction. Many demos choose that opcode on purpose. Keep its low digit when you change the delay behind it (`LDX #` is `$A2`, color 2).
- **Don't start a delay with `JSR` near sprite fetches.** Writes still go through in the three cycles before the chip takes the bus, reads don't. The two pushes of a `JSR` can slip into that gap on some lines and not on others, depending on which sprites are on, and the delay comes out one or two cycles short. Use `JMP` in and out, or only reads there. The same goes for read-modify-write instructions.
- **Generated display code grows.** Two cycles per line are one `NOP` per line, times all lines, times all buffers. Look for the bytes first: move the interrupt code or tables away and start the generated code lower. Then update every table of operand offsets.
- **"Empty" memory can be an empty sprite.** Compare free areas with the sprite pointers of every screen in use before putting code there.
- **One cycle more without a byte more:** `STA abs` (4) becomes `STA abs,X` (5) where X is known to be 0.
- **Calculate movement ahead.** If erase, move and draw don't fit into the frame, the movement can often be worked out before the scene starts and copied while it runs. Only the steps that don't fit are needed. Then the live routine goes on from the saved state.

From two full-screen pictures with new colors every four lines, wiped in and out while the next parts load:

- **Rows that are still black needn't be displayed.** Start the per-line display code later during a wipe, in steps of whole text rows so that its position relative to the character fetches stays the same. That frees a large part of the frame for drawing and loading.
- **Let the work adapt.** Count one due step per music call. Before each small unit compare the raster line with the last line at which a unit may begin, and leave the rest for the next frame. Allow for character fetches and nested interrupts in that limit.
- **Catching up needs a limit too.** A state that only counts can receive dozens of due steps at once. Add them in one go instead of looping.
- **Vary the drive speed.** Runs of the same disk in VICE repeat the same loading times. `-drive8rpm 29700` to `30300` shifts them, and found an overrun that every ordinary run missed.
- **Changing an interrupt's position has a short frame.** Work begun at the old, late position has to end before the new, early one. Do nothing extra in that frame, and let the main program go on only afterwards.
- **Skipped music calls shorten the interrupt.** A timer interrupt that always fell into the music on PAL can now meet other code, for example code that has the I/O area switched off. A write to `$D021` then changes RAM. Wait past the timer interrupt before going on.
- **`INC $01` assumes a base value.** A loader may use `$36` instead of `$35`, and tables under the ROM then read as ROM. Set the value explicitly and restore it.
- **PAL code that finds its cycle with the help of sprite fetches** (compare `$D012` with itself, late cases caught by the fetch) misses on NTSC, because the fetch starts later in the line. Try the delays before the comparison one by one and look at the spread of the next write; a steady value usually exists.
- **Six cycles in two bytes:** `CMP (zp,X)` with a known X and a pointer to a harmless address. Only the flags change.
- **Same memory, different pictures** in repeated runs means timing, not data. Dump memory and take the picture in the same run to tell them apart.

## 25. Parts packed in the demo's own format

If every part is a separate packed file, write the unpacker offline (translate the routine, then compare with RAM), and a packer that looks for the shortest encoding. Originals were often packed with a faster, weaker search, so patched parts fit in their old sectors. Then nothing has to be patched at run time. Keep the packed file's end address: it often unpacks towards itself.

Parts are often loaded, still packed, while the scene before them runs. A patched part that packs larger can then overwrite running code. Note the lowest address each packed part may have, and let the build check it.

A part that unpacks onto itself needs its packed file's end moved up by as much as the part grew. When a part needs one more sector, take it from near by: a free sector at the other end of the disk can cost seconds. Repacking large neighbors tighter gives free sectors in the right place.

## 26. Checks and traps from long line-by-line scenes

**When is a scene done?** When the next one starts. Reaching a scene's last routine isn't enough: new code placed on the last byte of a table overwrote an "effect finished" flag, and the demo stopped one step later.

**Frames without a music call.** Skipping the movement step every sixth frame is right, but some of that step prepares values that the display uses up (a counter it decrements, colors it reads). Those parts must still run. Symptom: every sixth frame starts some cycles early or has wrong colors.

**A tune may exist twice.** Demos play a copy elsewhere while the next tune loads over the first. Search every part for the player's first bytes; each copy needs the wrapper and the scaled tables, with one shared skip counter.

**Side border with sprites.** NTSC sprite fetches begin one cycle earlier relative to the line start. If both extra cycles go before the `$D016` write, the border closes or the sprites break. Split them: one before, one after. An indexed store (`STA $CFFE,Y`) costs one cycle more than the absolute one at the same size.

**Scene start moved.** Setup that ran below the picture on PAL may now run above it. The vertical border then closes in the first frame and is never reopened, or a line-0 interrupt is missed. Run that interrupt's work once by hand at the changeover.

**Zoomers that change the row on every line** cost one full line of computing time per picture line. If the frame is too short, reduce the height and keep the width; NTSC lines are taller anyway. Then move whatever the scenes before and after hand over at the old edges, or the picture jumps.

**Order of work.** Decide position and height first and work out the picture afterwards. The deadline moves from the top of the frame to the start of the display.

**Memory that looks empty** (all `$00`, `$FF` or `$AA`) can be a texture. Look at the pointer tables before using it.

**Sprites left of 0.** There are 512 X positions on NTSC and 504 on PAL, and NTSC shows about 8 pixels more on each side.

**Delay chains by model.** With many different line lengths, write a small model of the CPU and display cycles, check it against a PAL trace, and let a script find the delays. Then compare exact steps pixel by pixel with PAL. Compare chip versions the same way, but by color mapping: their palettes differ.

**Judge picture differences by place, not by count.** 155 wrong pixels of 48,000 sounded like nothing, but all of them sat in one row of tiles and the user saw it at once. List differences by line, and compare every phase of the effect (all 16 floor positions), not samples.

**When delays between groups aren't enough.** A group of writes that spans several lines drifts by 2 cycles per line. Put pauses inside the group. Tuning one number at a time gets stuck, because a pause and the next delay must change together; dynamic programming over (instruction, time) finds the exact best. Aim for zero misplaced writes, not a low score.

**Never earlier than PAL.** On the visible part of a line, a mode or color change one or two cycles late often stays hidden; one cycle early shows. Writes in the border have more freedom, and may even move to the end of the line before.

**Shared subroutines with different needs per caller.** Make variants with one or two more NOPs. They pack badly but can be generated at the scene's start from the original and a small table. If the code changes its own operands, each variant needs those stores too. Code can travel in screen rows that are empty anyway and be moved to free memory at the start. VICE's `mmzap` and `mmsh` show which memory a scene really leaves alone.

**After speeding code up, check the flags.** Replacing `LDA (zp),Y` by an `ADC`-computed index cleared a carry that an `SBC` far below relied on. And check every frame of the scene for skips: extra stores can make just the two slowest frames late. A busy-wait for a raster line is the first place to put work.


## 27. Sprite walls, line stretching and full-border effects

Zoomers and pictures made of eight sprites over the whole screen, borders open, with `$D016` and `$D017` written on every line.

**How many cycles to add per line: measure, don't assume two.** With sprite fetches in the line the CPU resumes at a cycle the chip decides, and on 65-cycle chips that is one cycle earlier relative to the line's end. One loop needed +1 in every line (+2 put the `$D016` write on cycle 57 and the side border stayed shut), another in the same demo needed +2. A line that is one cycle wrong may still look steady, because the fetch locks it. Compare the write cycles with PAL's: `$D016` on 56 on both.

**The write that ends sprite stretching** (`$D017` back to 0) must come after cycle 15. At 14 the sprites run out one line later. If the loop is full, move the pad cycles from before the stretch to behind it instead of adding more.

**Same-size padding when X is `$FF`** (common there, for `STX $D016`): `STA zp` → `STA zp+1,X`, `LDA`/`ADC zp` likewise, `STA abs` → `STA abs-$FF,X`. One cycle more, same bytes, same effect. With X = 0, `STA abs,X`. A generator can patch a whole unrolled loop that way; have it check that every line got exactly one.

**One bad first frame can last forever.** With the display bit off (`$D011` bit 4 clear) nothing reopens a border that closed once. The setup took until line 32, the first sprites start at 28, so the first frame ran short and wrote the border-opening value on the wrong line: black for the whole scene, though every later frame was perfect. Do the setup in the lower border of the frame before, and trace the first frame on its own.

**Fewer lines, same picture.** 33 rows of 8 lines became 27. An effect that calculates from the top left corner must start further in, or the center moves: add half the missing rows to the start vector, once per frame. A picture drawn row by row by the scene's own generator can be cropped the same way (64 rows to 58, 3 off the top).

**Bars and edges that leave the screen** at the bottom reach lines 256–262 and then the next frame's line 0. Keep bit 8 separately, and start the frame handler low enough that it can't meet the edge.

**The left bar's gap.** Two sprites side by side across the left edge leave 8 pixels between them on NTSC (512 X values instead of 504). If both have the same color, move the outer one 8 to the right for good; before the wrap they simply overlap.

**Text in lines NTSC lacks.** A message in the upper border (line 21) and below the picture (line 264) had no place at all. The lower border has about 12 lines before the frame ends and about 10 after: sprites at Y 252 run across the frame's end without trouble. Two words that stood above and below went side by side there. Set pointers, Y and `$D015` before cycle 55 of that line.

**Recorded music** (register values stored per frame, to save time): scale the frequency streams like a note table and leave out one frame in six as usual.

**The skip counter can be overwritten** when later parts load graphics over the old player. Look at the memory map of all remaining parts; give the next tune its own counter, and change every scene that reads it at the same moment.

**Count every music call over the whole program,** with one trace of the player's address, and list gaps of about two frames. It takes a minute and finds dropped frames that pictures of single scenes miss: a short connecting routine between two finished scenes lost 10 frames in 1.3 s, because it set the line-0 interrupt after the music, and long calls ran past the frame's end. Move that interrupt to a line in the blanking (16), or set it before the call. A change of interrupt chains can lose one call as well; make it by hand.

## 28. Big sprite objects over the whole frame, and programs that start on another disk

**Start where the authors meant you to start.** Multi-disk releases can have an extra disk that boots first, asks for disk 1 and then runs scenes that a direct start of disk 1 never shows. Read every directory, start every program, and follow a "please insert" message to its end before you list the scenes. `ntsc_check.py` says when a program seems to be waiting for a disk; give it the next one with `--disk side1.d64@100` (seconds, some after the prompt appears: a change while the program still loads breaks the load). Without that a clean report covers only the part before the prompt. In a VICE monitor file, a trace point on the loader's wait routine with `command N "attach \"/full/path/next.d64\" 8 ; disable N"` does the change.

**Every way of starting is a test of its own.** The extra disk leaves other values in memory, another loader state and another frame phase than a direct start. Five intermediate versions of one side ran well alone and crashed when started from the extra disk. Run each version to the end by every route, and test the change to the next disk with the disks the user will really combine.

**Sprite objects with rows above and below the picture.** PAL code sets up rows for the top of the frame on lines 288-311. NTSC goes from 262 to 0, and its lower border is visible until about line 12, so:

- Sprites off and the setup of the next frame move to about lines 13-20. When the object is near the top, both can be earlier (6 and 10), as nothing shows in the lower border then. Don't clear `$D010` before the lower border is over, or the right-hand sprites jump to the left.
- A row at line 263 + n has sprite Y = n, not 7 + n.
- Y 0-6 also matches lines 256-262. A row that should begin on line 263 + n must get its Y after line 256 + n, or it appears 7 lines too early. It looks like a small kink in the last lines and moves with the object.
- Build the interrupt list for the next frame before the music call, and make it valid with a single write at the end. Count the lines to spare.

**Work done "every third frame"** may take 2.2 PAL frames but 2.6 NTSC frames. The effect still runs, but what's left for the main program is halved: here a picture faded in before it was unpacked. Do it every fourth frame with larger steps.

**Pictures of the lower border:** take them when the next frame's setup starts. Taken while the border is being drawn, they join two frames and show faults that aren't there.

## 29. Stretched pictures: a scroll write before instead of after the VIC claims the line

Pictures stretched by choosing the badlines with `$D011` may write it twice for one row. On PAL the CPU is stopped in between, so the second write lands around cycle 57. With 65-cycle lines the same code can reach the write at cycle 12, before the VIC takes the bus: the badline is canceled, and everything below shows wrong memory. It depends on interrupt jitter, so only some frames are torn, in changing rows, while all registers have the right values on the right lines.

Tabulate the cycle of the second write against the cycle of the first on both machines. PAL has one cluster, NTSC two. Two cycles (`NOP`) before the second write bring them together again.

**Is a torn picture real?** Take it from the monitor at a line below the picture, not at VICE's exit: `trace exec ADDR`, `ignore N COUNT` (COUNT in hex), `command N "screenshot \"FILE\" 2 ; delete N"`. Without the `delete`, every later hit overwrites the file.

## 30. Plasmas: a calculation that no longer fits, made exact with one packed lookup

Unrolled plasmas often add two sine tables for every column and turn the results into one character: four sums, four lookups, about 100 cycles a character. Behind a 200-line picture PAL leaves about 7000 cycles, NTSC about 3800, with music.

Before halving the frame rate, look at what the lookups need. Neighbor columns of a smooth table differ by -1, 0 or 1, so a character is fixed by the first column's sum, its parity and three small steps. Sums stay sums when packed: with `P[k] = w0*d(k) + w1*d(k+1) + w2*d(k+2) + w3*(t[k] & 1)`, `d(k) = t[k+1] - t[k]`, one addition `PX[x] + PY[y]` names every combination, if the weights (mod 256, found by trying random ones) keep different results apart. Then: `character = T0[first sum] + TD[packed sum]`, about 42 cycles. The packed tables are built at the start, in the place of the column tables that aren't needed any more.

- Get the target from the original code in a small 6502 simulator, for every position, and demand zero differences. A version that was "95% right" looked jagged at once; the remaining error had a cause (the original adds with the carry set), not noise.
- Clear entries of the new table that end up at `$3FFF`, `$7FFF`, ...: an opened border shows that byte while the scene before still runs. Choose weights that leave it unused.

**Double-line code** (two lines in one unrolled block of 126 cycles): one `NOP NOP` for the pair is enough if the picture's writes on the second line have room; compare each write's distance from the *end* of the line with PAL's.

**Compares with an exact line** at the end of a moving box (`LDA $D012`, `CMP #$FA`, `BNE`): with other line lengths the code may arrive a line early or late, and an interrupt is lost. Compare with `BCC`.

**Moving sprites off to the left**: code that subtracts 8 more for negative X (PAL counts to $1F7) leaves an 8-pixel sliver of the box at the far left on NTSC. `SBC #$07` with the carry clear becomes `SBC #$FF`: same size, nothing subtracted.

## 31. Pictures made of rows, one interrupt per row, and work that only just misses

A zooming picture whose rows are chosen by an interrupt each (force a badline with `$D011`, set `$D018` and the bank) is set by raster lines, so it needs hardly any cycle work: the line timer (`$3E` to `$40`), the loop that starts it, and the constant that turns the timer into a delay. Trace that value on both machines; the earliest interrupt must give the same number.

**Draw first, music last.** If music plus drawing end a few lines into the next picture, swap them. The drawing gets the free lines, and the music may run on under the row interrupts, because nothing on the screen depends on it. Read the music's skip counter *before* the drawing and keep it in a flag for the frame.

**Short handlers that play music and then aim at line 0** (or wait for line 256) between scenes: a long call ends after line 262, line 0 has gone by, and a frame with its music call is lost. Single pictures never show it. Aim at line 14 or so instead, or drop the wait.

**A packed part that loads at the top of memory** can't have its end moved when the part grows: it would wrap past $FFFF. Keep the end and let the start move.

## 32. Faults that show only in some runs

A scene's first cycle depends on when its load ended. Run every scene with the drive at several speeds (`-drive8rpm 29700`, `30000`, `30100`, `30200`, `30300`) and on both 65-cycle chips. One plain run proves little: the first two faults here passed it.

**Double interrupt with too few `NOP`s.** The first interrupt sets up a second one for the next line and waits in a row of `NOP`s that ends in `JMP *`. The code after it can remove one cycle of jitter, the 2-cycle `NOP`'s. With 65-cycle lines the second interrupt comes two cycles later and may hit the 3-cycle `JMP`: a third delay, one cycle off now and then, and a timer started there is wrong for the whole scene. Search for `EA EA ... 4C` pointing at itself and add two `NOP`s. To check, count the entry cycles of the second interrupt over many starts: exactly two neighbors.

**Next tune or part started by music position, not by "loaded".** NTSC loads later relative to the music. Measure the time from the last byte written to the first call, on both machines and at several drive speeds. If it is short, let the change wait for a byte that is written last.

**Slide values.** Log the operand of every self-modified `BPL`: the smallest must be 0 and never $FF or $FE.

## 33. Work that no longer fits: prepare frames ahead

If the main program only waits while the interrupt calculates and draws, turn it around: the main program calculates coming frames into a small ring (four entries), the interrupt takes the next one and only draws. Long and short frames even out. When nothing is ready, keep the old picture and note a debt; pay it back in the next frame that has no music call, where the picture would stand still anyway. Count drawn, paused and caught-up frames over the whole scene and compare the total with PAL's.

**Zoomers** that add a step per pixel: per byte only the start fraction decides which pixels carry. A table "start fraction -> carries" for the frame's step has few breakpoints and is quick to fill; the position then moves on by a whole byte's step.

Give the prepared values zero page of their own, and check that no interrupt or loader uses it.

## 34. Moving code: addresses that don't look like addresses

- `LDA #$5E`, `STA code+1`: a table's low byte as a plain number. After moving code, list every immediate that is stored into an operand or a vector and decide for each whether it is a number or an address.
- Vectors switched by their low byte only: both routines must stay in one page. Let the assembler check it, and tables indexed by a self-modified low byte too.
- An insertion in front of an instruction whose operand is self-modified must go before the label.

## 35. Boxes with sprites at the picture's edges

NTSC shows other X positions than PAL, and a sprite placed "just wide enough" leaves a strip. List the color spans of one line from pictures and compute each sprite's span from its registers; don't guess. Sprites left of the screen: 512 positions per line instead of 504. The 6567R8's picture runs from about X=489 to 396; an emulator may show a few pixels more, which aren't worth work. Typical causes: "minus 56" is 48 + 8 because X wraps at 504, so it becomes 48; a filler sprite beyond PAL's right edge whose color mode was never right, because nobody saw it. A clamp and the pattern chosen for it belong together: change one, and the gap moves to the sprite's other end. To check, list every place where two colors meet without the outline between them, in every frame and in every column.

A line drawn at raster line 263 or later never comes: limit moving lower edges to about line 260.

## 36. Music that overlaps itself

The interrupt that calls the music allows further interrupts, and the next one draws the whole picture. PAL has 49 more lines between pictures, so the player is done by then. On NTSC it's cut off after one voice, waits for the rest of the frame, and may be **called again before it has finished**. The player isn't built for that: a wrong note, then a tune whose voices no longer fit together, long after the scene that caused it. The music never stops, and counting its calls shows nothing.

- Find it with `scripts/sidcmp.py`: calls with few writes, long calls, and registers that differ from PAL from one call on.
- Fix it by making room. A full-height box or border effect may begin later: lines 13-40 aren't shown on NTSC. Work that needn't come first (moving sprites) can start after the music instead of at line 0.
- Milder: calls interrupted between two writes to one voice. Half a new pitch for a millisecond, dozens of times a minute, sounds rough. PAL's count should be the target.

## 37. Pauses and double buffers

If motion stands still in frames without music, every step that belongs to a **neighboring** frame needs a look. Color RAM can't be double-buffered, so a scroller moves it in the last frame before the buffers change. If the pause falls between the two, the colors are a frame early: one broken picture, only when pause and buffer change meet (every 96 frames for 1 in 6 and 1 in 16). Do that step in the pause frame instead.

Pictures taken now and then miss such frames. Capture **every** frame of a scene once and list those that differ from the one before by more than the motion explains.

## 38. Frames that take longer than NTSC has: a job that can be interrupted

Where drawing one picture takes 17,000-19,000 cycles, shortening rarely gets there. Let the frame interrupt start the drawing as a job that later interrupts may break into, change buffers in the interrupt when the job says "ready", and keep a small queue of prepared steps. When it falls behind, take a step **without drawing it**: pictures get fewer, the speed and the match with the music stay.

- **No `SEI` in the job**, not even for a few instructions, if the first line is stabilized with a double interrupt: the first one waits in `JMP *` for the second, which never comes. Clear the "busy" flag first, then look at the condition once more; that closes the gap without `SEI`.
- Registers: a routine called in between (scroller, music) may have changed what the code after it relies on.
- Set-up code that waits for a line may run through line 0 on NTSC and lose a frame.

## 39. Values kept inside code

Other parts may use a byte inside the moved code by its absolute address: `SAX $0AD8` stored a pointer into an instruction. Search the whole memory image for addresses inside the moved range, all store opcodes included, undocumented ones too. Code that patches an **opcode** needs a label of its own; an insertion before it takes the patch otherwise.

"Zeros at the end" isn't free memory: a table may simply contain them. Trace loads and stores over the range on PAL for the whole scene before using it.

## 40. A gray block at the left of a character row

8 to 24 light gray pixels (color 15) at the start of a row, sometimes only in some frames: the `$D011` write that forces the row's badline comes after the chip has begun to fetch. It must be done before cycle 12. Compute the value after the write for the next row, not before it.

## 41. Exact music positions

`CMP #position / BNE wait` works as long as a scene is never late. NTSC loads and draws slower, the position has passed, and the demo waits forever or never changes its tune. Use "reached or passed" (16-bit compare), and where a scene can come late, measure how late and catch up (38). Look also for a second, small player that bridges a change of tune, and for a tune loaded over the first: each needs its own speed and pitch correction.

## 42. Generated code: calculate ahead

Dot and vector effects often generate unrolled code: one routine calculates and writes addresses into a second one that draws. PAL uses two sets (one shown, one in work) and may need 97% of its frame. NTSC can't do that every frame, but five pictures in six frames is the music's speed, and that often fits **if the work may spread over the frame's end**:

- A third set: shown, ready, in work. The main program calculates whenever a set is free; the interrupt below the picture erases the old one and draws the next. A counter of pictures due goes up in every frame with a music call.
- Memory for it: look at which tables each figure really uses, below the I/O chips as well, and split unrolled code with a `JMP` where it doesn't fit in one piece.
- Let the calculation store the bit masks into the drawing code (`LDA #mask` instead of `LDA table`): work moves from the short time below the picture to the long rest.
- Compare bitmaps in memory with PAL at the n-th picture, not screenshots. Drawing that ends after the picture has begun: compare a frame with drawing to the frame after it without.

## 43. Sprite rows across the frame's end

A big object made of sprite rows, with an interrupt per row, counts with 312 lines in many places: "minus 200" (a line above the picture as an 8-bit Y), "+242" (a step over the end), first interrupt in line 304. Changing constants isn't enough, rebuild the list:

- Work in lines counted on from the frame's start; convert last. Line 263 + n is line n of the next frame, and **263 itself doesn't exist**: it is line 0.
- Y 0-6 matches in line 256-262, too. For a row that starts in line 0-6 of the next frame, write Y after that line has passed.
- Rows above the picture: leave out those that would show in lines 0-12, which are the bottom of the NTSC picture.
- No row interrupt close to the border's line 247-251.
- Count the rows from the sprite data or a PAL picture, not from the list's loop: the first rows are often set up outside it. Compare height and pixel count with PAL; a check for gaps and jumps doesn't notice a missing end.
- Test every vertical position the path has. One bad position crashes, and samples miss it.

## 44. The next interrupt is set after the music

An interrupt near line 250 calls the music and then sets line 0 as the next one. PAL has 62 lines for that, NTSC 13. A long music call is late, the match is missed, and a whole frame is lost: in one case the music ran at about half speed, in the last picture of a demo. Set the next line before the call, or use one that is late enough (14-40).

The music comparison doesn't show it, since every call that comes is right. Look at the **distance between calls** over a long run as well (more than one frame, call after call), above all in a last scene that never ends.

## 45. Which way when the work doesn't fit

NTSC has 2561 cycles less per frame, and all of them are missing in the border, where demos calculate. Measure first: cycles of work, cycles between the end of the picture and the deadline, and the deadline itself (often not the top of the picture, but the first row that needs the result). Then take the first line that applies. The order goes from "nobody can see it" to "visible".

| Situation | Way | More in |
|---|---|---|
| Misses by a few lines | Music last instead of first, start the interrupt on 14-40, decide the position first and draw after it | 31, 44, 26 |
| Table reads all over the page, repeated sums | Fewer page crossings; one packed lookup instead of several; a table instead of a division | 24, 30 |
| The work comes in peaks (one frame long, the next short) | Prepare frames ahead in a small ring | 33 |
| Fits in 6 frames, not in each one | Spread the free sixth frame: different parts pause in turn; or let the work run on across the frame's end | 24, 42 |
| Longer than a frame, result in its own buffer | Background job with a "due" counter; show it when it's ready | 24, 38, 46 |
| Longer than a frame, result written into the display code | A second copy of the code, a third if calculating is separate from drawing | 24, 42 |
| Movement can be known beforehand | Calculate the steps before the scene starts, copy them while it runs | 24 |
| Still too much | Picture some lines less tall, centered again. Never fewer columns | 24 |
| Last resort | Fewer new pictures a second, at the right speed. Under about 40 a second it shows | 38 |

- The loader and unpacker live on what is left over. After every such change compare the scene's length and the end of each load with PAL.
- With a background job, whatever the interrupts and the job both use must be separate: zero page, `$01`, self-modified operands.
- Memory for second copies: unused rows of screens, RAM under the I/O chips, tables the current figure doesn't need, code of the setup that has already run.

## 46. Ready-made routines

`assets/recipes.asm` holds routines that solved the same problem in several scenes. `tests/recipes.py` runs them, with interrupts at random moments.

| Routine | For |
|---|---|
| `frame` | Order in the frame interrupt: next line first, look at the music counter, music, movement only if there was music, long work last with interrupts allowed |
| `music` | Player at PAL speed: five calls in six frames. The counter also tells the scenes when to stand still |
| `work` | A job longer than a frame, without `SEI`, that neither runs twice at once nor loses a step |
| `wrap` | A line counted on past the frame's end, turned into a real NTSC line |
| `reached` | "Music position reached or passed" instead of "equal" |
| `even` | Player at PAL speed, evenly spaced, from a timer that shares the interrupt with the raster (section 51) |

- `count` must start as 5, `due` and `busy` as 0, before the first interrupt. A zero-page variable that nobody sets is the kind of fault that shows only on a real machine (section 8).
- If several parts bring their own tune, all wrappers share **one** counter, at an address no later part overwrites.
- `work`: the job must cope with several due steps (catch up on movement, then draw once) or be quick enough on average. Otherwise "due" grows for the whole scene.
- A 16-bit position that an interrupt counts up can change between two reads. Read the high byte again and repeat if it differs.
- For the music, one version is enough for a whole demo: patch the player's first three bytes to `JMP music` and put the displaced instructions in front of the jump back.

## 47. Main program too slow: state changes while it draws

**Shape.** The interrupt hands the main program a job every second frame (`INC flag`) and shows the finished picture at the next change. If the flag is still set, it skips the picture change, but goes on and computes the next position. The main program reads that position again later in the same job and draws half of each.

**Symptom.** One garbled picture now and then, in bursts while something else needs time, typically speech or samples. Everything else looks perfect, so a few screenshots easily miss it.

**Find it.** `ntsc_check.py` lists "Code that runs only on NTSC". In one demo that was a single line, `INC $3D`, in the branch for being too late. Trace it: every hit is a garbled picture. Then measure from handing over the job to its end, and compare with the time to the next change.

**Fix.** Music and movement have to leave out one frame in six anyway (section 19). Take that frame exactly when the job isn't finished at the picture change:

- Count +1 per frame and -6 per frame left out. Leave one out when the count reaches 6, or at once when the job is late. The count may go negative; the average stays right.
- A frame left out must stop *everything* that belongs to the show: position, counters, music, scroller. The next change then finds a finished picture, always.
- Regular ones go to the half-step where nothing changes on screen. During heavy stretches save them up for late jobs.
- A second interrupt that steps something by the parity of the same counter would step twice: let it look at a "left out" flag.

**Prove it.** Both machines now run the same steps, so step N must give the same picture as PAL's step N, pixel for pixel. Compare *all* steps of the critical stretches by script. This found garbage in one of 13 head positions, which came from the fix itself.

## 48. Speech from a timer interrupt

**Shape.** An NMI every 126 cycles, exactly two PAL lines, writes `$D418`. The start line is chosen so that it never meets a badline. A buffer page is refilled once per frame with 156 samples.

**On NTSC** four things go wrong: the samples wander over badlines (rough sound), about 131 are played but 156 delivered (the buffer is overwritten before it is played), the phrase ends by frame count and is cut short, and the interrupts take time from everything else.

**Fix.**
- Timer 129 (130 cycles, two NTSC lines; pitch within 1%).
- 263 is odd, so the samples would change between even and odd lines from frame to frame. Give the timer one interval of a single line per frame, in the lower border: write 64 just before it runs out, 129 just after. That makes exactly 132 samples per frame, always on the good lines.
- Deliver 132 per frame, multiply the phrase length in frames by 156/132, and choose the lead so that it stays between 0 and 256 minus one delivery.
- The start line must fit the parity: check the line numbers of the sample writes in a log.

**Trap.** The second write has to come clearly after the timer ran out. A cycle too early in some frames, and the short interval is missing there. No picture shows it. Count samples per frame: the number must be the same in every frame.

## 49. One file for PAL and NTSC

If the patches are applied in memory after unpacking, keeping PAL costs a dozen bytes: read the last raster line there, and on PAL jump to the start without patching.

```
w0	lda $d012	; ends with the low byte of the last line: $37 on PAL, $05 or $06 on NTSC
w1	cmp $d012
	beq w1
	bmi w0
	cmp #$20	; carry set: PAL
```

- Interrupts off, and no tables that the program expects untouched. Prove it: same order and spacing of the main events, and the same 64K of RAM later on.
- To hook a packed single file: append the patch code behind the packed data, let the depacker's starter copy it to a page the depacker leaves alone (`$0400`), and change the depacker's last `JMP`.
- Before using a gap between two blocks of code, check whether the VIC looks there. The eight bytes at the start of a character set are the empty character: code there shows up as dashes all over the black areas.
- Search the program for writes into the places you patch. One demo swaps the target of a `JSR` for a while; after that call was moved, the program crashed a minute later.

## 50. It works, but not as smoothly

A fix can pass every check for hangs, crashes and torn pictures, and still look worse than PAL. A viewer notices; the fixer, happy that it runs, often doesn't. Three cases from a demo that was thought finished:

- **A busy guard halves the movement.** The guard leaves out the work when the last job isn't done. If the job is always slightly too long, that is every second frame: the slide took the same time, in half as many steps twice as large. A guard is meant for the odd late frame. Count how often it triggers.
- **Scaled-down scrolling.** Speeds scaled by 7/16 because fewer steps fit in a frame: rows moved at 38 pixels per second instead of 75.
- **A line that flashes.** In the first frame of every such pair one line of the picture was wrong, one line higher at each step. No still picture shows that it flickers.

**Find it.** `ntsc_check.py` reports "Moves only in every second frame" and "Scene lasts longer than on PAL" (only for code that has the same address on both; moved code isn't compared). `motion.py` measures the picture itself: steps per frame, pixels per second, and lines that look different for a single frame. Run it on PAL and NTSC for every scene where something slides or scrolls. Things that bob up and down give a few single hits on their own; compare with PAL.

**What helps.** Let each step cover the missing distance (twice as far, or 1 and 2 alternating). Draw part of the picture in each frame, so that something always moves. Work ahead: compute steps in a calm stretch and only show them later. Unroll or shorten the copy that costs most. If nothing fits, choose deliberately between slower and coarser, and list it as a known difference instead of leaving it for others to find.

## 51. Music calls must be evenly spaced

**Symptom.** Pitch and speed are right, every call matches PAL, and it still sounds "a little warbly, like through a fan". Leaving out every sixth call spaces the calls 17, 17, 17, 17, 33 ms (PAL: always 20): a flutter ten times a second, heard most in chords and fast arpeggios. A user noticed it in one demo and was content with the same method in several others, so listen, or let the user listen.

**Find it.** `gaps.py` prints the spacing. `ntsc_check.py` reports "Music calls are unevenly spaced". `sidcmp.py` can't see it: it compares what the calls do, not when.

**Fix.** CIA 1 timer B, latch 20513 (`even` in `assets/recipes.asm`): exactly five calls in six frames, so the picture can still rest in every sixth.

- One entry at `$FFFE` for both interrupts. It asks `$D019`; the raster handler sits in a zero-page vector, and every place that changed `$FFFE` changes that one instead.
- The timer branch acknowledges, does `CLI`, then plays. Raster interrupts may break in, but not between the two halves of a pitch: `PHP / SEI ... PLP` around those two stores.
- Switch the timer off (`$7F` to `$DC0D`, then read it) before the next part or the loader takes over.
- **Scenes that watch the beat:** the timer sometimes gives two beats or none within one step of the picture. If events look for an exact beat, count a beat of your own in the picture's steps.
- Where a chain of row interrupts exists already, it can call the player instead: a fixed number of rows later in each of five frames (19-21 ms).

## 52. The frame that stands still

With 50 steps in 60 frames, every sixth frame repeats the picture. "Do nothing" isn't enough:

- **Multiplexed sprites** must be set up again, or the lower ones vanish for a frame, ten times a second. No single screenshot shows it well.
- **Double-buffered tables** must not be flipped when nothing new was calculated: that shows the previous step again.
- **Anything reused lower on the screen** may be changed only after its last use in that frame. A snowman's hat shared two sprites with the lights on his belly, and was set before the last lights were drawn: the hat stood at his feet in 84 of 2430 frames.
- Interrupt handlers that both move and draw need two paths. Look at each `INC` in them.
- The same frame is the place to catch up a late step. Pay back at most what is owed, or the scene gets ahead of the music.

## 53. The frame is nearly full: calculate the next step early

In a scene that uses 155 of PAL's 156 units, moving the drawing about didn't help. What did: everything that only calculates (events, physics, the line table) runs right after the previous drawing, not at the start of the step. When the interrupt says "go", only drawing is left. Decorations (falling snow) fill whatever time remains and may leave out steps.

When a patch adds a test in front of a routine, check which registers that routine expects. A raster check that used X destroyed the shape number the drawing took from X: the lower third was wrong in 95% of all frames, and timing measurements looked perfect.

## 54. Effects that leave out steps on purpose

A main loop with "steps since last time" (`dt`) runs at whatever rate it manages: a plasma that takes 1.6 PAL frames is made for that rate. Making up every step on NTSC turns out *faster* than PAL and looks hectic. Count updates per step on both machines, part by part.

**Fix.** Time each pass with a free CIA timer, divide by a PAL frame (19656 cycles) and count it as that many steps. Keep waits for the beam out of the measurement, or they count as work.

**A counter that restarts when it is used drifts.** `if now - last >= 2: last = now` loses the remainder at every late step. A credits scroller fell 24 pixels behind and would have stopped with the text in the wrong place. Use `last = last + 2`.

## 55. More than one copy: note tables and loaders

- A demo written over months can hold several players, each with its own note table. Correct them all, and compare each scene's music with PAL separately.
- A fast loader may patch itself for NTSC, but only the copy it installs. Copies loaded later, or kept for the restart, stay PAL: the first scenes load, a later one doesn't. `ntsc_check.py` reports "A copy of the disk loader is not ready for NTSC".

## 56. Every frame against PAL

The strongest check there is, once a fix keeps PAL's steps: each NTSC frame must equal some PAL frame. `everyframe.py` takes every displayed frame on both and compares them.

```bash
scripts/everyframe.py cap c64  ORIGINAL.d64 pal.zip  START FRAME 2000 --after 427
scripts/everyframe.py cap ntsc FIXED.d64    ntsc.zip START FRAME 2400 --after 449
scripts/everyframe.py cmp pal.zip ntsc.zip --step 12          # zero-page address of the step counter
```

It was written after a user reported a shimmering snowman that had passed timing measurements and a look at single pictures. On that disk 0.3% of the frames equaled PAL, after the rework 96%.

- `START` must be the scene's own code: the same address may run earlier in another part (`--after`).
- If the picture sits a line or two higher on one machine, the tool finds that and corrects for it.
- Snow drawn over the object: `--ignore` its colors. A dither pattern that can start in two phases on PAL too: a second PAL recording with `--poke`.
- **PAL isn't perfect.** Before calling a torn row a fault, count how often PAL has it. A scroller was torn in 11% of PAL's frames and in 1% of the fixed version's. Comparing a recording with itself always gives 100% and proves nothing.
- Effects of section 54 can't be checked this way. Leave them out with `--box` and check that everything around them is equal.
- Look at the listed frames (`pic`) before trusting the percentage, in both directions.

## 57. When the source is available

One source, two disks: a build switch (`NTSC=1`) with `!if` around the changes. That is less work than one disk for both, leaves PAL's timing untouched, and the author can take it over.

- After every change build PAL as well and compare its checksum with the one from before you started. It must be identical, always.
- Build the untouched source first. It may already differ from the published disk (other tools, rounding in picture scripts); find out what differs before you change anything.
- Tables made by scripts (notes, raster lines, speeds) need the switch too.
- Let the assembler check every memory limit. PAL code is often full to the byte, and an insertion can also be overwritten at run time.
- Check for private paths in changed build scripts before offering the changes.

## 58. Games: 50 steps in 60 frames

Demos may run a little fast. A game may not: gravity, enemies and timers all follow the steps, so at 60 a second it is a harder game. `ntsc_check.py` reports "The game runs 20% too fast", from how often the program reads the joystick.

**Find the wait.** Most games have one place where the main program waits for a frame counter that the interrupt raises. Let NTSC raise it in five frames of six and everything behind it runs at PAL speed. Leave the interrupts themselves alone; they draw.

Two things PAL gave for free must be put back:

- **Late steps must catch up.** A step that takes longer than a frame costs one frame on PAL. If the main program only asks "has the counter changed?", two changes during a long step count as one, and NTSC's shorter frames make that happen more often. Compare with the count already used, and go on at once while steps are owed. Cap the debt, or the game races after a load.
- **Each step must still wait for the picture to end.** On PAL the counter moves in the last interrupt, and the step begins there. That interrupt isn't equally low on every screen. In one game it was line 250 on all screens but the level card, where it was line 202, above the ground that scrolls. Steps then moved the ground while it was being drawn: 74 torn frames in 12 seconds, and the user saw it at once. After the counter says go, also wait for line 251:

```
w	lda $d012
	cmp #200
	bcc go		; already in the upper part of the next frame: the step is late, don't lose more
	cmp #251
	bcc w
go
```

Lines 256-262 read as 0-6 and count as "go", which is right.

**Compare play with play.** Event times (explosion, landing, level end) should agree with PAL within a few hundredths of a second. Two runs never press at the same moment, so things that depend on that, such as the position of the stars, differ without being wrong: judge the rest with `--box`.

**Cartridges and big games load a tune per screen.** If there is no room for corrected copies, convert the note table in memory right after each load. Do the conversion once per load, not once per program, and look for a second loader: in one game the map had its own.

## 59. A press can come at any moment

A screen that ends by a button press ends anywhere in the frame. Three instructions that are harmless nearly always can fail in the rest:

```
	jsr sprites_off
	jsr silence
	sei		; too late: an interrupt above may have switched the sprites on again
```

The leftover sprite stood on the next screen in 1 of 24 tries on NTSC `newntsc`, and never in 24 on PAL. The fault was in the original all along; PAL's rhythm hides it.

**Fix.** Same bytes in another order: `SEI` first. Search for every copy of the sequence (this game had four, one per ROM bank).

**Find it.** Leave each screen at 20 to 40 different moments and check what should be off (`$D015`, the SID's volume, the interrupt vector) in the next one. Do it within one run: enter the screen, press, check, go back, and wait an uneven time (1.37 frames more each round) before the next press: many short VICE runs are slow, and can crash VICE. Take the same number of tries on PAL, or you can't tell whose fault it is.
