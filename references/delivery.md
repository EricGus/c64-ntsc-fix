# Getting patches into memory

## Choose the simplest that works

1. **Single program:** unpack it, patch the bytes, save. Or keep the packed file and patch between unpacking and the start.
2. **Few parts, each ending in a `JMP` to the next:** redirect that jump to a patcher that fixes the next part and jumps on. Every link needs memory that survives until then.
3. **Trackmo with many loads:** hook the loader's entry points and count calls. After call N, apply the table entries for N. The count doesn't depend on speed, so the PAL call list applies to NTSC as well. Prefer this from the beginning if there are more than about four parts to patch.
4. **Larger fixes (tables, relocators, new routines):** put them in unused bytes of the program's own files, repacked in the loader's format, so they arrive with the part they fix.

A table entry can be as small as `load, lo, hi, length, bytes`. A length of 0 works as "continue at this address", so the table can be spread over small gaps. Write helpers before the hooks that call them.

## Recipe: single packed file

Keeps the packed data as it is, needs no repacking, and leaves PAL alone. Worked first time on an Exomizer file (+244 bytes).

1. Unpack by running: dump RAM at the program's start or in its IRQ. Find the unpacker's exit, for Exomizer near the end of the file: `C6 01 58 4C lo hi` (`DEC $01 / CLI / JMP start`). It gets copied to the stack page, so change the operand in the file.
2. Find a spot at the start of the unpacker, before it copies itself, and replace 3 bytes with `JMP install`. `install`, appended to the file, copies the patcher to memory the unpacker doesn't write, repeats the replaced instructions and jumps back. Mind registers that are in use: Exomizer copies with X = SP, so a `JMP` is safe and a changed stack isn't. The screen at `$0400` is a good place while the display is off.
   If the patcher or its table lies in `$0200`-`$03FF`, change the `CLI` before that `JMP` into a `NOP`. Otherwise a pending keyboard interrupt runs first and overwrites KERNAL variables there (`$028D` for one), which corrupts a patch.
3. The unpacker's exit now goes to the patcher: `SEI`, find the last raster line, apply the changes if it's below 312 lines, `JMP start`.
4. In the assembler source, use `!pseudopc` blocks per patch and stop with an error if a block's size differs from the bytes it replaces.
5. Check with dumps: on NTSC only the intended bytes differ from the original, on PAL none.

New routines need memory that stays free while the program runs. The stack page below the lowest SP is often free: trace stores and loads over the range on both systems for a full loop.

## Keep PAL the same

- Detect the machine once at boot (last raster line: `$37` PAL, `$06` 6567R8, `$05` 6567R56A) and install nothing unless it's the supported NTSC.
- Detection in 15 bytes, tested in VICE on five models. It leaves 3 (PAL), 2 (6567R8/8562) or 1 (6567R56A) in A; run it with interrupts off: `w: LDA $D012 / x: CMP $D012 / BEQ x / BMI w / AND #3`.
- Don't rely on `$02A6` (1 = PAL). Only the KERNAL's start sets it, and an unpacker or loader may have overwritten it.
- The Argentine Drean C64 (PAL-N, VICE `drean`) counts as PAL here: 312 lines, but of 65 cycles. It needs the line padding of NTSC and none of the frame changes. To tell it apart, time a frame with a CIA timer.
- Bytes changed on the disk itself are there on PAL too. Only put code there that nothing calls on PAL, and do changes to live code through the NTSC-only table.
- A bigger or unpacked boot file delays the start on both systems. Tell the user, or pack it.

## Find memory that's really free

