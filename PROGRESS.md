# Manuscript-32 (`MS32`) Engineering Progress & Multi-Repo Roadmap

This engineering tracker records every completed deliverable (verified by automated compliance tests and simulation) and every remaining work item across the three-repository hardware/software ecosystem:
1. **Manuscript ISA** (`/home/utkarsh/manuscript`) — Architecture, Toolchain, Verification & Contracts
2. **Nucleus CPU SoC** (`/home/utkarsh/nucleus`) — 32-bit SystemVerilog SoC & **2 × Tang Primer 25K** FPGA Bring-Up
3. **Plasma RTOS** (`/home/utkarsh/plasma`) — Deterministic Hard Real-Time Operating System

---

## Executive Status Snapshot

| Workstream | Current Phase | Completion Status | Verification Evidence |
| :--- | :--- | :---: | :--- |
| **Manuscript ISA Spec (`v1.0.0`)** | Complete | **100% Baseline Done** | 146 insns, 58 CSRs, 12 exceptions, 0 collisions (`manuscript info`) |
| **Toolchain (Asm, Linker, ELF32, Disasm, `.mi`)** | Complete | **100% Baseline Done** | Multi-module `rtos_kernel_stack` linked & executed; 100% insn round-trip |
| **Golden Simulator & Verification Stack** | Complete | **100% Baseline Done** | `259/259` `pytest` passing (175 compliance/toolchain + 84 roadmap allocation guards); `cosim`, `fuzz`, `gdbserver`, Dual-HIL verified |
| **Contract Generators (SV, SVA, C, `.ld`)** | Complete | **100% Baseline Done** | 7 generated artifacts cross-checked against `ms32_isa_pkg.sv` |
| **Documentation & GitHub Automation** | Complete | **100% Done** | 1,147-line Reference Manual, 4 READMEs, HW/DV guides, `push_to_github.py` |
| **ISA Evolution Roadmap (`MS32-RM-001`)** | Draft `0.9` complete | **Plan Done / Spec `0%`** | [`docs/ISA_EVOLUTION_ROADMAP.md`](docs/ISA_EVOLUTION_ROADMAP.md): v1.0.1 errata + 73 planned insns / 55 CSRs / 20 extensions; 68 encoding slots allocated with 0 collisions (`tests/test_roadmap_allocation.py`) |
| **ISA v1.0.1 → v1.3 Ratification** | Planned | `0%` | Scoped below under Phase A3 |
| **Toolchain v1.1 (GCC/LLVM & Multi-File `.o`)** | Planned | `0%` (Next Phase) | Scoped below under Phase A2 |
| **Nucleus 32-bit CPU SoC (`/home/utkarsh/nucleus`)** | Contract Ready | `0%` (Ready to Start) | Interface contracts & SV decoder/SVA ready to import |
| **Plasma RTOS (`/home/utkarsh/plasma`)** | Contract Ready | `0%` (Ready to Start) | ABI, `crt0.s`/`sched.s` prototype & C headers ready to import |

---

## Completed Deliverables (Verified)

### WBS 1. Governance, Licensing & Publishing Infrastructure
- [x] **WBS-1.1:** Defined tri-repo open-source licensing (`Apache-2.0` for Manuscript/Plasma; `SHL-2.1` recommended for Nucleus RTL) in [`docs/LICENSING_STRATEGY.md`](docs/LICENSING_STRATEGY.md), [`LICENSE`](LICENSE), and [`NOTICE`](NOTICE).
- [x] **WBS-1.2:** Authored [`gitignore`](.gitignore) excluding Python caches, `.bin`/`.elf`/`.hex`/`.mi`/`.map` build binaries, Verilator/Icarus outputs, and Gowin EDA synthesis files (`impl/`, `*.fs`).
- [x] **WBS-1.3:** Implemented [`push_to_github.py`](push_to_github.py) with automatic `pytest` gate, git initialization, `gh repo create` integration, `--remote` support, and `--dry-run` preview.

