"""Tests for ELF32 emitter/loader, Gowin .mi, RTL cosim, CRTG fuzzer, coverage, and GDB RSP."""

from __future__ import annotations

from pathlib import Path
import pytest

from manuscript.assembler import Assembler
from manuscript.cosim import compare_commit_streams, load_commits_jsonl, save_commits_jsonl
from manuscript.disassembler import Disassembler
from manuscript.elf import parse_elf32
from manuscript.fuzzer import CoverageAnalyzer, RandomProgramGenerator
from manuscript.gdbstub import GDBSession, encode_rsp_packet, rsp_checksum
from manuscript.simulator import CommitRecord, ManuscriptSimulator


def test_elf32_roundtrip_and_gowin_mi(tmp_path: Path) -> None:
    src = """
    .text
    .global _start
    _start:
        la      a0, msg
        li      a1, 0x12345678
        li      a0, 0
        halt
    .rodata
    msg:
        .asciz "TangPrimer25K"
    """
    img = Assembler(base_addr=0x10000000).assemble(src)
    elf_bytes = img.to_elf32()
    parsed = parse_elf32(elf_bytes)
    assert parsed.entry_addr == 0x10000000
    assert parsed.symbols["_start"] == 0x10000000
    assert "msg" in parsed.symbols

    # Execute ELF32 directly on simulator
    sim = ManuscriptSimulator()
    sim.load_bytes(elf_bytes)
    res = sim.run()
    assert res.halted and res.exit_code == 0
    assert sim.gpr[11] == 0x12345678  # a1

    # Disassemble ELF32 .text segment cleanly
    dis = Disassembler()
    words = dis.disassemble_bytes(parsed.segments[0][2], base_addr=parsed.segments[0][0])
    assert any("halt" in line[2] for line in words)

    # Verify Gowin EDA .mi format
    mi_text = img.to_gowin_mi(depth=64)
    lines = mi_text.strip().splitlines()
    assert lines[0] == "#File_format=Hex"
    assert lines[1] == "#Address_depth=64"
    assert lines[2] == "#Data_width=32"
    assert len(lines) == 3 + 64


def test_cosim_exact_match_and_divergence_detection(tmp_path: Path) -> None:
    src = """
    _start:
        li      t0, 10
        addi    t1, t0, 5
        li      a0, 0
        halt
    """
    img = Assembler().assemble(src)
    sim = ManuscriptSimulator(record_commits=True)
    sim.load_image(img)
    res = sim.run()
    assert res.halted and len(sim.commits) == 4

    golden_path = tmp_path / "golden.jsonl"
    rtl_path = tmp_path / "rtl.jsonl"
    save_commits_jsonl(sim.commits, golden_path)
    save_commits_jsonl(sim.commits, rtl_path)

    golden = load_commits_jsonl(golden_path)
    rtl = load_commits_jsonl(rtl_path)
    ok_rep = compare_commit_streams(golden, rtl)
    assert ok_rep.matched
    assert ok_rep.commits_compared == 4

    # Inject single-bit RTL rd_val bug at commit #1
    rtl_buggy = list(rtl)
    rtl_buggy[1] = CommitRecord(
        cycle=rtl[1].cycle,
        pc=rtl[1].pc,
        word=rtl[1].word,
        mnemonic=rtl[1].mnemonic,
        priv=rtl[1].priv,
        rd=rtl[1].rd,
        rd_val=rtl[1].rd_val ^ 0x1,
    )
    bad_rep = compare_commit_streams(golden, rtl_buggy)
    assert not bad_rep.matched
    assert bad_rep.mismatch is not None
    assert bad_rep.mismatch.index == 1
    assert bad_rep.mismatch.field == "rd_val"


def test_crtg_fuzzer_multi_seed_and_coverage() -> None:
    all_commits: list[CommitRecord] = []
    for seed in (101, 202, 303):
        src = RandomProgramGenerator(seed=seed, include_fpu=True).generate(count=350)
        img = Assembler().assemble(src)
        sim = ManuscriptSimulator(enable_fpu=True, record_commits=True)
        sim.load_image(img)
        res = sim.run(max_steps=10_000)
        assert res.halted and res.exit_code == 0, f"Seed {seed} failed: {res}"
        all_commits.extend(sim.commits)

    cov = CoverageAnalyzer().analyze(all_commits)
    assert cov.overall_pct >= 75.0
    assert cov.raw_hazards_observed >= 150
    assert len(cov.rd_written) >= 25


def test_gdb_rsp_session_step_break_mem_reg() -> None:
    src = """
    _start:
        li      t0, 0x11
        li      t1, 0x22
        add     t2, t0, t1
        li      a0, 0
        halt
    """
    img = Assembler().assemble(src)
    sim = ManuscriptSimulator()
    sim.load_image(img)
    gdb = GDBSession(sim)

    assert "swbreak+" in gdb.handle_packet("qSupported")
    assert gdb.handle_packet("?") == "S05"
    assert gdb.handle_packet("s") == "S05"  # executed li t0, 0x11
    assert sim.gpr[5] == 0x11

    # Read register t0 (r5) via 'p5'
    assert gdb.handle_packet("p5") == "11000000"

    # Set SW breakpoint at add t2, t0, t1 (pc=8) and continue
    assert gdb.handle_packet("Z0,8,4") == "OK"
    assert gdb.handle_packet("c") == "S05"
    assert sim.pc == 8
    assert sim.gpr[6] == 0x22

    # Remove breakpoint and continue to halt
    assert gdb.handle_packet("z0,8,4") == "OK"
    assert gdb.handle_packet("c") == "W00"
    assert sim.gpr[7] == 0x33

    # Verify checksum framing helper
    pkt = encode_rsp_packet("OK")
    assert pkt == f"$OK#{rsp_checksum('OK')}".encode("ascii")


def test_codegen_all_outputs_and_spec_doc_in_sync(tmp_path: Path) -> None:
    from manuscript.codegen import write_generated_headers
    from manuscript.docgen import generate_reference_manual

    generated = write_generated_headers(tmp_path)
    names = {p.name for p in generated}
    assert names == {
        "ms32_isa_pkg.sv",
        "ms32_decoder_ref.sv",
        "ms32_decoder_sva.svh",
        "ms32_csr.h",
        "ms32_abi.h",
        "ms32_intrinsics.h",
        "nucleus_tang_primer_25k.ld",
    }
    for p in generated:
        assert p.stat().st_size > 500

    root = Path(__file__).resolve().parent.parent
    spec_doc = (root / "docs" / "SPECIFICATION.md").read_text(encoding="utf-8")
    assert spec_doc == generate_reference_manual()
