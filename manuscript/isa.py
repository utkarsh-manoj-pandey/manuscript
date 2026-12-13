"""ISA Specification loader, bitfield helpers, and collision verifier for Manuscript-32."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_SPEC_PATH = Path(__file__).resolve().parent.parent / "spec" / "ms32_isa.json"


def u32(val: int) -> int:
    return val & 0xFFFFFFFF


def s32(val: int) -> int:
    val &= 0xFFFFFFFF
    return val - 0x100000000 if (val & 0x80000000) else val


def sign_extend(val: int, bits: int) -> int:
    mask = (1 << bits) - 1
    val &= mask
    sign_bit = 1 << (bits - 1)
    return (val ^ sign_bit) - sign_bit


@dataclass(frozen=True)
class CSRDef:
    addr: int
    name: str
    access: str
    privilege: str
    description: str


@dataclass(frozen=True)
class InstructionDef:
    mnemonic: str
    ext: str
    format: str
    opcode: int
    operands: tuple[str, ...]
    syntax: str
    summary: str
    funct11: int | None = None
    funct6: int | None = None
    subop4: int | None = None
    amo_op: int | None = None
    fixed: dict[str, int] = field(default_factory=dict)
    exec_unit: str = "ALU"
    latency_cycles: int = 1
    pseudocode: str = ""
    traps: tuple[str, ...] = ()
    example: str = ""


class ISASpec:
    """Validated in-memory representation of the Manuscript-32 ISA."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self.raw = raw
        self.isa_name: str = raw["isa_name"]
        self.isa_short: str = raw["isa_short"]
        self.version: str = raw["version"]
        self.word_width: int = int(raw["word_width"])
        self.endianness: str = raw["endianness"]
        self.instruction_alignment: int = int(raw["instruction_alignment"])
        self.abi_stack_alignment: int = int(raw["abi_stack_alignment"])
        self.isa_id_value: int = int(raw["isa_id_value"], 0)
        self.extensions: dict[str, dict[str, Any]] = raw["extensions"]
        self.memory_map: dict[str, dict[str, str]] = raw["memory_map"]
        self.uart_mmio_offsets: dict[str, int] = {
            k: int(v, 0) for k, v in raw["uart_mmio_offsets"].items()
        }
        self.peripheral_mmio: dict[str, dict[str, Any]] = raw.get("peripheral_mmio", {})
        self.csr_fields: dict[str, list[dict[str, str]]] = raw.get("csr_fields", {})

        self.gpr_by_name: dict[str, int] = {}
        self.gpr_abi_names: list[str] = [""] * 32
        for reg in raw["registers"]:
            idx = int(reg["index"])
            self.gpr_abi_names[idx] = reg["abi"]
            self.gpr_by_name[reg["name"].lower()] = idx
            self.gpr_by_name[reg["abi"].lower()] = idx
            self.gpr_by_name[f"x{idx}"] = idx
            for alias in reg.get("aliases", []):
                self.gpr_by_name[alias.lower()] = idx

        self.fpr_by_name: dict[str, int] = {}
        self.fpr_abi_names: list[str] = [""] * 32
        for reg in raw["fp_registers"]:
            idx = int(reg["index"])
            self.fpr_abi_names[idx] = reg["abi"]
            self.fpr_by_name[reg["name"].lower()] = idx
            self.fpr_by_name[reg["abi"].lower()] = idx

        self.exceptions_by_code: dict[int, dict[str, Any]] = {}
        self.exceptions_by_name: dict[str, int] = {}
        for exc in raw["exceptions"]:
            code = int(exc["code"])
            self.exceptions_by_code[code] = exc
            self.exceptions_by_name[exc["name"]] = code

        self.interrupts_by_id: dict[int, dict[str, Any]] = {}
        for irq in raw["interrupts"]:
            self.interrupts_by_id[int(irq["id"])] = irq

        self.csrs_by_addr: dict[int, CSRDef] = {}
        self.csrs_by_name: dict[str, CSRDef] = {}
        for entry in raw["csrs"]:
            csr = CSRDef(
                addr=int(entry["addr"], 0),
                name=entry["name"].lower(),
                access=entry["access"],
                privilege=entry["privilege"],
                description=entry["description"],
            )
            if csr.addr in self.csrs_by_addr:
                raise ValueError(f"Duplicate CSR address 0x{csr.addr:03X}")
            if csr.name in self.csrs_by_name:
                raise ValueError(f"Duplicate CSR name {csr.name}")
            self.csrs_by_addr[csr.addr] = csr
            self.csrs_by_name[csr.name] = csr

        self.instructions: list[InstructionDef] = []
        self.instructions_by_mnemonic: dict[str, InstructionDef] = {}
        for entry in raw["instructions"]:
            inst = InstructionDef(
                mnemonic=entry["mnemonic"].lower(),
                ext=entry["ext"],
                format=entry["format"],
                opcode=int(entry["opcode"], 0),
                operands=tuple(entry["operands"]),
                syntax=entry["syntax"],
                summary=entry["summary"],
                funct11=int(entry["funct11"], 0) if "funct11" in entry else None,
                funct6=int(entry["funct6"], 0) if "funct6" in entry else None,
                subop4=int(entry["subop4"], 0) if "subop4" in entry else None,
                amo_op=int(entry["amo_op"], 0) if "amo_op" in entry else None,
                fixed={k: int(v) for k, v in entry.get("fixed", {}).items()},
                exec_unit=entry.get("exec_unit", "ALU"),
                latency_cycles=int(entry.get("latency_cycles", 1)),
                pseudocode=entry.get("pseudocode", ""),
                traps=tuple(entry.get("traps", [])),
                example=entry.get("example", ""),
            )
            if inst.mnemonic in self.instructions_by_mnemonic:
                raise ValueError(f"Duplicate mnemonic: {inst.mnemonic}")
            self.instructions.append(inst)
            self.instructions_by_mnemonic[inst.mnemonic] = inst

        self._build_decode_tables()

    def _build_decode_tables(self) -> None:
        """Build fast decode tables and prove zero encoding collisions."""
        self.decode_by_opcode: dict[int, list[InstructionDef]] = {}
        seen_keys: dict[tuple[Any, ...], str] = {}

        for inst in self.instructions:
            if inst.opcode in (0x00, 0x3F):
                raise ValueError(f"Opcode 0x{inst.opcode:02X} is reserved illegal trap")

            if inst.format == "R":
                if inst.amo_op is not None:
                    key = ("AMO", inst.opcode, inst.amo_op)
                else:
                    key = ("R", inst.opcode, inst.funct11)
            elif inst.format == "SH":
                key = ("SH", inst.opcode, inst.funct6)
            elif inst.format in ("CSR", "SYS"):
                key = (inst.format, inst.opcode, inst.subop4)
            else:
                key = ("OP", inst.opcode)

            if key in seen_keys:
                raise ValueError(
                    f"Encoding collision between '{seen_keys[key]}' and '{inst.mnemonic}' on {key}"
                )
            seen_keys[key] = inst.mnemonic
            self.decode_by_opcode.setdefault(inst.opcode, []).append(inst)

    def resolve_gpr(self, token: str) -> int:
        key = token.strip().lower()
        if key not in self.gpr_by_name:
            raise ValueError(f"Unknown GPR register '{token}'")
        return self.gpr_by_name[key]

    def resolve_fpr(self, token: str) -> int:
        key = token.strip().lower()
        if key not in self.fpr_by_name:
            raise ValueError(f"Unknown FPR register '{token}'")
        return self.fpr_by_name[key]

    def resolve_csr(self, token: str) -> int:
        key = token.strip().lower()
        if key in self.csrs_by_name:
            return self.csrs_by_name[key].addr
        try:
            addr = int(key, 0)
        except ValueError as exc:
            raise ValueError(f"Unknown CSR '{token}'") from exc
        if not (0 <= addr <= 0xFFF):
            raise ValueError(f"CSR address out of 12-bit range: {token}")
        return addr

    def decode_word(self, word: int) -> tuple[InstructionDef, dict[str, int]] | None:
        """Decode a 32-bit instruction word into (InstructionDef, decoded_fields)."""
        word = u32(word)
        opcode = (word >> 26) & 0x3F
        if opcode in (0x00, 0x3F) or opcode not in self.decode_by_opcode:
            return None

        rd = (word >> 21) & 0x1F
        rs1 = (word >> 16) & 0x1F
        rs2 = (word >> 11) & 0x1F
        funct11 = word & 0x7FF
        funct6 = word & 0x3F
        subop4 = (word >> 12) & 0xF

        for inst in self.decode_by_opcode[opcode]:
            fmt = inst.format
            if fmt == "R":
                if inst.amo_op is not None:
                    amo_op = (funct11 >> 2) & 0x1FF
                    if amo_op != inst.amo_op:
                        continue
                    if "rs2" in inst.fixed and rs2 != inst.fixed["rs2"]:
                        return None
                    return inst, {
                        "rd": rd,
                        "rs1": rs1,
                        "rs2": rs2,
                        "aq": (funct11 >> 1) & 1,
                        "rl": funct11 & 1,
                    }
                if funct11 != inst.funct11:
                    continue
                if "rd" in inst.fixed and rd != inst.fixed["rd"]:
                    return None
                if "rs1" in inst.fixed and rs1 != inst.fixed["rs1"]:
                    return None
                if "rs2" in inst.fixed and rs2 != inst.fixed["rs2"]:
                    return None
                return inst, {"rd": rd, "rs1": rs1, "rs2": rs2, "funct11": funct11}

            if fmt == "SH":
                if funct6 != inst.funct6:
                    continue
                imm5a = (word >> 11) & 0x1F
                imm5b = (word >> 6) & 0x1F
                if "imm5b" in inst.fixed and imm5b != inst.fixed["imm5b"]:
                    return None
                return inst, {
                    "rd": rd,
                    "rs1": rs1,
                    "imm5a": imm5a,
                    "imm5b": imm5b,
                    "funct6": funct6,
                }

            if fmt == "I":
                if "rs1" in inst.fixed and rs1 != inst.fixed["rs1"]:
                    return None
                imm16 = word & 0xFFFF
                return inst, {
                    "rd": rd,
                    "rs1": rs1,
                    "imm16": imm16,
                    "simm16": sign_extend(imm16, 16),
                }

            if fmt in ("S", "B"):
                imm16 = (rd << 11) | (word & 0x7FF)
                return inst, {
                    "rs1": rs1,
                    "rs2": rs2,
                    "imm16": imm16,
                    "simm16": sign_extend(imm16, 16),
                }

            if fmt == "U":
                res0 = (word >> 20) & 1
                if "res0" in inst.fixed and res0 != inst.fixed["res0"]:
                    return None
                imm20 = word & 0xFFFFF
                return inst, {
                    "rd": rd,
                    "imm20": imm20,
                    "simm20": sign_extend(imm20, 20),
                }

            if fmt == "J":
                imm21 = word & 0x1FFFFF
                return inst, {
                    "rd": rd,
                    "imm21": imm21,
                    "simm21": sign_extend(imm21, 21),
                }

            if fmt == "CSR":
                if subop4 != inst.subop4:
                    continue
                csr12 = word & 0xFFF
                return inst, {"rd": rd, "rs1": rs1, "uimm5": rs1, "subop4": subop4, "csr12": csr12}

            if fmt == "SYS":
                if subop4 != inst.subop4:
                    continue
                zero10 = (word >> 16) & 0x3FF
                imm12 = word & 0xFFF
                if "zero10" in inst.fixed and zero10 != inst.fixed["zero10"]:
                    return None
                if "imm12" in inst.fixed and imm12 != inst.fixed["imm12"]:
                    return None
                return inst, {"subop4": subop4, "imm12": imm12}

            if fmt == "SYS_IMM":
                zero10 = (word >> 16) & 0x3FF
                if "zero10" in inst.fixed and zero10 != inst.fixed["zero10"]:
                    return None
                imm16 = word & 0xFFFF
                return inst, {"imm16": imm16}

        return None

    def ext_mask_value(self, enabled_exts: set[str] | None = None) -> int:
        if enabled_exts is None:
            enabled_exts = {k for k, v in self.extensions.items() if v.get("mandatory", False)}
        mask = 0
        for ext_name in enabled_exts:
            if ext_name in self.extensions:
                mask |= 1 << int(self.extensions[ext_name]["bit"])
        return mask


_CACHED_SPEC: ISASpec | None = None


def load_isa_spec(path: Path | str | None = None) -> ISASpec:
    global _CACHED_SPEC
    if path is None and _CACHED_SPEC is not None:
        return _CACHED_SPEC
    target = Path(path) if path is not None else DEFAULT_SPEC_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    spec = ISASpec(raw)
    if path is None:
        _CACHED_SPEC = spec
    return spec