### WBS 2. Clean-Slate `MS32` v1.0 Architecture & Machine-Readable Database
- [x] **WBS-2.1:** Engineered fixed 32-bit orthogonal encoding with zero-mux invariant slices (`opcode=[31:26]`, `rd=[25:21]`, `rs1=[20:16]`, `rs2=[15:11]`), strict `2R1W` register writeback, and `0x00000000`/`0xFFFFFFFF` illegal sentinels.
- [x] **WBS-2.2:** Specified all **146 instructions** across `I` (43), `M` (8), `A` (11), `B` (28), `Zfx` (20), `SYS` (14), and optional `F` (22) with formal pseudocode, latency, exception lists, and examples in [`spec/ms32_isa.json`](spec/ms32_isa.json).
- [x] **WBS-2.3:** Specified all **58 CSRs** including `PSW`/`EPSW`/`EPC`/`ECAUSE`/`ETVAL`/`VTBASE`, `AUTO_SP_SWAP` (`KSP`/`USP`), CLIC prioritized interrupts (`IRQ_EN`, `IRQ_PEND`, `IRQ_PRIO0..3`, `IRQ_ACK`), 64-bit `CYCLE`/`TIME`/`TIMECMP`/`INSTRET`, 8-region Base+Limit `256 B` Hardware MPU, `ACC_LO`/`ACC_HI`, `FCSR`, and 4 hardware debug triggers (`0x7A0..0x7B2`).
- [x] **WBS-2.4:** Defined full SoC memory map (`BOOT_ROM`, `ITCM_SRAM`, `EXT_SDRAM`, `XIP_FLASH`, `MMIO_BASE`) and bit-level peripheral registers (`UART0`, `GPIO`, `SPI0`, `I2C0`, `DMA0`, `HIL_LINK`, `SYSCTRL`).

### WBS 3. Assembler, Relocatable Linker, ELF32, Gowin `.mi` & Disassembler
- [x] **WBS-3.1:** [`manuscript/isa.py`](manuscript/isa.py) validates schema consistency and proves 0 encoding collisions across all 146 opcodes.
- [x] **WBS-3.2:** [`manuscript/assembler.py`](manuscript/assembler.py) implements full two-pass assembly with relocatable sections (`.vectors`, `.text`, `.rodata`, `.data`, `.bss`, `.org`), pseudo-instructions, arithmetic expressions, `%hi16`/`%lo16`/`%hi`/`%lo`/`%pcrel_hi`/`%pcrel_lo`, local labels (`1:`/`1b`/`1f`), and sparse multi-region Verilog `$readmemh` `.hex` emission.
- [x] **WBS-3.3:** [`manuscript/linker.py`](manuscript/linker.py) implements multi-module linking (`ms32-ld`) with `.global` export collision checks, isolated per-module private labels, split ROM/RAM relocation (`--ram-base`), synthesized linker symbols (`__bss_start..`, `__global_pointer$`, `__kernel_stack_top`), and `.map` reports with GW5A `18 Kb` B-SRAM block utilization.
- [x] **WBS-3.4:** [`manuscript/elf.py`](manuscript/elf.py) implements standard 32-bit little-endian `ELF32` (`EM_MANUSCRIPT = 0x4D53`) creation/loading and Gowin EDA `#File_format=Hex` `.mi` generation.
- [x] **WBS-3.5:** [`manuscript/disassembler.py`](manuscript/disassembler.py) decodes `ELF32` (with symbol headers) and raw binaries back to canonical MS32 assembly.

### WBS 4. Golden Reference Simulator, Verification & Debug Ecosystem
- [x] **WBS-4.1:** [`manuscript/simulator.py`](manuscript/simulator.py) simulates full architectural state, 8-region Hardware MPU (`Region 0` priority override + `LOCK`), `AUTO_SP_SWAP`, Mode-0/Mode-1 CLIC priority interrupts, `TIMECMP`/`WFI` fast-forward, `LR.W`/`SC.W` + `AMO*`, `FCSR` IEEE-754 sticky flags, hardware watchpoint/exec triggers, `CommitRecord` tracing, and **Dual-Board `HIL_LINK` peer co-simulation**.
- [x] **WBS-4.2:** [`manuscript/cosim.py`](manuscript/cosim.py) provides cycle-by-cycle differential trace comparison (`manuscript cosim`) for Nucleus RTL verification.
- [x] **WBS-4.3:** [`manuscript/fuzzer.py`](manuscript/fuzzer.py) provides multi-extension Constrained-Random Test Generation (`manuscript fuzz`) and functional instruction/hazard coverage reporting (`--coverage`).
- [x] **WBS-4.4:** [`manuscript/gdbstub.py`](manuscript/gdbstub.py) implements a TCP GDB Remote Serial Protocol debug server (`manuscript gdbserver`).
- [x] **WBS-4.5:** [`manuscript/codegen.py`](manuscript/codegen.py) auto-generates 7 contract artifacts: `ms32_isa_pkg.sv`, `ms32_decoder_ref.sv`, `ms32_decoder_sva.svh`, `ms32_csr.h`, `ms32_abi.h`, `ms32_intrinsics.h`, and `nucleus_tang_primer_25k.ld`.

