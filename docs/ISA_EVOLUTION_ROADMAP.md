# Manuscript-32 (`MS32`) ISA Evolution Roadmap & Extension Engineering Specification

| Field | Value |
| :--- | :--- |
| **Document ID** | `MS32-RM-001` |
| **Document Revision** | `0.9` (Draft for Architecture Review) |
| **Date** | 2026-12-15 |
| **Applies To** | Manuscript-32 ISA `v1.0.0` (`ISA_ID = 0x4D530100`, 146 instructions, 58 CSRs, 12 exceptions) |
| **Covers** | `v1.0.1` (errata) → `v1.1` → `v1.2` → `v1.3` (additive) → `v2.0` (major) |
| **Status of Contents** | **Proposed.** Nothing in this document is ratified. `spec/ms32_isa.json` and `docs/SPECIFICATION.md` remain the only normative definition of MS32 until an item is moved into them via the process in §5. |
| **Downstream Consumers** | Nucleus CPU SoC (`/home/utkarsh/nucleus`), Plasma RTOS (`/home/utkarsh/plasma`), Manuscript toolchain (`manuscript/`) |
| **Machine-Readable Companion** | [`spec/roadmap/ms32_allocation_plan.json`](../spec/roadmap/ms32_allocation_plan.json), collision-checked by [`tests/test_roadmap_allocation.py`](../tests/test_roadmap_allocation.py) |

### Revision History

| Rev | Date | Change |
| :--- | :--- | :--- |
| `0.9` | 2026-12-15 | First complete draft. Baseline gap analysis, governance process, v1.0.1 errata, encoding allocation plan, v1.1–v1.3 extension specifications, v2.0 major-change analysis, toolchain/RTL/RTOS impact, verification sign-off, risk register. |

---

## Table of Contents

