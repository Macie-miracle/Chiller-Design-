"""Traceable results: every number carries how it was calculated."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Trace:
    """A single calculated value plus everything needed to explain it.

    ``inputs`` maps a symbol to ``(value, unit, description)``.
    """

    key: str
    label: str
    value: Any
    unit: str
    formula: str = ""
    inputs: dict[str, tuple[Any, str, str]] = field(default_factory=dict)
    reference: str = ""
    notes: str = ""
    sample_data: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d["inputs"] = {
            k: {"value": v[0], "unit": v[1], "description": v[2]}
            for k, v in self.inputs.items()
        }
        return d


@dataclass
class Warning_:
    """An inline design warning with a suggested fix."""

    code: str
    severity: str  # "info" | "warning" | "error"
    target: str  # component / pipe / result key the warning points at
    message: str
    fix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
