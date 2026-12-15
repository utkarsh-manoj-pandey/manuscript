# Connecting Manuscript-32 (`MS32`) ISA with Nucleus 32-bit CPU SoC

**Target SoC Repository:** `/home/utkarsh/nucleus` (Recommended License: **Solderpad Hardware License v2.1 / `SHL-2.1`**)  
**Contract Source:** `/home/utkarsh/manuscript` ([`spec/ms32_isa.json`](spec/ms32_isa.json))  
**Hardware Reference:** Any FPGA board (Wishbone B4 / AXI4-Lite); primary bring-up on **2 × Sipeed Tang Primer 25K Dock (`GW5A-LV25MG121`)**

---

## Table of Contents
1. [Automated Cross-Repository Hardware Contract](#1-automated-cross-repository-hardware-contract)
2. [Reference 5-Stage CPU Pipeline Microarchitecture](#2-reference-5-stage-cpu-pipeline-microarchitecture)
3. [Generated Reference Decoder & Formal SVA Contract](#3-generated-reference-decoder--formal-sva-contract)
4. [DSP Multiplier, Accumulator & Divider Silicon Mapping (`GW5A`)](#4-dsp-multiplier-accumulator--divider-silicon-mapping-gw5a)
5. [Privilege FSM, `AUTO_SP_SWAP`, MPU, CLIC & Atomics RTL Design](#5-privilege-fsm-auto_sp_swap-mpu-clic--atomics-rtl-design)
6. [FPGA-Agnostic Bus Bridge Contract (Wishbone B4 / AXI4-Lite)](#6-fpga-agnostic-bus-bridge-contract-wishbone-b4--axi4-lite)
7. [Sipeed Tang Primer 25K (`GW5A-LV25`) Memory, Clocking & Dual-Board HIL](#7-sipeed-tang-primer-25k-gw5a-lv25-memory-clocking--dual-board-hil)
8. [Cycle-Exact Differential RTL Co-Simulation (`manuscript cosim`)](#8-cycle-exact-differential-rtl-co-simulation-manuscript-cosim)
9. [ISA Roadmap Impact on Nucleus (`v1.0.1` → `v2.0`)](#9-isa-roadmap-impact-on-nucleus-v101--v20)

---

## 1. Automated Cross-Repository Hardware Contract

Nucleus **never** manually duplicates opcodes, CSR numbers, exception codes, or peripheral MMIO addresses. All SystemVerilog definitions, reference decode logic, formal assertions, and B-SRAM initialization images are exported directly from Manuscript:

```text
  /home/utkarsh/manuscript/spec/ms32_isa.json
        │
        ├──► python3 -m manuscript gen-headers --out /home/utkarsh/nucleus/rtl/include
        │          ├── ms32_isa_pkg.sv            (Opcodes, funct11/6, CSRs, Exceptions, MMIO)
        │          ├── ms32_decoder_ref.sv        (Synthesizable combinational reference decoder)
        │          ├── ms32_decoder_sva.svh       (SymbiYosys formal decode safety properties)
        │          └── nucleus_tang_primer_25k.ld (Memory layout for Stage-1/RTOS firmware)
        │
        ├──► python3 -m manuscript link ... --format all
        │          ├── bootrom.mi                 (Gowin EDA #File_format=Hex B-SRAM init)
        │          ├── bootrom.hex                (Verilog $readmemh simulation & synthesis)
        │          └── firmware.elf               (ELF32 with .symtab for Verilator/GDB)
        │
        └──► python3 -m manuscript cosim golden.jsonl rtl.jsonl
                   └── Cycle-by-cycle differential verification against Verilator/Icarus RTL
```

---

## 2. Reference 5-Stage CPU Pipeline Microarchitecture

Manuscript-32 (`MS32IMAB_Zfx`) maps directly onto a deterministic **5-stage (`IF → ID → EX → MEM → WB`)** single-issue scalar pipeline:

```text
  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐
  │   IF     │───►│   ID     │───►│   EX     │───►│   MEM    │───►│   WB     │
  │ PC Gen   │    │ Zero-Mux │    │ ALU/Shift│    │ DTCM/Bus │    │ Single   │
  │ ITCM Port│    │ Slice    │    │ Mul(2c)  │    │ MPU R/W  │    │ 1W GPR   │
  │ MPU (X)  │    │ SVA Dec  │    │ Div(32c) │    │ LR/SC Mon│    │ CSR Cmt  │
  │ Trig (X) │    │ 2R RegRd │    │ DSP ACC  │    │ Trig R/W │    │ Trap/ERET│
  └──────────┘    └──────────┘    │ Branch   │    └──────────┘    └──────────┘
       ▲               ▲          └────┬─────┘         │               │
       │               └─── Forward ───┴───────────────┴───────────────┘
       │                    EX->EX & MEM->EX bypass; 1-cycle load-use interlock
       └──── Flush / Redirect (Branch taken in EX; Trap/ERET/FENCE.I in WB)
```

### 2.1 Zero-Mux Register File & Hazard Rules
- **No Read-Port Muxing:** `rs1_addr = if_id_instr[20:16]`, `rs2_addr = if_id_instr[15:11]`, `rd_addr = if_id_instr[25:21]` across all formats.
- **Forwarding Network:**
  - `EX` inputs check `ex_mem_gpr_we && (ex_mem_rd != 0) && (ex_mem_rd == id_ex_rs1/rs2)` (`EX→EX` priority) and `mem_wb_gpr_we && (mem_wb_rd != 0)` (`MEM→EX`).
  - **Load-Use Interlock:** If `id_ex_mem_read && ((id_ex_rd == if_id_rs1) || (id_ex_rd == if_id_rs2))`, stall `IF/ID` for `1` cycle and inject a NOP bubble into `ID/EX`.
- **Single-Write-Port `2R1W` Synthesis:** `32 × 32` GPR file infers Gowin Distributed `SDP` S-SRAM (~`1 Kbit` of `180 Kbits` available), with combinational `r0` bypass returning `32'h0`.

### 2.2 Immediate Reconstruction Table
```systemverilog
wire [31:0] imm_i_sext = {{16{instr[15]}}, instr[15:0]};
wire [31:0] imm_i_zext = {16'b0, instr[15:0]};
wire [31:0] imm_sb     = {{16{instr[25]}}, instr[25:21], instr[10:0]};  // Stores & Branches
wire [31:0] imm_u      = {instr[19:0], 12'b0};                          // LUI / AUIPC
wire [31:0] imm_movhi  = {instr[15:0], 16'b0};                          // MOVHI
wire [31:0] imm_j      = {{9{instr[20]}}, instr[20:0], 2'b00};          // JAL
```

---

## 3. Generated Reference Decoder & Formal SVA Contract

Nucleus instantiates or compares directly against Manuscript's generated [`ms32_decoder_ref.sv`](manuscript/codegen.py) and formal assertions [`ms32_decoder_sva.svh`](manuscript/codegen.py):

```systemverilog
ms32_decoder_ref u_dec (
  .instr_i      (if_id_instr),
  .fpu_enabled_i(psw_fpu_en),
  .valid_o      (id_valid),
  .illegal_o    (id_illegal),
  .rd_o         (id_rd),
  .rs1_o        (id_rs1),
  .rs2_o        (id_rs2),
  .imm_o        (id_imm),
  .gpr_we_o     (id_gpr_we),
  .fpr_we_o     (id_fpr_we),
  .mem_read_o   (id_mem_read),
  .mem_write_o  (id_mem_write),
  .mem_size_o   (id_mem_size),
  .mem_signed_o (id_mem_signed),
  .is_branch_o  (id_is_branch),
  .is_jump_o    (id_is_jump),
  .is_atomic_o  (id_is_atomic),
  .is_csr_o     (id_is_csr),
  .is_priv_o    (id_is_priv),
  .is_fpu_o     (id_is_fpu),
  .exec_unit_o  (id_exec_unit)
);
```

Formal properties in `ms32_decoder_sva.svh` guarantee under SymbiYosys:
1. `32'h0000_0000` and `32'hFFFF_FFFF` always assert `illegal_o && !valid_o`.
2. `rd_o == 5'd0` always forces `!gpr_we_o`.
3. `gpr_we_o` and `fpr_we_o` are strictly mutually exclusive (`1` write port).
4. `illegal_o` suppresses all register and memory write enables.

---

## 4. DSP Multiplier, Accumulator & Divider Silicon Mapping (`GW5A`)

`GW5A-LV25MG121` integrates **28 hard `18×18` DSP slices**:
- **`M` Extension (`MUL`, `MULH`, `MULHSU`, `MULHU`) — `4 × MULT18X18` (2-cycle pipeline):**
  Decompose 32-bit `A` and `B` into `16`-bit limbs (`signed` high limb when signed operand, `0`-extended low limb into 17th sign bit):
  - `P_ll = A[15:0] * B[15:0]`
  - `P_lh = A[15:0] * B_hi_ext[16:0]`
  - `P_hl = A_hi_ext[16:0] * B[15:0]`
  - `P_hh = A_hi_ext[16:0] * B_hi_ext[16:0]`
  - Stage `EX1` registers partial products; Stage `EX2` sums `(P_hh << 32) + ((P_hl + P_lh) << 16) + P_ll`.
- **`Zfx` 64-Bit Accumulator (`MACC`, `MSUB`, `MACCU`, `MSUBU`, `CLRACC`):**
  Shares the exact same `4 × MULT18X18` output into a 64-bit flip-flop `acc_q[63:0]` (read/written via `MFACCLO`/`MFACCHI`/`MTACCLO`/`MTACCHI` and CSRs `0x0A0`/`0x0A1`).
- **`DOT16` & `Q15MUL`/`Q31MUL`:** Uses two parallel `18×18` slices with single-cycle clamp saturator to `[-2^31, 2^31-1]`.
- **`DIV`/`DIVU`/`REM`/`REMU`:** 32-cycle non-restoring divider checking `rs2 == 0` and `(rs1 == 32'h80000000 && rs2 == 32'hFFFFFFFF)` upfront so divide never traps.

---

## 5. Privilege FSM, `AUTO_SP_SWAP`, MPU, CLIC & Atomics RTL Design

### 5.1 Trap & `AUTO_SP_SWAP` Sequence (Stage `WB`)
1. Traps are precise at `WB`: flush `IF/ID/EX/MEM` on exception or enabled IRQ.
2. Latch `epsw_q <= psw_q`, `epc_q <= trap_pc`, `ecause_q <= {is_irq, 15'b0, cause_id}`, `etval_q <= fault_info`.
3. If `(psw_q[PSW_BIT_PRIV] == 1'b0 && psw_q[PSW_BIT_AUTO_SP] == 1'b1)`:
   - `usp_q <= regfile[2]`
   - Write `regfile[2] <= ksp_q` in the same cycle!
4. Update `psw_q[PSW_BIT_PRIV] <= 1'b1; psw_q[PSW_BIT_IE] <= 1'b0`.
5. Redirect `PC` to `{vtbase_q[31:2], 2'b00} + ((is_irq && vtbase_q[1:0] == 2'b01) ? ((16 + irq_id) << 2) : 0)`.
6. On `ERET`: Reverse `KSP`/`USP` swap when returning to `epsw_q[PSW_BIT_PRIV] == 1'b0`.

### 5.2 8-Region Hardware MPU (`256 B` Range Comparators)
- Implemented as 8 parallel 24-bit comparators `(addr[31:8] >= mpu_base_q[i][31:8]) && (addr[31:8] <= mpu_limit_q[i][31:8])` gated by `mpu_base_q[i][0]`.
- Priority encoder picks lowest `i`; if User mode lacks `USER` bit or access lacks `R`/`W`/`X`, suppresses SRAM write strobe and signals `EXC_MPU_FAULT` (`10`) + updates `MPU_CFG[11:4]`.
- Once `mpu_base_q[i][6]` (`LOCK`) is `1`, hardware gates off write enables to both `mpu_base_q[i]` and `mpu_limit_q[i]` until `rst_n == 0`.

### 5.3 CLIC Priority Arbiter & Reservation Monitor
- `IRQ_PEND[0]` driven continuously by `time_q >= timecmp_q`; `IRQ_PEND[1]` writable via CSR for Plasma `IRQ_SW` yield.
- `LR.W` sets `res_valid_q <= 1, res_addr_q <= addr[31:2]`; any store (`SW/SH/SB`), external DMA write to `res_addr_q`, or trap clears `res_valid_q`.
- `AMO*.W` asserts `bus_lock_o = 1` across `Read → EX-ALU → Write` on the Wishbone/AXI interconnect.

---

## 6. FPGA-Agnostic Bus Bridge Contract (Wishbone B4 / AXI4-Lite)

### 6.1 Native Core Bus Port
| Port | Dir | Width | Semantics |
| :--- | :---: | :---: | :--- |
| `bus_req_valid_o` / `bus_req_ready_i` | Out / In | `1` | Transaction request handshake (`valid && ready`) |
| `bus_addr_o` | Out | `32` | Physical byte address |
| `bus_we_o` | Out | `1` | `1` = Write, `0` = Read |
| `bus_be_o` | Out | `4` | Byte-lane write strobes |
| `bus_wdata_o` | Out | `32` | Little-endian write payload |
| `bus_lock_o` | Out | `1` | Atomic bus lock for `AMO*.W` read-modify-write |
| `bus_rsp_valid_i` / `bus_rsp_err_i` | In | `1` | Response valid & bus error (`EXC_LOAD_FAULT`/`EXC_STORE_FAULT`) |
| `bus_rsp_rdata_i` | In | `32` | Read response word |

### 6.2 Uncached Non-Speculative Routing
Addresses matching `addr[31:28] == 4'hF` (`0xF000_0000+`) bypass caches completely and stall `MEM` until acknowledged, guaranteeing exact peripheral side-effect ordering for `UART0`, `SPI0`, `GPIO`, `HIL_LINK`, and `SYSCTRL`.

---

## 7. Sipeed Tang Primer 25K (`GW5A-LV25`) Memory, Clocking & Dual-Board HIL

Full physical details live in [`docs/TANG_PRIMER_25K_HARDWARE_GUIDE.md`](docs/TANG_PRIMER_25K_HARDWARE_GUIDE.md). Key parameters:
- **Clocking:** `50 MHz` core oscillator → Gowin `rPLL` → `clk_sys` (`50 / 75 MHz`) + phase-shifted `clk_sdram` (`100 MHz`).
- **56 × 18-Kbit B-SRAM Allocation:** `8` blocks `BOOT_ROM` (`16 KB`, `bootrom.mi`) + `44` blocks True Dual-Port `ITCM/DTCM` (`88 KB`, `Port A=IF`, `Port B=MEM`) + `4` blocks peripheral/HIL FIFOs.
- **8 MB SPI NOR Flash (`0x3000_0000`):** Offset `0x000000`–`0x1FFFFF` holds Gowin FPGA bitstream; `0x200000+` (`0x3020_0000`) stores Stage-1 Plasma RTOS `MS32X` / `ELF32` images.
- **Estimated `GW5A-LV25` Footprint:** ~`5,800–8,400` / `23,040` LUT4s (**63%+ free**), ~`4–6` / `28` DSP slices (**22+ free**).
- **2-Board PMOD HIL Setup:** Board #0 (`SYSCTRL.BOARD_ID=0`) and Board #1 (`BOARD_ID=1`) link over PMOD `HIL_LINK` (`0xF000_8000` + `IRQ7`), sharing `GND` only (never `3.3V`).

---

## 8. Cycle-Exact Differential RTL Co-Simulation (`manuscript cosim`)

Nucleus Verilator/Icarus C++/SV testbenches log every retired instruction or trap to `rtl.jsonl`:

```cpp
// Verilator commit hook matching Manuscript CommitRecord JSONL schema
if (top->wb_commit_valid || top->wb_trap_valid) {
    fprintf(fp,
        "{\"cycle\":%llu,\"pc\":%u,\"word\":%u,\"mnemonic\":\"\","
        "\"priv\":%u,\"rd\":%u,\"rd_val\":%u,\"mem_op\":\"%s\","
        "\"mem_addr\":%u,\"mem_val\":%u,\"trap\":%s,\"trap_cause\":%u,\"trap_tval\":%u}\n",
        sim_cycle, top->wb_pc, top->wb_instr, top->wb_priv,
        top->wb_rd_addr, top->wb_rd_wdata, mem_op_str,
        top->wb_mem_addr, top->wb_mem_val,
        top->wb_trap_valid ? "true" : "false",
        top->wb_trap_cause, top->wb_trap_tval);
}
```

Run automated co-simulation across any randomized seed:

```bash
python3 -m manuscript fuzz --seed 2026 --count 1000 --out build/stress.s
python3 -m manuscript sim build/stress.s --commit-log build/golden.jsonl --coverage
# Execute Nucleus Verilator binary producing build/rtl.jsonl
python3 -m manuscript cosim build/golden.jsonl build/rtl.jsonl
```

---

## 9. ISA Roadmap Impact on Nucleus (`v1.0.1` → `v2.0`)

Source: [`docs/ISA_EVOLUTION_ROADMAP.md`](docs/ISA_EVOLUTION_ROADMAP.md) (`MS32-RM-001`) §7, §15, §17. Everything below is **planned**. Nucleus implements an extension only after it reaches *Frozen* status and the golden model and compliance tests for it exist in Manuscript. RTL never leads the spec.

### 9.1 Ground Rules for RTL Implementing Roadmap Extensions
1. **Parameterised, not forked:** every extension is a SystemVerilog parameter (`parameter bit EXT_ZLP = 1'b0`, …) generated into `ms32_isa_pkg.sv`. `EXT_MASK` is driven from those parameters, so one RTL tree builds every profile.
2. **Decoder from codegen:** new formats (`RB` `0x06`, `LDX` `0x15`, `LP` `0x1B`, `CMO` `0x29`, `R4` `0x33`) arrive through the regenerated `ms32_decoder_ref.sv`. Disabled extensions decode as illegal, proven by `P_EXT_GATE`.
3. **Isolated synthesis before merge:** each extension is synthesised alone on `GW5A-LV25` and its LUT4/FF/DSP/Fmax delta is recorded against the roadmap estimate (§9.4). A miss of more than 25% reopens the RFC.
4. **Zero-divergence cosim** on ≥ 100 fuzzer seeds per extension, using commit-log schema v2 (§9.5).

### 9.2 Pipeline Placement of Planned Features

```text
  ┌──────────────┐  ┌────────────┐  ┌──────────────────┐  ┌───────────────┐  ┌──────────────────┐
  │      IF      │  │     ID     │  │        EX        │  │      MEM      │  │        WB        │
  │ Zlp loop-back│  │ RB/LDX/LP/ │  │ Zcond Zadr Zbf   │  │ Zldx (AGU+ld) │  │ Sstk r2 limit    │
  │  (LP_END cmp)│  │ CMO/R4 dec │  │ Zdsp SIMD8/sat   │  │ Zcbo CMO FSM  │  │ Snmi/TNEST trap  │
  │ Smpu2 X/PXN  │  │ einfo gen  │  │ Zcrc Zkn         │  │ Smpu2 R/W/DEV │  │ Sirq2 mode-2 vec │
  │ Ztrace tap   │  │ P_EXT_GATE │  │ dot16a (DSP×2)   │  │ Sras ECC chk  │  │ tail-chain       │
  └──────────────┘  └────────────┘  │ mfaccr (EX2)     │  └───────────────┘  │ Zhpm events      │
                                    │ Zfma (FPU, 4c)   │                     │ Ztrace packets   │
                                    └──────────────────┘                     └──────────────────┘
  Side-band: Zwfe EVT + sleep (shared with WFI) · Sdbg2 Debug Module + JTAG DTM (TCK domain) · Sras scrubber
```

**RTL design notes for the riskiest items:**
- **`Zlp` (IF):** compare the fetch PC with `lp_end0/1` and choose `lp_start` in the next-PC mux. `IF` keeps a speculative copy of `lp_count` for prediction; `WB` keeps the architectural copy and resynchronises on any flush. An interrupt after the `LP_END` instruction must commit `EPC = lp_start` with the count already decremented. Watch the next-PC critical path. The fallback is a 1-cycle loop-back bubble, which is still cheaper than `addi` + `bne`.
- **`Sstk` (WB):** compare `rd == 2 && gpr_we` results against `ksp_lim`/`usp_lim`. A failing compare suppresses the write **and the forwarding** of that value (core SVA property), then raises `EXC_STACK_LIMIT` (code 12).
- **`Snmi`:** NMI arbitration sits above the CLIC in the trap unit. A synchronous exception while `TNEST && DF_EN` redirects to `NVBASE` without touching `EPC`/`ECAUSE`/`ETVAL`. A second NMI while `NMI_ACT` asserts `lockup_o` to `SYSCTRL`.
- **`Sirq2` tail-chaining:** on `ERET` with an eligible pending IRQ, skip the restore, update `ECAUSE`, and write `KSP <- r2` when returning to User would have swapped. Cosim must produce identical commit records with tail-chaining on and off.
- **`Zfma`:** the FPR bank needs a 3rd read port; replicate the 32 × 32 distributed RAM (≈ 1 Kbit S-SRAM) instead of building multi-port logic.
- **`Zwfe`:** `EVT` is set by `sev`, by `evt_i` (wire it to `HIL_LINK` RX-valid and `DMA0` done), by loss of the `LR` reservation, and by `ERET`. It reuses the `WFI` clock-gate path.

### 9.3 Interrupt-Latency Contract
With `v1.0.1` clarification `C-02`, `div`/`rem`/`fdiv`/`fsqrt` **must be abandonable** on interrupt acceptance (they restart after `ERET`). The divider design in §4 therefore needs a flush input that discards a partial quotient. Published reference bound: **≤ 8 cycles** from IRQ eligibility to the first handler fetch (TCM, mode 1/2), and Nucleus must meet it. `Zhpm` event `0x0A` (`MODE = 1`) measures the real worst case on silicon; in HIL, Board #1 cross-checks it externally to within ±2 cycles.

### 9.4 GW5A-LV25 Resource Budget (Pre-Synthesis Estimates)

| Configuration | LUT4 (est.) | % of 23,040 | DSP | Notes |
| :--- | ---: | :---: | :---: | :--- |
| v1.0 core + SoC (current estimate) | 5,800–8,400 | 25–36% | 4–6 | Baseline from §7 |
| + v1.1 (`MS32-RT27`) | +1,200 | | 0 | `Zhpm` is ≈ half; can be cut to 4 counters |
| + v1.2 integer (`Zdsp`, `Zlp`, `Zldx`) | +800–1,100 | | 0 | `dot16a` reuses the existing DSP slices |
| + v1.3 full | +3,800–4,500 | | 0 | Debug Module and trace are the largest items |
| **Integer, everything through v1.3** | **≈ 15,200** | **≈ 66%** | ≤ 6 | Fits |
| **Recommended `NUCLEUS_TP25K`** (`EXT_MASK = 0x02B3FFBF`) | **≈ 13,000** | **≈ 57%** | ≤ 6 | Leaves ≈ 10k LUT4 for caches, SDRAM controller, peripherals |
| `F` + `Zfma` + full v1.3 | > 19,500 | > 85% | ≈ 10 | **Does not fit comfortably**: choose a reduced v1.3 set or a larger device |

### 9.5 Commit-Log Schema v2 (Cosim)
Planned additions to the JSONL format in §8, so new architectural state can be compared cycle by cycle:

```json
{"schema": "ms32-commit/2", "isa_id": 1297285392, "ext_mask": 45350847}
{"cycle": 1042, "pc": 268435712, "word": 1812267024, "rd": 0, "rd_val": 0,
 "csr_w": [[176, 268435716], [177, 268435776], [178, 16]],
 "lp_back": false, "nmi": false, "trap": false, "trap_cause": 0, "trap_tval": 0}
```
(The header values in the example are `0x4D530110` (v1.1.0) and `0x02B3FFBF`; the record is `lp.setup 0, t0, <+16 words>` = `0x6C050010` at `0x10000100` with `t0 = 16`, writing `lp_start0`/`lp_end0`/`lp_count0`.) `csr_w` lists every CSR the instruction wrote, `lp_back` flags a hardware loop-back after this instruction, and `nmi` marks NMI entry records. `frd`/`frd_val` carry FP register writes.

### 9.6 New Formal Properties to Prove (SymbiYosys)
`P_RB_POSLEN`, `P_RB_FSRI_ZERO`, `P_LP_NO_GPR_WE`, `P_LP_EMPTY_BODY`, `P_CMO_NO_GPR_WE`, `P_CMO_RSVD`, `P_R4_RM`, `P_R4_FPU`, `P_LDX_RSVD`, `P_SYS_SUBOP`, `P_EXT_GATE`, `P_SLICE_INVARIANT` (definitions in roadmap §17.2), plus core-level properties: no forwarding of a stack-limit-suppressed `r2` write; `TNEST` set on every trap entry; `EPC` stable across NMI; at most one `Zlp` loop-back per retired instruction.

### 9.7 Roadmap-Driven Nucleus Milestones

| Milestone | Depends On | Deliverable |
| :--- | :--- | :--- |
| `B.2+` divider abort | `v1.0.1` `C-02` | Abandonable divider + latency SVA |
| `B.8` RTOS & safety core | `v1.1` frozen | `Snmi`, `Sstk`, `Sirq2`, `Zwfe`, `Zhpm` (4 counters), `Zcond`/`Zadr`/`Zbf` |
| `B.9` DSP core | `v1.2` frozen | `Zlp` in IF, `Zdsp`, `Zldx`; FIR/FFT benchmark on silicon |
| `B.10` Memory/debug | `v1.3` frozen | `Zcbo` with I/D caches for SDRAM/XIP, `Smpu2`, JTAG Debug Module + OpenOCD bring-up, `Ztrace` → `HIL_LINK` |
| `B.11` v2.0 evaluation | Silicon data | Context-stacking prototype; AMP dual-core on one GW5A |

