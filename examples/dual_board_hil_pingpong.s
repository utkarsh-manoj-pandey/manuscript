; Dual-Board (2 x Tang Primer 25K Dock) PMOD HIL Interconnect Demo
; Same binary runs on Board #0 (Initiator) and Board #1 (Responder)
; Distinguishes role via SYSCTRL.BOARD_ID (0xF000F000) and communicates via HIL_LINK (0xF0008000) + IRQ7

.equ UART_TX,       0xF0000000
.equ HIL_TX,        0xF0008000
.equ HIL_RX,        0xF0008004
.equ HIL_STATUS,    0xF0008008
.equ SYSCTRL_BOARD, 0xF000F000

.text
.global _start

_start:
    li      sp, 0x10002000
    la      t0, vt
    ori     t0, t0, 1
    csrw    vtbase, t0

    ; Enable IRQ7 (IRQ_HIL_LINK = 1 << 7 = 0x80) and global IE
    li      t0, 0x80
    csrw    irq_en, t0
    li      t0, 0x03            ; PRIV=1, IE=1
    csrw    psw, t0

    li      s0, 0               ; s0 = received HIL word
    li      s1, 0               ; s1 = packet received flag

    li      t0, SYSCTRL_BOARD
    lw      t1, 0(t0)
    bnez    t1, board1_responder

board0_initiator:
    ; Send Ping 0x50494E47 ("PING") to Board #1
    li      t0, HIL_TX
    li      t1, 0x50494E47
    sw      t1, 0(t0)
    ; Wait for Pong reply via IRQ7
1:
    beqz    s1, 1b
    li      t2, 0x504F4E47      ; "PONG"
    bne     s0, t2, fail
    la      a0, msg_b0
    call    uart_puts
    li      a0, 0
    halt

board1_responder:
    ; Wait for Ping via IRQ7
1:
    beqz    s1, 1b
    li      t2, 0x50494E47      ; "PING"
    bne     s0, t2, fail
    ; Reply "PONG" to Board #0
    li      t0, HIL_TX
    li      t1, 0x504F4E47
    sw      t1, 0(t0)
    la      a0, msg_b1
    call    uart_puts
    li      a0, 0
    halt

fail:
    li      a0, 1
    halt

.align 4
vt:
    j       fail
    .space  22 * 4              ; slots 1..22 (slot 16+7 = slot 23!)
    j       irq7_hil_handler

irq7_hil_handler:
    li      t0, HIL_RX
    lw      s0, 0(t0)
    li      s1, 1
    eret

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
msg_b0: .asciz "BOARD0: Received PONG via IRQ_HIL_LINK -> PASS\n"
msg_b1: .asciz "BOARD1: Received PING & Sent PONG via IRQ_HIL_LINK -> PASS\n"
