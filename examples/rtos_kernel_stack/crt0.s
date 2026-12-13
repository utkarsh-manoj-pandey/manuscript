; Module 1: Startup crt0.s & Mode-1 Vectored Trap Table
; Part of multi-module linked Plasma-RTOS architectural stack demo

.vectors
.global _start
.global vector_table

vector_table:
    j       sync_handler        ; Slot 0: Synchronous exceptions
    .space  15 * 4
    j       irq0_handler        ; Slot 16: IRQ0 (TIMECMP RTOS SysTick)
    .space  15 * 4

.text
_start:
    la      gp, __global_pointer$
    la      sp, __kernel_stack_top
    csrw    ksp, sp

    ; Install Mode-1 Jump-Slot Vector Table
    la      t0, vector_table
    ori     t0, t0, 1
    csrw    vtbase, t0

    ; Zero .bss using linker symbols (__bss_start .. __bss_end)
    la      t0, __bss_start
    la      t1, __bss_end
1:
    bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    call    kernel_main
    halt
