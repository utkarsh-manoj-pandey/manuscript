"""Standard ELF32 executable emitter/loader and Gowin FPGA .mi generator for Manuscript-32."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from manuscript.isa import u32


ELF_MAGIC = b"\x7fELF"
ELFCLASS32 = 1
ELFDATA2LSB = 1
EV_CURRENT = 1
ET_EXEC = 2
EM_MANUSCRIPT = 0x4D53  # 'MS' custom machine identifier

PT_LOAD = 1
PF_X = 0x1
PF_W = 0x2
PF_R = 0x4

SHT_NULL = 0
SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3

SHF_WRITE = 0x1
SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4

STB_GLOBAL = 1
STT_NOTYPE = 0


@dataclass
class ELFImage:
    entry_addr: int
    segments: list[tuple[int, int, bytes]]  # (paddr/vaddr, flags, payload)
    symbols: dict[str, int]


def build_elf32(
    entry_addr: int,
    segments: dict[int, bytearray],
    symbols: dict[str, int],
) -> bytes:
    """Serialize assembled segments and symbol table into a valid 32-bit Little-Endian ELF."""
    sorted_segs = sorted((addr, bytes(buf)) for addr, buf in segments.items() if len(buf) > 0)
    if not sorted_segs:
        sorted_segs = [(entry_addr, b"")]

    ehdr_size = 52
    phdr_size = 32
    shdr_size = 40

    phnum = len(sorted_segs)
    phoff = ehdr_size
    payload_offset = phoff + phnum * phdr_size

    # Pack segment payloads sequentially with 4-byte alignment in file
    phdrs = bytearray()
    payload_blob = bytearray()
    seg_file_offsets: list[tuple[int, int, int]] = []  # (vaddr, foff, size)

    for vaddr, data in sorted_segs:
        pad = (-len(payload_blob)) % 4
        payload_blob.extend(b"\x00" * pad)
        foff = payload_offset + len(payload_blob)
        payload_blob.extend(data)
        seg_file_offsets.append((u32(vaddr), foff, len(data)))
        flags = PF_R | PF_W | PF_X
        phdrs.extend(
            struct.pack(
                "<IIIIIIII",
                PT_LOAD,
                foff,
                u32(vaddr),
                u32(vaddr),
                len(data),
                len(data),
                flags,
                4,
            )
        )

    # Build .strtab and .symtab
    strtab = bytearray(b"\x00")
    symtab = bytearray(struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0))  # STN_UNDEF
    for name, val in sorted(symbols.items()):
        st_name = len(strtab)
        strtab.extend(name.encode("utf-8") + b"\x00")
        st_info = (STB_GLOBAL << 4) | STT_NOTYPE
        symtab.extend(struct.pack("<IIIBBH", st_name, u32(val), 0, st_info, 0, 1))

    # Build .shstrtab
    shstrtab = bytearray(b"\x00")

    def _add_shname(s: str) -> int:
        idx = len(shstrtab)
        shstrtab.extend(s.encode("ascii") + b"\x00")
        return idx

    sh_text_name = _add_shname(".text")
    sh_symtab_name = _add_shname(".symtab")
    sh_strtab_name = _add_shname(".strtab")
    sh_shstrtab_name = _add_shname(".shstrtab")

    # Align metadata blobs to 4 bytes
    def _append_blob(blob: bytes) -> tuple[int, int]:
        pad = (-len(payload_blob)) % 4
        payload_blob.extend(b"\x00" * pad)
        off = payload_offset + len(payload_blob)
        payload_blob.extend(blob)
        return off, len(blob)

    symtab_off, symtab_len = _append_blob(bytes(symtab))
    strtab_off, strtab_len = _append_blob(bytes(strtab))
    shstrtab_off, shstrtab_len = _append_blob(bytes(shstrtab))

    pad_sh = (-len(payload_blob)) % 4
    payload_blob.extend(b"\x00" * pad_sh)
    shoff = payload_offset + len(payload_blob)

    first_vaddr, first_foff, first_size = seg_file_offsets[0]
    shdrs = bytearray()
    # 0: SHT_NULL
    shdrs.extend(struct.pack("<IIIIIIIIII", 0, SHT_NULL, 0, 0, 0, 0, 0, 0, 0, 0))
    # 1: .text (primary executable segment)
    shdrs.extend(
        struct.pack(
            "<IIIIIIIIII",
            sh_text_name,
            SHT_PROGBITS,
            SHF_ALLOC | SHF_EXECINSTR | SHF_WRITE,
            first_vaddr,
            first_foff,
            first_size,
            0,
            0,
            4,
            0,
        )
    )
    # 2: .symtab (link=3 -> .strtab, info=1 -> first global symbol)
    shdrs.extend(
        struct.pack(
            "<IIIIIIIIII",
            sh_symtab_name,
            SHT_SYMTAB,
            0,
            0,
            symtab_off,
            symtab_len,
            3,
            1,
            4,
            16,
        )
    )
    # 3: .strtab
    shdrs.extend(
        struct.pack(
            "<IIIIIIIIII",
            sh_strtab_name,
            SHT_STRTAB,
            0,
            0,
            strtab_off,
            strtab_len,
            0,
            0,
            1,
            0,
        )
    )
    # 4: .shstrtab
    shdrs.extend(
        struct.pack(
            "<IIIIIIIIII",
            sh_shstrtab_name,
            SHT_STRTAB,
            0,
            0,
            shstrtab_off,
            shstrtab_len,
            0,
            0,
            1,
            0,
        )
    )

    shnum = 5
    shstrndx = 4

    e_ident = struct.pack(
        "<4sBBBBB7x",
        ELF_MAGIC,
        ELFCLASS32,
        ELFDATA2LSB,
        EV_CURRENT,
        0,
        0,
    )
    ehdr = struct.pack(
        "<16sHHIIIIIHHHHHH",
        e_ident,
        ET_EXEC,
        EM_MANUSCRIPT,
        EV_CURRENT,
        u32(entry_addr),
        phoff,
        shoff,
        0,
        ehdr_size,
        phdr_size,
        phnum,
        shdr_size,
        shnum,
        shstrndx,
    )
    return bytes(ehdr + phdrs + payload_blob + shdrs)


def parse_elf32(raw: bytes) -> ELFImage:
    """Parse an ELF32 Manuscript-32 executable back into segments and symbols."""
    if len(raw) < 52 or raw[:4] != ELF_MAGIC:
        raise ValueError("Not a valid ELF binary (bad magic)")
    ei_class, ei_data = raw[4], raw[5]
    if ei_class != ELFCLASS32 or ei_data != ELFDATA2LSB:
        raise ValueError("Expected 32-bit little-endian ELF")

    (
        _ident,
        e_type,
        e_machine,
        _e_version,
        e_entry,
        e_phoff,
        e_shoff,
        _e_flags,
        _e_ehsize,
        e_phentsize,
        e_phnum,
        e_shentsize,
        e_shnum,
        _e_shstrndx,
    ) = struct.unpack_from("<16sHHIIIIIHHHHHH", raw, 0)

    if e_type != ET_EXEC or e_machine != EM_MANUSCRIPT:
        raise ValueError(
            f"Unsupported ELF type/machine: type={e_type}, machine=0x{e_machine:04X}"
        )

    segments: list[tuple[int, int, bytes]] = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, _p_paddr, p_filesz, p_memsz, p_flags, _p_align = (
            struct.unpack_from("<IIIIIIII", raw, off)
        )
        if p_type != PT_LOAD:
            continue
        data = raw[p_offset : p_offset + p_filesz]
        if p_memsz > p_filesz:
            data += b"\x00" * (p_memsz - p_filesz)
        segments.append((p_vaddr, p_flags, data))

    symbols: dict[str, int] = {}
    if e_shoff and e_shnum:
        shdrs = [
            struct.unpack_from("<IIIIIIIIII", raw, e_shoff + i * e_shentsize)
            for i in range(e_shnum)
        ]
        for sh in shdrs:
            if sh[1] == SHT_SYMTAB:
                sym_off, sym_size, link_idx = sh[4], sh[5], sh[6]
                str_sh = shdrs[link_idx]
                str_blob = raw[str_sh[4] : str_sh[4] + str_sh[5]]
                for pos in range(0, sym_size, 16):
                    st_name, st_value, _st_size, _st_info, _st_other, _st_shndx = (
                        struct.unpack_from("<IIIBBH", raw, sym_off + pos)
                    )
                    if st_name == 0:
                        continue
                    end = str_blob.find(b"\x00", st_name)
                    sym_name = str_blob[st_name : end if end != -1 else None].decode("utf-8")
                    symbols[sym_name] = st_value

    return ELFImage(entry_addr=e_entry, segments=segments, symbols=symbols)


def to_gowin_mi(data: bytes, depth: int | None = None) -> str:
    """Format 32-bit little-endian words as Gowin EDA B-SRAM .mi initialization file."""
    pad = (-len(data)) % 4
    padded = data + (b"\x00" * pad)
    words = [struct.unpack_from("<I", padded, i)[0] for i in range(0, len(padded), 4)]
    actual_depth = max(len(words), depth or 0)
    if depth is not None and depth > len(words):
        words.extend([0] * (depth - len(words)))
    lines = [
        "#File_format=Hex",
        f"#Address_depth={actual_depth}",
        "#Data_width=32",
    ]
    lines.extend(f"{w:08X}" for w in words)
    return "\n".join(lines) + "\n"
