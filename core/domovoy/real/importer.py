"""Загрузка заявок из Excel/JSON (спека 5, пункт 9б).

Три пути: кнопка (файл), папка (watchdog), API (интеграции).
Все заканчиваются одним вызовом intake.accept() — заявки создаются одинаково.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from . import tasks as T
from . import intake
from . import intake

HERE = Path(__file__).parent

# ──────────────────────────────────────────────────────────────────────
# Настройки
# ──────────────────────────────────────────────────────────────────────

WATCHDOG_ENABLED = os.environ.get("DOMOVOY_WATCHDOG_ENABLED") == "1"
INBOX_PATH = os.environ.get("DOMOVOY_INBOX_PATH") or "data/real/inbox"
ERRORS_PATH = os.environ.get("DOMOVOY_ERRORS_PATH") or "data/real/inbox/_errors"
WATCH_SINCE_FILE = Path(INBOX_PATH) / ".watch_since"

# ──────────────────────────────────────────────────────────────────────
# Справочник полей (intake_fields.json)
# ──────────────────────────────────────────────────────────────────────

@dataclass
class FieldMapping:
    file_column: str
    our_field: str | None
    confidence: float
    note: str
    sample_values: list[str]


def load_fields_ref() -> dict:
    """Загружает справочник полей из intake_fields.json."""
    try:
        return json.loads((HERE / "intake_fields.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


OUR_FIELDS = {
    "text": "Текст обращения (обязательно)",
    "address": "Адрес дома (обязательно)",
    "applicant_email": "Email заявителя",
    "date": "Дата обращения",
    "topic": "Тема/группа",
    "municipality": "Муниципалитет/округ",
    "their_number": "Их номер (для дедупа)",
    "channel": "Канал поступления",
}


def guess_field(column: str, sample_values: list[str], fields_ref: dict) -> FieldMapping:
    """Угадывает, за что отвечает колонка."""
    col_lower = column.lower().replace("ё", "e").strip()

    # Точные совпадения по справочнику
    for our_field, aliases in fields_ref.items():
        for alias in aliases:
            if alias.lower().replace("ё", "e").strip() == col_lower:
                return FieldMapping(column, our_field, 1.0, "Точное совпадение со справочником", sample_values[:3])

    # Частичные совпадения
    for our_field, aliases in fields_ref.items():
        for alias in aliases:
            if alias.lower().replace("ё", "e") in col_lower or col_lower in alias.lower().replace("ё", "e"):
                return FieldMapping(column, our_field, 0.8, "Частичное совпадение со справочником", sample_values[:3])

    # Эвристики по содержимому
    non_empty = [v for v in sample_values if v and str(v).strip()]
    if not non_empty:
        return FieldMapping(column, None, 0.1, "Колонка пуста", sample_values[:3])

    first = str(non_empty[0]).strip()
    first_lower = first.lower().replace("ё", "e")

    # Длинный текст → обращение
    if len(first) > 50:
        return FieldMapping(column, "text", 0.7, "Длинный текст — похоже на обращение", sample_values[:3])

    # Адрес: содержит "ул.", "д.", "дом", "кв."
    if any(w in first_lower for w in ["ул.", "улица", "д.", "дом", "кв.", "квартира", "проспект", "переулок"]):
        return FieldMapping(column, "address", 0.8, "Похоже на адрес", sample_values[:3])

    # Email
    if "@" in first and "." in first:
        return FieldMapping(column, "applicant_email", 0.9, "Похоже на email", sample_values[:3])

    # Дата
    try:
        datetime.fromisoformat(first[:10])
        return FieldMapping(column, "date", 0.8, "Похоже на дату", sample_values[:3])
    except Exception:
        pass

    # Номер их
    if first.isdigit() or (len(first) < 20 and any(c.isdigit() for c in first)):
        return FieldMapping(column, "their_number", 0.6, "Похоже на их номер", sample_values[:3])

    return FieldMapping(column, None, 0.2, "Не определено", sample_values[:3])


# ──────────────────────────────────────────────────────────────────────
# Чтение файлов
# ──────────────────────────────────────────────────────────────────────

def read_excel(path: Path) -> tuple[list[str], list[list]]:
    """Читает .xlsx — возвращает (headers, rows)."""
    try:
        import openpyxl
    except ImportError:
        raise ValueError("openpyxl не установлен: pip install openpyxl")

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], []
    headers = [str(h or f"col_{i}") for i, h in enumerate(rows[0])]
    data = [[str(c or "") for c in row] for row in rows[1:]]
    return headers, data


def read_json(path: Path) -> tuple[list[str], list[list]]:
    """Читает .json — массив объектов или объект с keys/values."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list) and data and isinstance(data[0], dict):
        headers = list(data[0].keys())
        rows = [[str(row.get(h, "")) for h in headers] for row in data]
        return headers, rows
    elif isinstance(data, dict):
        headers = list(data.keys())
        rows = [[str(data.get(h, "")) for h in headers]]
        return headers, rows
    else:
        raise ValueError("Неподдерживаемый формат JSON: ожидается массив объектов")


