"""Файлы к заявкам (спека 5, пункт 11): фото и документы предписаний к «Не решено».

Хранятся в data/<город>/files/<task_id>/ под случайными именами. Тип проверяется по
содержимому, а не по расширению. До 10 МБ на файл, до 10 файлов на заявку.
Отдаём только сотрудникам, всегда как вложение.
"""
from __future__ import annotations

import hashlib
import io
import os
import secrets
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

MAX_SIZE = 10 * 1024 * 1024          # 10 МБ на файл
MAX_PER_TASK = 10                    # до 10 файлов на заявку
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# сигнатура → (mime, расширение). Тип определяем по содержимому, а не по расширению.
_SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"%PDF", "application/pdf", ".pdf"),
    (b"RIFF", None, None),                         # webp — проверяем смещение 8
    (b"ftyp", None, None),                          # heic — проверяем бренд на смещении 4
)
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}
_WEBP_MARK = b"WEBP"

_lock = threading.Lock()


def detect_mime(content: bytes) -> tuple[str, str] | None:
    """Возвращает (mime, расширение) по содержимому, или None если тип не разрешён."""
    for sig, mime, ext in _SIGNATURES:
        if mime is not None and content.startswith(sig):
            return mime, ext
    if content.startswith(b"PK\x03\x04"):
        # DOCX — zip с документом Word внутри; любой другой архив не принимаем
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                names = set(z.namelist())
        except (zipfile.BadZipFile, OSError):
            return None
        if "word/document.xml" in names and "[Content_Types].xml" in names:
            return DOCX_MIME, ".docx"
        return None
    if content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == _WEBP_MARK:
        return "image/webp", ".webp"
    if len(content) >= 12 and content[4:8] == b"ftyp" and content[8:12] in _HEIC_BRANDS:
        return "image/heic", ".heic"
    return None


def files_dir(data_dir: str | Path) -> Path:
    """Папка файлов города: data/<город>/files/."""
    return Path(data_dir) / "files"


def task_dir(data_dir: str | Path, task_id: int) -> Path:
    return files_dir(data_dir) / str(task_id)


def _random_name(ext: str) -> str:
    return secrets.token_hex(16) + ext


def save_to_disk(data_dir: str | Path, task_id: int, content: bytes) -> tuple[str, str, int]:
    """Кладёт файл на диск под случайным именем. Возвращает (путь, расширение, размер).

    Бросает ValueError при нарушении лимитов. Потокобезопасно.
    """
    size = len(content)
    if size > MAX_SIZE:
        raise ValueError(f"Файл больше 10 МБ ({size // 1024 // 1024} МБ)")
    detected = detect_mime(content)
    if detected is None:
        raise ValueError("Неподдерживаемый тип файла (приложите JPEG, PNG, WebP, HEIC, PDF или DOCX)")
    mime, ext = detected
    with _lock:
        d = task_dir(data_dir, task_id)
        d.mkdir(parents=True, exist_ok=True)
        if sum(1 for p in d.iterdir() if p.is_file()) >= MAX_PER_TASK:
            raise ValueError(f"Не больше {MAX_PER_TASK} файлов на заявку")
        path = d / (_random_name(ext))
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, path)
    return str(path), ext, size


def sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


# ------------------------------------------------------------------ таблица t_files

def ensure_schema(con) -> None:
    con.execute(text(
        "CREATE TABLE IF NOT EXISTS t_files ("
        "file_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "task_id INTEGER NOT NULL, "
        "visit_no INTEGER, "
        "name TEXT NOT NULL, "
        "mime TEXT NOT NULL, "
        "size INTEGER NOT NULL, "
        "sha256 TEXT NOT NULL, "
        "path TEXT NOT NULL, "
        "uploaded_by INTEGER, "
        "uploaded_at TEXT NOT NULL)"
    ))
    con.execute(text("CREATE INDEX IF NOT EXISTS ix_tf_task ON t_files(task_id)"))


def insert_file(con, task_id: int, visit_no: int | None, name: str, mime: str,
                size: int, sha256: str, path: str, uploaded_by: int | None) -> int:
    res = con.execute(text(
        "INSERT INTO t_files (task_id, visit_no, name, mime, size, sha256, path, uploaded_by, uploaded_at) "
        "VALUES (:t, :v, :n, :m, :s, :h, :p, :u, :a)"),
        {"t": task_id, "v": visit_no, "n": name, "m": mime, "s": size, "h": sha256,
         "p": path, "u": uploaded_by, "a": datetime.now().isoformat(timespec="seconds")})
    return int(res.lastrowid)


def list_files(con, task_id: int) -> list[dict]:
    return [dict(r) for r in con.execute(text(
        "SELECT * FROM t_files WHERE task_id = :t ORDER BY file_id"), {"t": task_id}).mappings()]


def file_row(con, file_id: int) -> dict | None:
    r = con.execute(text("SELECT * FROM t_files WHERE file_id = :f"), {"f": file_id}).mappings().first()
    return dict(r) if r else None


def delete_file(con, file_id: int) -> dict | None:
    row = file_row(con, file_id)
    if row is None:
        return None
    con.execute(text("DELETE FROM t_files WHERE file_id = :f"), {"f": file_id})
    return row
