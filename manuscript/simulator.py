"""Golden Architectural Reference Simulator for Manuscript-32 (MS32)."""

from __future__ import annotations

import math
import struct
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from manuscript.assembler import AssembledImage
from manuscript.isa import ISASpec, load_isa_spec, s32, sign_extend, u32


class TrapSignal(Exception):
    """Internal synchronous trap signal raised during instruction execution."""

    def __init__(self, cause: int, tval: int = 0) -> None:
        super().__init__(f"Trap cause={cause} tval=0x{u32(tval):08X}")
        self.cause = cause
        self.tval = u32(tval)


def _sat_s32(val: int) -> int:
    if val > 0x7FFFFFFF:
        return 0x7FFFFFFF
    if val < -0x80000000:
        return 0x80000000
    return u32(val)


def _sat_u32(val: int) -> int:
    if val > 0xFFFFFFFF:
        return 0xFFFFFFFF
    if val < 0:
        return 0
    return val


def _sat_s16(val: int) -> int:
    if val > 32767:
        return 32767
    if val < -32768:
        return -32768 & 0xFFFF
    return val & 0xFFFF


def _clz32(val: int) -> int:
    val &= 0xFFFFFFFF
    return 32 if val == 0 else 32 - val.bit_length()


def _ctz32(val: int) -> int:
    val &= 0xFFFFFFFF
    if val == 0:
        return 32
    return (val & -val).bit_length() - 1


def _bitrev32(val: int) -> int:
    val &= 0xFFFFFFFF
    out = 0
    for i in range(32):
        if (val >> i) & 1:
            out |= 1 << (31 - i)
    return out


