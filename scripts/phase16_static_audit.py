#!/usr/bin/env python
"""Nexus Flash Studio - Phase 16 static audit (parse-only; never imports or runs project code).

Reports: per-module size, broken internal imports, import cycles, modules nobody imports, markers for
mock / simulated / not-implemented code, stub functions, duplicate function bodies, swallowed exceptions,
QThread / worker usage, signal connections and unreferenced top-level definitions.

Usage:  python scripts/phase16_static_audit.py [--root PATH] [--json OUT.json]
Licensed under GPLv3 like the rest of the project.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "build", "dist", "output", "node_modules"}
ENTRY_MODULES = {"main"}
MARKER_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK|NotImplemented(?:Error)?|mock|simulat\w*|fake|stub|placeholder|dummy)\b",
                       re.IGNORECASE)


def iter_py(root: Path):
    for p in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p


def modname(root: Path, p: Path) -> str:
    parts = list(p.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class ModInfo:
    def __init__(self, name: str, path: Path, tree: ast.Module, src: str) -> None:
        self.name, self.path, self.tree, self.src = name, path, tree, src
        self.lines = src.count("\n") + 1
        self.imports: list[tuple[str, list[str], int]] = []
        self.defs: dict[str, int] = {}
        self.names_used: set[str] = set()
        self.is_pkg = path.name == "__init__.py"
        self.parents: dict[int, ast.AST] = {}


def resolve_from(mod: ModInfo, node: ast.ImportFrom) -> str:
    if node.level == 0:
        return node.module or ""
    base = mod.name.split(".")
    if not mod.is_pkg:
        base = base[:-1]
    if node.level > 1:
        base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def collect(root: Path) -> dict[str, ModInfo]:
    mods: dict[str, ModInfo] = {}
    for p in iter_py(root):
        src = p.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(p))
        except SyntaxError as exc:
            print(f"SYNTAX ERROR {p}: {exc}", file=sys.stderr)
            continue
        m = ModInfo(modname(root, p), p, tree, src)
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                m.parents[id(child)] = parent
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    m.imports.append((a.name, [], node.lineno))
            elif isinstance(node, ast.ImportFrom):
                m.imports.append((resolve_from(m, node), [a.name for a in node.names], node.lineno))
            elif isinstance(node, ast.Name):
                m.names_used.add(node.id)
            elif isinstance(node, ast.Attribute):
                m.names_used.add(node.attr)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                m.defs[node.name] = node.lineno
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        m.defs[t.id] = node.lineno
        mods[m.name] = m
    return mods


def internal(mods: dict[str, ModInfo], name: str) -> str | None:
    parts = name.split(".")
    while parts:
        cand = ".".join(parts)
        if cand in mods:
            return cand
        parts = parts[:-1]
    return None


def broken_imports(mods: dict[str, ModInfo]) -> list[str]:
    tops = {n.split(".")[0] for n in mods}
    out = []
    for m in mods.values():
        for target, names, line in m.imports:
            if target.split(".")[0] not in tops:
                continue
            if target not in mods:
                tgt = internal(mods, target)
                out.append(f"{m.name}:{line} imports missing module '{target}'" + (f" (nearest: {tgt})" if tgt else ""))
                continue
            tm = mods[target]
            for n in names:
                if n == "*" or n in tm.defs or f"{target}.{n}" in mods:
                    continue
                if re.search(rf"\b{re.escape(n)}\b", tm.src):      # re-export / imported name: accept
                    continue
                out.append(f"{m.name}:{line} imports '{n}' which is not defined in '{target}'")
    return out


def _guarded(m: ModInfo, node: ast.AST) -> bool:
    """True when the import sits inside a function (lazy) or an ``if TYPE_CHECKING`` block."""
    cur = m.parents.get(id(node))
    while cur is not None:
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return True
        if isinstance(cur, ast.If) and "TYPE_CHECKING" in ast.dump(cur.test):
            return True
        cur = m.parents.get(id(cur))
    return False


def graph(mods: dict[str, ModInfo], runtime_only: bool) -> dict[str, set[str]]:
    g: dict[str, set[str]] = {n: set() for n in mods}
    for m in mods.values():
        for node in ast.walk(m.tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            if runtime_only and _guarded(m, node):
                continue
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            else:
                base = resolve_from(m, node)
                targets = [base] + [f"{base}.{a.name}" for a in node.names]
            for t in targets:
                r = internal(mods, t)
                if r and r != m.name:
                    g[m.name].add(r)
    return g


def cycles(g: dict[str, set[str]]) -> list[list[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on: set[str] = set()
    stack: list[str] = []
    out: list[list[str]] = []
    counter = [0]
    sys.setrecursionlimit(10000)

    def strong(v: str) -> None:
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in g[v]:
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    for v in g:
        if v not in index:
            strong(v)
    return out


def never_imported(mods: dict[str, ModInfo], full_graph: dict[str, set[str]]) -> list[str]:
    inbound: dict[str, int] = defaultdict(int)
    for dsts in full_graph.values():
        for d in dsts:
            inbound[d] += 1
    return sorted(n for n, m in mods.items()
                  if not m.is_pkg and n not in ENTRY_MODULES and not n.startswith(("tests.", "scripts.")) and inbound[n] == 0)


def _skip(m: ModInfo) -> bool:
    return m.name.startswith(("tests.", "scripts."))


def markers(mods: dict[str, ModInfo]) -> list[str]:
    out = []
    for m in mods.values():
        if _skip(m):
            continue
        for i, line in enumerate(m.src.splitlines(), 1):
            hit = MARKER_RE.search(line)
            if hit:
                out.append(f"{m.name}:{i}: [{hit.group(1)}] {line.strip()[:110]}")
    return out


def stub_functions(mods: dict[str, ModInfo]) -> list[str]:
    out = []
    for m in mods.values():
        if _skip(m):
            continue
        for node in ast.walk(m.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = [b for b in node.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
                if not body or (len(body) == 1 and isinstance(body[0], (ast.Pass, ast.Raise))):
                    kind = "raise" if body and isinstance(body[0], ast.Raise) else "empty"
                    out.append(f"{m.name}:{node.lineno}: {node.name}() [{kind}]")
    return out


def duplicates(mods: dict[str, ModInfo], min_stmts: int = 4) -> list[str]:
    seen: dict[str, list[str]] = defaultdict(list)
    for m in mods.values():
        if _skip(m):
            continue
        for node in ast.walk(m.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and len(node.body) >= min_stmts:
                fn = ast.parse(ast.unparse(node)).body[0]
                fn.name = "_"
                seen[hashlib.sha1(ast.dump(fn).encode()).hexdigest()].append(f"{m.name}:{node.lineno}:{node.name}")
    return [" == ".join(v) for v in seen.values() if len(v) > 1]


def exception_smells(mods: dict[str, ModInfo]) -> list[str]:
    out = []
    for m in mods.values():
        if _skip(m):
            continue
        for node in ast.walk(m.tree):
            if isinstance(node, ast.ExceptHandler):
                broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"})
                swallow = len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Continue))
                if node.type is None:
                    out.append(f"{m.name}:{node.lineno}: bare except")
                elif broad and swallow:
                    out.append(f"{m.name}:{node.lineno}: broad except swallowed silently")
    return out


def thread_usage(mods: dict[str, ModInfo]) -> list[str]:
    pat = re.compile(r"(QThread|QThreadPool|QRunnable|moveToThread|threading\.Thread|threading\.Timer|\.quit\(\)|\.wait\(|"
                     r"\.terminate\(\)|requestInterruption|isInterruptionRequested|closeEvent|aboutToQuit)")
    out = []
    for m in mods.values():
        if _skip(m):
            continue
        for i, line in enumerate(m.src.splitlines(), 1):
            h = pat.search(line)
            if h:
                out.append(f"{m.name}:{i}: [{h.group(1)}] {line.strip()[:100]}")
    return out


def signal_connections(mods: dict[str, ModInfo]) -> tuple[int, list[str]]:
    total, risky = 0, []
    for m in mods.values():
        if _skip(m):
            continue
        for node in ast.walk(m.tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "connect":
                total += 1
                if node.args and isinstance(node.args[0], ast.Lambda):
                    risky.append(f"{m.name}:{node.lineno}: lambda slot (cannot be disconnected; may keep objects alive)")
    return total, risky


def unreferenced_defs(mods: dict[str, ModInfo]) -> list[str]:
    out = []
    for m in mods.values():
        if _skip(m) or m.is_pkg:
            continue
        for name, line in m.defs.items():
            if name.startswith("__") or name.isupper():
                continue
            elsewhere = any(name in mm.names_used for mm in mods.values() if mm.name != m.name)
            local = len(re.findall(rf"\b{re.escape(name)}\b", m.src)) - 1
            if not elsewhere and local <= 0:
                out.append(f"{m.name}:{line}: {name}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    mods = collect(Path(args.root))
    full, runtime = graph(mods, False), graph(mods, True)
    total_sig, risky_sig = signal_connections(mods)
    report = {
        "modules": {n: m.lines for n, m in sorted(mods.items())},
        "broken_imports": broken_imports(mods),
        "cycles_all_imports": cycles(full),
        "cycles_module_level": cycles(runtime),
        "never_imported": never_imported(mods, full),
        "stub_functions": stub_functions(mods),
        "duplicate_functions": duplicates(mods),
        "exception_smells": exception_smells(mods),
        "lambda_connects": risky_sig,
        "unreferenced_defs": unreferenced_defs(mods),
        "signal_connect_calls": total_sig,
        "markers": markers(mods),
        "thread_usage": thread_usage(mods),
    }
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")

    def sec(title: str, items) -> None:
        print(f"\n=== {title} ({len(items)}) ===")
        for it in items:
            print("  " + (it if isinstance(it, str) else " <-> ".join(it)))

    print(f"modules: {len(mods)}  lines: {sum(m.lines for m in mods.values())}")
    for k in ("broken_imports", "cycles_all_imports", "cycles_module_level", "never_imported", "stub_functions",
              "duplicate_functions", "exception_smells", "lambda_connects", "unreferenced_defs", "markers", "thread_usage"):
        sec(k, report[k])
    print(f"\nsignal connect() calls: {total_sig}")
    print("\n=== modules (lines) ===")
    for n, c in report["modules"].items():
        print(f"{c:6d}  {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
