# Manuscript-32 (`MS32`) Architecture Reference Manual — v1.0.0

**Architecture ID (`ISA_ID`):** `0x4D530100` (`'M' 'S' 01.00`)  
**Word Width (`XLEN`):** 32-bit  
**Byte Order:** Little-Endian  
**Instruction Alignment:** 4-byte fixed width (`32`-bit)  
**ABI Stack Alignment:** 16-byte  
**Mandatory Baseline Profile:** `MS32IMAB_Zfx` + `SYS` (`EXT_MASK = 0x0000003F`)  
**Optional Extended Profile:** `MS32IMABF_Zfx` (`EXT_MASK = 0x0000007F`)  

---

## 1. Architectural Overview & Compliance Profiles

Manuscript-32 (`MS32`) is a clean-slate, industrial 32-bit Load/Store RISC + Fixed-Point DSP + Real-Time ISA co-designed for deterministic embedded real-time operating systems (**Plasma RTOS**) and high-`Fmax` 4-input LUT FPGA pipelines (**Nucleus 32-bit CPU SoC** on Sipeed Tang Primer 25K and generic FPGAs).

| Compliance Profile | Required Extensions | `EXT_MASK` | Target Use Case |
| :--- | :--- | :---: | :--- |
| `MS32I_MIN` | `I`, `SYS` | `0x00000021` | Ultra-tiny area-constrained soft-core controllers |
| `MS32IMAB_Zfx` (Default Baseline) | `I`, `M`, `A`, `B`, `Zfx`, `SYS` | `0x0000003F` | Standard **Nucleus SoC** + **Plasma RTOS** baseline on Tang Primer 25K |
| `MS32IMABF_Zfx` (Full Profile) | `I`, `M`, `A`, `B`, `Zfx`, `SYS`, `F` | `0x0000007F` | Control/DSP/Sensor-fusion workloads requiring hardware IEEE-754 FPU |

### Key Architectural Invariants
1. **Fixed 32-bit Orthogonal Encoding:** Eliminates unaligned cross-word fetch splits, fetch-aligner pipelines, and variable branch penalties, providing strictly deterministic Worst-Case Execution Time (WCET).
2. **Zero-Mux Invariant Register Bit-Slices:** Across every format, `opcode = [31:26]`, `rd = [25:21]`, `rs1 = [20:16]`, and `rs2 = [15:11]` never move.
3. **Strict `2R1W` GPR Writeback:** Every canonical instruction reads at most two GPRs and writes at most one GPR, mapping directly onto compact FPGA Distributed S-SRAM.
4. **Fail-Safe Illegal Instruction Sentinels:** `0x00000000` (zeroed RAM) and `0xFFFFFFFF` (erased SPI NOR Flash) decode unconditionally as `EXC_ILLEGAL_INSTR` (`code = 2`).
5. **Hardware Stack Banking (`AUTO_SP_SWAP`):** Traps crossing `User -> Kernel` atomically bank `r2/sp` into `USP` and load `KSP` in hardware, insulating kernel handlers against corrupted user stack pointers.
6. **Base+Limit `256 B` Hardware MPU:** 8 arbitrary-sized protection regions with lowest-index priority override and irreversible `LOCK` bits.

---

## 2. Programmer's State & Register Model

### 2.1 General-Purpose Registers (`r0`–`r31`)

| Index | Hardware | ABI Name(s) | Saver | Architectural & `MS32-EABI` Role |
| :---: | :--- | :--- | :--- | :--- |
| `0` | `r0` | `zero` | Constant | Hardwired zero |
| `1` | `r1` | `ra` | Caller | Return address |
| `2` | `r2` | `sp` | Callee | Stack pointer (auto-banked USP/KSP on privilege trap) |
| `3` | `r3` | `gp` | Global | Global pointer |
| `4` | `r4` | `tp` | Thread | Thread / Plasma RTOS current TCB pointer |
| `5` | `r5` | `t0` | Caller | Temporary 0 |
| `6` | `r6` | `t1` | Caller | Temporary 1 |
| `7` | `r7` | `t2` | Caller | Temporary 2 |
| `8` | `r8` | `fp`, `s0` | Callee | Frame pointer / Saved register 0 |
| `9` | `r9` | `s1` | Callee | Saved register 1 |
| `10` | `r10` | `a0` | Caller | Argument 0 / Return value 0 |
| `11` | `r11` | `a1` | Caller | Argument 1 / Return value 1 |
| `12` | `r12` | `a2` | Caller | Argument 2 |
| `13` | `r13` | `a3` | Caller | Argument 3 |
| `14` | `r14` | `a4` | Caller | Argument 4 |
| `15` | `r15` | `a5` | Caller | Argument 5 |
| `16` | `r16` | `s2` | Callee | Saved register 2 |
| `17` | `r17` | `s3` | Callee | Saved register 3 |
| `18` | `r18` | `s4` | Callee | Saved register 4 |
| `19` | `r19` | `s5` | Callee | Saved register 5 |
| `20` | `r20` | `s6` | Callee | Saved register 6 |
| `21` | `r21` | `s7` | Callee | Saved register 7 |
| `22` | `r22` | `s8` | Callee | Saved register 8 |
| `23` | `r23` | `s9` | Callee | Saved register 9 |
| `24` | `r24` | `t3` | Caller | Temporary 3 |
| `25` | `r25` | `t4` | Caller | Temporary 4 |
| `26` | `r26` | `t5` | Caller | Temporary 5 |
| `27` | `r27` | `t6` | Caller | Temporary 6 |
| `28` | `r28` | `t7` | Caller | Temporary 7 |
| `29` | `r29` | `t8` | Caller | Temporary 8 |
| `30` | `r30` | `s10` | Callee | Saved register 10 |
| `31` | `r31` | `t9`, `ip` | Caller | Intra-procedure scratch / Temporary 9 |

### 2.2 Optional Floating-Point Registers (`f0`–`f31`, `F` Extension)

Active when `EXT_MASK[6] == 1` and `PSW.FPU_EN == 1`. Clearing `PSW.FPU_EN` causes `F` instructions to trap with `EXC_ILLEGAL_INSTR` (`code = 2`), enabling Plasma RTOS to perform **lazy FPU context switching**:
- `f0`–`f7` (`ft0`–`ft7`): Caller-saved FP temporaries
- `f8`–`f9` (`fs0`–`fs1`), `f16`–`f25` (`fs2`–`fs11`): Callee-saved FP registers
- `f10`–`f15` (`fa0`–`fa5`): FP function arguments / return values (`fa0`–`fa1`)
- `f26`–`f31` (`ft8`–`ft13`): Caller-saved FP temporaries

### 2.3 Dedicated DSP 64-Bit Accumulator (`ACC_HI:ACC_LO`)

Accessed via `macc`, `msub`, `maccu`, `msubu`, `clracc`, `mfacclo`, `mfacchi`, `mtacclo`, `mtacchi` and CSRs `0x0A0` (`acc_lo`) / `0x0A1` (`acc_hi`). Preserved across Plasma RTOS task preemptions inside the 144-byte task context frame.

---

