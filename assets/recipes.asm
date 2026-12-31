; recipes.asm : routines that solved the same problem in more than one scene, ready to copy into a fix. ACME syntax.
; What each is for: references/patterns.md, section 46. tests/recipes.py runs them in the 6502 core.
; Replace player, job and the zero-page addresses. Check first that the program leaves those addresses alone.
	!cpu 6510
	!ifndef ORG { ORG = $1000 }
	*=ORG
count	= $f0				; music: calls until the next one is left out. Must start as 5
due	= $f1				; steps of the effect that are due. Must start as 0
busy	= $f2				; a job is running somewhere below this interrupt. Must start as 0

; ---- frame interrupt: the order matters
frame	pha
	txa
	pha
	tya
	pha
	lda #20				; 1. the next line, BEFORE the music: a long call would miss it
	sta $d012
	asl $d019
	lda count			; 2. look before the call: 0 = this frame has no music
	pha
	jsr music
	pla
	beq +				; 3. then nothing moves either, so picture and music keep PAL speed
	inc due
+	jsr work			; 4. long work last, with interrupts allowed
	pla
	tay
	pla
	tax
	pla
	rti

; ---- PAL speed on NTSC: five calls in six frames
music	dec count
	bpl +
	lda #5
	sta count
	rts
+	jmp player

; ---- the same speed, but evenly spaced: the player on CIA 1 timer B. One entry for both interrupts, $fffe points here.
; 20514 cycles are exactly six NTSC frames / 5. Raster interrupts may break into the player.
; The raster handlers end like "leave_i" and are reached through IVEC; to switch, they change IVEC instead of $fffe.
IVEC	= $f3				; 2 bytes. Must be set before the first interrupt
even_on	lda #<20513
	sta $dc06
	lda #>20513
	sta $dc07
	lda #$82
	sta $dc0d
	lda #$11
	sta $dc0f
	rts
even	pha
	txa
	pha
	tya
	pha
	lda $d019
	lsr
	bcc +
	jmp (IVEC)			; raster first; the timer comes again right after it
+	lda $dc0d			; acknowledge, then let raster interrupts in
	cli
	jsr player
leave_i	pla
	tay
	pla
	tax
	pla
	rti
even_off
	lda #$7f			; before loading, or before a part with its own interrupts
	sta $dc0d
	lda $dc0d
	rts

; ---- a job that may take longer than a frame. Later interrupts break in, add to "due" and go away again.
; No SEI anywhere: it would delay the raster interrupts. A step that arrives while the job is ending isn't lost.
work	inc busy
	lda busy
	cmp #1
	bne leave			; one is at work below us
-	lda due
	beq done
	dec due
	cli
	jsr job				; its zero page must be its own
	jmp -
done	dec busy			; open the door first ...
	lda due				; ... then look once more
	bne work
	rts
leave	dec busy
	rts

; ---- line A (low), X (high), counted on from the start of the frame, to a line that exists on NTSC.
; Carry clear: this frame. Carry set: A is a line of the NEXT frame (263 is its line 0)
wrap	cpx #1
	bcc +				; 0-255
	cmp #7
	bcc +				; 256-262
	sbc #7
	rts				; (carry is still set)
+	clc
	rts

; ---- "music position reached OR PASSED". NTSC may come late, and then CMP/BNE waits forever.
; Position in A (low), X (high), wanted one in want/want+1. Carry set: go on
want	!word 0
reached	cmp want
	txa
	sbc want+1
	rts