### WBS 5. Reference Demos, Compliance Suite & Documentation
- [x] **WBS-5.1:** Implemented and verified 5 runnable assembly projects: `hello_uart.s`, `rtos_preempt_demo.s`, `dsp_fir_demo.s`, `boot_rom_xip.s`, `dual_board_hil_pingpong.s`, plus the 4-module linked RTOS stack in [`examples/rtos_kernel_stack/`](examples/rtos_kernel_stack/).
- [x] **WBS-5.2:** Passed **175/175 `pytest` checks** across 6 dedicated test suites (`tests/`).
- [x] **WBS-5.3:** Authored [`README.md`](README.md), [`PROGRESS.md`](PROGRESS.md), [`README_NUCLEUS.md`](README_NUCLEUS.md), [`README_PLASMA.md`](README_PLASMA.md), 1,147-line [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md), [`docs/TANG_PRIMER_25K_HARDWARE_GUIDE.md`](docs/TANG_PRIMER_25K_HARDWARE_GUIDE.md), and [`docs/VERIFICATION_PLAN.md`](docs/VERIFICATION_PLAN.md).

### WBS 6. ISA Evolution Planning (`MS32-RM-001`)
- [x] **WBS-6.1:** Authored [`docs/ISA_EVOLUTION_ROADMAP.md`](docs/ISA_EVOLUTION_ROADMAP.md): v1.0.0 baseline and opcode-space audit (38/64 primary opcodes used, 21 free), 26-item gap analysis, 7 architectural invariants, governance (versioning, extension lifecycle, RFC process, registries, ELF `e_flags` guard, deprecation and errata policy), 16 v1.0.1 normative clarifications, full v1.1/v1.2/v1.3 extension specifications, v2.0 major-change analysis, rejected-proposal log, profiles, toolchain/RTL/RTOS impact, verification criteria, risk register.
- [x] **WBS-6.2:** Created machine-readable allocation registry [`spec/roadmap/ms32_allocation_plan.json`](spec/roadmap/ms32_allocation_plan.json) (5 new primary opcodes, 63 sub-opcode slots, 55 CSRs, 20 `EXT_MASK` bits, 1 exception code, 6 NMI codes, 4 PSW bits).
- [x] **WBS-6.3:** Added [`tests/test_roadmap_allocation.py`](tests/test_roadmap_allocation.py) (84 checks): zero collisions with the ratified spec for opcodes, sub-opcodes, CSRs, `EXT_MASK` bits and exception codes; every opcode `0x00`–`0x3F` classified exactly once; every planned mnemonic documented.
- [x] **WBS-6.4:** Updated `README.md`, `README_NUCLEUS.md`, `README_PLASMA.md` and `docs/VERIFICATION_PLAN.md` with the roadmap, its RTL/RTOS impact and its verification tiers.

---

## Remaining Engineering Roadmap