def _f32_to_float(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", u32(bits)))[0]


def _float_to_f32(val: float) -> int:
    try:
        return struct.unpack("<I", struct.pack("<f", val))[0]
    except OverflowError:
        return 0xFF800000 if val < 0 else 0x7F800000


@dataclass
class CommitRecord:
    """Cycle-level architectural retirement record for RTL differential co-simulation."""

    cycle: int
    pc: int
    word: int
    mnemonic: str
    priv: int
    rd: int = 0
    rd_val: int = 0
    mem_op: str = ""
    mem_addr: int = 0
    mem_val: int = 0
    trap: bool = False
    trap_cause: int = 0
    trap_tval: int = 0

    def to_dict(self) -> dict[str, int | str | bool]:
        return {
            "cycle": self.cycle,
            "pc": self.pc,
            "word": self.word,
            "mnemonic": self.mnemonic,
            "priv": self.priv,
            "rd": self.rd,
            "rd_val": self.rd_val,
            "mem_op": self.mem_op,
            "mem_addr": self.mem_addr,
            "mem_val": self.mem_val,
            "trap": self.trap,
            "trap_cause": self.trap_cause,
            "trap_tval": self.trap_tval,
        }


@dataclass
class SimResult:
    halted: bool
    exit_code: int
    steps: int
    cycles: int
    traps: int
    uart_output: str
    stop_reason: str
    pc: int


class SparseMemory:
    """4-KB page-backed sparse 32-bit physical memory."""

    PAGE_SIZE = 4096

    def __init__(self) -> None:
        self._pages: dict[int, bytearray] = {}

    def _get_page(self, addr: int, create: bool = False) -> bytearray | None:
        page_idx = u32(addr) >> 12
        page = self._pages.get(page_idx)
        if page is None and create:
            page = bytearray(self.PAGE_SIZE)
            self._pages[page_idx] = page
        return page

    def write_bytes(self, addr: int, data: bytes) -> None:
        cur = u32(addr)
        offset = 0
        while offset < len(data):
            page = self._get_page(cur, create=True)
            assert page is not None
            in_page = cur & 0xFFF
            chunk = min(len(data) - offset, self.PAGE_SIZE - in_page)
            page[in_page : in_page + chunk] = data[offset : offset + chunk]
            cur = u32(cur + chunk)
            offset += chunk

    def read_u8(self, addr: int) -> int:
        page = self._get_page(addr, create=False)
        if page is None:
            return 0
        return page[addr & 0xFFF]

    def write_u8(self, addr: int, val: int) -> None:
        page = self._get_page(addr, create=True)
        assert page is not None
        page[addr & 0xFFF] = val & 0xFF

    def read_u16(self, addr: int) -> int:
        return self.read_u8(addr) | (self.read_u8(addr + 1) << 8)

    def write_u16(self, addr: int, val: int) -> None:
        self.write_u8(addr, val & 0xFF)
        self.write_u8(addr + 1, (val >> 8) & 0xFF)

    def read_u32(self, addr: int) -> int:
        page_idx = u32(addr) >> 12
        in_page = addr & 0xFFF
        if in_page <= 4092:
            page = self._pages.get(page_idx)
            if page is None:
                return 0
            return struct.unpack_from("<I", page, in_page)[0]
        return (
            self.read_u8(addr)
            | (self.read_u8(addr + 1) << 8)
            | (self.read_u8(addr + 2) << 16)
            | (self.read_u8(addr + 3) << 24)
        )

    def write_u32(self, addr: int, val: int) -> None:
        page_idx = u32(addr) >> 12
        in_page = addr & 0xFFF
        val = u32(val)
        if in_page <= 4092:
            page = self._get_page(addr, create=True)
            assert page is not None
            struct.pack_into("<I", page, in_page, val)
            return
        self.write_u8(addr, val & 0xFF)
        self.write_u8(addr + 1, (val >> 8) & 0xFF)
        self.write_u8(addr + 2, (val >> 16) & 0xFF)
        self.write_u8(addr + 3, (val >> 24) & 0xFF)


class ManuscriptSimulator:
    """Cycle-and-privilege-accurate Golden Reference Simulator for MS32."""

    CSR_ISA_ID = 0x000
    CSR_EXT_MASK = 0x001
    CSR_IMPL_ID = 0x002
    CSR_HART_ID = 0x003
    CSR_PSW = 0x010
    CSR_EPSW = 0x011
    CSR_EPC = 0x012
    CSR_ECAUSE = 0x013
    CSR_ETVAL = 0x014
    CSR_VTBASE = 0x015
    CSR_KSP = 0x016
    CSR_USP = 0x017
    CSR_KSCRATCH0 = 0x018
    CSR_KSCRATCH1 = 0x019
    CSR_KSCRATCH2 = 0x01A
    CSR_KSCRATCH3 = 0x01B
    CSR_IRQ_EN = 0x030
    CSR_IRQ_PEND = 0x031
    CSR_IRQ_PRIO0 = 0x032
    CSR_IRQ_PRIO1 = 0x033
    CSR_IRQ_PRIO2 = 0x034
    CSR_IRQ_PRIO3 = 0x035
    CSR_IRQ_ACK = 0x03A
    CSR_CYCLE = 0x050
    CSR_CYCLEH = 0x051
    CSR_TIME = 0x052
    CSR_TIMEH = 0x053
    CSR_TIMECMP = 0x054
    CSR_TIMECMPH = 0x055
    CSR_INSTRET = 0x056
    CSR_INSTRETH = 0x057
    CSR_MPU_CFG = 0x080
    CSR_ACC_LO = 0x0A0
    CSR_ACC_HI = 0x0A1
    CSR_FCSR = 0x0A2
    CSR_TSELECT = 0x7A0
    CSR_TDATA1 = 0x7A1
    CSR_TDATA2 = 0x7A2
    CSR_TDATA3 = 0x7A3
    CSR_DCSR = 0x7B0
    CSR_DPC = 0x7B1
    CSR_DSCRATCH = 0x7B2

    FCSR_NX = 1 << 0
    FCSR_UF = 1 << 1
    FCSR_OF = 1 << 2
    FCSR_DZ = 1 << 3
    FCSR_NV = 1 << 4

    PSW_PRIV = 1 << 0
    PSW_IE = 1 << 1
    PSW_FPU_EN = 1 << 2
    PSW_MPU_EN = 1 << 3
    PSW_AUTO_SP = 1 << 4
    PSW_KMPU_EN = 1 << 5

    def __init__(
        self,
        spec: ISASpec | None = None,
        enable_fpu: bool = True,
        board_id: int = 0,
        record_commits: bool = False,
        trace_fn: Callable[[str], None] | None = None,
        uart_cb: Callable[[int], None] | None = None,
    ) -> None:
        self.spec = spec or load_isa_spec()
        self.enable_fpu = enable_fpu
        self.board_id = board_id
        self.record_commits = record_commits
        self.trace_fn = trace_fn
        self.uart_cb = uart_cb
        self.hil_peer: ManuscriptSimulator | None = None
        self.memory = SparseMemory()
        self.reset()

    def connect_hil_peer(self, peer: "ManuscriptSimulator") -> None:
        """Bidirectionally link two simulators over simulated PMOD HIL_LINK (0xF0008000)."""
        self.hil_peer = peer
        peer.hil_peer = self

    def reset(self, pc: int = 0x00000000) -> None:
        self.pc: int = u32(pc)
        self.gpr: list[int] = [0] * 32
        self.fpr: list[int] = [0] * 32
        self.acc: int = 0  # signed/unsigned 64-bit accumulator stored masked 64-bit
        self.cycles: int = 0
        self.time: int = 0
        self.instret: int = 0
        self.traps: int = 0
        self.halted: bool = False
        self.debug_paused: bool = False
        self.exit_code: int = 0
        self.stop_reason: str = "running"
        self.commits: list[CommitRecord] = []

        self.reservation_valid: bool = False
        self.reservation_addr: int = 0

        self.uart_tx = bytearray()
        self.uart_rx: deque[int] = deque()
        self.hil_rx: deque[int] = deque()
        self.gpio_out: int = 0
        self.gpio_in: int = 0
        self.gpio_dir: int = 0
        self.sw_breakpoints: set[int] = set()

        # 4 Hardware debug triggers (type=2 mcontrol)
        self.triggers: list[list[int]] = [[0, 0, 0] for _ in range(4)]

        # Step commit transient tracking
        self._step_rd: int = 0
        self._step_rd_val: int = 0
        self._step_mem_op: str = ""
        self._step_mem_addr: int = 0
        self._step_mem_val: int = 0

        enabled = {k for k, v in self.spec.extensions.items() if v.get("mandatory", False)}
        if self.enable_fpu:
            enabled.add("F")
        ext_mask = self.spec.ext_mask_value(enabled)

        self.csrs: dict[int, int] = {addr: 0 for addr in self.spec.csrs_by_addr}
        self.csrs[self.CSR_ISA_ID] = self.spec.isa_id_value
        self.csrs[self.CSR_EXT_MASK] = ext_mask
        self.csrs[self.CSR_IMPL_ID] = 0x4E550100  # Nucleus Reference Golden Model v1.0
        self.csrs[self.CSR_HART_ID] = self.board_id
        self.csrs[self.CSR_PSW] = self.PSW_PRIV | self.PSW_AUTO_SP | (self.PSW_FPU_EN if self.enable_fpu else 0)
        self.csrs[self.CSR_IRQ_PRIO0] = 0x11111111
        self.csrs[self.CSR_IRQ_PRIO1] = 0x11111111
        self.csrs[self.CSR_IRQ_PRIO2] = 0x11111111
        self.csrs[self.CSR_IRQ_PRIO3] = 0x11111111
        self.csrs[self.CSR_TIMECMP] = 0xFFFFFFFF
        self.csrs[self.CSR_TIMECMPH] = 0xFFFFFFFF
        self.csrs[self.CSR_MPU_CFG] = 8  # 8 regions implemented

    def load_image(self, image: AssembledImage, reset_pc: int | None = None) -> None:
        self.reset(pc=image.entry_addr if reset_pc is None else reset_pc)
        for addr, buf in image.segments.items():
            self.memory.write_bytes(addr, bytes(buf))

    def load_elf(self, raw: bytes) -> None:
        from manuscript.elf import parse_elf32

        elf = parse_elf32(raw)
        self.reset(pc=elf.entry_addr)
        for vaddr, _flags, data in elf.segments:
            self.memory.write_bytes(vaddr, data)

    def load_ms32x(self, raw: bytes) -> None:
        import zlib

        if len(raw) < 24 or raw[:4] != b"MS32":
            raise ValueError("Invalid MS32X executable header")
        _magic, _ver, entry, load_addr, size, crc = struct.unpack_from("<4sIIIII", raw, 0)
        payload = raw[24 : 24 + size]
        if (zlib.crc32(payload) & 0xFFFFFFFF) != crc:
            raise ValueError("MS32X CRC32 checksum mismatch")
        self.reset(pc=entry)
        self.memory.write_bytes(load_addr, payload)

    def load_bytes(self, data: bytes, load_addr: int = 0x00000000, reset_pc: int | None = None) -> None:
        if len(data) >= 4 and data[:4] == b"\x7fELF":
            self.load_elf(data)
            return
        if len(data) >= 24 and data[:4] == b"MS32":
            self.load_ms32x(data)
            return
        self.reset(pc=load_addr if reset_pc is None else reset_pc)
        self.memory.write_bytes(load_addr, data)

    def feed_uart_rx(self, data: bytes | str) -> None:
        raw = data.encode("latin-1") if isinstance(data, str) else data
        self.uart_rx.extend(raw)

    def raise_irq(self, irq_id: int) -> None:
        if 0 <= irq_id < 32:
            self.csrs[self.CSR_IRQ_PEND] |= 1 << irq_id

    def _priv(self) -> int:
        return self.csrs[self.CSR_PSW] & self.PSW_PRIV

    def _get_timecmp64(self) -> int:
        return (self.csrs[self.CSR_TIMECMPH] << 32) | self.csrs[self.CSR_TIMECMP]

    def _update_timer_irq(self) -> None:
        if self.time >= self._get_timecmp64():
            self.csrs[self.CSR_IRQ_PEND] |= 1 << 0
        else:
            self.csrs[self.CSR_IRQ_PEND] &= ~(1 << 0)

    def _irq_priority(self, irq_id: int) -> int:
        reg = self.CSR_IRQ_PRIO0 + (irq_id // 8)
        shift = (irq_id % 8) * 4
        return (self.csrs[reg] >> shift) & 0xF

    def _highest_pending_irq(self) -> int | None:
        pending = self.csrs[self.CSR_IRQ_PEND] & self.csrs[self.CSR_IRQ_EN]
        if pending == 0:
            return None
        thresh = (self.csrs[self.CSR_PSW] >> 8) & 0xF
        best_id: int | None = None
        best_prio = -1
        for irq_id in range(32):
            if (pending >> irq_id) & 1:
                prio = self._irq_priority(irq_id)
                if prio > thresh and prio > best_prio:
                    best_prio = prio
                    best_id = irq_id
        return best_id

    def _check_mpu(self, addr: int, access_kind: str) -> None:
        """Enforce 8-region Base+Limit Hardware MPU (Region 0 highest priority)."""
        addr = u32(addr)
        psw = self.csrs[self.CSR_PSW]
        priv = psw & self.PSW_PRIV
        if priv == 0:
            if not (psw & self.PSW_MPU_EN):
                return
        else:
            if not (psw & self.PSW_KMPU_EN):
                return

        page = addr >> 8
        matched_idx: int | None = None
        matched_base = 0
        for idx in range(8):
            base_val = self.csrs[0x081 + idx]
            if not (base_val & (1 << 0)):
                continue
            limit_val = self.csrs[0x091 + idx]
            if (base_val >> 8) <= page <= (limit_val >> 8):
                matched_idx = idx
                matched_base = base_val
                break

        kind_code = {"R": 1, "W": 2, "X": 3}[access_kind]

        def _fault(region_id: int) -> None:
            cfg = self.csrs[self.CSR_MPU_CFG] & ~0x0FF0
            cfg |= (kind_code & 0xF) << 4
            cfg |= (region_id & 0xF) << 8
            self.csrs[self.CSR_MPU_CFG] = cfg
            raise TrapSignal(self.spec.exceptions_by_name["EXC_MPU_FAULT"], addr)

        if matched_idx is None:
            if priv == 1 and (self.csrs[self.CSR_MPU_CFG] & (1 << 16)):
                return  # Kernel background RWX enabled
            _fault(0xF)

        if priv == 0 and not (matched_base & (1 << 4)):  # MPU_USER bit
            _fault(matched_idx)

        perm_bit = {"R": 1 << 1, "W": 1 << 2, "X": 1 << 3}[access_kind]
        if not (matched_base & perm_bit):
            _fault(matched_idx)

    def _read_csr(self, addr: int, instr_word: int) -> int:
        csr_def = self.spec.csrs_by_addr.get(addr)
        if csr_def is None:
            raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], instr_word)
        if csr_def.privilege == "K" and self._priv() == 0:
            raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], instr_word)

        if addr == self.CSR_CYCLE:
            return self.cycles & 0xFFFFFFFF
        if addr == self.CSR_CYCLEH:
            return (self.cycles >> 32) & 0xFFFFFFFF
        if addr == self.CSR_TIME:
            return self.time & 0xFFFFFFFF
        if addr == self.CSR_TIMEH:
            return (self.time >> 32) & 0xFFFFFFFF
        if addr == self.CSR_INSTRET:
            return self.instret & 0xFFFFFFFF
        if addr == self.CSR_INSTRETH:
            return (self.instret >> 32) & 0xFFFFFFFF
        if addr == self.CSR_ACC_LO:
            return self.acc & 0xFFFFFFFF
        if addr == self.CSR_ACC_HI:
            return (self.acc >> 32) & 0xFFFFFFFF
        if addr == self.CSR_IRQ_ACK:
            irq_id = self._highest_pending_irq()
            return 0xFFFFFFFF if irq_id is None else irq_id
        if addr in (self.CSR_TDATA1, self.CSR_TDATA2, self.CSR_TDATA3):
            idx = self.csrs[self.CSR_TSELECT] & 0x3
            return self.triggers[idx][addr - self.CSR_TDATA1]
        return self.csrs.get(addr, 0)

    def _write_csr(self, addr: int, value: int, instr_word: int) -> None:
        csr_def = self.spec.csrs_by_addr.get(addr)
        if csr_def is None:
            raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], instr_word)
        if csr_def.privilege == "K" and self._priv() == 0:
            raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], instr_word)
        if csr_def.access == "RO":
            raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], instr_word)

        value = u32(value)
        if addr == self.CSR_ACC_LO:
            self.acc = (self.acc & 0xFFFFFFFF00000000) | value
            return
        if addr == self.CSR_ACC_HI:
            self.acc = (self.acc & 0x00000000FFFFFFFF) | (value << 32)
            return
        if addr == self.CSR_IRQ_PEND:
            # Hardware-owned IRQ0 (timer) reflects TIMECMP, bit 1 SW_IRQ is software-writable
            sw_mask = 1 << 1
            self.csrs[self.CSR_IRQ_PEND] = (self.csrs[self.CSR_IRQ_PEND] & ~sw_mask) | (value & sw_mask)
            return
        if 0x081 <= addr <= 0x088:
            if self.csrs[addr] & (1 << 6):  # LOCK bit
                return
        if 0x091 <= addr <= 0x098:
            base_val = self.csrs[addr - 0x10]
            if base_val & (1 << 6):  # LOCK bit
                return
        if addr == self.CSR_MPU_CFG:
            # Preserve read-only region count [3:0]
            self.csrs[addr] = (value & ~0xF) | 8
            return
        if addr == self.CSR_TSELECT:
            self.csrs[addr] = value & 0x3
            return
        if addr in (self.CSR_TDATA1, self.CSR_TDATA2, self.CSR_TDATA3):
            idx = self.csrs[self.CSR_TSELECT] & 0x3
            self.triggers[idx][addr - self.CSR_TDATA1] = value
            return
        self.csrs[addr] = value
        if addr in (self.CSR_TIMECMP, self.CSR_TIMECMPH):
            self._update_timer_irq()

    def _check_triggers(self, addr: int, kind: str) -> None:
        """Check hardware breakpoint/watchpoint triggers (tselect/tdata1/tdata2)."""
        bit = {"R": 1 << 0, "W": 1 << 1, "X": 1 << 2}[kind]
        addr = u32(addr)
        for tdata1, tdata2, _tdata3 in self.triggers:
            # Trigger type 2 (mcontrol) active when (tdata1 >> 28) == 2 and bit enabled
            if ((tdata1 >> 28) & 0xF) == 2 and (tdata1 & bit):
                if addr == u32(tdata2):
                    if (tdata1 >> 12) & 1:
                        # Action=1 -> Hardware Debug Halt
                        self.csrs[self.CSR_DPC] = self.pc
                        self.csrs[self.CSR_DCSR] = (self.csrs[self.CSR_DCSR] & ~(7 << 6)) | (2 << 6)
                        self.debug_paused = True
                        self.stop_reason = "debug_trigger"
                        raise TrapSignal(-1, addr)
                    raise TrapSignal(self.spec.exceptions_by_name["EXC_BREAKPOINT"], addr)

    def _mem_read(self, addr: int, size: int) -> int:
        addr = u32(addr)
        if size == 2 and (addr & 1):
            raise TrapSignal(self.spec.exceptions_by_name["EXC_LOAD_MISALIGN"], addr)
        if size == 4 and (addr & 3):
            raise TrapSignal(self.spec.exceptions_by_name["EXC_LOAD_MISALIGN"], addr)
        self._check_mpu(addr, "R")
        self._check_triggers(addr, "R")

        val = 0
        if addr >= 0xF0000000:
            if addr == self.spec.uart_mmio_offsets["RX_DATA"]:
                val = self.uart_rx.popleft() if self.uart_rx else 0
            elif addr == self.spec.uart_mmio_offsets["STATUS"]:
                val = 0x1 | (0x2 if self.uart_rx else 0x0)
            elif addr == self.spec.uart_mmio_offsets["TX_DATA"]:
                val = 0
            elif addr == 0xF0001000:  # GPIO.DATA_IN
                val = self.gpio_in
            elif addr == 0xF0001004:  # GPIO.DATA_OUT
                val = self.gpio_out
            elif addr == 0xF0001008:  # GPIO.DIR
                val = self.gpio_dir
            elif addr == 0xF0008004:  # HIL_LINK.RX_DATA
                val = self.hil_rx.popleft() if self.hil_rx else 0
                if not self.hil_rx:
                    self.csrs[self.CSR_IRQ_PEND] &= ~(1 << 7)
            elif addr == 0xF0008008:  # HIL_LINK.STATUS
                val = 0x1 | (0x2 if self.hil_rx else 0x0) | (0x4 if self.hil_peer else 0x0)
            elif addr == 0xF000F000:  # SYSCTRL.BOARD_ID
                val = self.board_id
            elif addr == 0xF000F004:  # SYSCTRL.CLK_FREQ_HZ (50 MHz Tang Primer 25K default)
                val = 50_000_000
            else:
                val = self.memory.read_u32(addr) if size == 4 else (self.memory.read_u16(addr) if size == 2 else self.memory.read_u8(addr))
        else:
            if size == 1:
                val = self.memory.read_u8(addr)
            elif size == 2:
                val = self.memory.read_u16(addr)
            else:
                val = self.memory.read_u32(addr)

        self._step_mem_op = f"R{size * 8}"
        self._step_mem_addr = addr
        self._step_mem_val = val
        return val

    def _mem_write(self, addr: int, size: int, val: int) -> None:
        addr = u32(addr)
        val = u32(val)
        if size == 2 and (addr & 1):
            raise TrapSignal(self.spec.exceptions_by_name["EXC_STORE_MISALIGN"], addr)
        if size == 4 and (addr & 3):
            raise TrapSignal(self.spec.exceptions_by_name["EXC_STORE_MISALIGN"], addr)
        self._check_mpu(addr, "W")
        self._check_triggers(addr, "W")

        self._step_mem_op = f"W{size * 8}"
        self._step_mem_addr = addr
        self._step_mem_val = val

        # Invalidate atomic reservation if another store writes to reserved word
        if self.reservation_valid and (addr & ~3) == (self.reservation_addr & ~3):
            self.reservation_valid = False

        if addr == self.spec.uart_mmio_offsets["TX_DATA"]:
            ch = val & 0xFF
            self.uart_tx.append(ch)
            if self.uart_cb is not None:
                self.uart_cb(ch)
            return
        if addr == self.spec.uart_mmio_offsets["SIM_EXIT"]:
            self.halted = True
            self.exit_code = val
            self.stop_reason = "mmio_exit"
            return
        if addr == 0xF0001004:  # GPIO.DATA_OUT
            self.gpio_out = val
            return
        if addr == 0xF0001008:  # GPIO.DIR
            self.gpio_dir = val
            return
        if addr == 0xF0008000:  # HIL_LINK.TX_DATA
            if self.hil_peer is not None:
                self.hil_peer.hil_rx.append(val)
                self.hil_peer.raise_irq(7)  # IRQ_HIL_LINK
            return

        if size == 1:
            self.memory.write_u8(addr, val)
        elif size == 2:
            self.memory.write_u16(addr, val)
        else:
            self.memory.write_u32(addr, val)

    def _enter_trap(self, cause: int, tval: int, is_irq: bool, epc_val: int) -> None:
        self.traps += 1
        old_psw = self.csrs[self.CSR_PSW]
        self.csrs[self.CSR_EPSW] = old_psw
        self.csrs[self.CSR_EPC] = u32(epc_val)
        self.csrs[self.CSR_ECAUSE] = ((1 << 31) if is_irq else 0) | (cause & 0xFFFF)
        self.csrs[self.CSR_ETVAL] = u32(tval)

        # Auto-swap USP / KSP when transitioning User -> Kernel
        if (old_psw & self.PSW_PRIV) == 0 and (old_psw & self.PSW_AUTO_SP):
            self.csrs[self.CSR_USP] = self.gpr[2]
            self.gpr[2] = self.csrs[self.CSR_KSP]

        # Enter Kernel mode with interrupts globally masked
        new_psw = (old_psw | self.PSW_PRIV) & ~self.PSW_IE
        self.csrs[self.CSR_PSW] = new_psw

        vt = self.csrs[self.CSR_VTBASE]
        base = vt & 0xFFFFFFFC
        mode = vt & 0x3
        if is_irq and mode == 1:
            self.pc = u32(base + (16 + (cause & 0x1F)) * 4)
        else:
            self.pc = u32(base)

    def _set_gpr(self, rd: int, val: int) -> None:
        if rd != 0:
            uval = u32(val)
            self.gpr[rd] = uval
            self._step_rd = rd
            self._step_rd_val = uval

    def step(self) -> None:
        """Execute a single instruction or deliver a pending enabled interrupt."""
        if self.halted or self.debug_paused:
            return

        self._step_rd = 0
        self._step_rd_val = 0
        self._step_mem_op = ""
        self._step_mem_addr = 0
        self._step_mem_val = 0

        self._update_timer_irq()
        if self.csrs[self.CSR_PSW] & self.PSW_IE:
            irq_id = self._highest_pending_irq()
            if irq_id is not None:
                self._enter_trap(irq_id, irq_id, is_irq=True, epc_val=self.pc)
                if self.record_commits:
                    self.commits.append(
                        CommitRecord(
                            cycle=self.cycles,
                            pc=self.csrs[self.CSR_EPC],
                            word=0,
                            mnemonic="<IRQ>",
                            priv=1,
                            trap=True,
                            trap_cause=irq_id | 0x80000000,
                            trap_tval=irq_id,
                        )
                    )
                return

        cur_pc = self.pc
        cur_priv = self._priv()
        word = 0
        mnem = "<INVALID>"
        try:
            if cur_pc in self.sw_breakpoints:
                self.csrs[self.CSR_DPC] = cur_pc
                self.csrs[self.CSR_DCSR] = (self.csrs[self.CSR_DCSR] & ~(7 << 6)) | (1 << 6)
                self.debug_paused = True
                self.stop_reason = "sw_breakpoint"
                return
            if cur_pc & 3:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_INSTR_MISALIGN"], cur_pc)
            self._check_mpu(cur_pc, "X")
            self._check_triggers(cur_pc, "X")
            word = self.memory.read_u32(cur_pc)
            decoded = self.spec.decode_word(word)
            if decoded is None:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], word)
            inst, f = decoded
            mnem = inst.mnemonic
            next_pc = self._execute_decoded(inst.mnemonic, inst.ext, f, word, cur_pc)
            self.pc = u32(next_pc)
            self.instret += 1
            if self.record_commits:
                self.commits.append(
                    CommitRecord(
                        cycle=self.cycles,
                        pc=cur_pc,
                        word=word,
                        mnemonic=mnem,
                        priv=cur_priv,
                        rd=self._step_rd,
                        rd_val=self._step_rd_val,
                        mem_op=self._step_mem_op,
                        mem_addr=self._step_mem_addr,
                        mem_val=self._step_mem_val,
                    )
                )
            if self.csrs[self.CSR_DCSR] & (1 << 2):  # DCSR.STEP
                self.csrs[self.CSR_DPC] = self.pc
                self.csrs[self.CSR_DCSR] = (self.csrs[self.CSR_DCSR] & ~(7 << 6)) | (4 << 6)
                self.debug_paused = True
                self.stop_reason = "debug_step"
        except TrapSignal as trap:
            if trap.cause == -1:
                return  # Hardware debug trigger paused cleanly
            self._enter_trap(trap.cause, trap.tval, is_irq=False, epc_val=cur_pc)
            if self.record_commits:
                self.commits.append(
                    CommitRecord(
                        cycle=self.cycles,
                        pc=cur_pc,
                        word=word,
                        mnemonic=mnem,
                        priv=cur_priv,
                        trap=True,
                        trap_cause=trap.cause,
                        trap_tval=trap.tval,
                    )
                )
        finally:
            if not self.debug_paused:
                self.cycles += 1
                self.time += 1
                self._update_timer_irq()

    def _execute_decoded(
        self, m: str, ext: str, f: dict[str, int], word: int, cur_pc: int
    ) -> int:
        if ext == "F":
            if not self.enable_fpu or not (self.csrs[self.CSR_PSW] & self.PSW_FPU_EN):
                raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], word)

        next_pc = u32(cur_pc + 4)

        # ---- Base Integer R-Type ----
        if m == "add":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] + self.gpr[f["rs2"]])
        elif m == "sub":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] - self.gpr[f["rs2"]])
        elif m == "and":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & self.gpr[f["rs2"]])
        elif m == "or":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] | self.gpr[f["rs2"]])
        elif m == "xor":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] ^ self.gpr[f["rs2"]])
        elif m == "nor":
            self._set_gpr(f["rd"], ~(self.gpr[f["rs1"]] | self.gpr[f["rs2"]]))
        elif m == "sll":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] << (self.gpr[f["rs2"]] & 31))
        elif m == "srl":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] >> (self.gpr[f["rs2"]] & 31))
        elif m == "sra":
            self._set_gpr(f["rd"], s32(self.gpr[f["rs1"]]) >> (self.gpr[f["rs2"]] & 31))
        elif m == "slt":
            self._set_gpr(f["rd"], 1 if s32(self.gpr[f["rs1"]]) < s32(self.gpr[f["rs2"]]) else 0)
        elif m == "sltu":
            self._set_gpr(f["rd"], 1 if self.gpr[f["rs1"]] < self.gpr[f["rs2"]] else 0)
        elif m == "seq":
            self._set_gpr(f["rd"], 1 if self.gpr[f["rs1"]] == self.gpr[f["rs2"]] else 0)
        elif m == "sne":
            self._set_gpr(f["rd"], 1 if self.gpr[f["rs1"]] != self.gpr[f["rs2"]] else 0)
        elif m == "sge":
            self._set_gpr(f["rd"], 1 if s32(self.gpr[f["rs1"]]) >= s32(self.gpr[f["rs2"]]) else 0)
        elif m == "sgeu":
            self._set_gpr(f["rd"], 1 if self.gpr[f["rs1"]] >= self.gpr[f["rs2"]] else 0)

        # ---- M Extension ----
        elif m == "mul":
            self._set_gpr(f["rd"], s32(self.gpr[f["rs1"]]) * s32(self.gpr[f["rs2"]]))
        elif m == "mulh":
            self._set_gpr(f["rd"], (s32(self.gpr[f["rs1"]]) * s32(self.gpr[f["rs2"]])) >> 32)
        elif m == "mulhsu":
            self._set_gpr(f["rd"], (s32(self.gpr[f["rs1"]]) * self.gpr[f["rs2"]]) >> 32)
        elif m == "mulhu":
            self._set_gpr(f["rd"], (self.gpr[f["rs1"]] * self.gpr[f["rs2"]]) >> 32)
        elif m == "div":
            a, b = s32(self.gpr[f["rs1"]]), s32(self.gpr[f["rs2"]])
            if b == 0:
                res = -1
            elif a == -0x80000000 and b == -1:
                res = -0x80000000
            else:
                res = int(a / b)
            self._set_gpr(f["rd"], res)
        elif m == "divu":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            self._set_gpr(f["rd"], 0xFFFFFFFF if b == 0 else (a // b))
        elif m == "rem":
            a, b = s32(self.gpr[f["rs1"]]), s32(self.gpr[f["rs2"]])
            if b == 0:
                res = a
            elif a == -0x80000000 and b == -1:
                res = 0
            else:
                q = int(a / b)
                res = a - q * b
            self._set_gpr(f["rd"], res)
        elif m == "remu":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            self._set_gpr(f["rd"], a if b == 0 else (a % b))

        # ---- B Extension ----
        elif m == "clz":
            self._set_gpr(f["rd"], _clz32(self.gpr[f["rs1"]]))
        elif m == "ctz":
            self._set_gpr(f["rd"], _ctz32(self.gpr[f["rs1"]]))
        elif m == "popcnt":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]].bit_count())
        elif m == "rev":
            v = self.gpr[f["rs1"]]
            self._set_gpr(
                f["rd"],
                ((v & 0xFF) << 24) | ((v & 0xFF00) << 8) | ((v >> 8) & 0xFF00) | ((v >> 24) & 0xFF),
            )
        elif m == "bitrev":
            self._set_gpr(f["rd"], _bitrev32(self.gpr[f["rs1"]]))
        elif m == "sext.b":
            self._set_gpr(f["rd"], sign_extend(self.gpr[f["rs1"]] & 0xFF, 8))
        elif m == "sext.h":
            self._set_gpr(f["rd"], sign_extend(self.gpr[f["rs1"]] & 0xFFFF, 16))
        elif m == "zext.h":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & 0xFFFF)
        elif m == "rol":
            sh = self.gpr[f["rs2"]] & 31
            v = self.gpr[f["rs1"]]
            self._set_gpr(f["rd"], (v << sh) | (v >> ((32 - sh) & 31)))
        elif m == "ror":
            sh = self.gpr[f["rs2"]] & 31
            v = self.gpr[f["rs1"]]
            self._set_gpr(f["rd"], (v >> sh) | (v << ((32 - sh) & 31)))
        elif m == "andn":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & ~self.gpr[f["rs2"]])
        elif m == "orn":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] | ~self.gpr[f["rs2"]])
        elif m == "xnor":
            self._set_gpr(f["rd"], ~(self.gpr[f["rs1"]] ^ self.gpr[f["rs2"]]))
        elif m == "min":
            self._set_gpr(f["rd"], min(s32(self.gpr[f["rs1"]]), s32(self.gpr[f["rs2"]])))
        elif m == "max":
            self._set_gpr(f["rd"], max(s32(self.gpr[f["rs1"]]), s32(self.gpr[f["rs2"]])))
        elif m == "minu":
            self._set_gpr(f["rd"], min(self.gpr[f["rs1"]], self.gpr[f["rs2"]]))
        elif m == "maxu":
            self._set_gpr(f["rd"], max(self.gpr[f["rs1"]], self.gpr[f["rs2"]]))
        elif m == "bset":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] | (1 << (self.gpr[f["rs2"]] & 31)))
        elif m == "bclr":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & ~(1 << (self.gpr[f["rs2"]] & 31)))
        elif m == "binv":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] ^ (1 << (self.gpr[f["rs2"]] & 31)))
        elif m == "bext":
            self._set_gpr(f["rd"], (self.gpr[f["rs1"]] >> (self.gpr[f["rs2"]] & 31)) & 1)

        # ---- Zfx DSP & Saturating Extension ----
        elif m == "qadd":
            self._set_gpr(f["rd"], _sat_s32(s32(self.gpr[f["rs1"]]) + s32(self.gpr[f["rs2"]])))
        elif m == "qsub":
            self._set_gpr(f["rd"], _sat_s32(s32(self.gpr[f["rs1"]]) - s32(self.gpr[f["rs2"]])))
        elif m == "qaddu":
            self._set_gpr(f["rd"], _sat_u32(self.gpr[f["rs1"]] + self.gpr[f["rs2"]]))
        elif m == "qsubu":
            self._set_gpr(f["rd"], _sat_u32(self.gpr[f["rs1"]] - self.gpr[f["rs2"]]))
        elif m == "q15mul":
            a16 = sign_extend(self.gpr[f["rs1"]] & 0xFFFF, 16)
            b16 = sign_extend(self.gpr[f["rs2"]] & 0xFFFF, 16)
            self._set_gpr(f["rd"], _sat_s32((a16 * b16) << 1))
        elif m == "q31mul":
            prod = (s32(self.gpr[f["rs1"]]) * s32(self.gpr[f["rs2"]])) >> 31
            self._set_gpr(f["rd"], _sat_s32(prod))
        elif m == "add16":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            lo = ((a & 0xFFFF) + (b & 0xFFFF)) & 0xFFFF
            hi = (((a >> 16) & 0xFFFF) + ((b >> 16) & 0xFFFF)) & 0xFFFF
            self._set_gpr(f["rd"], (hi << 16) | lo)
        elif m == "sub16":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            lo = ((a & 0xFFFF) - (b & 0xFFFF)) & 0xFFFF
            hi = (((a >> 16) & 0xFFFF) - ((b >> 16) & 0xFFFF)) & 0xFFFF
            self._set_gpr(f["rd"], (hi << 16) | lo)
        elif m == "qadd16":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            lo = _sat_s16(sign_extend(a, 16) + sign_extend(b, 16))
            hi = _sat_s16(sign_extend(a >> 16, 16) + sign_extend(b >> 16, 16))
            self._set_gpr(f["rd"], (hi << 16) | lo)
        elif m == "qsub16":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            lo = _sat_s16(sign_extend(a, 16) - sign_extend(b, 16))
            hi = _sat_s16(sign_extend(a >> 16, 16) - sign_extend(b >> 16, 16))
            self._set_gpr(f["rd"], (hi << 16) | lo)
        elif m == "dot16":
            a, b = self.gpr[f["rs1"]], self.gpr[f["rs2"]]
            p0 = sign_extend(a, 16) * sign_extend(b, 16)
            p1 = sign_extend(a >> 16, 16) * sign_extend(b >> 16, 16)
            self._set_gpr(f["rd"], _sat_s32(p0 + p1))
        elif m == "macc":
            self.acc = (self.acc + s32(self.gpr[f["rs1"]]) * s32(self.gpr[f["rs2"]])) & 0xFFFFFFFFFFFFFFFF
        elif m == "msub":
            self.acc = (self.acc - s32(self.gpr[f["rs1"]]) * s32(self.gpr[f["rs2"]])) & 0xFFFFFFFFFFFFFFFF
        elif m == "maccu":
            self.acc = (self.acc + self.gpr[f["rs1"]] * self.gpr[f["rs2"]]) & 0xFFFFFFFFFFFFFFFF
        elif m == "msubu":
            self.acc = (self.acc - self.gpr[f["rs1"]] * self.gpr[f["rs2"]]) & 0xFFFFFFFFFFFFFFFF
        elif m == "clracc":
            self.acc = 0
        elif m == "mfacclo":
            self._set_gpr(f["rd"], self.acc & 0xFFFFFFFF)
        elif m == "mfacchi":
            self._set_gpr(f["rd"], (self.acc >> 32) & 0xFFFFFFFF)
        elif m == "mtacclo":
            self.acc = (self.acc & 0xFFFFFFFF00000000) | self.gpr[f["rs1"]]
        elif m == "mtacchi":
            self.acc = (self.acc & 0x00000000FFFFFFFF) | (self.gpr[f["rs1"]] << 32)

        # ---- SH Format ----
        elif m == "slli":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] << f["imm5a"])
        elif m == "srli":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] >> f["imm5a"])
        elif m == "srai":
            self._set_gpr(f["rd"], s32(self.gpr[f["rs1"]]) >> f["imm5a"])
        elif m == "rori":
            sh = f["imm5a"]
            v = self.gpr[f["rs1"]]
            self._set_gpr(f["rd"], (v >> sh) | (v << ((32 - sh) & 31)))
        elif m == "bseti":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] | (1 << f["imm5a"]))
        elif m == "bclri":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & ~(1 << f["imm5a"]))
        elif m == "binvi":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] ^ (1 << f["imm5a"]))
        elif m == "bexti":
            self._set_gpr(f["rd"], (self.gpr[f["rs1"]] >> f["imm5a"]) & 1)
        elif m == "bfextu":
            lsb, width = f["imm5a"], f["imm5b"] + 1
            mask = (1 << width) - 1 if width < 32 else 0xFFFFFFFF
            self._set_gpr(f["rd"], (self.gpr[f["rs1"]] >> lsb) & mask)
        elif m == "bfexts":
            lsb, width = f["imm5a"], f["imm5b"] + 1
            eff_w = min(width, 32 - lsb)
            raw = (self.gpr[f["rs1"]] >> lsb) & ((1 << eff_w) - 1)
            self._set_gpr(f["rd"], sign_extend(raw, eff_w))

        # ---- Immediate ALU & Upper ----
        elif m == "movhi":
            self._set_gpr(f["rd"], f["imm16"] << 16)
        elif m == "addi":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] + f["simm16"])
        elif m == "slti":
            self._set_gpr(f["rd"], 1 if s32(self.gpr[f["rs1"]]) < f["simm16"] else 0)
        elif m == "sltiu":
            self._set_gpr(f["rd"], 1 if self.gpr[f["rs1"]] < u32(f["simm16"]) else 0)
        elif m == "andi":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] & f["imm16"])
        elif m == "ori":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] | f["imm16"])
        elif m == "xori":
            self._set_gpr(f["rd"], self.gpr[f["rs1"]] ^ f["imm16"])
        elif m == "lui":
            self._set_gpr(f["rd"], f["imm20"] << 12)
        elif m == "auipc":
            self._set_gpr(f["rd"], cur_pc + (f["simm20"] << 12))

        # ---- Loads / Stores ----
        elif m == "lb":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._set_gpr(f["rd"], sign_extend(self._mem_read(addr, 1), 8))
        elif m == "lbu":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._set_gpr(f["rd"], self._mem_read(addr, 1))
        elif m == "lh":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._set_gpr(f["rd"], sign_extend(self._mem_read(addr, 2), 16))
        elif m == "lhu":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._set_gpr(f["rd"], self._mem_read(addr, 2))
        elif m == "lw":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._set_gpr(f["rd"], self._mem_read(addr, 4))
        elif m == "sb":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._mem_write(addr, 1, self.gpr[f["rs2"]])
        elif m == "sh":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._mem_write(addr, 2, self.gpr[f["rs2"]])
        elif m == "sw":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._mem_write(addr, 4, self.gpr[f["rs2"]])

        # ---- Branches / Jumps ----
        elif m == "beq":
            if self.gpr[f["rs1"]] == self.gpr[f["rs2"]]:
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "bne":
            if self.gpr[f["rs1"]] != self.gpr[f["rs2"]]:
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "blt":
            if s32(self.gpr[f["rs1"]]) < s32(self.gpr[f["rs2"]]):
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "bge":
            if s32(self.gpr[f["rs1"]]) >= s32(self.gpr[f["rs2"]]):
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "bltu":
            if self.gpr[f["rs1"]] < self.gpr[f["rs2"]]:
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "bgeu":
            if self.gpr[f["rs1"]] >= self.gpr[f["rs2"]]:
                next_pc = u32(cur_pc + (f["simm16"] << 2))
        elif m == "jal":
            self._set_gpr(f["rd"], cur_pc + 4)
            next_pc = u32(cur_pc + (f["simm21"] << 2))
        elif m == "jalr":
            target = u32(self.gpr[f["rs1"]] + f["simm16"]) & ~3
            self._set_gpr(f["rd"], cur_pc + 4)
            next_pc = target

        # ---- Atomics ----
        elif m == "lr.w":
            addr = self.gpr[f["rs1"]]
            val = self._mem_read(addr, 4)
            self.reservation_valid = True
            self.reservation_addr = addr
            self._set_gpr(f["rd"], val)
        elif m == "sc.w":
            addr = self.gpr[f["rs1"]]
            if addr & 3:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_STORE_MISALIGN"], addr)
            self._check_mpu(addr, "W")
            if self.reservation_valid and self.reservation_addr == addr:
                self.reservation_valid = False
                self._mem_write(addr, 4, self.gpr[f["rs2"]])
                self._set_gpr(f["rd"], 0)
            else:
                self.reservation_valid = False
                self._set_gpr(f["rd"], 1)
        elif m.startswith("amo"):
            addr = self.gpr[f["rs1"]]
            old = self._mem_read(addr, 4)
            src = self.gpr[f["rs2"]]
            if m == "amoswap.w":
                new = src
            elif m == "amoadd.w":
                new = old + src
            elif m == "amoand.w":
                new = old & src
            elif m == "amoor.w":
                new = old | src
            elif m == "amoxor.w":
                new = old ^ src
            elif m == "amomin.w":
                new = min(s32(old), s32(src))
            elif m == "amomax.w":
                new = max(s32(old), s32(src))
            elif m == "amominu.w":
                new = min(old, src)
            elif m == "amomaxu.w":
                new = max(old, src)
            else:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], word)
            self._mem_write(addr, 4, new)
            self._set_gpr(f["rd"], old)

        # ---- CSR ----
        elif m in ("csrrw", "csrrs", "csrrc", "csrrwi", "csrrsi", "csrrci"):
            csr_addr = f["csr12"]
            wval = f["uimm5"] if m.endswith("i") else self.gpr[f["rs1"]]
            old = self._read_csr(csr_addr, word) if (m in ("csrrw", "csrrwi") and f["rd"] != 0) or (m not in ("csrrw", "csrrwi")) else 0
            if m in ("csrrw", "csrrwi"):
                self._write_csr(csr_addr, wval, word)
            elif m in ("csrrs", "csrrsi"):
                if f["rs1"] != 0:
                    self._write_csr(csr_addr, old | wval, word)
            elif m in ("csrrc", "csrrci"):
                if f["rs1"] != 0:
                    self._write_csr(csr_addr, old & ~wval, word)
            self._set_gpr(f["rd"], old)

        # ---- System & Privileged ----
        elif m == "syscall":
            raise TrapSignal(self.spec.exceptions_by_name["EXC_SYSCALL"], f["imm16"])
        elif m == "break":
            raise TrapSignal(self.spec.exceptions_by_name["EXC_BREAKPOINT"], f["imm16"])
        elif m == "eret":
            if self._priv() == 0:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], word)
            epsw = self.csrs[self.CSR_EPSW]
            cur_psw = self.csrs[self.CSR_PSW]
            if (epsw & self.PSW_PRIV) == 0 and (cur_psw & self.PSW_AUTO_SP):
                self.csrs[self.CSR_KSP] = self.gpr[2]
                self.gpr[2] = self.csrs[self.CSR_USP]
            self.csrs[self.CSR_PSW] = epsw
            next_pc = self.csrs[self.CSR_EPC]
        elif m == "wfi":
            if self._priv() == 0:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], word)
            # Fast-forward deterministic timer if armed so idle loops simulate instantly
            pending = self._highest_pending_irq()
            if pending is None:
                tcmp = self._get_timecmp64()
                if (self.csrs[self.CSR_IRQ_EN] & 1) and tcmp > self.time and tcmp < 0xFFFFFFFFFFFFFFFF:
                    delta = tcmp - self.time
                    self.time = tcmp
                    self.cycles += delta
                    self._update_timer_irq()
                else:
                    self.halted = True
                    self.stop_reason = "wfi_idle_no_irq"
        elif m in ("fence", "fence.i"):
            pass
        elif m == "mpu.inv":
            if self._priv() == 0:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], word)
        elif m == "halt":
            if self._priv() == 0:
                raise TrapSignal(self.spec.exceptions_by_name["EXC_PRIV_VIOLATION"], word)
            self.halted = True
            self.exit_code = self.gpr[10]  # a0
            self.stop_reason = "halt_instr"

        # ---- Optional F Extension ----
        elif m == "flw":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self.fpr[f["rd"]] = self._mem_read(addr, 4)
        elif m == "fsw":
            addr = u32(self.gpr[f["rs1"]] + f["simm16"])
            self._mem_write(addr, 4, self.fpr[f["rs2"]])
        elif m in ("fadd.s", "fsub.s", "fmul.s", "fdiv.s", "fmin.s", "fmax.s"):
            a = _f32_to_float(self.fpr[f["rs1"]])
            b = _f32_to_float(self.fpr[f["rs2"]])
            if m == "fadd.s":
                res_f = a + b
                if math.isnan(res_f) and not math.isnan(a) and not math.isnan(b):
                    self.csrs[self.CSR_FCSR] |= self.FCSR_NV
            elif m == "fsub.s":
                res_f = a - b
                if math.isnan(res_f) and not math.isnan(a) and not math.isnan(b):
                    self.csrs[self.CSR_FCSR] |= self.FCSR_NV
            elif m == "fmul.s":
                res_f = a * b
                if math.isnan(res_f) and not math.isnan(a) and not math.isnan(b):
                    self.csrs[self.CSR_FCSR] |= self.FCSR_NV
            elif m == "fdiv.s":
                if b == 0.0:
                    if a == 0.0 or math.isnan(a):
                        if a == 0.0:
                            self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                        res_f = float("nan")
                    else:
                        self.csrs[self.CSR_FCSR] |= self.FCSR_DZ
                        sign = math.copysign(1.0, a) * math.copysign(1.0, b)
                        res_f = math.copysign(float("inf"), sign)
                else:
                    res_f = a / b
            elif m == "fmin.s":
                res_f = b if math.isnan(a) else (a if math.isnan(b) else min(a, b))
            else:
                res_f = b if math.isnan(a) else (a if math.isnan(b) else max(a, b))
            bits_out = _float_to_f32(res_f)
            if math.isfinite(res_f) and (bits_out & 0x7F800000) == 0x7F800000:
                self.csrs[self.CSR_FCSR] |= self.FCSR_OF | self.FCSR_NX
            self.fpr[f["rd"]] = bits_out
        elif m == "fsqrt.s":
            a = _f32_to_float(self.fpr[f["rs1"]])
            if a < 0:
                self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                self.fpr[f["rd"]] = _float_to_f32(float("nan"))
            else:
                self.fpr[f["rd"]] = _float_to_f32(math.sqrt(a))
        elif m == "fsgnj.s":
            self.fpr[f["rd"]] = (self.fpr[f["rs1"]] & 0x7FFFFFFF) | (self.fpr[f["rs2"]] & 0x80000000)
        elif m == "fsgnjn.s":
            self.fpr[f["rd"]] = (self.fpr[f["rs1"]] & 0x7FFFFFFF) | ((~self.fpr[f["rs2"]]) & 0x80000000)
        elif m == "fsgnjx.s":
            self.fpr[f["rd"]] = self.fpr[f["rs1"]] ^ (self.fpr[f["rs2"]] & 0x80000000)
        elif m == "feq.s":
            a, b = _f32_to_float(self.fpr[f["rs1"]]), _f32_to_float(self.fpr[f["rs2"]])
            self._set_gpr(f["rd"], 1 if (not math.isnan(a) and not math.isnan(b) and a == b) else 0)
        elif m == "flt.s":
            a, b = _f32_to_float(self.fpr[f["rs1"]]), _f32_to_float(self.fpr[f["rs2"]])
            self._set_gpr(f["rd"], 1 if (not math.isnan(a) and not math.isnan(b) and a < b) else 0)
        elif m == "fle.s":
            a, b = _f32_to_float(self.fpr[f["rs1"]]), _f32_to_float(self.fpr[f["rs2"]])
            self._set_gpr(f["rd"], 1 if (not math.isnan(a) and not math.isnan(b) and a <= b) else 0)
        elif m == "fcvt.w.s":
            a = _f32_to_float(self.fpr[f["rs1"]])
            if math.isnan(a) or a >= 2147483647.0:
                self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                self._set_gpr(f["rd"], 0x7FFFFFFF)
            elif a <= -2147483648.0:
                self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                self._set_gpr(f["rd"], 0x80000000)
            else:
                iv = int(a)
                if float(iv) != a:
                    self.csrs[self.CSR_FCSR] |= self.FCSR_NX
                self._set_gpr(f["rd"], iv)
        elif m == "fcvt.wu.s":
            a = _f32_to_float(self.fpr[f["rs1"]])
            if math.isnan(a) or a >= 4294967295.0:
                self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                self._set_gpr(f["rd"], 0xFFFFFFFF)
            elif a < 0.0:
                self.csrs[self.CSR_FCSR] |= self.FCSR_NV
                self._set_gpr(f["rd"], 0)
            else:
                iv = int(a)
                if float(iv) != a:
                    self.csrs[self.CSR_FCSR] |= self.FCSR_NX
                self._set_gpr(f["rd"], iv)
        elif m == "fcvt.s.w":
            self.fpr[f["rd"]] = _float_to_f32(float(s32(self.gpr[f["rs1"]])))
        elif m == "fcvt.s.wu":
            self.fpr[f["rd"]] = _float_to_f32(float(self.gpr[f["rs1"]]))
        elif m == "fmv.x.w":
            self._set_gpr(f["rd"], self.fpr[f["rs1"]])
        elif m == "fmv.w.x":
            self.fpr[f["rd"]] = self.gpr[f["rs1"]]
        elif m == "fclass.s":
            bits = self.fpr[f["rs1"]]
            sign = (bits >> 31) & 1
            exp = (bits >> 23) & 0xFF
            frac = bits & 0x7FFFFF
            if exp == 0xFF:
                if frac == 0:
                    cls = (1 << 0) if sign else (1 << 7)
                else:
                    cls = (1 << 9) if (frac & (1 << 22)) else (1 << 8)
            elif exp == 0:
                if frac == 0:
                    cls = (1 << 3) if sign else (1 << 4)
                else:
                    cls = (1 << 2) if sign else (1 << 5)
            else:
                cls = (1 << 1) if sign else (1 << 6)
            self._set_gpr(f["rd"], cls)
        else:
            raise TrapSignal(self.spec.exceptions_by_name["EXC_ILLEGAL_INSTR"], word)

        if self.trace_fn is not None:
            self.trace_fn(f"0x{cur_pc:08X}: {word:08X}  {m}  -> next=0x{u32(next_pc):08X}")
        return next_pc

    def run(self, max_steps: int = 100_000) -> SimResult:
        """Run until HALT / MMIO SIM_EXIT / debug_paused / max_steps."""
        steps = 0
        self.debug_paused = False
        while not self.halted and not self.debug_paused and steps < max_steps:
            self.step()
            steps += 1
        reason = self.stop_reason if (self.halted or self.debug_paused) else "max_steps"
        return SimResult(
            halted=self.halted,
            exit_code=self.exit_code,
            steps=steps,
            cycles=self.cycles,
            traps=self.traps,
            uart_output=self.uart_tx.decode("latin-1", errors="replace"),
            stop_reason=reason,
            pc=self.pc,
        )