def read_file(path: Path) -> tuple[list[str], list[list]]:
    """Читает файл по расширению."""
    if path.suffix.lower() == ".xlsx":
        return read_excel(path)
    elif path.suffix.lower() == ".json":
        return read_json(path)
    else:
        raise ValueError(f"Неподдерживаемое расширение: {path.suffix}")


# ──────────────────────────────────────────────────────────────────────
# Превью загрузки (для кнопки в интерфейсе)
# ──────────────────────────────────────────────────────────────────────

def preview_import(file_path: Path) -> dict:
    """Создаёт превью загрузки: колонки → наши поля, статистика."""
    headers, rows = read_file(file_path)
    fields_ref = load_fields_ref()

    mappings = []
    for i, col in enumerate(headers):
        samples = [row[i] for row in rows[:10] if i < len(row)]
        mapping = guess_field(col, samples, fields_ref)
        mappings.append({
            "file_column": mapping.file_column,
            "our_field": mapping.our_field,
            "confidence": mapping.confidence,
            "note": mapping.note,
            "sample_values": mapping.sample_values,
        })

    # Статистика
    required = {"text", "address"}
    have_required = {m["our_field"] for m in mappings if m["our_field"] in required}
    missing_required = required - have_required

    ok_rows = 0
    error_rows = 0
    for row in rows:
        row_dict = {m["our_field"]: row[i] for i, m in enumerate(mappings) if m["our_field"]}
        if "text" in row_dict and "address" in row_dict and row_dict["text"] and row_dict["address"]:
            ok_rows += 1
        else:
            error_rows += 1

    return {
        "headers": headers,
        "mappings": mappings,
        "total_rows": len(rows),
        "ok_rows": ok_rows,
        "error_rows": error_rows,
        "missing_required": list(missing_required),
        "can_import": ok_rows > 0 and not missing_required,
    }


# ──────────────────────────────────────────────────────────────────────
# Выполнение загрузки
# ──────────────────────────────────────────────────────────────────────

def fingerprint(text: str, address: str, date_: str | None) -> str:
    """Отпечаток для дедупа без их номера: текст + адрес + дата."""
    src = f"{text}|{address}|{date_ or ''}"
    return hashlib.sha256(src.encode()).hexdigest()[:16]


