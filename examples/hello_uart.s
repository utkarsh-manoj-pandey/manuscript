; Bare-metal Hello World & ISA self-check for Manuscript-32 (MS32)
; Runs on Nucleus Boot ROM (0x00000000) or Manuscript Golden Simulator

.equ UART_TX, 0xF0000000

.text
.global _start

_start:
    la      a0, banner
    call    uart_puts

    ; Verify ISA_ID and BitManip CLZ/POPCNT
    csrr    t0, isa_id
    movhi   t1, 0x4D53
    ori     t1, t1, 0x0100
    bne     t0, t1, fail

    li      t2, 0x00F00000
    clz     t3, t2              ; 8 leading zeros
    li      t4, 8
    bne     t3, t4, fail

    popcnt  t3, t2              ; 4 set bits
    li      t4, 4
    bne     t3, t4, fail

    la      a0, ok_msg
    call    uart_puts
    li      a0, 0
    halt

fail:
    li      a0, 1
    halt

; void uart_puts(const char *s in a0)
uart_puts:
    li      t0, UART_TX
1:
    lbu     t1, 0(a0)
    beqz    t1, 2f
    sw      t1, 0(t0)
    addi    a0, a0, 1
    j       1b
2:
    ret

.rodata
banner: .asciz "Manuscript-32 (MS32) Bare-Metal Boot\n"
ok_msg: .asciz "ISA_ID & BitManip Self-Check: PASS\n"
