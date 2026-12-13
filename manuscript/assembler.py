"""Two-pass assembler for Manuscript-32 (MS32) with FPGA .hex/.mem and MS32X emitters."""

from __future__ import annotations

import ast
import operator
import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any

from manuscript.isa import ISASpec, InstructionDef, load_isa_spec, u32


class AssemblyError(Exception):
    """Raised on syntax, encoding, or range errors during assembly."""

    def __init__(self, message: str, line_no: int | None = None, line_text: str = "") -> None:
        loc = f"Line {line_no}: " if line_no is not None else ""
        detail = f" [{line_text.strip()}]" if line_text else ""
        super().__init__(f"{loc}{message}{detail}")
        self.line_no = line_no
        self.line_text = line_text


@dataclass
class AssembledImage:
    """Output artifact produced by the Manuscript-32 assembler."""

    base_addr: int
    entry_addr: int
    segments: dict[int, bytearray]
    symbols: dict[str, int]
    listing: list[str]
    source_map: dict[int, tuple[int, str]] = field(default_factory=dict)

    def flat_bytes(self, fill: int = 0x00, max_span: int = 16 * 1024 * 1024) -> bytes:
        """Flatten contiguous segments within max_span of the primary segment base."""
        if not self.segments:
            return b""
        min_addr = min(self.segments)
        included = [
            (addr, buf)
            for addr, buf in sorted(self.segments.items())
            if (addr + len(buf) - min_addr) <= max_span
        ]
        if not included:
            first_addr = min_addr
            return bytes(self.segments[first_addr])
        max_addr = max(addr + len(buf) for addr, buf in included)
        out = bytearray([fill] * (max_addr - min_addr))
        for addr, buf in included:
            off = addr - min_addr
            out[off : off + len(buf)] = buf
        return bytes(out)

    def to_verilog_hex(self, word_addressed: bool = False) -> str:
        """Emit 32-bit little-endian words as Verilog $readmemh .hex."""
        lines: list[str] = []
        if not self.segments:
            return ""
        min_addr = min(self.segments)
        max_addr = max(addr + len(buf) for addr, buf in self.segments.items())
        auto_sparse = (max_addr - min_addr) > (1024 * 1024)
        if word_addressed or auto_sparse:
            for addr in sorted(self.segments):
                buf = bytes(self.segments[addr])
                pad = (-len(buf)) % 4
                buf += b"\x00" * pad
                lines.append(f"@{addr // 4:08x}")
                for i in range(0, len(buf), 4):
                    word = struct.unpack_from("<I", buf, i)[0]
                    lines.append(f"{word:08x}")
        else:
            raw = self.flat_bytes()
            pad = (-len(raw)) % 4
            raw += b"\x00" * pad
            for i in range(0, len(raw), 4):
                word = struct.unpack_from("<I", raw, i)[0]
                lines.append(f"{word:08x}")
        return "\n".join(lines) + "\n"

    def to_byte_mem(self) -> str:
        """Emit byte-per-line hex memory image."""
        raw = self.flat_bytes()
        return "\n".join(f"{b:02x}" for b in raw) + ("\n" if raw else "")

    def to_ms32x(self) -> bytes:
        """Pack into Manuscript Executable container (MS32X v1)."""
        payload = self.flat_bytes()
        min_addr = min(self.segments) if self.segments else self.base_addr
        crc = zlib.crc32(payload) & 0xFFFFFFFF
        header = struct.pack(
            "<4sIIIII",
            b"MS32",
            1,
            u32(self.entry_addr),
            u32(min_addr),
            len(payload),
            crc,
        )
        return header + payload

    def to_elf32(self) -> bytes:
        """Emit standard 32-bit Little-Endian ELF executable (EM_MANUSCRIPT)."""
        from manuscript.elf import build_elf32

        return build_elf32(self.entry_addr, self.segments, self.symbols)

    def to_gowin_mi(self, depth: int | None = None) -> str:
        """Emit Gowin FPGA EDA B-SRAM Memory Initialization (.mi) format."""
        from manuscript.elf import to_gowin_mi

        return to_gowin_mi(self.flat_bytes(), depth=depth)


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Invert: operator.invert,
}
_MEM_OP_RE = re.compile(r"^\s*(?:(.+?)\s*)?\(\s*([a-zA-Z0-9_]+)\s*\)\s*$")
_RELOC_RE = re.compile(r"^(%hi16|%lo16|%hi|%lo|%pcrel_hi|%pcrel_lo)\((.+)\)$", re.IGNORECASE)
_LOCAL_REF_RE = re.compile(r"^(\d+)([fb])$", re.IGNORECASE)


def _strip_comments(source: str) -> list[tuple[int, str]]:
    """Strip /* ... */, //, #, ; comments safely outside string/char literals."""
    out_lines: list[tuple[int, str]] = []
    in_block = False
    for idx, raw_line in enumerate(source.splitlines(), start=1):
        buf: list[str] = []
        i = 0
        n = len(raw_line)
        in_str: str | None = None
        while i < n:
            ch = raw_line[i]
            nxt = raw_line[i + 1] if i + 1 < n else ""
            if in_block:
                if ch == "*" and nxt == "/":
                    in_block = False
                    i += 2
                else:
                    i += 1
                continue
            if in_str is not None:
                buf.append(ch)
                if ch == "\\" and i + 1 < n:
                    buf.append(nxt)
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ('"', "'"):
                in_str = ch
                buf.append(ch)
                i += 1
            elif ch == "/" and nxt == "*":
                in_block = True
                i += 2
            elif (ch == "/" and nxt == "/") or ch in ("#", ";"):
                break
            else:
                buf.append(ch)
                i += 1
        out_lines.append((idx, "".join(buf).strip()))
    return out_lines


