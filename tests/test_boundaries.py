"""Скрытую правду генератора может читать только пакет eval."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"eval", "sim"}


def _sources():
    for p in (ROOT / "core" / "domovoy").rglob("*.py"):
        if p.relative_to(ROOT / "core" / "domovoy").parts[0] in ALLOWED or p.name == "build.py":
            continue
        yield p
    yield from (ROOT / "api").rglob("*.py")


def test_only_eval_touches_truth_and_generator():
    bad = []
    for p in _sources():
        src = p.read_text(encoding="utf-8")
        if "domovoy.sim" in src or "from .sim" in src or "from ..sim" in src or "truth" in src:
            bad.append(str(p.relative_to(ROOT)))
    assert not bad, f"Модули вне eval обращаются к генератору или правде: {bad}"


def test_generator_does_not_import_the_detector():
    for p in (ROOT / "core" / "domovoy" / "sim").rglob("*.py"):
        src = p.read_text(encoding="utf-8")
        for pkg in ("nlp", "ingest", "incidents", "signals", "rank", "learn", "scope", "eval"):
            assert f"domovoy.{pkg}" not in src and f"from ..{pkg}" not in src, f"{p.name} импортирует {pkg}"
