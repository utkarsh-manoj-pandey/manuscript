; Module 3: O(1) CLZ Bitmap Scheduler, Atomic Spinlock & Trap Handlers

.data
.global sched_lock
.global tick_count
.align 2
sched_lock: .word 0
tick_count: .word 0

.text
.global sched_pick_highest
.global sched_atomic_inc_ticks
.global sync_handler
.global irq0_handler

; uint32_t sched_pick_highest(uint32_t ready_bitmap in a0)
sched_pick_highest:
    beqz    a0, 1f
    clz     t0, a0
    li      t1, 31
    sub     a0, t1, t0
    ret
1:
    li      a0, -1
    ret

; void sched_atomic_inc_ticks(void) - Demonstrates LR.W/SC.W spinlock + AMOADD
sched_atomic_inc_ticks:
    la      t0, sched_lock
    li      t1, 1
1:
    lr.w.aq t2, (t0)
    bnez    t2, 1b
    sc.w.rl t3, t1, (t0)
    bnez    t3, 1b

    la      t4, tick_count
    li      t5, 1
    amoadd.w.aqrl t6, t5, (t4)

    amoswap.w.rl zero, zero, (t0)
    ret

sync_handler:
    addi    sp, sp, -16
    sw      ra, 0(sp)
    sw      a0, 4(sp)
    sw      t0, 8(sp)
    sw      t1, 12(sp)

    csrr    t0, ecause
    li      t1, 8               ; EXC_SYSCALL
    beq     t0, t1, on_syscall
    j       trap_fatal

on_syscall:
    csrr    t0, etval
    beqz    t0, on_sys_exit     ; SYSCALL 0 = sys_exit()

    la      a0, msg_sys
    call    uart_puts
    csrr    t0, epc
    addi    t0, t0, 4
    csrw    epc, t0

    lw      t1, 12(sp)
    lw      t0, 8(sp)
    lw      a0, 4(sp)
    lw      ra, 0(sp)
    addi    sp, sp, 16
    eret

on_sys_exit:
    la      t0, tick_count
    lw      t1, 0(t0)
    beqz    t1, trap_fatal      ; Ensure IRQ0 fired at least once!
    la      a0, msg_exit
    call    uart_puts
    li      a0, 0
    halt

irq0_handler:
    addi    sp, sp, -16
    sw      ra, 0(sp)
    sw      a0, 4(sp)
    sw      t0, 8(sp)

    li      t0, -1
    csrw    timecmph, t0
    csrw    timecmp, t0
    call    sched_atomic_inc_ticks

    lw      t0, 8(sp)
    lw      a0, 4(sp)
    lw      ra, 0(sp)
    addi    sp, sp, 16
    eret

trap_fatal:
    li      a0, 99
    halt

.rodata
msg_sys:  .asciz "[SCHED] Syscall handled across modules\n"
msg_exit: .asciz "[SCHED] Clean user task exit after tick_count > 0\n"