def import_file(con, file_path: Path, source: str, today: date, actor_id: int | None) -> dict:
    """Импортирует один файл, возвращает статистику."""
    headers, rows = read_file(file_path)
    fields_ref = load_fields_ref()

    # Строим маппинг колонок
    col_to_field = {}
    for i, col in enumerate(headers):
        samples = [row[i] for row in rows[:10] if i < len(row)]
        mapping = guess_field(col, samples, fields_ref)
        if mapping.our_field:
            col_to_field[i] = mapping.our_field

    created = 0
    skipped_duplicate = 0
    errors = 0
    error_details = []

    for row_idx, row in enumerate(rows):
        row_dict = {}
        for col_idx, field in col_to_field.items():
            if col_idx < len(row):
                val = row[col_idx].strip()
                if val:
                    row_dict[field] = val

        # Обязательные поля
        if not row_dict.get("text") or not row_dict.get("address"):
            errors += 1
            error_details.append({"row": row_idx + 2, "error": "Нет обязательных полей: text и address"})
            continue

        # Дедуп по их номеру
        their_num = row_dict.get("their_number")
        if their_num:
            exists = con.execute(text(
                "SELECT 1 FROM t_tasks WHERE appeal_id IN (SELECT appeal_id FROM appeals WHERE text LIKE :num)"
            ), {"num": f"%{their_num}%"}).first()
            if exists:
                skipped_duplicate += 1
                continue

        # Дедуп по отпечатку
        fp = fingerprint(row_dict["text"], row_dict["address"], row_dict.get("date"))
        exists = con.execute(text(
            "SELECT 1 FROM t_tasks t JOIN appeals a ON a.appeal_id = t.appeal_id "
            "WHERE a.text = :txt AND t.address = :addr"
        ), {"txt": row_dict["text"], "addr": row_dict["address"]}).first()
        if exists:
            skipped_duplicate += 1
            continue

        # Создаём обращение в appeals (упрощённо)
        appeal_id = con.execute(text("""
            INSERT INTO appeals (day, house_id, topic, channel, text, raw_address, municipality, group_code)
            VALUES (:day, NULL, :topic, :channel, :text, :addr, :mun, :grp)
        """), {
            "day": T.iso(T.day(row_dict.get("date")) or today),
            "topic": row_dict.get("topic", "other"),
            "channel": row_dict.get("channel", "import"),
            "text": row_dict["text"],
            "addr": row_dict["address"],
            "mun": row_dict.get("municipality"),
            "grp": row_dict.get("topic", "other"),
        }).lastrowid

        # Создаём заявку через intake
        a = {
            "appeal_id": appeal_id,
            "house_id": row_dict.get("house_id"),
            "municipality": row_dict.get("municipality"),
            "address": row_dict["address"],
            "group_code": row_dict.get("topic", "other"),
            "channel": row_dict.get("channel", "import"),
            "text": row_dict["text"],
            "day": T.iso(today),
            "district": None,
        }
        intake.accept(con, a, today)
        created += 1

    # Лог импорта
    con.execute(text("""
        INSERT INTO t_imports (file_name, source, created_at, created, skipped_duplicate, errors, error_details)
        VALUES (:fn, :src, :dt, :cr, :sd, :er, :ed)
    """), {
        "fn": file_path.name,
        "src": source,
        "dt": datetime.now().isoformat(timespec="seconds"),
        "cr": created,
        "sd": skipped_duplicate,
        "er": errors,
        "ed": json.dumps(error_details, ensure_ascii=False)[:4000],
    })

    return {
        "created": created,
        "skipped_duplicate": skipped_duplicate,
        "errors": errors,
        "error_details": error_details[:10],
    }


# ──────────────────────────────────────────────────────────────────────
# Watchdog: слежение за папкой
# ──────────────────────────────────────────────────────────────────────

_watchdog_thread: threading.Thread | None = None
_watchdog_stop = threading.Event()


def _get_watch_since() -> datetime:
    """Время, с которого следим за папкой."""
    if WATCH_SINCE_FILE.exists():
        try:
            return datetime.fromisoformat(WATCH_SINCE_FILE.read_text().strip())
        except Exception:
            pass
    return datetime.now()


def _set_watch_since(dt: datetime) -> None:
    WATCH_SINCE_FILE.write_text(dt.isoformat())


