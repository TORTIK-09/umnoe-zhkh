"""API файлов заявок (спека 5, пункт 11): фото и документы предписаний к «Не решено».

Только для сотрудников. Загрузка — JSON с base64-содержимым файла (multipart в проекте
не подключён, а фото/документ одного выезда — это не архив). Скачивание — как вложение.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

from fastapi import Body, HTTPException, Request
from fastapi.responses import FileResponse

from domovoy.real import files as F


def register(app, ctx) -> None:
    data_dir = ctx.meta.get("data_dir") if ctx.meta else None

    def require_files_dir() -> Path:
        if not data_dir:
            raise HTTPException(500, "Папка данных города не задана")
        p = Path(data_dir)
        if not p.is_dir():
            raise HTTPException(500, f"Папка данных не найдена: {p}")
        return p

    @app.get("/api/real/files")
    def list_files(request: Request, task_id: int):
        """Список файлов заявки (для карточки и окна «Не решено»)."""
        ctx.require_user(request, ctx.STAFF)
        with ctx.eng.connect() as con:
            F.ensure_schema(con)
            rows = F.list_files(con, task_id)
        return ctx.J([
            {"file_id": r["file_id"], "task_id": r["task_id"], "visit_no": r["visit_no"],
             "name": r["name"], "mime": r["mime"], "size": r["size"], "sha256": r["sha256"],
             "uploaded_at": r["uploaded_at"]} for r in rows
        ])

    @app.post("/api/real/files")
    def upload_file(request: Request,
                    task_id: int = Body(..., embed=True),
                    visit_no: int | None = Body(None, embed=True),
                    name: str = Body("", embed=True),
                    content: str = Body(..., embed=True)):
        """Загрузить файл к заявке: contenido в base64, имя файла опционально."""
        sess = ctx.require_user(request, ctx.STAFF)
        root = require_files_dir()
        try:
            raw = base64.b64decode(content, validate=True)
        except ValueError:
            raise HTTPException(422, "Содержимое файла не распознано (ожидался base64)")
        if not name:
            name = f"файл-{sess['user_id']}"
        path, ext, size = F.save_to_disk(root, task_id, raw)
        if not name.lower().endswith(ext.lower()):
            name = name + ext
        with ctx.write_lock, ctx.eng.begin() as con:
            F.ensure_schema(con)
            file_id = F.insert_file(con, task_id, visit_no, name, F.detect_mime(raw)[0],
                                    size, F.sha256_of(raw), path, int(sess["user_id"]))
        return ctx.J({"ok": True, "file_id": file_id, "name": name, "size": size})

    @app.get("/api/real/files/{file_id}/download")
    def download_file(request: Request, file_id: int):
        """Отдать файл как вложение — только сотруднику."""
        ctx.require_user(request, ctx.STAFF)
        with ctx.eng.connect() as con:
            F.ensure_schema(con)
            row = F.file_row(con, file_id)
        if row is None:
            raise HTTPException(404, "Файл не найден")
        p = Path(row["path"])
        if not p.is_file():
            raise HTTPException(404, "Файл на диске не найден")
        return FileResponse(p, media_type=row["mime"], filename=row["name"])

    @app.delete("/api/real/files/{file_id}")
    def delete_file(request: Request, file_id: int):
        """Удалить файл — сотрудник (свой) или администратор (любой)."""
        sess = ctx.require_user(request, ctx.STAFF)
        with ctx.write_lock, ctx.eng.begin() as con:
            F.ensure_schema(con)
            row = F.delete_file(con, file_id)
        if row is None:
            raise HTTPException(404, "Файл не найден")
        try:
            os.remove(row["path"])
        except OSError:
            pass
        # если папка задачи опустела — убираем её
        try:
            d = Path(row["path"]).parent
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
        return ctx.J({"ok": True})
