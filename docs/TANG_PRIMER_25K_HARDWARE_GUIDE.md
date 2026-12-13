# FPGA & Hardware Bring-Up Guide — Sipeed Tang Primer 25K Dock (`GW5A-LV25`) & Portable Targets

**Target ISA:** Manuscript-32 (`MS32`) v1.0.0  
**Target SoC Repository:** `/home/utkarsh/nucleus`  
**Primary Reference Hardware:** **2 × Sipeed Tang Primer 25K Dock** (`Gowin GW5A-LV25MG121`)  
**Generic FPGA Support:** Xilinx Artix-7 / Zynq, Lattice ECP5, Intel Cyclone V/10 via Wishbone B4 / AXI4-Lite wrappers

---

## 1. Sipeed Tang Primer 25K Dock Silicon Inventory (`GW5A-LV25MG121`)

| Hardware Subsystem | Verified Chip / Dock Specification | Nucleus SoC Allocation Strategy |
| :--- | :--- | :--- |
| **FPGA Silicon** | Gowin Arora-V `GW5A-LV25MG121` | `MS32IMAB_Zfx` + Peripherals (`50–81 MHz` target) |
| **Logic Cells (`LUT4`)** | `23,040` LUT4 | ~`5,800 – 8,400` LUT4 (~25–36% utilization) |
| **Flip-Flops (`REG`)** | `23,040` registers | ~`3,900 – 5,600` FFs (~17–24% utilization) |
| **Block SRAM (`B-SRAM`)** | `56` blocks × `18 Kbits` (`1,008 Kbits` total) | `8` Boot ROM + `44` TDP ITCM/DTCM (`88 KB`) + `4` FIFOs |
| **Distributed SRAM (`S-SRAM`)** | `180 Kbits` | `32 × 32` GPR RegFile (`2R1W`, `1 Kbit`) + small buffers |
| **Hard DSP Multipliers** | `28` × `18×18-bit` slices | `4` for `32×32->64` Mul + `2` for `DOT16` + `ACC64` |
| **On-Chip PLLs** | `6` PLLs | `PLL0` (`sys_clk` + `uart_clk`), `PLL1` (`sdram_clk` shifted) |
| **On-Board SPI NOR Flash** | `64 Mbits` (`8 MB`) | Stage-1 XIP / Firmware storage (`0x3000_0000 – 0x307F_FFFF`) |
| **Dock SDRAM Header** | `40-pin` (`2×20`) expansion header | Optional `32 MB` / `64 MB` SDRAM (`0x2000_0000+`) |
| **Dock User & Debug I/O** | USB-C JTAG+UART, `3 × PMOD`, `2 × Buttons`, `USB-A Host`, `75 GPIO` | UART0 console (`115200`), JTAG DMI, Dual-Board PMOD HIL |

---

## 2. Clocking, PLLs & Reset Architecture

### 2.1 Clock Tree Derivation (`Gowin rPLL`)
The Tang Primer 25K core board oscillator (`50 MHz` on standard revisions, or configurable input `CLK_IN`) feeds `rPLL`:
- **`clk_sys` (`50.0 MHz` baseline, `75.0 MHz` / `81.0 MHz` performance):** Drives CPU 5-stage pipeline (`IF/ID/EX/MEM/WB`), ITCM/DTCM B-SRAM, Hardware MPU, CLIC arbiter, and Wishbone/AXI interconnect.
- **`clk_sdram` (`100.0 MHz` @ `0°` + `clk_sdram_dq` @ `-135°` phase shift):** Drives optional 40-pin external SDRAM controller with clean setup/hold window on DQ pins.
- **`uart_baud_div`:** `CLK_FREQ_HZ` exposed read-only at `SYSCTRL.CLK_FREQ_HZ` (`0xF000F004`, `50_000_000` default) so Plasma RTOS computes `BAUD_DIV = clk_hz / 115200` (`434` @ `50 MHz`) dynamically without hardcoded clock constants.

### 2.2 Synchronous Reset Tree
- External reset button + `!pll_lock` feed a **2-stage asynchronous-assert, synchronous-deassert reset synchronizer** (`rst_sync_n`).
- On reset deassertion: `PSW = 0x0000_0015` (`PRIV=1`, `AUTO_SP=1`, `FPU_EN=1/0`), `PC = 0x0000_0000` (`BOOT_ROM`), `MPU_CFG[3:0] = 8`.

---

## 3. Memory Map, B-SRAM Block Layout & Gowin `.mi` Flow

### 3.1 Physical B-SRAM Allocation (`56` Blocks Total)

Each `GW5A` `18-Kbit` B-SRAM configured in `512 × 32` (`16-bit/32-bit` byte-enabled SDP/TDP) provides `2 KB` of byte-addressable 32-bit storage (`56 × 2 KB = 112 KB` maximum byte capacity):

| Hardware Memory Block | Address Range | Byte Size | B-SRAM Count | Port Mode | Init Source |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **`BOOT_ROM`** | `0x0000_0000 – 0x0000_3FFF` | `16 KB` | **8 blocks** | Single-Port ROM (`RX`) | `bootrom.mi` (`manuscript asm --format gowin_mi`) |
| **`ITCM_DTCM_RAM`** | `0x1000_0000 – 0x1001_5FFF` | `88 KB` | **44 blocks** | **True Dual-Port (`Port A: IF`, `Port B: MEM`)** | Boot-loaded from XIP Flash or `.mi` |
| **`UART0 / HIL FIFOs`** | `0xF000_0000+` | Buffers | **4 blocks** (or S-SRAM) | Simple Dual-Port | Hardware reset |