## 3. Instruction Formats & Hardware Decode Equations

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
│ opcode │   rd   │0│              imm20                 │  Format U    (LUI, AUIPC: bit[20]==0)
├────────┼────────┼─┴────────────────────────────────────┤
│ opcode │   rd   │               imm21                  │  Format J    (JAL: PC += sext(imm21) << 2)
├────────┼────────┼────────┬──────┬──────────────────────┤
│  0x2C  │   rd   │rs1/u5  │subop4│        csr12         │  Format CSR  (Atomic CSR RW/RS/RC)
├────────┼────────┴────────┼──────┼──────────────────────┤
│  0x2D  │    zero10 (0)   │subop4│        imm12         │  Format SYS  (ERET, WFI, FENCE, MPU.INV, HALT)
├────────┼─────────────────┼──────┴──────────────────────┤
│ 2E/2F  │    zero10 (0)   │           uimm16            │  Format SYSI (SYSCALL, BREAK)
└────────┴─────────────────┴─────────────────────────────┘
```

### Combinational Bit-Slice Equations
```systemverilog
opcode   = instr[31:26];
rd       = instr[25:21];  // Formats R, SH, I, U, J, CSR
rs1      = instr[20:16];  // Formats R, SH, I, S, B, CSR
rs2      = instr[15:11];  // Formats R, S, B
imm_i    = {{16{instr[15]}}, instr[15:0]};
imm_u    = {instr[19:0], 12'b0};
imm_mov  = {instr[15:0], 16'b0};
imm_sb   = {{16{instr[25]}}, instr[25:21], instr[10:0]};
imm_j    = {{9{instr[20]}}, instr[20:0], 2'b00};
```

---

## 4. Complete Instruction Set Reference (All 146 Instructions)

### 4.1 Extension `I` — Base Integer (Mandatory, 43 Instructions)

32-bit integer arithmetic, logical, compare, load/store, branch, jump, and upper-immediate instructions.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `add` | `R` | `0x01` | `f11=0x000` | `ALU` | `1c` | `add rd, rs1, rs2` |
| `sub` | `R` | `0x01` | `f11=0x001` | `ALU` | `1c` | `sub rd, rs1, rs2` |
| `and` | `R` | `0x01` | `f11=0x002` | `ALU` | `1c` | `and rd, rs1, rs2` |
| `or` | `R` | `0x01` | `f11=0x003` | `ALU` | `1c` | `or rd, rs1, rs2` |
| `xor` | `R` | `0x01` | `f11=0x004` | `ALU` | `1c` | `xor rd, rs1, rs2` |
| `nor` | `R` | `0x01` | `f11=0x005` | `ALU` | `1c` | `nor rd, rs1, rs2` |
| `sll` | `R` | `0x01` | `f11=0x006` | `SHIFT` | `1c` | `sll rd, rs1, rs2` |
| `srl` | `R` | `0x01` | `f11=0x007` | `SHIFT` | `1c` | `srl rd, rs1, rs2` |
| `sra` | `R` | `0x01` | `f11=0x008` | `SHIFT` | `1c` | `sra rd, rs1, rs2` |
| `slt` | `R` | `0x01` | `f11=0x009` | `ALU` | `1c` | `slt rd, rs1, rs2` |
| `sltu` | `R` | `0x01` | `f11=0x00A` | `ALU` | `1c` | `sltu rd, rs1, rs2` |
| `seq` | `R` | `0x01` | `f11=0x00B` | `ALU` | `1c` | `seq rd, rs1, rs2` |
| `sne` | `R` | `0x01` | `f11=0x00C` | `ALU` | `1c` | `sne rd, rs1, rs2` |
| `sge` | `R` | `0x01` | `f11=0x00D` | `ALU` | `1c` | `sge rd, rs1, rs2` |
| `sgeu` | `R` | `0x01` | `f11=0x00E` | `ALU` | `1c` | `sgeu rd, rs1, rs2` |
| `slli` | `SH` | `0x05` | `f6=0x00` | `SHIFT` | `1c` | `slli rd, rs1, shamt` |
| `srli` | `SH` | `0x05` | `f6=0x01` | `SHIFT` | `1c` | `srli rd, rs1, shamt` |
| `srai` | `SH` | `0x05` | `f6=0x02` | `SHIFT` | `1c` | `srai rd, rs1, shamt` |
| `movhi` | `I` | `0x07` | — | `ALU` | `1c` | `movhi rd, uimm16` |
| `addi` | `I` | `0x08` | — | `ALU` | `1c` | `addi rd, rs1, imm16` |
| `slti` | `I` | `0x09` | — | `ALU` | `1c` | `slti rd, rs1, imm16` |
| `sltiu` | `I` | `0x0A` | — | `ALU` | `1c` | `sltiu rd, rs1, imm16` |
| `andi` | `I` | `0x0B` | — | `ALU` | `1c` | `andi rd, rs1, uimm16` |
| `ori` | `I` | `0x0C` | — | `ALU` | `1c` | `ori rd, rs1, uimm16` |
| `xori` | `I` | `0x0D` | — | `ALU` | `1c` | `xori rd, rs1, uimm16` |
| `lui` | `U` | `0x0E` | — | `ALU` | `1c` | `lui rd, imm20` |
| `auipc` | `U` | `0x0F` | — | `ALU` | `1c` | `auipc rd, imm20` |
| `lb` | `I` | `0x10` | — | `MEM` | `2c` | `lb rd, imm16(rs1)` |
| `lbu` | `I` | `0x11` | — | `MEM` | `2c` | `lbu rd, imm16(rs1)` |
| `lh` | `I` | `0x12` | — | `MEM` | `2c` | `lh rd, imm16(rs1)` |
| `lhu` | `I` | `0x13` | — | `MEM` | `2c` | `lhu rd, imm16(rs1)` |
| `lw` | `I` | `0x14` | — | `MEM` | `2c` | `lw rd, imm16(rs1)` |
| `sb` | `S` | `0x18` | — | `MEM` | `1c` | `sb rs2, imm16(rs1)` |
| `sh` | `S` | `0x19` | — | `MEM` | `1c` | `sh rs2, imm16(rs1)` |
| `sw` | `S` | `0x1A` | — | `MEM` | `1c` | `sw rs2, imm16(rs1)` |
| `beq` | `B` | `0x20` | — | `BRANCH` | `1c` | `beq rs1, rs2, label` |
| `bne` | `B` | `0x21` | — | `BRANCH` | `1c` | `bne rs1, rs2, label` |
| `blt` | `B` | `0x22` | — | `BRANCH` | `1c` | `blt rs1, rs2, label` |
| `bge` | `B` | `0x23` | — | `BRANCH` | `1c` | `bge rs1, rs2, label` |
| `bltu` | `B` | `0x24` | — | `BRANCH` | `1c` | `bltu rs1, rs2, label` |
| `bgeu` | `B` | `0x25` | — | `BRANCH` | `1c` | `bgeu rs1, rs2, label` |
| `jal` | `J` | `0x26` | — | `BRANCH` | `1c` | `jal rd, label` |
| `jalr` | `I` | `0x27` | — | `BRANCH` | `1c` | `jalr rd, imm16(rs1)` |

#### Formal Semantics — Extension `I`

- **`add`** (`add rd, rs1, rs2`): rd = rs1 + rs2 (wrapping 32-bit)
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1] + GPR[rs2]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `add t0, a0, a1`
- **`sub`** (`sub rd, rs1, rs2`): rd = rs1 - rs2 (wrapping 32-bit)
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1] - GPR[rs2]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sub t0, a0, a1`
- **`and`** (`and rd, rs1, rs2`): rd = rs1 & rs2
  - **Semantics:** `GPR[rd] <- GPR[rs1] & GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `and t0, a0, a1`
- **`or`** (`or rd, rs1, rs2`): rd = rs1 | rs2
  - **Semantics:** `GPR[rd] <- GPR[rs1] | GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `or t0, a0, a1`
- **`xor`** (`xor rd, rs1, rs2`): rd = rs1 ^ rs2
  - **Semantics:** `GPR[rd] <- GPR[rs1] ^ GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `xor t0, a0, a1`
- **`nor`** (`nor rd, rs1, rs2`): rd = ~(rs1 | rs2)
  - **Semantics:** `GPR[rd] <- u32(~(GPR[rs1] | GPR[rs2])); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `nor t0, a0, a1`
- **`sll`** (`sll rd, rs1, rs2`): rd = rs1 << (rs2 & 31)
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1] << (GPR[rs2] & 31)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `sll t0, a0, t1`
- **`srl`** (`srl rd, rs1, rs2`): rd = (u32)rs1 >> (rs2 & 31)
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1]) >> (GPR[rs2] & 31); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `srl t0, a0, t1`
- **`sra`** (`sra rd, rs1, rs2`): rd = (s32)rs1 >> (rs2 & 31)
  - **Semantics:** `GPR[rd] <- u32(s32(GPR[rs1]) >> (GPR[rs2] & 31)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `sra t0, a0, t1`
- **`slt`** (`slt rd, rs1, rs2`): rd = ((s32)rs1 < (s32)rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (s32(GPR[rs1]) < s32(GPR[rs2])) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `slt t0, a0, a1`
- **`sltu`** (`sltu rd, rs1, rs2`): rd = ((u32)rs1 < (u32)rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (u32(GPR[rs1]) < u32(GPR[rs2])) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sltu t0, a0, a1`
- **`seq`** (`seq rd, rs1, rs2`): rd = (rs1 == rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (GPR[rs1] == GPR[rs2]) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `seq t0, a0, a1`
- **`sne`** (`sne rd, rs1, rs2`): rd = (rs1 != rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (GPR[rs1] != GPR[rs2]) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sne t0, a0, a1`
- **`sge`** (`sge rd, rs1, rs2`): rd = ((s32)rs1 >= (s32)rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (s32(GPR[rs1]) >= s32(GPR[rs2])) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sge t0, a0, a1`
- **`sgeu`** (`sgeu rd, rs1, rs2`): rd = ((u32)rs1 >= (u32)rs2) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (u32(GPR[rs1]) >= u32(GPR[rs2])) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sgeu t0, a0, a1`
- **`slli`** (`slli rd, rs1, shamt`): rd = rs1 << shamt5
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1] << imm5a); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `slli t0, a0, 4`
- **`srli`** (`srli rd, rs1, shamt`): rd = (u32)rs1 >> shamt5
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1]) >> imm5a; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `srli t0, a0, 4`
- **`srai`** (`srai rd, rs1, shamt`): rd = (s32)rs1 >> shamt5
  - **Semantics:** `GPR[rd] <- u32(s32(GPR[rs1]) >> imm5a); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `srai t0, a0, 4`
- **`movhi`** (`movhi rd, uimm16`): rd = uimm16 << 16
  - **Semantics:** `GPR[rd] <- u32(uimm16 << 16); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `movhi t0, 0xF000`
- **`addi`** (`addi rd, rs1, imm16`): rd = rs1 + sext(imm16)
  - **Semantics:** `GPR[rd] <- u32(GPR[rs1] + sext16(imm16)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `addi sp, sp, -16`
- **`slti`** (`slti rd, rs1, imm16`): rd = ((s32)rs1 < sext(imm16)) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (s32(GPR[rs1]) < sext16(imm16)) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `slti t0, a0, 10`
- **`sltiu`** (`sltiu rd, rs1, imm16`): rd = ((u32)rs1 < (u32)sext(imm16)) ? 1 : 0
  - **Semantics:** `GPR[rd] <- (u32(GPR[rs1]) < u32(sext16(imm16))) ? 1 : 0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `sltiu t0, a0, 10`
- **`andi`** (`andi rd, rs1, uimm16`): rd = rs1 & zext(imm16)
  - **Semantics:** `GPR[rd] <- GPR[rs1] & zext16(uimm16); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `andi t0, a0, 0xFF`
- **`ori`** (`ori rd, rs1, uimm16`): rd = rs1 | zext(imm16)
  - **Semantics:** `GPR[rd] <- GPR[rs1] | zext16(uimm16); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `ori t0, t0, 0x0100`
- **`xori`** (`xori rd, rs1, uimm16`): rd = rs1 ^ zext(imm16)
  - **Semantics:** `GPR[rd] <- GPR[rs1] ^ zext16(uimm16); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `xori t0, a0, 0x0F`
- **`lui`** (`lui rd, imm20`): rd = imm20 << 12
  - **Semantics:** `GPR[rd] <- u32(imm20 << 12); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `lui t0, 0x10000`
- **`auipc`** (`auipc rd, imm20`): rd = PC + (sext(imm20) << 12)
  - **Semantics:** `GPR[rd] <- u32(PC + (sext20(imm20) << 12)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `ALU` (1 cycle) | Traps: None | `auipc t0, %pcrel_hi(sym)`
- **`lb`** (`lb rd, imm16(rs1)`): rd = sext(MEM8[rs1 + sext(imm16)])
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_R(va); GPR[rd] <- sext(MEM8[rs1 + sext(imm16)]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_FAULT` | `lb t0, 4(sp)`
- **`lbu`** (`lbu rd, imm16(rs1)`): rd = zext(MEM8[rs1 + sext(imm16)])
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_R(va); GPR[rd] <- zext(MEM8[rs1 + sext(imm16)]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_FAULT` | `lbu t0, 4(sp)`
- **`lh`** (`lh rd, imm16(rs1)`): rd = sext(MEM16[rs1 + sext(imm16)])
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_R(va); GPR[rd] <- sext(MEM16[rs1 + sext(imm16)]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_FAULT`, `EXC_LOAD_MISALIGN` | `lh t0, 4(sp)`
- **`lhu`** (`lhu rd, imm16(rs1)`): rd = zext(MEM16[rs1 + sext(imm16)])
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_R(va); GPR[rd] <- zext(MEM16[rs1 + sext(imm16)]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_FAULT`, `EXC_LOAD_MISALIGN` | `lhu t0, 4(sp)`
- **`lw`** (`lw rd, imm16(rs1)`): rd = MEM32[rs1 + sext(imm16)]
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_R(va); GPR[rd] <- MEM32[rs1 + sext(imm16)]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_FAULT`, `EXC_LOAD_MISALIGN` | `lw t0, 4(sp)`
- **`sb`** (`sb rs2, imm16(rs1)`): MEM8[rs1 + sext(imm16)] = rs2[7:0]
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_W(va); MEM8[rs1 + sext(imm16)] = rs2[7:0]; clear_res(va); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (1 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_FAULT` | `sb a0, 0(sp)`
- **`sh`** (`sh rs2, imm16(rs1)`): MEM16[rs1 + sext(imm16)] = rs2[15:0]
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_W(va); MEM16[rs1 + sext(imm16)] = rs2[15:0]; clear_res(va); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (1 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_FAULT`, `EXC_STORE_MISALIGN` | `sh a0, 0(sp)`
- **`sw`** (`sw rs2, imm16(rs1)`): MEM32[rs1 + sext(imm16)] = rs2
  - **Semantics:** `va = u32(GPR[rs1] + sext16(imm16)); check_align_mpu_W(va); MEM32[rs1 + sext(imm16)] = rs2; clear_res(va); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (1 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_FAULT`, `EXC_STORE_MISALIGN` | `sw a0, 0(sp)`
- **`beq`** (`beq rs1, rs2, label`): if (rs1 == rs2) PC += sext(imm16) << 2
  - **Semantics:** `if (rs1 == rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `beq t0, t1, loop`
- **`bne`** (`bne rs1, rs2, label`): if (rs1 != rs2) PC += sext(imm16) << 2
  - **Semantics:** `if (rs1 != rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `bne t0, t1, loop`
- **`blt`** (`blt rs1, rs2, label`): if ((s32)rs1 < (s32)rs2) PC += sext(imm16) << 2
  - **Semantics:** `if ((s32)rs1 < (s32)rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `blt t0, t1, loop`
- **`bge`** (`bge rs1, rs2, label`): if ((s32)rs1 >= (s32)rs2) PC += sext(imm16) << 2
  - **Semantics:** `if ((s32)rs1 >= (s32)rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `bge t0, t1, loop`
- **`bltu`** (`bltu rs1, rs2, label`): if ((u32)rs1 < (u32)rs2) PC += sext(imm16) << 2
  - **Semantics:** `if ((u32)rs1 < (u32)rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `bltu t0, t1, loop`
- **`bgeu`** (`bgeu rs1, rs2, label`): if ((u32)rs1 >= (u32)rs2) PC += sext(imm16) << 2
  - **Semantics:** `if ((u32)rs1 >= (u32)rs2) PC += sext(imm16) << 2; else PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `bgeu t0, t1, loop`
- **`jal`** (`jal rd, label`): rd = PC + 4; PC += sext(imm21) << 2
  - **Semantics:** `GPR[rd] <- PC + 4; PC <- u32(PC + (sext21(imm21) << 2))`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `jal ra, uart_puts`
- **`jalr`** (`jalr rd, imm16(rs1)`): t = PC + 4; PC = (rs1 + sext(imm16)) & ~3; rd = t
  - **Semantics:** `t = PC + 4; PC <- u32(GPR[rs1] + sext16(imm16)) & ~3; GPR[rd] <- t`
  - **Pipeline / Traps / Example:** `BRANCH` (1 cycle) | Traps: `EXC_INSTR_MISALIGN` | `jalr zero, 0(ra)`

### 4.2 Extension `M` — Integer Multiply and Divide (Mandatory, 8 Instructions)

Signed and unsigned 32x32->64 multiplication and deterministic 32-bit division/remainder.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `mul` | `R` | `0x02` | `f11=0x000` | `MUL` | `2c` | `mul rd, rs1, rs2` |
| `mulh` | `R` | `0x02` | `f11=0x001` | `MUL` | `2c` | `mulh rd, rs1, rs2` |
| `mulhsu` | `R` | `0x02` | `f11=0x002` | `MUL` | `2c` | `mulhsu rd, rs1, rs2` |
| `mulhu` | `R` | `0x02` | `f11=0x003` | `MUL` | `2c` | `mulhu rd, rs1, rs2` |
| `div` | `R` | `0x02` | `f11=0x004` | `DIV` | `32c` | `div rd, rs1, rs2` |
| `divu` | `R` | `0x02` | `f11=0x005` | `DIV` | `32c` | `divu rd, rs1, rs2` |
| `rem` | `R` | `0x02` | `f11=0x006` | `DIV` | `32c` | `rem rd, rs1, rs2` |
| `remu` | `R` | `0x02` | `f11=0x007` | `DIV` | `32c` | `remu rd, rs1, rs2` |

#### Formal Semantics — Extension `M`

- **`mul`** (`mul rd, rs1, rs2`): rd = ((s64)(s32)rs1 * (s64)(s32)rs2)[31:0]
  - **Semantics:** `GPR[rd] <- u32((s64(s32(GPR[rs1])) * s64(s32(GPR[rs2]))) & 0xFFFFFFFF); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MUL` (2 cycle) | Traps: None | `mul t0, a0, a1`
- **`mulh`** (`mulh rd, rs1, rs2`): rd = ((s64)(s32)rs1 * (s64)(s32)rs2)[63:32]
  - **Semantics:** `GPR[rd] <- u32((s64(s32(GPR[rs1])) * s64(s32(GPR[rs2]))) >> 32); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MUL` (2 cycle) | Traps: None | `mulh t0, a0, a1`
- **`mulhsu`** (`mulhsu rd, rs1, rs2`): rd = ((s64)(s32)rs1 * (u64)(u32)rs2)[63:32]
  - **Semantics:** `GPR[rd] <- u32((s64(s32(GPR[rs1])) * u64(GPR[rs2])) >> 32); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MUL` (2 cycle) | Traps: None | `mulhsu t0, a0, a1`
- **`mulhu`** (`mulhu rd, rs1, rs2`): rd = ((u64)(u32)rs1 * (u64)(u32)rs2)[63:32]
  - **Semantics:** `GPR[rd] <- u32((u64(GPR[rs1]) * u64(GPR[rs2])) >> 32); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MUL` (2 cycle) | Traps: None | `mulhu t0, a0, a1`
- **`div`** (`div rd, rs1, rs2`): rd = signed(rs1) / signed(rs2); div-by-0->-1; MIN/-1->MIN
  - **Semantics:** `GPR[rd] <- (rs2==0) ? -1 : ((rs1==INT_MIN && rs2==-1) ? INT_MIN : trunc(s32(rs1)/s32(rs2))); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DIV` (32 cycle) | Traps: None | `div t0, a0, a1`
- **`divu`** (`divu rd, rs1, rs2`): rd = unsigned(rs1) / unsigned(rs2); div-by-0->0xFFFFFFFF
  - **Semantics:** `GPR[rd] <- (rs2==0) ? 0xFFFFFFFF : (u32(rs1) / u32(rs2)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DIV` (32 cycle) | Traps: None | `divu t0, a0, a1`
- **`rem`** (`rem rd, rs1, rs2`): rd = signed(rs1) % signed(rs2); rem-by-0->rs1; MIN%-1->0
  - **Semantics:** `GPR[rd] <- (rs2==0) ? rs1 : ((rs1==INT_MIN && rs2==-1) ? 0 : s32(rs1) % s32(rs2)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DIV` (32 cycle) | Traps: None | `rem t0, a0, a1`
- **`remu`** (`remu rd, rs1, rs2`): rd = unsigned(rs1) % unsigned(rs2); rem-by-0->rs1
  - **Semantics:** `GPR[rd] <- (rs2==0) ? rs1 : (u32(rs1) % u32(rs2)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DIV` (32 cycle) | Traps: None | `remu t0, a0, a1`

### 4.3 Extension `A` — Atomics (Mandatory, 11 Instructions)

Load-Reserved/Store-Conditional (LR.W/SC.W) and Atomic Memory Operations (AMO*) with aq/rl ordering.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `lr.w` | `R` | `0x28` | `amo=0x00` | `ATOMIC` | `3c` | `lr.w[.aq][.rl] rd, (rs1)` |
| `sc.w` | `R` | `0x28` | `amo=0x01` | `ATOMIC` | `3c` | `sc.w[.aq][.rl] rd, rs2, (rs1)` |
| `amoswap.w` | `R` | `0x28` | `amo=0x02` | `ATOMIC` | `3c` | `amoswap.w[.aq][.rl] rd, rs2, (rs1)` |
| `amoadd.w` | `R` | `0x28` | `amo=0x03` | `ATOMIC` | `3c` | `amoadd.w[.aq][.rl] rd, rs2, (rs1)` |
| `amoand.w` | `R` | `0x28` | `amo=0x04` | `ATOMIC` | `3c` | `amoand.w[.aq][.rl] rd, rs2, (rs1)` |
| `amoor.w` | `R` | `0x28` | `amo=0x05` | `ATOMIC` | `3c` | `amoor.w[.aq][.rl] rd, rs2, (rs1)` |
| `amoxor.w` | `R` | `0x28` | `amo=0x06` | `ATOMIC` | `3c` | `amoxor.w[.aq][.rl] rd, rs2, (rs1)` |
| `amomin.w` | `R` | `0x28` | `amo=0x07` | `ATOMIC` | `3c` | `amomin.w[.aq][.rl] rd, rs2, (rs1)` |
| `amomax.w` | `R` | `0x28` | `amo=0x08` | `ATOMIC` | `3c` | `amomax.w[.aq][.rl] rd, rs2, (rs1)` |
| `amominu.w` | `R` | `0x28` | `amo=0x09` | `ATOMIC` | `3c` | `amominu.w[.aq][.rl] rd, rs2, (rs1)` |
| `amomaxu.w` | `R` | `0x28` | `amo=0x0A` | `ATOMIC` | `3c` | `amomaxu.w[.aq][.rl] rd, rs2, (rs1)` |

#### Formal Semantics — Extension `A`

- **`lr.w`** (`lr.w[.aq][.rl] rd, (rs1)`): Load-reserved 32-bit word and establish reservation set
  - **Semantics:** `va=GPR[rs1]; val=MEM32[va]; res_valid=1; res_addr=va; GPR[rd]<-val; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_LOAD_MISALIGN`, `EXC_STORE_FAULT` | `lr.w.aq t0, (a0)`
- **`sc.w`** (`sc.w[.aq][.rl] rd, rs2, (rs1)`): Store-conditional 32-bit word; rd=0 on success else 1
  - **Semantics:** `va=GPR[rs1]; if(res_valid && res_addr==va){MEM32[va]<-GPR[rs2]; GPR[rd]<-0;} else GPR[rd]<-1; res_valid=0; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `sc.w.rl t1, a1, (a0)`
- **`amoswap.w`** (`amoswap.w[.aq][.rl] rd, rs2, (rs1)`): Atomic swap word at (rs1) with rs2
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amoswap(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amoswap.w.aqrl t0, a1, (a0)`
- **`amoadd.w`** (`amoadd.w[.aq][.rl] rd, rs2, (rs1)`): Atomic add rs2 to word at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amoadd(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amoadd.w.aqrl t0, a1, (a0)`
- **`amoand.w`** (`amoand.w[.aq][.rl] rd, rs2, (rs1)`): Atomic AND rs2 with word at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amoand(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amoand.w.aqrl t0, a1, (a0)`
- **`amoor.w`** (`amoor.w[.aq][.rl] rd, rs2, (rs1)`): Atomic OR rs2 with word at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amoor(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amoor.w.aqrl t0, a1, (a0)`
- **`amoxor.w`** (`amoxor.w[.aq][.rl] rd, rs2, (rs1)`): Atomic XOR rs2 with word at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amoxor(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amoxor.w.aqrl t0, a1, (a0)`
- **`amomin.w`** (`amomin.w[.aq][.rl] rd, rs2, (rs1)`): Atomic signed min at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amomin(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amomin.w.aqrl t0, a1, (a0)`
- **`amomax.w`** (`amomax.w[.aq][.rl] rd, rs2, (rs1)`): Atomic signed max at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amomax(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amomax.w.aqrl t0, a1, (a0)`
- **`amominu.w`** (`amominu.w[.aq][.rl] rd, rs2, (rs1)`): Atomic unsigned min at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amominu(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amominu.w.aqrl t0, a1, (a0)`
- **`amomaxu.w`** (`amomaxu.w[.aq][.rl] rd, rs2, (rs1)`): Atomic unsigned max at (rs1)
  - **Semantics:** `va=GPR[rs1]; bus_lock(va): old=MEM32[va]; MEM32[va]<-amomaxu(old, GPR[rs2]); GPR[rd]<-old; PC<-PC+4`
  - **Pipeline / Traps / Example:** `ATOMIC` (3 cycle) | Traps: `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN`, `EXC_STORE_FAULT` | `amomaxu.w.aqrl t0, a1, (a0)`

### 4.4 Extension `B` — Bit Manipulation (Mandatory, 28 Instructions)

Single-cycle CLZ/CTZ/POPCNT, endian/bit reverse, rotate, min/max, single-bit ops, and bitfield extract.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `clz` | `R` | `0x03` | `f11=0x000` | `BIT` | `1c` | `clz rd, rs1` |
| `ctz` | `R` | `0x03` | `f11=0x001` | `BIT` | `1c` | `ctz rd, rs1` |
| `popcnt` | `R` | `0x03` | `f11=0x002` | `BIT` | `1c` | `popcnt rd, rs1` |
| `rev` | `R` | `0x03` | `f11=0x003` | `BIT` | `1c` | `rev rd, rs1` |
| `bitrev` | `R` | `0x03` | `f11=0x004` | `BIT` | `1c` | `bitrev rd, rs1` |
| `sext.b` | `R` | `0x03` | `f11=0x005` | `BIT` | `1c` | `sext.b rd, rs1` |
| `sext.h` | `R` | `0x03` | `f11=0x006` | `BIT` | `1c` | `sext.h rd, rs1` |
| `zext.h` | `R` | `0x03` | `f11=0x007` | `BIT` | `1c` | `zext.h rd, rs1` |
| `rol` | `R` | `0x03` | `f11=0x010` | `BIT` | `1c` | `rol rd, rs1, rs2` |
| `ror` | `R` | `0x03` | `f11=0x011` | `BIT` | `1c` | `ror rd, rs1, rs2` |
| `andn` | `R` | `0x03` | `f11=0x012` | `BIT` | `1c` | `andn rd, rs1, rs2` |
| `orn` | `R` | `0x03` | `f11=0x013` | `BIT` | `1c` | `orn rd, rs1, rs2` |
| `xnor` | `R` | `0x03` | `f11=0x014` | `BIT` | `1c` | `xnor rd, rs1, rs2` |
| `min` | `R` | `0x03` | `f11=0x015` | `BIT` | `1c` | `min rd, rs1, rs2` |
| `max` | `R` | `0x03` | `f11=0x016` | `BIT` | `1c` | `max rd, rs1, rs2` |
| `minu` | `R` | `0x03` | `f11=0x017` | `BIT` | `1c` | `minu rd, rs1, rs2` |
| `maxu` | `R` | `0x03` | `f11=0x018` | `BIT` | `1c` | `maxu rd, rs1, rs2` |
| `bset` | `R` | `0x03` | `f11=0x019` | `BIT` | `1c` | `bset rd, rs1, rs2` |
| `bclr` | `R` | `0x03` | `f11=0x01A` | `BIT` | `1c` | `bclr rd, rs1, rs2` |
| `binv` | `R` | `0x03` | `f11=0x01B` | `BIT` | `1c` | `binv rd, rs1, rs2` |
| `bext` | `R` | `0x03` | `f11=0x01C` | `BIT` | `1c` | `bext rd, rs1, rs2` |
| `rori` | `SH` | `0x05` | `f6=0x03` | `SHIFT` | `1c` | `rori rd, rs1, shamt` |
| `bseti` | `SH` | `0x05` | `f6=0x04` | `SHIFT` | `1c` | `bseti rd, rs1, bit5` |
| `bclri` | `SH` | `0x05` | `f6=0x05` | `SHIFT` | `1c` | `bclri rd, rs1, bit5` |
| `binvi` | `SH` | `0x05` | `f6=0x06` | `SHIFT` | `1c` | `binvi rd, rs1, bit5` |
| `bexti` | `SH` | `0x05` | `f6=0x07` | `SHIFT` | `1c` | `bexti rd, rs1, bit5` |
| `bfextu` | `SH` | `0x05` | `f6=0x10` | `SHIFT` | `1c` | `bfextu rd, rs1, lsb, width` |
| `bfexts` | `SH` | `0x05` | `f6=0x11` | `SHIFT` | `1c` | `bfexts rd, rs1, lsb, width` |

#### Formal Semantics — Extension `B`

- **`clz`** (`clz rd, rs1`): Count leading zero bits (0..32)
  - **Semantics:** `GPR[rd] <- count_leading_zeros32(GPR[rs1]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `clz t0, a0`
- **`ctz`** (`ctz rd, rs1`): Count trailing zero bits (0..32)
  - **Semantics:** `GPR[rd] <- count_trailing_zeros32(GPR[rs1]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `ctz t0, a0`
- **`popcnt`** (`popcnt rd, rs1`): Population count of 1 bits (0..32)
  - **Semantics:** `GPR[rd] <- sum_{i=0..31} ((GPR[rs1] >> i) & 1); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `popcnt t0, a0`
- **`rev`** (`rev rd, rs1`): 32-bit byte-order swap (endianness swap)
  - **Semantics:** `GPR[rd] <- bswap32(GPR[rs1]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `rev t0, a0`
- **`bitrev`** (`bitrev rd, rs1`): 32-bit bit-order reversal
  - **Semantics:** `GPR[rd][i] <- GPR[rs1][31-i] for i=0..31; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `bitrev t0, a0`
- **`sext.b`** (`sext.b rd, rs1`): Sign-extend bits [7:0] to 32 bits
  - **Semantics:** `GPR[rd] <- sext8(GPR[rs1][7:0]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `sext.b t0, a0`
- **`sext.h`** (`sext.h rd, rs1`): Sign-extend bits [15:0] to 32 bits
  - **Semantics:** `GPR[rd] <- sext16(GPR[rs1][15:0]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `sext.h t0, a0`
- **`zext.h`** (`zext.h rd, rs1`): Zero-extend bits [15:0] to 32 bits
  - **Semantics:** `GPR[rd] <- zext16(GPR[rs1][15:0]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `zext.h t0, a0`
- **`rol`** (`rol rd, rs1, rs2`): Rotate left by rs2[4:0]
  - **Semantics:** `s = GPR[rs2]&31; GPR[rd] <- (GPR[rs1]<<s) | (GPR[rs1]>>(32-s)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `rol t0, a0, t1`
- **`ror`** (`ror rd, rs1, rs2`): Rotate right by rs2[4:0]
  - **Semantics:** `s = GPR[rs2]&31; GPR[rd] <- (GPR[rs1]>>s) | (GPR[rs1]<<(32-s)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `ror t0, a0, t1`
- **`andn`** (`andn rd, rs1, rs2`): rd = rs1 & ~rs2
  - **Semantics:** `GPR[rd] <- GPR[rs1] & ~GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `andn t0, a0, a1`
- **`orn`** (`orn rd, rs1, rs2`): rd = rs1 | ~rs2
  - **Semantics:** `GPR[rd] <- GPR[rs1] | ~GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `orn t0, a0, a1`
- **`xnor`** (`xnor rd, rs1, rs2`): rd = ~(rs1 ^ rs2)
  - **Semantics:** `GPR[rd] <- ~(GPR[rs1] ^ GPR[rs2]); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `xnor t0, a0, a1`
- **`min`** (`min rd, rs1, rs2`): rd = min((s32)rs1, (s32)rs2)
  - **Semantics:** `GPR[rd] <- (s32(GPR[rs1]) < s32(GPR[rs2])) ? GPR[rs1] : GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `min t0, a0, a1`
- **`max`** (`max rd, rs1, rs2`): rd = max((s32)rs1, (s32)rs2)
  - **Semantics:** `GPR[rd] <- (s32(GPR[rs1]) > s32(GPR[rs2])) ? GPR[rs1] : GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `max t0, a0, a1`
- **`minu`** (`minu rd, rs1, rs2`): rd = min((u32)rs1, (u32)rs2)
  - **Semantics:** `GPR[rd] <- (u32(GPR[rs1]) < u32(GPR[rs2])) ? GPR[rs1] : GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `minu t0, a0, a1`
- **`maxu`** (`maxu rd, rs1, rs2`): rd = max((u32)rs1, (u32)rs2)
  - **Semantics:** `GPR[rd] <- (u32(GPR[rs1]) > u32(GPR[rs2])) ? GPR[rs1] : GPR[rs2]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `maxu t0, a0, a1`
- **`bset`** (`bset rd, rs1, rs2`): rd = rs1 | (1 << (rs2 & 31))
  - **Semantics:** `GPR[rd] <- GPR[rs1] | (1u << (GPR[rs2]&31)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `bset t0, a0, t1`
- **`bclr`** (`bclr rd, rs1, rs2`): rd = rs1 & ~(1 << (rs2 & 31))
  - **Semantics:** `GPR[rd] <- GPR[rs1] & ~(1u << (GPR[rs2]&31)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `bclr t0, a0, t1`
- **`binv`** (`binv rd, rs1, rs2`): rd = rs1 ^ (1 << (rs2 & 31))
  - **Semantics:** `GPR[rd] <- GPR[rs1] ^ (1u << (GPR[rs2]&31)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `binv t0, a0, t1`
- **`bext`** (`bext rd, rs1, rs2`): rd = (rs1 >> (rs2 & 31)) & 1
  - **Semantics:** `GPR[rd] <- (GPR[rs1] >> (GPR[rs2]&31)) & 1u; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `BIT` (1 cycle) | Traps: None | `bext t0, a0, t1`
- **`rori`** (`rori rd, rs1, shamt`): Rotate right by shamt5
  - **Semantics:** `GPR[rd] <- (GPR[rs1]>>imm5a) | (GPR[rs1]<<(32-imm5a)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `rori t0, a0, 8`
- **`bseti`** (`bseti rd, rs1, bit5`): rd = rs1 | (1 << bit5)
  - **Semantics:** `GPR[rd] <- GPR[rs1] | (1u << imm5a); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `bseti t0, a0, 3`
- **`bclri`** (`bclri rd, rs1, bit5`): rd = rs1 & ~(1 << bit5)
  - **Semantics:** `GPR[rd] <- GPR[rs1] & ~(1u << imm5a); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `bclri t0, a0, 3`
- **`binvi`** (`binvi rd, rs1, bit5`): rd = rs1 ^ (1 << bit5)
  - **Semantics:** `GPR[rd] <- GPR[rs1] ^ (1u << imm5a); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `binvi t0, a0, 3`
- **`bexti`** (`bexti rd, rs1, bit5`): rd = (rs1 >> bit5) & 1
  - **Semantics:** `GPR[rd] <- (GPR[rs1] >> imm5a) & 1u; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `bexti t0, a0, 3`
- **`bfextu`** (`bfextu rd, rs1, lsb, width`): Zero-extended bitfield extract [lsb+width-1:lsb]
  - **Semantics:** `w=imm5b+1; GPR[rd] <- (GPR[rs1] >> imm5a) & mask(w); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `bfextu t0, a0, 8, 8`
- **`bfexts`** (`bfexts rd, rs1, lsb, width`): Sign-extended bitfield extract [lsb+width-1:lsb]
  - **Semantics:** `w=imm5b+1; GPR[rd] <- sext((GPR[rs1] >> imm5a) & mask(w), w); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `SHIFT` (1 cycle) | Traps: None | `bfexts t0, a0, 8, 8`

### 4.5 Extension `Zfx` — Embedded DSP and Saturating Fixed-Point (Mandatory, 20 Instructions)

Saturating arithmetic, Q15/Q31 fractional multiplies, packed dual-16 SIMD, and 64-bit DSP accumulator.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `qadd` | `R` | `0x04` | `f11=0x000` | `DSP` | `1c` | `qadd rd, rs1, rs2` |
| `qsub` | `R` | `0x04` | `f11=0x001` | `DSP` | `1c` | `qsub rd, rs1, rs2` |
| `qaddu` | `R` | `0x04` | `f11=0x002` | `DSP` | `1c` | `qaddu rd, rs1, rs2` |
| `qsubu` | `R` | `0x04` | `f11=0x003` | `DSP` | `1c` | `qsubu rd, rs1, rs2` |
| `q15mul` | `R` | `0x04` | `f11=0x004` | `DSP` | `2c` | `q15mul rd, rs1, rs2` |
| `q31mul` | `R` | `0x04` | `f11=0x005` | `DSP` | `2c` | `q31mul rd, rs1, rs2` |
| `add16` | `R` | `0x04` | `f11=0x006` | `DSP` | `1c` | `add16 rd, rs1, rs2` |
| `sub16` | `R` | `0x04` | `f11=0x007` | `DSP` | `1c` | `sub16 rd, rs1, rs2` |
| `qadd16` | `R` | `0x04` | `f11=0x008` | `DSP` | `1c` | `qadd16 rd, rs1, rs2` |
| `qsub16` | `R` | `0x04` | `f11=0x009` | `DSP` | `1c` | `qsub16 rd, rs1, rs2` |
| `dot16` | `R` | `0x04` | `f11=0x00A` | `DSP` | `2c` | `dot16 rd, rs1, rs2` |
| `macc` | `R` | `0x04` | `f11=0x010` | `DSP` | `2c` | `macc rs1, rs2` |
| `msub` | `R` | `0x04` | `f11=0x011` | `DSP` | `2c` | `msub rs1, rs2` |
| `maccu` | `R` | `0x04` | `f11=0x012` | `DSP` | `2c` | `maccu rs1, rs2` |
| `msubu` | `R` | `0x04` | `f11=0x013` | `DSP` | `2c` | `msubu rs1, rs2` |
| `clracc` | `R` | `0x04` | `f11=0x014` | `DSP` | `1c` | `clracc` |
| `mfacclo` | `R` | `0x04` | `f11=0x015` | `DSP` | `1c` | `mfacclo rd` |
| `mfacchi` | `R` | `0x04` | `f11=0x016` | `DSP` | `1c` | `mfacchi rd` |
| `mtacclo` | `R` | `0x04` | `f11=0x017` | `DSP` | `1c` | `mtacclo rs1` |
| `mtacchi` | `R` | `0x04` | `f11=0x018` | `DSP` | `1c` | `mtacchi rs1` |

#### Formal Semantics — Extension `Zfx`

- **`qadd`** (`qadd rd, rs1, rs2`): Signed 32-bit saturating add
  - **Semantics:** `GPR[rd] <- sat_s32(s64(s32(GPR[rs1])) + s64(s32(GPR[rs2]))); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qadd t0, a0, a1`
- **`qsub`** (`qsub rd, rs1, rs2`): Signed 32-bit saturating subtract
  - **Semantics:** `GPR[rd] <- sat_s32(s64(s32(GPR[rs1])) - s64(s32(GPR[rs2]))); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qsub t0, a0, a1`
- **`qaddu`** (`qaddu rd, rs1, rs2`): Unsigned 32-bit saturating add
  - **Semantics:** `GPR[rd] <- sat_u32(u64(GPR[rs1]) + u64(GPR[rs2])); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qaddu t0, a0, a1`
- **`qsubu`** (`qsubu rd, rs1, rs2`): Unsigned 32-bit saturating subtract
  - **Semantics:** `GPR[rd] <- sat_u32(s64(GPR[rs1]) - s64(GPR[rs2])); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qsubu t0, a0, a1`
- **`q15mul`** (`q15mul rd, rs1, rs2`): Q1.15 x Q1.15 -> Q1.31 saturating fractional multiply
  - **Semantics:** `GPR[rd] <- sat_s32((s32(s16(GPR[rs1])) * s32(s16(GPR[rs2]))) << 1); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `q15mul t0, a0, a1`
- **`q31mul`** (`q31mul rd, rs1, rs2`): Q1.31 x Q1.31 -> Q1.31 saturating fractional multiply
  - **Semantics:** `GPR[rd] <- sat_s32((s64(s32(GPR[rs1])) * s64(s32(GPR[rs2]))) >> 31); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `q31mul t0, a0, a1`
- **`add16`** (`add16 rd, rs1, rs2`): Dual packed 16-bit wrapping addition
  - **Semantics:** `GPR[rd][15:0] <- rs1[15:0]+rs2[15:0]; GPR[rd][31:16] <- rs1[31:16]+rs2[31:16]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `add16 t0, a0, a1`
- **`sub16`** (`sub16 rd, rs1, rs2`): Dual packed 16-bit wrapping subtraction
  - **Semantics:** `GPR[rd][15:0] <- rs1[15:0]-rs2[15:0]; GPR[rd][31:16] <- rs1[31:16]-rs2[31:16]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `sub16 t0, a0, a1`
- **`qadd16`** (`qadd16 rd, rs1, rs2`): Dual packed signed 16-bit saturating addition
  - **Semantics:** `Lane-wise sat_s16(s16(rs1_i) + s16(rs2_i)) for i in {0,1}; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qadd16 t0, a0, a1`
- **`qsub16`** (`qsub16 rd, rs1, rs2`): Dual packed signed 16-bit saturating subtraction
  - **Semantics:** `Lane-wise sat_s16(s16(rs1_i) - s16(rs2_i)) for i in {0,1}; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `qsub16 t0, a0, a1`
- **`dot16`** (`dot16 rd, rs1, rs2`): Dual packed s16 dot product saturated to s32
  - **Semantics:** `GPR[rd] <- sat_s32(s16(rs1_lo)*s16(rs2_lo) + s16(rs1_hi)*s16(rs2_hi)); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `dot16 t0, a0, a1`
- **`macc`** (`macc rs1, rs2`): ACC += (s64)(s32)rs1 * (s64)(s32)rs2
  - **Semantics:** `ACC <- u64(ACC + s64(s32(GPR[rs1])) * s64(s32(GPR[rs2]))); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `macc t3, t4`
- **`msub`** (`msub rs1, rs2`): ACC -= (s64)(s32)rs1 * (s64)(s32)rs2
  - **Semantics:** `ACC <- u64(ACC - s64(s32(GPR[rs1])) * s64(s32(GPR[rs2]))); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `msub t3, t4`
- **`maccu`** (`maccu rs1, rs2`): ACC += (u64)(u32)rs1 * (u64)(u32)rs2
  - **Semantics:** `ACC <- u64(ACC + u64(GPR[rs1]) * u64(GPR[rs2])); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `maccu t3, t4`
- **`msubu`** (`msubu rs1, rs2`): ACC -= (u64)(u32)rs1 * (u64)(u32)rs2
  - **Semantics:** `ACC <- u64(ACC - u64(GPR[rs1]) * u64(GPR[rs2])); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (2 cycle) | Traps: None | `msubu t3, t4`
- **`clracc`** (`clracc`): ACC = 0
  - **Semantics:** `ACC <- 64'd0; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `clracc`
- **`mfacclo`** (`mfacclo rd`): rd = ACC[31:0]
  - **Semantics:** `GPR[rd] <- ACC[31:0]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `mfacclo s0`
- **`mfacchi`** (`mfacchi rd`): rd = ACC[63:32]
  - **Semantics:** `GPR[rd] <- ACC[63:32]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `mfacchi s1`
- **`mtacclo`** (`mtacclo rs1`): ACC[31:0] = rs1
  - **Semantics:** `ACC[31:0] <- GPR[rs1]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `mtacclo t0`
- **`mtacchi`** (`mtacchi rs1`): ACC[63:32] = rs1
  - **Semantics:** `ACC[63:32] <- GPR[rs1]; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `DSP` (1 cycle) | Traps: None | `mtacchi t1`

### 4.6 Extension `SYS` — Privileged, Trap, CSR, and MPU Control (Mandatory, 14 Instructions)

Dual-mode privilege (Kernel/User), CSR access, hardware MPU synchronization, fences, WFI, SYSCALL, and ERET.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `csrrw` | `CSR` | `0x2C` | `sub4=0x0` | `CSR` | `1c` | `csrrw rd, csr, rs1` |
| `csrrs` | `CSR` | `0x2C` | `sub4=0x1` | `CSR` | `1c` | `csrrs rd, csr, rs1` |
| `csrrc` | `CSR` | `0x2C` | `sub4=0x2` | `CSR` | `1c` | `csrrc rd, csr, rs1` |
| `csrrwi` | `CSR` | `0x2C` | `sub4=0x4` | `CSR` | `1c` | `csrrwi rd, csr, uimm5` |
| `csrrsi` | `CSR` | `0x2C` | `sub4=0x5` | `CSR` | `1c` | `csrrsi rd, csr, uimm5` |
| `csrrci` | `CSR` | `0x2C` | `sub4=0x6` | `CSR` | `1c` | `csrrci rd, csr, uimm5` |
| `eret` | `SYS` | `0x2D` | `sub4=0x0` | `SYS` | `1c` | `eret` |
| `wfi` | `SYS` | `0x2D` | `sub4=0x1` | `SYS` | `1c` | `wfi` |
| `fence` | `SYS` | `0x2D` | `sub4=0x2` | `SYS` | `1c` | `fence [pred, succ]` |
| `fence.i` | `SYS` | `0x2D` | `sub4=0x3` | `SYS` | `1c` | `fence.i` |
| `mpu.inv` | `SYS` | `0x2D` | `sub4=0x4` | `SYS` | `1c` | `mpu.inv` |
| `halt` | `SYS` | `0x2D` | `sub4=0xF` | `SYS` | `1c` | `halt` |
| `syscall` | `SYS_IMM` | `0x2E` | — | `SYS` | `1c` | `syscall [uimm16]` |
| `break` | `SYS_IMM` | `0x2F` | — | `SYS` | `1c` | `break [uimm16]` |

#### Formal Semantics — Extension `SYS`

- **`csrrw`** (`csrrw rd, csr, rs1`): Atomic CSR read and write
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and write; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrw t0, psw, a0`
- **`csrrs`** (`csrrs rd, csr, rs1`): Atomic CSR read and set bits
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and set bits; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrs t0, psw, a0`
- **`csrrc`** (`csrrc rd, csr, rs1`): Atomic CSR read and clear bits
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and clear bits; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrc t0, psw, a0`
- **`csrrwi`** (`csrrwi rd, csr, uimm5`): Atomic CSR read and write 5-bit immediate
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and write 5-bit immediate; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrwi t0, psw, 1`
- **`csrrsi`** (`csrrsi rd, csr, uimm5`): Atomic CSR read and set bits using uimm5
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and set bits using uimm5; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrsi t0, psw, 1`
- **`csrrci`** (`csrrci rd, csr, uimm5`): Atomic CSR read and clear bits using uimm5
  - **Semantics:** `check_csr_priv_rw(csr12); Atomic CSR read and clear bits using uimm5; PC <- PC + 4`
  - **Pipeline / Traps / Example:** `CSR` (1 cycle) | Traps: `EXC_PRIV_VIOLATION`, `EXC_ILLEGAL_INSTR` | `csrrci t0, psw, 1`
- **`eret`** (`eret`): Kernel trap return: PC=EPC, PSW=EPSW, auto-swap KSP/USP if returning to User
  - **Semantics:** `if(PRIV==0) trap(PRIV); if(!EPSW.PRIV && PSW.AUTO_SP) swap(KSP,USP); PSW<-EPSW; PC<-EPC`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_PRIV_VIOLATION` | `eret`
- **`wfi`** (`wfi`): Wait for interrupt (low-power clock-gated RTOS idle)
  - **Semantics:** `if(PRIV==0) trap(PRIV); gate_core_clock_until_pending_irq(); PC<-PC+4`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_PRIV_VIOLATION` | `wfi`
- **`fence`** (`fence [pred, succ]`): Memory/IO ordering barrier
  - **Semantics:** `enforce_io_mem_order(pred=imm12[7:4], succ=imm12[3:0]); PC<-PC+4`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: None | `fence iorw, iorw`
- **`fence.i`** (`fence.i`): Synchronize instruction fetch pipeline/icache with data stores
  - **Semantics:** `drain_store_buf(); invalidate_icache_prefetch(); PC<-PC+4`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: None | `fence.i`
- **`mpu.inv`** (`mpu.inv`): Commit and synchronize updated Hardware MPU region registers
  - **Semantics:** `if(PRIV==0) trap(PRIV); flush_mpu_latches(); PC<-PC+4`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_PRIV_VIOLATION` | `mpu.inv`
- **`halt`** (`halt`): Kernel halt / simulation completion signal
  - **Semantics:** `if(PRIV==0) trap(PRIV); assert_core_halted(exit_code=GPR[10])`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_PRIV_VIOLATION` | `halt`
- **`syscall`** (`syscall [uimm16]`): Enter Kernel trap EXC_SYSCALL with ETVAL = uimm16
  - **Semantics:** `raise_trap(EXC_SYSCALL, uimm16, PC)`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_SYSCALL` | `syscall 42`
- **`break`** (`break [uimm16]`): Enter EXC_BREAKPOINT trap with ETVAL = uimm16
  - **Semantics:** `raise_trap(EXC_BREAKPOINT, uimm16, PC)`
  - **Pipeline / Traps / Example:** `SYS` (1 cycle) | Traps: `EXC_BREAKPOINT` | `break 1`

### 4.7 Extension `F` — Single-Precision IEEE-754 Floating-Point (Optional) (Optional, 22 Instructions)

32x32-bit floating-point registers (f0-f31) and IEEE-754 single-precision arithmetic.

| Mnemonic | Fmt | Opcode | Sub-Encoding | Unit | Lat | Syntax |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `flw` | `I` | `0x30` | — | `MEM` | `2c` | `flw fd, imm16(rs1)` |
| `fsw` | `S` | `0x31` | — | `MEM` | `3c` | `fsw fs2, imm16(rs1)` |
| `fadd.s` | `R` | `0x32` | `f11=0x000` | `FPU` | `3c` | `fadd.s fd, fs1, fs2` |
| `fsub.s` | `R` | `0x32` | `f11=0x001` | `FPU` | `3c` | `fsub.s fd, fs1, fs2` |
| `fmul.s` | `R` | `0x32` | `f11=0x002` | `FPU` | `3c` | `fmul.s fd, fs1, fs2` |
| `fdiv.s` | `R` | `0x32` | `f11=0x003` | `FPU` | `12c` | `fdiv.s fd, fs1, fs2` |
| `fsqrt.s` | `R` | `0x32` | `f11=0x004` | `FPU` | `12c` | `fsqrt.s fd, fs1` |
| `fmin.s` | `R` | `0x32` | `f11=0x005` | `FPU` | `2c` | `fmin.s fd, fs1, fs2` |
| `fmax.s` | `R` | `0x32` | `f11=0x006` | `FPU` | `2c` | `fmax.s fd, fs1, fs2` |
| `fsgnj.s` | `R` | `0x32` | `f11=0x007` | `FPU` | `2c` | `fsgnj.s fd, fs1, fs2` |
| `fsgnjn.s` | `R` | `0x32` | `f11=0x008` | `FPU` | `2c` | `fsgnjn.s fd, fs1, fs2` |
| `fsgnjx.s` | `R` | `0x32` | `f11=0x009` | `FPU` | `2c` | `fsgnjx.s fd, fs1, fs2` |
| `feq.s` | `R` | `0x32` | `f11=0x010` | `FPU` | `2c` | `feq.s rd, fs1, fs2` |
| `flt.s` | `R` | `0x32` | `f11=0x011` | `FPU` | `2c` | `flt.s rd, fs1, fs2` |
| `fle.s` | `R` | `0x32` | `f11=0x012` | `FPU` | `2c` | `fle.s rd, fs1, fs2` |
| `fcvt.w.s` | `R` | `0x32` | `f11=0x013` | `FPU` | `3c` | `fcvt.w.s rd, fs1` |
| `fcvt.wu.s` | `R` | `0x32` | `f11=0x014` | `FPU` | `3c` | `fcvt.wu.s rd, fs1` |
| `fcvt.s.w` | `R` | `0x32` | `f11=0x015` | `FPU` | `3c` | `fcvt.s.w fd, rs1` |
| `fcvt.s.wu` | `R` | `0x32` | `f11=0x016` | `FPU` | `3c` | `fcvt.s.wu fd, rs1` |
| `fmv.x.w` | `R` | `0x32` | `f11=0x017` | `FPU` | `2c` | `fmv.x.w rd, fs1` |
| `fmv.w.x` | `R` | `0x32` | `f11=0x018` | `FPU` | `2c` | `fmv.w.x fd, rs1` |
| `fclass.s` | `R` | `0x32` | `f11=0x019` | `FPU` | `2c` | `fclass.s rd, fs1` |

#### Formal Semantics — Extension `F`

- **`flw`** (`flw fd, imm16(rs1)`): Load 32-bit float into FPR fd
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Load 32-bit float into FPR fd (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR`, `EXC_MPU_FAULT`, `EXC_LOAD_MISALIGN` | `flw fa0, 0(a0)`
- **`fsw`** (`fsw fs2, imm16(rs1)`): Store 32-bit float from FPR fs2
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Store 32-bit float from FPR fs2 (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `MEM` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR`, `EXC_MPU_FAULT`, `EXC_STORE_MISALIGN` | `fsw fa2, 0(a0)`
- **`fadd.s`** (`fadd.s fd, fs1, fs2`): IEEE-754 single-precision add
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision add (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fadd.s fa0, fa1, fa2`
- **`fsub.s`** (`fsub.s fd, fs1, fs2`): IEEE-754 single-precision subtract
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision subtract (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fsub.s fa0, fa1, fa2`
- **`fmul.s`** (`fmul.s fd, fs1, fs2`): IEEE-754 single-precision multiply
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision multiply (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fmul.s fa0, fa1, fa2`
- **`fdiv.s`** (`fdiv.s fd, fs1, fs2`): IEEE-754 single-precision divide
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision divide (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (12 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fa0iv.s fa0, fa1, fa2`
- **`fsqrt.s`** (`fsqrt.s fd, fs1`): IEEE-754 single-precision square root
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision square root (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (12 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fsqrt.s fa0, fa1`
- **`fmin.s`** (`fmin.s fd, fs1, fs2`): IEEE-754 single-precision minimum
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision minimum (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fmin.s fa0, fa1, fa2`
- **`fmax.s`** (`fmax.s fd, fs1, fs2`): IEEE-754 single-precision maximum
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); IEEE-754 single-precision maximum (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fmax.s fa0, fa1, fa2`
- **`fsgnj.s`** (`fsgnj.s fd, fs1, fs2`): Sign injection from fs2 into fs1
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Sign injection from fs2 into fs1 (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fsgnj.s fa0, fa1, fa2`
- **`fsgnjn.s`** (`fsgnjn.s fd, fs1, fs2`): Negated sign injection
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Negated sign injection (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fsgnjn.s fa0, fa1, fa2`
- **`fsgnjx.s`** (`fsgnjx.s fd, fs1, fs2`): XOR sign injection
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); XOR sign injection (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fsgnjx.s fa0, fa1, fa2`
- **`feq.s`** (`feq.s rd, fs1, fs2`): Floating-point == comparison to GPR
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Floating-point == comparison to GPR (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `feq.s t0, fa1, fa2`
- **`flt.s`** (`flt.s rd, fs1, fs2`): Floating-point < comparison to GPR
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Floating-point < comparison to GPR (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `flt.s t0, fa1, fa2`
- **`fle.s`** (`fle.s rd, fs1, fs2`): Floating-point <= comparison to GPR
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Floating-point <= comparison to GPR (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fle.s t0, fa1, fa2`
- **`fcvt.w.s`** (`fcvt.w.s rd, fs1`): Convert float to signed 32-bit int
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Convert float to signed 32-bit int (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fcvt.w.s t0, fa1`
- **`fcvt.wu.s`** (`fcvt.wu.s rd, fs1`): Convert float to unsigned 32-bit int
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Convert float to unsigned 32-bit int (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fcvt.wu.s t0, fa1`
- **`fcvt.s.w`** (`fcvt.s.w fd, rs1`): Convert signed 32-bit int to float
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Convert signed 32-bit int to float (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fcvt.s.w fa0, a0`
- **`fcvt.s.wu`** (`fcvt.s.wu fd, rs1`): Convert unsigned 32-bit int to float
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Convert unsigned 32-bit int to float (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (3 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fcvt.s.wu fa0, a0`
- **`fmv.x.w`** (`fmv.x.w rd, fs1`): Bitwise move float register to GPR
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Bitwise move float register to GPR (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fmv.x.w t0, fa1`
- **`fmv.w.x`** (`fmv.w.x fd, rs1`): Bitwise move GPR to float register
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Bitwise move GPR to float register (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fmv.w.x fa0, a0`
- **`fclass.s`** (`fclass.s rd, fs1`): Classify IEEE-754 float value into 10-bit mask
  - **Semantics:** `require(EXT_F && PSW.FPU_EN); Classify IEEE-754 float value into 10-bit mask (updates FCSR sticky fflags); PC <- PC + 4`
  - **Pipeline / Traps / Example:** `FPU` (2 cycle) | Traps: `EXC_ILLEGAL_INSTR` | `fclass.s t0, fa1`

---

## 5. Memory Consistency Model (`MS32-WMO`) & Atomic Semantics

1. **Normal Memory (`0x0000_0000`–`0x307F_FFFF`):** Weak Memory Ordering (`MS32-WMO`). Hardware/compilers use `fence pred, succ` and atomic `.aq`/`.rl` ordering bits (`funct11[1:0]`) to enforce cross-core and DMA visibility.
2. **MMIO Space (`0xF000_0000`–`0xFFFF_FFFF`):** Strictly non-speculative, uncached, strong program order. Memory accesses never bypass unresolved branches.
3. **`fence pred, succ`:** `[7:4] = pred`, `[3:0] = succ` encoding `{I=MMIO Read, O=MMIO Write, R=Mem Read, W=Mem Write}`. Bare `fence` defaults to `fence iorw, iorw` (`0x0FF`).
4. **`fence.i`:** Drains store buffers and invalidates instruction fetch buffers / I-Cache so self-modifying code or Boot ROM -> ITCM copy executes newly written instructions cleanly.
5. **`lr.w` / `sc.w` Forward-Progress Contract:** Reservations track 4-byte aligned word addresses. Any intervening store (`sw`/`sh`/`sb`), external bus write, or trap entry clears `reservation_valid`. Software spin loops should limit non-load/store instructions between `lr.w` and `sc.w` to avoid livelock.

---

## 6. Privileged Architecture, Trap State Machine & All 58 CSRs

### 6.1 Privilege Levels & Transitions
- **`PRIV = 1` (Kernel Mode):** Boot reset state. Full access to all 58 CSRs, `ERET`, `WFI`, `MPU.INV`, `HALT`, and physical RAM/MMIO.
- **`PRIV = 0` (User Mode):** Unprivileged RTOS tasks. Accessing Kernel CSRs or executing `ERET`/`WFI`/`MPU.INV`/`HALT` raises `EXC_PRIV_VIOLATION` (`code = 9`).

### 6.2 Trap Entry & Exit Hardware Sequence
- **On Trap Entry:** `EPSW <- PSW`; `EPC <- faulting_pc` (sync exception) or `next_pc` (interrupt); `ECAUSE <- {is_irq, 15'b0, code}`; `ETVAL <- fault_info`; if `(EPSW.PRIV == 0 && PSW.AUTO_SP == 1)` then `USP <- r2; r2 <- KSP`; `PSW.PRIV <- 1; PSW.IE <- 0`; `PC <- VTBASE_target`.
- **On `ERET`:** If `PSW.PRIV == 0` raise `EXC_PRIV_VIOLATION`; if `(EPSW.PRIV == 0 && PSW.AUTO_SP == 1)` then `KSP <- r2; r2 <- USP`; `PSW <- EPSW`; `PC <- EPC`.

### 6.3 Synchronous Exception Priority Hierarchy (Highest to Lowest)
1. `EXC_INSTR_MISALIGN` (`PC[1:0] != 0`)
2. `EXC_MPU_FAULT` (Instruction fetch execute permission denied)
3. `EXC_INSTR_FAULT` (Instruction fetch bus error)
4. `EXC_ILLEGAL_INSTR` (`0x00000000`, `0xFFFFFFFF`, invalid opcode/CSR, RO CSR write, disabled FPU)
5. `EXC_PRIV_VIOLATION` (Privileged instruction or Kernel CSR accessed in User mode)
6. `EXC_BREAKPOINT` (`BREAK` or hardware debug trigger match)
7. `EXC_SYSCALL` (`SYSCALL uimm16`)
8. `EXC_LOAD_MISALIGN` / `EXC_STORE_MISALIGN`
9. `EXC_MPU_FAULT` (Data Read/Write permission denied)
10. `EXC_LOAD_FAULT` / `EXC_STORE_FAULT` / `EXC_BUS_TIMEOUT`

### 6.4 Complete CSR Registry (58 CSRs)

| Addr | Name | Access | Priv | Description |
| :---: | :--- | :---: | :---: | :--- |
| `0x000` | `isa_id` | `RO` | `U` | Architecture ID and major/minor spec version (0x4D530100) |
| `0x001` | `ext_mask` | `RO` | `U` | Implemented ISA extension bitmask (I,M,A,B,Zfx,SYS,F) |
| `0x002` | `impl_id` | `RO` | `U` | SoC / Microarchitecture implementation ID (Nucleus assigns ID/rev) |
| `0x003` | `hart_id` | `RO` | `U` | Hardware core / thread index (0 for primary core) |
| `0x010` | `psw` | `RW` | `K` | Processor Status Word: [0]=PRIV, [1]=IE, [2]=FPU_EN, [3]=MPU_EN, [4]=AUTO_SP, [5]=KMPU_EN, [11:8]=PRIO_THRESH |
| `0x011` | `epsw` | `RW` | `K` | Saved PSW captured on trap entry and restored by ERET |
| `0x012` | `epc` | `RW` | `K` | Exception Program Counter |
| `0x013` | `ecause` | `RW` | `K` | Trap Cause: [31]=1 for IRQ else 0; [15:0]=exception/IRQ ID |
| `0x014` | `etval` | `RW` | `K` | Trap Value: faulting address, opcode, or SYSCALL/BREAK imm16 |
| `0x015` | `vtbase` | `RW` | `K` | Vector Table Base: [31:2] base addr, [1:0] mode (0=direct, 1=jump-slot vectored) |
| `0x016` | `ksp` | `RW` | `K` | Kernel Stack Pointer (auto-swapped with r2/sp on User->Kernel trap when PSW.AUTO_SP=1) |
| `0x017` | `usp` | `RW` | `K` | User Stack Pointer (auto-saved from r2/sp on User->Kernel trap and restored on ERET) |
| `0x018` | `kscratch0` | `RW` | `K` | Kernel scratch register 0 |
| `0x019` | `kscratch1` | `RW` | `K` | Kernel scratch register 1 |
| `0x01A` | `kscratch2` | `RW` | `K` | Kernel scratch register 2 |
| `0x01B` | `kscratch3` | `RW` | `K` | Kernel scratch register 3 |
| `0x030` | `irq_en` | `RW` | `K` | 32-bit interrupt enable bitmask (IRQ0..IRQ31) |
| `0x031` | `irq_pend` | `RW` | `K` | 32-bit interrupt pending status (bit 1 SW_IRQ writable for RTOS yield) |
| `0x032` | `irq_prio0` | `RW` | `K` | 4-bit priorities for IRQ0..IRQ7 (nibble i = IRQ i) |
| `0x033` | `irq_prio1` | `RW` | `K` | 4-bit priorities for IRQ8..IRQ15 |
| `0x034` | `irq_prio2` | `RW` | `K` | 4-bit priorities for IRQ16..IRQ23 |
| `0x035` | `irq_prio3` | `RW` | `K` | 4-bit priorities for IRQ24..IRQ31 |
| `0x03A` | `irq_ack` | `RO` | `K` | Highest pending enabled IRQ ID (0xFFFFFFFF if none) |
| `0x050` | `cycle` | `RO` | `U` | Lower 32 bits of 64-bit hardware cycle counter |
| `0x051` | `cycleh` | `RO` | `U` | Upper 32 bits of 64-bit hardware cycle counter |
| `0x052` | `time` | `RO` | `U` | Lower 32 bits of monotonic deterministic timer |
| `0x053` | `timeh` | `RO` | `U` | Upper 32 bits of monotonic deterministic timer |
| `0x054` | `timecmp` | `RW` | `K` | Lower 32 bits of timer compare (fires IRQ0 when TIME >= TIMECMP) |
| `0x055` | `timecmph` | `RW` | `K` | Upper 32 bits of timer compare |
| `0x056` | `instret` | `RO` | `U` | Lower 32 bits of retired instructions counter |
| `0x057` | `instreth` | `RO` | `U` | Upper 32 bits of retired instructions counter |
| `0x080` | `mpu_cfg` | `RW` | `K` | MPU Global Config: [3:0]=num_regions(8), [7:4]=fault_kind, [11:8]=fault_region, [16]=bg_kern_rwx |
| `0x081` | `mpu_base0` | `RW` | `K` | MPU Region 0 Base[31:8] and Attrs[7:0] (EN,R,W,X,USER,CACHE,LOCK) |
| `0x082` | `mpu_base1` | `RW` | `K` | MPU Region 1 Base and Attrs |
| `0x083` | `mpu_base2` | `RW` | `K` | MPU Region 2 Base and Attrs |
| `0x084` | `mpu_base3` | `RW` | `K` | MPU Region 3 Base and Attrs |
| `0x085` | `mpu_base4` | `RW` | `K` | MPU Region 4 Base and Attrs |
| `0x086` | `mpu_base5` | `RW` | `K` | MPU Region 5 Base and Attrs |
| `0x087` | `mpu_base6` | `RW` | `K` | MPU Region 6 Base and Attrs |
| `0x088` | `mpu_base7` | `RW` | `K` | MPU Region 7 Base and Attrs |
| `0x091` | `mpu_limit0` | `RW` | `K` | MPU Region 0 Inclusive Upper Page Limit[31:8] |
| `0x092` | `mpu_limit1` | `RW` | `K` | MPU Region 1 Inclusive Upper Page Limit[31:8] |
| `0x093` | `mpu_limit2` | `RW` | `K` | MPU Region 2 Inclusive Upper Page Limit[31:8] |
| `0x094` | `mpu_limit3` | `RW` | `K` | MPU Region 3 Inclusive Upper Page Limit[31:8] |
| `0x095` | `mpu_limit4` | `RW` | `K` | MPU Region 4 Inclusive Upper Page Limit[31:8] |
| `0x096` | `mpu_limit5` | `RW` | `K` | MPU Region 5 Inclusive Upper Page Limit[31:8] |
| `0x097` | `mpu_limit6` | `RW` | `K` | MPU Region 6 Inclusive Upper Page Limit[31:8] |
| `0x098` | `mpu_limit7` | `RW` | `K` | MPU Region 7 Inclusive Upper Page Limit[31:8] |
| `0x0A0` | `acc_lo` | `RW` | `U` | DSP 64-bit accumulator low 32 bits |
| `0x0A1` | `acc_hi` | `RW` | `U` | DSP 64-bit accumulator high 32 bits |
| `0x0A2` | `fcsr` | `RW` | `U` | IEEE-754 FPU control and sticky status ([7:5]=rm, [4:0]=fflags) |
| `0x7A0` | `tselect` | `RW` | `K` | Hardware debug trigger selector (0..3) |
| `0x7A1` | `tdata1` | `RW` | `K` | Hardware debug trigger control: [31:28]=type(2=mcontrol), [2]=exec, [1]=store, [0]=load, [12]=action(0=bp,1=debug) |
| `0x7A2` | `tdata2` | `RW` | `K` | Hardware debug trigger match address |
| `0x7A3` | `tdata3` | `RW` | `K` | Hardware debug trigger auxiliary mask/info |
| `0x7B0` | `dcsr` | `RW` | `K` | Hardware debug control/status ([2]=STEP, [8:6]=CAUSE, [15]=EBREAKK, [12]=EBREAKU) |
| `0x7B1` | `dpc` | `RW` | `K` | Debug Program Counter |
| `0x7B2` | `dscratch` | `RW` | `K` | Debug scratch register |

### 6.5 Detailed Bitfield Definitions

#### `PSW` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[0]` | `PRIV` | `1` | `RW` | Current privilege mode (1=Kernel, 0=User) |
| `[1]` | `IE` | `0` | `RW` | Global Interrupt Enable |
| `[2]` | `FPU_EN` | `1/0` | `RW` | Enable F extension instructions (0 traps FPU ops as EXC_ILLEGAL_INSTR for lazy context switch) |
| `[3]` | `MPU_EN` | `0` | `RW` | Enable Hardware MPU enforcement when PRIV=0 |
| `[4]` | `AUTO_SP` | `1` | `RW` | Automatically swap r2/sp between USP and KSP across User<->Kernel transitions |
| `[5]` | `KMPU_EN` | `0` | `RW` | Enable Hardware MPU enforcement in Kernel mode (PRIV=1) |
| `[11:8]` | `PRIO_THRESH` | `0` | `RW` | Minimum priority threshold (interrupts trigger only if prio > PRIO_THRESH) |

#### `VTBASE` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[1:0]` | `MODE` | `0` | `RW` | 0=Direct handler at BASE; 1=Vectored jump slots (Sync at BASE, IRQ i at BASE + (16+i)*4) |
| `[31:2]` | `BASE` | `0` | `RW` | 4-byte aligned trap vector base address |

#### `MPU_CFG` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[3:0]` | `NUM_REGIONS` | `8` | `RO` | Number of implemented hardware MPU regions (8) |
| `[7:4]` | `FAULT_KIND` | `0` | `RW` | Last MPU fault access type (1=Read, 2=Write, 3=Execute) |
| `[11:8]` | `FAULT_REGION` | `0` | `RW` | Matched MPU region index on fault (0..7) or 0xF if unmatched |
| `[16]` | `BG_KERN_RWX` | `0` | `RW` | Allow background RWX for Kernel mode when KMPU_EN=1 and no region matches |

#### `FCSR` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[0]` | `NX` | `0` | `RW` | Inexact sticky flag |
| `[1]` | `UF` | `0` | `RW` | Underflow sticky flag |
| `[2]` | `OF` | `0` | `RW` | Overflow sticky flag |
| `[3]` | `DZ` | `0` | `RW` | Divide by zero sticky flag |
| `[4]` | `NV` | `0` | `RW` | Invalid operation sticky flag |
| `[7:5]` | `RM` | `0` | `RW` | Rounding mode (0=RNE, 1=RTZ, 2=RDN, 3=RUP, 4=RMM) |

#### `ISA_ID` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[7:0]` | `PATCH` | `0` | `RO` | ISA patch revision (0x00) |
| `[15:8]` | `MAJOR_MINOR` | `0x01` | `RO` | ISA major/minor version (0x01 = v1.0) |
| `[31:16]` | `VENDOR_ARCH` | `0x4D53` | `RO` | ASCII architecture signature 'MS' (0x4D53) |

#### `EXT_MASK` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[0]` | `EXT_I` | `1` | `RO` | Base 32-bit Integer ISA |
| `[1]` | `EXT_M` | `1` | `RO` | Hardware Multiply/Divide |
| `[2]` | `EXT_A` | `1` | `RO` | Atomics (LR/SC + AMO) |
| `[3]` | `EXT_B` | `1` | `RO` | Bit Manipulation |
| `[4]` | `EXT_ZFX` | `1` | `RO` | Embedded DSP & Saturating Fixed-Point |
| `[5]` | `EXT_SYS` | `1` | `RO` | Privileged Trap, CSR & Hardware MPU |
| `[6]` | `EXT_F` | `0/1` | `RO` | Optional IEEE-754 Single-Precision FPU |

#### `ECAUSE` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[15:0]` | `CODE` | `0` | `RW` | Exception code (if bit 31==0) or IRQ line ID 0..31 (if bit 31==1) |
| `[30:16]` | `RESERVED` | `0` | `RO` | Reserved zero |
| `[31]` | `INTERRUPT` | `0` | `RW` | 1 if trap caused by asynchronous interrupt, 0 if synchronous exception |

#### `MPU_BASE_BITS` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[0]` | `EN` | `0` | `RW` | Region enable (1=active) |
| `[1]` | `R` | `0` | `RW` | Read permission |
| `[2]` | `W` | `0` | `RW` | Write permission |
| `[3]` | `X` | `0` | `RW` | Instruction execute permission |
| `[4]` | `USER` | `0` | `RW` | Allow User mode (PRIV==0) access when matching |
| `[5]` | `CACHE` | `0` | `RW` | Region cacheable attribute for Nucleus L1 caches |
| `[6]` | `LOCK` | `0` | `RW1S` | Irreversible lock bit until reset (locks both BASEi and LIMITi) |
| `[31:8]` | `BASE_PAGE` | `0` | `RW` | 256-byte aligned inclusive start address bits [31:8] |

#### `TDATA1` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[0]` | `LOAD` | `0` | `RW` | Match data load addresses |
| `[1]` | `STORE` | `0` | `RW` | Match data store addresses |
| `[2]` | `EXEC` | `0` | `RW` | Match instruction fetch PC |
| `[12]` | `ACTION` | `0` | `RW` | 0 = raise EXC_BREAKPOINT, 1 = enter Debug Halt mode |
| `[31:28]` | `TYPE` | `2` | `RW` | Trigger type (2 = address mcontrol comparator) |

#### `DCSR` Bitfields
| Bits | Field | Reset | Access | Description |
| :---: | :--- | :---: | :---: | :--- |
| `[2]` | `STEP` | `0` | `RW` | Single-step enable (halt after retiring 1 instruction) |
| `[8:6]` | `CAUSE` | `0` | `RO` | Debug entry cause (1=swbreak, 2=trigger, 3=haltreq, 4=step) |
| `[12]` | `EBREAKU` | `0` | `RW` | BREAK in User mode enters debug halt instead of trap |
| `[15]` | `EBREAKK` | `0` | `RW` | BREAK in Kernel mode enters debug halt instead of trap |

---

## 7. Exceptions, CLIC Interrupts & 64-Bit Monotonic Timer

### 7.1 Synchronous Exceptions (`ECAUSE[31] == 0`)

| Code | Constant | `ETVAL` Captured Value | Description |
| :---: | :--- | :--- | :--- |
| `0` | `EXC_INSTR_MISALIGN` | Target misaligned PC | Instruction fetch address misaligned (PC[1:0] != 0) |
| `1` | `EXC_INSTR_FAULT` | Faulting fetch address | Instruction fetch bus or MPU execute violation |
| `2` | `EXC_ILLEGAL_INSTR` | Faulting 32-bit opcode word | Illegal, reserved, or unimplemented instruction (including 0x00000000 and 0xFFFFFFFF) |
| `3` | `EXC_BREAKPOINT` | `BREAK uimm16` or trigger address | Software BREAK instruction or hardware debug breakpoint |
| `4` | `EXC_LOAD_MISALIGN` | Misaligned load address | Load address misaligned for LH/LHU/LW/LR/AMO |
| `5` | `EXC_LOAD_FAULT` | Bus-fault load address | Load bus error or MPU read violation |
| `6` | `EXC_STORE_MISALIGN` | Misaligned store address | Store address misaligned for SH/SW/SC/AMO |
| `7` | `EXC_STORE_FAULT` | Bus-fault store address | Store bus error or MPU write violation |
| `8` | `EXC_SYSCALL` | `SYSCALL uimm16` vector | SYSCALL trap from User or Kernel mode |
| `9` | `EXC_PRIV_VIOLATION` | Faulting privileged opcode word | Privileged instruction or Kernel CSR accessed from User mode |
| `10` | `EXC_MPU_FAULT` | Faulting physical address (`MPU_CFG` logs kind/region) | Explicit Hardware MPU region permission violation (ETVAL=fault VA, MPU_CFG records type) |
| `11` | `EXC_BUS_TIMEOUT` | Timed-out peripheral/bus address | SoC peripheral or external SDRAM interconnect timeout |

### 7.2 Standard Interrupt Lines (`ECAUSE[31] == 1`)

| IRQ ID | Constant | Mode-1 Jump Slot | Description |
| :---: | :--- | :---: | :--- |
| `0` | `IRQ_TIMER` | `VTBASE + 0x40` | Deterministic 64-bit TIMECMP RTOS tick / tickless wakeup interrupt |
| `1` | `IRQ_SW` | `VTBASE + 0x44` | Software / deferred RTOS context-switch interrupt (writable via IRQ_PEND[1]) |
| `2` | `IRQ_UART0` | `VTBASE + 0x48` | Primary console UART0 TX/RX interrupt |
| `3` | `IRQ_GPIO` | `VTBASE + 0x4C` | Dock buttons and GPIO pin-change interrupt |
| `4` | `IRQ_SPI0` | `VTBASE + 0x50` | SPI controller / Flash DMA interrupt |
| `5` | `IRQ_I2C0` | `VTBASE + 0x54` | I2C peripheral interrupt |
| `6` | `IRQ_DMA0` | `VTBASE + 0x58` | DMA transfer complete / fault interrupt |
| `7` | `IRQ_HIL_LINK` | `VTBASE + 0x5C` | Dual-board Tang Primer 25K PMOD interconnect interrupt |
| `8` | `IRQ_EXT_BASE` | `VTBASE + 0x60` | External SoC peripheral interrupts IRQ 8..31 |

### 7.3 Priority Masking & Glitch-Free 64-Bit `TIMECMP` Update
- Interrupts only preempt when `PSW.IE == 1` and `prio(irq_id) > PSW.PRIO_THRESH` (`0..15`; reset priorities in `IRQ_PRIO0..3` default to `1`).
- Always write `0xFFFFFFFF` to `TIMECMP` (`0x054`) before updating `TIMECMPH` (`0x055`) and final `TIMECMP` low word.

---

## 8. 8-Region Base+Limit Hardware MPU (`256 B` Granularity)

- Match condition for region `i ∈ [0..7]`: `MPU_BASEi[0] == 1` (`EN`) and `(addr[31:8] >= MPU_BASEi[31:8]) && (addr[31:8] <= MPU_LIMITi[31:8])`.
- **Lowest-Index Priority:** Region 0 overrides Region 1..7, allowing small 256 B guard pages inside larger RAM regions.
- **Irreversible Lock Rule:** Program `MPU_LIMITi` **before** setting `LOCK=1` (`bit 6`) in `MPU_BASEi`. Once locked, writes to both CSRs are ignored until hardware reset.
- **Barrier:** Execute `mpu.inv` after changing MPU descriptors to flush pipeline permission latches.

---

## 9. Hardware Debug, Triggers (`0x7A0`–`0x7B2`) & GDB RSP

- **4 Hardware Triggers (`tselect` = `0..3`):** `tdata1` (`[31:28]=2` `mcontrol`, `[0]=load`, `[1]=store`, `[2]=exec`, `[12]=action`: `0` -> `EXC_BREAKPOINT`, `1` -> Debug Halt), `tdata2` = match address.
- **Single-Step (`DCSR.STEP`):** Retiring 1 instruction latches `DPC = next_pc` and pauses execution (`CAUSE = 4`).
- **GDB RSP (`manuscript gdbserver`):** 32 GPRs + PC (`33 × 32-bit LE`), `Z0` SW breakpoints, `Z1`–`Z4` HW triggers, `m`/`M` memory, `s` step, `c` continue.

---

## 10. Architectural Memory Map & Bit-Level Peripheral MMIO

| Window | Base Address | Max Size | Description |
| :--- | :---: | :---: | :--- |
| `BOOT_ROM` | `0x00000000` | `0x00010000` | 64 KB Reset Boot ROM window (reset PC = 0x00000000) |
| `ITCM_SRAM` | `0x10000000` | `0x00020000` | Up to 128 KB On-Chip FPGA B-SRAM (ITCM/DTCM; 96-112 KB typical on Gowin GW5A-LV25) |
| `EXT_SDRAM` | `0x20000000` | `0x04000000` | 64 MB External Memory window (Tang Primer 25K 40-pin SDRAM module or board PSRAM/DDR) |
| `XIP_FLASH` | `0x30000000` | `0x00800000` | 8 MB Memory-Mapped SPI NOR Flash window |
| `MMIO_BASE` | `0xF0000000` | `0x10000000` | Uncached Peripheral MMIO window (UART0 @ 0xF0000000, GPIO @ 0xF0001000, SPI @ 0xF0002000, HIL-Link @ 0xF0008000) |

### 10.1 `UART0` (`0xF0000000`, IRQ: `IRQ2`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `TX_DATA` | `0x00` | [7:0] Write byte to TX FIFO (16-deep) |
| `RX_DATA` | `0x04` | [7:0] Read oldest byte from RX FIFO (pops entry) |
| `STATUS` | `0x08` | [0]=TX_READY (FIFO not full), [1]=RX_VALID (FIFO non-empty), [2]=TX_IDLE, [3]=RX_OVERRUN (W1C) |
| `BAUD_DIV` | `0x0C` | [15:0] Clock divider (clk_hz / baud_rate, e.g. 434 @ 50 MHz for 115200 baud) |
| `IRQ_CTRL` | `0x10` | [0]=RX_IRQ_EN, [1]=TX_EMPTY_IRQ_EN |

### 10.2 `GPIO` (`0xF0001000`, IRQ: `IRQ3`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `DATA_IN` | `0x00` | [31:0] Synchronized external GPIO & Tang Primer user button inputs |
| `DATA_OUT` | `0x04` | [31:0] Output pin drive latches |
| `DIR` | `0x08` | [31:0] Pin direction (1=output, 0=input) |
| `IRQ_RISE` | `0x0C` | [31:0] Rising-edge interrupt enable mask |
| `IRQ_PEND` | `0x10` | [31:0] Edge-triggered GPIO IRQ status (W1C) |

### 10.3 `SPI0` (`0xF0002000`, IRQ: `IRQ4`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `CTRL` | `0x00` | [0]=ENABLE, [1]=CPOL, [2]=CPHA, [3]=AUTO_CS, [8]=XIP_MODE |
| `STATUS` | `0x04` | [0]=BUSY, [1]=TX_EMPTY, [2]=RX_VALID |
| `TX_DATA` | `0x08` | [7:0] Outbound SPI MOSI byte |
| `RX_DATA` | `0x0C` | [7:0] Captured SPI MISO byte |
| `CLK_DIV` | `0x10` | [15:0] SCLK divider = sys_clk / (2*(div+1)) |
| `CS_MASK` | `0x14` | [3:0] Active-low chip-select lines (CS0 = 8 MB SPI NOR Flash) |

### 10.4 `I2C0` (`0xF0003000`, IRQ: `IRQ5`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `CTRL` | `0x00` | 32-bit control/status/data register |
| `STATUS` | `0x04` | 32-bit control/status/data register |
| `DATA` | `0x08` | 32-bit control/status/data register |
| `CLK_DIV` | `0x0C` | 32-bit control/status/data register |

### 10.5 `DMA0` (`0xF0004000`, IRQ: `IRQ6`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `SRC` | `0x00` | 32-bit control/status/data register |
| `DST` | `0x04` | 32-bit control/status/data register |
| `LEN` | `0x08` | 32-bit control/status/data register |
| `CTRL` | `0x0C` | 32-bit control/status/data register |
| `STATUS` | `0x10` | 32-bit control/status/data register |

### 10.6 `HIL_LINK` (`0xF0008000`, IRQ: `IRQ7`)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `TX_DATA` | `0x00` | [31:0] Push 32-bit word into PMOD HIL outbound FIFO (asserts peer IRQ7) |
| `RX_DATA` | `0x04` | [31:0] Pop 32-bit word from PMOD HIL inbound FIFO |
| `STATUS` | `0x08` | [0]=TX_READY, [1]=RX_VALID, [2]=PEER_LINK_UP, [7:4]=RX_FIFO_COUNT |
| `CTRL` | `0x0C` | [0]=LOOPBACK_EN, [1]=RX_IRQ_EN, [3:2]=PMOD_WIDTH(0=4b,1=8b) |
| `SEQ_NUM` | `0x10` | [31:0] Hardware monotonic packet sequence counter |

### 10.7 `SYSCTRL` (`0xF000F000`, IRQ: None)

| Register | Offset | Bitfield Definition |
| :--- | :---: | :--- |
| `BOARD_ID` | `0x00` | 32-bit control/status/data register |
| `CLK_FREQ_HZ` | `0x04` | 32-bit control/status/data register |
| `RESET_CAUSE` | `0x08` | 32-bit control/status/data register |
| `SOFT_RESET` | `0x0C` | 32-bit control/status/data register |
| `SIM_EXIT` | `0xF0000FFC` | 32-bit control/status/data register |

---

## 11. `MS32-EABI`, Relocation Model & Binary Formats

### 11.1 Calling Convention & Stack Discipline
- **Stack Alignment:** `sp` (`r2`) must remain **16-byte aligned** at all public function boundaries.
- **Argument & Return Passing:** First 6 word arguments in `a0`–`a5` (`r10`–`r15`); 64-bit scalars align to even register pairs or pass split across `a0:a1`; return values in `a0` (32-bit) / `a0:a1` (64-bit); overflow args pass on the stack.
- **Thread Local Storage / RTOS Pointer:** `tp` (`r4`) is reserved for the active thread/TCB pointer (`plasma_tcb_t *`).

### 11.2 Assembler & Linker Relocations

| Relocation | Syntax | Encoding Formula |
| :--- | :--- | :--- |
| `R_MS32_HI16` | `%hi16(sym)` | `(S >> 16) & 0xFFFF` (for `movhi`, zero carry fixup) |
| `R_MS32_LO16` | `%lo16(sym)` | `S & 0xFFFF` (for `ori`) |
| `R_MS32_HI20` | `%hi(sym)` | `((S + 0x800) >> 12) & 0xFFFFF` (for `lui`) |
| `R_MS32_LO12` | `%lo(sym)` | `sext12(S & 0xFFF)` (for `addi` / loads) |
| `R_MS32_PCREL_HI20` | `%pcrel_hi(sym)` | `((S - P + 0x800) >> 12) & 0xFFFFF` (for `auipc`) |
| `R_MS32_PCREL_LO12` | `%pcrel_lo(sym)` | `sext12((S - P_auipc) & 0xFFF)` |
| `R_MS32_BRANCH16` | `beq..bgeu ..., sym` | `((S - P) >> 2)` in 16-bit signed split `{[25:21], [10:0]}` (±128 KB) |
| `R_MS32_JAL21` | `jal rd, sym` | `((S - P) >> 2)` in 21-bit signed `[20:0]` (±4 MB) |

### 11.3 Binary Container Specifications
- **`ELF32` (`EM_MANUSCRIPT = 0x4D53`, `ET_EXEC`):** Little-endian 32-bit ELF carrying `PT_LOAD` program segments plus `.text`, `.symtab`, `.strtab`, and `.shstrtab`.
- **`MS32X` v1 (`24-byte` header):** `<4s'MS32', u32 version=1, u32 entry_addr, u32 load_addr, u32 payload_size, u32 crc32>`.
- **Gowin `.mi`:** `#File_format=Hex`, `#Address_depth=<words>`, `#Data_width=32` for direct Tang Primer 25K B-SRAM initialization.

---

## 12. Deterministic WCET & Timing Model (Reference 5-Stage Core)

| Instruction / Event Class | Nominal Cycles | Determinism Guarantee |
| :--- | :---: | :--- |
| ALU / Shift / BitManip / Saturating DSP (`add`, `clz`, `qadd`, `bfextu`) | `1` | Fixed single-cycle `EX`; zero data-dependent timing |
| Multiply & Multiply-Accumulate (`mul*`, `macc*`, `dot16`, `q15mul`, `q31mul`) | `2` | Fixed 2-cycle pipelined DSP slice execution |
| Division / Remainder (`div`, `divu`, `rem`, `remu`) | `32` | Constant-time iterative divider (side-channel resistant) |
| ITCM / DTCM Load (`lw`, `lh`, `lb`) | `1` (2 if load-use hazard) | Single-cycle SRAM access; zero cache miss jitter in TCM |
| Branch / Jump (`beq..bgeu`, `jal`, `jalr`) | `1` (not taken), `2`–`3` (taken) | Static `EX` resolution with no speculative side effects |
| Trap / Interrupt Entry (`AUTO_SP_SWAP` + Vector Jump) | `3`–`4` | Fixed flush + hardware `USP/KSP` bank swap |
| Exception Return (`ERET`) | `2`–`3` | Atomic `PSW <- EPSW`, `PC <- EPC`, `KSP/USP` restore |
