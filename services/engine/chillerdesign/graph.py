"""A small dependency graph with dirty-marking and early cut-off.

Each node declares the model paths it reads and the nodes it depends on.
When a patch changes model paths, only nodes that read those paths (and
nodes downstream of a node whose output actually changed) are recomputed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Node:
    name: str
    fn: Callable[[dict, dict], Any]  # fn(model, upstream_outputs) -> output
    paths: list[str] = field(default_factory=list)
    deps: list[str] = field(default_factory=list)


def _touches(paths: list[str], changed: list[str]) -> bool:
    for p in paths:
        for c in changed:
            if c == p or c.startswith(p + ".") or p.startswith(c + "."):
                return True
    return False


def _digest(value: Any) -> str:
    return hashlib.sha1(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


class Graph:
    def __init__(self, nodes: list[Node]):
        self.nodes = {n.name: n for n in nodes}
        self.order = self._toposort()
        self.outputs: dict[str, Any] = {}
        self.hashes: dict[str, str] = {}
        self.stats: dict[str, Any] = {}

    def _toposort(self) -> list[str]:
        seen, order = set(), []

        def visit(n: str, stack: tuple = ()):
            if n in stack:
                raise ValueError(f"Cycle in dependency graph at {n}")
            if n in seen:
                return
            for d in self.nodes[n].deps:
                visit(d, stack + (n,))
            seen.add(n)
            order.append(n)

        for n in self.nodes:
            visit(n)
        return order

    def downstream(self, name: str) -> list[str]:
        out = []
        for n in self.order:
            if name in self.nodes[n].deps or any(d in out for d in self.nodes[n].deps):
                out.append(n)
        return out

    def run(self, model: dict, changed_paths: list[str] | None = None) -> dict:
        """Recompute what is needed. ``changed_paths=None`` recomputes everything."""
        changed_nodes: set[str] = set()
        recomputed: list[str] = []
        for name in self.order:
            node = self.nodes[name]
            dirty = (changed_paths is None or name not in self.outputs
                     or _touches(node.paths, changed_paths)
                     or any(d in changed_nodes for d in node.deps))
            if not dirty:
                continue
            upstream = {d: self.outputs[d] for d in node.deps}
            out = node.fn(model, upstream)
            recomputed.append(name)
            h = _digest(out.get("data") if isinstance(out, dict) and "data" in out else out)
            if self.hashes.get(name) != h:
                changed_nodes.add(name)
            self.outputs[name] = out
            self.hashes[name] = h
        self.stats = {"recomputed": recomputed, "changed": sorted(changed_nodes)}
        return self.outputs