def _process_file(engine, file_path: Path, today: date) -> None:
    """Обрабатывает один файл: импорт или перенос в ошибки.
    По спеке: успешные файлы удаляем, ошибочные — переносим в _errors (не удаляем)."""
    try:
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=engine)
        with Session() as con:
            result = import_file(con, file_path, "folder", today, None)
            con.commit()

        if result["errors"] == 0:
            # Успех — удаляем файл
            file_path.unlink()
        else:
            # Ошибки — переносим в _errors (НЕ удаляем оригинал, а перемещаем)
            ERRORS_PATH.mkdir(parents=True, exist_ok=True)
            error_file = Path(ERRORS_PATH) / f"{file_path.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            error_file.write_text(json.dumps({
                "file": file_path.name,
                "errors": result["error_details"],
                "created": result["created"],
                "skipped": result["skipped_duplicate"],
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            # Перемещаем оригинал в _errors с пометкой
            error_original = Path(ERRORS_PATH) / f"{file_path.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{file_path.suffix}"
            file_path.rename(error_original)
    except Exception as e:  # noqa: BLE001
        # Критическая ошибка — переносим в _errors
        ERRORS_PATH.mkdir(parents=True, exist_ok=True)
        error_file = Path(ERRORS_PATH) / f"{file_path.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_crash.json"
        error_file.write_text(json.dumps({
            "file": file_path.name,
            "error": str(e),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        # Перемещаем оригинал в _errors
        error_original = Path(ERRORS_PATH) / f"{file_path.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{file_path.suffix}"
        try:
            file_path.rename(error_original)
        except Exception:
            pass


def _watchdog_loop(engine) -> None:
    """Цикл слежения за папкой."""
    inbox = Path(INBOX_PATH)
    inbox.mkdir(parents=True, exist_ok=True)
    watch_since = _get_watch_since()

    while not _watchdog_stop.is_set():
        try:
            for file_path in sorted(inbox.glob("*.xlsx")) + sorted(inbox.glob("*.json")):
                # Проверяем время модификации
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                if mtime <= watch_since:
                    continue

                # Ждём, пока размер не меняется 2 секунды
                size1 = file_path.stat().st_size
                time.sleep(2)
                size2 = file_path.stat().st_size
                if size1 != size2:
                    continue  # ещё пишут

                # Обрабатываем
                today = date.today()
                _process_file(engine, file_path, today)

            # Для сетевых папок — страховочный скан раз в минуту
            _watchdog_stop.wait(60)
        except Exception:  # noqa: BLE001
            _watchdog_stop.wait(10)


def start_watchdog(engine) -> None:
    """Запускает watchdog в фоне."""
    global _watchdog_thread
    if not WATCHDOG_ENABLED:
        return
    if _watchdog_thread and _watchdog_thread.is_alive():
        return
    _watchdog_stop.clear()
    _watchdog_thread = threading.Thread(target=_watchdog_loop, args=(engine,), daemon=True)
    _watchdog_thread.start()


def stop_watchdog() -> None:
    _watchdog_stop.set()


def set_inbox_path(path: str) -> None:
    """Меняет папку входящих (администратор)."""
    global INBOX_PATH, ERRORS_PATH, WATCH_SINCE_FILE
    INBOX_PATH = path
    ERRORS_PATH = str(Path(path) / "_errors")
    WATCH_SINCE_FILE = Path(path) / ".watch_since"
    _set_watch_since(datetime.now())


def get_inbox_status() -> dict:
    return {
        "enabled": WATCHDOG_ENABLED,
        "path": INBOX_PATH,
        "watch_since": _get_watch_since().isoformat(),
        "files_waiting": len(list(Path(INBOX_PATH).glob("*.xlsx"))) + len(list(Path(INBOX_PATH).glob("*.json"))),
    }


# ──────────────────────────────────────────────────────────────────────
# Инициализация таблицы t_imports
# ──────────────────────────────────────────────────────────────────────

IMPORTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS t_imports (
    import_id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL,
    source TEXT NOT NULL,           -- 'button' | 'folder' | 'api'
    created_at TEXT NOT NULL,
    created INTEGER NOT NULL DEFAULT 0,
    skipped_duplicate INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    error_details TEXT
);
CREATE INDEX IF NOT EXISTS ix_ti_created ON t_imports(created_at);
"""

def ensure_imports_schema(con) -> None:
    for stmt in IMPORTS_SCHEMA.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            con.execute(text(stmt))


def get_imports_log(con, limit: int = 50) -> list[dict]:
    return [dict(r) for r in con.execute(text("""
        SELECT * FROM t_imports ORDER BY import_id DESC LIMIT :n
    """), {"n": limit}).mappings()]