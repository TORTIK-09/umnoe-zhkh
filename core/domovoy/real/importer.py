"""Загрузка заявок из файла Excel/JSON (спека 5, пункт 9б): кнопкой и из папки.

Файл — только способ доставки: каждая строка уходит в общий приём intake.accept() (источник «file»), поэтому
заявка из файла создаётся так же, как из ПОС или портала, а повторная загрузка того же файла её не дублирует.
В систему попадают только колонки, которым нашлось наше поле: в файлах бывают фамилии и телефоны.
"""
from __future__ import annotations

import io
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text

from . import intake as IN

SOURCE = "file"
SUFFIXES = (".xlsx", ".json")
MAX_SIZE = 5 * 1024 * 1024
MAX_ROWS = 5000
SHOW_ROWS = 10
SHOW_PROBLEMS = 20
ORIGINS = {"button": "кнопка", "folder": "папка"}

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS t_imports (import_id INTEGER PRIMARY KEY, file_name TEXT, origin TEXT, at TEXT, day TEXT, "
    "actor_id INTEGER, total INTEGER, created INTEGER, duplicates INTEGER, errors INTEGER, note TEXT)",
)

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DATE = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{4})")
ADDRESS = re.compile(r"(\bул\b|\bул\.|улица|\bпр-?кт\b|проспект|переулок|\bпер\.|\bд\.\s*\d|\bдом\s*\d|шоссе|бульвар|набережная)", re.I)


class ImportError_(Exception):
    """Файл не прочитан; текст — для человека."""


def ensure_schema(con) -> None:
    for stmt in SCHEMA:
        con.execute(text(stmt))


# ------------------------------------------------------------------ чтение файла
def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def read_table(name: str, raw: bytes) -> tuple[list[str], list[list[str]]]:
    """Файл → (заголовки, строки). Пустые строки пропускаются."""
    suffix = Path(name or "").suffix.lower()
    if suffix not in SUFFIXES:
        raise ImportError_("Нужен файл Excel (.xlsx) или JSON (.json)")
    if not raw:
        raise ImportError_("Файл пустой")
    if len(raw) > MAX_SIZE:
        raise ImportError_("Файл больше 5 МБ — разделите его на части")
    if suffix == ".xlsx":
        try:
            import openpyxl                                       # noqa: PLC0415
            wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            rows = [[_cell(c) for c in r] for r in wb.active.iter_rows(values_only=True)]
        except Exception:                                         # noqa: BLE001 — любой сбой разбора = «не Excel»
            raise ImportError_("Файл не читается как Excel (.xlsx)")
        rows = [r for r in rows if any(r)]
        if not rows:
            raise ImportError_("В файле нет строк")
        heads = [h or f"Колонка {i + 1}" for i, h in enumerate(rows[0])]
        body = [(r + [""] * len(heads))[:len(heads)] for r in rows[1:]]
    else:
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise ImportError_("Файл не читается как JSON в кодировке UTF-8")
        if isinstance(data, dict):
            data = data.get("items") if isinstance(data.get("items"), list) else [data]
        if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            raise ImportError_("В JSON нужен список обращений: [{…}, {…}]")
        heads = list(dict.fromkeys(str(k) for x in data for k in x))
        body = [[_cell(x.get(h)) if not isinstance(x.get(h), (dict, list)) else "" for h in heads] for x in data]
    if not body:
        raise ImportError_("В файле нет строк с обращениями")
    if len(body) > MAX_ROWS:
        raise ImportError_(f"В файле больше {MAX_ROWS} строк — разделите его на части")
    return heads, body


