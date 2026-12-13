"""Encoding verification, collision checks, and assembler<->disassembler round-trip tests."""

from __future__ import annotations

import struct
import pytest

from manuscript.assembler import Assembler, AssemblyError
from manuscript.codegen import generate_c_headers, generate_systemverilog_package
from manuscript.disassembler import Disassembler
from manuscript.isa import load_isa_spec


def test_isa_spec_zero_collisions_and_reserved_traps() -> None:
    spec = load_isa_spec()
    assert spec.isa_short == "MS32"
    assert len(spec.instructions) >= 140
    assert spec.decode_word(0x00000000) is None
    assert spec.decode_word(0xFFFFFFFF) is None


def test_invariant_register_bit_slices() -> None:
    """Verify rd=[25:21], rs1=[20:16], rs2=[15:11] holds across all formats."""
    asm = Assembler()
    samples = [
        ("add r7, r12, r25", 7, 12, 25),
        ("mul r7, r12, r25", 7, 12, 25),
        ("qadd r7, r12, r25", 7, 12, 25),
        ("addi r7, r12, -123", 7, 12, None),
        ("lw r7, 16(r12)", 7, 12, None),
        ("sw r25, 16(r12)", None, 12, 25),
        ("beq r12, r25, 0", None, 12, 25),
        ("slli r7, r12, 5", 7, 12, None),
        ("csrrw r7, kscratch0, r12", 7, 12, None),
        ("jal r7, 0", 7, None, None),
        ("lui r7, 0x12345", 7, None, None),
    ]
    for src, exp_rd, exp_rs1, exp_rs2 in samples:
        word = struct.unpack("<I", asm.assemble(src).flat_bytes())[0]
        if exp_rd is not None:
            assert ((word >> 21) & 0x1F) == exp_rd, src
        if exp_rs1 is not None:
            assert ((word >> 16) & 0x1F) == exp_rs1, src
        if exp_rs2 is not None:
            assert ((word >> 11) & 0x1F) == exp_rs2, src


ROUND_TRIP_SAMPLES = [
        "add t0, a0, s1",
        "sub t0, a0, s1",
        "and t0, a0, s1",
        "or t0, a0, s1",
        "xor t0, a0, s1",
        "nor t0, a0, s1",
        "sll t0, a0, s1",
        "srl t0, a0, s1",
        "sra t0, a0, s1",
        "slt t0, a0, s1",
        "sltu t0, a0, s1",
        "seq t0, a0, s1",
        "sne t0, a0, s1",
        "sge t0, a0, s1",
        "sgeu t0, a0, s1",
        "mul t0, a0, s1",
        "mulh t0, a0, s1",
        "mulhsu t0, a0, s1",
        "mulhu t0, a0, s1",
        "div t0, a0, s1",
        "divu t0, a0, s1",
        "rem t0, a0, s1",
        "remu t0, a0, s1",
        "clz t0, a0",
        "ctz t0, a0",
        "popcnt t0, a0",
        "rev t0, a0",
        "bitrev t0, a0",
        "sext.b t0, a0",
        "sext.h t0, a0",
        "zext.h t0, a0",
        "rol t0, a0, s1",
        "ror t0, a0, s1",
        "andn t0, a0, s1",
        "orn t0, a0, s1",
        "xnor t0, a0, s1",
        "min t0, a0, s1",
        "max t0, a0, s1",
        "minu t0, a0, s1",
        "maxu t0, a0, s1",
        "bset t0, a0, s1",
        "bclr t0, a0, s1",
        "binv t0, a0, s1",
        "bext t0, a0, s1",
        "qadd t0, a0, s1",
        "qsub t0, a0, s1",
        "qaddu t0, a0, s1",
        "qsubu t0, a0, s1",
        "q15mul t0, a0, s1",
        "q31mul t0, a0, s1",
        "add16 t0, a0, s1",
        "sub16 t0, a0, s1",
        "qadd16 t0, a0, s1",
        "qsub16 t0, a0, s1",
        "dot16 t0, a0, s1",
        "macc a0, s1",
        "msub a0, s1",
        "maccu a0, s1",
        "msubu a0, s1",
        "clracc",
        "mfacclo t0",
        "mfacchi t0",
        "mtacclo a0",
        "mtacchi a0",
        "slli t0, a0, 17",
        "srli t0, a0, 31",
        "srai t0, a0, 0",
        "rori t0, a0, 13",
        "bseti t0, a0, 7",
        "bclri t0, a0, 7",
        "binvi t0, a0, 7",
        "bexti t0, a0, 7",
        "bfextu t0, a0, 5, 12",
        "bfexts t0, a0, 3, 16",
        "movhi t0, 0xCAFE",
        "addi t0, a0, -32768",
        "slti t0, a0, 32767",
        "sltiu t0, a0, -1",
        "andi t0, a0, 0xABCD",
        "ori t0, a0, 0x1234",
        "xori t0, a0, 0xFFFF",
        "lui t0, 0xABCDE",
        "auipc t0, 0x10",
        "lb t0, -4(sp)",
        "lbu t0, 12(sp)",
        "lh t0, -100(sp)",
        "lhu t0, 200(sp)",
        "lw t0, 32764(sp)",
        "sb t0, -1(sp)",
        "sh t0, 2(sp)",
        "sw t0, -32768(sp)",
        "jal ra, 0",
        "beq a0, s1, 0",
        "bne a0, s1, 0",
        "blt a0, s1, 0",
        "bge a0, s1, 0",
        "bltu a0, s1, 0",
        "bgeu a0, s1, 0",
        "jalr ra, 16(t0)",
        "lr.w.aq t0, (a0)",
        "sc.w.rl t0, a1, (a0)",
        "amoswap.w.aqrl t0, a1, (a0)",
        "amoadd.w t0, a1, (a0)",
        "amoand.w t0, a1, (a0)",
        "amoor.w t0, a1, (a0)",
        "amoxor.w t0, a1, (a0)",
        "amomin.w t0, a1, (a0)",
        "amomax.w t0, a1, (a0)",
        "amominu.w t0, a1, (a0)",
        "amomaxu.w t0, a1, (a0)",
        "csrrw t0, psw, a0",
        "csrrs t0, epc, a0",
        "csrrc t0, irq_en, a0",
        "csrrwi t0, kscratch0, 15",
        "csrrsi t0, kscratch1, 31",
        "csrrci t0, kscratch2, 1",
        "eret",
        "wfi",
        "fence rw, iorw",
        "fence.i",
        "mpu.inv",
        "halt",
        "syscall 1234",
        "break 42",
        "flw fa0, -8(sp)",
        "fsw fa1, 12(sp)",
        "fadd.s fa0, fa1, fa2",
        "fsub.s fa0, fa1, fa2",
        "fmul.s fa0, fa1, fa2",
        "fdiv.s fa0, fa1, fa2",
        "fsqrt.s fa0, fa1",
        "fmin.s fa0, fa1, fa2",
        "fmax.s fa0, fa1, fa2",
        "fsgnj.s fa0, fa1, fa2",
        "fsgnjn.s fa0, fa1, fa2",
        "fsgnjx.s fa0, fa1, fa2",
        "feq.s t0, fa1, fa2",
        "flt.s t0, fa1, fa2",
        "fle.s t0, fa1, fa2",
        "fcvt.w.s t0, fa1",
        "fcvt.wu.s t0, fa1",
        "fcvt.s.w fa0, a0",
        "fcvt.s.wu fa0, a0",
        "fmv.x.w t0, fa1",
        "fmv.w.x fa0, a0",
        "fclass.s t0, fa1",
]


