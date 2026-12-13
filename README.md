# Manuscript-32 (`MS32`) Instruction Set Architecture

**An Industrial-Grade Clean-Slate 32-Bit Instruction Set Architecture, Two-Pass Relocatable Assembler, Multi-Module Linker (`ms32-ld`), ELF32/Gowin `.mi` Emitter, Golden Architectural Simulator, Differential RTL Co-Simulation Engine, Constrained-Random Verification Suite, GDB RSP Debug Server, and Hardware/RTOS Contract Generator.**

Engineered from first principles as the single architectural foundation for:
- **Nucleus (`MS32` 32-bit CPU SoC):** `/home/utkarsh/nucleus` — FPGA-portable SystemVerilog CPU SoC with primary bring-up on **2 × Sipeed Tang Primer 25K Dock (`GW5A-LV25MG121`)**
- **Plasma RTOS:** `/home/utkarsh/plasma` — Deterministic, hardware-MPU-isolated real-time operating system built natively for Manuscript-32

---

## Table of Contents
1. [Architectural Philosophy & Key Differentiators](#1-architectural-philosophy--key-differentiators)
2. [ISA Extensions & Instruction Set Overview](#2-isa-extensions--instruction-set-overview)
3. [Instruction Format & Hardware Decode Contract](#3-instruction-format--hardware-decode-contract)
4. [Privileged Execution, Hardware MPU, Interrupts & Debug](#4-privileged-execution-hardware-mpu-interrupts--debug)
5. [Memory Map & Peripheral MMIO Architecture](#5-memory-map--peripheral-mmio-architecture)
6. [Complete Toolchain & Verification Capabilities](#6-complete-toolchain--verification-capabilities)
7. [Target FPGA Hardware: Sipeed Tang Primer 25K Dock (`2 × HIL`)](#7-target-fpga-hardware-sipeed-tang-primer-25k-dock-2--hil)
8. [Documentation Index](#8-documentation-index)
9. [Comprehensive CLI Reference & Examples](#9-comprehensive-cli-reference--examples)
10. [Repository Architecture](#10-repository-architecture)
11. [Open-Source Licensing](#11-open-source-licensing)

---

## 1. Architectural Philosophy & Key Differentiators

Manuscript-32 (`MS32`, `ISA_ID = 0x4D530100`) is **not** a subset or derivative clone of RISC-V, ARM, or MIPS. It was co-designed from day one around two real-world constraints: **deterministic RTOS worst-case execution time (WCET)** for Plasma RTOS and **high-`Fmax`, low-LUT4 efficiency** on 4-input LUT FPGAs (`GW5A-LV25`) for Nucleus SoC:

| Architectural Feature | Engineering Design Choice in Manuscript-32 | Industrial Benefit for Nucleus SoC & Plasma RTOS |
| :--- | :--- | :--- |
| **Instruction Width** | Fixed `32`-bit, `4`-byte aligned | Eliminates unaligned fetch splits, pre-decode aligners, and variable instruction length hazards |
| **Opcode Placement** | Top-byte MSB `instr[31:26]` (`64` major slots) | Immediate human readability in hex dumps (`0x14...` = `LW`, `0x20...` = `BEQ`, `0x2C...` = `CSR`) |
| **Zero-Mux Register Slices** | `rd=[25:21]`, `rs1=[20:16]`, `rs2=[15:11]` invariant across formats | Register file read/write ports wire directly from IF/ID latch with zero LUT4 mux levels |
| **Clean `S`/`B` Immediates** | Contiguous 2-slice split `{instr[25:21], instr[10:0]}` | `±32 KB` store offsets & `±128 KB` branch reach with minimal bit-routing vs scrambled 4-slice encodings |
| **Strict `2R1W` RegFile** | Max `2` GPR reads + `1` GPR write per instruction | Synthesizes GPR bank cleanly into Gowin Distributed S-SRAM with zero write-port replication |
| **Carry-Free 32-bit Constants** | Dedicated `MOVHI` (`<< 16`) + `ORI` (`16-bit`) alongside `LUI`/`AUIPC` | Materializes any 32-bit immediate cleanly without sign-extension `+0x1000` carry compensation |
| **Safety Sentinels** | `0x00000000` (`op=0x00`) & `0xFFFFFFFF` (`op=0x3F`) = Illegal Trap | Jumping into uninitialized zero RAM or erased `0xFF` SPI Flash traps deterministically |
| **Hardware Stack Banking** | `PSW.AUTO_SP` swaps `r2/sp` between `USP` and `KSP` on traps | A corrupted user task stack pointer can never crash Kernel trap prologues |
| **Arbitrary-Size MPU** | `8` Base+Limit `256 B` regions (Region `0` highest priority + `LOCK`) | Protects small `256 B` RTOS stacks/guard pages without wasting power-of-two memory |
| **DSP Co-Design** | Dedicated 64-bit `ACC_HI:ACC_LO` + `DOT16` + saturating `Zfx` | Maps onto `GW5A` `MULT18X18` DSP slices while respecting strict `2R1W` GPR ports |

---

## 2. ISA Extensions & Instruction Set Overview

Total specification footprint: **146 canonical instructions**, **58 architectural CSRs**, and **12 synchronous exception vectors** (`0` encoding collisions verified programmatically).

| Extension | Status | Count | Compliance Profile | Complete Capabilities |
| :--- | :--- | :---: | :--- | :--- |
| **`I`** (Base Integer) | Mandatory | `43` | `MS32I_MIN` / Baseline | `add`, `sub`, `and`, `or`, `xor`, `nor`, `sll`, `srl`, `sra`, `slt`, `sltu`, single-insn branchless compares (`seq`, `sne`, `sge`, `sgeu`), `16`-bit immediates (`addi`, `slti`, `sltiu`, `andi`, `ori`, `xori`), `movhi`, `lui`, `auipc`, `lb`/`lbu`/`lh`/`lhu`/`lw`, `sb`/`sh`/`sw`, `beq`/`bne`/`blt`/`bge`/`bltu`/`bgeu`, `jal`, `jalr` |
| **`M`** (Mul / Div) | Mandatory | `8` | `MS32IMAB_Zfx` | Full `32×32→64` `mul`, `mulh`, `mulhsu`, `mulhu`; deterministic non-trapping `div`, `divu`, `rem`, `remu` (`/0` and `INT_MIN/-1` well-defined) |
| **`A`** (Atomics) | Mandatory | `11` | `MS32IMAB_Zfx` | `lr.w`, `sc.w`, `amoswap.w`, `amoadd.w`, `amoand.w`, `amoor.w`, `amoxor.w`, `amomin.w`, `amomax.w`, `amominu.w`, `amomaxu.w` with `.aq` / `.rl` / `.aqrl` memory ordering bits |
| **`B`** (Bit Manipulation) | Mandatory | `28` | `MS32IMAB_Zfx` | Single-cycle `clz` / `ctz` (O(1) RTOS priority lookup), `popcnt`, `rev`, `bitrev`, `sext.b`, `sext.h`, `zext.h`, `rol`/`ror`/`rori`, `andn`/`orn`/`xnor`, `min`/`max`/`minu`/`maxu`, `bset`/`bclr`/`binv`/`bext` (+ imm), bitfield extract `bfextu`/`bfexts` |
| **`Zfx`** (DSP & Fixed-Pt) | Mandatory | `20` | `MS32IMAB_Zfx` | Signed/unsigned 32-bit saturating `qadd`/`qsub`/`qaddu`/`qsubu`, fractional `q15mul`/`q31mul`, dual-16 packed SIMD (`add16`/`sub16`/`qadd16`/`qsub16`/`dot16`), and 64-bit accumulator (`macc`/`msub`/`maccu`/`msubu`/`clracc`/`mfacclo`/`mfacchi`/`mtacclo`/`mtacchi`) |
| **`SYS`** (System & MPU) | Mandatory | `14` | All Profiles | `csrrw`/`csrrs`/`csrrc`/`csrrwi`/`csrrsi`/`csrrci`, `syscall uimm16`, `break uimm16`, `eret`, `wfi`, `fence`, `fence.i`, `mpu.inv`, `halt` |
| **`F`** (IEEE-754 FPU) | Optional | `22` | `MS32IMABF_Zfx` | 32 × 32-bit `f0`–`f31` FPRs + `FCSR` (`NV`/`DZ`/`OF`/`UF`/`NX`), `flw`/`fsw`, `fadd.s`/`fsub.s`/`fmul.s`/`fdiv.s`/`fsqrt.s`, `fmin.s`/`fmax.s`, `fsgnj*`, `feq.s`/`flt.s`/`fle.s`, `fcvt*`, `fmv*`, `fclass.s` |

---

## 3. Instruction Format & Hardware Decode Contract

```text
 31    26 25    21 20    16 15    11 10   6 5          0
┌────────┬────────┬────────┬────────┬────────────────────┐
│ opcode │   rd   │  rs1   │  rs2   │      funct11       │  Format R    (ALU, MulDiv, Bit, DSP, AMO, FP)
├────────┼────────┼────────┼────────┼──────┬─────────────┤
│ opcode │   rd   │  rs1   │ imm5a  │imm5b │   funct6    │  Format SH   (Shifts, Bit-Imm, BFEXTU/S)
├────────┼────────┼────────┼────────┴──────┴─────────────┤
│ opcode │   rd   │  rs1   │           imm16             │  Format I    (ALU Imm, Loads, JALR, MOVHI)
├────────┼────────┼────────┼────────┬────────────────────┤
│ opcode │imm[15:11]│ rs1  │  rs2   │    imm[10:0]       │  Format S/B  (Stores & PC-Rel Branches)
├────────┼────────┼────────┴────────┴────────────────────┤
│ opcode │   rd   │0│              imm20                 │  Format U    (LUI, AUIPC)
├────────┼────────┼─┴────────────────────────────────────┤
│ opcode │   rd   │               imm21                  │  Format J    (JAL ±4 MB)
├────────┼────────┼────────┬──────┬──────────────────────┤
│  0x2C  │   rd   │rs1/u5  │subop4│        csr12         │  Format CSR  (Atomic CSR RW/RS/RC)
├────────┼────────┴────────┼──────┼──────────────────────┤
│  0x2D  │    zero10 (0)   │subop4│        imm12         │  Format SYS  (ERET, WFI, FENCE, MPU.INV, HALT)
├────────┼─────────────────┼──────┴──────────────────────┤
│ 2E/2F  │    zero10 (0)   │           uimm16            │  Format SYSI (SYSCALL, BREAK)
└────────┴─────────────────┴─────────────────────────────┘
```

- **Opcode `0x00` & `0x3F`:** Permanently reserved Illegal Traps (`0x00000000`, `0xFFFFFFFF`).
- **Opcodes `0x3C`, `0x3D`, `0x3E`:** Permanently reserved for custom Nucleus FPGA hardware accelerators (`CUST0`–`CUST2`).

---

## 4. Privileged Execution, Hardware MPU, Interrupts & Debug

1. **Dual-Privilege Execution (`PSW.PRIV`):**
   - `PRIV = 1` (**Kernel**): Reset default (`PC = 0x0000_0000`). Full CSR & physical memory control.
   - `PRIV = 0` (**User**): Unprivileged RTOS tasks. Kernel CSRs and `ERET`/`WFI`/`MPU.INV`/`HALT` raise `EXC_PRIV_VIOLATION` (`code = 9`).
2. **Hardware `AUTO_SP_SWAP` (`PSW.AUTO_SP = 1`):**
   - Entering a trap from `User` mode atomically latches `USP <= r2` and loads `r2 <= KSP` before executing slot 0 / handler entry. `ERET` back to `User` reverses cleanly.
3. **CLIC-Style Prioritized Vectored Interrupts:**
   - `32` IRQ lines (`IRQ0` = 64-bit `TIMECMP` timer, `IRQ1` = software-writable `IRQ_SW` PendSV, `IRQ2`–`IRQ7` = `UART0`/`GPIO`/`SPI0`/`I2C0`/`DMA0`/`HIL_LINK`, `IRQ8`–`IRQ31` = external).
   - 4-bit dynamic priorities (`IRQ_PRIO0..3`) compared against `PSW.PRIO_THRESH` (`[11:8]`) allow selective nested preemption and low-jitter critical sections.
   - `VTBASE` supports **Mode 0** (single dispatcher) and **Mode 1** (4-byte aligned jump-slot table: Sync at slot 0, `IRQ i` at slot `16 + i`).
4. **8-Region Hardware MPU (`256 B` Base + Limit):**
   - Arbitrary inclusive `[MPU_BASEi[31:8], MPU_LIMITi[31:8]]` ranges (`EN`, `R`, `W`, `X`, `USER`, `CACHE`, `LOCK`).
   - Lowest-index-wins priority (`Region 0` overrides `1..7` for guard pages). Writing `LOCK=1` freezes both `BASEi` and `LIMITi` until hardware reset.
5. **Hardware Debug & Triggers (`0x7A0`–`0x7B2`):**
   - 4 hardware address triggers (`tselect`, `tdata1..3`) matching fetch/load/store, `DCSR.STEP` single-stepping, `DPC`, and live TCP **GDB RSP** support.

---

## 5. Memory Map & Peripheral MMIO Architecture

| Region | Base | Size | Characteristics & Hardware Target |
| :--- | :---: | :---: | :--- |
| **`BOOT_ROM`** | `0x0000_0000` | Up to `64 KB` | Reset vector (`PC = 0x0000_0000`), Gowin B-SRAM (`8` blocks = `16 KB` typical) |
| **`ITCM_SRAM`** | `0x1000_0000` | Up to `128 KB` | True Dual-Port On-Chip FPGA B-SRAM (`88–96 KB` typical on `GW5A-LV25`) |
| **`EXT_SDRAM`** | `0x2000_0000` | Up to `64 MB` | Optional 40-pin Tang Primer 25K SDRAM expansion / board PSRAM/DDR |
| **`XIP_FLASH`** | `0x3000_0000` | `8 MB` | On-board `64 Mb` SPI NOR Flash (`0x3020_0000+` firmware partition) |
| **`MMIO_BASE`** | `0xF000_0000` | `256 MB` | Strictly uncached non-speculative I/O: `UART0` (`0xF000_0000`), `GPIO` (`0xF000_1000`), `SPI0` (`0xF000_2000`), `I2C0` (`0xF000_3000`), `DMA0` (`0xF000_4000`), `HIL_LINK` (`0xF000_8000`), `SYSCTRL` (`0xF000_F000`) |

---

## 6. Complete Toolchain & Verification Capabilities

| Subsystem | Module | Industrial Capability |
| :--- | :--- | :--- |
| **Schema & Decoder** | [isa.py](file:///home/utkarsh/manuscript/manuscript/isa.py) | Loads & validates `spec/ms32_isa.json`; mathematically proves 0 encoding collisions across all 146 instructions |
| **Two-Pass Assembler** | [assembler.py](file:///home/utkarsh/manuscript/manuscript/assembler.py) | Sections (`.vectors`, `.text`, `.rodata`, `.data`, `.bss`, `.org`), pseudo-ops, expressions, `%hi16/%lo16/%hi/%lo/%pcrel_hi/%pcrel_lo`, local labels (`1:`/`1b`/`1f`), `.lst`/`.bin`/`.hex`/`.mem`/`.ms32x` emitters |
| **Multi-Module Linker** | [linker.py](file:///home/utkarsh/manuscript/manuscript/linker.py) | `ms32-ld` links multiple `.s` modules with `.global` export conflict checking, isolated local scopes, split ROM/RAM relocation (`--ram-base`), linker symbols, `.map` memory map & GW5A B-SRAM count |
| **ELF32 & Gowin `.mi`** | [elf.py](file:///home/utkarsh/manuscript/manuscript/elf.py) | Standard 32-bit Little-Endian `ELF32` (`EM_MANUSCRIPT = 0x4D53`) writer/parser + Gowin EDA `#File_format=Hex` `.mi` B-SRAM initialization emitter |
| **Disassembler** | [disassembler.py](file:///home/utkarsh/manuscript/manuscript/disassembler.py) | Decodes `ELF32` with `<symbol>:` labels or raw binaries back to canonical MS32 assembly |
| **Golden Simulator** | [simulator.py](file:///home/utkarsh/manuscript/manuscript/simulator.py) | Cycle-level `CommitRecord` tracing, `FCSR` flags, 8-region MPU, CLIC IRQs, `AUTO_SP_SWAP`, `LR.W`/`SC.W`, triggers, `HIL_LINK` dual-board peer simulation |
| **RTL Cosim Comparator** | [cosim.py](file:///home/utkarsh/manuscript/manuscript/cosim.py) | Compares Golden ISS JSONL logs against Nucleus RTL simulation traces (`pc`, `word`, `rd`, `rd_val`, `mem`, `trap`) |
| **CRTG Fuzzer & Coverage** | [fuzzer.py](file:///home/utkarsh/manuscript/manuscript/fuzzer.py) | Generates randomized multi-hazard self-checking stress tests + tracks opcode %, reg ports, RAW hazards, and traps |
| **GDB RSP Debug Server** | [gdbstub.py](file:///home/utkarsh/manuscript/manuscript/gdbstub.py) | Live TCP RSP debug stub supporting registers, memory, step (`s`), continue (`c`), SW/HW breakpoints (`Z0`–`Z4`) |
| **Cross-Repo Codegen** | [codegen.py](file:///home/utkarsh/manuscript/manuscript/codegen.py) | Generates `ms32_isa_pkg.sv`, synthesizable `ms32_decoder_ref.sv`, formal `ms32_decoder_sva.svh`, `ms32_csr.h`, `ms32_abi.h`, `ms32_intrinsics.h`, and `nucleus_tang_primer_25k.ld` |
| **Manual Generator** | [docgen.py](file:///home/utkarsh/manuscript/manuscript/docgen.py) | Generates `docs/SPECIFICATION.md` 1:1 from `spec/ms32_isa.json` |

---

## 7. Target FPGA Hardware: Sipeed Tang Primer 25K Dock (`2 × HIL`)

Nucleus targets **any FPGA board** via Wishbone B4 / AXI4-Lite bridges while providing ready-to-use memory maps, `.mi`/`.hex` flows, linker scripts, and DSP/B-SRAM budgets for **2 × Sipeed Tang Primer 25K Dock (`GW5A-LV25MG121`)**:
- **Single-Board Capacity (`GW5A-LV25`):** `23,040` LUT4s, `23,040` FFs, `56 × 18-Kbit` B-SRAM (`1,008 Kbits`), `180 Kbits` S-SRAM, `28 × 18×18` DSP slices, `6` PLLs, `8 MB` SPI NOR Flash, `3 × PMOD`, `40-pin` SDRAM header.
- **Dual-Board HIL Architecture:** Board #0 (`SYSCTRL.BOARD_ID = 0`) and Board #1 (`BOARD_ID = 1`) link across **PMOD** (`0xF000_8000` `HIL_LINK` + `IRQ7`) for Hardware-in-the-Loop fault injection, latency capture, and dual-node RTOS IPC — modeled directly in [dual_board_hil_pingpong.s](file:///home/utkarsh/manuscript/examples/dual_board_hil_pingpong.s).

---

## 8. Documentation Index

| Document | Description |
| :--- | :--- |
| [README.md](file:///home/utkarsh/manuscript/README.md) | Project feature showcase, CLI guide, and architecture summary (this file) |
| [PROGRESS.md](file:///home/utkarsh/manuscript/PROGRESS.md) | Granular engineering progress log & multi-phase cross-repo roadmap |
| [README_NUCLEUS.md](file:///home/utkarsh/manuscript/README_NUCLEUS.md) | Nucleus 32-bit CPU SoC RTL pipeline, bus, DSP, B-SRAM, Tang Primer 25K & `cosim` guide |
| [README_PLASMA.md](file:///home/utkarsh/manuscript/README_PLASMA.md) | Plasma RTOS `MS32-EABI`, `crt0.s`, `trap_entry.s`, `CLZ` scheduler, MPU & IPC guide |
| [SPECIFICATION.md](file:///home/utkarsh/manuscript/docs/SPECIFICATION.md) | 1,147-line formal Architecture Reference Manual (146 insns, 58 CSRs, MMIO, ABI, WCET) |
| [TANG_PRIMER_25K_HARDWARE_GUIDE.md](file:///home/utkarsh/manuscript/docs/TANG_PRIMER_25K_HARDWARE_GUIDE.md) | Detailed `GW5A-LV25` clocking, PLL, B-SRAM, Flash partition, SDRAM & Dual-PMOD wiring guide |
| [VERIFICATION_PLAN.md](file:///home/utkarsh/manuscript/docs/VERIFICATION_PLAN.md) | 5-Tier DV Master Plan (Schema/SVA, Compliance, CRTG Fuzzer, RTL Cosim, Dual-Board HIL) |
| [LICENSING_STRATEGY.md](file:///home/utkarsh/manuscript/docs/LICENSING_STRATEGY.md) | Tri-repo licensing architecture (`Apache-2.0` / `SHL-2.1` / `Apache-2.0`) |

---

## 9. Comprehensive CLI Reference & Examples

Requires **Python 3.10+** (zero third-party runtime dependencies; `pytest` for verification suite).

```bash
# Inspect validated ISA specification & extension counts
python3 -m manuscript info

# Simulate single-file demos (bare-metal, RTOS preemption + MPU, Boot ROM XIP, DSP FIR)
python3 -m manuscript sim examples/hello_uart.s
python3 -m manuscript sim examples/rtos_preempt_demo.s --coverage
python3 -m manuscript sim examples/boot_rom_xip.s
python3 -m manuscript sim examples/dsp_fir_demo.s

# Link a 4-module Plasma-style kernel stack (ROM @ 0x0, RAM @ 0x10000000) & run linked ELF32
python3 -m manuscript link \
    examples/rtos_kernel_stack/crt0.s \
    examples/rtos_kernel_stack/uart_drv.s \
    examples/rtos_kernel_stack/sched.s \
    examples/rtos_kernel_stack/kernel_main.s \
    -o build/plasma_poc --base 0x00000000 --ram-base 0x10000000 --format all
python3 -m manuscript sim build/plasma_poc.elf --coverage
python3 -m manuscript dis build/plasma_poc.elf

# Generate all RTL/SVA/C/ld contract files for Nucleus & Plasma
python3 -m manuscript gen-headers --out generated

# Regenerate Architecture Reference Manual after editing spec/ms32_isa.json
python3 -m manuscript gen-docs --out docs/SPECIFICATION.md

# Constrained-random fuzzer & differential RTL cosim
python3 -m manuscript fuzz --seed 2026 --count 600 --out build/stress.s
python3 -m manuscript sim build/stress.s --commit-log build/golden.jsonl
python3 -m manuscript cosim build/golden.jsonl build/rtl.jsonl

# Live GDB RSP server
python3 -m manuscript gdbserver build/plasma_poc.elf --port 3333

# Run all 173 compliance, linker, SV-codegen, cosim, fuzzer, GDB & HIL tests
pytest -v

# Pre-flight verification & GitHub upload
python3 push_to_github.py --dry-run
```

---

## 10. Repository Architecture

```text
manuscript/
├── LICENSE                                  # Apache License 2.0
├── NOTICE                                   # Ecosystem copyright & attribution
├── .gitignore                               # Python, ELF/bin/hex/mi, Verilator, Gowin EDA (impl/, *.fs)
├── pyproject.toml                           # Package & pytest settings
├── push_to_github.py                        # Pre-flight test gate & GitHub publisher
├── README.md                                # Project feature & architecture manual
├── PROGRESS.md                              # Engineering WBS & milestone tracker
├── README_NUCLEUS.md                        # Nucleus 32-bit CPU SoC & 2x Tang Primer 25K guide
├── README_PLASMA.md                         # Plasma RTOS kernel & HAL integration guide
├── docs/
│   ├── SPECIFICATION.md                     # 1,147-line Architecture Reference Manual
│   ├── TANG_PRIMER_25K_HARDWARE_GUIDE.md    # GW5A-LV25 clocking, B-SRAM, Flash & Dual-PMOD spec
│   ├── VERIFICATION_PLAN.md                 # 5-Tier Industrial DV Master Plan
│   └── LICENSING_STRATEGY.md                # Apache-2.0 / SHL-2.1 / Apache-2.0 legal strategy
├── spec/
│   └── ms32_isa.json                        # Machine-readable Single Source of Truth
├── manuscript/
│   ├── __init__.py / __main__.py / cli.py
│   ├── isa.py                               # Spec loader, decoder, collision verifier
│   ├── assembler.py                         # Two-pass assembler & image emitters
│   ├── linker.py                            # Multi-module linker (ms32-ld) & GW5A map reporter
│   ├── elf.py                               # ELF32 (EM_MANUSCRIPT) & Gowin .mi formatter
│   ├── disassembler.py                      # Symbol-aware ELF32 & binary disassembler
│   ├── simulator.py                         # Golden ISS (MPU, CLIC, FCSR, Triggers, HIL Peer)
│   ├── cosim.py                             # Cycle-level RTL differential trace comparator
│   ├── fuzzer.py                            # Constrained-random stress gen & coverage analyzer
│   ├── gdbstub.py                           # TCP GDB Remote Serial Protocol debug server
│   ├── codegen.py                           # SV pkg/decoder/SVA, C HAL/intrinsics & .ld generator
│   └── docgen.py                            # Automated Reference Manual generator
├── examples/
│   ├── hello_uart.s                         # Bare-metal boot & BitManip check
│   ├── rtos_preempt_demo.s                  # User/Kernel drop, MPU guard fault, SYSCALL, TIMECMP + CLZ
│   ├── dsp_fir_demo.s                       # Fixed-point FIR filter using MACC, DOT16, QADD
│   ├── boot_rom_xip.s                       # Stage-0 Boot ROM XIP Flash -> ITCM relocation
│   ├── dual_board_hil_pingpong.s            # Dual Tang Primer 25K PMOD HIL ping-pong demo
│   └── rtos_kernel_stack/                   # 4-module linked RTOS kernel (crt0, uart, sched, main)
└── tests/
    ├── test_isa_encoding.py                 # Collision proofs & 100% 146-insn round-trips
    ├── test_simulator_compliance.py         # ISA extensions, MPU, CLIC, AUTO_SP_SWAP & demos
    ├── test_toolchain_elf_cosim_fuzz.py     # ELF32, Gowin .mi, cosim, CRTG fuzz, GDB RSP, doc sync
    ├── test_compliance_hil_triggers.py      # FCSR flags, hardware triggers, Boot ROM, Dual-Board HIL
    └── test_linker_and_sv_codegen.py        # Multi-module ms32-ld linker & SV decoder/SVA cross-check
```

---

## 11. Open-Source Licensing

- **Manuscript ISA (`/home/utkarsh/manuscript`):** **[Apache License 2.0](LICENSE)** (`Apache-2.0`)
- **Nucleus 32-bit CPU SoC (`/home/utkarsh/nucleus`):** Recommended **Solderpad Hardware License v2.1 (`SHL-2.1`)**
- **Plasma RTOS (`/home/utkarsh/plasma`):** Recommended **Apache License 2.0 (`Apache-2.0`)**

See [LICENSING_STRATEGY.md](file:///home/utkarsh/manuscript/docs/LICENSING_STRATEGY.md) for the complete patent, commercial linking, and silicon redistribution rationale.
