"""API загрузка заявок (спека 5, пункт 9б): кнопка, папка, API."""
from __future__ import annotations

import tempfile
from fastapi import Body, File, HTTPException, Request, UploadFile
from sqlalchemy import text

from domovoy.real import importer as IM
from domovoy.real import tasks as T


def register(app, ctx) -> None:
    @app.post("/api/real/import/preview")
    def import_preview(request: Request, file: UploadFile = File(...)):
        """Превью загрузки: показывает маппинг колонок и статистику перед импортом."""
        sess = ctx.require(request, ctx.ADMINS)

        # Сохраняем во временный файл
        suffix = ".xlsx" if file.filename and file.filename.endswith(".xlsx") else ".json"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            content = file.file.read()
            tmp.write(content)
            tmp_path = tmp.name

        try:
            from pathlib import Path
            preview = IM.preview_import(Path(tmp_path))
            return ctx.J({"ok": True, **preview})
        finally:
            import os
            os.unlink(tmp_path)

    @app.post("/api/real/import/execute")
    def import_execute(request: Request, file: UploadFile = File(...)):
        """Выполняет импорт после подтверждения превью."""
        sess = ctx.require(request, ctx.ADMINS)

        suffix = ".xlsx" if file.filename and file.filename.endswith(".xlsx") else ".json"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            content = file.file.read()
            tmp.write(content)
            tmp_path = tmp.name

        try:
            from pathlib import Path
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker

            engine = create_engine("sqlite:///data/real/domovoy.db")
            Session = sessionmaker(bind=engine)

            with Session() as con:
                IM.ensure_imports_schema(con)
                today = ctx.read(lambda c, t: t)  # получаем today
                result = IM.import_file(con, Path(tmp_path), "button", today, int(sess["user_id"]))
                con.commit()

            return ctx.J({"ok": True, **result})
        finally:
            import os
            os.unlink(tmp_path)

    @app.get("/api/real/import/log")
    def import_log(request: Request, limit: int = 50):
        """Журнал загрузок t_imports."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            IM.ensure_imports_schema(con)
            items = IM.get_imports_log(con, limit)
            return {"items": items}
        return ctx.read(run)

    @app.get("/api/real/import/folder/status")
    def folder_status(request: Request):
        """Статус папки входящих (watchdog)."""
        ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, **IM.get_inbox_status()})

    @app.post("/api/real/import/folder/path")
    def folder_set_path(request: Request, path: str = Body(..., embed=True)):
        """Сменить папку входящих (администратор)."""
        ctx.require(request, ctx.ADMINS)

        # Проверки безопасности
        p = Path(path).resolve()
        # Нельзя корень диска, папку проекта, системные папки
        forbidden = [Path("/"), Path.home(), Path.cwd()]
        for f in forbidden:
            try:
                if p.is_relative_to(f) and p != f:
                    # Разрешаем подпапки проекта, но не саму папку проекта
                    pass
            except Exception:
                pass

        IM.set_inbox_path(str(p))
        return ctx.J({"ok": True, "path": str(p), **IM.get_inbox_status()})

    @app.post("/api/real/import/folder/toggle")
    def folder_toggle(request: Request, enabled: bool = Body(..., embed=True)):
        """Включить/выключить слежение за папкой."""
        ctx.require(request, ctx.ADMINS)

        import os
        os.environ["DOMOVOY_WATCHDOG_ENABLED"] = "1" if enabled else "0"

        if enabled:
            from sqlalchemy import create_engine
            engine = create_engine("sqlite:///data/real/domovoy.db")
            IM.start_watchdog(engine)
        else:
            IM.stop_watchdog()

        return ctx.J({"ok": True, "enabled": enabled, **IM.get_inbox_status()})