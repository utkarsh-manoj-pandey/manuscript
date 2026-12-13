"""Command-line interface for Manuscript-32 (MS32) ISA workbench."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from manuscript.assembler import Assembler, AssemblyError
from manuscript.codegen import write_generated_headers
from manuscript.cosim import compare_commit_streams, load_commits_jsonl, save_commits_jsonl
from manuscript.disassembler import Disassembler
from manuscript.docgen import generate_reference_manual
from manuscript.elf import parse_elf32
from manuscript.fuzzer import CoverageAnalyzer, RandomProgramGenerator
from manuscript.gdbstub import serve_gdb
from manuscript.isa import load_isa_spec
from manuscript.linker import LinkError, Linker, LinkerConfig
from manuscript.simulator import ManuscriptSimulator


def _parse_int(val: str) -> int:
    return int(val, 0)


def _load_into_sim(sim: ManuscriptSimulator, path: Path, base: int) -> None:
    if path.suffix.lower() in (".s", ".asm"):
        asm = Assembler(base_addr=base)
        img = asm.assemble(path.read_text(encoding="utf-8"))
        sim.load_image(img)
    else:
        sim.load_bytes(path.read_bytes(), load_addr=base, reset_pc=base)


def _cmd_asm(args: argparse.Namespace) -> int:
    src = Path(args.input).read_text(encoding="utf-8")
    asm = Assembler(base_addr=args.base)
    try:
        img = asm.assemble(src, entry_symbol=args.entry)
    except AssemblyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    out_path = Path(args.output)
    fmt = args.format
    if fmt == "all":
        stem = out_path
        stem.parent.mkdir(parents=True, exist_ok=True)
        Path(f"{stem}.bin").write_bytes(img.flat_bytes())
        Path(f"{stem}.hex").write_text(img.to_verilog_hex(word_addressed=False), encoding="utf-8")
        Path(f"{stem}.word.hex").write_text(img.to_verilog_hex(word_addressed=True), encoding="utf-8")
        Path(f"{stem}.mem").write_text(img.to_byte_mem(), encoding="utf-8")
        Path(f"{stem}.mi").write_text(img.to_gowin_mi(), encoding="utf-8")
        Path(f"{stem}.ms32x").write_bytes(img.to_ms32x())
        Path(f"{stem}.elf").write_bytes(img.to_elf32())
        Path(f"{stem}.lst").write_text("\n".join(img.listing) + "\n", encoding="utf-8")
        print(
            f"Assembled {args.input} -> {stem}.{{bin,hex,word.hex,mem,mi,ms32x,elf,lst}} "
            f"(entry=0x{img.entry_addr:08X})"
        )
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "bin":
        out_path.write_bytes(img.flat_bytes())
    elif fmt == "hex":
        out_path.write_text(img.to_verilog_hex(word_addressed=False), encoding="utf-8")
    elif fmt == "wordhex":
        out_path.write_text(img.to_verilog_hex(word_addressed=True), encoding="utf-8")
    elif fmt == "mem":
        out_path.write_text(img.to_byte_mem(), encoding="utf-8")
    elif fmt == "gowin_mi":
        out_path.write_text(img.to_gowin_mi(), encoding="utf-8")
    elif fmt == "ms32x":
        out_path.write_bytes(img.to_ms32x())
    elif fmt == "elf":
        out_path.write_bytes(img.to_elf32())
    elif fmt == "lst":
        out_path.write_text("\n".join(img.listing) + "\n", encoding="utf-8")
    print(f"Assembled {args.input} -> {out_path} (entry=0x{img.entry_addr:08X}, {len(img.flat_bytes())} bytes)")
    return 0


def _cmd_dis(args: argparse.Namespace) -> int:
    data = Path(args.input).read_bytes()
    dis = Disassembler(use_abi_names=not args.raw_regs)
    if data[:4] == b"\x7fELF":
        elf = parse_elf32(data)
        sym_by_addr = {v: k for k, v in elf.symbols.items()}
        for vaddr, _flags, seg_bytes in elf.segments:
            for addr, word, text in dis.disassemble_bytes(seg_bytes, base_addr=vaddr):
                if addr in sym_by_addr:
                    print(f"\n<{sym_by_addr[addr]}>:")
                print(f"0x{addr:08X}:  {word:08x}   {text}")
        return 0
    for addr, word, text in dis.disassemble_bytes(data, base_addr=args.base):
        print(f"0x{addr:08X}:  {word:08x}   {text}")
    return 0


def _cmd_sim(args: argparse.Namespace) -> int:
    path = Path(args.input)
    trace_fn = (lambda s: print(f"[TRACE] {s}", file=sys.stderr)) if args.trace else None
    record = bool(args.commit_log or args.coverage)
    sim = ManuscriptSimulator(
        enable_fpu=not args.no_fpu,
        record_commits=record,
        trace_fn=trace_fn,
        uart_cb=(lambda ch: sys.stdout.write(chr(ch))) if args.stream_uart else None,
    )

    try:
        _load_into_sim(sim, path, args.base)
    except (AssemblyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    res = sim.run(max_steps=args.max_steps)
    if not args.stream_uart and res.uart_output:
        print(res.uart_output, end="" if res.uart_output.endswith("\n") else "\n")

    if args.commit_log:
        save_commits_jsonl(sim.commits, args.commit_log)
        print(f"[MS32-SIM] Wrote {len(sim.commits)} commit records to {args.commit_log}", file=sys.stderr)

    if args.coverage:
        cov = CoverageAnalyzer().analyze(sim.commits)
        print(
            f"[MS32-COV] mnemonics={len(cov.unique_mnemonics_hit)}/{cov.total_spec_mnemonics} "
            f"({cov.overall_pct:.1f}%), mandatory={cov.mandatory_pct:.1f}%, "
            f"regs_written={len(cov.rd_written)}/31, raw_hazards={cov.raw_hazards_observed}",
            file=sys.stderr,
        )

    print(
        f"[MS32-SIM] stop={res.stop_reason} exit={res.exit_code} "
        f"steps={res.steps} cycles={res.cycles} traps={res.traps} pc=0x{res.pc:08X}",
        file=sys.stderr,
    )
    if args.dump_regs:
        spec = load_isa_spec()
        for i in range(0, 32, 4):
            row = "  ".join(
                f"{spec.gpr_abi_names[j]:>4s}(r{j:<2d})=0x{sim.gpr[j]:08X}"
                for j in range(i, i + 4)
            )
            print(row, file=sys.stderr)
    return 0 if res.halted else 2


def _cmd_cosim(args: argparse.Namespace) -> int:
    golden = load_commits_jsonl(args.golden)
    rtl = load_commits_jsonl(args.rtl)
    report = compare_commit_streams(golden, rtl, strict_length=not args.allow_prefix)
    print(report.summary())
    return 0 if report.matched else 1


def _cmd_fuzz(args: argparse.Namespace) -> int:
    gen = RandomProgramGenerator(seed=args.seed, include_fpu=not args.no_fpu)
    src = gen.generate(count=args.count)
    if args.out:
        Path(args.out).write_text(src, encoding="utf-8")
    asm = Assembler()
    img = asm.assemble(src)
    sim = ManuscriptSimulator(enable_fpu=not args.no_fpu, record_commits=True)
    sim.load_image(img)
    res = sim.run(max_steps=max(50_000, args.count * 20))
    cov = CoverageAnalyzer().analyze(sim.commits)
    print(
        f"[MS32-FUZZ] seed={args.seed} insns={args.count} stop={res.stop_reason} exit={res.exit_code} "
        f"cycles={res.cycles} coverage={len(cov.unique_mnemonics_hit)}/{cov.total_spec_mnemonics} "
        f"({cov.overall_pct:.1f}%) raw_hazards={cov.raw_hazards_observed} "
        f"checksum=0x{sim.gpr[8]:08X}"
    )
    return 0 if res.halted and res.exit_code == 0 else 1


def _cmd_gdbserver(args: argparse.Namespace) -> int:
    sim = ManuscriptSimulator(enable_fpu=not args.no_fpu)
    _load_into_sim(sim, Path(args.input), args.base)
    serve_gdb(
        sim,
        host=args.host,
        port=args.port,
        on_ready=lambda p: print(f"[MS32-GDB] Listening on {args.host}:{p} (target=MS32)"),
    )
    return 0


def _cmd_gen_headers(args: argparse.Namespace) -> int:
    paths = write_generated_headers(args.out)
    for p in paths:
        print(f"Generated {p}")
    return 0


def _cmd_gen_docs(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(generate_reference_manual(), encoding="utf-8")
    print(f"Generated Architecture Reference Manual -> {out}")
    return 0


def _cmd_link(args: argparse.Namespace) -> int:
    linker = Linker()
    cfg = LinkerConfig(
        base_addr=args.base,
        ram_base=args.ram_base,
        stack_top=args.stack_top,
        entry_symbol=args.entry,
    )
    try:
        res = linker.link_files(args.inputs, config=cfg)
    except (LinkError, AssemblyError) as exc:
        print(f"link error: {exc}", file=sys.stderr)
        return 1

    img = res.image
    stem = Path(args.output)
    stem.parent.mkdir(parents=True, exist_ok=True)
    fmt = args.format
    if fmt == "all":
        Path(f"{stem}.bin").write_bytes(img.flat_bytes())
        Path(f"{stem}.hex").write_text(img.to_verilog_hex(word_addressed=False), encoding="utf-8")
        Path(f"{stem}.word.hex").write_text(img.to_verilog_hex(word_addressed=True), encoding="utf-8")
        Path(f"{stem}.mem").write_text(img.to_byte_mem(), encoding="utf-8")
        Path(f"{stem}.mi").write_text(img.to_gowin_mi(), encoding="utf-8")
        Path(f"{stem}.ms32x").write_bytes(img.to_ms32x())
        Path(f"{stem}.elf").write_bytes(img.to_elf32())
        Path(f"{stem}.lst").write_text("\n".join(img.listing) + "\n", encoding="utf-8")
        Path(f"{stem}.map").write_text(res.linker_map, encoding="utf-8")
        print(
            f"Linked {len(args.inputs)} module(s) -> {stem}.* "
            f"(entry=0x{img.entry_addr:08X}, gw5a_bsram={res.bsram_18k_blocks}/56)"
        )
        return 0
    if fmt == "elf":
        stem.write_bytes(img.to_elf32())
    elif fmt == "hex":
        stem.write_text(img.to_verilog_hex(), encoding="utf-8")
    elif fmt == "gowin_mi":
        stem.write_text(img.to_gowin_mi(), encoding="utf-8")
    elif fmt == "map":
        stem.write_text(res.linker_map, encoding="utf-8")
    else:
        stem.write_bytes(img.flat_bytes())
    print(f"Linked {len(args.inputs)} module(s) -> {stem} (entry=0x{img.entry_addr:08X}, gw5a_bsram={res.bsram_18k_blocks}/56)")
    return 0


def _cmd_info(_args: argparse.Namespace) -> int:
    spec = load_isa_spec()
    print(f"{spec.isa_name} ({spec.isa_short}) v{spec.version}")
    print(f"ISA_ID       : 0x{spec.isa_id_value:08X}")
    print(f"Base EXT_MASK: 0x{spec.ext_mask_value():08X}")
    print(f"Instructions : {len(spec.instructions)} canonical instructions (0 collisions verified)")
    print(f"CSRs         : {len(spec.csrs_by_addr)} architectural CSRs")
    print(f"Exceptions   : {len(spec.exceptions_by_code)} synchronous traps")
    print("Extensions   :")
    for ext_k, info in spec.extensions.items():
        tag = "mandatory" if info["mandatory"] else "optional "
        count = sum(1 for i in spec.instructions if i.ext == ext_k)
        print(f"  [{tag}] {ext_k:<4s} ({count:2d} insns) - {info['name']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="manuscript", description="Manuscript-32 (MS32) ISA Workbench")
    sub = parser.add_subparsers(dest="command", required=True)

    p_asm = sub.add_parser("asm", help="Assemble .s/.asm source into ELF32, FPGA .hex/.mi/.mem, or MS32X")
    p_asm.add_argument("input", help="Assembly source path")
    p_asm.add_argument("-o", "--output", required=True, help="Output file or prefix (when --format all)")
    p_asm.add_argument("--base", type=_parse_int, default=0x00000000, help="Base load address (default 0x0)")
    p_asm.add_argument("--entry", default="_start", help="Entry point label (default _start)")
    p_asm.add_argument(
        "--format",
        choices=["bin", "hex", "wordhex", "mem", "gowin_mi", "ms32x", "elf", "lst", "all"],
        default="bin",
        help="Output image format",
    )
    p_asm.set_defaults(func=_cmd_asm)

    p_dis = sub.add_parser("dis", help="Disassemble ELF32 or raw little-endian binary")
    p_dis.add_argument("input", help="Binary or ELF32 file path")
    p_dis.add_argument("--base", type=_parse_int, default=0x00000000, help="Base PC address for raw bin")
    p_dis.add_argument("--raw-regs", action="store_true", help="Print r0..r31 instead of ABI names")
    p_dis.set_defaults(func=_cmd_dis)

    p_sim = sub.add_parser("sim", help="Simulate .s/.asm, .elf, .ms32x, or raw .bin on Golden Reference Simulator")
    p_sim.add_argument("input", help="Assembly, ELF32, MS32X, or binary input file")
    p_sim.add_argument("--base", type=_parse_int, default=0x00000000, help="Base load address")
    p_sim.add_argument("--max-steps", type=int, default=100_000, help="Maximum execution steps")
    p_sim.add_argument("--trace", action="store_true", help="Trace executed instructions to stderr")
    p_sim.add_argument("--no-fpu", action="store_true", help="Disable optional F extension")
    p_sim.add_argument("--stream-uart", action="store_true", help="Stream UART TX live to stdout")
    p_sim.add_argument("--dump-regs", action="store_true", help="Dump GPR registers at termination")
    p_sim.add_argument("--commit-log", default=None, help="Save structured JSONL commit log for RTL cosim")
    p_sim.add_argument("--coverage", action="store_true", help="Print functional instruction/hazard coverage")
    p_sim.set_defaults(func=_cmd_sim)

    p_cosim = sub.add_parser("cosim", help="Compare Golden ISS JSONL trace against Nucleus RTL trace")
    p_cosim.add_argument("golden", help="Golden ISS commit log (.jsonl)")
    p_cosim.add_argument("rtl", help="Nucleus RTL commit log (.jsonl)")
    p_cosim.add_argument("--allow-prefix", action="store_true", help="Allow RTL prefix shorter than golden")
    p_cosim.set_defaults(func=_cmd_cosim)

    p_fuzz = sub.add_parser("fuzz", help="Generate & execute constrained-random stress program")
    p_fuzz.add_argument("--seed", type=int, default=42, help="PRNG seed")
    p_fuzz.add_argument("--count", type=int, default=400, help="Number of randomized instructions")
    p_fuzz.add_argument("--no-fpu", action="store_true", help="Exclude optional F extension")
    p_fuzz.add_argument("--out", default=None, help="Optionally write generated .s file")
    p_fuzz.set_defaults(func=_cmd_fuzz)

    p_gdb = sub.add_parser("gdbserver", help="Start GDB Remote Serial Protocol (RSP) debug server")
    p_gdb.add_argument("input", help="Target .s/.elf/.bin image")
    p_gdb.add_argument("--base", type=_parse_int, default=0x00000000, help="Base load address")
    p_gdb.add_argument("--host", default="127.0.0.1", help="Bind address")
    p_gdb.add_argument("--port", type=int, default=3333, help="TCP port (default 3333)")
    p_gdb.add_argument("--no-fpu", action="store_true", help="Disable optional F extension")
    p_gdb.set_defaults(func=_cmd_gdbserver)

    p_gen = sub.add_parser("gen-headers", help="Generate SystemVerilog RTL, SVA, C headers & linker scripts")
    p_gen.add_argument("--out", default="generated", help="Output directory (default: ./generated)")
    p_gen.set_defaults(func=_cmd_gen_headers)

    p_doc = sub.add_parser("gen-docs", help="Regenerate Architecture Reference Manual Markdown from spec/ms32_isa.json")
    p_doc.add_argument("--out", default="docs/SPECIFICATION.md", help="Output Markdown path")
    p_doc.set_defaults(func=_cmd_gen_docs)

    p_link = sub.add_parser("link", help="Link multiple Manuscript-32 assembly modules into one image")
    p_link.add_argument("inputs", nargs="+", help="Assembly source files (.s/.asm)")
    p_link.add_argument("-o", "--output", required=True, help="Output path or prefix (when --format all)")
    p_link.add_argument("--base", type=_parse_int, default=0x00000000, help="ROM/Code base address")
    p_link.add_argument("--ram-base", type=_parse_int, default=None, help="Optional separate RAM base for .data/.bss")
    p_link.add_argument("--stack-top", type=_parse_int, default=0x10018000, help="Initial __kernel_stack_top")
    p_link.add_argument("--entry", default="_start", help="Entry point symbol")
    p_link.add_argument(
        "--format",
        choices=["bin", "hex", "gowin_mi", "elf", "map", "all"],
        default="elf",
        help="Output linked artifact format",
    )
    p_link.set_defaults(func=_cmd_link)

    p_info = sub.add_parser("info", help="Display Manuscript ISA summary and collision verification")
    p_info.set_defaults(func=_cmd_info)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
