# Connecting Manuscript-32 (`MS32`) ISA with Plasma RTOS

**Target RTOS Repository:** `/home/utkarsh/plasma` (Recommended License: **Apache License 2.0 / `Apache-2.0`**)  
**Contract Source:** `/home/utkarsh/manuscript` ([`spec/ms32_isa.json`](spec/ms32_isa.json))  
**Execution Targets:** **Nucleus 32-bit CPU SoC** (`/home/utkarsh/nucleus`) & **Manuscript Golden Simulator** (`ms32-sim`)

---

## Table of Contents
1. [Automated Kernel HAL Contract Generation](#1-automated-kernel-hal-contract-generation)
2. [`MS32-EABI` Calling Convention, Stack Frame & Relocations](#2-ms32-eabi-calling-convention-stack-frame--relocations)
3. [Cold Boot (`crt0.s`), `.data` Relocation & Mode-1 Vector Table](#3-cold-boot-crt0s-data-relocation--mode-1-vector-table)
4. [Zero-Fault `AUTO_SP_SWAP` Context Switch Engine (`trap_entry.s`)](#4-zero-fault-auto_sp_swap-context-switch-engine-trap_entrys)
5. [Lazy FPU Context Switching (`PSW.FPU_EN`)](#5-lazy-fpu-context-switching-pswfpu_en)
6. [O(1) `CLZ` Bitmap Scheduler, `IRQ_SW` Yield & `PRIO_THRESH` Nesting](#6-o1-clz-bitmap-scheduler-irq_sw-yield--prio_thresh-nesting)
7. [Glitch-Free 64-Bit `TIMECMP` Tickless Idle (`WFI`)](#7-glitch-free-64-bit-timecmp-tickless-idle-wfi)
8. [Per-Task 8-Region Hardware MPU Sandbox & Fault Containment](#8-per-task-8-region-hardware-mpu-sandbox--fault-containment)
9. [Atomic Synchronization (`LR.W`/`SC.W`/`AMO*`) & Dual-Board `HIL_LINK` IPC](#9-atomic-synchronization-lrwscwamo--dual-board-hil_link-ipc)

---

## 1. Automated Kernel HAL Contract Generation

Plasma RTOS generates all architecture headers and the Tang Primer 25K linker script straight from Manuscript:

```bash
# Inside /home/utkarsh/manuscript
python3 -m manuscript gen-headers --out /home/utkarsh/plasma/arch/ms32/include
```

| Generated File | Purpose in Plasma RTOS |
| :--- | :--- |
| `ms32_csr.h` | All 58 CSR 12-bit addresses, `PSW` masks, `MPU_MAKE_BASE`/`LIMIT`, exception/IRQ enums, MMIO bases, and `ms32_csrr`/`csrw`/`wfi`/`mpu_inv` inline macros |
| `ms32_abi.h` | Register indices (`MS32_REG_*`) and canonical 144-byte (`MS32_CTX_FRAME_SIZE`) trap/task frame byte offsets |
| `ms32_intrinsics.h` | Zero-overhead C intrinsics for `clz`, `ctz`, `popcnt`, `qadd`, `q15mul`, `dot16`, `macc`/`mfacclo`, `lr.w`/`sc.w`/`amo*`, and `ms32_syscall` |
| `nucleus_tang_primer_25k.ld` | GNU `ld` memory map for `BOOT_ROM`, `ITCM_RAM (96 KB)`, `EXT_SDRAM`, and `XIP_FLASH` |

---

## 2. `MS32-EABI` Calling Convention, Stack Frame & Relocations

| Register | ABI | Saver | Plasma RTOS Usage |
| :--- | :--- | :--- | :--- |
| `r0` | `zero` | Constant `0` | Hardwired zero |
| `r1` | `ra` | Caller | Return address |
| `r2` | `sp` | Callee (`16 B` aligned) | Stack pointer (**hardware-banked `USP`/`KSP` on trap entry/exit**) |
| `r3` | `gp` | Global | Small-data (`.sdata`/`.sbss`) base (`__global_pointer$`) |
| `r4` | `tp` | Thread | **Active `plasma_tcb_t *` Current Task Control Block pointer** |
| `r5`–`r7` | `t0`–`t2` | Caller | Temporaries |
| `r8` | `fp`/`s0` | Callee | Frame pointer / Saved 0 |
| `r9` | `s1` | Callee | Saved 1 |
| `r10`–`r11` | `a0`–`a1` | Caller | Arguments 0–1 & **32/64-bit return values**; `SYSCALL` arg0 / return code |
| `r12`–`r15` | `a2`–`a5` | Caller | Arguments 2–5 |
| `r16`–`r23` | `s2`–`s9` | Callee | Saved registers 2–9 |
| `r24`–`r29` | `t3`–`t8` | Caller | Temporaries 3–8 |
| `r30` | `s10` | Callee | Saved 10 |
| `r31` | `t9`/`ip` | Caller | Intra-procedure scratch |

- **16-Byte Stack Alignment:** Enforced at every C function call and on the 144-byte (`36 × 4 = 9 × 16`) task trap frame.
- **Variadic & Large Struct Rules:** Args beyond `a5` push right-to-left on stack; structs `> 8 bytes` pass via caller-allocated pointer.

---

## 3. Cold Boot (`crt0.s`), `.data` Relocation & Mode-1 Vector Table

See runnable multi-module prototype under [`examples/rtos_kernel_stack/`](examples/rtos_kernel_stack/).

```asm
.vectors
.global _start
.global vector_table
vector_table:
    j       plasma_sync_trap_entry   ; Slot 0: Synchronous exceptions (SYSCALL, MPU, Illegal)
    .space  15 * 4
    j       plasma_irq0_systick      ; Slot 16: IRQ0 (TIMECMP RTOS tick)
    j       plasma_irq1_pendsv       ; Slot 17: IRQ1 (IRQ_SW deferred switch)
    j       plasma_irq2_uart0        ; Slot 18: IRQ2 (UART0)
    j       plasma_irq3_gpio         ; Slot 19: IRQ3 (GPIO)
    j       plasma_irq4_spi0         ; Slot 20: IRQ4 (SPI0)
    j       plasma_irq5_i2c0         ; Slot 21: IRQ5 (I2C0)
    j       plasma_irq6_dma0         ; Slot 22: IRQ6 (DMA0)
    j       plasma_irq7_hil_link     ; Slot 23: IRQ7 (Dual-board PMOD HIL_LINK)

.text
_start:
    la      gp, __global_pointer$
    la      sp, __kernel_stack_top
    csrw    ksp, sp                  ; Initialize Kernel Trap Stack

    la      t0, vector_table
    ori     t0, t0, 1                ; Mode 1 = Jump-slot vectored
    csrw    vtbase, t0

    ; Zero .bss [__bss_start .. __bss_end)
    la      t0, __bss_start
    la      t1, __bss_end
1:  bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    call    plasma_kernel_main
    halt
```

---

## 4. Zero-Fault `AUTO_SP_SWAP` Context Switch Engine (`trap_entry.s`)

With `PSW.AUTO_SP = 1`:
- **Trap Entry (`PRIV: 0 → 1`):** Hardware saves `r2/sp -> CSR_USP` and loads `r2/sp <- CSR_KSP` *before* instruction 0 of the trap handler runs — corrupted User stacks never cause double-faults in Kernel mode.
- **Trap Exit (`ERET` when `EPSW.PRIV == 0`):** Hardware saves `r2/sp -> CSR_KSP` and restores `r2/sp <- CSR_USP`.

### Complete 144-Byte Task Context Frame (`MS32_CTX_FRAME_SIZE`)
```asm
plasma_context_save_and_switch:
    addi    sp, sp, -MS32_CTX_FRAME_SIZE
    sw      ra,  MS32_CTX_RA(sp)
    sw      gp,  MS32_CTX_GP(sp)
    sw      tp,  MS32_CTX_TP(sp)
    sw      t0,  MS32_CTX_T0(sp)
    sw      t1,  MS32_CTX_T1(sp)
    sw      t2,  MS32_CTX_T2(sp)
    sw      s0,  MS32_CTX_S0(sp)
    sw      s1,  MS32_CTX_S1(sp)
    sw      a0,  MS32_CTX_A0(sp)
    sw      a1,  MS32_CTX_A1(sp)
    sw      a2,  MS32_CTX_A2(sp)
    sw      a3,  MS32_CTX_A3(sp)
    sw      a4,  MS32_CTX_A4(sp)
    sw      a5,  MS32_CTX_A5(sp)
    sw      s2,  MS32_CTX_S2(sp)
    ...                              ; Save s3..s9, t3..t8, s10, t9
    csrr    t0,  epc
    sw      t0,  MS32_CTX_EPC(sp)
    csrr    t0,  epsw
    sw      t0,  MS32_CTX_EPSW(sp)
    csrr    t0,  usp
    sw      t0,  MS32_CTX_USP(sp)
    mfacclo t0
    sw      t0,  MS32_CTX_ACC_LO(sp) ; Preserve 64-bit DSP accumulator
    mfacchi t0
    sw      t0,  MS32_CTX_ACC_HI(sp)

    sw      sp,  0(tp)               ; current_tcb->kstack_sp = sp
    call    plasma_select_next_tcb   ; Returns next_tcb in a0 & reconfigures MPU Regions 4..7
    mv      tp,  a0
    lw      sp,  0(tp)               ; Switch to incoming task's kernel stack frame

    lw      t0,  MS32_CTX_ACC_HI(sp)
    mtacchi t0
    lw      t0,  MS32_CTX_ACC_LO(sp)
    mtacclo t0
    lw      t0,  MS32_CTX_USP(sp)
    csrw    usp, t0
    lw      t0,  MS32_CTX_EPSW(sp)
    csrw    epsw, t0
    lw      t0,  MS32_CTX_EPC(sp)
    csrw    epc, t0
    ...                              ; Restore r1, r3..r31
    addi    sp, sp, MS32_CTX_FRAME_SIZE
    eret
```

### Initializing a New Task Stack (`plasma_arch_init_task`)
```c
void plasma_arch_init_task(plasma_tcb_t *tcb, void (*entry)(void *), void *arg,
                           uint32_t user_stack_top, uint32_t kernel_stack_top) {
    uint32_t *frame = (uint32_t *)(kernel_stack_top - MS32_CTX_FRAME_SIZE);
    memset(frame, 0, MS32_CTX_FRAME_SIZE);
    frame[MS32_CTX_EPC / 4]  = (uint32_t)entry;
    frame[MS32_CTX_EPSW / 4] = MS32_PSW_IE | MS32_PSW_MPU_EN | MS32_PSW_AUTO_SP; // PRIV=0
    frame[MS32_CTX_USP / 4]  = user_stack_top & ~0xFu; // 16-byte aligned User SP
    frame[MS32_CTX_TP / 4]   = (uint32_t)tcb;
    frame[MS32_CTX_A0 / 4]   = (uint32_t)arg;
    frame[MS32_CTX_RA / 4]   = (uint32_t)plasma_task_exit_trampoline;
    tcb->kstack_sp = (uint32_t)frame;
}
```

---

## 5. Lazy FPU Context Switching (`PSW.FPU_EN`)

For cores implementing the optional `F` extension (`EXT_MASK[6] == 1`):
1. New tasks start with `EPSW.FPU_EN = 0`.
2. Integer-only tasks pay **zero** extra save/restore cycles on context switches.
3. The first time a task executes any `F` instruction (`flw`/`fadd.s`/etc.), hardware raises `EXC_ILLEGAL_INSTR` (`code = 2`).
4. Plasma's trap handler checks opcode `[31:26] ∈ {0x30, 0x31, 0x32}`, temporarily enables `PSW.FPU_EN = 1`, saves `f0`–`f31` + `FCSR` to `g_fpu_owner_tcb`, restores `tp`'s FP state, updates `g_fpu_owner_tcb = tp`, sets `EPSW.FPU_EN = 1`, and returns via `ERET` to re-execute the faulting FPU instruction transparently.

---

## 6. O(1) `CLZ` Bitmap Scheduler, `IRQ_SW` Yield & `PRIO_THRESH` Nesting

### 6.1 O(1) Priority Bitmap
```c
static inline int plasma_highest_prio(uint32_t ready_bitmap) {
    return ready_bitmap ? (int)(31u - ms32_clz(ready_bitmap)) : -1;
}
```

### 6.2 Deferred Switch (`IRQ_SW` PendSV Equivalent) & Priority Critical Sections
- Program `IRQ1` (`IRQ_SW`) priority to `1` in `IRQ_PRIO0[7:4]`; assign hardware ISRs priorities `2`–`15`.
- Any ISR waking a higher-priority task calls `ms32_csrs(MS32_CSR_IRQ_PEND, 1u << MS32_IRQ_SW);`. `IRQ1` runs automatically after all nested hardware ISRs return.
- Critical sections mask RTOS interrupts up to `PLASMA_KERNEL_PRIO_CEILING` via `PSW.PRIO_THRESH` (`[11:8]`) without blocking high-priority safety/DMA interrupts (`prio > ceiling`).

---

## 7. Glitch-Free 64-Bit `TIMECMP` Tickless Idle (`WFI`)

```c
void plasma_timer_program_next(uint64_t next_tick) {
    ms32_csrw(MS32_CSR_TIMECMP,  0xFFFFFFFFu); // Prevent false interim match
    ms32_csrw(MS32_CSR_TIMECMPH, (uint32_t)(next_tick >> 32));
    ms32_csrw(MS32_CSR_TIMECMP,  (uint32_t)(next_tick & 0xFFFFFFFFu));
}

void plasma_idle_hook(uint64_t next_wakeup_tick) {
    plasma_timer_program_next(next_wakeup_tick);
    ms32_csrs(MS32_CSR_PSW, MS32_PSW_IE);
    ms32_wfi(); // Clock-gates Nucleus core until next IRQ or TIMECMP event
}
```

---

## 8. Per-Task 8-Region Hardware MPU Sandbox & Fault Containment

| Region | Scope | Flags | Description |
| :---: | :--- | :--- | :--- |
| `0` | Static (`LOCK=1`) | `EN \| R \| LOCK` | `256 B` Kernel Null/Guard Page (no `USER`, no `W`) |
| `1` | Static (`LOCK=1`) | `EN \| R \| X \| USER \| LOCK` | Shared Flash/ITCM User-executable `.text`/`.rodata` |
| `2` | Static (`LOCK=1`) | `EN \| R \| W \| LOCK` | Kernel private `.data`/`.bss`/stacks (Kernel-only) |
| `3` | Static (`LOCK=1`) | `EN \| R \| W \| LOCK` | Privileged SoC MMIO (`0xF000_0000+`, Kernel-only) |
| `4` | Per-Task Dynamic | `EN \| R \| W \| USER` | Task's private stack (`256 B` exact Base+Limit bounds) |
| `5` | Per-Task Dynamic | `EN \| R \| W \| USER` | Task's private heap / scratch buffer |
| `6`–`7` | Per-Task Dynamic | Optional `R \| W \| USER` | Explicit shared IPC / user-mode peripheral grants |

*(Always program `MPU_LIMITi` **before** setting `MS32_MPU_LOCK` on `MPU_BASEi`, then execute `ms32_mpu_inv()`.)*

---

## 9. Atomic Synchronization (`LR.W`/`SC.W`/`AMO*`) & Dual-Board `HIL_LINK` IPC

```c
typedef struct { volatile uint32_t locked; } plasma_spinlock_t;

static inline void plasma_spin_lock(plasma_spinlock_t *lk) {
    while (ms32_amo_swap(&lk->locked, 1u) != 0u) {
        while (lk->locked) { /* wait */ }
    }
}

static inline void plasma_spin_unlock(plasma_spinlock_t *lk) {
    __asm__ volatile ("amoswap.w.rl r0, r0, (%0)" :: "r"(&lk->locked) : "memory");
}
```

For dual-board (`2 × Tang Primer 25K`) cluster IPC, Plasma's `hil_ipc` driver writes 32-bit frames to `MS32_HIL_TX_ADDR` (`0xF0008000`) and handles inbound frames inside `plasma_irq7_hil_link` (`IRQ7`), verified in [`examples/dual_board_hil_pingpong.s`](examples/dual_board_hil_pingpong.s).
