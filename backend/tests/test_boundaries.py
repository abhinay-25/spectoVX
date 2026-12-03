"""The causal engine must never see the simulator's hidden truth or the evaluation code."""
import ast
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "src" / "causaltwin" / "engine"
FORBIDDEN = ("causaltwin.sim", "causaltwin.evaluate")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:  # relative import: resolve against causaltwin.engine
                parts = ["causaltwin", "engine", *path.relative_to(ENGINE).parts[:-1]]
                base = parts[: len(parts) - (node.level - 1)]
                mod = ".".join(base + ([mod] if mod else []))
            names.append(mod)
    return names


def test_engine_does_not_import_sim_or_evaluate():
    offenders = []
    for py in ENGINE.rglob("*.py"):
        for name in _imports(py):
            if any(name == f or name.startswith(f + ".") for f in FORBIDDEN):
                offenders.append(f"{py.relative_to(ENGINE)} imports {name}")
    assert not offenders, "Engine must stay blind to ground truth:\n" + "\n".join(offenders)
