"""Architectural compliance & hardware simulation tests for Manuscript-32."""

from __future__ import annotations

from pathlib import Path
import pytest

from manuscript.assembler import Assembler
from manuscript.simulator import ManuscriptSimulator


def _run_asm(src: str, base: int = 0x0, enable_fpu: bool = True, max_steps: int = 20_000):
    asm = Assembler(base_addr=base)
    img = asm.assemble(src)
    sim = ManuscriptSimulator(enable_fpu=enable_fpu)
    sim.load_image(img)
    res = sim.run(max_steps=max_steps)
    return sim, res


def test_alu_and_muldiv_edge_semantics() -> None:
    src = """
    _start:
        ; r0 hardwired to zero
        addi    r0, r0, 123
        bne     r0, zero, fail

        ; Divide by zero and INT_MIN / -1 deterministic semantics
        li      t0, 99
        div     t1, t0, zero
        li      t2, -1
        bne     t1, t2, fail

        divu    t1, t0, zero
        bne     t1, t2, fail

        rem     t1, t0, zero
        bne     t1, t0, fail

        li      t0, 0x80000000
        li      t1, -1
        div     t2, t0, t1
        bne     t2, t0, fail
        rem     t2, t0, t1
        bne     t2, zero, fail

        ; Upper multiply products
        li      t0, -2
        li      t1, 3
        mulh    t2, t0, t1
        li      t3, -1
        bne     t2, t3, fail

        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    sim, res = _run_asm(src)
    assert res.halted and res.exit_code == 0


def test_bitmanip_and_bitfield() -> None:
    src = """
    _start:
        clz     t0, zero
        li      t1, 32
        bne     t0, t1, fail

        ctz     t0, zero
        bne     t0, t1, fail

        li      t2, 0x12345678
        rev     t3, t2
        li      t4, 0x78563412
        bne     t3, t4, fail

        bfextu  t3, t2, 16, 8       ; 0x34
        li      t4, 0x34
        bne     t3, t4, fail

        li      t2, 0x00000080
        bfexts  t3, t2, 0, 8        ; -128
        li      t4, -128
        bne     t3, t4, fail

        li      t2, 0x80000001
        rol     t3, t2, t4          ; test shift masking
        rori    t3, t2, 1           ; 0xC0000000
        li      t4, 0xC0000000
        bne     t3, t4, fail

        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    _, res = _run_asm(src)
    assert res.halted and res.exit_code == 0


def test_dsp_saturating_and_accumulator() -> None:
    src = """
    _start:
        ; Q15MUL edge case: -32768 * -32768 -> saturate to 0x7FFFFFFF
        li      t0, 0x8000
        q15mul  t1, t0, t0
        li      t2, 0x7FFFFFFF
        bne     t1, t2, fail

        ; QSUB unsigned clamp at 0
        li      t0, 10
        li      t1, 50
        qsubu   t2, t0, t1
        bnez    t2, fail

        ; Packed QADD16
        li      t0, (32000 << 16) | (-32000 & 0xFFFF)
        li      t1, (1000 << 16) | (-1000 & 0xFFFF)
        qadd16  t2, t0, t1
        li      t3, (32767 << 16) | (-32768 & 0xFFFF)
        bne     t2, t3, fail

        ; 64-bit accumulator carry check
        clracc
        li      t0, 0x40000000
        li      t1, 8
        maccu   t0, t1              ; 0x2_0000_0000 -> ACC_HI=2, ACC_LO=0
        mfacclo t2
        mfacchi t3
        bnez    t2, fail
        li      t4, 2
        bne     t3, t4, fail

        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    _, res = _run_asm(src)
    assert res.halted and res.exit_code == 0


def test_atomics_lr_sc_and_amos() -> None:
    src = """
    .data
        .align 2
    lock_word: .word 10

    .text
    _start:
        la      t0, lock_word
        ; Successful LR/SC
        lr.w    t1, (t0)
        addi    t1, t1, 5
        sc.w    t2, t1, (t0)
        bnez    t2, fail            ; t2 == 0 means success
        lw      t3, 0(t0)
        li      t4, 15
        bne     t3, t4, fail

        ; Invalidated LR/SC due to intervening SW
        lr.w    t1, (t0)
        li      t5, 99
        sw      t5, 0(t0)
        sc.w    t2, t1, (t0)
        li      t4, 1
        bne     t2, t4, fail            ; t2 == 1 means failed!

        ; AMOADD returns old value and stores sum
        li      t5, 1
        amoadd.w t1, t5, (t0)
        li      t4, 99
        bne     t1, t4, fail
        lw      t3, 0(t0)
        li      t4, 100
        bne     t3, t4, fail

        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    _, res = _run_asm(src)
    assert res.halted and res.exit_code == 0