# ------------------------------------------------------------------ какая колонка за что отвечает
def guess(heads: list[str], rows: list[list[str]]) -> dict[str, dict]:
    """Колонка → {field, how}. Сначала по названию (общий справочник), потом по содержимому."""
    by_name = IN.map_columns(heads, SOURCE)
    out = {h: {"field": by_name.get(h), "how": "по названию" if h in by_name else ""} for h in heads}
    taken = set(by_name.values())
    for i, h in enumerate(heads):
        if out[h]["field"]:
            continue
        vals = [r[i] for r in rows[:50] if i < len(r) and r[i]]
        if not vals:
            continue
        share = lambda ok: sum(1 for v in vals if ok(v)) / len(vals)       # noqa: E731
        field = None
        if share(lambda v: bool(EMAIL.match(v))) >= 0.6:
            field = "applicant_email"
        elif share(lambda v: bool(DATE.match(v))) >= 0.8:
            field = "registered_at"
        elif share(lambda v: bool(ADDRESS.search(v)) and len(v) < 200) >= 0.6:
            field = "address"
        elif sum(len(v) for v in vals) / len(vals) >= 60:
            field = "text"
        if field and field not in taken:
            out[h] = {"field": field, "how": "по содержимому"}
            taken.add(field)
    return out


def _mapping(heads: list[str], rows: list[list[str]], mapping: dict | None) -> dict[str, dict]:
    """Угаданное сопоставление с правками человека. Одно наше поле — одна колонка."""
    found = guess(heads, rows)
    if not mapping:
        return found
    keys = {f["key"] for f in IN.fields()}
    used: set[str] = set()
    for h in heads:
        if h not in mapping:
            continue
        field = mapping[h] or None
        if field is not None and field not in keys:
            raise ImportError_(f"Поля «{field}» в системе нет")
        found[h] = {"field": field, "how": "указано вручную" if field else ""}
    for h in heads:
        f = found[h]["field"]
        if f and f in used:
            raise ImportError_("Одно поле выбрано для двух колонок — оставьте одну")
        if f:
            used.add(f)
    return found


def _items(heads: list[str], rows: list[list[str]], found: dict[str, dict]) -> list[dict]:
    """Строки → записи с нашими названиями полей. Колонки без поля сюда не попадают."""
    cols = [(i, found[h]["field"]) for i, h in enumerate(heads) if found[h]["field"]]
    return [{field: r[i] for i, field in cols if i < len(r) and r[i]} for r in rows]


def preview(name: str, raw: bytes, today: date, mapping: dict | None = None) -> dict:
    """Что будет загружено: колонка → поле, первые строки, сколько годится и почему остальные нет."""
    heads, rows = read_table(name, raw)
    found = _mapping(heads, rows, mapping)
    items = _items(heads, rows, found)
    ok, problems = 0, []
    for n, item in enumerate(items):
        try:
            IN.normalize(item, SOURCE, today)
            ok += 1
        except IN.IntakeError as e:
            if len(problems) < SHOW_PROBLEMS:
                problems.append({"row": n + 2, "error": str(e)})
    have = {f["field"] for f in found.values() if f["field"]}
    missing = [f["title"] for f in IN.fields() if f.get("required") and f["key"] not in have]
    return {
        "file_name": Path(name).name[:150], "total": len(rows), "ok": ok, "bad": len(rows) - ok, "problems": problems,
        "missing": missing, "can_import": ok > 0 and not missing,
        "columns": [{"name": h, "field": found[h]["field"], "how": found[h]["how"],
                     "sample": next((r[i][:80] for r in rows if i < len(r) and r[i]), "")} for i, h in enumerate(heads)],
        "fields": [{"key": f["key"], "title": f["title"], "required": bool(f.get("required"))} for f in IN.fields()],
        "rows": [[c[:120] for c in r] for r in rows[:SHOW_ROWS]],
    }


