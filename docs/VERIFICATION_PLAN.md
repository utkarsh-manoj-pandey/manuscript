# Manuscript-32 (`MS32`) Industrial Design Verification (DV) Master Plan

**Verification Scope:** Manuscript ISA Specification + Toolchain + Golden ISS + Nucleus RTL Sign-Off + Plasma RTOS Bring-Up

---

## 1. Multi-Tier Verification Architecture

An industrial-grade ISA requires verification across **five orthogonal levels** so no encoding collision, arithmetic corner bug, privilege leak, or hardware/software mismatch can survive:

```text
  Tier 1: Static Schema & Formal Proof (spec/ms32_isa.json + ms32_decoder_sva.svh)
     │
  Tier 2: Directed Architectural Compliance Suite (tests/ — 170+ tests)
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

### Tier 2: Directed Architectural Compliance Matrix
| Test Suite | Covered ISA Area | Key Corner Cases Verified |
| :--- | :--- | :--- |
| `test_isa_encoding.py` | All 146 Instructions & Formats | Bit-slice invariance (`rd=[25:21], rs1=[20:16], rs2=[15:11]`), 100% assemble↔disassemble round-trip, range errors |
| `test_simulator_compliance.py` | `I`, `M`, `B`, `Zfx`, `A`, `F`, `SYS`, `MPU`, `CLIC` | `r0` sink, `/0` & `INT_MIN/-1`, `CLZ`/`CTZ(0)`, `Q15MUL(-32768*-32768)`, 64-bit `ACC` carry, `LR/SC` invalidation on store, `AMO*`, disabled FPU trap, `0x0`/`0xFFFFFFFF` traps, `PRIV` faults, `AUTO_SP_SWAP`, MPU Region-0 priority & `LOCK` rule, nested IRQs, `WFI` fast-forward |
| `test_toolchain_elf_cosim_fuzz.py` | `ELF32`, Gowin `.mi`, `cosim`, `fuzz`, `gdbstub` | Multi-segment ELF32 load/disasm, `#File_format=Hex` `.mi` depth padding, exact `rd_val` mismatch detection in `cosim`, multi-seed fuzzer checksums, GDB RSP `s`/`c`/`p`/`Z0` |
| `test_compliance_hil_triggers.py` | `FCSR`, Triggers, Boot ROM, Dual-Board HIL | IEEE-754 sticky `NV`/`DZ`/`NX`, `tselect`/`tdata1..2` write watchpoint trap, SPI Flash -> ITCM relocation (`fence.i`), 2-board `IRQ_HIL_LINK` ping-pong |
| `test_linker_and_sv_codegen.py` | Multi-Module Linker (`ms32-ld`) & SV RTL | 4-module linked RTOS stack (`crt0.s` + `uart_drv.s` + `sched.s` + `kernel_main.s`), duplicate export error, local label isolation |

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