def test_fpu_extension_and_disabled_trap() -> None:
    src = """
    _start:
        li      t0, 9
        fcvt.s.w fa0, t0
        fsqrt.s  fa1, fa0           ; 3.0
        li      t1, 2
        fcvt.s.w fa2, t1
        fmul.s   fa3, fa1, fa2      ; 6.0
        fcvt.w.s a0, fa3
        li      t2, 6
        bne     a0, t2, fail
        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    _, res_ok = _run_asm(src, enable_fpu=True)
    assert res_ok.halted and res_ok.exit_code == 0

    # Without FPU, first F instruction must raise EXC_ILLEGAL_INSTR (cause=2)
    trap_src = """
    _start:
        la      t0, trap_handler
        csrw    vtbase, t0
        fcvt.s.w fa0, zero
        li      a0, 1
        halt
    trap_handler:
        csrr    t0, ecause
        li      t1, 2
        bne     t0, t1, bad
        li      a0, 0
        halt
    bad:
        li      a0, 9
        halt
    """
    _, res_trap = _run_asm(trap_src, enable_fpu=False)
    assert res_trap.halted and res_trap.exit_code == 0


def test_zero_and_ones_illegal_and_priv_violations() -> None:
    src = """
    _start:
        la      t0, trap_handler
        csrw    vtbase, t0
        .word   0x00000000          ; Must trap with cause=2, etval=0
        .word   0xFFFFFFFF          ; Must trap with cause=2, etval=0xFFFFFFFF

        ; Drop to User mode and execute WFI -> EXC_PRIV_VIOLATION (9)
        la      t0, user_entry
        csrw    epc, t0
        li      t0, 0               ; PRIV=0
        csrw    epsw, t0
        eret
    user_entry:
        wfi                         ; Must trap with cause=9!
        li      a0, 99
        halt

    trap_handler:
        csrr    t0, ecause
        li      t1, 9
        beq     t0, t1, got_priv
        li      t1, 2
        bne     t0, t1, bad
        ; Advance past illegal 0x00000000 or 0xFFFFFFFF
        csrr    t0, epc
        addi    t0, t0, 4
        csrw    epc, t0
        eret
    got_priv:
        li      a0, 0
        halt
    bad:
        li      a0, 5
        halt
    """
    sim, res = _run_asm(src)
    assert res.halted and res.exit_code == 0
    assert sim.traps == 3


def test_nested_priority_interrupts_and_wfi_wakeup() -> None:
    src = """
    _start:
        la      t0, vt
        ori     t0, t0, 1
        csrw    vtbase, t0

        ; Set IRQ0 priority=3, IRQ1 priority=8
        li      t0, 0x00000083
        csrw    irq_prio0, t0

        ; Enable IRQ0 and IRQ1
        li      t0, 0x3
        csrw    irq_en, t0

        ; Arm timer +10 cycles
        rdtime  t0
        addi    t0, t0, 10
        csrw    timecmp, t0
        csrw    timecmph, zero

        ; Raise SW_IRQ (IRQ1) while IE=1 & PRIV=1 -> IRQ1 (prio 8) beats IRQ0
        li      t0, 0x3             ; PSW.IE=1, PSW.PRIV=1
        csrw    psw, t0
        li      t0, 0x2
        csrw    irq_pend, t0        ; Fires IRQ1 immediately!

        ; Now enter WFI waiting for IRQ0 timer fast-forward
        wfi
        li      a0, 0
        halt

    .align 4
    vt:
        j       bad                 ; 0: sync
        .space  15 * 4
        j       irq0_h              ; 16: IRQ0
        j       irq1_h              ; 17: IRQ1

    irq1_h:
        ; Acknowledge & clear SW_IRQ
        csrr    t0, irq_ack
        li      t1, 1
        bne     t0, t1, bad
        csrci   irq_pend, 2
        addi    s0, s0, 1
        eret

    irq0_h:
        li      t0, -1
        csrw    timecmph, t0
        csrw    timecmp, t0
        addi    s1, s1, 1
        eret

    bad:
        li      a0, 4
        halt
    """
    sim, res = _run_asm(src)
    assert res.halted and res.exit_code == 0
    assert sim.gpr[8] == 1  # s0 = IRQ1 count
    assert sim.gpr[9] == 1  # s1 = IRQ0 count


def test_auto_sp_swap_and_mpu_priority_and_lock() -> None:
    src = """
    _start:
        li      sp, 0x10002000
        csrw    ksp, sp
        la      t0, trap
        csrw    vtbase, t0

        ; Region 0 (highest priority): guard page 0x10003400..0x100034FF -> NO USER, LOCK=1
        ; Program limit BEFORE locking base!
        li      t0, 0x10003400
        csrw    mpu_limit0, t0
        li      t0, 0x10003400 | 0x43  ; EN|R|LOCK (no USER, no W)
        csrw    mpu_base0, t0
        ; Attempt overwrite locked Region 0 -> must be ignored!
        li      t0, 0x10003400 | 0x1F
        csrw    mpu_base0, t0

        ; Region 1: code 0x00000000..0x00000FFF User RX
        li      t0, 0x00000000 | 0x1B
        csrw    mpu_base1, t0
        li      t0, 0x00000F00
        csrw    mpu_limit1, t0

        ; Region 2: broad User RAM 0x10003000..0x10003FFF User RW
        li      t0, 0x10003000 | 0x17
        csrw    mpu_base2, t0
        li      t0, 0x10003F00
        csrw    mpu_limit2, t0
        mpu.inv

        li      t0, 0x10003F00
        csrw    usp, t0
        la      t0, user_code
        csrw    epc, t0
        li      t0, 0x18              ; MPU_EN | AUTO_SP, PRIV=0
        csrw    epsw, t0
        eret

    user_code:
        ; SP should be USP (0x10003F00)
        mv      s0, sp
        syscall 1                   ; Kernel verifies sp==KSP and returns
        ; Back in user mode: SP still 0x10003F00!
        bne     sp, s0, user_fail
        ; Now read inside locked guard page 0x10003400 (overridden by Region 0) -> MPU fault!
        li      t1, 0x10003400
        lw      t2, 0(t1)
    user_fail:
        syscall 99

    trap:
        csrr    t0, ecause
        li      t1, 8
        beq     t0, t1, on_sys
        li      t1, 10
        beq     t0, t1, on_mpu
        li      a0, 5
        halt
    on_sys:
        ; Verify SP automatically swapped to KSP=0x10002000
        li      t2, 0x10002000
        bne     sp, t2, bad_trap
        csrr    t0, epc
        addi    t0, t0, 4
        csrw    epc, t0
        eret
    on_mpu:
        csrr    t0, etval
        li      t1, 0x10003400
        bne     t0, t1, bad_trap
        li      a0, 0
        halt
    bad_trap:
        li      a0, 7
        halt
    """
    sim, res = _run_asm(src)
    assert res.halted and res.exit_code == 0
    assert sim.gpr[8] == 0x10003F00  # User sp observed
    assert sim.csrs[sim.CSR_MPU_CFG] & 0x0FF0 == 0x0010  # fault_kind=1(R), region=0


def test_examples_end_to_end() -> None:
    root = Path(__file__).resolve().parent.parent
    for fname, expected_substr in [
        ("examples/hello_uart.s", "PASS"),
        ("examples/rtos_preempt_demo.s", "Caught MPU Fault on Kernel RAM -> PASS"),
        ("examples/dsp_fir_demo.s", ""),
    ]:
        src = (root / fname).read_text(encoding="utf-8")
        _, res = _run_asm(src)
        assert res.halted and res.exit_code == 0, f"{fname} failed: {res}"
        if expected_substr:
            assert expected_substr in res.uart_output
