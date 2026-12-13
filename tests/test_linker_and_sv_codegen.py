"""Tests for multi-module linker (ms32-ld) and SystemVerilog reference decoder/SVA codegen."""

from __future__ import annotations

import re
from pathlib import Path
import pytest

from manuscript.codegen import (
    generate_sv_decoder,
    generate_sva_assertions,
    generate_systemverilog_package,
    write_generated_headers,
)
from manuscript.linker import LinkError, Linker, LinkerConfig
from manuscript.simulator import ManuscriptSimulator


def test_multi_module_rtos_kernel_stack_link_and_run() -> None:
    root = Path(__file__).resolve().parent.parent
    stack_dir = root / "examples" / "rtos_kernel_stack"
    files = [
        stack_dir / "crt0.s",
        stack_dir / "uart_drv.s",
        stack_dir / "sched.s",
        stack_dir / "kernel_main.s",
    ]
    linker = Linker()
    res = linker.link_files(
        files,
        config=LinkerConfig(base_addr=0x00000000, ram_base=0x10000000, stack_top=0x10018000),
    )
    assert res.bsram_18k_blocks >= 1
    assert "0x10000000" in res.linker_map
    assert "sched_pick_highest" in res.image.symbols

    elf_bytes = res.image.to_elf32()
    sim = ManuscriptSimulator()
    sim.load_bytes(elf_bytes)
    sim_res = sim.run(max_steps=10_000)
    assert sim_res.halted and sim_res.exit_code == 0
    assert "[KERNEL] Multi-module linked MS32 boot OK" in sim_res.uart_output
    assert "[SCHED] Syscall handled across modules" in sim_res.uart_output
    assert "[SCHED] Clean user task exit after tick_count > 0" in sim_res.uart_output


def test_linker_rejects_duplicate_globals_and_isolates_locals() -> None:
    mod_a = """
    .text
    .global _start
    _start:
        call helper
        li a0, 0
        halt
    local_lbl:
        nop
    """
    mod_b = """
    .text
    .global helper
    helper:
        j local_lbl
    local_lbl:
        ret
    """
    linker = Linker()
    res = linker.link_sources([("a.s", mod_a), ("b.s", mod_b)])
    sim = ManuscriptSimulator()
    sim.load_image(res.image)
    out = sim.run()
    assert out.halted and out.exit_code == 0

    dup_b = ".text\n.global _start\n_start: nop\n"
    with pytest.raises(LinkError, match="Multiple definition"):
        linker.link_sources([("a.s", mod_a), ("dup.s", dup_b)])


def test_generated_sv_decoder_symbols_match_isa_pkg(tmp_path: Path) -> None:
    paths = write_generated_headers(tmp_path)
    names = {p.name: p for p in paths}
    assert "ms32_decoder_ref.sv" in names
    assert "ms32_decoder_sva.svh" in names

    pkg = generate_systemverilog_package()
    dec = generate_sv_decoder()
    sva = generate_sva_assertions()

    defined_params = set(re.findall(r"localparam\s+logic\s*(?:\[[^\]]+\])?\s+(\w+)\s*=", pkg))
    used_ops = set(re.findall(r"\b((?:OP|F11|F6|AMO|CSR4|SYS4)_\w+)\b", dec))
    missing = used_ops - defined_params
    assert not missing, f"SV decoder references undefined package constants: {sorted(missing)}"
    assert "assert property" in sva