def run(con, name: str, raw: bytes, today: date, origin: str = "button", actor_id: int | None = None,
        mapping: dict | None = None, resolve=None, on_created=None, classify=None) -> dict:
    """Загрузить файл: каждая годная строка — заявка через общий приём. Итог пишется в журнал t_imports."""
    ensure_schema(con)
    heads, rows = read_table(name, raw)
    found = _mapping(heads, rows, mapping)
    have = {f["field"] for f in found.values() if f["field"]}
    missing = [f["title"].lower() for f in IN.fields() if f.get("required") and f["key"] not in have]
    if missing:
        raise ImportError_("В файле не нашлись обязательные колонки: " + ", ".join(missing))
    n = {"created": 0, "duplicates": 0, "errors": 0}
    problems = []
    for i, item in enumerate(_items(heads, rows, found)):
        try:
            r = IN.accept(con, SOURCE, item, today, resolve, on_created, classify)
            n["created" if r["created"] else "duplicates"] += 1
        except IN.IntakeError as e:
            n["errors"] += 1
            if len(problems) < SHOW_PROBLEMS:
                problems.append({"row": i + 2, "error": str(e)})
    note = "; ".join(f"строка {p['row']}: {p['error']}" for p in problems)[:2000] or None
    res = con.execute(text(
        "INSERT INTO t_imports (file_name, origin, at, day, actor_id, total, created, duplicates, errors, note) "
        "VALUES (:f, :o, :at, :d, :a, :t, :c, :du, :e, :n)"),
        {"f": Path(name).name[:150], "o": origin, "at": datetime.now().isoformat(timespec="seconds"), "d": today.isoformat(),
         "a": actor_id, "t": len(rows), "c": n["created"], "du": n["duplicates"], "e": n["errors"], "n": note})
    return {"import_id": int(res.lastrowid), "total": len(rows), **n, "problems": problems}


def log(con, limit: int = 30) -> list[dict]:
    ensure_schema(con)
    return [{**dict(r), "origin_name": ORIGINS.get(r["origin"], r["origin"])} for r in con.execute(text(
        "SELECT i.*, u.full_name AS actor FROM t_imports i LEFT JOIN portal_users u ON u.user_id = i.actor_id "
        "ORDER BY i.import_id DESC LIMIT :n"), {"n": int(limit)}).mappings()]


# ------------------------------------------------------------------ папка
SYSTEM_DIRS = ("/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/proc", "/sys", "/dev", "/run", "/var",
               "/root", "/opt", "/System", "/Library", "/Applications")


def check_folder(path: str, project: Path) -> Path:
    """Папка для входящих файлов. Корень диска, папку проекта (и то, что выше неё), домашнюю и системные — нельзя:
    из папки удаляются обработанные файлы."""
    raw = (path or "").strip()
    if not raw:
        raise ImportError_("Укажите папку")
    if "\0" in raw or len(raw) > 500:
        raise ImportError_("Путь к папке не годится")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = project / p
    p = p.resolve()
    project = project.resolve()
    if p.parent == p:
        raise ImportError_("Корень диска выбрать нельзя")
    if p == project or p in project.parents:
        raise ImportError_("Папку проекта и папки выше неё выбрать нельзя — укажите отдельную папку, например data/…/inbox")
    if p == Path.home().resolve():
        raise ImportError_("Домашнюю папку целиком выбрать нельзя — укажите отдельную папку внутри неё")
    low = str(p).replace("\\", "/").lower()
    if any(low == d.lower() or low.startswith(d.lower() + "/") for d in SYSTEM_DIRS) \
            or re.match(r"^[a-z]:/(windows|program files|program files \(x86\)|programdata)(/|$)", low):
        raise ImportError_("Системную папку выбрать нельзя")
    if p.exists() and not p.is_dir():
        raise ImportError_("По этому пути лежит файл, а не папка")
    return p


def waiting(folder: Path, since: datetime) -> list[Path]:
    """Файлы Excel/JSON, появившиеся в папке после включения слежения. Что лежало раньше — не трогаем."""
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.iterdir()):
        try:
            if p.is_file() and p.suffix.lower() in SUFFIXES and not p.name.startswith((".", "~$")) \
                    and datetime.fromtimestamp(p.stat().st_mtime) > since:
                out.append(p)
        except OSError:
            continue
    return out


def to_errors(path: Path, reason: str) -> Path:
    """Непонятный файл не удаляем: переносим в _errors, причина — в текстовом файле рядом."""
    box = path.parent / "_errors"
    box.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = box / f"{path.stem}.{stamp}{path.suffix}"
    shutil.move(str(path), str(dest))
    (box / f"{path.stem}.{stamp}.txt").write_text(reason + "\n", encoding="utf-8")
    return dest
