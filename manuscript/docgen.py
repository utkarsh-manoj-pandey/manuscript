"""Exhaustive Architecture Reference Manual generator synchronized 1:1 with spec/ms32_isa.json."""

from __future__ import annotations

from manuscript.isa import ISASpec, load_isa_spec


def generate_reference_manual(spec: ISASpec | None = None) -> str:
    """Render the complete Manuscript-32 (MS32) Architecture Reference Manual Markdown."""
    spec = spec or load_isa_spec()
    lines: list[str] = [
        f"# {spec.isa_name} (`{spec.isa_short}`) Architecture Reference Manual — v{spec.version}",
        "",
        f"**Architecture ID (`ISA_ID`):** `0x{spec.isa_id_value:08X}` (`'M' 'S' 01.00`)  ",
        f"**Word Width (`XLEN`):** {spec.word_width}-bit  ",
        f"**Byte Order:** {spec.endianness.title()}-Endian  ",
        f"**Instruction Alignment:** {spec.instruction_alignment}-byte fixed width (`32`-bit)  ",
        f"**ABI Stack Alignment:** {spec.abi_stack_alignment}-byte  ",
        f"**Mandatory Baseline Profile:** `MS32IMAB_Zfx` + `SYS` (`EXT_MASK = 0x{spec.ext_mask_value():08X}`)  ",
        "**Optional Extended Profile:** `MS32IMABF_Zfx` (`EXT_MASK = 0x0000007F`)  ",
        "",
        "---",
        "",
        "## 1. Architectural Overview & Compliance Profiles",
        "",
        "Manuscript-32 (`MS32`) is a clean-slate, industrial 32-bit Load/Store RISC + Fixed-Point DSP + Real-Time ISA co-designed for deterministic embedded real-time operating systems (**Plasma RTOS**) and high-`Fmax` 4-input LUT FPGA pipelines (**Nucleus 32-bit CPU SoC** on Sipeed Tang Primer 25K and generic FPGAs).",
        "",
        "| Compliance Profile | Required Extensions | `EXT_MASK` | Target Use Case |",
        "| :--- | :--- | :---: | :--- |",
        "| `MS32I_MIN` | `I`, `SYS` | `0x00000021` | Ultra-tiny area-constrained soft-core controllers |",
        "| `MS32IMAB_Zfx` (Default Baseline) | `I`, `M`, `A`, `B`, `Zfx`, `SYS` | `0x0000003F` | Standard **Nucleus SoC** + **Plasma RTOS** baseline on Tang Primer 25K |",
        "| `MS32IMABF_Zfx` (Full Profile) | `I`, `M`, `A`, `B`, `Zfx`, `SYS`, `F` | `0x0000007F` | Control/DSP/Sensor-fusion workloads requiring hardware IEEE-754 FPU |",
        "",
        "### Key Architectural Invariants",
        "1. **Fixed 32-bit Orthogonal Encoding:** Eliminates unaligned cross-word fetch splits, fetch-aligner pipelines, and variable branch penalties, providing strictly deterministic Worst-Case Execution Time (WCET).",
        "2. **Zero-Mux Invariant Register Bit-Slices:** Across every format, `opcode = [31:26]`, `rd = [25:21]`, `rs1 = [20:16]`, and `rs2 = [15:11]` never move.",
        "3. **Strict `2R1W` GPR Writeback:** Every canonical instruction reads at most two GPRs and writes at most one GPR, mapping directly onto compact FPGA Distributed S-SRAM.",
        "4. **Fail-Safe Illegal Instruction Sentinels:** `0x00000000` (zeroed RAM) and `0xFFFFFFFF` (erased SPI NOR Flash) decode unconditionally as `EXC_ILLEGAL_INSTR` (`code = 2`).",
        "5. **Hardware Stack Banking (`AUTO_SP_SWAP`):** Traps crossing `User -> Kernel` atomically bank `r2/sp` into `USP` and load `KSP` in hardware, insulating kernel handlers against corrupted user stack pointers.",
        "6. **Base+Limit `256 B` Hardware MPU:** 8 arbitrary-sized protection regions with lowest-index priority override and irreversible `LOCK` bits.",
        "",
        "---",
        "",
        "## 2. Programmer's State & Register Model",
        "",
        "### 2.1 General-Purpose Registers (`r0`–`r31`)",
        "",
        "| Index | Hardware | ABI Name(s) | Saver | Architectural & `MS32-EABI` Role |",
        "| :---: | :--- | :--- | :--- | :--- |",
    ]
    for reg in spec.raw["registers"]:
        aliases = [reg["abi"]] + reg.get("aliases", [])
        alias_str = ", ".join(f"`{a}`" for a in aliases)
        lines.append(
            f"| `{reg['index']}` | `{reg['name']}` | {alias_str} | {reg['saver'].title()} | {reg['role']} |"
        )

    lines.extend([
        "",
        "### 2.2 Optional Floating-Point Registers (`f0`–`f31`, `F` Extension)",
        "",
        "Active when `EXT_MASK[6] == 1` and `PSW.FPU_EN == 1`. Clearing `PSW.FPU_EN` causes `F` instructions to trap with `EXC_ILLEGAL_INSTR` (`code = 2`), enabling Plasma RTOS to perform **lazy FPU context switching**:",
        "- `f0`–`f7` (`ft0`–`ft7`): Caller-saved FP temporaries",
        "- `f8`–`f9` (`fs0`–`fs1`), `f16`–`f25` (`fs2`–`fs11`): Callee-saved FP registers",
        "- `f10`–`f15` (`fa0`–`fa5`): FP function arguments / return values (`fa0`–`fa1`)",
        "- `f26`–`f31` (`ft8`–`ft13`): Caller-saved FP temporaries",
        "",
        "### 2.3 Dedicated DSP 64-Bit Accumulator (`ACC_HI:ACC_LO`)",
        "",
        "Accessed via `macc`, `msub`, `maccu`, `msubu`, `clracc`, `mfacclo`, `mfacchi`, `mtacclo`, `mtacchi` and CSRs `0x0A0` (`acc_lo`) / `0x0A1` (`acc_hi`). Preserved across Plasma RTOS task preemptions inside the 144-byte task context frame.",
        "",
        "---",
        "",
        "## 3. Instruction Formats & Hardware Decode Equations",
        "",
        "```text",
        " 31    26 25    21 20    16 15    11 10   6 5          0",
        "┌────────┬────────┬────────┬────────┬────────────────────┐",
        "│ opcode │   rd   │  rs1   │  rs2   │      funct11       │  Format R    (ALU, MulDiv, Bit, DSP, AMO, FP)",
        "├────────┼────────┼────────┼────────┼──────┬─────────────┤",
        "│ opcode │   rd   │  rs1   │ imm5a  │imm5b │   funct6    │  Format SH   (Shifts, Bit-Imm, BFEXTU/S)",
        "├────────┼────────┼────────┼────────┴──────┴─────────────┤",
        "│ opcode │   rd   │  rs1   │           imm16             │  Format I    (ALU Imm, Loads, JALR, MOVHI)",
        "├────────┼────────┼────────┼────────┬────────────────────┤",
        "│ opcode │imm[15:11]│ rs1  │  rs2   │    imm[10:0]       │  Format S/B  (Stores & PC-Rel Branches)",
        "├────────┼────────┼────────┴────────┴────────────────────┤",
        "│ opcode │   rd   │0│              imm20                 │  Format U    (LUI, AUIPC: bit[20]==0)",
        "├────────┼────────┼─┴────────────────────────────────────┤",
        "│ opcode │   rd   │               imm21                  │  Format J    (JAL: PC += sext(imm21) << 2)",
        "├────────┼────────┼────────┬──────┬──────────────────────┤",
        "│  0x2C  │   rd   │rs1/u5  │subop4│        csr12         │  Format CSR  (Atomic CSR RW/RS/RC)",
        "├────────┼────────┴────────┼──────┼──────────────────────┤",
        "│  0x2D  │    zero10 (0)   │subop4│        imm12         │  Format SYS  (ERET, WFI, FENCE, MPU.INV, HALT)",
        "├────────┼─────────────────┼──────┴──────────────────────┤",
        "│ 2E/2F  │    zero10 (0)   │           uimm16            │  Format SYSI (SYSCALL, BREAK)",
        "└────────┴─────────────────┴─────────────────────────────┘",
        "```",
        "",
        "### Combinational Bit-Slice Equations",
        "```systemverilog",
        "opcode   = instr[31:26];",
        "rd       = instr[25:21];  // Formats R, SH, I, U, J, CSR",
        "rs1      = instr[20:16];  // Formats R, SH, I, S, B, CSR",
        "rs2      = instr[15:11];  // Formats R, S, B",
        "imm_i    = {{16{instr[15]}}, instr[15:0]};",
        "imm_u    = {instr[19:0], 12'b0};",
        "imm_mov  = {instr[15:0], 16'b0};",
        "imm_sb   = {{16{instr[25]}}, instr[25:21], instr[10:0]};",
        "imm_j    = {{9{instr[20]}}, instr[20:0], 2'b00};",
        "```",
        "",
        "---",
        "",
        "## 4. Complete Instruction Set Reference (All 146 Instructions)",
        "",
    ])

    for idx_e, (ext_code, ext_info) in enumerate(spec.extensions.items(), start=1):
        ext_insns = [i for i in spec.instructions if i.ext == ext_code]
        req = "Mandatory" if ext_info["mandatory"] else "Optional"
        lines.extend([
            f"### 4.{idx_e} Extension `{ext_code}` — {ext_info['name']} ({req}, {len(ext_insns)} Instructions)",
            "",
            f"{ext_info['description']}.",
            "",
            "| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        for inst in ext_insns:
            if inst.funct11 is not None:
                sub_s = f"`f11=0x{inst.funct11:03X}`"
            elif inst.funct6 is not None:
                sub_s = f"`f6=0x{inst.funct6:02X}`"
            elif inst.amo_op is not None:
                sub_s = f"`amo=0x{inst.amo_op:02X}`"
            elif inst.subop4 is not None:
                sub_s = f"`sub4=0x{inst.subop4:01X}`"
            else:
                sub_s = "—"
            lines.append(
                f"| `{inst.mnemonic}` | `{inst.format}` | `0x{inst.opcode:02X}` | {sub_s} | `{inst.exec_unit}` | `{inst.latency_cycles}c` | `{inst.syntax}` |"
            )

        lines.extend(["", f"#### Formal Semantics — Extension `{ext_code}`", ""])
        for inst in ext_insns:
            trap_str = ", ".join(f"`{t}`" for t in inst.traps) if inst.traps else "None"
            lines.extend([
                f"- **`{inst.mnemonic}`** (`{inst.syntax}`): {inst.summary}",
                f"  - **Semantics:** `{inst.pseudocode}`",
                f"  - **Pipeline / Traps / Example:** `{inst.exec_unit}` ({inst.latency_cycles} cycle) | Traps: {trap_str} | `{inst.example}`",
            ])
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 5. Memory Consistency Model (`MS32-WMO`) & Atomic Semantics",
        "",
        "1. **Normal Memory (`0x0000_0000`–`0x307F_FFFF`):** Weak Memory Ordering (`MS32-WMO`). Hardware/compilers use `fence pred, succ` and atomic `.aq`/`.rl` ordering bits (`funct11[1:0]`) to enforce cross-core and DMA visibility.",
        "2. **MMIO Space (`0xF000_0000`–`0xFFFF_FFFF`):** Strictly non-speculative, uncached, strong program order. Memory accesses never bypass unresolved branches.",
        "3. **`fence pred, succ`:** `[7:4] = pred`, `[3:0] = succ` encoding `{I=MMIO Read, O=MMIO Write, R=Mem Read, W=Mem Write}`. Bare `fence` defaults to `fence iorw, iorw` (`0x0FF`).",
        "4. **`fence.i`:** Drains store buffers and invalidates instruction fetch buffers / I-Cache so self-modifying code or Boot ROM -> ITCM copy executes newly written instructions cleanly.",
        "5. **`lr.w` / `sc.w` Forward-Progress Contract:** Reservations track 4-byte aligned word addresses. Any intervening store (`sw`/`sh`/`sb`), external bus write, or trap entry clears `reservation_valid`. Software spin loops should limit non-load/store instructions between `lr.w` and `sc.w` to avoid livelock.",
        "",
        "---",
        "",
        "## 6. Privileged Architecture, Trap State Machine & All 58 CSRs",
        "",
        "### 6.1 Privilege Levels & Transitions",
        "- **`PRIV = 1` (Kernel Mode):** Boot reset state. Full access to all 58 CSRs, `ERET`, `WFI`, `MPU.INV`, `HALT`, and physical RAM/MMIO.",
        "- **`PRIV = 0` (User Mode):** Unprivileged RTOS tasks. Accessing Kernel CSRs or executing `ERET`/`WFI`/`MPU.INV`/`HALT` raises `EXC_PRIV_VIOLATION` (`code = 9`).",
        "",
        "### 6.2 Trap Entry & Exit Hardware Sequence",
        "- **On Trap Entry:** `EPSW <- PSW`; `EPC <- faulting_pc` (sync exception) or `next_pc` (interrupt); `ECAUSE <- {is_irq, 15'b0, code}`; `ETVAL <- fault_info`; if `(EPSW.PRIV == 0 && PSW.AUTO_SP == 1)` then `USP <- r2; r2 <- KSP`; `PSW.PRIV <- 1; PSW.IE <- 0`; `PC <- VTBASE_target`.",
        "- **On `ERET`:** If `PSW.PRIV == 0` raise `EXC_PRIV_VIOLATION`; if `(EPSW.PRIV == 0 && PSW.AUTO_SP == 1)` then `KSP <- r2; r2 <- USP`; `PSW <- EPSW`; `PC <- EPC`.",
        "",
        "### 6.3 Synchronous Exception Priority Hierarchy (Highest to Lowest)",
        "1. `EXC_INSTR_MISALIGN` (`PC[1:0] != 0`)",
        "2. `EXC_MPU_FAULT` (Instruction fetch execute permission denied)",
        "3. `EXC_INSTR_FAULT` (Instruction fetch bus error)",
        "4. `EXC_ILLEGAL_INSTR` (`0x00000000`, `0xFFFFFFFF`, invalid opcode/CSR, RO CSR write, disabled FPU)",
        "5. `EXC_PRIV_VIOLATION` (Privileged instruction or Kernel CSR accessed in User mode)",
        "6. `EXC_BREAKPOINT` (`BREAK` or hardware debug trigger match)",
        "7. `EXC_SYSCALL` (`SYSCALL uimm16`)",
        "8. `EXC_LOAD_MISALIGN` / `EXC_STORE_MISALIGN`",
        "9. `EXC_MPU_FAULT` (Data Read/Write permission denied)",
        "10. `EXC_LOAD_FAULT` / `EXC_STORE_FAULT` / `EXC_BUS_TIMEOUT`",
        "",
        "### 6.4 Complete CSR Registry (58 CSRs)",
        "",
        "| Addr | Name | Access | Priv | Description |",
        "| :---: | :--- | :---: | :---: | :--- |",
    ])
    for csr in spec.csrs_by_addr.values():
        lines.append(
            f"| `0x{csr.addr:03X}` | `{csr.name}` | `{csr.access}` | `{csr.privilege}` | {csr.description} |"
        )

    lines.extend(["", "### 6.5 Detailed Bitfield Definitions", ""])
    for csr_name, fields in spec.csr_fields.items():
        lines.extend([
            f"#### `{csr_name.upper()}` Bitfields",
            "| Bits | Field | Reset | Access | Description |",
            "| :---: | :--- | :---: | :---: | :--- |",
        ])
        for f in fields:
            lines.append(f"| `[{f['bits']}]` | `{f['name']}` | `{f['reset']}` | `{f['rw']}` | {f['description']} |")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 7. Exceptions, CLIC Interrupts & 64-Bit Monotonic Timer",
        "",
        "### 7.1 Synchronous Exceptions (`ECAUSE[31] == 0`)",
        "",
        "| Code | Constant | `ETVAL` Captured Value | Description |",
        "| :---: | :--- | :--- | :--- |",
    ])
    tval_notes = {
        0: "Target misaligned PC",
        1: "Faulting fetch address",
        2: "Faulting 32-bit opcode word",
        3: "`BREAK uimm16` or trigger address",
        4: "Misaligned load address",
        5: "Bus-fault load address",
        6: "Misaligned store address",
        7: "Bus-fault store address",
        8: "`SYSCALL uimm16` vector",
        9: "Faulting privileged opcode word",
        10: "Faulting physical address (`MPU_CFG` logs kind/region)",
        11: "Timed-out peripheral/bus address",
    }
    for code, exc in sorted(spec.exceptions_by_code.items()):
        lines.append(f"| `{code}` | `{exc['name']}` | {tval_notes.get(code, '0')} | {exc['description']} |")

    lines.extend([
        "",
        "### 7.2 Standard Interrupt Lines (`ECAUSE[31] == 1`)",
        "",
        "| IRQ ID | Constant | Mode-1 Jump Slot | Description |",
        "| :---: | :--- | :---: | :--- |",
    ])
    for irq_id, irq in sorted(spec.interrupts_by_id.items()):
        lines.append(
            f"| `{irq_id}` | `{irq['name']}` | `VTBASE + 0x{(16 + irq_id) * 4:02X}` | {irq['description']} |"
        )

    lines.extend([
        "",
        "### 7.3 Priority Masking & Glitch-Free 64-Bit `TIMECMP` Update",
        "- Interrupts only preempt when `PSW.IE == 1` and `prio(irq_id) > PSW.PRIO_THRESH` (`0..15`; reset priorities in `IRQ_PRIO0..3` default to `1`).",
        "- Always write `0xFFFFFFFF` to `TIMECMP` (`0x054`) before updating `TIMECMPH` (`0x055`) and final `TIMECMP` low word.",
        "",
        "---",
        "",
        "## 8. 8-Region Base+Limit Hardware MPU (`256 B` Granularity)",
        "",
        "- Match condition for region `i ∈ [0..7]`: `MPU_BASEi[0] == 1` (`EN`) and `(addr[31:8] >= MPU_BASEi[31:8]) && (addr[31:8] <= MPU_LIMITi[31:8])`.",
        "- **Lowest-Index Priority:** Region 0 overrides Region 1..7, allowing small 256 B guard pages inside larger RAM regions.",
        "- **Irreversible Lock Rule:** Program `MPU_LIMITi` **before** setting `LOCK=1` (`bit 6`) in `MPU_BASEi`. Once locked, writes to both CSRs are ignored until hardware reset.",
        "- **Barrier:** Execute `mpu.inv` after changing MPU descriptors to flush pipeline permission latches.",
        "",
        "---",
        "",
        "## 9. Hardware Debug, Triggers (`0x7A0`–`0x7B2`) & GDB RSP",
        "",
        "- **4 Hardware Triggers (`tselect` = `0..3`):** `tdata1` (`[31:28]=2` `mcontrol`, `[0]=load`, `[1]=store`, `[2]=exec`, `[12]=action`: `0` -> `EXC_BREAKPOINT`, `1` -> Debug Halt), `tdata2` = match address.",
        "- **Single-Step (`DCSR.STEP`):** Retiring 1 instruction latches `DPC = next_pc` and pauses execution (`CAUSE = 4`).",
        "- **GDB RSP (`manuscript gdbserver`):** 32 GPRs + PC (`33 × 32-bit LE`), `Z0` SW breakpoints, `Z1`–`Z4` HW triggers, `m`/`M` memory, `s` step, `c` continue.",
        "",
        "---",
        "",
        "## 10. Architectural Memory Map & Bit-Level Peripheral MMIO",
        "",
        "| Window | Base Address | Max Size | Description |",
        "| :--- | :---: | :---: | :--- |",
    ])
    for name, info in spec.memory_map.items():
        lines.append(f"| `{name}` | `{info['base']}` | `{info['size']}` | {info['description']} |")

    lines.append("")
    for pname, pinfo in spec.peripheral_mmio.items():
        irq_str = f"`IRQ{pinfo['irq']}`" if pinfo.get("irq") is not None else "None"
        lines.extend([
            f"### 10.{list(spec.peripheral_mmio).index(pname) + 1} `{pname}` (`{pinfo['base']}`, IRQ: {irq_str})",
            "",
            "| Register | Offset | Bitfield Definition |",
            "| :--- | :---: | :--- |",
        ])
        bf = pinfo.get("bitfields", {})
        for rname, roff in pinfo.get("registers", {}).items():
            desc = bf.get(rname, "32-bit control/status/data register")
            lines.append(f"| `{rname}` | `{roff}` | {desc} |")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 11. `MS32-EABI`, Relocation Model & Binary Formats",
        "",
        "### 11.1 Calling Convention & Stack Discipline",
        "- **Stack Alignment:** `sp` (`r2`) must remain **16-byte aligned** at all public function boundaries.",
        "- **Argument & Return Passing:** First 6 word arguments in `a0`–`a5` (`r10`–`r15`); 64-bit scalars align to even register pairs or pass split across `a0:a1`; return values in `a0` (32-bit) / `a0:a1` (64-bit); overflow args pass on the stack.",
        "- **Thread Local Storage / RTOS Pointer:** `tp` (`r4`) is reserved for the active thread/TCB pointer (`plasma_tcb_t *`).",
        "",
        "### 11.2 Assembler & Linker Relocations",
        "",
        "| Relocation | Syntax | Encoding Formula |",
        "| :--- | :--- | :--- |",
        "| `R_MS32_HI16` | `%hi16(sym)` | `(S >> 16) & 0xFFFF` (for `movhi`, zero carry fixup) |",
        "| `R_MS32_LO16` | `%lo16(sym)` | `S & 0xFFFF` (for `ori`) |",
        "| `R_MS32_HI20` | `%hi(sym)` | `((S + 0x800) >> 12) & 0xFFFFF` (for `lui`) |",
        "| `R_MS32_LO12` | `%lo(sym)` | `sext12(S & 0xFFF)` (for `addi` / loads) |",
        "| `R_MS32_PCREL_HI20` | `%pcrel_hi(sym)` | `((S - P + 0x800) >> 12) & 0xFFFFF` (for `auipc`) |",
        "| `R_MS32_PCREL_LO12` | `%pcrel_lo(sym)` | `sext12((S - P_auipc) & 0xFFF)` |",
        "| `R_MS32_BRANCH16` | `beq..bgeu ..., sym` | `((S - P) >> 2)` in 16-bit signed split `{[25:21], [10:0]}` (±128 KB) |",
        "| `R_MS32_JAL21` | `jal rd, sym` | `((S - P) >> 2)` in 21-bit signed `[20:0]` (±4 MB) |",
        "",
        "### 11.3 Binary Container Specifications",
        "- **`ELF32` (`EM_MANUSCRIPT = 0x4D53`, `ET_EXEC`):** Little-endian 32-bit ELF carrying `PT_LOAD` program segments plus `.text`, `.symtab`, `.strtab`, and `.shstrtab`.",
        "- **`MS32X` v1 (`24-byte` header):** `<4s'MS32', u32 version=1, u32 entry_addr, u32 load_addr, u32 payload_size, u32 crc32>`.",
        "- **Gowin `.mi`:** `#File_format=Hex`, `#Address_depth=<words>`, `#Data_width=32` for direct Tang Primer 25K B-SRAM initialization.",
        "",
        "---",
        "",
        "## 12. Deterministic WCET & Timing Model (Reference 5-Stage Core)",
        "",
        "| Instruction / Event Class | Nominal Cycles | Determinism Guarantee |",
        "| :--- | :---: | :--- |",
        "| ALU / Shift / BitManip / Saturating DSP (`add`, `clz`, `qadd`, `bfextu`) | `1` | Fixed single-cycle `EX`; zero data-dependent timing |",
        "| Multiply & Multiply-Accumulate (`mul*`, `macc*`, `dot16`, `q15mul`, `q31mul`) | `2` | Fixed 2-cycle pipelined DSP slice execution |",
        "| Division / Remainder (`div`, `divu`, `rem`, `remu`) | `32` | Constant-time iterative divider (side-channel resistant) |",
        "| ITCM / DTCM Load (`lw`, `lh`, `lb`) | `1` (2 if load-use hazard) | Single-cycle SRAM access; zero cache miss jitter in TCM |",
        "| Branch / Jump (`beq..bgeu`, `jal`, `jalr`) | `1` (not taken), `2`–`3` (taken) | Static `EX` resolution with no speculative side effects |",
        "| Trap / Interrupt Entry (`AUTO_SP_SWAP` + Vector Jump) | `3`–`4` | Fixed flush + hardware `USP/KSP` bank swap |",
        "| Exception Return (`ERET`) | `2`–`3` | Atomic `PSW <- EPSW`, `PC <- EPC`, `KSP/USP` restore |",
        "",
    ])
    return "\n".join(lines)