*(Leaving `4` B-SRAM blocks when FIFOs use S-SRAM, or `0` blocks wasted across all `56` blocks!)*

### 3.2 Gowin EDA B-SRAM Initialization Workflow

```bash
# Generate Gowin .mi directly from Manuscript Boot ROM or firmware
python3 -m manuscript asm examples/boot_rom_xip.s -o bootrom.mi --format gowin_mi
```
Produces exact Gowin EDA B-SRAM IP initialization format:
```text
#File_format=Hex
#Address_depth=64
#Data_width=32
1D400000
...
```

### 3.3 `8 MB` SPI NOR Flash Partition Map (`0x3000_0000`)

| Flash Offset | CPU XIP Address | Size | Contents |
| :--- | :---: | :---: | :--- |
| `0x000000` | `0x3000_0000` | `2 MB` | FPGA Configuration Bitstream (`.fs`) — Gowin reserves low SPI Flash for FPGA config! |
| `0x200000` | `0x3020_0000` | `1 MB` | Stage-1 Primary Firmware / **Plasma RTOS** `MS32X` / `ELF32` Image |
| `0x300000` | `0x3030_0000` | `1 MB` | Golden Fallback Image (Recovery Boot if Primary CRC32 fails) |
| `0x400000` | `0x3040_0000` | `4 MB` | LittleFS / Read-Only Asset Storage / Telemetry Log |

*(Crucial Tang Primer 25K hardware detail: **Never overwrite SPI Flash offset `0x000000` from software**, as that holds the Gowin FPGA bitstream itself! Software/RTOS firmware images live safely at `0x200000+`, `0x3020_0000` in CPU space!)*

---

## 4. Dual-Board (`2 × Tang Primer 25K Dock`) Hardware-in-the-Loop (HIL) Setup

### 4.1 Physical PMOD Interconnect Specification (`HIL_LINK @ 0xF000_8000`)

Connect **PMOD1** (8-pin data + control) between **Board #0 (DUT)** and **Board #1 (HIL Peer / Fault Injector)** using a crossed 8-wire PMOD ribbon cable (or two 4-bit half-duplex/full-duplex nibbles):

| PMOD Pin | Board #0 Signal (`DIR`) | Board #1 Signal (`DIR`) | Function |
| :---: | :--- | :--- | :--- |
| Pin 1 | `hil_tx_clk` (`Out`) | `hil_rx_clk` (`In`) | Forwarded nibble strobe clock (`sys_clk / 2`) |
| Pin 2–5 | `hil_tx_data[3:0]` (`Out`) | `hil_rx_data[3:0]` (`In`) | 4-bit outbound packet nibble (`8` clocks per 32-bit word) |
| Pin 6 | `hil_tx_valid` (`Out`) | `hil_rx_valid` (`In`) | Frame valid framing strobe |
| Pin 7 | `hil_rx_clk` (`In`) | `hil_tx_clk` (`Out`) | Return nibble strobe clock |
| Pin 8–11 | `hil_rx_data[3:0]` (`In`) | `hil_tx_data[3:0]` (`Out`) | 4-bit inbound packet nibble |
| Pin 12 | `hil_rx_valid` (`In`) | `hil_tx_valid` (`Out`) | Return frame valid strobe |
| GND/VCC | Common `GND` ONLY | Common `GND` ONLY | **Do NOT connect `3.3V` across USB-powered boards** (risk of regulator contention!) |

### 4.2 Software Bring-Up Test (`examples/dual_board_hil_pingpong.s`)
1. Tie one spare GPIO pin on Board #0 to `GND` (`BOARD_ID = 0`) and on Board #1 to `3.3V` (`BOARD_ID = 1`).
2. Flash the identical bitstream + `dual_board_hil_pingpong` image onto both boards.
3. Board #0 sends `"PING"` (`0x50494E47`) via `0xF0008000`; Board #1 catches `IRQ7` (`IRQ_HIL_LINK`), verifies `"PING"`, and replies `"PONG"` (`0x504F4E47`); both boards print `PASS` over their USB-C UART consoles!

---

## 5. Vendor-Agnostic Portability Rules (Any FPGA Board)

To target **Xilinx Artix-7 (Digilent Arty A7)**, **Lattice ECP5 (ULX3S)**, or **Intel Cyclone**:
1. Keep `ms32_core.sv`, `ms32_mpu.sv`, `ms32_clic.sv`, and `ms32_isa_pkg.sv` **100% vendor-primitive free** (behavioral inference for `32×32` S-SRAM regfile and `18×18`/`32×32` DSP multiply).
2. Isolate vendor-specific `rPLL`, `B-SRAM`, and `OSERDES`/`SDRAM` primitives cleanly inside `nucleus/fpga/<board_name>/top_<board>.sv`.
3. Use Nucleus's **Wishbone B4 / AXI4-Lite bridge** so external memory/peripherals drop into any vendor IP ecosystem unchanged.
