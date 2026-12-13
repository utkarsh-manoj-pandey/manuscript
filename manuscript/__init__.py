"""Manuscript-32 (MS32) ISA Specification, Toolchain, and Reference Simulator."""

__version__ = "1.0.0"

from manuscript.isa import ISASpec, InstructionDef, CSRDef, load_isa_spec

__all__ = [
    "__version__",
    "ISASpec",
    "InstructionDef",
    "CSRDef",
    "load_isa_spec",
]
