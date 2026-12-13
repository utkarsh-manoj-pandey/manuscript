; Module 4: Kernel Main & Unprivileged User Task
; Notice private labels 'loop' / 'done' do NOT collide with uart_drv.s!

.equ PSW_IE,      0x02
.equ PSW_MPU_EN,  0x08
.equ PSW_AUTO_SP, 0x10

.bss
.align 4
user_stack_mem: .space 1024
user_stack_top:

.text
.global kernel_main

kernel_main:
    addi    sp, sp, -16
    sw      ra, 0(sp)

    la      a0, msg_init
    call    uart_puts

    ; Test O(1) CLZ scheduler priority lookup on bitmap 0x04000000 (prio 26)
    movhi   a0, 0x0400
    call    sched_pick_highest
    li      t0, 26
    bne     a0, t0, loop        ; fail loop if mismatch

    ; Configure MPU Region 0 (Code RX User 0x00000000..0x0000FFFF)
    li      t0, 0x0000FF00
    csrw    mpu_limit0, t0
    li      t0, 0x0000001B      ; EN|R|X|USER
    csrw    mpu_base0, t0

    ; Configure MPU Region 1 (User Stack RW User)
    la      t0, user_stack_top
    addi    t0, t0, -256
    csrw    mpu_limit1, t0
    la      t0, user_stack_mem
    ori     t0, t0, 0x17        ; EN|R|W|USER
    csrw    mpu_base1, t0

    ; Configure MPU Region 2 (Kernel Stack/Data RW Kernel-only)
    li      t0, 0x1001FF00
    csrw    mpu_limit2, t0
    li      t0, 0x10000007      ; EN|R|W (no USER)
    csrw    mpu_base2, t0
    mpu.inv

    ; Arm timer IRQ0 for +25 cycles
    rdtime  t0
    addi    t0, t0, 25
    csrw    timecmp, t0
    csrw    timecmph, zero
    li      t0, 1
    csrw    irq_en, t0

    ; Drop to User mode with AUTO_SP_SWAP
    la      t0, user_stack_top
    csrw    usp, t0
    la      t0, user_task_entry
    csrw    epc, t0
    li      t0, PSW_IE | PSW_MPU_EN | PSW_AUTO_SP
    csrw    epsw, t0
    eret

user_task_entry:
    syscall 1
    li      t2, 60
1:
    addi    t2, t2, -1
    bnez    t2, 1b
    ; Verify stack push/pop works inside user_stack_mem
    addi    sp, sp, -16
    li      t0, 0xCAFE1234
    sw      t0, 0(sp)
    lw      t1, 0(sp)
    addi    sp, sp, 16
    bne     t0, t1, loop
done:
    syscall 0                   ; Exit cleanly via SYSCALL #0

loop:
    j       loop

.rodata
msg_init: .asciz "[KERNEL] Multi-module linked MS32 boot OK\n"
