"""Disassembler for Manuscript-32 (MS32) binary words and image streams."""

from __future__ import annotations

import struct
from manuscript.isa import ISASpec, load_isa_spec, sign_extend, u32


class Disassembler:
    """Decode 32-bit Manuscript-32 instructions to canonical assembly text."""

    def __init__(self, spec: ISASpec | None = None, use_abi_names: bool = True) -> None:
        self.spec = spec or load_isa_spec()
        self.use_abi_names = use_abi_names

    def _gpr(self, idx: int) -> str:
        if self.use_abi_names:
            return self.spec.gpr_abi_names[idx]
        return f"r{idx}"

    def _fpr(self, idx: int) -> str:
        if self.use_abi_names:
            return self.spec.fpr_abi_names[idx]
        return f"f{idx}"

    def _csr(self, addr: int) -> str:
        csr = self.spec.csrs_by_addr.get(addr)
        return csr.name if csr is not None else f"0x{addr:03x}"

    @staticmethod
    def _fence_str(imm12: int) -> str:
        def _bits(nibble: int) -> str:
            s = ""
            if nibble & 0x8:
                s += "i"
            if nibble & 0x4:
                s += "o"
            if nibble & 0x2:
                s += "r"
            if nibble & 0x1:
                s += "w"
            return s or "0"

        pred = (imm12 >> 4) & 0xF
        succ = imm12 & 0xF
        return f"{_bits(pred)}, {_bits(succ)}"

    def disassemble_word(self, word: int, pc: int = 0) -> str:
        """Disassemble a single 32-bit little-endian instruction word."""
        word = u32(word)
        decoded = self.spec.decode_word(word)
        if decoded is None:
            return f".word 0x{word:08x}  # illegal/reserved"

        inst, fields = decoded
        m = inst.mnemonic
        fmt = inst.format

        if fmt == "R":
            if inst.amo_op is not None:
                suffix = ""
                if fields["aq"] and fields["rl"]:
                    suffix = ".aqrl"
                elif fields["aq"]:
                    suffix = ".aq"
                elif fields["rl"]:
                    suffix = ".rl"
                mnem = f"{m}{suffix}"
                if m == "lr.w":
                    return f"{mnem} {self._gpr(fields['rd'])}, ({self._gpr(fields['rs1'])})"
                return (
                    f"{mnem} {self._gpr(fields['rd'])}, "
                    f"{self._gpr(fields['rs2'])}, ({self._gpr(fields['rs1'])})"
                )

            rendered: list[str] = []
            for op_kind in inst.operands:
                if op_kind == "rd":
                    rendered.append(self._gpr(fields["rd"]))
                elif op_kind == "rs1":
                    rendered.append(self._gpr(fields["rs1"]))
                elif op_kind == "rs2":
                    rendered.append(self._gpr(fields["rs2"]))
                elif op_kind == "fd":
                    rendered.append(self._fpr(fields["rd"]))
                elif op_kind == "fs1":
                    rendered.append(self._fpr(fields["rs1"]))
                elif op_kind == "fs2":
                    rendered.append(self._fpr(fields["rs2"]))
            return f"{m} {', '.join(rendered)}" if rendered else m

        if fmt == "SH":
            rd = self._gpr(fields["rd"])
            rs1 = self._gpr(fields["rs1"])
            if "width5" in inst.operands:
                return f"{m} {rd}, {rs1}, {fields['imm5a']}, {fields['imm5b'] + 1}"
            return f"{m} {rd}, {rs1}, {fields['imm5a']}"

        if fmt == "I":
            if m == "addi" and fields["rd"] == 0 and fields["rs1"] == 0 and fields["simm16"] == 0:
                return "nop"
            if inst.operands == ("rd", "mem_off16"):
                return f"{m} {self._gpr(fields['rd'])}, {fields['simm16']}({self._gpr(fields['rs1'])})"
            if inst.operands == ("fd", "mem_off16"):
                return f"{m} {self._fpr(fields['rd'])}, {fields['simm16']}({self._gpr(fields['rs1'])})"
            if inst.operands == ("rd", "uimm16"):
                return f"{m} {self._gpr(fields['rd'])}, 0x{fields['imm16']:x}"
            if inst.operands[2] == "uimm16":
                return f"{m} {self._gpr(fields['rd'])}, {self._gpr(fields['rs1'])}, 0x{fields['imm16']:x}"
            return f"{m} {self._gpr(fields['rd'])}, {self._gpr(fields['rs1'])}, {fields['simm16']}"

        if fmt == "S":
            reg_str = (
                self._fpr(fields["rs2"])
                if inst.operands[0] == "fs2"
                else self._gpr(fields["rs2"])
            )
            return f"{m} {reg_str}, {fields['simm16']}({self._gpr(fields['rs1'])})"

        if fmt == "B":
            target = u32(pc + (fields["simm16"] << 2))
            return f"{m} {self._gpr(fields['rs1'])}, {self._gpr(fields['rs2'])}, 0x{target:08x}"

        if fmt == "U":
            return f"{m} {self._gpr(fields['rd'])}, 0x{fields['imm20']:x}"

        if fmt == "J":
            target = u32(pc + (fields["simm21"] << 2))
            return f"{m} {self._gpr(fields['rd'])}, 0x{target:08x}"

        if fmt == "CSR":
            csr_name = self._csr(fields["csr12"])
            if inst.operands[2] == "uimm5":
                return f"{m} {self._gpr(fields['rd'])}, {csr_name}, {fields['uimm5']}"
            return f"{m} {self._gpr(fields['rd'])}, {csr_name}, {self._gpr(fields['rs1'])}"

        if fmt == "SYS":
            if m == "fence":
                return f"fence {self._fence_str(fields['imm12'])}"
            return m

        if fmt == "SYS_IMM":
            return f"{m} {fields['imm16']}"

        return f".word 0x{word:08x}"

    def disassemble_bytes(self, data: bytes, base_addr: int = 0) -> list[tuple[int, int, str]]:
        """Disassemble a raw little-endian byte stream into [(addr, word, text)]."""
        out: list[tuple[int, int, str]] = []
        n = len(data) - (len(data) % 4)
        for off in range(0, n, 4):
            word = struct.unpack_from("<I", data, off)[0]
            addr = u32(base_addr + off)
            out.append((addr, word, self.disassemble_word(word, pc=addr)))
        return out
