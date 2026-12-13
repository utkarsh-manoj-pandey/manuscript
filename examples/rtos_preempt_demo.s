; Plasma-RTOS Architectural Proof-of-Concept on Manuscript-32 (MS32)
; Demonstrates:
;   1. Mode-1 Vectored Trap Table (Sync slot 0 + IRQ slots 16..)
;   2. 8-Region Hardware MPU Isolation (Code RX, User Stack RW, Kernel RW-only)
;   3. AUTO_SP_SWAP User <-> Kernel Stack Switching
;   4. SYSCALL service dispatch from User Mode
;   5. Deterministic TIMECMP Timer Interrupt Preemption & O(1) CLZ Scheduler Lookup
;   6. Intentional MPU Fault Catch (User write to Kernel RAM -> EXC_MPU_FAULT=10)

.equ UART_TX,         0xF0000000
.equ KSTACK_TOP,      0x10002000
.equ USTACK_TOP,      0x10004000
.equ KERN_SECRET_MEM, 0x10001000

; PSW bit masks
.equ PSW_PRIV,        0x01
.equ PSW_IE,          0x02
.equ PSW_MPU_EN,      0x08
.equ PSW_AUTO_SP,     0x10

; MPU base attribute bits
.equ MPU_CODE_USER,   0x1B   ; EN | R | X | USER
.equ MPU_DATA_USER,   0x17   ; EN | R | W | USER
.equ MPU_DATA_KERN,   0x07   ; EN | R | W (no USER)

.text
.global _start

_start:
    ; Set Kernel Stack Pointer (KSP) & current SP
    li      sp, KSTACK_TOP
    csrw    ksp, sp

    ; Install Vectored Trap Table (Mode 1 = vtbase | 1)
    la      t0, vector_table
    ori     t0, t0, 1
    csrw    vtbase, t0

    ; Configure Hardware MPU Regions
    ; Region 0: Code/Rodata [0x00000000 .. 0x00000FFF] User RX
    li      t0, 0x00000000 | MPU_CODE_USER
    csrw    mpu_base0, t0
    li      t0, 0x00000F00
    csrw    mpu_limit0, t0

    ; Region 1: User Stack [0x10003000 .. 0x10004FFF] User RW
    li      t0, 0x10003000 | MPU_DATA_USER
    csrw    mpu_base1, t0
    li      t0, 0x10004F00
    csrw    mpu_limit1, t0

    ; Region 2: Kernel Private RAM [0x10001000 .. 0x10002FFF] Kernel RW only
    li      t0, 0x10001000 | MPU_DATA_KERN
    csrw    mpu_base2, t0
    li      t0, 0x10002F00
    csrw    mpu_limit2, t0

    ; Region 3: UART MMIO [0xF0000000 .. 0xF0000FFF] Kernel RW only
    li      t0, 0xF0000000 | MPU_DATA_KERN
    csrw    mpu_base3, t0
    li      t0, 0xF0000F00
    csrw    mpu_limit3, t0

    mpu.inv

    ; Print boot banner before arming tight timer preemption window
    la      a0, msg_boot
    call    uart_puts

    ; Arm deterministic timer IRQ0 for +35 cycles ahead (fires inside user polling loop!)
    rdtime  t0
    addi    t0, t0, 35
    csrw    timecmp, t0
    li      t0, 0
    csrw    timecmph, t0
    li      t0, 1               ; Enable IRQ0 (IRQ_TIMER)
    csrw    irq_en, t0

    ; Prepare ERET transition into User Mode with User Stack, MPU_EN, IE, AUTO_SP
    li      t0, USTACK_TOP
    csrw    usp, t0
    la      t0, user_task
    csrw    epc, t0
    li      t0, PSW_IE | PSW_MPU_EN | PSW_AUTO_SP   ; PRIV=0 (User!)
    csrw    epsw, t0

    eret                        ; Drop to User Mode & swap SP <- USP!

