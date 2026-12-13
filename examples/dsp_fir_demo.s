; DSP & Fixed-Point Extension (Zfx) Demo for Manuscript-32 (MS32)
; Demonstrates 64-bit DSP Accumulator (MACC), Packed DOT16, and Saturating QADD

.text
.global _start

_start:
    clracc

    ; Compute sum(x[i] * h[i]) for 4-tap FIR: 10*2 + 20*3 + (-5)*4 + 100*5 = 560
    la      t0, samples
    la      t1, coeffs
    li      t2, 4
1:
    lw      t3, 0(t0)
    lw      t4, 0(t1)
    macc    t3, t4
    addi    t0, t0, 4
    addi    t1, t1, 4
    addi    t2, t2, -1
    bnez    t2, 1b

    mfacclo s0
    li      t5, 560
    bne     s0, t5, fail

    ; Dual 16-bit packed dot product: {3, 4} . {5, 6} = 15 + 24 = 39
    li      t3, (3 << 16) | 4
    li      t4, (5 << 16) | 6
    dot16   s1, t3, t4
    li      t5, 39
    bne     s1, t5, fail

    ; Signed 32-bit saturating add: 0x7FFFFFF0 + 0x100 -> 0x7FFFFFFF
    li      t3, 0x7FFFFFF0
    li      t4, 0x100
    qadd    s2, t3, t4
    li      t5, 0x7FFFFFFF
    bne     s2, t5, fail

    li      a0, 0
    halt

fail:
    li      a0, 1
    halt

.data
samples: .word 10, 20, -5, 100
coeffs:  .word 2, 3, 4, 5