- "Nobody wrote to it in the memory map" has holes: VICE's map misses instruction operands, the VIC's reads, and data the program hasn't reached yet.
- **Music runs 20% further on NTSC** by any given scene, so song data that looked unused on PAL gets read. Run the player in the emulator through the whole song and exclude everything it reads.
- Zero-filled areas may be blank sprites or cleared buffers. Look at what the VIC shows in *every* scene in which your bytes are resident.
- Check with a marker: fill the candidate area, run, dump it later, on both PAL and NTSC.
- Candidates that held up: the bottom of the stack page (check SP's lowest value), init code of the music player, RAM under I/O (`$D000`–`$DFFF`, needs `$01` switched to read), gaps in the part's own file.

## Things that broke

- A fragment overwritten by a later part: the chain ended silently and all later patches were missing. Dump and compare all patch bytes at the time each is needed.
- A 3-byte `JMP` over a loader entry, while other code calls entry+2. Search for calls into the whole hooked range.
- A bug the original always had. Metal Warrior 3 had one wrong byte that made it jump to a random address; that did no harm until code was moved for the NTSC version, and then it crashed. If a crash makes no sense after moving code, check whether the original takes the same wrong step on PAL.
- A hook left active after a part had reused the memory behind it.
- A copy loop in the boot file whose source and target began to overlap as the file grew. Have the assembler stop if a limit is passed.
- `STA table-1,X` with the table at `$0100` assembled as zero page and wrapped.
- A setup that sets `$D012` but not `$D011` bit 7. It worked from the monitor and hung after packing, because the unpacker left another value behind. Write both in the setup (`LDA #$1B / STA $D011`).
- A patch table inside a "free" gap of a file grew by 13 bytes and ran into live code; the demo stopped two scenes later, right after an unrelated-looking fix. Let the build compare the bytes it is about to cover with the original and stop unless they are all empty.
- A stale build product: make the build script run everything in order and stop if an input is newer.

- Moved code that something else modifies. A scene turned its music off by rewriting the `JSR` opcode at a fixed address; after moving that `JSR` the write hit another instruction and the demo hung one scene later. Before moving or replacing bytes, search the file *and* the files before and after it for stores to those addresses, and dump the place at different times.
- Fixed one copy of a routine. Demos reuse multiplexers and wipes, with other addresses and zero page. After each fix, search all files for the byte pattern with the addresses left open.

## Cartridges

A `.crt` is easier than a disk: nothing is packed by a loader, and every byte has a fixed place.

- **Format.** After the header (its length is at `$10`, big-endian) come blocks that start with `CHIP`: block length (4 bytes), type, bank, start address, size (2 bytes each), all big-endian, then the data from byte 16 on. Write one function "set byte at (bank, address)" and make every change through it. The same address exists in every bank, so always name both. Have it check the old byte.
- **Installer.** Find a run of `$FF` in the bank that starts the game, and call it from the last jump before the game begins. It asks for the last raster line and returns at once on PAL, so PAL runs the original code.
- **If the game copies itself to RAM,** the installer can patch the RAM copy on NTSC only, and ROM changes stay small. Code that runs in ROM needs a change in its bank, which PAL gets too: keep those to harmless ones, such as a changed order.
- **A resident helper** needs RAM that no bank switch hides. `$0334-$03FF`, the tape buffer, was free in a game that never touches the tape. Trace stores there over a whole play on both machines, and let the assembler check the end.
- **Jumping between banks:** the helper runs with whatever bank is switched in. Keep everything it needs in RAM.
- **Test the original first on NTSC.** A protection or splash screen may be what stops, not the game.
- **Patch only.** A commercial cartridge isn't yours to hand out. Set `include_fixed` to false, check the patch's size, and ask the user before anything is published.

## Repacking for a streaming loader

Only needed for route 4. Decode every file with your own unpacker and compare with RAM dumps before writing anything. Then:

- Files are often unpacked in place, so the packed data may be overtaken by its own output. Simulate that for each repacked file.
- Packers use existing runs (zeros too) as match sources. Changing "unused" zeros can break data after them; re-encode instead of patching packed bytes.
- **The next file may borrow from this one.** A block that continues where another ends can copy bytes out of it while unpacking. Patch the first and the second comes out wrong, far from your change. After repacking, compare memory *outside* the patched range with the earlier version. Fix: repack the follower too, with the patched block as what is already in memory.
- **No room to grow?** Look for bytes the code doesn't need: `CLC`/`SEC` where the carry is known, a `BMI` before an unsigned compare that catches negatives anyway, runs of similar stores that fit in a loop. Turning such bytes into `NOP`s can shrink the packed size too. An optimal parser gains little on files from good packers.
- Too big by some bytes: clear data nothing uses any more (code you replaced, leftover text, lines beyond the visible ones). It packs to almost nothing.
- Loaders may keep the directory in the drive's RAM, on multi-disk demos until the swap. After a file's size changes, snapshots taken with the old disk load garbage: take new ones.
- Full disk: a new boot file may reuse the old one's sectors. Hidden data isn't in the BAM's idea of free space in every image, so work out used sectors from the loader's own directory.