### Phase A3: ISA Evolution — Ratification Work (`/home/utkarsh/manuscript`)
Process for each release: RFC → allocation → golden model → toolchain → tests → ratify into `spec/ms32_isa.json` → regenerate manual and headers (roadmap §5.3).
- [ ] **A3.0 v1.0.1 Errata Release (`ISA_ID = 0x4D530101`):** Encode clarifications `C-01`–`C-16` in the spec/manual; add a directed test per behavioural clause (`WFI` wake with `IE = 0`, `csrrs` `rs1 = r0` no-write, fixed-field traps, CSR exception order); extend the JSON schema (`since`, `status`, `requires`, `gpr_reads`, `gpr_writes`, `fpr_reads`, `profiles`); emit ELF `e_flags` + `.ms32.attributes` and enforce them in `ms32-ld` and the loader; create `docs/ERRATA.md`.
- [ ] **A3.1 v1.1 RTOS & Safety (`ISA_ID = 0x4D530110`):** `Zcond`, `Zadr`, `Zbf` (`RB` format), `Zwfe`, `Snmi` (+`TNEST` double fault), `Sstk`, `Sirq2` (`prio_raise`, edge IRQs, `VTBASE` mode 2, tail-chaining, `einfo`), `Zhpm` (high-water-mark events). Golden model, assembler/disassembler, fuzz templates, codegen (SV/SVA/C intrinsics), ≥ 90 directed tests.
- [ ] **A3.2 Benchmark Harness (`manuscript bench`):** Cycle-accurate FIR/FFT/IIR/Kalman/image kernels on v1.0 code. Required before v1.2 freeze (roadmap §9 gates).
- [ ] **A3.3 v1.2 DSP & Numerics (`ISA_ID = 0x4D530120`):** `Zdsp`, `Zlp` (`LP` format + `R_MS32_LP_END16/11` relocations + `lp.clear` lint), `Zldx` (`LDX`), `Zfma` (`R4`, exact-rational reference), `Zfhmin`; ≥ 140 directed tests; benchmark gates met.
- [ ] **A3.4 v1.3 Memory/Security/Reliability/Debug (`ISA_ID = 0x4D530130`):** `Zcbo` (+ optional cache model in the simulator), `Zcrc`, `Zkn` (FIPS vectors), `Smpu2`, `Sras`, `Sdbg2`, `Ztrace` + `manuscript trace-decode`; `MS32-EDS` external debug spec; ≥ 120 directed tests.
- [ ] **A3.5 Commit-Log Schema v2:** `csr_w`, `frd`/`frd_val`, `lp_back`, `nmi` fields + header record in `simulator.py` and `cosim.py` (needed before Nucleus implements any v1.1 feature).
- [ ] **A3.6 Specification Split (`C-16`):** Generate Vol. I (Unprivileged), Vol. II (Privileged), Platform Spec, EABI, Debug & Trace from the JSON.
- [ ] **A3.7 v2.0 Evaluation (gated on silicon data):** `Shcs`, `Zcmp`, `Smp` (+ axiomatic memory model and litmus suite), `Ssec`; go/no-go for `Zpi` and `Zvx` from benchmark data.

### Phase A2: Manuscript Toolchain Extensions (`/home/utkarsh/manuscript`)
- [ ] **A2.1 Binary Relocatable Objects (`ET_REL` `.o`):** Persist intermediate Pass-1 IR as standard ELF `ET_REL` object files (`R_MS32_*` relocation tables) so C compilers and assembler modules share one binary object format.
- [ ] **A2.2 GNU `ld` Linker Script Parser:** Parse custom `MEMORY`/`SECTIONS` blocks directly in `manuscript/linker.py` alongside CLI memory layout flags.
- [ ] **A2.3 LLVM / GCC Compiler Backend Target:** Bring up `MS32IMAB_Zfx` compiler backend (`TableGen` / `GCC md` target) + `picolibc`/`newlib` C runtime (`_write` -> UART0, `_sbrk`, `syscall` stubs).
- [ ] **A2.4 Live Cosim Runner Integration:** Add Verilator DPI / Python subprocess driver streaming RTL commit JSONL straight into `manuscript cosim` across `100+` fuzzer seeds.