def _split_operands(text: str) -> list[str]:
    """Split comma-separated operands respecting parentheses and quotes."""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_str: str | None = None
    i = 0
    while i < len(text):
        ch = text[i]
        if in_str is not None:
            cur.append(ch)
            if ch == "\\" and i + 1 < len(text):
                i += 1
                cur.append(text[i])
            elif ch == in_str:
                in_str = None
        elif ch in ('"', "'"):
            in_str = ch
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_string_literal(token: str) -> bytes:
    if not (len(token) >= 2 and token[0] == '"' and token[-1] == '"'):
        raise ValueError(f"Expected string literal, got {token}")
    decoded = bytes(token[1:-1], "utf-8").decode("unicode_escape")
    return decoded.encode("latin-1")


def _encode_r(op: int, rd: int, rs1: int, rs2: int, funct11: int) -> int:
    return (
        ((op & 0x3F) << 26)
        | ((rd & 0x1F) << 21)
        | ((rs1 & 0x1F) << 16)
        | ((rs2 & 0x1F) << 11)
        | (funct11 & 0x7FF)
    )


def _encode_sh(op: int, rd: int, rs1: int, imm5a: int, imm5b: int, funct6: int) -> int:
    return (
        ((op & 0x3F) << 26)
        | ((rd & 0x1F) << 21)
        | ((rs1 & 0x1F) << 16)
        | ((imm5a & 0x1F) << 11)
        | ((imm5b & 0x1F) << 6)
        | (funct6 & 0x3F)
    )


def _encode_i(op: int, rd: int, rs1: int, imm16: int) -> int:
    return ((op & 0x3F) << 26) | ((rd & 0x1F) << 21) | ((rs1 & 0x1F) << 16) | (imm16 & 0xFFFF)


def _encode_sb(op: int, rs1: int, rs2: int, imm16: int) -> int:
    imm16 &= 0xFFFF
    hi5 = (imm16 >> 11) & 0x1F
    lo11 = imm16 & 0x7FF
    return ((op & 0x3F) << 26) | (hi5 << 21) | ((rs1 & 0x1F) << 16) | ((rs2 & 0x1F) << 11) | lo11


def _encode_u(op: int, rd: int, imm20: int) -> int:
    return ((op & 0x3F) << 26) | ((rd & 0x1F) << 21) | (imm20 & 0xFFFFF)


def _encode_j(op: int, rd: int, imm21: int) -> int:
    return ((op & 0x3F) << 26) | ((rd & 0x1F) << 21) | (imm21 & 0x1FFFFF)


def _encode_csr(op: int, rd: int, rs1: int, subop4: int, csr12: int) -> int:
    return (
        ((op & 0x3F) << 26)
        | ((rd & 0x1F) << 21)
        | ((rs1 & 0x1F) << 16)
        | ((subop4 & 0xF) << 12)
        | (csr12 & 0xFFF)
    )


def _encode_sys(op: int, subop4: int, imm12: int) -> int:
    return ((op & 0x3F) << 26) | ((subop4 & 0xF) << 12) | (imm12 & 0xFFF)


def _encode_sys_imm(op: int, imm16: int) -> int:
    return ((op & 0x3F) << 26) | (imm16 & 0xFFFF)


