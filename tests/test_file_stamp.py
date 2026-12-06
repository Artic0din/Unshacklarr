"""Guardrails for stat-based file caches: every file cache must invalidate on same-tick atomic replaces."""

import ast
import importlib
import os
from pathlib import Path

import unshacklarr.sync
import unshacklarr.web
from test_sync import load
from unshacklarr.files import write_atomic

ROOT = Path(__file__).resolve().parent.parent
# Directory caches cannot rely on st_ino (a directory's inode stays fixed when children are replaced);
# cards_on_disk pairs directory st_mtime_ns with an explicit 2s coarse-clock re-read window.
ALLOWED_RAW_MTIME_NS = {("unshacklarr/web.py", "cards_on_disk")}


def test_read_file_detects_same_tick_same_size_atomic_rewrite(tmp_path, monkeypatch):
    sync = load(tmp_path, monkeypatch)
    cfg = tmp_path / "config.yaml"
    write_atomic(cfg, "series:\n  111: {service: RTLP, title: show-111}\n  112: {service: RTLP, title: show-112}\n")
    assert set(sync.read_file()["series"]) == {111, 112}

    first_mtime_ns = cfg.stat().st_mtime_ns
    write_atomic(cfg, "series:\n  111: {service: RTLP, title: show-111}\n  113: {service: RTLP, title: show-113}\n")
    os.utime(cfg, ns=(first_mtime_ns, first_mtime_ns))

    assert set(sync.read_file()["series"]) == {111, 113}


def test_web_caches_detect_same_tick_same_size_atomic_rewrite(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSHACKLARR_DATA", str(tmp_path))
    importlib.reload(unshacklarr.sync)
    web = importlib.reload(unshacklarr.web)

    cfg = tmp_path / "config.yaml"
    write_atomic(cfg, "series:\n  112: {service: RTLP, title: show-112}\n")
    assert set(web.read_config()["series"]) == {112}
    first_cfg_ns = cfg.stat().st_mtime_ns
    write_atomic(cfg, "series:\n  113: {service: RTLP, title: show-113}\n")
    os.utime(cfg, ns=(first_cfg_ns, first_cfg_ns))
    assert set(web.read_config()["series"]) == {113}

    cache_file = tmp_path / "cache.json"
    write_atomic(cache_file, '{"v": 112}')
    assert web.read_json_cached(cache_file, {}) == {"v": 112}
    first_json_ns = cache_file.stat().st_mtime_ns
    write_atomic(cache_file, '{"v": 113}')
    os.utime(cache_file, ns=(first_json_ns, first_json_ns))
    assert web.read_json_cached(cache_file, {}) == {"v": 113}


def test_file_caches_use_file_stamp():
    violations: list[str] = []
    for path in sorted((ROOT / "unshacklarr").glob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "unshacklarr/files.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf8"), filename=rel)

        class Visitor(ast.NodeVisitor):
            def __init__(self) -> None:
                self.scope = "<module>"

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                if (rel, node.name) in ALLOWED_RAW_MTIME_NS:
                    return
                prev, self.scope = self.scope, node.name
                self.generic_visit(node)
                self.scope = prev

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                if (rel, node.name) in ALLOWED_RAW_MTIME_NS:
                    return
                prev, self.scope = self.scope, node.name
                self.generic_visit(node)
                self.scope = prev

            def visit_Attribute(self, node: ast.Attribute) -> None:
                if node.attr == "st_mtime_ns":
                    violations.append(f"{rel}:{node.lineno} in {self.scope}")
                self.generic_visit(node)

        Visitor().visit(tree)
    assert not violations, (
        "Use unshacklarr.files.file_stamp(path) instead of raw .st_mtime_ns so same-tick atomic replaces "
        f"invalidate caches via st_ino: {', '.join(violations)}"
    )
