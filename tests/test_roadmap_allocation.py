"""Guard tests for the MS32 ISA evolution allocation plan (MS32-RM-001).

The plan in ``spec/roadmap/ms32_allocation_plan.json`` reserves encodings, CSR
addresses, EXT_MASK bits and exception codes for future releases. These tests
prove the reservations never collide with the ratified ``spec/ms32_isa.json``
(or with each other), so the plan stays valid while both files evolve.

An entry that has been ratified (moved into the spec with the same name) is
not a collision: the plan and the spec then simply agree.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "spec" / "ms32_isa.json").read_text(encoding="utf-8"))
PLAN = json.loads((ROOT / "spec" / "roadmap" / "ms32_allocation_plan.json").read_text(encoding="utf-8"))
ROADMAP_DOC = (ROOT / "docs" / "ISA_EVOLUTION_ROADMAP.md").read_text(encoding="utf-8")

FIELD_WIDTH = {"funct11": 11, "funct6": 6, "subop4": 4, "amo_op": 9}


def _h(value: str | int) -> int:
    return int(value, 16) if isinstance(value, str) else int(value)


def _ratified_slots() -> dict[tuple[int, str, int], str]:
    """Map (opcode, field, value) -> mnemonic for every ratified instruction."""
    slots: dict[tuple[int, str, int], str] = {}
    for inst in SPEC["instructions"]:
        op = _h(inst["opcode"])
        for field in ("funct11", "funct6", "amo_op", "subop4"):
            if field in inst:
                slots[(op, field, _h(inst[field]))] = inst["mnemonic"]
                break
        else:
            slots[(op, "whole", 0)] = inst["mnemonic"]
    return slots


def _ratified_opcodes() -> dict[int, set[str]]:
    ops: dict[int, set[str]] = {}
    for inst in SPEC["instructions"]:
        ops.setdefault(_h(inst["opcode"]), set()).add(inst["mnemonic"])
    return ops


def _ratified_csrs() -> dict[int, str]:
    """CSR address -> name, read from the ratified spec's CSR list or manual table."""
    by_addr: dict[int, str] = {}
    for csr in SPEC["csrs"]:
        if csr.get("address") is not None:
            by_addr[_h(csr["address"])] = csr["name"]
    if by_addr:
        return by_addr
    # v1.0.0 JSON keeps addresses in the generated manual table; parse that instead.
    manual = (ROOT / "docs" / "SPECIFICATION.md").read_text(encoding="utf-8")
    for addr, name in re.findall(r"^\| `(0x[0-9A-Fa-f]{3})` \| `([a-z0-9_]+)` \|", manual, re.M):
        by_addr[int(addr, 16)] = name
    return by_addr


def test_sub_opcode_values_fit_their_fields() -> None:
    for entry in PLAN["sub_opcodes"]:
        width = FIELD_WIDTH[entry["field"]]
        assert 0 <= _h(entry["value"]) < (1 << width), entry
        assert 0 <= _h(entry["opcode"]) < 64, entry


def test_sub_opcodes_unique_within_plan() -> None:
    keys = Counter((_h(e["opcode"]), e["field"], _h(e["value"])) for e in PLAN["sub_opcodes"])
    dups = [k for k, n in keys.items() if n > 1]
    assert not dups, f"duplicate planned sub-opcodes: {dups}"


def test_sub_opcodes_do_not_collide_with_ratified_spec() -> None:
    ratified = _ratified_slots()
    for e in PLAN["sub_opcodes"]:
        key = (_h(e["opcode"]), e["field"], _h(e["value"]))
        if key in ratified:
            assert ratified[key] == e["mnemonic"], (
                f"{e['mnemonic']} planned at {key} collides with ratified {ratified[key]}"
            )


def test_new_primary_opcodes_are_free_and_legal() -> None:
    ratified = _ratified_opcodes()
    classes = PLAN["primary_opcode_classes"]
    forbidden = {_h(x) for x in classes["sentinel"] + classes["custom"]}
    seen: set[int] = set()
    for entry in PLAN["new_primary_opcodes"]:
        op = _h(entry["opcode"])
        assert op not in forbidden, f"{entry['opcode']} is a sentinel/custom opcode"
        assert op not in seen, f"{entry['opcode']} planned twice"
        seen.add(op)
        if op in ratified:
            assert ratified[op] <= set(entry["mnemonics"]), (
                f"opcode {entry['opcode']} already used by ratified {sorted(ratified[op])}"
            )