@pytest.mark.parametrize("line", ROUND_TRIP_SAMPLES)
def test_instruction_round_trip(line: str) -> None:
    asm = Assembler()
    dis = Disassembler()
    b1 = asm.assemble(line).flat_bytes()
    assert len(b1) == 4
    w1 = struct.unpack("<I", b1)[0]
    text = dis.disassemble_word(w1, pc=0)
    b2 = asm.assemble(text).flat_bytes()
    w2 = struct.unpack("<I", b2)[0]
    assert w1 == w2, f"Mismatch on {line!r} -> {text!r}"


def test_round_trip_covers_every_spec_instruction() -> None:
    spec = load_isa_spec()
    tested = set()
    for line in ROUND_TRIP_SAMPLES:
        mnem = line.split()[0].lower()
        for suffix in (".aqrl", ".aq", ".rl"):
            if mnem.endswith(suffix):
                mnem = mnem[: -len(suffix)]
        tested.add(mnem)
    spec_mnems = {inst.mnemonic for inst in spec.instructions}
    missing = spec_mnems - tested
    assert not missing, f"Instructions missing from round-trip suite: {sorted(missing)}"


def test_branches_jumps_and_pseudos() -> None:
    src = """
    .text
    _start:
        nop
        li      t0, 0xDEADBEEF
        li      t1, 42
        not     t2, t1
        neg     t3, t1
        bgt     t0, t1, fwd
        ble     t1, t0, fwd
        bgtu    t0, t1, fwd
        bleu    t1, t0, fwd
    1:
        beqz    r0, 1f
        j       1b
    1:
    fwd:
        auipc   t4, %pcrel_hi(target_sym)
        addi    t4, t4, %pcrel_lo(target_sym)
        call    subr
        halt
    subr:
        ret
    .align 2
    target_sym:
        .word 0x12345678
    """
    asm = Assembler(base_addr=0x10000000)
    img = asm.assemble(src)
    assert img.entry_addr == 0x10000000
    assert "target_sym" in img.symbols
    hex_out = img.to_verilog_hex()
    assert len(hex_out.strip().splitlines()) >= 10
    ms32x = img.to_ms32x()
    assert ms32x[:4] == b"MS32"


def test_assembler_range_and_alignment_errors() -> None:
    asm = Assembler()
    with pytest.raises(AssemblyError):
        asm.assemble("addi t0, t1, 40000")
    with pytest.raises(AssemblyError):
        asm.assemble("bfextu t0, t1, 0, 33")
    with pytest.raises(AssemblyError):
        asm.assemble(".byte 1\nnop")
    with pytest.raises(AssemblyError):
        asm.assemble("dup: nop\ndup: nop")


def test_codegen_headers_contain_contract_symbols() -> None:
    sv = generate_systemverilog_package()
    assert "package ms32_isa_pkg;" in sv
    assert "OP_ALU_R" in sv
    assert "EXC_MPU_FAULT" in sv
    assert "CSR_VTBASE" in sv

    csr_h, abi_h = generate_c_headers()
    assert "#define MS32_CSR_VTBASE" in csr_h
    assert "#define MS32_EXC_MPU_FAULT" in csr_h
    assert "#define MS32_CTX_FRAME_SIZE" in abi_h