### Phase B: Nucleus 32-bit CPU SoC (`/home/utkarsh/nucleus`)
- [ ] **B.1 Repo & Contract Sync:** Initialize `/home/utkarsh/nucleus` (`SHL-2.1` license) and import `ms32_isa_pkg.sv`, `ms32_decoder_ref.sv`, and `ms32_decoder_sva.svh`.
- [ ] **B.2 5-Stage CPU Core (`ms32_core.sv`):** Implement `IF/ID/EX/MEM/WB`, hazard forwarding (`EX->EX`, `MEM->EX`), load-use stall, and Gowin Distributed S-SRAM `2R1W` register file with `AUTO_SP_SWAP`.
- [ ] **B.3 Execution Units:** Implement 4-slice `MULT18X18` 32×32 multiplier + `ACC64` DSP accumulator, `DOT16`/saturating ALU, `B` bitmanip barrel/CLZ unit, and 32-cycle Radix-2 divider.
- [ ] **B.4 System Subsystems:** Implement 8-region `256 B` Hardware MPU (`LOCK` + lowest-index priority), 32-line CLIC priority interrupt arbiter, 64-bit `TIMECMP`, `LR.W`/`SC.W` reservation monitor, and Debug DMI/Trigger unit.
- [ ] **B.5 SoC Interconnect & Peripherals:** Implement Wishbone B4 / AXI4-Lite fabric, `16 KB` `BOOT_ROM` (`.mi`), `88 KB` TDP `ITCM/DTCM`, `UART0`, `SPI0` XIP Flash (`8 MB`), `GPIO`, `DMA0`, 40-pin `SDRAM` controller, and `PMOD HIL_LINK`.
- [ ] **B.6 Formal & Cosim Sign-Off:** Prove `ms32_decoder_sva.svh` via SymbiYosys and achieve `0` divergences across `175` directed tests + `100` CRTG fuzzer seeds in Verilator.
- [ ] **B.6a Abandonable Divider (`C-02`):** Divider/FPU-divide flush on interrupt acceptance so the published ≤ 8-cycle IRQ-latency bound holds.
- [ ] **B.7 Dual-Board Tang Primer 25K Hardware Bring-Up:** Synthesize Gowin `.fs` bitstream (`GW5A-LV25`), boot `boot_rom_xip` from SPI Flash on Board #1 & Board #2, and verify physical PMOD HIL packet exchange (`dual_board_hil_pingpong`).
- [ ] **B.8 ISA v1.1 RTL (after A3.1 frozen):** Parameterised `Snmi`, `Sstk`, `Sirq2`, `Zwfe`, `Zhpm` (4 counters), `Zcond`/`Zadr`/`Zbf`; isolated per-extension synthesis vs roadmap §15 estimates; cosim schema v2.
- [ ] **B.9 ISA v1.2 RTL (after A3.3 frozen):** `Zlp` loop-back in `IF`, `Zdsp`, `Zldx`; FIR/FFT benchmarks measured on silicon.
- [ ] **B.10 ISA v1.3 RTL (after A3.4 frozen):** I/D caches + `Zcbo` for SDRAM/XIP, `Smpu2`, JTAG Debug Module + OpenOCD target driver, `Ztrace` streaming to Board #1 over `HIL_LINK`. Target build `NUCLEUS_TP25K` (`EXT_MASK = 0x02B3FFBF`, ≈ 13k LUT4 estimated).

### Phase C: Plasma RTOS (`/home/utkarsh/plasma`)
- [ ] **C.1 Repo & HAL Sync:** Initialize `/home/utkarsh/plasma` (`Apache-2.0` license) and import `ms32_csr.h`, `ms32_abi.h`, `ms32_intrinsics.h`, and `nucleus_tang_primer_25k.ld`.
- [ ] **C.2 Kernel Entry & Trap Engine:** Implement `crt0.s`, Mode-1 vector table, `AUTO_SP_SWAP` `144`-byte `trap_entry.s`, lazy FPU context save/restore, and `SYSCALL` service dispatch table.
- [ ] **C.3 Scheduler & Timing:** Implement 32-priority O(1) `CLZ` bitmap scheduler, deferred `IRQ_SW` PendSV context switch, `PSW.PRIO_THRESH` critical sections, and glitch-free `TIMECMP` + `WFI` tickless sleep.
- [ ] **C.4 Isolation & Concurrency:** Implement dynamic per-task Hardware MPU region switcher (`Regions 4..7`), `EXC_MPU_FAULT` fault containment/restart, and `LR.W`/`SC.W`/`AMO` mutexes, semaphores, and lock-free queues.
- [ ] **C.5 Drivers & Multi-Node IPC:** Implement interrupt-driven `UART0`, `SPI0` Flash FS driver, `GPIO` button/LED HAL, and dual-board `IRQ_HIL_LINK` RPC transport; validate end-to-end on `ms32-sim` and Tang Primer 25K hardware.
- [ ] **C.6 Plasma on ISA v1.1:** `einfo`-based lazy FPU, `prio_raise` critical sections, per-task `usp_lim`, watchdog NMI handler + crash log, `TNEST` prologue + `DF_EN`, `Zhpm` worst-case latency / masked-window statistics.
- [ ] **C.7 Plasma on ISA v1.2/v1.3:** Lazy `Zlp` state, `dspcsr` in `MS32_CTX_PAD`, DMA cache-sync API, `crc32` image verification, 16-region MPU allocator with `PXN`.
- [ ] **C.8 Plasma v2.0 Track:** C-language ISRs on `Shcs`; AMP dual-core Plasma on one FPGA.
