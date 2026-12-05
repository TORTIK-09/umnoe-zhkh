"""API файлов заявок (спека 5, пункт 11): фото и документы предписаний к «Не решено».

Только для сотрудников. Загрузка — JSON с base64-содержимым файла (multipart в проекте
не подключён, а фото/документ одного выезда — это не архив). Скачивание — как вложение.

Кто что может:
- смотреть и скачивать — любой сотрудник (инспектор видит историю дома, куда едет);
- добавлять — инспектор к своей открытой заявке, администратор — к любой и всегда;
- удалять — тот, кто загрузил (пока заявка открыта), и администратор.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

from fastapi import Body, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import text

from domovoy.real import files as F
from domovoy.real import tasks as T

ADMINS = ("administrator", "admin")
MAX_B64 = F.MAX_SIZE * 4 // 3 + 16        # длина base64-строки файла предельного размера
NAME_MAX = 150


def register(app, ctx) -> None:
    root = Path(ctx.data_dir)

    def task_of(con, task_id: int) -> dict:
        t = T.task_row(con, int(task_id))
        if not t:
            raise HTTPException(404, "Такой заявки нет")
        return t

    def can_change(sess, t: dict) -> bool:
        """Инспектор — только своя открытая заявка; администратор — любая."""
        if sess["role"] in ADMINS:
            return True
        return int(t["assignee_id"] or 0) == int(sess["user_id"]) and t["status"] in T.OPEN

    def shown(r: dict, sess, t: dict) -> dict:
        mine = int(r["uploaded_by"] or 0) == int(sess["user_id"])
        return {"file_id": r["file_id"], "task_id": r["task_id"], "visit_no": r["visit_no"], "name": r["name"],
                "mime": r["mime"], "size": r["size"], "uploaded_at": r["uploaded_at"],
                "can_delete": sess["role"] in ADMINS or (mine and can_change(sess, t))}

    @app.get("/api/real/files")
    def list_files(request: Request, task_id: int):
        """Список файлов заявки (для карточки и окна «Не решено»)."""
        sess = ctx.require_user(request, ctx.STAFF)
        with ctx.eng.connect() as con:
            t = task_of(con, task_id)
            rows = F.list_files(con, task_id)
        return ctx.J({"items": [shown(r, sess, t) for r in rows], "can_add": can_change(sess, t) and len(rows) < F.MAX_PER_TASK,
                      "max_files": F.MAX_PER_TASK, "max_size": F.MAX_SIZE})

    @app.post("/api/real/files")
    def upload_file(request: Request,
                    task_id: int = Body(..., embed=True),
                    name: str = Body("", embed=True),
                    content: str = Body(..., embed=True)):
        """Загрузить файл к заявке: содержимое в base64, имя файла необязательно."""
        sess = ctx.require_user(request, ctx.STAFF)
        if len(content) > MAX_B64:
            raise HTTPException(413, "Файл больше 10 МБ")
        try:
            raw = base64.b64decode(content, validate=True)
        except ValueError:
            raise HTTPException(422, "Содержимое файла не распознано (ожидался base64)")
        if not raw:
            raise HTTPException(422, "Файл пустой")
        # имя — только для показа: без путей и управляющих знаков; на диске файл лежит под случайным именем
        name = "".join(ch for ch in os.path.basename((name or "").replace("\\", "/")) if ch.isprintable()).strip()[:NAME_MAX]
        with ctx.write_lock, ctx.eng.begin() as con:
            t = task_of(con, task_id)
            if not can_change(sess, t):
                raise HTTPException(403, "Добавить файл можно только к своей открытой заявке")
            if len(F.list_files(con, task_id)) >= F.MAX_PER_TASK:
                raise HTTPException(422, f"Не больше {F.MAX_PER_TASK} файлов на заявку")
            try:
                path, ext, size = F.save_to_disk(root, int(task_id), raw)
            except ValueError as e:
                raise HTTPException(422, str(e))
            name = name or f"файл-{task_id}"
            if not name.lower().endswith(ext):
                name += ext
            try:
                file_id = F.insert_file(con, int(task_id), None, name, F.detect_mime(raw)[0], size, F.sha256_of(raw),
                                        str(Path(path).relative_to(root)), int(sess["user_id"]))
                T.log_event(con, int(task_id), "file_added", int(sess["user_id"]), "manual", name)
            except Exception:
                os.remove(path)                    # запись не состоялась — файл на диске не оставляем
                raise
        return ctx.J({"ok": True, "file_id": file_id, "name": name, "size": size})

    @app.get("/api/real/files/{file_id}/download")
    def download_file(request: Request, file_id: int):
        """Отдать файл как вложение — только сотруднику."""
        ctx.require_user(request, ctx.STAFF)
        with ctx.eng.connect() as con:
            row = F.file_row(con, file_id)
        if row is None:
            raise HTTPException(404, "Файл не найден")
        p = (root / row["path"]).resolve()
        if not p.is_relative_to(F.files_dir(root).resolve()) or not p.is_file():
            raise HTTPException(404, "Файл на диске не найден")
        return FileResponse(p, media_type=row["mime"], filename=row["name"], content_disposition_type="attachment",
                            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @app.delete("/api/real/files/{file_id}")
    def delete_file(request: Request, file_id: int):
        """Удалить файл: тот, кто загрузил (пока заявка открыта), или администратор."""
        sess = ctx.require_user(request, ctx.STAFF)
        with ctx.write_lock, ctx.eng.begin() as con:
            row = F.file_row(con, file_id)
            if row is None:
                raise HTTPException(404, "Файл не найден")
            t = task_of(con, row["task_id"])
            mine = int(row["uploaded_by"] or 0) == int(sess["user_id"])
            if sess["role"] not in ADMINS and not (mine and can_change(sess, t)):
                raise HTTPException(403, "Удалить можно только свой файл, пока заявка открыта")
            F.delete_file(con, file_id)
            T.log_event(con, int(row["task_id"]), "file_removed", int(sess["user_id"]), "manual", row["name"])
        p = (root / row["path"]).resolve()
        if p.is_relative_to(F.files_dir(root).resolve()):
            try:
                p.unlink()
                if not any(p.parent.iterdir()):
                    p.parent.rmdir()
            except OSError:
                pass
        return ctx.J({"ok": True})