1. [Purpose, Scope & Normative Language](#1-purpose-scope--normative-language)
2. [Baseline Assessment of MS32 v1.0.0](#2-baseline-assessment-of-ms32-v100)
3. [Architectural Invariants Every Change Must Preserve](#3-architectural-invariants-every-change-must-preserve)
4. [Release Train Overview](#4-release-train-overview)
5. [Governance: The Regular-Update Process](#5-governance-the-regular-update-process)
6. [v1.0.1 — Normative Clarifications & Errata (No New Encodings)](#6-v101--normative-clarifications--errata-no-new-encodings)
7. [Encoding-Space Allocation Plan (All Releases)](#7-encoding-space-allocation-plan-all-releases)
8. [v1.1 "RTOS & Functional Safety" Extensions](#8-v11-rtos--functional-safety-extensions)
9. [v1.2 "DSP & Numerics" Extensions](#9-v12-dsp--numerics-extensions)
10. [v1.3 "Memory System, Security, Reliability & Debug" Extensions](#10-v13-memory-system-security-reliability--debug-extensions)
11. [v2.0 — Major (Breaking or Structural) Updates](#11-v20--major-breaking-or-structural-updates)
12. [Rejected & Deferred Proposals (With Rationale)](#12-rejected--deferred-proposals-with-rationale)
13. [Compliance Profiles 2027–2028](#13-compliance-profiles-20272028)
14. [Toolchain Impact Matrix](#14-toolchain-impact-matrix)
15. [Nucleus RTL Impact & GW5A-LV25 Resource Budget](#15-nucleus-rtl-impact--gw5a-lv25-resource-budget)
16. [Plasma RTOS Impact & ABI Evolution](#16-plasma-rtos-impact--abi-evolution)
17. [Verification & Sign-Off Criteria Per Release](#17-verification--sign-off-criteria-per-release)
18. [Risk Register](#18-risk-register)
19. [Appendix A — Worked Encoding Examples](#appendix-a--worked-encoding-examples)
20. [Appendix B — Extension RFC Template](#appendix-b--extension-rfc-template)
21. [Appendix C — Glossary](#appendix-c--glossary)

---

## 1. Purpose, Scope & Normative Language

### 1.1 Purpose
This document is the engineering plan for evolving the Manuscript-32 instruction set architecture beyond `v1.0.0`. For every proposed change it specifies:

1. **Motivation:** the concrete workload, RTOS mechanism, or verification gap the change addresses.
2. **Exact encoding:** bit-level layout, sub-opcode values, and proof that it does not collide with any ratified encoding.
3. **Formal semantics:** pseudocode in the same notation as `docs/SPECIFICATION.md` (`GPR[rd] <- ...; PC <- PC + 4`).
4. **Exceptions & corner cases:** every trap the instruction can raise and every boundary condition.
5. **Hardware cost:** pre-synthesis estimate on the reference Nucleus 5-stage core (Gowin `GW5A-LV25`).
6. **Software impact:** what changes in the toolchain, in the Plasma RTOS, and in the EABI.
7. **Verification:** directed tests, coverage points, formal properties, and cosim requirements needed to sign it off.

### 1.2 Two Kinds of Updates

| Kind | Definition | Version Effect | Compatibility Guarantee |
| :--- | :--- | :--- | :--- |
| **Regular update** | Errata, clarifications, new *optional* extensions that use only reserved encodings, CSRs, `EXT_MASK` bits, or reserved CSR fields. | `PATCH` (errata) or `MINOR` (new extensions) | Every `v1.0.0` binary runs unchanged and produces identical architectural results on a `v1.x` core. |
| **Major update** | Changes the trap model, the ABI frame, an existing encoding, or an architectural invariant (§3), or adds an execution model (SMP, security states). | `MAJOR` | Binary compatibility is preserved where stated; otherwise a documented migration path, toolchain dual-target support, and an ELF `e_flags` guard are mandatory. |

### 1.3 Normative Language
**MUST**, **MUST NOT**, **SHOULD**, **MAY** follow RFC 2119 semantics. **WARL** = Write Any, Read Legal. **WPRI** = Write Preserve, Read Ignore (software must preserve on write and must not depend on the value). **Reserved** = encodings that MUST raise `EXC_ILLEGAL_INSTR` on any compliant `v1.x` core until allocated.

### 1.4 Out of Scope
- Microarchitecture of Nucleus beyond the cost/placement analysis required to judge feasibility (owned by `/home/utkarsh/nucleus`).
- Plasma kernel design beyond the ISA/ABI contact surface (owned by `/home/utkarsh/plasma`).
- A 64-bit variant (`MS64`). Explicitly a non-goal for the 2027–2028 horizon (§12).

---

## 2. Baseline Assessment of MS32 v1.0.0

### 2.1 Inventory (Measured From `spec/ms32_isa.json`)

| Item | v1.0.0 Value |
| :--- | :--- |
| Instructions | **146** (`I` 43, `M` 8, `A` 11, `B` 28, `Zfx` 20, `SYS` 14, `F` 22) |
| CSRs | **58** |
| Synchronous exceptions | **12** (codes `0`–`11`) |
| Interrupt lines | **32** (`IRQ0`–`IRQ7` fixed, `IRQ8`–`IRQ31` external) |
| Instruction formats | **10** (`R`, `SH`, `I`, `S`, `B`, `U`, `J`, `CSR`, `SYS`, `SYS_IMM`) |
| `EXT_MASK` bits used | **7** of 32 (bits `0`–`6`) |

### 2.2 Primary-Opcode Utilisation (`instr[31:26]`, 64 Slots)

| Category | Opcodes | Count |
| :--- | :--- | :---: |
| Allocated to instructions | `0x01`–`0x05`, `0x07`–`0x14`, `0x18`–`0x1A`, `0x20`–`0x28`, `0x2C`–`0x32` | **38** |
| Permanent illegal sentinels | `0x00` (`0x00000000`), `0x3F` (`0xFFFFFFFF`) | **2** |
| Reserved for custom accelerators (`CUST0`–`CUST2`) | `0x3C`, `0x3D`, `0x3E` | **3** |
| **Unallocated (available to the standard)** | `0x06`, `0x15`–`0x17`, `0x1B`–`0x1F`, `0x29`–`0x2B`, `0x33`–`0x3B` | **21** |

**Observation:** I-format instructions (loads, stores, branches, ALU-immediates) each consume a whole primary opcode because their 16-bit immediate uses every remaining bit. This buys large immediates (±32 KB offsets, ±128 KB branches) at the price of opcode space. 21 free slots are enough for the full v1.x + v2.0 plan in this document **without** re-encoding (§11.8). Every new primary opcode is therefore treated as a scarce resource and needs Architecture Review Board (ARB) approval (§5.4).

### 2.3 Sub-Opcode Headroom Inside Allocated Opcodes

| Opcode | Group | Sub-Field | Used Values | Free Values |
| :---: | :--- | :--- | :--- | :--- |
| `0x01` | `I` register ALU | `funct11` | `0x000`–`0x00E` | `0x00F`–`0x7FF` (2,033) |
| `0x02` | `M` | `funct11` | `0x000`–`0x007` | 2,040 |
| `0x03` | `B` | `funct11` | `0x000`–`0x007`, `0x010`–`0x01C` | 2,027 |
| `0x04` | `Zfx` | `funct11` | `0x000`–`0x00A`, `0x010`–`0x018` | 2,028 |
| `0x05` | Shift/bit-imm | `funct6` | `0x00`–`0x07`, `0x10`–`0x11` | 54 |
| `0x28` | `A` | `amo_op` (`funct11[10:2]`) | `0x00`–`0x0A` | 501 |
| `0x2C` | CSR | `subop4` | `0x0`–`0x2`, `0x4`–`0x6` | `0x3`, `0x7`–`0xF` (10) |
| `0x2D` | SYS | `subop4` | `0x0`–`0x4`, `0xF` | `0x5`–`0xE` (10) |
| `0x32` | `F` | `funct11` | `0x000`–`0x009`, `0x010`–`0x019` | 2,028 |

R-format groups have practically unlimited sub-opcode space. The constrained resources are **primary opcodes** (21 free), **SYS `subop4`** (10 free), and **`funct6`** (54 free).

### 2.4 Strengths To Preserve
1. Fixed-width, zero-mux register slices give a decoder with no register-address multiplexing.
2. Strict `2R1W` lets the GPR file sit in one Gowin distributed S-SRAM bank with no write-port replication.
3. Deterministic latencies: every v1.0 instruction has a fixed, data-independent cycle count (division is a constant 32 cycles).
4. Hardware `AUTO_SP_SWAP` with a 144-byte context frame.
5. Base+limit MPU at 256-byte granularity with `LOCK`.
6. A single JSON source of truth that generates SV, SVA, C headers and the manual.

### 2.5 Gap Analysis

Each gap has an ID that later sections refer to.

| Gap ID | Area | Gap in v1.0.0 | Consequence | Addressed By |
| :---: | :--- | :--- | :--- | :--- |
| `G-01` | Spec precision | Wake-up conditions of `WFI` when `PSW.IE = 0` are not stated normatively | Plasma's race-free idle sequence depends on behaviour the spec doesn't guarantee | `C-01` (§6) |
| `G-02` | Spec precision | Interruptibility of 32-cycle `div`/`rem` and 12-cycle `fdiv`/`fsqrt` not stated | Worst-case interrupt latency cannot be computed from the spec alone | `C-02` |
| `G-03` | Spec precision | Reserved CSR fields not classified WPRI/WARL | Future fields (`v1.1+`) could break v1.0 software that writes garbage into them | `C-03` |
| `G-04` | Spec precision | No statement of which instructions have data-independent timing | Crypto/security code cannot rely on constant time | `C-04` |
| `G-05` | Spec precision | `LR`/`SC` forward-progress guarantee is advisory only | Lock-free algorithms cannot be proven live | `C-05` |
| `G-06` | Code generation | No conditional-select / branchless conditional zeroing | Compilers must branch, which costs WCET variance and code size | `Zcond` (§8.1) |
| `G-07` | Code generation | Array addressing needs `slli` + `add` | Two instructions in every indexed access | `Zadr` (§8.2), `Zldx` (§9.3) |
| `G-08` | Bitfields | Bitfield **insert** missing (extract exists) | Read-modify-write of MMIO/CSR fields takes 4–5 instructions | `Zbf` (§8.3) |
| `G-09` | Synchronisation | No low-power wait-for-event; spinlocks burn power | Dual-board and DMA wait loops waste energy and bus bandwidth | `Zwfe` (§8.4) |
| `G-10` | Safety | No NMI; no defined behaviour for a fault inside a trap prologue (double fault) | A watchdog cannot preempt a hung kernel; a fault before `EPC` is saved silently destroys trap state | `Snmi` (§8.5) |
| `G-11` | Safety | Stack overflow only detectable via MPU guard regions (costs a region per task) | Kernel stack overflow is undetectable when `KMPU_EN = 0` | `Sstk` (§8.6) |
| `G-12` | Interrupts | Critical-section entry needs `csrr`/`andi`/`ori`/`csrw` on `PSW`; no edge/level config; jump-slot vectoring only | Longer critical sections; external edge IRQs can be lost | `Sirq2` (§8.7) |
| `G-13` | Observability | Only `cycle`/`instret`; no stall, latency or masking measurement | RTOS timing certification evidence (max IRQ latency, max masked window) must be inferred | `Zhpm` (§8.8) |
| `G-14` | Illegal-instruction triage | `EXC_ILLEGAL_INSTR` covers 5 unrelated causes | The lazy-FPU handler must re-decode the opcode, and that breaks as FP opcodes are added | `einfo` CSR (§8.7.6) |
| `G-15` | DSP | No sticky saturation flag, rounding shifts, 8-bit SIMD, or accumulator rounding readout | Fixed-point FIR/IIR/FFT kernels need extra instructions per sample | `Zdsp` (§9.1) |
| `G-16` | DSP | Loop overhead (`addi` + `bne` + taken-branch penalty, 2–3 cycles per iteration) | FIR inner loop is ~40% overhead at 4 taps per iteration | `Zlp` (§9.2) |
| `G-17` | FP | No fused multiply-add, no half-precision conversion | Control/filter code loses accuracy and throughput; sensor fp16 data needs software conversion | `Zfma` (§9.4), `Zfhmin` (§9.5) |
| `G-18` | Memory system | Only `fence.i`; no cache clean/invalidate/prefetch | Once Nucleus has caches, DMA buffers and XIP Flash code cannot be managed | `Zcbo` (§10.1) |
| `G-19` | Integrity | CRC (used by `MS32X` header and HIL frames) is software-only | Boot-image verification of 1 MB costs ~10 M cycles in software | `Zcrc` (§10.2) |
| `G-20` | Security | No AES/SHA assist | Secure boot and authenticated HIL frames are slow and not constant-time | `Zkn` (§10.3) |
| `G-21` | MPU | Fixed 8 regions; no privileged-execute-never; no device attribute outside `0xF000_0000` | Kernel can execute user-writable memory; region pressure for multi-task IPC | `Smpu2` (§10.4) |
| `G-22` | Reliability | No ECC/parity error architecture or fault injection | No path to IEC 61508 / ISO 26262 diagnostic-coverage claims | `Sras` (§10.5) |
| `G-23` | Debug | 4 address-match triggers only; no external debug transport; no trace | Silicon bring-up relies on the UART; no non-intrusive tracing | `Sdbg2` (§10.6), `Ztrace` (§10.7) |
| `G-24` | Toolchain | ELF `e_flags` unused; no record of which extensions an object needs | A linker can silently combine objects built for different profiles | §5.6, §14 |
| `G-25` | Interrupt latency | ISRs must be assembly wrappers (save caller-saved regs manually) | C ISRs pay a software prologue; latency is software-dependent | `Shcs` (§11.1, v2.0) |
| `G-26` | Scalability | Single-hart only; memory model informal | Dual-board AMP works; SMP on one FPGA cannot be specified | `Smp` (§11.4, v2.0) |

---

## 3. Architectural Invariants Every Change Must Preserve

Every proposal in this document is checked against these invariants. A proposal that violates one is automatically a **major** (`v2.0`) change and needs an explicit invariant-waiver section in its RFC (§Appendix B).

| ID | Invariant | Rationale | Check Method |
| :---: | :--- | :--- | :--- |
| `INV-1` | Every instruction is exactly 32 bits and 4-byte aligned. | No fetch aligner; deterministic fetch; `EXC_INSTR_MISALIGN` is trivial. | Schema: every format totals 32 bits. |
| `INV-2` | `opcode=[31:26]`, `rd=[25:21]`, `rs1=[20:16]`, `rs2=[15:11]` whenever those operands exist. **No new instruction may source a GPR from any other bit range or write a GPR addressed by any other bit range.** | Zero-mux register-file addressing. | `isa.py` format validator + SVA property `P_SLICE_INVARIANT`. |
| `INV-3` | At most 2 GPR reads and 1 GPR write per instruction. | Single distributed-RAM GPR bank (Gowin S-SRAM, no LVT/replication). | Schema field `gpr_reads ≤ 2`, `gpr_writes ≤ 1`. |
| `INV-4` | `0x00000000` and `0xFFFFFFFF` are illegal forever; opcodes `0x00` and `0x3F` are never allocated. | Fail-safe on zeroed RAM / erased Flash. | Existing sentinel SVA. |
| `INV-5` | Every instruction has a fixed latency that does not depend on operand data. | WCET analysis and constant-time security. | Schema `latency_cycles` scalar; timing directed tests. |
| `INV-6` | A `v1.x` core executes every `v1.0` binary with identical architectural results. | Customer binary compatibility. | v1.0 compliance suite re-run unchanged on every v1.x golden model. |
| `INV-7` | Reserved encodings and reserved CSR addresses trap (`EXC_ILLEGAL_INSTR`). | Forward compatibility and early bug detection. | Exhaustive decode sweep in `test_isa_encoding.py`. |

> **Note on FP registers:** `INV-3` applies to the **GPR** file. The FP register file is a separate structure; a 3-read FPR access (needed by FMA, §9.4) is allowed but must be costed (FPR bank replication).

---

## 4. Release Train Overview

| Release | Theme | Kind | Contents | Target Freeze | Entry Gate | Exit Gate |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`v1.0.1`** | Errata & precision | Regular (`PATCH`) | `C-01`–`C-16` normative clarifications, registries, `e_flags` | 2027-Q1 | This RFC accepted | Spec + golden model + tests updated; `ISA_ID = 0x4D530101` |
| **`v1.1`** | RTOS & functional safety | Regular (`MINOR`) | `Zcond`, `Zadr`, `Zbf`, `Zwfe`, `Snmi`, `Sstk`, `Sirq2`, `Zhpm` | 2027-Q2 | Nucleus B.2 pipeline running v1.0 cosim | 100% directed + fuzz coverage of new encodings; Plasma port uses `Sirq2`/`Sstk`/`Snmi` |
| **`v1.2`** | DSP & numerics | Regular (`MINOR`) | `Zdsp`, `Zlp`, `Zldx`, `Zfma`, `Zfhmin` | 2027-Q3 | v1.1 ratified; DSP benchmark baseline captured on v1.0 | Benchmarks show ≥ the gains claimed in §9 on the golden model |
| **`v1.3`** | Memory system, security, reliability, debug | Regular (`MINOR`) | `Zcbo`, `Zcrc`, `Zkn`, `Smpu2`, `Sras`, `Sdbg2`, `Ztrace` | 2027-Q4 | Nucleus caches + SDRAM controller designed | OpenOCD transport bring-up; trace decode round-trip |
| **`v2.0`** | Structural | **Major** | `Shcs`, `Zcmp`, `Zpi`, `Smp`, `Ssec`, `Zvx` (evaluate), document split | 2028 | Silicon data from 2 × Tang Primer 25K running v1.x | Migration guide, dual-target toolchain, v1.x binaries run unmodified in compatibility mode |

Dates are **targets** tied to the gates, not commitments. A release slips if its entry gate is not met.

**Instruction/CSR growth (planned):**

| Release | New Instructions | Cumulative | New CSRs | Cumulative | New `EXT_MASK` Bits |
| :--- | :---: | :---: | :---: | :---: | :---: |
| v1.0.0 | — | 146 | — | 58 | 7 |
| v1.0.1 | 0 | 146 | 0 | 58 | 0 |
| v1.1 | 11 | 157 | 39 | 97 | 8 |
| v1.2 | 38 | 195 | 7 | 104 | 5 |
| v1.3 | 24 | 219 | 9 | 113 | 7 |
| **Total v1.x** | **73** | **219** | **55** | **113** | **20** (bits `7`–`26`) |

(Instruction counts include `flwx` under `Zldx` when `F` is present. Each AES instruction is counted once, even though its `bs` byte-select field occupies 4 sub-opcode slots.)

---

## 5. Governance: The Regular-Update Process

An industrial ISA does not change by editing a JSON file. This section defines the process. A one-person project should still follow it, because the artifacts it produces (RFCs, registries, compliance evidence) are what make the ISA auditable later.

### 5.1 Version Numbering & `ISA_ID`

`ISA_ID` layout (v1.0.0 defines `[31:16] = 0x4D53`, `[15:8] = MAJOR_MINOR`, `[7:0] = PATCH`). The `MAJOR_MINOR` byte is redefined in v1.0.1 as two nibbles:

| Bits | Field | v1.0.0 | v1.0.1 | v1.1.0 | v1.2.0 | v1.3.0 | v2.0.0 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `[31:16]` | `VENDOR_ARCH` | `0x4D53` | `0x4D53` | `0x4D53` | `0x4D53` | `0x4D53` | `0x4D53` |
| `[15:12]` | `MAJOR` | `0x0` | `0x0` | `0x0` | `0x0` | `0x0` | `0x2` |
| `[11:8]` | `MINOR` | `0x1` | `0x1` | `0x1` | `0x1` | `0x1` | `0x0` |
| `[7:0]` | `PATCH` | `0x00` | `0x01` | `0x10` | `0x20` | `0x30` | `0x00` |

> **Compatibility constraint:** v1.0.0 shipped `MAJOR_MINOR = 0x01`. Reinterpreting that byte as `{MAJOR, MINOR}` would turn `0x01` into "v0.1". To avoid breaking anything that already decodes `ISA_ID`, the v1.x line keeps `[15:8] = 0x01` and encodes the minor release in `PATCH[7:4]` and the patch level in `PATCH[3:0]`. So `0x4D530110` is v1.1.0, `0x4D530121` is v1.2.1, and so on. v2.0 switches to the clean `{MAJOR, MINOR}` nibble layout (`0x4D532000`). Software MUST use `EXT_MASK`, not `ISA_ID`, to detect features; `ISA_ID` is for diagnostics and logs only.

### 5.2 Extension Lifecycle

```text
  Proposal ──► Draft ──► Frozen ──► Ratified ──► (Deprecated) ──► (Retired)
     │          │          │           │               │
     │          │          │           │               └─ encoding stays reserved forever
     │          │          │           └─ in ms32_isa.json, EXT_MASK bit fixed, compliance tests mandatory
     │          │          └─ encoding + semantics locked; only errata; golden model + tests complete
     │          └─ RFC accepted; encodings provisionally allocated in spec/roadmap/ms32_allocation_plan.json
     └─ RFC submitted (Appendix B)
```

| State | Encoding Stability | May Ship In Silicon? | Toolchain Flag |
| :--- | :--- | :---: | :--- |
| Draft | May change | No | `--march=...+x<ext>` (experimental prefix) |
| Frozen | Will not change except errata | Prototype FPGA only | `--march=...+<ext>` with warning |
| Ratified | Permanent | Yes | `--march=...+<ext>` |
| Deprecated | Permanent, discouraged | Yes (legacy) | Warning on use |

### 5.3 Spec Change Control (Per Change)

1. **RFC** written with the Appendix B template, numbered `MS32-RFC-NNNN`.
2. **Allocation**: encodings, CSR addresses, `EXT_MASK` bit, ECAUSE codes added to `spec/roadmap/ms32_allocation_plan.json`. `pytest` proves no collisions (`tests/test_roadmap_allocation.py`).
3. **Golden model first**: implement in `manuscript/simulator.py` before any RTL. The golden model defines the behaviour.
4. **Toolchain**: assembler, disassembler, fuzzer constraints, codegen (SV package, reference decoder, SVA, C headers, intrinsics), gdbstub register XML.
5. **Tests**: directed compliance tests (one per instruction minimum plus every corner case listed in the RFC), fuzzer coverage bins, decode-sweep update.
6. **Ratify**: move entries into `spec/ms32_isa.json` with `"since": "1.x.0"`, regenerate `docs/SPECIFICATION.md` with `manuscript gen-docs`, bump `ISA_ID`.
7. **Downstream**: Nucleus RTL + cosim zero-divergence; Plasma HAL regenerated with `gen-headers`.

### 5.4 Architecture Review Board (ARB) Rules
- A new **primary opcode** needs written justification of why no sub-opcode slot in an existing group works.
- A new **`EXT_MASK` bit** needs a profile that will use it (§13). No orphan extensions.
- A proposal that breaks an invariant (§3) can only target `MAJOR`.
- Every ratified item needs a named owner for errata.

### 5.5 Registries (Single Source of Truth, Added in v1.0.1)

| Registry | Location | Contents |
| :--- | :--- | :--- |
| Primary opcode registry | `spec/ms32_isa.json` + `spec/roadmap/ms32_allocation_plan.json` | `0x00`–`0x3F` status: allocated / planned / reserved / custom / sentinel |
| Sub-opcode registry | same | Per-group `funct11`/`funct6`/`subop4`/`amo_op` usage |
| CSR address registry | same | `0x000`–`0xFFF` allocation, privilege, access, `since` |
| `EXT_MASK` bit registry | same | Bit → extension → `requires` dependencies |
| ECAUSE / NCAUSE registry | same | Exception codes, NMI codes, `einfo` sub-causes |
| ELF registry | `docs/SPECIFICATION.md` §11 | `R_MS32_*` relocation numbers, `e_flags` layout, section types |

### 5.6 ELF Binary Compatibility Guard (Added in v1.0.1)

`e_flags` (currently written as `0`) is defined as:

| Bits | Field | Meaning |
| :---: | :--- | :--- |
| `[27:0]` | `EXT_USED` | Bitwise OR of `EXT_MASK` bits for every extension the object's code uses |
| `[31:28]` | `ISA_MAJOR` | `1` for v1.x objects, `2` for v2.x objects; `0` = legacy v1.0 object (treated as `1` with `EXT_USED = 0x3F`) |

Linker rules (`ms32-ld`):
1. Output `EXT_USED` = OR of all inputs.
2. **Error** if output `EXT_USED` contains a bit absent from the `--march` target profile.
3. **Error** if inputs mix `ISA_MAJOR = 1` and `ISA_MAJOR = 2` unless `--allow-mixed-major` is given (v2 compatibility mode, §11).
4. The loader (`manuscript sim`, Plasma's ELF loader, Stage-1 boot ROM) **MUST** refuse an image whose `EXT_USED & ~EXT_MASK != 0` and report the missing extensions by name.

An additional `.ms32.attributes` section (`SHT_LOPROC + 3`) carries the exact `-march` string and the minimum `ISA_ID`, so minor-version requirements can be checked by name.

### 5.7 Deprecation Policy
- Ratified encodings are **never reused**. A retired extension's encodings remain reserved permanently.
- Deprecation is announced at least **two minor releases** before an encoding may be removed from a *profile* (it is never removed from the encoding space).
- The assembler keeps accepting deprecated mnemonics behind `--allow-deprecated` for at least one major release.

### 5.8 Errata Process
- Errata ID format `MS32-E-YYYY-NNN`. Each erratum states: affected versions, symptom, root cause, normative fix, test that now covers it.
- Errata that change architectural behaviour bump `PATCH`. Purely editorial fixes don't change `ISA_ID`.
- Errata are listed in a new `docs/ERRATA.md` (created with v1.0.1) and mirrored into the reference manual's change log.

### 5.9 Release Checklist (Every Release)

| # | Item | Evidence |
| :---: | :--- | :--- |
| 1 | Allocation plan collision-free | `pytest tests/test_roadmap_allocation.py` |
| 2 | Spec JSON validated, 0 encoding collisions | `python3 -m manuscript info` |
| 3 | Reference manual regenerated and in sync | `test_toolchain_elf_cosim_fuzz.py::doc sync` |
| 4 | v1.0 compliance suite passes unchanged (`INV-6`) | Full `pytest` |
| 5 | New directed tests: ≥ 1 per instruction plus every corner case in its RFC | Test report |
| 6 | Fuzzer coverage: 100% of new mnemonics, all new trap causes hit | `manuscript fuzz --coverage` report |
| 7 | Codegen artifacts regenerated (SV pkg, decoder, SVA, C headers) | `gen-headers` diff reviewed |
| 8 | Formal decoder properties pass for new encodings | SymbiYosys log (Nucleus) |
| 9 | Nucleus cosim: zero divergence on ≥ 100 seeds per new extension | `manuscript cosim` reports |
| 10 | Plasma HAL rebuilt; kernel tests pass on `ms32-sim` | Plasma CI |
| 11 | `ISA_ID` bumped, `ERRATA.md`/change log updated, git tag `ms32-v1.x.y` | Release notes |

---

## 6. v1.0.1 — Normative Clarifications & Errata (No New Encodings)

v1.0.1 adds **no instructions and no CSRs**. It turns behaviour that is implemented, implied or ambiguous into normative text, and reserves the fields that later releases need. Each item lists the problem, the normative resolution, and the artifacts it touches.

| ID | Topic | Normative Resolution | Artifacts |
| :---: | :--- | :--- | :--- |
| `C-01` | **`WFI` wake-up** | `WFI` completes (retires and continues at `PC + 4`) as soon as any interrupt is pending in `IRQ_PEND & IRQ_EN` with priority `> PSW.PRIO_THRESH`, **regardless of `PSW.IE`**. If `PSW.IE = 1` the interrupt is then taken with `EPC = PC + 4`; if `PSW.IE = 0` execution simply continues. `WFI` MAY also complete spuriously (software must re-check its condition in a loop). If no interrupt can ever become pending, the core stays asleep (a debug halt request still wakes it). This makes the idle sequence `csrci psw, IE; <check run-queue>; wfi; csrsi psw, IE` race-free. The golden model's wake rule (`_highest_pending_irq()` ignores `IE`) already matches; a directed test is added. | Spec §6.1/§7, sim test, Plasma idle |
| `C-02` | **Interruptible long-latency instructions** | `div`, `divu`, `rem`, `remu`, `fdiv.s`, `fsqrt.s` MAY be abandoned when an interrupt is accepted; `EPC` then points at the abandoned instruction, which re-executes from scratch after `ERET` (it has no side effects until writeback). AMOs and `sc.w` are **never** abandoned after their memory write. Architectural worst-case interrupt latency on the reference core is therefore `L_irq ≤ 3 (AMO) + 4 (trap entry) = 7 cycles` from the interrupt becoming eligible to the first handler instruction entering `IF`, plus bus wait states for MMIO. | Spec §12 WCET table, Nucleus divider design |
| `C-03` | **Reserved CSR fields** | Every unnamed field of every ratified CSR is **WPRI**. Specifically: `PSW[7:6]`, `PSW[31:12]`, `ECAUSE[30:16]`, `MPU_CFG[15:12]`, `MPU_CFG[31:17]`, `MPU_BASEi[7]`, `MPU_LIMITi[7:0]`, `TDATA1[11:3]`, `TDATA1[27:13]`, `VTBASE.MODE` values `2` and `3` (WARL: writing a reserved mode leaves `MODE` unchanged). The generated `ms32_csr.h` macros (`MPU_MAKE_BASE`, `MPU_MAKE_LIMIT`) MUST clear reserved bits. This reserves the exact fields that `Snmi`, `Zlp`, `Smpu2`, `Sdbg2` and `Sirq2` need. | Spec §6.5, codegen C macros |
| `C-04` | **Data-independent timing guarantee** | Every v1.0 instruction except loads/stores to non-TCM memory has latency independent of operand **values** (memory latency depends on address, not data). Code that must be constant-time MUST avoid secret-dependent addresses and branches; the ISA guarantees the rest. All future arithmetic instructions inherit this requirement (`INV-5`). | Spec §12 |
| `C-05` | **`LR`/`SC` forward-progress** | A *constrained* `LR`/`SC` loop is guaranteed to eventually succeed when: (a) the loop between `lr.w` and `sc.w` has at most **16 instructions**, (b) those are only base-`I` ALU instructions and forward branches (no loads, stores, `fence`, `SYSCALL`, CSR access), (c) the loop retries on failure, (d) no other agent writes the reservation granule infinitely often. The reservation granule is **4 bytes** on the reference core; implementations MAY use up to 64 bytes and MUST report it in `cache_info[27:24]` (v1.3) as `log2(bytes)`. | Spec §5 |
| `C-06` | **Trap entry when `PRIV = 1` with `AUTO_SP`** | Restate normatively that `AUTO_SP_SWAP` happens **only** on User→Kernel transitions; Kernel→Kernel traps keep `r2` unchanged (already in the hardware sequence; made explicit in the CSR description of `ksp`). | Spec §6.2 |
| `C-07` | **Exception vs interrupt at the same boundary** | If a synchronous exception and an eligible interrupt are both present for the same instruction, the **synchronous exception wins**; the interrupt stays pending and is taken at the first instruction of the handler only if the handler re-enables `IE`. | Spec §6.3 |
| `C-08` | **`csrrs`/`csrrc` with `rs1 = r0` / `uimm5 = 0`** | These MUST NOT write the CSR (no side effects, no RO-write trap). `csrrw`/`csrrwi` with `rd = r0` MUST NOT read the CSR (no read side effects). The golden model already does this; it is now normative so read-clear status CSRs (`ras_status`, v1.3) behave predictably. | Spec §4.6 |
| `C-09` | **CSR access exception order** | Non-existent CSR → `EXC_ILLEGAL_INSTR`; existing Kernel CSR from User → `EXC_PRIV_VIOLATION`; write to RO CSR (when a write is actually performed per `C-08`) → `EXC_ILLEGAL_INSTR`. In that order. | Spec §6.3 |
| `C-10` | **Fixed/reserved instruction fields** | A nonzero value in any field listed under `"fixed"` (e.g. `rs2` of `clz`, `zero10` of `eret`) MUST raise `EXC_ILLEGAL_INSTR`. Decoders MUST NOT ignore them. (Already enforced by `isa.py`; made normative so future extensions can claim these encodings.) | Spec §3, SVA |
| `C-11` | **Self-modifying code & `fence.i` scope** | `fence.i` orders only the executing hart's instruction fetch after its own prior stores. Code written by DMA or another hart requires the writer to complete and the executing hart to run `fence.i` afterwards. | Spec §5 |
| `C-12` | **MMIO access sizes** | Peripheral registers in `MMIO_BASE` are 32-bit; byte/halfword accesses to them produce an implementation-defined value on read and MAY raise `EXC_STORE_FAULT` on write. Drivers MUST use `lw`/`sw`. | Spec §10 |
| `C-13` | **Reset state** | Normative reset values for every CSR in one table (currently scattered): `PSW = 0x00000011` (`PRIV = 1`, `AUTO_SP = 1`, FPU per `EXT_MASK`), `IRQ_EN = 0`, `VTBASE = 0`, `MPU_BASEi.EN = 0`, `TIMECMP = 0xFFFFFFFF_FFFFFFFF`, counters `0`. GPRs other than `r0` are **UNKNOWN** at reset (software MUST NOT assume zero). | Spec §6.4 |
| `C-14` | **ELF `e_flags` & attributes** | Adopt §5.6. Assembler emits `EXT_USED`; linker checks it. | `elf.py`, `linker.py` |
| `C-15` | **Opcode registry statuses** | Publish the §7.1 table in the manual. Mark the 21 unallocated opcodes **Reserved (standard)**, `0x3C`–`0x3E` **Custom**, `0x00`/`0x3F` **Sentinel**. | Spec §3, README |
| `C-16` | **Document split plan** | From v1.1 the reference manual is generated as: Vol. I Unprivileged ISA, Vol. II Privileged ISA, *MS32 Platform Spec* (memory map, peripherals, boot), *MS32-EABI*, *MS32 Debug & Trace Spec*. The ISA must not hard-code peripheral addresses; `UART0`, `GPIO` and the other peripherals move to the Platform Spec unchanged. | `docgen.py` |

**`ISA_ID` after v1.0.1:** `0x4D530101`.

---

## 7. Encoding-Space Allocation Plan (All Releases)

All allocations in this section are machine-checked against `spec/ms32_isa.json` by `tests/test_roadmap_allocation.py` (68 new encoding slots, **0 collisions** at the time of writing).

### 7.1 Primary-Opcode Map After the Full Plan

| Opcode | v1.0.0 | Plan | Release | Notes |
| :---: | :--- | :--- | :---: | :--- |
| `0x00` | Sentinel | Sentinel | — | Never allocated (`INV-4`) |
| `0x01`–`0x05` | `I`/`M`/`B`/`Zfx`/SH groups | + sub-ops (§7.2) | v1.1–v1.3 | |
| **`0x06`** | free | **`RB` format: `bfins`, `fsri`** (`Zbf`) | v1.1 | Needs 2 regs + 10-bit immediate; no existing format fits |
| `0x07`–`0x14` | `movhi` … `lw` | unchanged | — | |
| **`0x15`** | free | **`LDX` format: indexed loads** (`Zldx`) | v1.2 | Adjacent to loads `0x10`–`0x14`: shares the decode tree |
| `0x16`–`0x17` | free | Reserved: post-increment load/store (`Zpi`) | v2.0 | Breaks `INV-2`/`INV-3`, see §11.3 |
| `0x18`–`0x1A` | `sb`/`sh`/`sw` | unchanged | — | |
| **`0x1B`** | free | **`LP` format: zero-overhead loops** (`Zlp`) | v1.2 | |
| `0x1C` | free | Reserved: push/pop multiple (`Zcmp`) | v2.0 | |
| `0x1D` | free | Reserved: `Zcmp` expansion | v2.0 | |
| `0x1E`–`0x1F` | free | Reserved: vector load/store (`Zvx`) | v2.0 (eval) | |
| `0x20`–`0x28` | branches, `jal`, `jalr`, `A` | unchanged | — | |
| **`0x29`** | free | **`CMO` format: cache-block ops & prefetch** (`Zcbo`) | v1.3 | |
| `0x2A` | free | Reserved: security-state gateway (`Ssec`) | v2.0 | |
| `0x2B` | free | Reserved: multi-hart control (`Smp`) | v2.0 | |
| `0x2C`–`0x32` | CSR, SYS, `syscall`, `break`, `F` | + sub-ops (§7.2) | v1.1–v1.2 | |
| **`0x33`** | free | **`R4` format: fused multiply-add** (`Zfma`) | v1.2 | Only format with 3 FPR sources |
| `0x34`–`0x37` | free | Reserved: vector arithmetic (`Zvx`) | v2.0 (eval) | |
| `0x38`–`0x3B` | free | **Unallocated strategic reserve** | — | Needs ARB approval; held back for needs not foreseen here |
| `0x3C`–`0x3E` | Custom | Custom (`CUST0`–`CUST2`) | — | Never allocated by the standard |
| `0x3F` | Sentinel | Sentinel | — | Never allocated (`INV-4`) |

**Budget:** v1.x uses 5 of the 21 free opcodes; v2.0 reservations use 12; **4 remain as strategic reserve**.

### 7.2 Sub-Opcode Allocations Inside Existing Groups

| Opcode | Field | Value(s) | Mnemonic(s) | Extension | Release |
| :---: | :---: | :--- | :--- | :---: | :---: |
| `0x01` | `funct11` | `0x020`, `0x021` | `czero.eqz`, `czero.nez` | `Zcond` | v1.1 |
| `0x03` | `funct11` | `0x040`–`0x042` | `sh1add`, `sh2add`, `sh3add` | `Zadr` | v1.1 |
| `0x03` | `funct11` | `0x050`–`0x052` | `clmul`, `clmulh`, `clmulr` | `Zcrc` | v1.3 |
| `0x03` | `funct11` | `0x058`–`0x05D` | `crc32.b/.h/.w`, `crc32c.b/.h/.w` | `Zcrc` | v1.3 |
| `0x03` | `funct11` | `0x060`–`0x063` | `sha256sig0/1`, `sha256sum0/1` | `Zkn` | v1.3 |
| `0x03` | `funct11` | `0x080`–`0x08F` | `aes32esi/esmi/dsi/dsmi` × `bs` | `Zkn` | v1.3 |
| `0x04` | `funct11` | `0x020`–`0x026` | `qshl`, `srar`, `qneg`, `qabs`, `dot16a`, `dot16sa`, `dot16xa` | `Zdsp` | v1.2 |
| `0x04` | `funct11` | `0x030`–`0x035` | `add8`, `sub8`, `qadd8`, `qsub8`, `qaddu8`, `qsubu8` | `Zdsp` | v1.2 |
| `0x04` | `funct11` | `0x038`–`0x03B` | `pkbb16`, `pkbt16`, `pktb16`, `pktt16` | `Zdsp` | v1.2 |
| `0x05` | `funct6` | `0x12`–`0x17` | `sat`, `usat`, `qshli`, `srari`, `mfaccr`, `mfaccs` | `Zdsp` | v1.2 |
| `0x2D` | `subop4` | `0x5`, `0x6`, `0x7` | `wfe`, `sev`, `pause` | `Zwfe` | v1.1 |
| `0x2D` | `subop4` | `0x8` | `eretn` | `Snmi` | v1.1 |
| `0x32` | `funct11` | `0x020`, `0x021` | `fcvt.s.h`, `fcvt.h.s` | `Zfhmin` | v1.2 |

SYS `subop4` after v1.1: `0x9`–`0xE` free (6 left). Those are held for v2.0 (`Smp`/`Ssec`); nothing else should be allocated there.

### 7.3 New Instruction Formats

```text
 Format RB (opcode 0x06) — two sources + 10-bit immediate
 31    26 25   21 20   16 15   11 10     6 5      1  0
┌────────┬───────┬───────┬───────┬────────┬────────┬───┐
│  0x06  │  rd   │  rs1  │  rs2  │ imm5a  │ imm5b  │op │   op=0 bfins (imm5a=pos, imm5b=len-1)
└────────┴───────┴───────┴───────┴────────┴────────┴───┘   op=1 fsri  (imm5a=shamt, imm5b MUST be 0)

 Format LDX (opcode 0x15) — R-layout, funct11 = {6'b0, scale[1:0], ldop[2:0]}
 31    26 25   21 20   16 15   11 10      5 4    3 2      0
┌────────┬───────┬───────┬───────┬─────────┬──────┬────────┐
│  0x15  │  rd   │  rs1  │  rs2  │ 000000  │scale │  ldop  │   EA = rs1 + (rs2 << scale)
└────────┴───────┴───────┴───────┴─────────┴──────┴────────┘   ldop: 0 lbx 1 lbux 2 lhx 3 lhux 4 lwx 5 flwx 6-7 rsvd

 Format LP (opcode 0x1B) — loop setup (no GPR write)
 31    26 25    22 21 20   16 15                          0
┌────────┬────────┬──┬───────┬────────────────────────────┐
│  0x1B  │ subop  │L │  rs1  │       uimm16 (end, words)  │   subop 0: lp.setup  L, rs1, end
└────────┴────────┴──┴───────┴────────────────────────────┘   subop 2: lp.clear  L  (rs1 = 0, uimm16 = 0)
 31    26 25    22 21 20               11 10              0
┌────────┬────────┬──┬───────────────────┬────────────────┐
│  0x1B  │  0001  │L │  uimm10 (count)   │ uimm11 (end)   │   subop 1: lp.setupi L, count, end
└────────┴────────┴──┴───────────────────┴────────────────┘

 Format CMO (opcode 0x29) — I-layout with rd field reused as sub-opcode
 31    26 25   21 20   16 15                              0
┌────────┬───────┬───────┬────────────────────────────────┐
│  0x29  │ cmop  │  rs1  │            imm16               │   EA = rs1 + sext(imm16)
└────────┴───────┴───────┴────────────────────────────────┘   cmop: 0 clean 1 inval 2 flush 3 zero 8 pf.i 9 pf.r 10 pf.w

 Format R4 (opcode 0x33) — three FPR sources
 31    26 25   21 20   16 15   11 10     6 5   4 3     1  0
┌────────┬───────┬───────┬───────┬────────┬─────┬───────┬───┐
│  0x33  │  rd   │  rs1  │  rs2  │  rs3   │ fop │  rm   │ 0 │   fop: 0 fmadd 1 fmsub 2 fnmsub 3 fnmadd
└────────┴───────┴───────┴───────┴────────┴─────┴───────┴───┘   rm: 0-4 static, 5-6 rsvd, 7 dynamic (FCSR.RM)
```

**Invariant check:**
- `RB`, `LDX`: `rd`/`rs1`/`rs2` at the fixed slices; 2 GPR reads, 1 GPR write. `INV-2`/`INV-3` hold.
- `LP`: reads `rs1` at `[20:16]` only (`lp.setup`); writes no GPR. In `lp.setupi`, bits `[20:11]` are an immediate, not a register. That is permitted: the decoder simply does not assert `rs1`-read for that subop, as it already does for `lui`. `INV-2` holds.
- `CMO`: `rd` slice carries a sub-opcode and `rd` is never written (`gpr_we = 0`). `INV-2` holds because no GPR is *written* through `[25:21]`; the slice is reused as an opcode extension, exactly like the `S`/`B` formats reuse it for `imm[15:11]`.
- `R4`: `rs3` lives at `[10:6]`, but it addresses the **FPR** file. The GPR invariants are unaffected. The FPR file needs a third read port (§9.4, §15).

### 7.4 `EXT_MASK` Bit Registry

| Bit | Extension | Name | Requires | Release |
| :---: | :--- | :--- | :--- | :---: |
| `0`–`6` | `I`, `M`, `A`, `B`, `Zfx`, `SYS`, `F` | (v1.0.0) | — | v1.0 |
| `7` | `Zcond` | Conditional zeroing | `I` | v1.1 |
| `8` | `Zadr` | Shift-and-add address generation | `I` | v1.1 |
| `9` | `Zbf` | Bitfield insert & funnel shift | `I` | v1.1 |
| `10` | `Zwfe` | Wait-for-event / send-event / pause | `SYS` | v1.1 |
| `11` | `Snmi` | NMI & double-fault containment | `SYS` | v1.1 |
| `12` | `Sstk` | Hardware stack-limit checking | `SYS` | v1.1 |
| `13` | `Sirq2` | Interrupt & trap control v2 | `SYS` | v1.1 |
| `14` | `Zhpm` | Hardware performance monitors | `SYS` | v1.1 |
| `15` | `Zdsp` | DSP v2 (saturation, rounding, SIMD8, complex MAC) | `Zfx` | v1.2 |
| `16` | `Zlp` | Zero-overhead hardware loops | `I` | v1.2 |
| `17` | `Zldx` | Indexed (scaled) loads | `I` | v1.2 |
| `18` | `Zfma` | Fused multiply-add | `F` | v1.2 |
| `19` | `Zfhmin` | Half-precision conversion | `F` | v1.2 |
| `20` | `Zcbo` | Cache-block management & prefetch | `SYS` | v1.3 |
| `21` | `Zcrc` | Carry-less multiply & CRC | `I` | v1.3 |
| `22` | `Zkn` | AES-32 & SHA-256 assist | `I` | v1.3 |
| `23` | `Smpu2` | MPU v2 (16 regions, PXN, device attribute) | `SYS` | v1.3 |
| `24` | `Sras` | Reliability, availability, serviceability | `Snmi` | v1.3 |
| `25` | `Sdbg2` | Debug v2 (trigger types, chaining, external debug) | `SYS` | v1.3 |
| `26` | `Ztrace` | Instruction trace encoder | `SYS` | v1.3 |
| `27`–`31` | — | Reserved for v2.0 (`Shcs`, `Zcmp`, `Zpi`, `Smp`, `Ssec`) | | v2.0 |

CSR `0x005` is reserved as `ext_mask2` for bits beyond 31 (`Zvx` and later).

### 7.5 CSR Address Allocation

| Address | Name | Access | Priv | Extension | Description |
| :---: | :--- | :---: | :---: | :---: | :--- |
| `0x004` | `cache_info` | RO | U | `Zcbo` | `[3:0]` log2 I-line bytes (0 = no I-cache), `[7:4]` log2 D-line bytes (0 = none), `[11:8]` log2 I-cache KB, `[15:12]` log2 D-cache KB, `[19:16]` reserved, `[23:20]` log2 `cbo.zero` block bytes, `[27:24]` log2 LR/SC reservation granule bytes, `[28]` DMA-coherent |
| `0x005` | `ext_mask2` | RO | U | — | Reserved (v2.0) |
| `0x01C` | `nepc` | RW | K | `Snmi` | NMI exception PC |
| `0x01D` | `nepsw` | RW | K | `Snmi` | PSW captured on NMI entry |
| `0x01E` | `ncause` | RW | K | `Snmi` | `[15:0]` NMI code, `[31:16]` auxiliary (e.g. original ECAUSE code for double fault) |
| `0x01F` | `nvbase` | RW | K | `Snmi` | NMI handler address (4-byte aligned) |
| `0x020` | `nscratch` | RW | K | `Snmi` | NMI scratch (holds the dedicated NMI stack pointer) |
| `0x021` | `trapctl` | RW | K | `Snmi` | `[0]` `TNEST` (alias of `PSW[7]`), `[1]` `DF_EN` |
| `0x022` | `prio_thresh` | RW | K | `Sirq2` | `[3:0]` alias of `PSW.PRIO_THRESH` |
| `0x023` | `prio_raise` | RW | K | `Sirq2` | Write: `PRIO_THRESH ← max(PRIO_THRESH, val[3:0])`; read: current `PRIO_THRESH` |
| `0x024` | `ksp_lim` | RW | K | `Sstk` | `[31:4]` kernel stack limit, `[0]` `EN` |
| `0x025` | `usp_lim` | RW | K | `Sstk` | `[31:4]` user stack limit, `[0]` `EN` |
| `0x026` | `einfo` | RO | K | `Sirq2` | Sub-cause of the last `EXC_ILLEGAL_INSTR` / `EXC_PRIV_VIOLATION` |
| `0x036` | `irq_trig` | RW | K | `Sirq2` | Bit *i* = 1: IRQ *i* edge-triggered (bits 0–1 RO 0) |
| `0x037` | `irq_pol` | RW | K | `Sirq2` | Bit *i* = 1: IRQ *i* active-low / falling-edge (bits 0–1 RO 0) |
| `0x058` | `cnt_inhibit` | RW | K | `Zhpm` | `[0]` stop `cycle`, `[2]` stop `instret`, `[8+i]` stop `perfcnt`*i* |
| `0x059` | `cnt_uen` | RW | K | `Zhpm` | `[8+i]` allow User-mode read of `perfcnt`*i*/`perfcnth`*i* |
| `0x060`–`0x067` | `perfcnt0`–`7` | RW | K (U read if enabled) | `Zhpm` | Low 32 bits of 64-bit event counters |
| `0x068`–`0x06F` | `perfcnth0`–`7` | RW | K (U read if enabled) | `Zhpm` | High 32 bits |
| `0x070`–`0x077` | `perfevt0`–`7` | RW | K | `Zhpm` | Event selector (§8.8) |
| `0x089` | `mpu_rnr` | RW | K | `Smpu2` | Region number for windowed access (0–15) |
| `0x08A` | `mpu_rbase` | RW | K | `Smpu2` | `MPU_BASE` of region `mpu_rnr` |
| `0x08B` | `mpu_rlimit` | RW | K | `Smpu2` | `MPU_LIMIT` of region `mpu_rnr` |
| `0x0A3` | `dspcsr` | RW | U | `Zdsp` | `[0]` `SAT` sticky, `[1]` `ACCOVF` sticky |
| `0x0B0`–`0x0B2` | `lp_start0`, `lp_end0`, `lp_count0` | RW | U | `Zlp` | Loop level 0 (outer) |
| `0x0B3`–`0x0B5` | `lp_start1`, `lp_end1`, `lp_count1` | RW | U | `Zlp` | Loop level 1 (inner) |
| `0x0C0` | `ras_status` | RW1C | K | `Sras` | Error syndrome |
| `0x0C1` | `ras_addr` | RO | K | `Sras` | Address / register index of last error |
| `0x0C2` | `ras_ctl` | RW | K | `Sras` | Reporting and scrubbing control |
| `0x0C3` | `ras_inject` | RW | K | `Sras` | Fault injection (lockable) |
| `0x7A4` | `tinfo` | RO | K | `Sdbg2` | Bit *t* = 1: trigger type *t* supported by the selected trigger |

All addresses were chosen in gaps of the v1.0 map. `0x099`–`0x09F` and `0x0A4`–`0x0AF` stay free on purpose: the 16-region MPU uses the `mpu_rnr` window instead of extending the `mpu_limit*` run, which would collide with `acc_lo` at `0x0A0`.

### 7.6 PSW Bit Allocation

| Bit | v1.0.0 | Plan | Extension |
| :---: | :--- | :--- | :---: |
| `0`–`5` | `PRIV`, `IE`, `FPU_EN`, `MPU_EN`, `AUTO_SP`, `KMPU_EN` | unchanged | — |
| `6` | reserved | `LP_DIRTY`: set by hardware whenever any `lp_*` CSR changes; cleared by software | `Zlp` |
| `7` | reserved | `TNEST`: set by hardware on every trap entry; cleared by software after saving trap state | `Snmi` |
| `11:8` | `PRIO_THRESH` | unchanged | — |
| `12` | reserved | `NMI_ACT` (RO): set on NMI entry, restored from `NEPSW` by `eretn` | `Snmi` |
| `13` | reserved | `SEC` (v2.0 security state) | `Ssec` |
| `31:14` | reserved | reserved (WPRI) | — |

### 7.7 Exception, NMI & Sub-Cause Registries

**New synchronous exception (ECAUSE):**

| Code | Name | Raised By | `ETVAL` |
| :---: | :--- | :--- | :--- |
| `12` | `EXC_STACK_LIMIT` | `Sstk`: a write to `r2` below the active limit | The value that would have been written to `r2` |
| `13`–`15` | reserved | | |

**NMI codes (`NCAUSE[15:0]`):**

| Code | Name | Source | `NCAUSE[31:16]` |
| :---: | :--- | :--- | :--- |
| `0` | `NMI_EXT_PIN` | External NMI input (e.g. board button, HIL fault-injection line) | 0 |
| `1` | `NMI_WATCHDOG` | Platform watchdog (SoC `SYSCTRL` or a dedicated WDT) | 0 |
| `2` | `NMI_DOUBLE_FAULT` | Sync exception while `TNEST = 1` and `DF_EN = 1` | Original exception code |
| `3` | `NMI_ECC_UE` | Uncorrectable ECC error (`Sras`) | `ras_status.SRC` |
| `4` | `NMI_LOCKSTEP` | Dual-core lockstep compare mismatch (`Sras`) | 0 |
| `5` | `NMI_BUS_FATAL` | Unrecoverable interconnect error (e.g. vector-table fetch fault in `VTBASE` mode 2) | 0 |
| `6`–`15` | reserved | | |
| `16`+ | implementation-defined | | |

**`einfo` sub-causes:**

| Value | Meaning | Applies to |
| :---: | :--- | :--- |
| `0` | Unspecified | Any |
| `1` | FPU disabled (`PSW.FPU_EN = 0`) | `EXC_ILLEGAL_INSTR` |
| `2` | Reserved/unallocated encoding | `EXC_ILLEGAL_INSTR` |
| `3` | Nonzero fixed field (`C-10`) | `EXC_ILLEGAL_INSTR` |
| `4` | Extension not implemented (`EXT_MASK` bit clear) | `EXC_ILLEGAL_INSTR` |
| `5` | Non-existent CSR | `EXC_ILLEGAL_INSTR` |
| `6` | Write to read-only CSR | `EXC_ILLEGAL_INSTR` |
| `7` | Illegal operand combination (e.g. `bfins` with `pos + len > 32`, `lp.setup` with zero body) | `EXC_ILLEGAL_INSTR` |
| `8` | Sentinel word (`0x00000000`/`0xFFFFFFFF`) | `EXC_ILLEGAL_INSTR` |
| `16` | Privileged instruction in User mode | `EXC_PRIV_VIOLATION` |
| `17` | Kernel CSR in User mode | `EXC_PRIV_VIOLATION` |
| `18` | `cbo.inval` in User mode | `EXC_PRIV_VIOLATION` |

### 7.8 `VTBASE.MODE` Values

| `MODE` | v1.0.0 | Plan |
| :---: | :--- | :--- |
| `0` | Direct: all traps go to `BASE` | unchanged |
| `1` | Jump slots: sync at `BASE`, IRQ *i* at `BASE + 4·(16 + i)` | unchanged |
| `2` | reserved | **Address table** (`Sirq2`): hardware loads the handler address from word slot `BASE + 4·slot` |
| `3` | reserved | **Address table + hardware context stacking** (`Shcs`, v2.0) |

---

## 8. v1.1 "RTOS & Functional Safety" Extensions

### 8.1 `Zcond` — Conditional Zeroing (2 Instructions)

**Motivation (`G-06`):** branchless selection keeps WCET flat and is a building block for constant-time code. A 3-operand `select` would need 3 GPR reads and violate `INV-3`; conditional zeroing gets the same result in 2R1W.

| Mnemonic | Encoding | Syntax | Semantics | Lat | Traps |
| :--- | :--- | :--- | :--- | :---: | :--- |
| `czero.eqz` | `R`, op `0x01`, `f11=0x020` | `czero.eqz rd, rs1, rs2` | `GPR[rd] <- (GPR[rs2] == 0) ? 0 : GPR[rs1]` | 1 | None |
| `czero.nez` | `R`, op `0x01`, `f11=0x021` | `czero.nez rd, rs1, rs2` | `GPR[rd] <- (GPR[rs2] != 0) ? 0 : GPR[rs1]` | 1 | None |

**Idioms (compiler patterns):**
```asm
; a0 = (c != 0) ? a2 : a1            — 3 instructions, no branch
czero.nez t0, a1, c                  ; t0 = c ? 0  : a1
czero.eqz t1, a2, c                  ; t1 = c ? a2 : 0
or        a0, t0, t1

; a0 = (c != 0) ? a0 + a1 : a0       — conditional add, 2 instructions
czero.eqz t0, a1, c
add       a0, a0, t0

; a0 = max(a0, 0)                    — clamp negative to zero (signed)
slti      t0, a0, 0
czero.nez a0, a0, t0
```

**Hardware:** 32 AND gates driven by the existing ALU zero-detect on `rs2`: about 40 LUT4, no timing impact.
**Verification:** all 4 combinations of `{rs2 == 0, rs2 != 0} × {eqz, nez}`; `rd = r0`; `rs1 = rs2` aliasing; fuzz bin for back-to-back forwarding into `rs2`.

### 8.2 `Zadr` — Shift-and-Add Address Generation (3 Instructions)

**Motivation (`G-07`):** `a[i]` on word arrays is `slli t0, i, 2; add t0, base, t0; lw ...`. `Zadr` fuses the first two.

| Mnemonic | Encoding | Syntax | Semantics | Lat |
| :--- | :--- | :--- | :--- | :---: |
| `sh1add` | `R`, op `0x03`, `f11=0x040` | `sh1add rd, rs1, rs2` | `GPR[rd] <- u32((GPR[rs1] << 1) + GPR[rs2])` | 1 |
| `sh2add` | `R`, op `0x03`, `f11=0x041` | `sh2add rd, rs1, rs2` | `GPR[rd] <- u32((GPR[rs1] << 2) + GPR[rs2])` | 1 |
| `sh3add` | `R`, op `0x03`, `f11=0x042` | `sh3add rd, rs1, rs2` | `GPR[rd] <- u32((GPR[rs1] << 3) + GPR[rs2])` | 1 |

Traps: none. Wrap-around is silent (it is address arithmetic).
**Hardware:** a 4:1 pre-shift mux on adder operand A, about 64 LUT4. Adds one LUT level in front of the adder, so check that it stays off the critical path in synthesis (the adder → forwarding path is usually critical).
**Plasma use:** `sh2add t0, prio, ready_lists` for O(1) ready-queue head lookup.

### 8.3 `Zbf` — Bitfield Insert & Funnel Shift (2 Instructions, New Format `RB`)

**Motivation (`G-08`):** v1.0 has `bfextu`/`bfexts` but no insert. Updating an MMIO field currently costs `li mask; andn; slli; and; or` (5 instructions + a temp register).

| Mnemonic | Encoding | Syntax | Semantics | Lat |
| :--- | :--- | :--- | :--- | :---: |
| `bfins` | `RB`, op `0x06`, `op=0` | `bfins rd, rs1, rs2, pos, len` | `M = ((1 << len) - 1) << pos; GPR[rd] <- (GPR[rs1] & ~M) \| ((GPR[rs2] << pos) & M)` | 1 |
| `fsri` | `RB`, op `0x06`, `op=1` | `fsri rd, rs1, rs2, shamt` | `GPR[rd] <- u32(({GPR[rs1], GPR[rs2]} >> shamt))` (64-bit concatenation, `rs1` high) | 1 |

**Field rules:**
- `bfins`: `pos = imm5a` (0–31), `len = imm5b + 1` (1–32). If `pos + len > 32` → `EXC_ILLEGAL_INSTR`, `einfo = 7`. The decoder checks this with a 6-bit add (`imm5a + imm5b ≤ 31`).
- `fsri`: `shamt = imm5a`; `imm5b` MUST be 0 (`C-10`). `shamt = 0` yields `GPR[rs2]`. `rs1 = rs2` gives a rotate (duplicating `rori`, acceptable).

**Idioms:**
```asm
; UART0.BAUD_DIV[19:8] = a1 (preserve other bits)
lw     t0, BAUD_DIV(s0)
bfins  t0, t0, a1, 8, 12
sw     t0, BAUD_DIV(s0)

; 64-bit logical shift right of a1:a0 by constant n (0 < n < 32): 2 instructions instead of 5
fsri   a0, a1, a0, n
srli   a1, a1, n

; extract an unaligned 32-bit word from a byte stream window {w1, w0} at bit offset k
fsri   t0, w1, w0, k
```

**Hardware:** `bfins` = mask generator (~70 LUT4) + 32 two-input merge muxes (~32 LUT4) reusing the barrel shifter for `rs2 << pos`. `fsri` extends the existing 32-bit right shifter to a 64→32 funnel (~+100 LUT4). Total ≈ 200–250 LUT4.
**Verification:** exhaustive `pos × len` sweep (528 legal combinations + every illegal one) in the directed suite; `fsri` all 32 shift amounts; random operands.

### 8.4 `Zwfe` — Wait-For-Event, Send-Event, Pause (3 Instructions)

**Motivation (`G-09`):** spinning on a lock word, a DMA flag or a dual-board `HIL_LINK` mailbox burns power and bus bandwidth. `WFI` is kernel-only and waits for interrupts, not for memory events.

| Mnemonic | Encoding | Syntax | Semantics | Priv | Lat |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `wfe` | `SYS`, op `0x2D`, `subop4=0x5`, `imm12=0` | `wfe` | `if EVT: EVT <- 0 else sleep until wake condition; PC <- PC + 4` | U/K | 1 (if `EVT=1`) |
| `sev` | `SYS`, op `0x2D`, `subop4=0x6`, `imm12=0` | `sev` | `EVT <- 1` on every hart; pulse SoC output `evt_o`; `PC <- PC + 4` | U/K | 1 |
| `pause` | `SYS`, op `0x2D`, `subop4=0x7`, `imm12=0` | `pause` | Hint: the implementation MAY stall issue for a bounded, implementation-defined number of cycles (reference: 16). Architecturally a NOP. | U/K | 1–16 |

**Event register (`EVT`):** one bit per hart, not software-visible, reset `0`. Set by:
1. `sev` executed by any hart;
2. the SoC event input `evt_i` (wired on Nucleus to `HIL_LINK` RX-frame-valid and `DMA0` done);
3. **loss of this hart's `LR` reservation** (so an `lr.w` / `bnez` / `wfe` spin wakes exactly when the lock word is written);
4. any `ERET`/`eretn` (prevents lost wake-ups across a context switch).

**Wake conditions for `wfe`:** `EVT = 1`, or any condition that would wake `WFI` (`C-01`), or NMI, or debug halt request. Like `WFI`, `wfe` MAY complete spuriously; it is a hint and MAY be implemented as a NOP (`Zwfe` reported but `wfe` = NOP is compliant, at the cost of power).

**Canonical spinlock (with `Zwfe`):**
```asm
spin_lock:                     ; a0 = &lock
1:  lr.w    t0, (a0)
    beqz    t0, 2f
    wfe                        ; sleep until the reservation is lost (lock written) or an event arrives
    j       1b
2:  li      t1, 1
    sc.w.aq t0, t1, (a0)
    bnez    t0, 1b
    ret

spin_unlock:
    amoswap.w.rl zero, zero, (a0)   ; store clears every LR reservation → waiting harts wake
    ret
```

**Hardware:** 1 FF + wake logic shared with `WFI` (≈10 LUT4). `pause` reuses the stall counter.
**Verification:** each of the 4 set sources; `wfe` with `EVT` pre-set returns in 1 cycle; spurious-wake tolerance test; dual-board test where Board #1's `HIL_LINK` frame wakes Board #0's `wfe`.

### 8.5 `Snmi` — Non-Maskable Interrupt & Double-Fault Containment (1 Instruction, 6 CSRs)

**Motivation (`G-10`):** an industrial controller needs (a) a watchdog that can preempt a kernel running with `IE = 0`, and (b) a defined outcome when a fault happens inside a trap prologue before `EPC`/`EPSW` are saved. In v1.0 such a fault overwrites `EPC`/`ECAUSE` and the original fault is lost forever.

#### 8.5.1 NMI Entry Sequence
On an NMI request (sources in §7.7), at the next instruction boundary, regardless of `PSW.IE` and `PRIO_THRESH`:
```text
if PSW.NMI_ACT == 1:              enter LOCKUP (8.5.4)
NEPC   <- next_pc  (async NMI) | faulting_pc (double fault)
NEPSW  <- PSW
NCAUSE <- {aux16, code16}
PSW.PRIV <- 1; PSW.IE <- 0; PSW.NMI_ACT <- 1       ; TNEST unchanged
PC <- NVBASE
```
- **No `AUTO_SP_SWAP` on NMI.** The NMI handler cannot trust `KSP` (a corrupted `KSP` may be the reason for the double fault). It switches to its own stack: `csrrw sp, nscratch, sp`.
- `EPC`, `EPSW`, `ECAUSE`, `ETVAL` are **not modified**, so the NMI handler can report the interrupted trap context intact.

#### 8.5.2 `eretn`

| Mnemonic | Encoding | Semantics | Priv | Lat |
| :--- | :--- | :--- | :---: | :---: |
| `eretn` | `SYS`, op `0x2D`, `subop4=0x8`, `imm12=0` | `if PRIV==0: EXC_PRIV_VIOLATION; PSW <- NEPSW; PC <- NEPC` (restores `NMI_ACT` from `NEPSW`, i.e. normally 0) | K | 2–3 |

#### 8.5.3 Double-Fault Detection (`TNEST`)
1. Every trap entry (sync or interrupt) sets `PSW.TNEST = 1`.
2. The kernel trap prologue saves `EPC`/`EPSW`/`ECAUSE`/`ETVAL` and then executes `csrci trapctl, 1` (one instruction, no scratch register needed; this is why the alias CSR exists, since `PSW[7]` is out of `uimm5` reach).
3. If `trapctl.DF_EN = 1` and a **synchronous** exception occurs while `TNEST = 1`, the core does **not** take the normal trap. It raises NMI with `NCAUSE = {orig_code, NMI_DOUBLE_FAULT}`.
4. `ERET` restores `PSW` from `EPSW`, which carries the `TNEST` value from before the trap (normally 0).
5. `DF_EN` resets to `0`, so v1.0 kernels that never clear `TNEST` behave exactly as before (`INV-6`).

#### 8.5.4 Lockup
NMI while `NMI_ACT = 1`, or a fault inside the NMI handler: the core stops fetching, asserts `lockup_o`, and the platform (`SYSCTRL.LOCKUP_ACTION`) either resets the SoC (default) or holds for the debugger. The cause is preserved in a reset-surviving `SYSCTRL.RESET_REASON` register (Platform Spec).

#### 8.5.5 Plasma Prologue (Reference)
```asm
plasma_sync_trap_entry:          ; TNEST = 1 here
    addi    sp, sp, -MS32_CTX_FRAME_SIZE   ; a fault here (bad KSP) → NMI_DOUBLE_FAULT, EPC preserved
    sw      t0, MS32_CTX_T0(sp)
    csrr    t0, epc
    sw      t0, MS32_CTX_EPC(sp)
    csrr    t0, epsw
    sw      t0, MS32_CTX_EPSW(sp)
    csrci   trapctl, 1                     ; TNEST = 0: nested faults are now ordinary traps
    ...
```

**Hardware:** 5 × 32-bit CSRs (160 FF), NMI arbitration in the trap unit, ≈80 LUT4.
**Verification:** NMI while `IE = 0`; NMI during an IRQ handler; double fault from a misaligned `sw` in the prologue (with `DF_EN` 0 and 1); `eretn` from User → `EXC_PRIV_VIOLATION`; NMI during NMI → lockup signal; `EPC`/`ECAUSE` preservation check.

### 8.6 `Sstk` — Hardware Stack-Limit Checking (2 CSRs, 1 Exception)

**Motivation (`G-11`):** stack overflow is the most common RTOS field failure. MPU guard regions cost one of the 8 regions per task and only fire on *access*, after the stack pointer has already moved into foreign memory. `Sstk` traps at the moment `sp` crosses the limit, before any store.

**Rule:** when `Sstk` is implemented, for every instruction whose architectural result writes `r2`:
```text
lim = (PSW.PRIV == 1) ? KSP_LIM : USP_LIM
if lim.EN && u32(result) < (lim & 0xFFFFFFF0):
    raise EXC_STACK_LIMIT (code 12), ETVAL <- result, r2 NOT written
```
- Applies to **all** writes to `r2` (`addi sp, sp, -N`, `mv sp, t0`, `lw sp, ...`, `sub`, and so on).
- Does **not** apply to hardware `AUTO_SP_SWAP` loads of `r2` on trap entry/`ERET` (the kernel controls those values).
- Unsigned comparison; stacks grow downward per `MS32-EABI`.
- Priority: lowest among synchronous exceptions (after load faults), because it is detected at writeback.
- Kernel stack overflow inside a trap prologue with `TNEST = 1` and `DF_EN = 1` becomes `NMI_DOUBLE_FAULT` with aux code 12. That is the intended containment path.

**Plasma use:** `usp_lim` is stored in the TCB (not the context frame) and written with one `csrw` during the context switch; `ksp_lim` is set once per kernel stack at boot.

**Hardware:** 2 × 28-bit registers + one 28-bit comparator on the `r2` writeback path (≈30 LUT4, 58 FF).
**Verification:** boundary (`limit`, `limit − 1`, `limit − 16`), User vs Kernel selection, `EN = 0` bypass, load-to-`sp` case, `AUTO_SP` swap exemption, interaction with forwarding (the suppressed write must not be forwarded).

### 8.7 `Sirq2` — Interrupt & Trap Control v2 (6 CSRs, 0 Instructions)

#### 8.7.1 One-Instruction Critical Sections
```asm
; Enter: raise the threshold to the kernel ceiling (never lowers it), returning the old value
csrrwi  t0, prio_raise, PLASMA_KERNEL_PRIO_CEILING
...     ; critical section — IRQs with prio <= ceiling are masked, safety IRQs still preempt
; Exit: restore exactly the previous threshold
csrw    prio_thresh, t0
```
v1.0 needs `csrr`/`andi`/`ori`/`csrw` on `PSW` (4 instructions, plus a race unless `IE` is cleared first). `prio_raise` is a write-max operation implemented in the CSR unit (a 4-bit comparator).

#### 8.7.2 Edge/Level & Polarity
- `irq_trig[i] = 1`: IRQ *i* is latched on its active edge into `IRQ_PEND[i]`. The latch is cleared automatically when the hardware vectors to IRQ *i* in `MODE = 1/2`, or by `csrc irq_pend` in `MODE = 0`.
- `irq_trig[i] = 0` (reset): level-sensitive, as in v1.0. `IRQ_PEND[i]` follows the line.
- `irq_pol[i] = 1`: active-low / falling edge.
- Bits 0 (`IRQ_TIMER`) and 1 (`IRQ_SW`) are internal and read-only 0 in both CSRs.

#### 8.7.3 `VTBASE.MODE = 2` (Address Table)
On trap, hardware reads the 32-bit word at `BASE + 4·slot` (`slot = 0` for sync exceptions, `16 + i` for IRQ *i*) with kernel privilege and jumps to `word & ~3`. This saves the `j handler` hop of mode 1 and allows handlers anywhere in the 4 GB space (mode 1's `j` reaches ±4 MB). The table read adds 1 cycle (TCM) to trap entry, deterministically. A bus or MPU fault on the table read raises `NMI_BUS_FATAL` (with `Snmi`) or locks up (without it).

#### 8.7.4 Tail-Chaining (Permitted Optimisation)
On `ERET`, if an interrupt is eligible against the **restored** `PSW` (`EPSW.IE = 1`, priority `> EPSW.PRIO_THRESH`), an implementation MAY enter that interrupt's handler directly instead of returning. It MUST produce the same architectural state as `ERET` followed by immediate trap entry:
- `EPC`, `EPSW`, `USP` unchanged; `ECAUSE` updated to the new IRQ;
- if `EPSW.PRIV = 0` and `AUTO_SP = 1`: `KSP <- r2` (the swap pair cancels out except for this update).

Saves ~4–6 cycles per back-to-back interrupt on the reference core and is invisible to software.

#### 8.7.5 Architectural Interrupt Latency Statement
With `C-02`, the reference-core bound becomes a published number:

| Component | Cycles |
| :--- | :---: |
| Longest non-abandonable instruction in flight (AMO) | 3 |
| Pipeline flush + `EPSW`/`EPC` latch + `AUTO_SP_SWAP` | 3–4 |
| Vector fetch: mode 1 `j` / mode 2 table read | +1 / +1 |
| **Worst case to first handler instruction in `IF` (TCM, no bus wait)** | **8** |

#### 8.7.6 Trap Triage: `einfo`
`einfo` (RO, K) is written on every `EXC_ILLEGAL_INSTR` and `EXC_PRIV_VIOLATION` with the sub-cause from §7.7. **This fixes a latent scaling bug:** Plasma's lazy-FPU handler currently recognises FP instructions by checking `opcode ∈ {0x30, 0x31, 0x32}`. v1.2 adds FP instructions in opcodes `0x15` (`flwx`) and `0x33` (`Zfma`), so the opcode check would silently break lazy FPU switching. With `Sirq2`, the handler tests `einfo == 1` (FPU disabled), which works for all present and future FP encodings.

**Hardware:** ≈150 LUT4 + 64 FF for edge latches/polarity, a 4-bit max comparator, a mode-2 fetch state in the trap FSM, and the 4-bit `einfo` register.
**Verification:** edge pulse shorter than one cycle at the IRQ synchroniser (platform requirement: ≥ 2 core cycles); `prio_raise` never lowers; mode-2 table fault; tail-chain equivalence (cosim must show identical commit records with and without tail-chaining); `einfo` for every sub-cause.

### 8.8 `Zhpm` — Hardware Performance & Timing Monitors (26 CSRs)

**Motivation (`G-13`):** RTOS timing certification needs *measured* evidence of worst-case interrupt latency and longest interrupt-masked window. `Zhpm` measures both in hardware with high-water-mark counters.

**Counters:** 8 × 64-bit (`perfcnt`*i* / `perfcnth`*i*). 64 bits at 100 MHz wrap after ~5,800 years, so there is no overflow interrupt. Implementations MAY provide fewer counters: unimplemented counters are hardwired 0 and their `cnt_inhibit` bit is RO 1 (discover by writing all-ones to `cnt_inhibit` and reading back).

**64-bit read protocol (same as `cycle`):** read `perfcnth`, read `perfcnt`, re-read `perfcnth`; retry if the high halves differ.

**`perfevt`*i* layout:**

| Bits | Field | Meaning |
| :---: | :--- | :--- |
| `[7:0]` | `EVENT` | Event ID (table below) |
| `[8]` | `U` | Count while `PRIV = 0` |
| `[9]` | `K` | Count while `PRIV = 1` |
| `[10]` | `MODE` | `0` = accumulate; `1` = **high-water mark**: for *duration* events, the counter holds the maximum single-occurrence duration seen |
| `[31:11]` | reserved | WPRI |

**Standard events:**

| ID | Event | Kind | Primary Use |
| :---: | :--- | :---: | :--- |
| `0x00` | none (counter idle) | — | |
| `0x01` | Core cycles | count | Per-task CPU time |
| `0x02` | Instructions retired | count | IPC |
| `0x03` | Load-use stall cycles | count | Scheduling quality |
| `0x04` | Taken branch/jump redirects | count | Branch cost |
| `0x05` | Fetch wait cycles (ITCM/XIP) | count | XIP vs ITCM placement |
| `0x06` | Data-bus wait cycles | count | SDRAM/MMIO contention |
| `0x07` | Multi-cycle unit busy stalls (div/fdiv/fsqrt) | count | |
| `0x08` | Synchronous traps taken | count | |
| `0x09` | Interrupts taken | count | |
| `0x0A` | **Interrupt latency** (eligible → first handler fetch) | duration | **Worst-case IRQ latency (`MODE = 1`)** |
| `0x0B` | **Interrupt-masked window** (an eligible IRQ blocked by `IE = 0` or `PRIO_THRESH`) | duration | **Longest critical section (`MODE = 1`)** |
| `0x0C` | MPU faults | count | |
| `0x0D` | Sleep cycles (`WFI`/`wfe`) | count | Power/idle accounting |
| `0x0E` | `sc.w` failures | count | Lock contention |
| `0x0F` / `0x10` | I-cache / D-cache misses | count | (when caches exist) |
| `0x11` | Retired `Zfx`/`Zdsp` ops | count | DSP utilisation |
| `0x12` | Retired `F` ops | count | Lazy-FPU tuning |
| `0x13` | `Zlp` loop back-edges | count | |
| `0x14` | Stack-limit exceptions | count | |
| `0x15`–`0x7F` | reserved | | |
| `0x80`–`0xFF` | implementation/platform-defined (e.g. `HIL_LINK` frames) | | |

**Hardware:** 8 × 64-bit counters ≈ 512 FF + 8 carry-chain incrementers (~520 LUT4) + an event mux (~60 LUT4). A 4-counter configuration halves this. This is the largest v1.1 item and can be cut to 4 counters if the LUT budget is tight (§15).
**Verification:** each event stimulated by a directed test with a golden-model-predicted count; `MODE = 1` max tracking; U/K filtering; inhibit; User read permission via `cnt_uen`.

---

## 9. v1.2 "DSP & Numerics" Extensions

**Benchmark gate:** before v1.2 is frozen, the following kernels MUST be measured on the golden model (cycle-accurate mode) against v1.0 code, and each extension MUST show the stated minimum gain or be dropped:

| Kernel | Metric | v1.0 Baseline (to measure) | Gate |
| :--- | :--- | :--- | :--- |
| 64-tap Q15 FIR, 256 samples | cycles/sample | `examples/dsp_fir_demo.s` | ≥ 30% fewer with `Zlp` + `Zdsp` |
| 256-point Q15 radix-2 FFT | total cycles | new benchmark | ≥ 20% fewer with `Zdsp` (complex MAC) |
| Biquad IIR cascade (4 stages, Q31) | cycles/sample | new benchmark | ≥ 15% fewer with `mfaccr` |
| 3×3 Kalman update (FP32) | cycles + max ULP error | new benchmark | ≥ 25% fewer and lower error with `Zfma` |
| 8-bit image threshold + sum (64×64) | cycles | new benchmark | ≥ 2× with SIMD8 |

### 9.1 `Zdsp` — DSP v2 (23 Instructions, 1 CSR)

#### 9.1.1 Sticky Status: `dspcsr` (`0x0A3`, U, RW)

| Bit | Field | Set When |
| :---: | :--- | :--- |
| `0` | `SAT` | Any saturating instruction (v1.0 `Zfx` **and** `Zdsp`) clips its result |
| `1` | `ACCOVF` | A `macc`/`msub`/`dot16*a` result overflows the signed 64-bit accumulator |
| `31:2` | reserved | WPRI |

Cleared only by software. Plasma stores `dspcsr` in the existing spare word `MS32_CTX_PAD` (offset 140) of the 144-byte frame, so **the frame size does not change**.

#### 9.1.2 Instructions

| Mnemonic | Encoding | Syntax | Semantics | Lat |
| :--- | :--- | :--- | :--- | :---: |
| `qshl` | `R` `0x04` `f11=0x020` | `qshl rd, rs1, rs2` | `GPR[rd] <- sat32(s32(GPR[rs1]) << (GPR[rs2] & 31))` | 1 |
| `srar` | `R` `0x04` `f11=0x021` | `srar rd, rs1, rs2` | `sh = GPR[rs2] & 31; GPR[rd] <- sh ? s32((s33(GPR[rs1]) + (1 << (sh-1))) >>a sh) : GPR[rs1]` | 1 |
| `qneg` | `R` `0x04` `f11=0x022`, `rs2=0` | `qneg rd, rs1` | `GPR[rd] <- sat32(-s32(GPR[rs1]))` (`INT_MIN → INT_MAX`) | 1 |
| `qabs` | `R` `0x04` `f11=0x023`, `rs2=0` | `qabs rd, rs1` | `GPR[rd] <- sat32(\|s32(GPR[rs1])\|)` | 1 |
| `dot16a` | `R` `0x04` `f11=0x024`, `rd=0` | `dot16a rs1, rs2` | `ACC <- ACC + s16(rs1.lo)·s16(rs2.lo) + s16(rs1.hi)·s16(rs2.hi)` | 2 |
| `dot16sa` | `R` `0x04` `f11=0x025`, `rd=0` | `dot16sa rs1, rs2` | `ACC <- ACC + s16(rs1.lo)·s16(rs2.lo) − s16(rs1.hi)·s16(rs2.hi)` | 2 |
| `dot16xa` | `R` `0x04` `f11=0x026`, `rd=0` | `dot16xa rs1, rs2` | `ACC <- ACC + s16(rs1.lo)·s16(rs2.hi) + s16(rs1.hi)·s16(rs2.lo)` | 2 |
| `add8` | `R` `0x04` `f11=0x030` | `add8 rd, rs1, rs2` | 4 lanes: `rd.b[k] <- rs1.b[k] + rs2.b[k]` (wrap) | 1 |
| `sub8` | `R` `0x04` `f11=0x031` | `sub8 rd, rs1, rs2` | 4 lanes, wrap | 1 |
| `qadd8` | `R` `0x04` `f11=0x032` | `qadd8 rd, rs1, rs2` | 4 lanes, signed saturate to `[-128, 127]` | 1 |
| `qsub8` | `R` `0x04` `f11=0x033` | `qsub8 rd, rs1, rs2` | 4 lanes, signed saturate | 1 |
| `qaddu8` | `R` `0x04` `f11=0x034` | `qaddu8 rd, rs1, rs2` | 4 lanes, unsigned saturate to `[0, 255]` | 1 |
| `qsubu8` | `R` `0x04` `f11=0x035` | `qsubu8 rd, rs1, rs2` | 4 lanes, unsigned saturate (floor 0) | 1 |
| `pkbb16` | `R` `0x04` `f11=0x038` | `pkbb16 rd, rs1, rs2` | `GPR[rd] <- {rs1[15:0], rs2[15:0]}` | 1 |
| `pkbt16` | `R` `0x04` `f11=0x039` | `pkbt16 rd, rs1, rs2` | `GPR[rd] <- {rs1[15:0], rs2[31:16]}` | 1 |
| `pktb16` | `R` `0x04` `f11=0x03A` | `pktb16 rd, rs1, rs2` | `GPR[rd] <- {rs1[31:16], rs2[15:0]}` | 1 |
| `pktt16` | `R` `0x04` `f11=0x03B` | `pktt16 rd, rs1, rs2` | `GPR[rd] <- {rs1[31:16], rs2[31:16]}` | 1 |
| `sat` | `SH` `0x05` `f6=0x12` | `sat rd, rs1, n` (1–32) | `imm5a = n−1`; clamp `s32(rs1)` to `[−2^(n−1), 2^(n−1)−1]` | 1 |
| `usat` | `SH` `0x05` `f6=0x13` | `usat rd, rs1, n` (0–31) | `imm5a = n`; clamp `s32(rs1)` to `[0, 2^n − 1]` | 1 |
| `qshli` | `SH` `0x05` `f6=0x14` | `qshli rd, rs1, sh` | `GPR[rd] <- sat32(s32(rs1) << sh)` | 1 |
| `srari` | `SH` `0x05` `f6=0x15` | `srari rd, rs1, sh` | rounding arithmetic shift right by immediate (as `srar`) | 1 |
| `mfaccr` | `SH` `0x05` `f6=0x16`, `rs1=0` | `mfaccr rd, sh` (0–63) | `sh = {imm5b[0], imm5a}`; `GPR[rd] <- sat32(sh ? (ACC + (1 << (sh−1))) >>a sh : ACC)` | 2 |
| `mfaccs` | `SH` `0x05` `f6=0x17`, `rs1=0` | `mfaccs rd, sh` (0–63) | `GPR[rd] <- sat32(ACC >>a sh)` (no rounding) | 2 |

For `mfaccr`/`mfaccs`, `imm5b[4:1]` MUST be 0. All saturating instructions set `dspcsr.SAT` when they clip. Traps: none (except `EXC_ILLEGAL_INSTR` for nonzero fixed fields).

#### 9.1.3 Complex Multiply-Accumulate (FFT Butterfly Core)
With `x = {xi, xr}` and `w = {wi, wr}` packed as Q15 pairs:
```asm
; real part: xr·wr − xi·wi      imag part: xr·wi + xi·wr
clracc
dot16sa  x, w            ; ACC = xr·wr − xi·wi
mfaccr   t0, 15          ; Q30 → Q15 with rounding + saturation
clracc
dot16xa  x, w            ; ACC = xr·wi + xi·wr
mfaccr   t1, 15
pkbb16   y, t1, t0       ; y = {imag, real}
```
v1.0 needs 4 × `q15mul` + `qsub` + `qadd` + 2 shifts/packs for the same result and has no rounding.

**Hardware:** `dot16*a` reuse the two 18×18 DSP slices already assigned to `dot16`, plus a sign-select on the second product. SIMD8 ≈ 150 LUT4 (carry-chain splitting). `sat`/`usat` ≈ 80 LUT4. `mfaccr` needs a 64→32 arithmetic right shifter with rounding and saturation, ≈ 450 LUT4 single-cycle; a 2-cycle implementation (shift by 8 per sub-step) costs ≈ 150 LUT4 and is allowed because the published latency is 2.
**Verification:** exhaustive 8-bit lane saturation tables (256 × 256 per lane op), `INT_MIN` cases for `qneg`/`qabs`, `sat`/`usat` at every `n`, `mfaccr` with `sh ∈ {0, 1, 15, 31, 32, 63}` and ACC at ±2^63 boundaries, `SAT` sticky behaviour, `ACCOVF` detection.

### 9.2 `Zlp` — Zero-Overhead Hardware Loops (3 Instructions, 6 CSRs, New Format `LP`)

**Motivation (`G-16`):** a FIR inner loop of 4 MACs pays `addi` + `bne` + 1–2 taken-branch cycles every iteration (~40% overhead). Hardware loops remove all of it and make loop timing exactly `count × body_cycles`, which also simplifies WCET analysis.

#### 9.2.1 Architectural State
Two loop levels (`L = 0` outer, `L = 1` inner), each with `lp_start`*L*, `lp_end`*L* (address of the **last** instruction of the body), `lp_count`*L* (remaining iterations). All are User-accessible CSRs (like `acc_lo`). Any change sets `PSW.LP_DIRTY`.

#### 9.2.2 Instructions

| Mnemonic | Encoding | Syntax | Semantics | Lat |
| :--- | :--- | :--- | :--- | :---: |
| `lp.setup` | `LP` `0x1B`, `subop=0` | `lp.setup L, rs1, end_label` | `LP_START[L] <- PC + 4; LP_END[L] <- PC + 4·uimm16; LP_COUNT[L] <- GPR[rs1]; if GPR[rs1] == 0: PC <- LP_END[L] + 4 else PC <- PC + 4` | 1 (2 if count = 0) |
| `lp.setupi` | `LP` `0x1B`, `subop=1` | `lp.setupi L, count, end_label` | As `lp.setup` with `count = uimm10` (0–1023), `end = PC + 4·uimm11` | 1 (2 if count = 0) |
| `lp.clear` | `LP` `0x1B`, `subop=2` | `lp.clear L` | `LP_COUNT[L] <- 0` (disarm) | 1 |

Encoding constraints: `uimm16 ≥ 1` (`uimm11 ≥ 1`), i.e. the body has at least one instruction. Otherwise `EXC_ILLEGAL_INSTR`, `einfo = 7`. `subop` values 3–15 are reserved. For `lp.clear`, bits `[20:0]` MUST be 0.

#### 9.2.3 Loop-Back Rule (Normative)
After an instruction at address `A` retires **and its sequential next PC would be `A + 4`** (i.e. it is not a taken branch/jump, not a trap, not `ERET`):
```text
for L in (1, 0):                          ; inner level has priority
    if LP_COUNT[L] != 0 and A == LP_END[L]:
        if LP_COUNT[L] >= 2:
            LP_COUNT[L] <- LP_COUNT[L] - 1
            next_PC <- LP_START[L]
            stop                          ; only one level loops back per instruction
        else:                             ; last iteration
            LP_COUNT[L] <- 0              ; fall through, then test the outer level
```
Consequences:
- An inner and an outer loop MAY share the same end address; the inner loop finishes first, then the outer loop is evaluated on the same instruction.
- A taken branch at `LP_END` wins; no loop-back happens on that instruction.
- An early exit (`break`) leaves the loop **armed**. Compilers MUST emit `lp.clear L` on every early-exit path (the assembler warns when it can see a branch out of a loop body that lacks one).
- **Interrupts/traps:** precise. If an interrupt is taken after the `LP_END` instruction retires, `EPC` is the loop-back target (`LP_START`) and `LP_COUNT` is already decremented. `ERET` resumes the loop transparently.
- Nesting deeper than 2 levels uses software loops for the outer levels.

#### 9.2.4 Example: 64-Tap FIR Inner Loop
```asm
    lp.setupi 1, 16, 1f          ; 16 iterations × 4 taps
    lw        t0, 0(a1)          ; x[n..n+1]
    lw        t1, 0(a2)          ; h[k..k+1]
    dot16a    t0, t1
    lw        t2, 4(a1)
    lw        t3, 4(a2)
    addi      a1, a1, 8
    addi      a2, a2, 8
1:  dot16a    t2, t3             ; LP_END — loops back with zero overhead
    mfaccr    a0, 15
```

#### 9.2.5 Context Switch (Lazy)
`EPSW.LP_DIRTY` tells Plasma whether the outgoing task touched loop state since the kernel last cleared the bit. Only then are the 6 loop CSRs (24 bytes) saved, in a per-TCB extension area (not the 144-byte frame).

**Hardware:** 2 × (start, end, count) = 192 FF; two 30-bit equality comparators on the **fetch** PC in `IF` (≈40 LUT4); count decrementers (≈64 LUT4). `IF` predicts the loop-back from a speculative copy of the count, and `WB` holds the architectural copy; a flush resynchronises them. Total ≈ 200 LUT4, 220 FF. Watch `IF` timing: the comparator sits in the next-PC mux path.
**Verification:** count ∈ {0, 1, 2, 1023, 2^32−1}; body length 1 (a single instruction looping on itself); shared end address; interrupt at every body position including `LP_END`; trap inside the body; early exit with and without `lp.clear`; `LP_DIRTY` set/clear; nested-loop fuzz template.

### 9.3 `Zldx` — Indexed Loads (5 Instructions + `flwx` With `F`)

**Motivation (`G-07`):** table lookups (`lut[i]`) and struct-of-arrays access. Indexed **stores** would need 3 GPR reads and are rejected (§12); indexed **loads** fit 2R1W.

| Mnemonic | `ldop` | Syntax | Semantics | Lat |
| :--- | :---: | :--- | :--- | :---: |
| `lbx` | 0 | `lbx rd, rs1, rs2, scale` | `EA = GPR[rs1] + (GPR[rs2] << scale); GPR[rd] <- sext(MEM8[EA])` | 2 |
| `lbux` | 1 | `lbux rd, rs1, rs2, scale` | `zext(MEM8[EA])` | 2 |
| `lhx` | 2 | `lhx rd, rs1, rs2, scale` | `sext(MEM16[EA])` | 2 |
| `lhux` | 3 | `lhux rd, rs1, rs2, scale` | `zext(MEM16[EA])` | 2 |
| `lwx` | 4 | `lwx rd, rs1, rs2, scale` | `MEM32[EA]` | 2 |
| `flwx` | 5 | `flwx frd, rs1, rs2, scale` | `FPR[rd] <- MEM32[EA]` (requires `F` + `FPU_EN`) | 2 |

`scale ∈ {0, 1, 2, 3}`; assembler alias `lw rd, (rs1, rs2 << 2)`. Traps: identical to the corresponding base load (`EXC_LOAD_MISALIGN`, `EXC_LOAD_FAULT`, `EXC_MPU_FAULT`, `EXC_BUS_TIMEOUT`); `ETVAL` = `EA`.
**Hardware:** 2-bit shift on the `rs2` operand into the existing AGU adder (≈40 LUT4) plus decode.
**Verification:** all scales, negative indices (wrap), misaligned EA, MPU boundary straddle, `flwx` with `FPU_EN = 0` → `einfo = 1`.

### 9.4 `Zfma` — Fused Multiply-Add (4 Instructions, New Format `R4`)

| Mnemonic | `fop` | Semantics (single rounding) |
| :--- | :---: | :--- |
| `fmadd.s` | 0 | `FPR[rd] <- round(FPR[rs1]·FPR[rs2] + FPR[rs3])` |
| `fmsub.s` | 1 | `FPR[rd] <- round(FPR[rs1]·FPR[rs2] − FPR[rs3])` |
| `fnmsub.s` | 2 | `FPR[rd] <- round(−(FPR[rs1]·FPR[rs2]) + FPR[rs3])` |
| `fnmadd.s` | 3 | `FPR[rd] <- round(−(FPR[rs1]·FPR[rs2]) − FPR[rs3])` |

- **Rounding mode field `rm`** (`[3:1]`): `0` RNE, `1` RTZ, `2` RDN, `3` RUP, `4` RMM, `7` dynamic (`FCSR.RM`); `5`/`6` → `EXC_ILLEGAL_INSTR`. This is the first MS32 FP instruction with a static rounding mode. A follow-up proposal (RFC) should add static `rm` to `fcvt.w.s`, since `F` v1.0 uses `FCSR.RM` only.
- **Flags:** IEEE-754-2019 fused semantics. `NV` for `∞ × 0 + c` **even when `c` is a quiet NaN** (implementation choice made normative to remove ambiguity), and for `∞ − ∞` after the product; `OF`/`UF`/`NX` from the single final rounding.
- Gated by `EXT_MASK.F`, `EXT_MASK.Zfma` and `PSW.FPU_EN` (disabled → `EXC_ILLEGAL_INSTR`, `einfo = 1`).
- **Latency:** 4 cycles (reference), pipelined.

**Hardware:** the FPR file needs a 3rd read port. With Gowin distributed RAM this means replicating the 32×32 FPR bank (+1 Kbit S-SRAM, negligible). The fused datapath (24×24 mantissa product + 74-bit aligned add + normaliser) costs ≈ +3–4 k LUT4 over a non-fused `F` unit and 2 additional DSP slices. This is the most expensive v1.2 item and stays **optional** inside the optional `F` profile.
**Verification:** IEEE-754 FMA test vectors (Berkeley TestFloat-style generator run against the golden model with Python `decimal`/exact rational reference), all rounding modes, subnormals, signed zeros (`(+0 × −x) + +0`), NaN propagation, `NV` on `∞·0+qNaN`.

### 9.5 `Zfhmin` — Half-Precision Conversion (2 Instructions)

| Mnemonic | Encoding | Semantics |
| :--- | :--- | :--- |
| `fcvt.s.h` | `R` `0x32` `f11=0x020`, `rs2=0` | `FPR[rd] <- f32(f16(FPR[rs1][15:0]))` (exact; signalling NaN → `NV`) |
| `fcvt.h.s` | `R` `0x32` `f11=0x021`, `rs2=0` | `FPR[rd] <- {16'h0000, f16_round(FPR[rs1], FCSR.RM)}` |

No `flh`/`fsh` instructions: half-precision data moves with `lhu`/`sh` + `fmv.w.x`/`fmv.x.w`. That deliberately saves two primary opcodes for 1 extra instruction per load/store, which is acceptable because fp16 here is a *storage* format (sensor and ML weights), not an arithmetic one.
**Hardware:** ≈ 200 LUT4. **Latency:** 2.

---

## 10. v1.3 "Memory System, Security, Reliability & Debug" Extensions

### 10.1 `Zcbo` — Cache-Block Management & Prefetch (7 Instructions, `cache_info` CSR)

**Motivation (`G-18`):** the v1.0 MPU already has a `CACHE` attribute, and Nucleus phase B.5 adds SDRAM and XIP Flash, which need caches to be usable. DMA into cached memory and code loaded into cached RAM need explicit maintenance.

| Mnemonic | `cmop` | Syntax | Semantics | Permission Check | Priv |
| :--- | :---: | :--- | :--- | :--- | :---: |
| `cbo.clean` | 0 | `cbo.clean imm(rs1)` | Write back the D-cache block containing `EA` if dirty; keep it valid | as store | U/K |
| `cbo.inval` | 1 | `cbo.inval imm(rs1)` | Discard the block (dirty data is lost) | as store | **K** |
| `cbo.flush` | 2 | `cbo.flush imm(rs1)` | Clean + invalidate | as store | U/K |
| `cbo.zero` | 3 | `cbo.zero imm(rs1)` | Store zeros to the whole aligned block of `2^cache_info[23:20]` bytes | as store | U/K |
| `prefetch.i` | 8 | `prefetch.i imm(rs1)` | Hint: fetch the I-cache block | none (never faults) | U/K |
| `prefetch.r` | 9 | `prefetch.r imm(rs1)` | Hint: fetch the D-cache block for reading | none | U/K |
| `prefetch.w` | 10 | `prefetch.w imm(rs1)` | Hint: fetch the block in a writable state | none | U/K |

- `EA = GPR[rs1] + sext(imm16)`; the block is the one containing `EA` (no alignment requirement).
- Permission failures raise `EXC_STORE_FAULT` / `EXC_MPU_FAULT` with `ETVAL = EA`. `cbo.inval` in User mode raises `EXC_PRIV_VIOLATION` (`einfo = 18`), because invalidating could expose stale data or discard another task's writes.
- **Cacheless implementations** (current Nucleus TCM-only build): `clean`/`flush`/`inval` are NOPs **after** the permission check (so software behaves the same everywhere), `cbo.zero` performs the zero stores, and prefetches are NOPs.
- **Ordering:** CMOs are ordered like stores with respect to `fence`. DMA contract: `cbo.clean` the range, then `fence w, o` before starting a device read; after a device write completes, `fence i, r`, then `cbo.inval` the range.
- **Code loading:** write code → `cbo.clean` range → `fence.i`.
- `cmop` values 4–7 and 11–31 are reserved.

**Verification:** permission matrix (U/K × R/W/X region attributes), `cbo.zero` block alignment for EAs inside the block, cacheless-NOP equivalence, DMA coherence scenario in the golden model with an explicit cache model enabled.

### 10.2 `Zcrc` — Carry-Less Multiply & CRC (9 Instructions)

**Motivation (`G-19`):** the `MS32X` container header carries a CRC32, `HIL_LINK` frames need integrity checks, and the Stage-1 boot ROM verifies firmware images. Byte-wise table-driven CRC in software costs ≈ 8–10 cycles/byte and a 1 KB table.

| Mnemonic | `f11` (op `0x03`) | Semantics | Lat |
| :--- | :---: | :--- | :---: |
| `clmul` | `0x050` | `GPR[rd] <- clmul(rs1, rs2)[31:0]` | 1–4 (fixed per impl.) |
| `clmulh` | `0x051` | `GPR[rd] <- clmul(rs1, rs2)[63:32]` | 1–4 |
| `clmulr` | `0x052` | `GPR[rd] <- clmul(rs1, rs2)[62:31]` | 1–4 |
| `crc32.b` | `0x058` | `GPR[rd] <- crc_update(GPR[rs1], GPR[rs2][7:0], 0xEDB88320)` | 1 |
| `crc32.h` | `0x059` | 16-bit data step, same polynomial | 1 |
| `crc32.w` | `0x05A` | 32-bit data step | 1–2 |
| `crc32c.b` | `0x05B` | Castagnoli `0x82F63B78`, 8-bit step | 1 |
| `crc32c.h` | `0x05C` | 16-bit step | 1 |
| `crc32c.w` | `0x05D` | 32-bit step | 1–2 |

- **CRC convention:** reflected (LSB-first) as in IEEE 802.3 / zlib (`crc32`) and iSCSI / ext4 (`crc32c`). The instruction performs only the state update; the initial value (`0xFFFFFFFF`) and final XOR are software's job, so any CRC-32 variant that differs only in init/xorout is supported.
- Each implementation fixes its latency, which MUST NOT depend on operand values (`INV-5`). It is reported in the implementation datasheet.

```asm
; zlib-compatible CRC32 of a word-aligned buffer (a0 = ptr, a1 = word count) → a0
    li      t0, -1
    lp.setup 0, a1, 1f
    lw      t1, 0(a0)
    addi    a0, a0, 4
1:  crc32.w t0, t0, t1           ; 1 word / 3 cycles with Zlp (vs ~40 cycles in software)
    nor     a0, t0, zero         ; final XOR with 0xFFFFFFFF
```
**Hardware:** single-cycle 32-bit parallel CRC per polynomial ≈ 250–350 LUT4 (two polynomials ≈ 600); the byte variants are subsets of it. `clmul`: iterative 4-bit/step (8 cycles is too slow; implement 4 cycles at 8 bits/step) ≈ 250 LUT4, or single-cycle ≈ 1,100 LUT4.
**Verification:** CRC check values (`"123456789"` → `0xCBF43926` for crc32, `0xE3069283` for crc32c), random buffers against Python `zlib.crc32`, `clmul` against a software reference.

### 10.3 `Zkn` — AES-32 & SHA-256 Assist (8 Instructions)

**Motivation (`G-20`):** authenticated secure boot and authenticated HIL frames. Table-based AES leaks timing through memory access; these instructions are constant-time by construction.

| Mnemonic | Encoding (op `0x03`) | Semantics | Lat |
| :--- | :--- | :--- | :---: |
| `sha256sig0` | `f11=0x060`, `rs2=0` | `ror(x,7) ^ ror(x,18) ^ (x >> 3)` | 1 |
| `sha256sig1` | `f11=0x061`, `rs2=0` | `ror(x,17) ^ ror(x,19) ^ (x >> 10)` | 1 |
| `sha256sum0` | `f11=0x062`, `rs2=0` | `ror(x,2) ^ ror(x,13) ^ ror(x,22)` | 1 |
| `sha256sum1` | `f11=0x063`, `rs2=0` | `ror(x,6) ^ ror(x,11) ^ ror(x,25)` | 1 |
| `aes32esi rd, rs1, rs2, bs` | `f11=0x080 + bs` | `rd <- rs1 ^ rol32(zext32(SBOX(rs2.byte[bs])), 8·bs)` | 1 |
| `aes32esmi rd, rs1, rs2, bs` | `f11=0x084 + bs` | `rd <- rs1 ^ rol32(MixColumnByte(SBOX(rs2.byte[bs])), 8·bs)` | 1 |
| `aes32dsi rd, rs1, rs2, bs` | `f11=0x088 + bs` | inverse S-box, no mix | 1 |
| `aes32dsmi rd, rs1, rs2, bs` | `f11=0x08C + bs` | inverse S-box + inverse MixColumn byte | 1 |

AES-128 encryption needs 16 `aes32esmi` + 4 round-key `xor` per round, ≈ 250 cycles/block with round keys in TCM, versus typically 1,500+ cycles/block for constant-time (bitsliced, table-free) software on a 32-bit core.
**Hardware:** forward + inverse S-box (shared affine transform) ≈ 250 LUT4, MixColumn byte ≈ 60 LUT4, SHA sigma functions ≈ 130 LUT4.
**Verification:** FIPS-197 AES known-answer tests, FIPS-180-4 SHA-256 vectors, full 256-entry S-box sweep for every `bs`.

### 10.4 `Smpu2` — MPU v2 (3 CSRs)

| Feature | Definition |
| :--- | :--- |
| **16 regions** | `MPU_CFG.NUM_REGIONS` encoding `0` now means **16** (the value 0 was meaningless before). Regions 0–7 keep their direct CSRs; regions 0–15 are all reachable through the `mpu_rnr` / `mpu_rbase` / `mpu_rlimit` window. Lowest index still wins. |
| **`PXN` – Privileged Execute Never** (`MPU_LIMIT[0]`) | Kernel instruction fetch from this region raises `EXC_MPU_FAULT` (kind = Execute) when `KMPU_EN = 1`. Blocks the classic "kernel jumps into user-writable memory" exploit. |
| **`DEVICE`** (`MPU_LIMIT[1]`) | The region gets MMIO semantics (strongly ordered, non-speculative, uncached) even outside `0xF000_0000`, e.g. for FPGA fabric accelerators mapped into `EXT_SDRAM` space. |
| **`WT` – Write-Through** (`MPU_LIMIT[2]`) | Cache policy hint when `CACHE = 1`. |
| `MPU_LIMIT[7:3]` | Reserved (WPRI, per `C-03`). |

`LOCK` freezes `mpu_rbase`/`mpu_rlimit` writes for that region through the window as well.
**Hardware:** +8 base/limit comparator pairs (≈ 400 LUT4, 384 FF) for 16 regions; PXN/DEVICE/WT ≈ 30 LUT4. Implementations may keep 8 regions and still provide `PXN`/`DEVICE`.

### 10.5 `Sras` — Reliability, Availability, Serviceability (4 CSRs)

**Motivation (`G-22`):** a credible path to IEC 61508 SIL 2 / ISO 26262 ASIL B claims needs detected, reported and *testable* memory errors. SEUs in FPGA block RAM are a real failure mode.

| CSR | Layout |
| :--- | :--- |
| `ras_status` (`0x0C0`, RW1C) | `[0]` `CE` corrected error seen, `[1]` `UE` uncorrectable, `[2]` `OVF` more than one error since clear, `[7:4]` `SRC` (1 GPR file, 2 FPR file, 3 ITCM, 4 DTCM, 5 BOOT_ROM, 6 bus/interconnect, 7 lockstep compare), `[31:16]` saturating CE count |
| `ras_addr` (`0x0C1`, RO) | Physical address (memories) or register index (register files) of the last error |
| `ras_ctl` (`0x0C2`, RW) | `[0]` `CE_IRQ_EN` (raise the platform RAS IRQ on CE), `[1]` `UE_NMI_EN` (UE → `NMI_ECC_UE`; if 0, UE → `EXC_LOAD_FAULT`/`EXC_INSTR_FAULT`), `[2]` `SCRUB_EN` (background scrubber for TCM) |
| `ras_inject` (`0x0C3`, RW) | `[0]` inject 1-bit error on next write, `[1]` inject 2-bit error, `[7:4]` target `SRC`, `[31]` `LOCK` (W1S until reset). **Fault injection is an architectural feature** so diagnostic coverage can be *demonstrated* in the field and in the compliance suite. |

**Platform recommendation for Nucleus:** SEC-DED (39,32) on ITCM/DTCM (B-SRAM width 36 → use 2 blocks per 32+7 bits, or 18-bit-wide parity-only for a low-cost variant), parity on the GPR file, optional **dual-core lockstep** (two cores, 2-cycle delayed, comparator → `NMI_LOCKSTEP`). The dual-board HIL setup can emulate cross-board lockstep for fault-injection experiments before the area exists on one device.

### 10.6 `Sdbg2` — Debug v2 (1 CSR + External Debug Specification)

**Trigger extensions (in `tdata1`, using the bits reserved by `C-03`):**

| Bits | Field | Meaning |
| :---: | :--- | :--- |
| `[5]` | `K` | Match in Kernel mode |
| `[6]` | `U` | Match in User mode |
| `[10:7]` | `MATCH` | `0` equal, `1` masked (`tdata3` = mask), `2` `≥`, `3` `<` |
| `[11]` | `CHAIN` | Fire only if the next trigger also matches (address **range** = two chained triggers with `≥`/`<`) |
| `[13]` | `DVAL` | Load/store data value must equal `tdata3` (when `MATCH ≠ 1`) |
| `[31:28]` `TYPE` | new values | `3` instruction count (`tdata2` = count, fires when it reaches 0), `4` interrupt trigger (`tdata2` = IRQ mask), `5` exception trigger (`tdata2` = ECAUSE code mask) |

`tinfo` (`0x7A4`, RO) reports the supported types for the selected trigger. `tselect` is WARL: writing `0xF` and reading back gives the highest implemented index.

**External Debug Specification (`MS32-EDS` v1.0, separate document):**
- **Transport:** IEEE 1149.1 JTAG TAP. IR 5 bits: `IDCODE = 0x01`, `DTMCS = 0x10`, `DMI = 0x11`, `BYPASS = 0x1F`. DMI: 7-bit address, 32-bit data, 2-bit op. The transport layer deliberately follows the widely used JTAG-DTM/DMI layout so that existing JTAG probes and OpenOCD's transport code can be reused. **Hart-level semantics are MS32-specific and need an OpenOCD MS32 target driver** (work item in §14).
- **Debug Module registers:** `data0–1` (`0x04`–`0x05`), `dmcontrol` (`0x10`: `haltreq`, `resumereq`, `ndmreset`, `dmactive`, `hartsel`), `dmstatus` (`0x11`), `abstractcs` (`0x16`), `command` (`0x17`: access-register with regno `0x0000`–`0x0FFF` = CSR, `0x1000`–`0x101F` = GPR, `0x1020`–`0x103F` = FPR), `progbuf0–3` (`0x20`–`0x23`), `sbcs`/`sbaddress0`/`sbdata0` (`0x38`/`0x39`/`0x3C`).
- **System-bus access while running**: lets a debugger watch Plasma kernel data structures live without halting the RTOS. This is essential for debugging real-time systems.
- **Debug mode:** entered via `haltreq`, a trigger with `ACTION = 1`, `break` with `DCSR.EBREAKK/U`, or `DCSR.STEP`. Uses the existing `dcsr`/`dpc`/`dscratch`. Program-buffer execution ends with `break`, which returns control to the Debug Module.

### 10.7 `Ztrace` — Instruction Trace Encoder (Platform MMIO)

**Motivation (`G-23`):** non-intrusive tracing is the only way to debug timing-dependent RTOS bugs. Printf over UART changes the timing it tries to observe.

- **Control block:** `TRACE` at `0xF000_9000` (Platform Spec): `TR_CTL` (enable, mode, filter U/K), `TR_STATUS`, `TR_BUF_BASE`, `TR_BUF_SIZE`, `TR_WPTR`, `TR_SYNC_PERIOD`.
- **Packets** (variable-length, byte-aligned):

| Packet | Emitted On | Payload |
| :--- | :--- | :--- |
| `SYNC` | Start, every `TR_SYNC_PERIOD` branches, after a buffer overflow | Full PC, `PRIV`, `CYCLE` low 32 |
| `BMAP` | Every 31 conditional branches, or before any other packet | Taken/not-taken bit map |
| `IND` | `jalr`, `ERET`, `eretn` | Target-address delta (compressed) |
| `TRAP` | Trap / interrupt / NMI entry | ECAUSE/NCAUSE, EPC delta |
| `LPEXIT` | `Zlp` loop exhausted early by trap | Level, count |
| `TS` | Optional, every N cycles | Cycle delta |

- **Sinks:** on-chip circular buffer in B-SRAM (reference: 2 × 18 Kbit blocks = 4 KB), or **streaming over `HIL_LINK` to the second Tang Primer 25K board**, which acts as a trace capture probe. That is a direct use of the dual-board setup.
- **Decoder:** `manuscript trace-decode trace.bin --elf firmware.elf` rebuilds the full executed-PC stream from the ELF image plus packets, and can emit a commit-style JSONL that `manuscript cosim` compares against the golden model.

**Hardware:** ≈ 600–900 LUT4 encoder + 2 B-SRAM blocks.

---

## 11. v2.0 — Major (Breaking or Structural) Updates

v2.0 is gated on **real silicon data from 2 × Tang Primer 25K running v1.x**: LUT/Fmax reports, measured interrupt latencies (`Zhpm` events `0x0A`/`0x0B`) and benchmark profiles. No v2.0 item is frozen before that data exists.

**Compatibility promise for v2.0:** no v1.x encoding changes meaning. A v2.0 core runs every v1.x binary unchanged. v2.0 features are opt-in (new `VTBASE` mode, new opcodes, new `PSW` bits). `ISA_ID` becomes `0x4D532000`. Objects using v2.0 features carry `e_flags[31:28] = 2`.

### 11.1 `Shcs` — Hardware Context Stacking & C-Language Interrupt Handlers

**Motivation (`G-25`):** in v1.x every ISR starts with an assembly wrapper that saves caller-saved registers. Hardware stacking lets ISRs be plain EABI-compliant C functions, makes interrupt-entry cost a hardware constant, and enables true tail-chaining and late-arrival.

| Aspect | Specification |
| :--- | :--- |
| Enable | `VTBASE.MODE = 3` (address table + stacking) |
| Hardware frame | 20 words / **80 bytes**, pushed onto the kernel stack (after `AUTO_SP_SWAP`): `EPC`, `EPSW`, `ra`, `t0`–`t2`, `a0`–`a5`, `t3`–`t9`, 1 pad word |
| Handler | A normal C function. It returns with `ret` to a magic `EXC_RETURN` address (`0xFFFF_FFxx`), inside the MMIO window, which is never executable, so the fetch is unambiguous and triggers hardware unstacking |
| Tail-chaining | Pending eligible IRQ at unstack time → skip pop + push, vector directly (≈ 6 cycles) |
| Late arrival | A higher-priority IRQ arriving during stacking takes the vector; stacking is not repeated |
| Faults during stacking | → `NMI_DOUBLE_FAULT` (aux = `EXC_STORE_FAULT` / `EXC_MPU_FAULT` / `EXC_STACK_LIMIT`) |
| Lazy FP stacking | If `PSW.FPU_EN = 1`, reserve FP frame space and store FPRs only when the handler executes its first FP instruction |
| Latency | Reference: ≈ 20 cycles of stacking on a single-ported DTCM. Entry-to-C-code is about the same as v1.x entry + software prologue, but **fixed by hardware** |
| Why major | Redefines the trap model, the EABI interrupt contract and the Plasma port. It is binary compatible (opt-in), so the ARB may reclassify it as `v1.4` if silicon data shows it fits |

### 11.2 `Zcmp` — Push/Pop Multiple (Opcode `0x1C`)

```text
 31    26 25   21 20   16 15                              0
┌────────┬───────┬───────┬────────────────────────────────┐
│  0x1C  │ subop │ rlist │   spimm16 (extra frame, ×16 B) │   subop: 0 push 1 pop 2 popret 3 popretz
└────────┴───────┴───────┴────────────────────────────────┘   rlist: 0 = {ra}, n = {ra, s0..s(n-1)}, n ≤ 11
```
- Micro-sequenced: one memory access per cycle. It violates `INV-3` (it writes multiple registers), hence v2.0.
- **Restartability:** `sp` is updated last, so an interrupt or fault mid-sequence abandons the instruction (`EPC` = the instruction) and it re-executes idempotently. Partially loaded `s` registers of an abandoned `pop` are overwritten on re-execution, and the spec says so explicitly.
- The callee-saved set is non-contiguous (`s0`=`r8`, `s1`=`r9`, `s2`–`s9`=`r16`–`r23`, `s10`=`r30`); the sequencer uses a fixed 12-entry table.
- Expected code-size gain 8–15% on function-heavy code (to be measured once the compiler exists).

### 11.3 `Zpi` — Post-Increment Loads/Stores (Opcodes `0x16`/`0x17`)
- Post-increment **loads** write `rd` and `rs1`: 2 GPR writes, which breaks `INV-3`. Options: (a) a live-value-table dual-write-port GPR file (2 × S-SRAM banks + 32-entry LVT, ≈ 150 LUT4, Fmax risk on writeback), or (b) cracking into two micro-ops (no performance gain on a scalar pipeline, only code size).
- Post-increment **stores** read 2 / write 1, but the write address comes from `[20:16]`, which breaks `INV-2` (a write-address mux).
- **Decision rule:** adopt only if, after `Zlp` + `Zldx`, the FIR/FFT benchmarks still show ≥ 10% from address-update overhead. Otherwise reject and release the two opcodes back to the reserve.

### 11.4 `Smp` — Multi-Hart Support & Formal Memory Model

| Work Item | Content |
| :--- | :--- |
| Formal memory model | Axiomatic definition of `MS32-WMO` (preserved program order, fences, `.aq`/`.rl`, `LR`/`SC`, MMIO strong order) in a herd7-style `.cat` model + prose |
| Litmus suite | MP, SB, LB, IRIW, WRC, 2+2W, R, S, CoRR, CoWW, plus `LR`/`SC` and AMO variants, run on the golden model (multi-hart mode) and on RTL |
| Hart control block `HCTL` (`0xF000_A000`) | `IPI_SET`/`IPI_CLR` (sets `IRQ_PEND[1]` of the target hart), `HART_BOOT[h]` (start address), `HART_RESET[h]`, `HART_STATUS` |
| Per-hart state | All CSRs are per-hart; `TIME` is shared, `TIMECMP` is per hart |
| Interrupt routing | External IRQ lines broadcast; each hart's `IRQ_EN` selects. A claim register in `HCTL` prevents double handling |
| Coherence | Reference: per-hart private TCM (non-coherent) + shared SDRAM accessed uncached or with `Zcbo` maintenance. Optional snoopy MSI for a shared L1-D design |
| Staging | **AMP first** (two Plasma instances, shared-memory mailbox IPC): the same model as today's dual-board HIL, moved onto one FPGA. SMP Plasma afterwards |
| Opcode | `0x2B` reserved, in case hart-control instructions are preferred over MMIO |

### 11.5 `Ssec` — Security States

Secure / Non-secure execution states orthogonal to Kernel/User (`PSW.SEC`); banked `KSP`/`USP`/`VTBASE`/MPU per state; an 8-region Security Attribution Unit (CSRs `0x0D0`–`0x0DF`); `sg` (secure gateway, opcode `0x2A`) marking valid entry points in Non-secure-Callable regions; a branch-to-non-secure instruction that clears secure register state; new exception `EXC_SECURE_FAULT`. Use cases: protecting `Zkn` keys, a secure boot chain, isolating a safety monitor from the RTOS. Requires toolchain veneer generation and a Plasma secure-partition design. It is the largest single v2.0 item.

### 11.6 `Zvx` — Vector / Wide SIMD (Evaluation Only)

Candidate design: 8 × 128-bit vector registers, `VLEN = 128`, 8 × 16-bit lanes mapped onto 8 `MULT18X18` slices, `vsetvl`-style configuration, opcodes `0x1E`/`0x1F` (memory) and `0x34`–`0x37` (arithmetic). Estimated 4–6 k LUT4 + 8 DSP slices: it **does not fit** next to the full v1.3 set on `GW5A-LV25`, so it targets a larger device. Go/no-go: only if `Zdsp` + `Zlp` leave a ≥ 2× gap on a target workload (e.g. int8 CNN inference).

### 11.7 Specification Infrastructure for v2.0
- Volumes split per `C-16`, each with its own version.
- **Executable formal model:** the Python golden model is already the executable reference. For ISO 26262 tool-confidence arguments, a second, independently written formal model (theorem-prover-friendly) is a stretch goal; disagreements between the two models become errata.
- Per-extension compliance suites under `tests/compliance/<ext>/`, runnable against any implementation through the commit-log interface.

### 11.8 Re-Encoding Analysis (Decision: **Do Not Re-Encode**)

| Option | Freed Opcodes | Cost | Verdict |
| :--- | :---: | :--- | :--- |
| A. Keep v1 encoding; allocate from the 21 free slots | 0 | None | **Chosen.** The plan needs 17 slots and leaves 4 in reserve |
| B. Fold loads (5), stores (3), branches (6), ALU-imm (6) into 4 opcodes with a 3-bit sub-field | ~16 | Immediates shrink from 16 to 13 bits (±4 KB offsets, ±16 KB branches); every binary breaks; `%lo16`/`R_MS32_LO16` relocation semantics change; Plasma and all examples must be rebuilt | Rejected unless the strategic reserve is exhausted |

---

## 12. Rejected & Deferred Proposals (With Rationale)

| Proposal | Status | Rationale | Alternative |
| :--- | :--- | :--- | :--- |
| 3-operand `select rd, rc, ra, rb` | Rejected | 3 GPR reads (`INV-3`) | `Zcond` pair + `or` |
| Indexed stores `swx rs2, rs1, rs3` | Rejected | 3 GPR reads | `sh2add` + `sw` |
| `amocas.w` (compare-and-swap) | Rejected | Needs expected + new + address = 3 reads | `LR`/`SC` with the `C-05` forward-progress guarantee |
| 16-bit compressed instructions | Deferred indefinitely | Breaks `INV-1`; needs a fetch aligner (≈ 300–500 LUT4) and introduces cross-word fetch splits that hurt WCET determinism | `Zcmp` + compiler work; revisit only if Flash/ITCM capacity becomes the binding constraint |
| Condition-code flags (NZCV) | Rejected | Implicit state, extra hazards, extra context | Compare-into-register (`slt`/`seq`/…) + `Zcond` |
| Branch delay slots | Rejected | Complicate precise traps and `Zlp` | Static `EX` branch resolution |
| Predication / IT blocks | Rejected | Hidden state across instructions; interacts badly with traps | `Zcond` |
| Register windows | Rejected | Large context-switch cost, bad for an RTOS | — |
| Big-endian mode | Rejected | No use case; complicates MMIO, ELF and DMA | Byte-reverse with `rev` |
| Hardware misaligned access | Rejected | Two bus cycles and data-dependent timing (`INV-5`) | Trap + optional Plasma emulation for legacy code |
| 64 GPRs | Rejected | Needs 6-bit register fields → re-encoding | — |
| `MS64` 64-bit variant | Out of scope 2027–2028 | No workload in the RTOS/FPGA target needs it | Revisit for v3 |
| Double-precision `D` | Deferred | Area (≈ 2× `F`), little demand in control/DSP workloads | `Zfma` single precision; software `double` |
| Byte/halfword AMOs | Deferred | Rare in RTOS code; adds bus byte-lane locking | Word AMOs + masking |

---

## 13. Compliance Profiles 2027–2028

| Profile | Release | Required Extensions | `EXT_MASK` | Target |
| :--- | :---: | :--- | :---: | :--- |
| `MS32I_MIN` | v1.0 | `I`, `SYS` | `0x00000021` | Tiny controllers |
| `MS32IMAB_Zfx` | v1.0 | v1.0 baseline | `0x0000003F` | Current Nucleus/Plasma |
| `MS32IMABF_Zfx` | v1.0 | baseline + `F` | `0x0000007F` | FP workloads |
| **`MS32-RT27`** | v1.1 | baseline + `Zcond` `Zadr` `Zbf` `Zwfe` `Snmi` `Sstk` `Sirq2` `Zhpm` | `0x00007FBF` | **Default Plasma RTOS target from v1.1** |
| **`MS32-DSP27`** | v1.2 | `MS32-RT27` + `Zdsp` `Zlp` `Zldx` | `0x0003FFBF` | Fixed-point signal processing |
| `MS32-DSPF27` | v1.2 | `MS32-DSP27` + `F` `Zfma` `Zfhmin` | `0x000FFFFF` | Sensor fusion / control (larger FPGA) |
| **`MS32-SAFE27`** | v1.3 | `MS32-RT27` + `Smpu2` `Sras` `Sdbg2` `Ztrace` | `0x07807FBF` | Functional-safety builds |
| `MS32-SEC27` | v1.3 | `MS32-RT27` + `Zcrc` `Zkn` `Smpu2` `Sdbg2` | `0x02E07FBF` | Secure boot / authenticated links |
| `MS32-FULL27` | v1.3 | every v1.x extension | `0x07FFFFFF` | Golden model, verification, large FPGAs |

**Recommended Nucleus build for 2 × Tang Primer 25K (integer-only):** `MS32-RT27` + `Zdsp` `Zlp` `Zldx` `Zcrc` `Smpu2` `Sdbg2` `Zcbo` → `EXT_MASK = 0x02B3FFBF`. It fits the LUT budget with margin (§15) and covers everything the Plasma roadmap uses.

**`-march` strings:** lowercase, underscore-separated, canonical order = `EXT_MASK` bit order, e.g. `ms32imab_zfx_zcond_zadr_zbf_zwfe_snmi_sstk_sirq2_zhpm`. Profile names are accepted as aliases (`--march=MS32-RT27`).

---

## 14. Toolchain Impact Matrix

| Module | v1.0.1 | v1.1 | v1.2 | v1.3 | v2.0 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `spec/ms32_isa.json` schema | Add `since`, `status`, `requires`, `gpr_reads`, `gpr_writes`, `fpr_reads` per instruction; `bit`/`requires`/`status` per extension; `profiles`; registries | New entries | New formats `LDX`/`LP`/`R4` | `CMO` | `Zcmp` format, `ext_mask2` |
| [`isa.py`](../manuscript/isa.py) | Validate `INV-1`…`INV-7` from the new schema fields; filter by `--march` | `RB` format decode/encode; `bfins` `pos+len` legality | `LDX`, `LP` (two layouts), `R4` | `CMO` (`rd` slice as sub-op) | Micro-sequenced instruction metadata |
| [`assembler.py`](../manuscript/assembler.py) | `--march`, `e_flags` emission, `.ms32.attributes` | Syntax for new mnemonics/CSR names; `bfins` operand order | `lp.setup` end-label → `R_MS32_LP_END16`/`LP_END11`; `lp.clear` lint on early exits; `lw rd, (rs1, rs2 << s)` alias | CMO syntax `cbo.clean imm(rs1)` | `push {ra, s0-s3}, -32` syntax |
| [`linker.py`](../manuscript/linker.py) / [`elf.py`](../manuscript/elf.py) | `e_flags` merge + `--march` check; loader refuses missing extensions | — | Loop-end relocations; error if a loop body straddles sections | — | Mixed-major check |
| [`disassembler.py`](../manuscript/disassembler.py) | Show `e_flags` / `-march` in headers | New mnemonics | Loop-end as `<label>` | CMO | `Zcmp` |
| [`simulator.py`](../manuscript/simulator.py) | `C-01`…`C-13` directed alignment; `einfo` plumbing ready | NMI source injection API (`--nmi-at-cycle`), `TNEST`, stack limit, edge IRQs, mode-2 vectoring, tail-chain option, HPM event model incl. high-water marks | Loop engine in fetch, `dspcsr`, FMA exact rounding (Python `fractions`), fp16 | Optional cache model for CMO/DMA tests; CRC/AES/SHA; 16-region MPU; trigger types; trace packet emitter | Multi-hart, HW stacking, `Zcmp` sequencing |
| [`fuzzer.py`](../manuscript/fuzzer.py) | Constrain by `--march` | Templates: branchless selects, stack-limit edges, NMI storms | Loop-nest templates incl. interrupts at `LP_END`; FMA special values | CMO sequences; CRC streams | Litmus-test generator |
| [`cosim.py`](../manuscript/cosim.py) | **Commit schema v2:** header record `{"schema":"ms32-commit/2","isa_id":…,"ext_mask":…}`; per-record `csr_w: [[addr,val],…]`, `frd`/`frd_val`, `nmi`, `lp_back` | Compare NMI records | Compare loop back-edges | Trace-derived JSONL comparison | Per-hart streams |
| [`gdbstub.py`](../manuscript/gdbstub.py) | Target-description XML generated from the CSR registry | New CSRs | Loop CSRs, `dspcsr` | Trigger types/chaining (`Z2`–`Z4` ranges) | Multi-hart (`Hg`/`Hc`) |
| [`codegen.py`](../manuscript/codegen.py) | Emit `MS32_EXT_*` bits, profiles, `einfo`/`NCAUSE` enums | SV pkg + decoder + SVA for new formats; `ms32_intrinsics.h`: `ms32_czero_*`, `ms32_bfins`, `ms32_wfe`, `ms32_prio_raise` | `ms32_qadd8`, `ms32_dot16a`, `ms32_mfaccr`, loop macros, `ms32_fmadd` | `ms32_crc32*`, `ms32_aes32*`, CMO range helpers | `Zcmp`/`Shcs` ABI headers |
| [`docgen.py`](../manuscript/docgen.py) | Volume split, errata/change-log sections, `since` tags | Auto-generated | Auto-generated | Auto-generated | Volumes per §11.7 |
| New tools | `manuscript march` (print/validate profiles) | `manuscript bench` (benchmark harness feeding §9 gates) | — | `manuscript trace-decode`; OpenOCD MS32 target driver (external) | Litmus runner |
| GCC/LLVM backend (A2.3) | Subtarget features from `EXT_MASK` | `Zcond`/`Zadr`/`Zbf` patterns (auto-generated by the compiler) | `Zlp` hardware-loop pass; `Zfma` contraction; `Zldx` addressing mode; `Zdsp` via intrinsics | `Zcrc`/`Zkn` via intrinsics | `Zcmp` prologue/epilogue, `Shcs` `__attribute__((interrupt))` |

---

## 15. Nucleus RTL Impact & GW5A-LV25 Resource Budget

**All numbers are pre-synthesis engineering estimates** for the reference 5-stage core. Each one MUST be replaced by Gowin EDA synthesis results when the feature is implemented (tracked in PROGRESS B.x items).

Device: `GW5A-LV25` = 23,040 LUT4, 23,040 FF, 28 DSP (18×18), 56 B-SRAM (18 Kbit). Current v1.0 core + SoC estimate: **5,800–8,400 LUT4**, 4–6 DSP.

| Extension | Pipeline Stage | LUT4 (est.) | FF (est.) | DSP | B-SRAM | Fmax Risk |
| :--- | :--- | ---: | ---: | :---: | :---: | :--- |
| `Zcond` | EX | 40 | 0 | 0 | 0 | Low |
| `Zadr` | EX (adder operand A) | 64 | 0 | 0 | 0 | **Medium:** adds a LUT level before the adder |
| `Zbf` | EX (shifter) | 250 | 0 | 0 | 0 | Low–Medium |
| `Zwfe` | WB / sleep control | 10 | 1 | 0 | 0 | Low |
| `Snmi` | Trap unit (WB) | 80 | 170 | 0 | 0 | Low |
| `Sstk` | WB (`r2` write) | 30 | 58 | 0 | 0 | Low |
| `Sirq2` | CSR + trap FSM | 150 | 70 | 0 | 0 | Low |
| `Zhpm` (8 counters) | Side-band | 580 | 512 | 0 | 0 | Low (counters registered) |
| **v1.1 subtotal** | | **≈ 1,200** | **≈ 810** | 0 | 0 | |
| `Zdsp` | EX / EX2 | 550–850 | 40 | 0 (reuse) | 0 | Medium (`mfaccr` if single-cycle) |
| `Zlp` | **IF** (next-PC) + WB | 200 | 220 | 0 | 0 | **Medium–High:** comparator in the next-PC path |
| `Zldx` | EX (AGU) | 40 | 0 | 0 | 0 | Low |
| `Zfma` (with `F`) | FPU | 3,000–4,000 | 600 | +2 | 0 | High (FPU critical path) |
| `Zfhmin` (with `F`) | FPU | 200 | 0 | 0 | 0 | Low |
| **v1.2 subtotal (integer)** | | **≈ 800–1,100** | **≈ 260** | 0 | 0 | |
| `Zcbo` (cacheless) | MEM | 150 | 20 | 0 | 0 | Low |
| `Zcrc` | EX | 850 | 0 | 0 | 0 | Medium (crc32.w XOR depth) |
| `Zkn` | EX | 440 | 0 | 0 | 0 | Low |
| `Smpu2` (16 regions) | IF + MEM | 430 | 384 | 0 | 0 | Medium (wider priority encoder) |
| `Sras` (TCM SEC-DED + GPR parity) | MEM / RF | 500 | 60 | 0 | +ECC bits | Medium |
| `Sdbg2` + Debug Module + JTAG DTM | Side-band | 800–1,200 | 600 | 0 | 0 | Low (separate TCK domain) |
| `Ztrace` | WB side-band | 600–900 | 300 | 0 | 2 | Low |
| **v1.3 subtotal** | | **≈ 3,800–4,500** | **≈ 1,360** | 0 | 2 | |

**Budget conclusions:**
1. **Integer-only, everything through v1.3:** 8,400 + 1,200 + 1,100 + 4,500 ≈ **15,200 LUT4 (66%)**. Fits.
2. **Recommended `NUCLEUS_TP25K` profile** (§13: v1.1 with `Zhpm` cut to 4 counters, + `Zdsp` `Zlp` `Zldx` `Zcbo` `Zcrc` `Smpu2` `Sdbg2`; without `Zkn`, `Sras`, `Ztrace`): 8,400 + 910 + 1,100 + 150 + 850 + 430 + 1,200 ≈ **13,000 LUT4 (57%)**, leaving ≈ 10,000 LUT4 for caches, the SDRAM controller and peripherals.
3. **`F` + `Zfma` + full v1.3 does not fit** on `GW5A-LV25` with comfortable routing margin (> 85% utilisation). FP profiles target either a reduced v1.3 set or a larger device.
4. DSP slices are not a constraint (≤ 10 of 28 used in any profile).
5. Fmax watch-list: `Zlp` (IF), `Zadr` (EX adder), `Smpu2` (16-way priority encoder), `Zfma`. Each gets an isolated synthesis run before it is merged.

---

## 16. Plasma RTOS Impact & ABI Evolution

### 16.1 Feature Detection
Plasma reads `EXT_MASK` once in `crt0`/`plasma_arch_init()` and records capabilities in `plasma_arch_caps`. Code paths for optional extensions are selected **at build time** via `PLASMA_MS32_MARCH` (no runtime dispatch in hot paths), with a boot-time check that panics with the missing extension names if the hardware lacks something the build requires (same rule as the ELF loader, §5.6).

### 16.2 Per-Extension Adoption

| Extension | Plasma Change | Benefit |
| :--- | :--- | :--- |
| `C-01` (`WFI`) | Idle loop uses the race-free `IE`-off check → `WFI` → `IE`-on sequence | No lost wake-ups |
| `Sirq2` | `plasma_crit_enter()` = `csrrwi t0, prio_raise, CEIL`; exit = `csrw prio_thresh, t0`; lazy-FPU trap tests `einfo == 1`; external sensors use `irq_trig` edge mode | 1-instruction critical sections; future-proof lazy FPU |
| `Snmi` | Watchdog NMI handler on a dedicated NMI stack (`nscratch`) dumps `EPC`/`ECAUSE`/`ETVAL` + `NCAUSE` to a reset-surviving log; `trapctl.DF_EN = 1` once the prologue clears `TNEST` | Hung-kernel recovery; double faults diagnosed instead of silent corruption |
| `Sstk` | `usp_lim` stored in the TCB and written in the context switch; `ksp_lim` set per kernel stack | Stack overflow caught at the `addi sp` that causes it; frees MPU region 4 for other uses |
| `Zhpm` | `plasma_trace` exposes per-task cycles, worst-case IRQ latency (event `0x0A`, `MODE = 1`) and longest masked window (event `0x0B`, `MODE = 1`) | Measured timing evidence for certification |
| `Zwfe` | Spinlocks and `HIL_LINK` mailbox waits use `lr.w`/`wfe` | Lower power, less bus traffic |
| `Zcond`/`Zadr`/`Zbf` | Scheduler bitmap and ready-list indexing, MMIO field updates in drivers | Shorter, branch-free kernel paths |
| `Zdsp` | `dspcsr` saved in `MS32_CTX_PAD` (offset 140) | Frame stays 144 B |
| `Zlp` | Lazy save of 6 loop CSRs into a per-TCB extension area when `EPSW.LP_DIRTY = 1` | Zero cost for tasks that don't use loops |
| `Zfma`/`Zfhmin`/`flwx` | Nothing beyond `einfo`-based lazy FPU detection | |
| `Zcbo` | DMA API `plasma_dma_sync_for_device()` (clean) / `plasma_dma_sync_for_cpu()` (invalidate); code loader cleans then `fence.i` | Correct DMA with caches |
| `Smpu2` | 16-region allocator; kernel `.text` marked, user regions `PXN` | More isolation domains; kernel exploit mitigation |
| `Sras` | `ras_status` health task; CE counters exported; UE → NMI → safe state | Safety diagnostics |
| `Shcs` (v2.0) | ISRs become C functions; `trap_entry.s` shrinks to the synchronous path; frame layout = 80 B hardware part + software part | Simpler ports, fixed IRQ entry cost |
| `Smp` (v2.0) | AMP: two Plasma instances + mailbox IPC (reuses the `HIL_LINK` IPC protocol); later SMP scheduler with per-hart ready queues | Multi-core on one FPGA |

### 16.3 Context-Frame Evolution

| Version | Frame | Extension Areas (per TCB, lazily saved) |
| :--- | :--- | :--- |
| v1.0 | 144 B (36 words, word 35 = pad) | FPU: 33 words (`f0`–`f31` + `FCSR`) when `F` is used |
| v1.1 | **144 B, unchanged** | + nothing (`usp_lim` lives in the TCB) |
| v1.2 | **144 B, unchanged** (`dspcsr` in word 35) | + loop area 6 words (`lp_*`) when `LP_DIRTY` |
| v1.3 | 144 B, unchanged | — |
| v2.0 (`Shcs`) | 80 B hardware-stacked + 64 B software-saved (callee-saved + `USP` + ACC) | unchanged |

---

## 17. Verification & Sign-Off Criteria Per Release

### 17.1 Quantitative Targets

| Release | Directed Tests (min, new) | New Fuzz Coverage Bins | New SVA Properties | Cosim Seeds per New Extension | HIL Demo |
| :--- | :---: | :---: | :---: | :---: | :--- |
| v1.0.1 | 16 (one per `C-xx` with a behavioural rule) | — | 2 (`C-08` no-write, `C-10` fixed fields) | — | — |
| v1.1 | 90 | 40 | 12 | 100 | Watchdog NMI recovery on Board #0, observed by Board #1 |
| v1.2 | 140 | 60 | 10 | 100 | FIR on Board #0 streaming results to Board #1 over `HIL_LINK` with `crc32` (if v1.3 present) |
| v1.3 | 120 | 50 | 10 | 100 | Trace streaming Board #0 → Board #1; OpenOCD halt/step/memory over JTAG |

### 17.2 Formal Properties Added to `ms32_decoder_sva.svh`

| Property | Statement |
| :--- | :--- |
| `P_RB_POSLEN` | `opcode == 0x06 && op == 0 && imm5a + imm5b > 31 → illegal_o` |
| `P_RB_FSRI_ZERO` | `opcode == 0x06 && op == 1 && imm5b != 0 → illegal_o` |
| `P_LP_NO_GPR_WE` | `opcode == 0x1B → !gpr_we_o` |
| `P_LP_EMPTY_BODY` | `lp.setup*` with zero end offset → `illegal_o` |
| `P_CMO_NO_GPR_WE` | `opcode == 0x29 → !gpr_we_o` |
| `P_CMO_RSVD` | `opcode == 0x29 && cmop ∉ {0,1,2,3,8,9,10} → illegal_o` |
| `P_R4_RM` | `opcode == 0x33 && rm ∈ {5,6} → illegal_o`; `instr[0] == 1 → illegal_o` |
| `P_R4_FPU` | `opcode == 0x33 && !fpu_enabled_i → illegal_o` |
| `P_LDX_RSVD` | `opcode == 0x15 && (funct11[10:5] != 0 \|\| ldop ∈ {6,7}) → illegal_o` |
| `P_SYS_SUBOP` | `opcode == 0x2D && subop4 ∈ {0x9..0xE} → illegal_o` (until v2.0) |
| `P_EXT_GATE` | Every new instruction is `illegal_o` when its `EXT_MASK` bit parameter is 0 |
| `P_SLICE_INVARIANT` | For every legal instruction with `gpr_we_o`: `rd_o == instr[25:21]`; with rs1/rs2 reads: `rs1_o == instr[20:16]`, `rs2_o == instr[15:11]` |

Plus core-level properties (Nucleus): `Sstk` write suppression (no forwarding of a suppressed `r2` value), `TNEST` set on every trap entry, `EPC` stability across an NMI, `Zlp` single-level loop-back per instruction.

### 17.3 Golden-Model-Specific Checks
- **Decode structural sweep:** for every primary opcode × every sub-op value × randomised operand fields (≥ 10^6 words), the encoder/decoder round-trip holds and every unallocated combination decodes illegal. A full 2^32 sweep is done formally on the generated SV decoder, not in Python.
- **Arithmetic reference oracles:** `Zfma`/`Zfhmin` against exact rational arithmetic (`fractions.Fraction`) with IEEE rounding; `Zcrc` against `zlib`/a bitwise reference; `Zkn` against FIPS vectors; `Zdsp` lane ops against exhaustive tables.
- **`INV-6` regression:** the complete v1.0 suite (currently 173 tests) passes unchanged on every golden-model build with every v1.x extension enabled.

### 17.4 Tier-5 (HIL) Additions
Board #1 acts as **test equipment** for Board #0: it injects NMI/IRQ edges via PMOD with cycle-accurate timing, captures `Ztrace` streams, and timestamps `evt_o` pulses. That gives *external* measurements of interrupt latency to compare against the `Zhpm` high-water marks. The two independent measurements must agree within ±2 cycles.

---

## 18. Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
| :---: | :--- | :---: | :---: | :--- |
| `R-01` | LUT budget overrun on `GW5A-LV25` when combining `F`/`Zfma` with v1.3 | High | Medium | Profiles per bitstream (§13); 4-counter `Zhpm`; iterative `clmul`; per-feature synthesis before merge |
| `R-02` | Fmax regression from `Zlp` (IF) or `Zadr` (EX) | Medium | High | Isolated synthesis runs; fallback: loop-back with 1-cycle bubble (still faster than a branch), `Zadr` moved to a 2-stage AGU |
| `R-03` | ISA features designed without silicon data turn out unused | Medium | Medium | Release entry gates tied to Nucleus milestones; §9 benchmark gates; Draft status until measured |
| `R-04` | Compiler backend (PROGRESS A2.3) late → extensions only reachable from assembly | High | Medium | Intrinsics in `ms32_intrinsics.h` for every extension first; prioritise compiler patterns for `Zcond`/`Zadr`/`Zldx`/`Zfma` |
| `R-05` | Lazy-FPU detection breaks when FP opcodes are added outside `0x30`–`0x32` | Certain (without fix) | High | `einfo` (§8.7.6) is a hard prerequisite for `Zldx.flwx` and `Zfma`, enforced as an `EXT_MASK` dependency check in `isa.py` |
| `R-06` | Armed hardware loop after early exit causes a spurious loop-back later | Medium | High | `lp.clear` rule, assembler lint, fuzz template, SVA on single loop-back |
| `R-07` | Debug/trace/fault-injection features abused in deployed systems | Medium | High | `SYSCTRL` debug-disable lock bit; `ras_inject.LOCK`; trace filter excludes Kernel by default |
| `R-08` | Process overhead for a small team stalls progress | Medium | Medium | Lightweight RFC template; automation (allocation test, generated docs); batch errata into releases |
| `R-09` | Safety claims require tool qualification evidence | Medium | Medium | Deterministic golden model with full traceability (RFC → spec → test → SVA); independent second model in v2.0 |
| `R-10` | `INV-6` silently broken by a "harmless" clarification | Low | High | v1.0 suite frozen as a regression gate; any behavioural `C-xx` change needs a dedicated test proving v1.0 programs are unaffected |

---

## Appendix A — Worked Encoding Examples

Register numbers: `t0`=5, `a0`=10, `a1`=11, `a2`=12. Computed with the field layouts in §7.3 and checked by the allocation test.

| Assembly | Encoding |
| :--- | :--- |
| `czero.eqz a0, a1, a2` | `0x054B6020` |
| `czero.nez a0, a1, a2` | `0x054B6021` |
| `sh2add a0, a1, a2` | `0x0D4B6041` |
| `bfins a0, a1, a2, 8, 4` | `0x194B6206` |
| `fsri a0, a1, a2, 12` | `0x194B6301` |
| `wfe` / `sev` / `pause` / `eretn` | `0xB4005000` / `0xB4006000` / `0xB4007000` / `0xB4008000` |
| `qshl a0, a1, a2` | `0x114B6020` |
| `dot16a a1, a2` | `0x100B6024` |
| `add8 a0, a1, a2` | `0x114B6030` |
| `pkbt16 a0, a1, a2` | `0x114B6039` |
| `sat a0, a1, 16` | `0x154B7812` |
| `usat a0, a1, 8` | `0x154B3813` |
| `srari a0, a1, 4` | `0x154B2015` |
| `mfaccr a0, 15` | `0x15407816` |
| `mfaccr a0, 47` | `0x15407856` |
| `lwx a0, a1, a2, 2` | `0x554B6014` |
| `lbux a0, a1, a2, 0` | `0x554B6001` |
| `lp.setup 0, t0, <+16 words>` | `0x6C050010` |
| `lp.setupi 1, 64, <+8 words>` | `0x6C620008` |
| `lp.clear 1` | `0x6CA00000` |
| `fmadd.s f1, f2, f3, f4` (dynamic `rm`) | `0xCC22190E` |
| `fnmadd.s f1, f2, f3, f4, rne` | `0xCC221930` |
| `fcvt.s.h f1, f2` | `0xC8220020` |
| `cbo.flush 0(a0)` | `0xA44A0000` |
| `prefetch.r 64(a0)` | `0xA52A0040` |
| `clmul a0, a1, a2` | `0x0D4B6050` |
| `crc32.w a0, a0, a1` | `0x0D4A585A` |
| `sha256sig0 a0, a1` | `0x0D4B0060` |
| `aes32esmi a0, a0, a1, 2` | `0x0D4A5886` |

---

## Appendix B — Extension RFC Template

```markdown
# MS32-RFC-NNNN: <Extension name> (`<Zxxx>`)

- Author / Owner:
- Target release: v1.x / v2.0          - Status: Proposal | Draft | Frozen | Ratified
- EXT_MASK bit requested:              - Requires: <extensions>

## 1. Motivation           (workload, measured baseline, gap ID from MS32-RM-001 §2.5)
## 2. Specification        (encodings, syntax, pseudocode, CSRs, exceptions, einfo codes)
## 3. Invariant check      (INV-1 … INV-7; any waiver ⇒ MAJOR release only)
## 4. Allocation           (diff to spec/roadmap/ms32_allocation_plan.json; collision test output)
## 5. Alternatives considered (and why rejected)
## 6. Hardware cost        (LUT4/FF/DSP/B-SRAM, pipeline stage, Fmax risk, synthesis evidence when available)
## 7. Software impact      (toolchain modules, EABI, Plasma, compiler)
## 8. Verification plan    (directed tests, fuzz bins, SVA properties, cosim, HIL)
## 9. Compatibility        (effect on v1.0 binaries; INV-6 evidence)
## 10. Open questions
```

---

## Appendix C — Glossary

| Term | Meaning |
| :--- | :--- |
| ARB | Architecture Review Board: the decision authority for allocations and ratification |
| AMP / SMP | Asymmetric / Symmetric multiprocessing |
| CMO | Cache-maintenance operation |
| DCLS | Dual-core lockstep |
| DM / DTM / DMI | Debug Module / Debug Transport Module / Debug Module Interface |
| `EVT` | Per-hart event register used by `wfe`/`sev` |
| HPM | Hardware performance monitor |
| LVT | Live-value table (technique for multi-write-port register files on FPGAs) |
| PXN | Privileged execute-never |
| RAS | Reliability, availability, serviceability |
| SEC-DED | Single-error-correct, double-error-detect ECC |
| `TNEST` | Trap-nesting flag used for double-fault detection |
| WARL / WPRI | Write-Any-Read-Legal / Write-Preserve-Read-Ignore CSR field classes |
| WCET | Worst-case execution time |