def test_every_primary_opcode_classified_exactly_once() -> None:
    classes = PLAN["primary_opcode_classes"]
    buckets: list[set[int]] = [
        set(_ratified_opcodes()),
        {_h(e["opcode"]) for e in PLAN["new_primary_opcodes"]},
        {_h(e["opcode"]) for e in classes["reserved_v2"]},
        {_h(x) for x in classes["strategic_reserve"]},
        {_h(x) for x in classes["sentinel"]},
        {_h(x) for x in classes["custom"]},
    ]
    # A planned opcode that has since been ratified legitimately appears in two buckets.
    ratified, planned = buckets[0], buckets[1]
    counts = Counter(op for bucket in buckets for op in bucket)
    for op in range(64):
        expected = 2 if op in ratified and op in planned else 1
        assert counts[op] == expected, f"opcode 0x{op:02X} classified {counts[op]} times"


def test_sentinel_opcodes_stay_illegal() -> None:
    ratified = _ratified_opcodes()
    assert 0x00 not in ratified and 0x3F not in ratified


def test_csr_allocations_do_not_collide() -> None:
    ratified = _ratified_csrs()
    assert len(ratified) == len(SPEC["csrs"]), "could not resolve every ratified CSR address"
    planned = Counter(_h(c["address"]) for c in PLAN["csrs"])
    assert all(n == 1 for n in planned.values()), "duplicate planned CSR address"
    for c in PLAN["csrs"]:
        addr = _h(c["address"])
        assert 0 <= addr <= 0xFFF
        if addr in ratified:
            assert ratified[addr] == c["name"], (
                f"CSR {c['name']} at {c['address']} collides with ratified {ratified[addr]}"
            )


def test_ext_mask_bits_do_not_collide() -> None:
    ratified = {v["bit"]: k for k, v in SPEC["extensions"].items()}
    planned = PLAN["ext_mask_bits"]
    assert len({e["bit"] for e in planned}) == len(planned)
    known = set(SPEC["extensions"]) | {e["ext"] for e in planned}
    for e in planned:
        assert 0 <= e["bit"] < 32
        if e["bit"] in ratified:
            assert ratified[e["bit"]] == e["ext"], e
        for dep in e["requires"]:
            assert dep in known, f"{e['ext']} requires unknown extension {dep}"


def test_every_planned_extension_has_a_bit() -> None:
    with_bits = {e["ext"] for e in PLAN["ext_mask_bits"]} | set(SPEC["extensions"])
    used = (
        {e["ext"] for e in PLAN["sub_opcodes"]}
        | {e["ext"] for e in PLAN["new_primary_opcodes"]}
        | {c["ext"] for c in PLAN["csrs"]}
    )
    assert used <= with_bits, f"extensions without an EXT_MASK bit: {sorted(used - with_bits)}"


def test_exception_codes_do_not_collide() -> None:
    ratified = {e["code"]: e["name"] for e in SPEC["exceptions"]}
    for e in PLAN["exceptions"]:
        if e["code"] in ratified:
            assert ratified[e["code"]] == e["name"], e


def test_planned_instruction_count_matches_entries() -> None:
    # Each distinct mnemonic counts once (AES byte-select variants share a mnemonic).
    per_release: Counter[str] = Counter()
    seen: set[str] = set()
    for e in PLAN["sub_opcodes"]:
        if e["mnemonic"] not in seen:
            seen.add(e["mnemonic"])
            per_release[e["release"]] += 1
    for e in PLAN["new_primary_opcodes"]:
        for m in e["mnemonics"]:
            if m not in seen:
                seen.add(m)
                per_release[e["release"]] += 1
    expected = PLAN["planned_instruction_count"]
    for release in ("1.1", "1.2", "1.3"):
        assert per_release[release] == expected[release], (release, per_release[release])
    assert sum(per_release.values()) == expected["total"]


@pytest.mark.parametrize(
    "mnemonic",
    sorted(
        {e["mnemonic"] for e in PLAN["sub_opcodes"]}
        | {m for e in PLAN["new_primary_opcodes"] for m in e["mnemonics"]}
    ),
)
def test_every_planned_mnemonic_is_documented(mnemonic: str) -> None:
    assert f"`{mnemonic}" in ROADMAP_DOC, (
        f"{mnemonic} is allocated but not specified in docs/ISA_EVOLUTION_ROADMAP.md"
    )
