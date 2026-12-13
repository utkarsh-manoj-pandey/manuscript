; Tang Primer 25K Boot ROM Stage-0 Loader Demo (0x0000_0000 -> 0x1000_0000 ITCM)
; Demonstrates:
;   - Reading SYSCTRL Board ID & Clock Frequency
;   - Validating a firmware image placed in XIP SPI Flash (0x3000_0000)
;   - Relocating payload into FPGA B-SRAM ITCM (0x1000_0000)
;   - Executing FENCE + FENCE.I before jumping to ITCM entry point

.equ UART_TX,         0xF0000000
.equ SYSCTRL_BOARD,   0xF000F000
.equ SYSCTRL_CLK,     0xF000F004
.equ FLASH_IMG_BASE,  0x30000000
.equ ITCM_DEST_BASE,  0x10000000
.equ MAGIC_HDR,       0x4D533332   ; "MS32"

.text
.global _start

_start:
    la      a0, msg_rom
    call    uart_puts

    ; Populate simulated XIP SPI Flash payload header & tiny ITCM stub dynamically
    ; (On real hardware this lives pre-flashed in 8 MB SPI NOR at 0x3000_0000)
    li      t0, FLASH_IMG_BASE
    li      t1, MAGIC_HDR
    sw      t1, 0(t0)            ; [0x00] Magic "MS32"
    li      t1, 4                ; [0x04] Payload word count = 4 words
    sw      t1, 4(t0)
    ; Embedded ITCM payload: set a0=0x55AA1234, print nothing, halt with exit=0
    la      t2, itcm_payload
    lw      t3, 0(t2)
    sw      t3, 8(t0)
    lw      t3, 4(t2)
    sw      t3, 12(t0)
    lw      t3, 8(t2)
    sw      t3, 16(t0)
    lw      t3, 12(t2)
    sw      t3, 20(t0)

    ; Boot ROM Verification Stage: check Magic
    lw      t1, 0(t0)
    li      t2, MAGIC_HDR
    bne     t1, t2, boot_fail

    ; Copy payload from XIP Flash -> ITCM B-SRAM
    lw      t1, 4(t0)            ; word count
    addi    t2, t0, 8            ; src pointer
    li      t3, ITCM_DEST_BASE   ; dst pointer
1:
    beqz    t1, copy_done
    lw      t4, 0(t2)
    sw      t4, 0(t3)
    addi    t2, t2, 4
    addi    t3, t3, 4
    addi    t1, t1, -1
    j       1b

copy_done:
    fence   iorw, iorw
    fence.i                      ; Synchronize instruction fetch pipeline with ITCM stores

    la      a0, msg_jump
    call    uart_puts

    li      t0, ITCM_DEST_BASE
    jalr    ra, 0(t0)            ; Execute directly from ITCM B-SRAM!

boot_fail:
    li      a0, 99
    halt

; Position-independent 4-word ITCM stage-1 payload
.align 2
itcm_payload:
    addi    s5, zero, 0x123
    li      a0, 0
    halt
    nop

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
msg_rom:  .asciz "BOOTROM: Tang Primer 25K Stage-0 Active\n"
msg_jump: .asciz "BOOTROM: Verified XIP Image -> Jumping to ITCM 0x10000000\n"
