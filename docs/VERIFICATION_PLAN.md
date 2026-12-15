# Manuscript-32 (`MS32`) Industrial Design Verification (DV) Master Plan

**Verification Scope:** Manuscript ISA Specification + Toolchain + Golden ISS + Nucleus RTL Sign-Off + Plasma RTOS Bring-Up

---

## 1. Multi-Tier Verification Architecture

An industrial-grade ISA requires verification across **five orthogonal levels** so no encoding collision, arithmetic corner bug, privilege leak, or hardware/software mismatch can survive:

```text
  Tier 1: Static Schema & Formal Proof (spec/ms32_isa.json + ms32_decoder_sva.svh)
     │
  Tier 2: Directed Architectural Compliance Suite (tests/ — 259 tests incl. 84 roadmap allocation guards)
     │
  Tier 3: Constrained-Random Test Generation & Functional Coverage (manuscript fuzz)
     │
  Tier 4: Cycle-by-Cycle RTL Differential Co-Simulation (manuscript cosim)
     │
  Tier 5: Dual-Board Hardware-in-the-Loop (2 x Tang Primer 25K Dock PMOD HIL)
```

---

## 2. Verification Tiers & Sign-Off Criteria

### Tier 1: Static Schema & Formal Decoder Verification
- **Collision Proof (`manuscript/isa.py`):** Exhaustively validates that `(opcode, funct11/funct6/amo_op/subop4)` tuples across all 146 instructions are pairwise disjoint.
- **Sentinel Proofs:** Verifies `0x00000000` and `0xFFFFFFFF` unconditionally decode `illegal_o = 1, valid_o = 0`.
- **SVA Contract Verification (`ms32_decoder_sva.svh`):** Formal properties assert single-write-port mutual exclusion (`!(gpr_we_o && fpr_we_o)`), `r0` write suppression, and zero-state mutation on illegal opcodes.
- **Cross-File Consistency:** Automated test verifies every symbol referenced in `ms32_decoder_ref.sv` is defined in `ms32_isa_pkg.sv`, and `docs/SPECIFICATION.md` matches `generate_reference_manual()` verbatim.
- **Roadmap Allocation Guard (`tests/test_roadmap_allocation.py`):** Proves that every provisional allocation in `spec/roadmap/ms32_allocation_plan.json` (68 encoding slots, 55 CSRs, 20 `EXT_MASK` bits, `EXC_STACK_LIMIT`) is collision-free against the ratified spec; that every primary opcode `0x00`–`0x3F` is classified exactly once (ratified / planned / v2.0-reserved / strategic reserve / sentinel / custom); that sub-opcode values fit their fields; and that every planned mnemonic is specified in `docs/ISA_EVOLUTION_ROADMAP.md`. Once an entry is ratified into `ms32_isa.json` with the same name, the guard accepts it automatically.

### Tier 2: Directed Architectural Compliance Matrix
| Test Suite | Covered ISA Area | Key Corner Cases Verified |
| :--- | :--- | :--- |
| `test_isa_encoding.py` | All 146 Instructions & Formats | Bit-slice invariance (`rd=[25:21], rs1=[20:16], rs2=[15:11]`), 100% assemble↔disassemble round-trip, range errors |
| `test_simulator_compliance.py` | `I`, `M`, `B`, `Zfx`, `A`, `F`, `SYS`, `MPU`, `CLIC` | `r0` sink, `/0` & `INT_MIN/-1`, `CLZ`/`CTZ(0)`, `Q15MUL(-32768*-32768)`, 64-bit `ACC` carry, `LR/SC` invalidation on store, `AMO*`, disabled FPU trap, `0x0`/`0xFFFFFFFF` traps, `PRIV` faults, `AUTO_SP_SWAP`, MPU Region-0 priority & `LOCK` rule, nested IRQs, `WFI` fast-forward |
| `test_toolchain_elf_cosim_fuzz.py` | `ELF32`, Gowin `.mi`, `cosim`, `fuzz`, `gdbstub` | Multi-segment ELF32 load/disasm, `#File_format=Hex` `.mi` depth padding, exact `rd_val` mismatch detection in `cosim`, multi-seed fuzzer checksums, GDB RSP `s`/`c`/`p`/`Z0` |
| `test_compliance_hil_triggers.py` | `FCSR`, Triggers, Boot ROM, Dual-Board HIL | IEEE-754 sticky `NV`/`DZ`/`NX`, `tselect`/`tdata1..2` write watchpoint trap, SPI Flash -> ITCM relocation (`fence.i`), 2-board `IRQ_HIL_LINK` ping-pong |
| `test_linker_and_sv_codegen.py` | Multi-Module Linker (`ms32-ld`) & SV RTL | 4-module linked RTOS stack (`crt0.s` + `uart_drv.s` + `sched.s` + `kernel_main.s`), duplicate export error, local label isolation |
| `test_push_to_github.py` | Publishing automation | `pytest` gate, git initialisation, remote handling, `--dry-run` |
| `test_roadmap_allocation.py` | ISA evolution plan (`MS32-RM-001`) | Opcode/sub-opcode/CSR/`EXT_MASK`/ECAUSE collision freedom, opcode classification completeness, field widths, documented-mnemonic traceability |