class Assembler:
    """Two-pass Manuscript-32 assembler."""

    def __init__(self, spec: ISASpec | None = None, base_addr: int = 0x00000000) -> None:
        self.spec = spec or load_isa_spec()
        self.base_addr = u32(base_addr)

    def _eval_expr(
        self,
        expr_str: str,
        symbols: dict[str, int],
        local_labels: dict[int, list[int]],
        cur_pc: int,
        allow_unresolved: bool = False,
    ) -> tuple[int, bool]:
        """Evaluate arithmetic expression possibly containing %reloc(), symbols, ., or 'c'."""
        expr_str = expr_str.strip()
        reloc_match = _RELOC_RE.match(expr_str)
        if reloc_match:
            kind = reloc_match.group(1).lower()
            inner_val, resolved = self._eval_expr(
                reloc_match.group(2), symbols, local_labels, cur_pc, allow_unresolved
            )
            if not resolved:
                return 0, False
            if kind == "%hi16":
                return (inner_val >> 16) & 0xFFFF, True
            if kind == "%lo16":
                return inner_val & 0xFFFF, True
            if kind == "%hi":
                return ((inner_val + 0x800) >> 12) & 0xFFFFF, True
            if kind == "%lo":
                lo = inner_val & 0xFFF
                return lo - 0x1000 if (lo & 0x800) else lo, True
            if kind == "%pcrel_hi":
                diff = inner_val - cur_pc
                return ((diff + 0x800) >> 12) & 0xFFFFF, True
            if kind == "%pcrel_lo":
                diff = inner_val - (cur_pc - 4)
                lo = diff & 0xFFF
                return lo - 0x1000 if (lo & 0x800) else lo, True

        def _eval_node(node: ast.AST) -> int:
            if isinstance(node, ast.Expression):
                return _eval_node(node.body)
            if isinstance(node, ast.Constant):
                if isinstance(node.value, int):
                    return int(node.value)
                if isinstance(node.value, str) and len(node.value) == 1:
                    return ord(node.value)
                raise ValueError(f"Unsupported constant {node.value!r}")
            if isinstance(node, ast.Name):
                ident = node.id
                if ident in symbols:
                    return symbols[ident]
                raw_ident = ident.replace("__MSDOLLAR__", "$").replace("__MSDOT__", ".")
                if raw_ident in symbols:
                    return symbols[raw_ident]
                raise KeyError(raw_ident)
            if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
                return _BIN_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
            if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
                return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
            raise ValueError(f"Unsupported expression construct: {ast.dump(node)}")

        # Replace '.' (current PC) and local labels like 1f/1b safely via token replacement
        prepared = expr_str
        # Substitute standalone '.' or '$' (not inside identifiers) as current PC
        prepared = re.sub(r"(?<![A-Za-z0-9_.$])(?:\$|\.)(?![A-Za-z0-9_.$])", str(cur_pc), prepared)
        # Escape '$' and '.' inside symbol names so Python AST parser accepts ELF labels like __global_pointer$ or .L1
        prepared = re.sub(
            r"(?<![A-Za-z0-9_])([A-Za-z_.$][A-Za-z0-9_.$]*)",
            lambda m: m.group(1)
            if m.group(1).isdigit()
            else m.group(1).replace("$", "__MSDOLLAR__").replace(".", "__MSDOT__"),
            prepared,
        )

        def _replace_local(m: re.Match[str]) -> str:
            num = int(m.group(1))
            direction = m.group(2).lower()
            addrs = local_labels.get(num, [])
            if direction == "b":
                prev = [a for a in addrs if a <= cur_pc]
                if not prev:
                    raise KeyError(m.group(0))
                return str(prev[-1])
            nxt = [a for a in addrs if a > cur_pc]
            if not nxt:
                raise KeyError(m.group(0))
            return str(nxt[0])

        # Only match local refs when isolated as identifiers
        prepared = re.sub(r"\b(\d+)([fbFB])\b", _replace_local, prepared)

        try:
            tree = ast.parse(prepared, mode="eval")
            return _eval_node(tree), True
        except KeyError as missing:
            if allow_unresolved:
                return 0, False
            raise AssemblyError(f"Undefined symbol '{missing.args[0]}' in expression '{expr_str}'")
        except Exception as exc:
            if allow_unresolved:
                return 0, False
            raise AssemblyError(f"Invalid expression '{expr_str}': {exc}") from exc

    def _check_range(self, val: int, low: int, high: int, label: str) -> int:
        if not (low <= val <= high):
            raise AssemblyError(f"{label} value {val} (0x{u32(val):X}) out of range [{low}, {high}]")
        return val

    def _parse_mem_off(
        self,
        token: str,
        symbols: dict[str, int],
        local_labels: dict[int, list[int]],
        cur_pc: int,
    ) -> tuple[int, int]:
        m = _MEM_OP_RE.match(token)
        if not m:
            raise AssemblyError(f"Expected memory operand imm(reg), got '{token}'")
        off_str = m.group(1)
        reg_str = m.group(2)
        rs1 = self.spec.resolve_gpr(reg_str)
        if off_str is None or off_str.strip() == "":
            return 0, rs1
        off_val, _ = self._eval_expr(off_str, symbols, local_labels, cur_pc)
        self._check_range(off_val, -32768, 32767, "16-bit memory offset")
        return off_val, rs1

    def _parse_mem_base(self, token: str) -> int:
        m = _MEM_OP_RE.match(token)
        if m and (m.group(1) is None or m.group(1).strip() in ("", "0")):
            return self.spec.resolve_gpr(m.group(2))
        return self.spec.resolve_gpr(token)

    def _expand_pseudo(
        self,
        mnemonic: str,
        ops: list[str],
        symbols: dict[str, int],
        local_labels: dict[int, list[int]],
        cur_pc: int,
        pass_num: int,
    ) -> list[tuple[str, list[str]]] | None:
        """Expand pseudo-instructions into canonical instructions with deterministic sizes."""
        m = mnemonic.lower()
        if m == "nop":
            if ops:
                raise AssemblyError("nop takes no operands")
            return [("addi", ["r0", "r0", "0"])]
        if m == "mv":
            self._expect_count(m, ops, 2)
            return [("addi", [ops[0], ops[1], "0"])]
        if m == "not":
            self._expect_count(m, ops, 2)
            return [("nor", [ops[0], ops[1], "r0"])]
        if m == "neg":
            self._expect_count(m, ops, 2)
            return [("sub", [ops[0], "r0", ops[1]])]
        if m == "seqz":
            self._expect_count(m, ops, 2)
            return [("seq", [ops[0], ops[1], "r0"])]
        if m == "snez":
            self._expect_count(m, ops, 2)
            return [("sne", [ops[0], ops[1], "r0"])]
        if m == "sltz":
            self._expect_count(m, ops, 2)
            return [("slt", [ops[0], ops[1], "r0"])]
        if m == "sgtz":
            self._expect_count(m, ops, 2)
            return [("slt", [ops[0], "r0", ops[1]])]
        if m == "j":
            self._expect_count(m, ops, 1)
            return [("jal", ["r0", ops[0]])]
        if m == "jr":
            self._expect_count(m, ops, 1)
            return [("jalr", ["r0", f"0({ops[0]})"])]
        if m == "ret":
            if ops:
                raise AssemblyError("ret takes no operands")
            return [("jalr", ["r0", "0(ra)"])]
        if m == "call":
            self._expect_count(m, ops, 1)
            return [("jal", ["ra", ops[0]])]
        if m == "tail":
            self._expect_count(m, ops, 1)
            return [("jal", ["r0", ops[0]])]
        if m == "beqz":
            self._expect_count(m, ops, 2)
            return [("beq", [ops[0], "r0", ops[1]])]
        if m == "bnez":
            self._expect_count(m, ops, 2)
            return [("bne", [ops[0], "r0", ops[1]])]
        if m == "bltz":
            self._expect_count(m, ops, 2)
            return [("blt", [ops[0], "r0", ops[1]])]
        if m == "bgez":
            self._expect_count(m, ops, 2)
            return [("bge", [ops[0], "r0", ops[1]])]
        if m == "blez":
            self._expect_count(m, ops, 2)
            return [("bge", ["r0", ops[0], ops[1]])]
        if m == "bgtz":
            self._expect_count(m, ops, 2)
            return [("blt", ["r0", ops[0], ops[1]])]
        if m == "bgt":
            self._expect_count(m, ops, 3)
            return [("blt", [ops[1], ops[0], ops[2]])]
        if m == "ble":
            self._expect_count(m, ops, 3)
            return [("bge", [ops[1], ops[0], ops[2]])]
        if m == "bgtu":
            self._expect_count(m, ops, 3)
            return [("bltu", [ops[1], ops[0], ops[2]])]
        if m == "bleu":
            self._expect_count(m, ops, 3)
            return [("bgeu", [ops[1], ops[0], ops[2]])]
        if m == "csrr":
            self._expect_count(m, ops, 2)
            return [("csrrs", [ops[0], ops[1], "r0"])]
        if m == "csrw":
            self._expect_count(m, ops, 2)
            return [("csrrw", ["r0", ops[0], ops[1]])]
        if m == "csrs":
            self._expect_count(m, ops, 2)
            return [("csrrs", ["r0", ops[0], ops[1]])]
        if m == "csrc":
            self._expect_count(m, ops, 2)
            return [("csrrc", ["r0", ops[0], ops[1]])]
        if m == "csrwi":
            self._expect_count(m, ops, 2)
            return [("csrrwi", ["r0", ops[0], ops[1]])]
        if m == "csrsi":
            self._expect_count(m, ops, 2)
            return [("csrrsi", ["r0", ops[0], ops[1]])]
        if m == "csrci":
            self._expect_count(m, ops, 2)
            return [("csrrci", ["r0", ops[0], ops[1]])]
        if m in ("rdcycle", "rdcycleh", "rdtime", "rdtimeh", "rdinstret", "rdinstreth"):
            self._expect_count(m, ops, 1)
            csr_name = m[2:]
            return [("csrrs", [ops[0], csr_name, "r0"])]
        if m == "la":
            self._expect_count(m, ops, 2)
            return [
                ("movhi", [ops[0], f"%hi16({ops[1]})"]),
                ("ori", [ops[0], ops[0], f"%lo16({ops[1]})"]),
            ]
        if m == "li":
            self._expect_count(m, ops, 2)
            # Determine constant width in pass 1 if resolved; if unresolved, reserve 2 words cleanly
            val, resolved = self._eval_expr(
                ops[1], symbols, local_labels, cur_pc, allow_unresolved=(pass_num == 1)
            )
            if not resolved:
                return [
                    ("movhi", [ops[0], "0"]),
                    ("ori", [ops[0], ops[0], "0"]),
                ]
            val_u = u32(val)
            val_s = val_u - 0x100000000 if (val_u & 0x80000000) else val_u
            if -32768 <= val_s <= 32767:
                return [("addi", [ops[0], "r0", str(val_s)])]
            if 0 <= val_u <= 0xFFFF:
                return [("ori", [ops[0], "r0", str(val_u)])]
            hi = (val_u >> 16) & 0xFFFF
            lo = val_u & 0xFFFF
            if lo == 0:
                return [("movhi", [ops[0], str(hi)])]
            return [
                ("movhi", [ops[0], str(hi)]),
                ("ori", [ops[0], ops[0], str(lo)]),
            ]
        return None

    @staticmethod
    def _expect_count(name: str, ops: list[str], expected: int) -> None:
        if len(ops) != expected:
            raise AssemblyError(f"Instruction '{name}' expects {expected} operand(s), got {len(ops)}")

    def _parse_atomic_mnemonic(self, raw_mnemonic: str) -> tuple[str, int, int] | None:
        m = raw_mnemonic.lower()
        aq = 0
        rl = 0
        if m.endswith(".aqrl"):
            aq, rl = 1, 1
            m = m[:-5]
        elif m.endswith(".aq"):
            aq = 1
            m = m[:-3]
        elif m.endswith(".rl"):
            rl = 1
            m = m[:-3]
        inst = self.spec.instructions_by_mnemonic.get(m)
        if inst is not None and inst.amo_op is not None:
            return m, aq, rl
        return None

    def _parse_fence_bits(self, ops: list[str]) -> int:
        if not ops:
            return 0x0FF
        if len(ops) == 1:
            try:
                val = int(ops[0], 0)
                self._check_range(val, 0, 0xFFF, "fence immediate")
                return val
            except ValueError:
                pass
        if len(ops) != 2:
            raise AssemblyError("fence expects 0, 1 integer, or 2 ordering masks (pred, succ)")

        def _mask(tok: str) -> int:
            bits = 0
            for ch in tok.strip().lower():
                if ch == "i":
                    bits |= 0x8
                elif ch == "o":
                    bits |= 0x4
                elif ch == "r":
                    bits |= 0x2
                elif ch == "w":
                    bits |= 0x1
                else:
                    raise AssemblyError(f"Invalid fence ordering flag '{ch}' in '{tok}'")
            return bits

        return ((_mask(ops[0]) & 0xF) << 4) | (_mask(ops[1]) & 0xF)

    def _encode_canonical(
        self,
        mnemonic: str,
        ops: list[str],
        symbols: dict[str, int],
        local_labels: dict[int, list[int]],
        cur_pc: int,
    ) -> int:
        aq = 0
        rl = 0
        inst = self.spec.instructions_by_mnemonic.get(mnemonic.lower())
        if inst is None:
            amo_parsed = self._parse_atomic_mnemonic(mnemonic)
            if amo_parsed is None:
                raise AssemblyError(f"Unknown instruction '{mnemonic}'")
            base_m, aq, rl = amo_parsed
            inst = self.spec.instructions_by_mnemonic[base_m]

        fmt = inst.format
        op = inst.opcode

        if fmt == "R":
            if inst.amo_op is not None:
                funct11 = (inst.amo_op << 2) | (aq << 1) | rl
                if inst.mnemonic == "lr.w":
                    self._expect_count(mnemonic, ops, 2)
                    rd = self.spec.resolve_gpr(ops[0])
                    rs1 = self._parse_mem_base(ops[1])
                    return _encode_r(op, rd, rs1, 0, funct11)
                self._expect_count(mnemonic, ops, 3)
                rd = self.spec.resolve_gpr(ops[0])
                rs2 = self.spec.resolve_gpr(ops[1])
                rs1 = self._parse_mem_base(ops[2])
                return _encode_r(op, rd, rs1, rs2, funct11)

            assert inst.funct11 is not None
            rd = inst.fixed.get("rd", 0)
            rs1 = inst.fixed.get("rs1", 0)
            rs2 = inst.fixed.get("rs2", 0)
            self._expect_count(mnemonic, ops, len(inst.operands))
            for kind, tok in zip(inst.operands, ops):
                if kind == "rd":
                    rd = self.spec.resolve_gpr(tok)
                elif kind == "rs1":
                    rs1 = self.spec.resolve_gpr(tok)
                elif kind == "rs2":
                    rs2 = self.spec.resolve_gpr(tok)
                elif kind == "fd":
                    rd = self.spec.resolve_fpr(tok)
                elif kind == "fs1":
                    rs1 = self.spec.resolve_fpr(tok)
                elif kind == "fs2":
                    rs2 = self.spec.resolve_fpr(tok)
                else:
                    raise AssemblyError(f"Unhandled R operand kind '{kind}'")
            return _encode_r(op, rd, rs1, rs2, inst.funct11)

        if fmt == "SH":
            assert inst.funct6 is not None
            self._expect_count(mnemonic, ops, len(inst.operands))
            rd = self.spec.resolve_gpr(ops[0])
            rs1 = self.spec.resolve_gpr(ops[1])
            imm5a, _ = self._eval_expr(ops[2], symbols, local_labels, cur_pc)
            self._check_range(imm5a, 0, 31, "shift/lsb")
            imm5b = inst.fixed.get("imm5b", 0)
            if "width5" in inst.operands:
                width, _ = self._eval_expr(ops[3], symbols, local_labels, cur_pc)
                self._check_range(width, 1, 32, "bitfield width")
                imm5b = width - 1
            return _encode_sh(op, rd, rs1, imm5a, imm5b, inst.funct6)

        if fmt == "I":
            self._expect_count(mnemonic, ops, len(inst.operands))
            if inst.operands == ("rd", "mem_off16") or inst.operands == ("fd", "mem_off16"):
                rd = (
                    self.spec.resolve_fpr(ops[0])
                    if inst.operands[0] == "fd"
                    else self.spec.resolve_gpr(ops[0])
                )
                off_val, rs1 = self._parse_mem_off(ops[1], symbols, local_labels, cur_pc)
                return _encode_i(op, rd, rs1, off_val)
            if inst.operands == ("rd", "uimm16"):
                rd = self.spec.resolve_gpr(ops[0])
                imm_val, _ = self._eval_expr(ops[1], symbols, local_labels, cur_pc)
                self._check_range(imm_val, 0, 0xFFFF, "16-bit unsigned immediate")
                return _encode_i(op, rd, inst.fixed.get("rs1", 0), imm_val)
            rd = self.spec.resolve_gpr(ops[0])
            rs1 = self.spec.resolve_gpr(ops[1])
            imm_val, _ = self._eval_expr(ops[2], symbols, local_labels, cur_pc)
            if inst.operands[2] == "uimm16":
                self._check_range(imm_val, 0, 0xFFFF, "16-bit unsigned immediate")
            else:
                self._check_range(imm_val, -32768, 32767, "16-bit signed immediate")
            return _encode_i(op, rd, rs1, imm_val)

        if fmt == "S":
            self._expect_count(mnemonic, ops, 2)
            rs2 = (
                self.spec.resolve_fpr(ops[0])
                if inst.operands[0] == "fs2"
                else self.spec.resolve_gpr(ops[0])
            )
            off_val, rs1 = self._parse_mem_off(ops[1], symbols, local_labels, cur_pc)
            return _encode_sb(op, rs1, rs2, off_val)

        if fmt == "B":
            self._expect_count(mnemonic, ops, 3)
            rs1 = self.spec.resolve_gpr(ops[0])
            rs2 = self.spec.resolve_gpr(ops[1])
            target, _ = self._eval_expr(ops[2], symbols, local_labels, cur_pc)
            diff = target - cur_pc
            if diff % 4 != 0:
                raise AssemblyError(f"Branch target 0x{target:08X} is not 4-byte aligned")
            word_off = diff // 4
            self._check_range(word_off, -32768, 32767, "branch word offset")
            return _encode_sb(op, rs1, rs2, word_off)

        if fmt == "U":
            self._expect_count(mnemonic, ops, 2)
            rd = self.spec.resolve_gpr(ops[0])
            imm_val, _ = self._eval_expr(ops[1], symbols, local_labels, cur_pc)
            self._check_range(imm_val, -524288, 0xFFFFF, "20-bit upper immediate")
            return _encode_u(op, rd, imm_val & 0xFFFFF)

        if fmt == "J":
            self._expect_count(mnemonic, ops, 2)
            rd = self.spec.resolve_gpr(ops[0])
            target, _ = self._eval_expr(ops[1], symbols, local_labels, cur_pc)
            diff = target - cur_pc
            if diff % 4 != 0:
                raise AssemblyError(f"Jump target 0x{target:08X} is not 4-byte aligned")
            word_off = diff // 4
            self._check_range(word_off, -(1 << 20), (1 << 20) - 1, "jump word offset")
            return _encode_j(op, rd, word_off)

        if fmt == "CSR":
            assert inst.subop4 is not None
            self._expect_count(mnemonic, ops, 3)
            rd = self.spec.resolve_gpr(ops[0])
            csr12 = self.spec.resolve_csr(ops[1])
            if inst.operands[2] == "uimm5":
                rs1, _ = self._eval_expr(ops[2], symbols, local_labels, cur_pc)
                self._check_range(rs1, 0, 31, "CSR 5-bit immediate")
            else:
                rs1 = self.spec.resolve_gpr(ops[2])
            return _encode_csr(op, rd, rs1, inst.subop4, csr12)

        if fmt == "SYS":
            assert inst.subop4 is not None
            if inst.mnemonic == "fence":
                imm12 = self._parse_fence_bits(ops)
                return _encode_sys(op, inst.subop4, imm12)
            self._expect_count(mnemonic, ops, 0)
            return _encode_sys(op, inst.subop4, 0)

        if fmt == "SYS_IMM":
            if not ops:
                imm16 = 0
            elif len(ops) == 1:
                imm16, _ = self._eval_expr(ops[0], symbols, local_labels, cur_pc)
                self._check_range(imm16, 0, 0xFFFF, "16-bit trap immediate")
            else:
                raise AssemblyError(f"{mnemonic} takes 0 or 1 immediate operand")
            return _encode_sys_imm(op, imm16)

        raise AssemblyError(f"Unsupported format {fmt}")

    def _parse_pass1(self, source: str) -> dict[str, Any]:
        """Run Pass 1 over assembly source, producing section-relative IR and symbols."""
        stripped = _strip_comments(source)
        symbols: dict[str, int] = {}
        symbol_sec: dict[str, str] = {}
        local_labels_rel: dict[int, list[tuple[str, int]]] = {}
        li_two_word_lines: set[int] = set()

        sec_offsets: dict[str, int] = {
            ".vectors": 0,
            ".text": 0,
            ".rodata": 0,
            ".data": 0,
            ".bss": 0,
        }
        sec_used: set[str] = set()
        global_exports: set[str] = set()
        cur_sec = ".text"
        cur_pc = 0
        in_org = False

        parsed_stmts: list[tuple[int, str, str, int, str, Any]] = []

        def _record_label(lbl_name: str, is_local: bool, local_num: int = 0) -> None:
            sec_used.add(cur_sec)
            if is_local:
                local_labels_rel.setdefault(local_num, []).append((cur_sec, cur_pc))
            else:
                if lbl_name in symbols:
                    raise AssemblyError(f"Duplicate label '{lbl_name}'", line_no, text)
                symbols[lbl_name] = cur_pc
                symbol_sec[lbl_name] = cur_sec

        for line_no, text in stripped:
            if not text:
                continue

            rest = text
            while True:
                m_loc = re.match(r"^(\d+)\s*:\s*(.*)$", rest)
                if m_loc:
                    num = int(m_loc.group(1))
                    _record_label(f"{num}:", is_local=True, local_num=num)
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "LABEL", f"{num}:"))
                    rest = m_loc.group(2).strip()
                    if not rest:
                        break
                    continue

                m_lbl = re.match(r"^([A-Za-z_.$][A-Za-z0-9_.$]*)\s*:\s*(.*)$", rest)
                if m_lbl:
                    lbl = m_lbl.group(1)
                    _record_label(lbl, is_local=False)
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "LABEL", lbl))
                    rest = m_lbl.group(2).strip()
                    if not rest:
                        break
                    continue
                break

            if not rest:
                continue

            if rest.startswith("."):
                parts = rest.split(None, 1)
                dir_name = parts[0].lower()
                arg_str = parts[1].strip() if len(parts) > 1 else ""

                if dir_name in (".vectors", ".text", ".rodata", ".data", ".bss"):
                    if not in_org:
                        sec_offsets[cur_sec] = cur_pc
                    in_org = False
                    cur_sec = dir_name
                    cur_pc = sec_offsets[cur_sec]
                    continue

                if dir_name in (".global", ".globl"):
                    for gsym in _split_operands(arg_str):
                        global_exports.add(gsym)
                    continue

                if dir_name in (".equ", ".set"):
                    ops = _split_operands(arg_str)
                    if len(ops) != 2:
                        raise AssemblyError(f"{dir_name} expects NAME, EXPR", line_no, text)
                    val, _ = self._eval_expr(ops[1], symbols, {}, cur_pc)
                    symbols[ops[0]] = val
                    symbol_sec[ops[0]] = ".abs"
                    continue

                if dir_name == ".org":
                    if not in_org:
                        sec_offsets[cur_sec] = cur_pc
                    target_addr, _ = self._eval_expr(arg_str, symbols, {}, cur_pc)
                    in_org = True
                    cur_sec = ".org"
                    cur_pc = u32(target_addr)
                    continue

                sec_used.add(cur_sec)
                if dir_name in (".align", ".balign"):
                    val, _ = self._eval_expr(arg_str, symbols, {}, cur_pc)
                    align_bytes = (1 << val) if dir_name == ".align" else val
                    if align_bytes <= 0 or (align_bytes & (align_bytes - 1)) != 0:
                        raise AssemblyError(f"Alignment {align_bytes} must be power of two", line_no, text)
                    new_pc = (cur_pc + align_bytes - 1) & ~(align_bytes - 1)
                    pad_len = new_pc - cur_pc
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "DIR_PAD", pad_len))
                    cur_pc = new_pc
                    continue

                if dir_name in (".byte", ".half", ".word"):
                    ops = _split_operands(arg_str)
                    width = {".byte": 1, ".half": 2, ".word": 4}[dir_name]
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "DIR_DATA", (width, ops)))
                    cur_pc += len(ops) * width
                    continue

                if dir_name in (".ascii", ".asciz", ".string"):
                    raw_bytes = _parse_string_literal(arg_str)
                    if dir_name in (".asciz", ".string"):
                        raw_bytes += b"\x00"
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "DIR_BYTES", raw_bytes))
                    cur_pc += len(raw_bytes)
                    continue

                if dir_name in (".space", ".zero", ".skip"):
                    ops = _split_operands(arg_str)
                    if not (1 <= len(ops) <= 2):
                        raise AssemblyError(f"{dir_name} expects COUNT[, FILL]", line_no, text)
                    count, _ = self._eval_expr(ops[0], symbols, {}, cur_pc)
                    fill = 0
                    if len(ops) == 2:
                        fill, _ = self._eval_expr(ops[1], symbols, {}, cur_pc)
                    parsed_stmts.append((line_no, text, cur_sec, cur_pc, "DIR_SPACE", (count, fill & 0xFF)))
                    cur_pc += count
                    continue

                raise AssemblyError(f"Unknown assembler directive '{dir_name}'", line_no, text)

            sec_used.add(cur_sec)
            if cur_pc % 4 != 0:
                raise AssemblyError(
                    f"Instruction at misaligned address 0x{cur_pc:08X}; insert .align 2 / .balign 4",
                    line_no,
                    text,
                )

            parts = rest.split(None, 1)
            mnemonic = parts[0].lower()
            ops = _split_operands(parts[1]) if len(parts) > 1 else []

            try:
                expanded = self._expand_pseudo(mnemonic, ops, symbols, {}, cur_pc, pass_num=1)
            except AssemblyError as exc:
                raise AssemblyError(str(exc), line_no, text) from exc

            if expanded is not None:
                if mnemonic == "li" and len(expanded) == 2:
                    li_two_word_lines.add(line_no)
                n_words = len(expanded)
            else:
                if mnemonic not in self.spec.instructions_by_mnemonic and self._parse_atomic_mnemonic(mnemonic) is None:
                    raise AssemblyError(f"Unknown mnemonic '{mnemonic}'", line_no, text)
                n_words = 1

            parsed_stmts.append((line_no, text, cur_sec, cur_pc, "INSN", (mnemonic, ops, n_words)))
            cur_pc += 4 * n_words

        if not in_org:
            sec_offsets[cur_sec] = cur_pc

        return {
            "symbols": symbols,
            "symbol_sec": symbol_sec,
            "local_labels_rel": local_labels_rel,
            "li_two_word_lines": li_two_word_lines,
            "sec_offsets": sec_offsets,
            "sec_used": sec_used,
            "global_exports": global_exports,
            "parsed_stmts": parsed_stmts,
        }

    def _emit_pass2(
        self,
        parsed_stmts: list[tuple[int, str, str, int, str, Any]],
        sec_base: dict[str, int],
        symbols: dict[str, int],
        local_labels: dict[int, list[int]],
        li_two_word_lines: set[int],
        segments: dict[int, bytearray],
        listing: list[str],
        source_map: dict[int, tuple[int, str]],
    ) -> None:
        """Encode Pass 1 IR into machine bytes in segments using resolved symbol table."""

        def _emit_bytes(addr: int, data: bytes) -> None:
            for seg_base, seg_buf in segments.items():
                if seg_base + len(seg_buf) == addr:
                    seg_buf.extend(data)
                    return
            segments[addr] = bytearray(data)

        for line_no, raw_text, sec_name, rel_addr, kind, payload in parsed_stmts:
            addr = u32(sec_base[sec_name] + rel_addr)
            if kind == "LABEL":
                listing.append(f"0x{addr:08X}:             {payload}:")
                continue
            if kind == "DIR_PAD":
                pad_len = payload
                if pad_len > 0:
                    _emit_bytes(addr, b"\x00" * pad_len)
                continue
            if kind == "DIR_BYTES":
                data = payload
                _emit_bytes(addr, data)
                listing.append(f"0x{addr:08X}: [{len(data):3d} bytes] {raw_text}")
                continue
            if kind == "DIR_SPACE":
                count, fill = payload
                if count > 0:
                    _emit_bytes(addr, bytes([fill]) * count)
                listing.append(f"0x{addr:08X}: [{count:3d} fill ] {raw_text}")
                continue
            if kind == "DIR_DATA":
                width, ops = payload
                buf = bytearray()
                fmt_char = {1: "<B", 2: "<H", 4: "<I"}[width]
                mask = (1 << (width * 8)) - 1
                for tok in ops:
                    try:
                        val, _ = self._eval_expr(tok, symbols, local_labels, addr + len(buf))
                    except AssemblyError as exc:
                        raise AssemblyError(str(exc), line_no, raw_text) from exc
                    buf.extend(struct.pack(fmt_char, val & mask))
                _emit_bytes(addr, bytes(buf))
                listing.append(f"0x{addr:08X}: {buf.hex():<12s} {raw_text}")
                continue
            if kind == "INSN":
                mnemonic, ops, n_words = payload
                try:
                    if mnemonic == "li":
                        val, _ = self._eval_expr(ops[1], symbols, local_labels, addr)
                        val_u = u32(val)
                        if line_no in li_two_word_lines:
                            expanded = [
                                ("movhi", [ops[0], str((val_u >> 16) & 0xFFFF)]),
                                ("ori", [ops[0], ops[0], str(val_u & 0xFFFF)]),
                            ]
                        else:
                            expanded = self._expand_pseudo(
                                mnemonic, ops, symbols, local_labels, addr, pass_num=2
                            )
                            assert expanded is not None
                    else:
                        expanded = self._expand_pseudo(
                            mnemonic, ops, symbols, local_labels, addr, pass_num=2
                        )

                    items = expanded if expanded is not None else [(mnemonic, ops)]
                    assert len(items) == n_words, "Internal pass1/pass2 size mismatch"
                    for idx_w, (sub_m, sub_ops) in enumerate(items):
                        word_pc = addr + idx_w * 4
                        word = self._encode_canonical(sub_m, sub_ops, symbols, local_labels, word_pc)
                        _emit_bytes(word_pc, struct.pack("<I", word))
                        source_map[word_pc] = (line_no, raw_text)
                        suffix = f"  ; {raw_text}" if idx_w == 0 else "  ; (expanded)"
                        listing.append(f"0x{word_pc:08X}: 0x{word:08X}  {sub_m} {', '.join(sub_ops)}{suffix}")
                except AssemblyError as exc:
                    raise AssemblyError(str(exc), line_no, raw_text) from exc

    def assemble(self, source: str, entry_symbol: str = "_start") -> AssembledImage:
        """Assemble single Manuscript-32 source module into a complete binary/hex image."""
        ir = self._parse_pass1(source)
        symbols: dict[str, int] = dict(ir["symbols"])
        symbol_sec: dict[str, str] = ir["symbol_sec"]
        local_labels_rel: dict[int, list[tuple[str, int]]] = ir["local_labels_rel"]
        li_two_word_lines: set[int] = ir["li_two_word_lines"]
        sec_offsets: dict[str, int] = ir["sec_offsets"]
        sec_used: set[str] = ir["sec_used"]
        parsed_stmts = ir["parsed_stmts"]

        sec_base: dict[str, int] = {".abs": 0, ".org": 0}
        cursor = self.base_addr
        for sec_name in (".vectors", ".text", ".rodata", ".data", ".bss"):
            if sec_name in sec_used:
                cursor = (cursor + 3) & ~3
                sec_base[sec_name] = cursor
                cursor += sec_offsets[sec_name]
            else:
                sec_base[sec_name] = cursor

        for lbl, s_name in list(symbol_sec.items()):
            if s_name != ".abs":
                symbols[lbl] = u32(sec_base[s_name] + symbols[lbl])

        local_labels: dict[int, list[int]] = {}
        for num, entries in local_labels_rel.items():
            local_labels[num] = sorted(u32(sec_base[s_name] + rel) for s_name, rel in entries)

        segments: dict[int, bytearray] = {}
        listing: list[str] = []
        source_map: dict[int, tuple[int, str]] = {}
        self._emit_pass2(
            parsed_stmts, sec_base, symbols, local_labels, li_two_word_lines, segments, listing, source_map
        )

        entry_addr = symbols.get(entry_symbol, min(segments) if segments else self.base_addr)
        return AssembledImage(
            base_addr=self.base_addr,
            entry_addr=entry_addr,
            segments=segments,
            symbols=symbols,
            listing=listing,
            source_map=source_map,
        )
