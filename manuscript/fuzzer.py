"""Constrained-Random Test Generator (CRTG) and Functional Coverage Analyzer for MS32."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from manuscript.isa import ISASpec, load_isa_spec
from manuscript.simulator import CommitRecord


@dataclass
class CoverageReport:
    unique_mnemonics_hit: set[str] = field(default_factory=set)
    total_spec_mnemonics: int = 0
    mandatory_mnemonics_total: int = 0
    mandatory_mnemonics_hit: set[str] = field(default_factory=set)
    rd_written: set[int] = field(default_factory=set)
    raw_hazards_observed: int = 0
    traps_observed: dict[int, int] = field(default_factory=dict)
    mem_ops_observed: dict[str, int] = field(default_factory=dict)

    @property
    def overall_pct(self) -> float:
        return (100.0 * len(self.unique_mnemonics_hit) / self.total_spec_mnemonics) if self.total_spec_mnemonics else 0.0

    @property
    def mandatory_pct(self) -> float:
        return (100.0 * len(self.mandatory_mnemonics_hit) / self.mandatory_mnemonics_total) if self.mandatory_mnemonics_total else 0.0


class CoverageAnalyzer:
    """Compute functional coverage metrics from simulator CommitRecord traces."""

    def __init__(self, spec: ISASpec | None = None) -> None:
        self.spec = spec or load_isa_spec()

    def analyze(self, commits: list[CommitRecord]) -> CoverageReport:
        mandatory = {i.mnemonic for i in self.spec.instructions if self.spec.extensions[i.ext]["mandatory"]}
        rep = CoverageReport(
            total_spec_mnemonics=len(self.spec.instructions),
            mandatory_mnemonics_total=len(mandatory),
        )
        prev_rd = 0
        for rec in commits:
            if rec.trap:
                rep.traps_observed[rec.trap_cause] = rep.traps_observed.get(rec.trap_cause, 0) + 1
                prev_rd = 0
                continue
            if rec.mnemonic in self.spec.instructions_by_mnemonic:
                rep.unique_mnemonics_hit.add(rec.mnemonic)
                if rec.mnemonic in mandatory:
                    rep.mandatory_mnemonics_hit.add(rec.mnemonic)
            if rec.rd != 0:
                rep.rd_written.add(rec.rd)
            if rec.mem_op:
                rep.mem_ops_observed[rec.mem_op] = rep.mem_ops_observed.get(rec.mem_op, 0) + 1

            decoded = self.spec.decode_word(rec.word)
            if decoded is not None and prev_rd != 0:
                _, fields = decoded
                if fields.get("rs1") == prev_rd or fields.get("rs2") == prev_rd:
                    rep.raw_hazards_observed += 1
            prev_rd = rec.rd
        return rep


class RandomProgramGenerator:
    """Constrained-random self-terminating Manuscript-32 stress program generator."""

    _R_ALU = ["add", "sub", "and", "or", "xor", "nor", "sll", "srl", "sra", "slt", "sltu", "seq", "sne", "sge", "sgeu"]
    _R_MUL = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
    _R_BIT2 = ["rol", "ror", "andn", "orn", "xnor", "min", "max", "minu", "maxu", "bset", "bclr", "binv", "bext"]
    _R_BIT1 = ["clz", "ctz", "popcnt", "rev", "bitrev", "sext.b", "sext.h", "zext.h"]
    _R_DSP2 = ["qadd", "qsub", "qaddu", "qsubu", "q15mul", "q31mul", "add16", "sub16", "qadd16", "qsub16", "dot16"]
    _SH_1 = ["slli", "srli", "srai", "rori", "bseti", "bclri", "binvi", "bexti"]
    _I_ALU = ["addi", "slti", "sltiu", "andi", "ori", "xori"]
    _AMO2 = ["amoswap.w", "amoadd.w", "amoand.w", "amoor.w", "amoxor.w", "amomin.w", "amomax.w", "amominu.w", "amomaxu.w"]
    _FP_2 = ["fadd.s", "fsub.s", "fmul.s", "fdiv.s", "fmin.s", "fmax.s", "fsgnj.s", "fsgnjn.s", "fsgnjx.s"]
    _FP_CMP = ["feq.s", "flt.s", "fle.s"]

    def __init__(self, seed: int = 42, include_fpu: bool = True) -> None:
        self.rng = random.Random(seed)
        self.include_fpu = include_fpu

    def _pick_gpr(self, exclude_zero: bool = True) -> str:
        # Reserve r29 (t8) as scratch memory base pointer, r30 (s10) as checksum
        pool = list(range(1 if exclude_zero else 0, 29))
        return f"r{self.rng.choice(pool)}"

    def _pick_fpr(self) -> str:
        return f"f{self.rng.randint(0, 31)}"

    def generate(self, count: int = 250, scratch_base: int = 0x10002000) -> str:
        """Generate a valid randomized assembly stress program with register checksum exit."""
        lines: list[str] = [
            f"; Constrained-Random Manuscript-32 Stress Program (insns={count})",
            ".text",
            ".global _start",
            "_start:",
            "    clracc",
            f"    li      r29, 0x{scratch_base:08X}   ; Aligned scratch memory arena",
        ]
        # Seed registers with diverse corner values (0, -1, INT_MIN, INT_MAX, random)
        corner_vals = [0, 1, -1, 0x7FFFFFFF, 0x80000000, 0x12345678, 0xCAFEBABE, 0x00008000]
        for reg_i in range(1, 29):
            val = self.rng.choice(corner_vals) if reg_i <= 8 else self.rng.randint(-0x80000000, 0x7FFFFFFF)
            lines.append(f"    li      r{reg_i}, {val}")
            if self.include_fpu:
                lines.append(f"    fcvt.s.w f{reg_i}, r{reg_i}")

        lbl_idx = 0
        for step in range(count):
            cat = self.rng.choices(
                ["alu", "mul", "bit", "dsp", "sh", "imm", "mem", "amo", "branch", "fpu"],
                weights=[18, 10, 14, 14, 10, 10, 10, 6, 4, 4 if self.include_fpu else 0],
                k=1,
            )[0]

            rd = self._pick_gpr(exclude_zero=(step % 15 != 0))
            rs1 = self._pick_gpr(exclude_zero=False)
            rs2 = self._pick_gpr(exclude_zero=False)

            if cat == "alu":
                op = self.rng.choice(self._R_ALU)
                lines.append(f"    {op:<8s} {rd}, {rs1}, {rs2}")
            elif cat == "mul":
                op = self.rng.choice(self._R_MUL)
                lines.append(f"    {op:<8s} {rd}, {rs1}, {rs2}")
            elif cat == "bit":
                if self.rng.random() < 0.35:
                    op = self.rng.choice(self._R_BIT1)
                    lines.append(f"    {op:<8s} {rd}, {rs1}")
                else:
                    op = self.rng.choice(self._R_BIT2)
                    lines.append(f"    {op:<8s} {rd}, {rs1}, {rs2}")
            elif cat == "dsp":
                r = self.rng.random()
                if r < 0.65:
                    op = self.rng.choice(self._R_DSP2)
                    lines.append(f"    {op:<8s} {rd}, {rs1}, {rs2}")
                elif r < 0.85:
                    op = self.rng.choice(["macc", "msub", "maccu", "msubu"])
                    lines.append(f"    {op:<8s} {rs1}, {rs2}")
                else:
                    op = self.rng.choice(["mfacclo", "mfacchi"])
                    lines.append(f"    {op:<8s} {rd}")
            elif cat == "sh":
                if self.rng.random() < 0.25:
                    op = self.rng.choice(["bfextu", "bfexts"])
                    lsb = self.rng.randint(0, 31)
                    width = self.rng.randint(1, 32)
                    lines.append(f"    {op:<8s} {rd}, {rs1}, {lsb}, {width}")
                else:
                    op = self.rng.choice(self._SH_1)
                    sh = self.rng.randint(0, 31)
                    lines.append(f"    {op:<8s} {rd}, {rs1}, {sh}")
            elif cat == "imm":
                op = self.rng.choice(self._I_ALU)
                imm = self.rng.randint(0, 0xFFFF) if op in ("andi", "ori", "xori") else self.rng.randint(-32768, 32767)
                lines.append(f"    {op:<8s} {rd}, {rs1}, {imm}")
            elif cat == "mem":
                off = self.rng.randrange(0, 256, 4)
                op = self.rng.choice(["lw", "lh", "lhu", "lb", "lbu", "sw", "sh", "sb"])
                if op.startswith("l"):
                    lines.append(f"    {op:<8s} {rd}, {off}(r29)")
                else:
                    lines.append(f"    {op:<8s} {rs2}, {off}(r29)")
            elif cat == "amo":
                off = self.rng.randrange(0, 128, 4)
                lines.append(f"    addi    r28, r29, {off}")
                r = self.rng.random()
                if r < 0.3:
                    lines.append(f"    lr.w.aq {rd}, (r28)")
                    lines.append(f"    sc.w.rl {rd}, {rs2}, (r28)")
                else:
                    op = self.rng.choice(self._AMO2)
                    lines.append(f"    {op:<10s} {rd}, {rs2}, (r28)")
            elif cat == "branch":
                lbl = f"br_skip_{lbl_idx}"
                lbl_idx += 1
                op = self.rng.choice(["beq", "bne", "blt", "bge", "bltu", "bgeu"])
                lines.append(f"    {op:<8s} {rs1}, {rs2}, {lbl}")
                lines.append(f"    addi    {rd}, {rs1}, 1")
                lines.append(f"{lbl}:")
            elif cat == "fpu":
                fd, fs1, fs2 = self._pick_fpr(), self._pick_fpr(), self._pick_fpr()
                r = self.rng.random()
                if r < 0.65:
                    op = self.rng.choice(self._FP_2)
                    lines.append(f"    {op:<8s} {fd}, {fs1}, {fs2}")
                elif r < 0.85:
                    op = self.rng.choice(self._FP_CMP)
                    lines.append(f"    {op:<8s} {rd}, {fs1}, {fs2}")
                else:
                    lines.append(f"    fcvt.w.s {rd}, {fs1}")

        # Fold all architectural registers + ACC into deterministic checksum in r10 (a0) then clear exit=0
        lines.extend([
            "    li      r30, 0",
            "    mfacclo r28",
            "    xor     r30, r30, r28",
            "    mfacchi r28",
            "    xor     r30, r30, r28",
        ])
        for reg_i in range(1, 29):
            lines.append(f"    xor     r30, r30, r{reg_i}")
        lines.extend([
            "    mv      s0, r30",
            "    li      a0, 0",
            "    halt",
        ])
        return "\n".join(lines) + "\n"
