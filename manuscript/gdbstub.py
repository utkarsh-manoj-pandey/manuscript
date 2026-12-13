"""GDB Remote Serial Protocol (RSP) Server & Interactive Debug Controller for MS32."""

from __future__ import annotations

import socket
import struct
from typing import Callable

from manuscript.isa import u32
from manuscript.simulator import ManuscriptSimulator


def rsp_checksum(payload: str) -> str:
    return f"{sum(payload.encode('ascii')) & 0xFF:02x}"


def encode_rsp_packet(payload: str) -> bytes:
    return f"${payload}#{rsp_checksum(payload)}".encode("ascii")


def _swap_u32_hex(val: int) -> str:
    return struct.pack("<I", u32(val)).hex()


def _unswap_u32_hex(hex8: str) -> int:
    return struct.unpack("<I", bytes.fromhex(hex8))[0]


class GDBSession:
    """Protocol state machine translating GDB RSP packets into ManuscriptSimulator debug ops."""

    def __init__(self, sim: ManuscriptSimulator) -> None:
        self.sim = sim
        self.alive = True

    def handle_packet(self, payload: str) -> str:
        if not payload:
            return ""
        cmd = payload[0]

        if payload.startswith("qSupported"):
            return "PacketSize=1024;swbreak+;hwbreak+"
        if payload == "qAttached":
            return "1"
        if payload.startswith("qC"):
            return "QC1"
        if cmd == "?":
            return "S05"  # SIGTRAP
        if payload.startswith("Hg") or payload.startswith("Hc"):
            return "OK"
        if payload == "qfThreadInfo":
            return "m1"
        if payload == "qsThreadInfo":
            return "l"

        # Read all registers: 32 GPRs + PC (33 x 32-bit LE hex)
        if cmd == "g":
            chunks = [_swap_u32_hex(self.sim.gpr[i]) for i in range(32)]
            chunks.append(_swap_u32_hex(self.sim.pc))
            return "".join(chunks)

        # Write all registers
        if cmd == "G":
            hex_data = payload[1:]
            for i in range(min(32, len(hex_data) // 8)):
                val = _unswap_u32_hex(hex_data[i * 8 : i * 8 + 8])
                if i != 0:
                    self.sim.gpr[i] = val
            if len(hex_data) >= 33 * 8:
                self.sim.pc = _unswap_u32_hex(hex_data[32 * 8 : 33 * 8])
            return "OK"

        # Read single register
        if cmd == "p":
            reg_id = int(payload[1:], 16)
            if 0 <= reg_id < 32:
                return _swap_u32_hex(self.sim.gpr[reg_id])
            if reg_id == 32:
                return _swap_u32_hex(self.sim.pc)
            return "E01"

        # Write single register
        if cmd == "P":
            reg_s, val_s = payload[1:].split("=", 1)
            reg_id = int(reg_s, 16)
            val = _unswap_u32_hex(val_s)
            if 1 <= reg_id < 32:
                self.sim.gpr[reg_id] = val
                return "OK"
            if reg_id == 32:
                self.sim.pc = val
                return "OK"
            if reg_id == 0:
                return "OK"
            return "E01"

        # Read memory mADDR,LEN
        if cmd == "m":
            addr_s, len_s = payload[1:].split(",", 1)
            addr = int(addr_s, 16)
            length = int(len_s, 16)
            data = bytes(self.sim.memory.read_u8(u32(addr + i)) for i in range(length))
            return data.hex()

        # Write memory MADDR,LEN:HEX
        if cmd == "M":
            hdr, hex_bytes = payload[1:].split(":", 1)
            addr_s, len_s = hdr.split(",", 1)
            addr = int(addr_s, 16)
            length = int(len_s, 16)
            raw = bytes.fromhex(hex_bytes)[:length]
            self.sim.memory.write_bytes(addr, raw)
            return "OK"

        # Single step
        if cmd == "s":
            if len(payload) > 1:
                self.sim.pc = int(payload[1:], 16)
            self.sim.debug_paused = False
            prev_step = self.sim.csrs[self.sim.CSR_DCSR]
            self.sim.csrs[self.sim.CSR_DCSR] = prev_step | (1 << 2)
            self.sim.step()
            self.sim.csrs[self.sim.CSR_DCSR] = prev_step
            self.sim.debug_paused = False
            return "W00" if self.sim.halted else "S05"

        # Continue
        if cmd == "c":
            if len(payload) > 1:
                self.sim.pc = int(payload[1:], 16)
            res = self.sim.run(max_steps=500_000)
            if res.halted:
                return f"W{res.exit_code & 0xFF:02x}"
            return "S05"

        # Breakpoints / Watchpoints: Ztype,addr,kind / ztype,addr,kind
        if cmd in ("Z", "z"):
            parts = payload[1:].split(",")
            ztype = int(parts[0])
            addr = int(parts[1], 16)
            enable = cmd == "Z"
            if ztype == 0:  # Software breakpoint
                if enable:
                    self.sim.sw_breakpoints.add(u32(addr))
                else:
                    self.sim.sw_breakpoints.discard(u32(addr))
                return "OK"
            if ztype in (1, 2, 3, 4):  # Hardware trigger (1=exec, 2=write, 3=read, 4=access)
                bit_map = {1: 1 << 2, 2: 1 << 1, 3: 1 << 0, 4: (1 << 0) | (1 << 1)}
                if enable:
                    for trig in self.sim.triggers:
                        if trig[0] == 0:
                            trig[0] = (2 << 28) | (1 << 12) | bit_map[ztype]
                            trig[1] = u32(addr)
                            return "OK"
                    return "E02"
                for trig in self.sim.triggers:
                    if trig[1] == u32(addr):
                        trig[0] = 0
                        trig[1] = 0
                return "OK"
            return ""

        if cmd == "k":
            self.alive = False
            return "OK"

        return ""


def serve_gdb(
    sim: ManuscriptSimulator,
    host: str = "127.0.0.1",
    port: int = 3333,
    on_ready: Callable[[int], None] | None = None,
) -> None:
    """Serve a single GDB client over TCP using RSP framing."""
    session = GDBSession(sim)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(1)
        bound_port = srv.getsockname()[1]
        if on_ready is not None:
            on_ready(bound_port)
        conn, _ = srv.accept()
        with conn:
            buf = b""
            while session.alive:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"$" in buf and b"#" in buf:
                    start = buf.index(b"$")
                    end = buf.index(b"#", start)
                    if len(buf) < end + 3:
                        break
                    payload = buf[start + 1 : end].decode("ascii", errors="replace")
                    buf = buf[end + 3 :]
                    conn.sendall(b"+")
                    reply = session.handle_packet(payload)
                    conn.sendall(encode_rsp_packet(reply))
