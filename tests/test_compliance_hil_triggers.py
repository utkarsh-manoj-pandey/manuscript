"""Compliance tests for Hardware Triggers, FCSR sticky flags, Boot ROM XIP, and Dual-Board HIL."""

from __future__ import annotations

from pathlib import Path

from manuscript.assembler import Assembler
from manuscript.simulator import ManuscriptSimulator


def test_fcsr_ieee754_sticky_exception_flags() -> None:
    src = """
    _start:
        csrw    fcsr, zero
        ; 1. Divide by zero (1.0 / 0.0 -> DZ=0x08)
        li      t0, 0x3F800000      ; 1.0f
        fmv.w.x fa0, t0
        fmv.w.x fa1, zero
        fdiv.s  fa2, fa0, fa1
        csrr    t1, fcsr
        andi    t2, t1, 0x08
        beqz    t2, fail

        ; 2. Invalid op (sqrt(-1.0) -> NV=0x10)
        li      t0, 0xBF800000      ; -1.0f
        fmv.w.x fa0, t0
        fsqrt.s fa1, fa0
        csrr    t1, fcsr
        andi    t2, t1, 0x10
        beqz    t2, fail

        ; 3. Inexact conversion (1.5f -> int 1 -> NX=0x01)
        csrw    fcsr, zero
        li      t0, 0x3FC00000      ; 1.5f
        fmv.w.x fa0, t0
        fcvt.w.s t3, fa0
        li      t4, 1
        bne     t3, t4, fail
        csrr    t1, fcsr
        andi    t2, t1, 0x01
        beqz    t2, fail

        li      a0, 0
        halt
    fail:
        li      a0, 1
        halt
    """
    img = Assembler().assemble(src)
    sim = ManuscriptSimulator(enable_fpu=True)
    sim.load_image(img)
    res = sim.run()
    assert res.halted and res.exit_code == 0


def test_hardware_debug_trigger_watchpoint_and_exec() -> None:
    src = """
    .data
    watch_var: .word 0
    .text
    _start:
        la      t0, trap_h
        csrw    vtbase, t0

        ; Arm Trigger 0 as Write Watchpoint on watch_var (action=0 -> EXC_BREAKPOINT)
        csrw    tselect, zero
        la      t1, watch_var
        csrw    tdata2, t1
        movhi   t2, 0x2000          ; type=2 (mcontrol)
        ori     t2, t2, 0x0002      ; bit 1 = store match
        csrw    tdata1, t2

        li      t3, 0xAA55
        sw      t3, 0(t1)           ; MUST trigger EXC_BREAKPOINT (cause=3)!
        li      a0, 1
        halt

    trap_h:
        csrr    t0, ecause
        li      t4, 3               ; EXC_BREAKPOINT
        bne     t0, t4, bad
        csrr    t0, etval
        la      t1, watch_var
        bne     t0, t1, bad
        li      a0, 0
        halt
    bad:
        li      a0, 9
        halt
    """
    img = Assembler().assemble(src)
    sim = ManuscriptSimulator()
    sim.load_image(img)
    res = sim.run()
    assert res.halted and res.exit_code == 0


def test_boot_rom_xip_relocation_demo() -> None:
    root = Path(__file__).resolve().parent.parent
    src = (root / "examples" / "boot_rom_xip.s").read_text(encoding="utf-8")
    img = Assembler(base_addr=0x00000000).assemble(src)
    sim = ManuscriptSimulator()
    sim.load_image(img)
    res = sim.run()
    assert res.halted and res.exit_code == 0
    assert "Jumping to ITCM 0x10000000" in res.uart_output
    assert sim.gpr[19] == 0x123  # s5 (r19) set inside relocated ITCM payload!


def test_dual_tang_primer_25k_hil_pingpong() -> None:
    """Interleave two ManuscriptSimulators over PMOD HIL_LINK (0xF0008000) + IRQ7."""
    root = Path(__file__).resolve().parent.parent
    src = (root / "examples" / "dual_board_hil_pingpong.s").read_text(encoding="utf-8")
    img = Assembler().assemble(src)

    board0 = ManuscriptSimulator(board_id=0)
    board1 = ManuscriptSimulator(board_id=1)
    board0.connect_hil_peer(board1)
    board0.load_image(img)
    board1.load_image(img)

    # Interleave cycle-by-cycle like two live FPGA boards running concurrently
    for _ in range(5000):
        if not board1.halted:
            board1.step()
        if not board0.halted:
            board0.step()
        if board0.halted and board1.halted:
            break

    assert board0.halted and board0.exit_code == 0
    assert board1.halted and board1.exit_code == 0
    assert "Received PONG via IRQ_HIL_LINK -> PASS" in board0.uart_tx.decode("latin-1")
    assert "Received PING & Sent PONG via IRQ_HIL_LINK -> PASS" in board1.uart_tx.decode("latin-1")
