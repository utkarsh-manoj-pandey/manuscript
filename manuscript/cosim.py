"""Differential RTL Co-Simulation trace comparator for Manuscript-32 vs Nucleus SoC."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from manuscript.simulator import CommitRecord


@dataclass
class CosimMismatch:
    index: int
    cycle_golden: int
    cycle_rtl: int
    field: str
    expected: str
    actual: str
    golden: CommitRecord
    rtl: CommitRecord


@dataclass
class CosimReport:
    matched: bool
    commits_compared: int
    golden_total: int
    rtl_total: int
    mismatch: CosimMismatch | None = None

    def summary(self) -> str:
        if self.matched:
            return (
                f"COSIM PASS: {self.commits_compared} retired instruction commits "
                "matched 100% (PC, GPR, MEM, TRAP)."
            )
        assert self.mismatch is not None
        m = self.mismatch
        return (
            f"COSIM FAIL at commit #{m.index} (golden_cyc={m.cycle_golden}, rtl_cyc={m.cycle_rtl}): "
            f"field '{m.field}' expected {m.expected} != actual {m.actual} "
            f"[PC=0x{m.golden.pc:08X} {m.golden.mnemonic}]"
        )


def save_commits_jsonl(commits: Iterable[CommitRecord], path: Path | str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        for rec in commits:
            fh.write(json.dumps(rec.to_dict()) + "\n")


def load_commits_jsonl(path: Path | str) -> list[CommitRecord]:
    records: list[CommitRecord] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        records.append(
            CommitRecord(
                cycle=int(obj["cycle"]),
                pc=int(obj["pc"]),
                word=int(obj["word"]),
                mnemonic=str(obj.get("mnemonic", "")),
                priv=int(obj.get("priv", 1)),
                rd=int(obj.get("rd", 0)),
                rd_val=int(obj.get("rd_val", 0)),
                mem_op=str(obj.get("mem_op", "")),
                mem_addr=int(obj.get("mem_addr", 0)),
                mem_val=int(obj.get("mem_val", 0)),
                trap=bool(obj.get("trap", False)),
                trap_cause=int(obj.get("trap_cause", 0)),
                trap_tval=int(obj.get("trap_tval", 0)),
            )
        )
    return records


def compare_commit_streams(
    golden: list[CommitRecord],
    rtl: list[CommitRecord],
    *,
    strict_length: bool = True,
) -> CosimReport:
    """Compare golden ISS commit records against Nucleus RTL simulation commits."""
    n = min(len(golden), len(rtl))
    for i in range(n):
        g = golden[i]
        r = rtl[i]
        checks: list[tuple[str, int | str | bool, int | str | bool]] = [
            ("pc", f"0x{g.pc:08X}", f"0x{r.pc:08X}"),
            ("trap", g.trap, r.trap),
        ]
        if g.trap or r.trap:
            checks.extend([
                ("trap_cause", f"0x{g.trap_cause:08X}", f"0x{r.trap_cause:08X}"),
                ("trap_tval", f"0x{g.trap_tval:08X}", f"0x{r.trap_tval:08X}"),
            ])
        else:
            checks.extend([
                ("word", f"0x{g.word:08X}", f"0x{r.word:08X}"),
                ("rd", g.rd, r.rd),
            ])
            if g.rd != 0:
                checks.append(("rd_val", f"0x{g.rd_val:08X}", f"0x{r.rd_val:08X}"))
            checks.append(("mem_op", g.mem_op, r.mem_op))
            if g.mem_op:
                checks.append(("mem_addr", f"0x{g.mem_addr:08X}", f"0x{r.mem_addr:08X}"))
                checks.append(("mem_val", f"0x{g.mem_val:08X}", f"0x{r.mem_val:08X}"))

        for field_name, exp_v, act_v in checks:
            if exp_v != act_v:
                return CosimReport(
                    matched=False,
                    commits_compared=i,
                    golden_total=len(golden),
                    rtl_total=len(rtl),
                    mismatch=CosimMismatch(
                        index=i,
                        cycle_golden=g.cycle,
                        cycle_rtl=r.cycle,
                        field=field_name,
                        expected=str(exp_v),
                        actual=str(act_v),
                        golden=g,
                        rtl=r,
                    ),
                )

    if strict_length and len(golden) != len(rtl):
        dummy = golden[n] if len(golden) > n else rtl[n]
        return CosimReport(
            matched=False,
            commits_compared=n,
            golden_total=len(golden),
            rtl_total=len(rtl),
            mismatch=CosimMismatch(
                index=n,
                cycle_golden=dummy.cycle,
                cycle_rtl=dummy.cycle,
                field="trace_length",
                expected=str(len(golden)),
                actual=str(len(rtl)),
                golden=dummy,
                rtl=dummy,
            ),
        )

    return CosimReport(
        matched=True,
        commits_compared=n,
        golden_total=len(golden),
        rtl_total=len(rtl),
    )
