"""Multi-module relocatable linker (ms32-ld) for Manuscript-32 (MS32)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript.assembler import AssembledImage, Assembler, AssemblyError
from manuscript.isa import ISASpec, load_isa_spec, u32


class LinkError(Exception):
    """Raised on duplicate exports, unresolved globals, or memory layout overflow."""


@dataclass
class LinkerConfig:
    base_addr: int = 0x00000000
    ram_base: int | None = None
    stack_top: int = 0x10018000
    entry_symbol: str = "_start"


@dataclass
class LinkResult:
    image: AssembledImage
    linker_map: str
    section_sizes: dict[str, int]
    bsram_18k_blocks: int


class Linker:
    """Multi-unit Manuscript-32 linker with per-module local scope and GW5A B-SRAM reporting."""

    def __init__(self, spec: ISASpec | None = None) -> None:
        self.spec = spec or load_isa_spec()

    def link_sources(
        self,
        units: list[tuple[str, str]],
        config: LinkerConfig | None = None,
    ) -> LinkResult:
        """Compile and link multiple named assembly modules into one executable image."""
        cfg = config or LinkerConfig()
        asm = Assembler(spec=self.spec, base_addr=cfg.base_addr)

        parsed_units: list[tuple[str, dict[str, Any]]] = []
        global_exports: dict[str, tuple[str, str, int]] = {}  # name -> (unit, sec, rel_off)

        for unit_name, src in units:
            ir = asm._parse_pass1(src)
            parsed_units.append((unit_name, ir))
            for gname in ir["global_exports"]:
                if gname in ir["symbols"]:
                    sec = ir["symbol_sec"][gname]
                    if gname in global_exports:
                        prev_u = global_exports[gname][0]
                        raise LinkError(
                            f"Multiple definition of global symbol '{gname}' in '{prev_u}' and '{unit_name}'"
                        )
                    global_exports[gname] = (unit_name, sec, ir["symbols"][gname])

        # Layout sections across all units sequentially (4-byte aligned per unit section)
        rom_sections = (".vectors", ".text", ".rodata")
        ram_sections = (".data", ".bss")

        sec_totals: dict[str, int] = {s: 0 for s in (*rom_sections, *ram_sections)}
        unit_sec_bases: dict[str, dict[str, int]] = {name: {".abs": 0, ".org": 0} for name, _ in parsed_units}

        cursor_rom = u32(cfg.base_addr)
        linker_syms: dict[str, int] = {}

        for sec_name in rom_sections:
            sec_start = (cursor_rom + 3) & ~3
            linker_syms[f"__{sec_name.lstrip('.')}_start"] = sec_start
            cur = sec_start
            for unit_name, ir in parsed_units:
                if sec_name in ir["sec_used"]:
                    cur = (cur + 3) & ~3
                    unit_sec_bases[unit_name][sec_name] = cur
                    cur += ir["sec_offsets"][sec_name]
                else:
                    unit_sec_bases[unit_name][sec_name] = cur
            sec_end = (cur + 3) & ~3
            linker_syms[f"__{sec_name.lstrip('.')}_end"] = sec_end
            sec_totals[sec_name] = sec_end - sec_start
            cursor_rom = sec_end

        cursor_ram = u32(cfg.ram_base) if cfg.ram_base is not None else cursor_rom
        for sec_name in ram_sections:
            sec_start = (cursor_ram + 3) & ~3
            linker_syms[f"__{sec_name.lstrip('.')}_start"] = sec_start
            cur = sec_start
            for unit_name, ir in parsed_units:
                if sec_name in ir["sec_used"]:
                    cur = (cur + 3) & ~3
                    unit_sec_bases[unit_name][sec_name] = cur
                    cur += ir["sec_offsets"][sec_name]
                else:
                    unit_sec_bases[unit_name][sec_name] = cur
            sec_end = (cur + 3) & ~3
            linker_syms[f"__{sec_name.lstrip('.')}_end"] = sec_end
            sec_totals[sec_name] = sec_end - sec_start
            cursor_ram = sec_end

        linker_syms["__global_pointer$"] = linker_syms["__data_start"] + 0x800
        linker_syms["__kernel_stack_top"] = u32(cfg.stack_top)

        # Build global symbol dictionary: linker_syms + .global symbols + unique fallback labels
        global_syms: dict[str, int] = dict(linker_syms)
        for gname, (u_name, s_name, rel) in global_exports.items():
            base = 0 if s_name == ".abs" else unit_sec_bases[u_name][s_name]
            global_syms[gname] = u32(base + rel)

        # Also check entry symbol resolution
        if cfg.entry_symbol not in global_syms:
            for unit_name, ir in parsed_units:
                if cfg.entry_symbol in ir["symbols"]:
                    s_name = ir["symbol_sec"][cfg.entry_symbol]
                    base = 0 if s_name == ".abs" else unit_sec_bases[unit_name][s_name]
                    global_syms[cfg.entry_symbol] = u32(base + ir["symbols"][cfg.entry_symbol])
                    break

        segments: dict[int, bytearray] = {}
        listing: list[str] = []
        source_map: dict[int, tuple[int, str]] = {}
        unit_sym_dump: list[tuple[str, str, int]] = []

        # Emit Pass 2 per translation unit with isolated local symbols + shared global symbols
        for unit_name, ir in parsed_units:
            sec_base = unit_sec_bases[unit_name]
            local_syms: dict[str, int] = dict(global_syms)
            for lbl, rel in ir["symbols"].items():
                s_name = ir["symbol_sec"][lbl]
                resolved = u32(rel) if s_name == ".abs" else u32(sec_base[s_name] + rel)
                local_syms[lbl] = resolved
                if lbl in ir["global_exports"] or s_name != ".abs":
                    scope = "GLOBAL" if lbl in ir["global_exports"] else "LOCAL "
                    unit_sym_dump.append((unit_name, f"{scope} {lbl}", resolved))

            local_labels: dict[int, list[int]] = {}
            for num, entries in ir["local_labels_rel"].items():
                local_labels[num] = sorted(u32(sec_base[s_name] + rel) for s_name, rel in entries)

            listing.append(f"; ==== MODULE: {unit_name} ====")
            try:
                asm._emit_pass2(
                    ir["parsed_stmts"],
                    sec_base,
                    local_syms,
                    local_labels,
                    ir["li_two_word_lines"],
                    segments,
                    listing,
                    source_map,
                )
            except AssemblyError as exc:
                raise LinkError(f"[{unit_name}] {exc}") from exc

        entry_addr = global_syms.get(cfg.entry_symbol, min(segments) if segments else u32(cfg.base_addr))
        image = AssembledImage(
            base_addr=u32(cfg.base_addr),
            entry_addr=entry_addr,
            segments=segments,
            symbols=global_syms,
            listing=listing,
            source_map=source_map,
        )

        total_flash_ram_bytes = sum(sec_totals[s] for s in (".vectors", ".text", ".rodata", ".data", ".bss"))
        # Each Gowin GW5A-LV25 B-SRAM block is 18 Kbits = 2048 useful 32-bit-accessible bytes (512 x 32b)
        bsram_blocks = math.ceil(max(1, total_flash_ram_bytes) / 2048)

        map_lines = [
            "==========================================================================",
            f"Manuscript-32 (MS32) Linker Memory Map (Entry: 0x{entry_addr:08X})",
            "==========================================================================",
            f"  Modules Linked    : {', '.join(name for name, _ in parsed_units)}",
            f"  Total Footprint   : {total_flash_ram_bytes} bytes ({bsram_blocks}/56 GW5A 18Kb B-SRAM blocks)",
            "",
            "Section Summary:",
        ]
        for s_name, sz in sec_totals.items():
            key = f"__{s_name.lstrip('.')}_start"
            map_lines.append(f"  {s_name:<10s}  origin=0x{linker_syms[key]:08X}  size={sz:6d} bytes")

        map_lines.extend(["", "Global & Linker Symbols:"])
        for s_name, addr in sorted(global_syms.items(), key=lambda kv: (kv[1], kv[0])):
            map_lines.append(f"  0x{addr:08X}  GLOBAL  {s_name}")

        map_lines.extend(["", "Per-Module Symbols:"])
        for u_name, label_desc, addr in unit_sym_dump:
            map_lines.append(f"  0x{addr:08X}  [{u_name}]  {label_desc}")

        return LinkResult(
            image=image,
            linker_map="\n".join(map_lines) + "\n",
            section_sizes=sec_totals,
            bsram_18k_blocks=bsram_blocks,
        )

    def link_files(self, paths: list[Path | str], config: LinkerConfig | None = None) -> LinkResult:
        units = [(Path(p).name, Path(p).read_text(encoding="utf-8")) for p in paths]
        return self.link_sources(units, config=config)