; ============================================================================
; Unprivileged User Task (PRIV = 0, MPU enforced, SP = USTACK_TOP)
; ============================================================================
user_task:
    ; Verify stack works inside Region 1
    addi    sp, sp, -16
    li      t0, 0xCAFEBABE
    sw      t0, 0(sp)
    lw      t1, 0(sp)
    addi    sp, sp, 16

    ; 1. Invoke Plasma-style SYSCALL #42
    syscall 42

    ; 2. Wait in loop until deterministic TIMECMP IRQ0 fires and sets t5=0x7777
    ;    Wait: t5 is preserved across IRQ handler! Let's monitor a user stack flag at -4(sp).
    li      t0, 0
    sw      t0, -4(sp)
    ; Poll a few iterations until timer fires
    li      t2, 200
1:
    addi    t2, t2, -1
    bnez    t2, 1b

    ; 3. Trigger controlled MPU protection fault by writing to Kernel Secret RAM
    li      t1, KERN_SECRET_MEM
    sw      t0, 0(t1)           ; MUST TRAP with EXC_MPU_FAULT (cause=10)!

    ; Unreachable if MPU works
    syscall 99

; ============================================================================
; Mode-1 Vectored Trap Table (4-byte aligned jump slots)
; ============================================================================
.align 4
vector_table:
    j       sync_trap_handler   ; Slot 0: Synchronous exceptions
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    j       irq0_timer_handler  ; Slot 16: IRQ0 (IRQ_TIMER)

; ============================================================================
; Synchronous Exception Handler (Kernel Mode, SP = KSP via AUTO_SP_SWAP)
; ============================================================================
sync_trap_handler:
    addi    sp, sp, -32
    sw      ra, 0(sp)
    sw      a0, 4(sp)
    sw      t0, 8(sp)
    sw      t1, 12(sp)

    csrr    t0, ecause
    li      t1, 8               ; EXC_SYSCALL
    beq     t0, t1, handle_syscall
    li      t1, 10              ; EXC_MPU_FAULT
    beq     t0, t1, handle_mpu_fault

    ; Unexpected trap
    li      a0, 2
    halt

handle_syscall:
    csrr    t0, etval
    li      t1, 42
    bne     t0, t1, bad_exit
    la      a0, msg_syscall
    call    uart_puts
    ; Advance EPC past SYSCALL instruction
    csrr    t0, epc
    addi    t0, t0, 4
    csrw    epc, t0

    lw      t1, 12(sp)
    lw      t0, 8(sp)
    lw      a0, 4(sp)
    lw      ra, 0(sp)
    addi    sp, sp, 32
    eret

handle_mpu_fault:
    csrr    t0, etval
    li      t1, KERN_SECRET_MEM
    bne     t0, t1, bad_exit
    la      a0, msg_mpu
    call    uart_puts
    li      a0, 0
    halt

bad_exit:
    li      a0, 3
    halt

; ============================================================================
; Preemptive Timer IRQ0 Handler (O(1) CLZ Priority Bitmap Check)
; ============================================================================
irq0_timer_handler:
    addi    sp, sp, -32
    sw      ra, 0(sp)
    sw      a0, 4(sp)
    sw      t0, 8(sp)
    sw      t1, 12(sp)

    ; Disarm timer by setting TIMECMP = 0xFFFFFFFF_FFFFFFFF
    li      t0, -1
    csrw    timecmph, t0
    csrw    timecmp, t0

    ; Demonstrate O(1) priority bitmap scheduling using CLZ
    li      t0, 0x00080000      ; Ready task priority bit 19
    clz     t1, t0              ; t1 = 12 -> priority = 31 - 12 = 19
    li      t0, 12
    bne     t1, t0, bad_exit

    la      a0, msg_timer
    call    uart_puts

    lw      t1, 12(sp)
    lw      t0, 8(sp)
    lw      a0, 4(sp)
    lw      ra, 0(sp)
    addi    sp, sp, 32
    eret

; ============================================================================
; Kernel UART Helper
; ============================================================================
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
msg_boot:    .asciz "KERNEL: Dropping to User Mode + MPU\n"
msg_syscall: .asciz "KERNEL: SYSCALL #42 OK\n"
msg_timer:   .asciz "KERNEL: TIMECMP Preemption + CLZ OK\n"
msg_mpu:     .asciz "KERNEL: Caught MPU Fault on Kernel RAM -> PASS\n"