### Tier 3: Constrained-Random Test Generation (CRTG) Sign-Off Targets
- **Tool:** `python3 -m manuscript fuzz --seed <N> --count <K>`
- **Targets for Nucleus RTL Sign-Off:**
  - `100%` mandatory instruction mnemonic coverage (`124/124` non-FPU, `146/146` with FPU).
  - `100%` GPR register read/write port toggling (`r0`–`r31`).
  - Back-to-back RAW forwarding hazards, load-use interlocks, branch taken/not-taken sequences, and atomic reservation collisions.
  - Zero divergence across `100+` random seeds (`50,000+` retired instructions).

### Tier 4: Differential Co-Simulation (`manuscript cosim`)
- Nucleus Verilator/Icarus testbenches dump `rtl.jsonl` on every instruction retirement/trap.
- `manuscript cosim golden.jsonl rtl.jsonl` enforces **zero divergence** across `pc`, `word`, `rd`, `rd_val`, `mem_op`, `mem_addr`, `mem_val`, `trap`, `trap_cause`, and `trap_tval`.

### Tier 5: Physical 2-Board Tang Primer 25K HIL Sign-Off
- Run `boot_rom_xip.s`, `rtos_preempt_demo.s`, `dsp_fir_demo.s`, and `dual_board_hil_pingpong.s` on **live silicon (`2 × Tang Primer 25K Dock`)** over USB-C UART + PMOD HIL link, confirming identical UART pass signatures and deterministic IRQ latency on an external logic probe / Board #2 timing monitor.

---

## 3. Verification of Planned ISA Extensions (`v1.0.1` → `v2.0`)

The full criteria are in [`ISA_EVOLUTION_ROADMAP.md`](ISA_EVOLUTION_ROADMAP.md) §17. Each tier extends as follows when an extension moves from *Draft* to *Frozen*:

| Tier | Addition per Extension |
| :--- | :--- |
| **Tier 1** | Encodings moved into `ms32_isa.json`; the allocation guard keeps passing; new SVA properties (`P_RB_POSLEN`, `P_LP_NO_GPR_WE`, `P_CMO_RSVD`, `P_R4_RM`, `P_LDX_RSVD`, `P_SYS_SUBOP`, `P_EXT_GATE`, `P_SLICE_INVARIANT`, …) proven on the regenerated decoder |
| **Tier 2** | ≥ 1 directed test per instruction plus every corner case in its RFC. Release minimums: v1.0.1 = 16, v1.1 = 90, v1.2 = 140, v1.3 = 120. Arithmetic oracles: exact rationals for `Zfma`/`Zfhmin`, `zlib` for `Zcrc`, FIPS-197/180-4 vectors for `Zkn`, exhaustive lane tables for `Zdsp` |
| **Tier 3** | Fuzzer constrained by `--march`; new templates: hardware-loop nests with interrupts at `LP_END`, NMI/IRQ storms during trap prologues (`TNEST`), stack-limit boundaries, FMA special values, CMO sequences. 100% mnemonic coverage of every new extension |
| **Tier 4** | Commit-log schema v2 (`csr_w`, `frd`/`frd_val`, `lp_back`, `nmi`); zero divergence on ≥ 100 seeds per extension; tail-chaining on/off equivalence |
| **Tier 5** | Board #1 becomes test equipment for Board #0: cycle-accurate NMI/IRQ injection over PMOD, `Ztrace` capture over `HIL_LINK`, and external interrupt-latency measurement that must agree with `Zhpm` high-water marks within ±2 cycles |

**Backward-compatibility gate (`INV-6`):** the complete v1.0 directed suite must pass **unchanged** on every golden-model build with every v1.x extension enabled. No v1.0 test may be edited to accommodate a new extension.

