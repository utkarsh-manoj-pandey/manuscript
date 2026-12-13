# Open-Source Licensing & Governance Strategy Across Manuscript, Nucleus & Plasma

All three repositories in the **Manuscript-32 Ecosystem** are open-source and structured for commercial silicon/FPGA adoption, academic research, explicit patent protection, and clean legal interoperability.

---

## 1. Tri-Repository License Matrix

| Repository | Workspace Path | Artifacts Covered | Selected License | SPDX ID |
| :--- | :--- | :--- | :--- | :---: |
| **Manuscript ISA** | `/home/utkarsh/manuscript` | ISA Specification (`ms32_isa.json`), Reference Manual, Assembler, Linker, Disassembler, Golden ISS, CRTG Fuzzer, Cosim, Compliance Tests | **Apache License 2.0** | `Apache-2.0` |
| **Nucleus CPU SoC** | `/home/utkarsh/nucleus` | SystemVerilog/Verilog RTL Cores, Peripherals, Wishbone/AXI Bridges, Gowin/FPGA Constraints, Synthesis Scripts | **Solderpad Hardware License v2.1** | `SHL-2.1` |
| **Plasma RTOS** | `/home/utkarsh/plasma` | RTOS Kernel, Scheduler, MPU HAL, Trap Handlers, Device Drivers, IPC Stack | **Apache License 2.0** | `Apache-2.0` |

---

## 2. Industrial & Legal Rationale

### 2.1 Why `Apache-2.0` for Manuscript ISA (`/home/utkarsh/manuscript`)
1. **Explicit Patent Grant & Patent Retaliation (Section 3):** Essential for an open Instruction Set Architecture. Every contributor grants royalty-free patent rights covering their ISA extensions and tooling, protecting semiconductor and FPGA adopters from patent litigation.
2. **Permissive Clean-Room Implementations:** Allows companies, universities, and hobbyists to build proprietary or open cores implementing `MS32` without viral copyleft obligations.
3. **Ecosystem Standard:** Matches LLVM, OpenTitan software tooling, and major cloud/embedded toolchains.

### 2.2 Why `Solderpad Hardware License v2.1` (`SHL-2.1`) for Nucleus (`/home/utkarsh/nucleus`)
1. **Built Specifically for RTL & Silicon Hardware:** `SHL-2.1` wraps `Apache-2.0` with explicit hardware definitions covering *"Circuit"*, *"Layout"*, *"FPGA bitstream"*, and *"Manufactured Product"*.
2. **Permissive Silicon Adoption:** Unlike strong copyleft hardware licenses (e.g. `CERN-OHL-S`), `SHL-2.1` lets commercial FPGA/ASIC teams integrate Nucleus into larger products while retaining `Apache-2.0` patent protections and attribution notices.
3. **Proven Silicon Precedent:** Adopted by **lowRISC / OpenTitan (Ibex)** and **OpenHW Group (CORE-V)**.

### 2.3 Why `Apache-2.0` for Plasma RTOS (`/home/utkarsh/plasma`)
1. **Commercial Application Linking:** Unlike `GPL`, `Apache-2.0` allows proprietary embedded firmware applications to link statically against Plasma RTOS without forcing disclosure of customer application code (matching **Zephyr RTOS** and **Apache NuttX**).
2. **Uniform Patent Peace:** Sharing `Apache-2.0` terms across ISA, hardware (via `SHL-2.1`), and RTOS removes legal friction across the entire vertical stack.

---

## 3. License Comparison Considered

| Candidate License | Considered For | Why Chosen / Not Chosen |
| :--- | :--- | :--- |
| **`Apache-2.0`** | Manuscript & Plasma | **Chosen:** Explicit patent grant + permissive commercial adoption |
| **`SHL-2.1`** | Nucleus SoC RTL | **Chosen:** Apache-2.0 semantics tailored explicitly for HDL/FPGA/ASIC hardware |
| `MIT` / `BSD-2/3` | All | Lacks explicit patent grant & retaliation clause needed for industrial ISA/silicon |
| `GPLv2` / `GPLv3` | Plasma RTOS | Forces viral source disclosure on statically linked RTOS firmware applications |
| `CERN-OHL-P v2` | Nucleus SoC RTL | Viable permissive alternative, though `SHL-2.1` integrates more tightly with `Apache-2.0` |

---

## 4. Cross-Repo Generated File Licensing

Headers generated via `python3 -m manuscript gen-headers` (`ms32_isa_pkg.sv`, `ms32_decoder_ref.sv`, `ms32_decoder_sva.svh`, `ms32_csr.h`, `ms32_abi.h`, `ms32_intrinsics.h`, `nucleus_tang_primer_25k.ld`) carry `Apache-2.0` notices, making them 100% license-compatible when checked into `/home/utkarsh/nucleus` (`SHL-2.1`) and `/home/utkarsh/plasma` (`Apache-2.0`).
