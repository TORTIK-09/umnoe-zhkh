"""API загрузки заявок из файла (спека 5, пункт 9б): кнопка «Загрузить заявки», папка входящих, журнал.

Файл приходит как JSON с base64-содержимым (multipart в проекте не подключён). Папку и слежение настраивает
главный админ; загружать файл кнопкой может любой администратор.

Слежение за папкой — один фоновый поток: раз в несколько секунд смотрит папку (один scandir), берёт файл,
когда его размер перестал меняться, загружает и удаляет. Не разобранный файл переносится в _errors.
"""
from __future__ import annotations

import base64
import os
import threading
from datetime import datetime
from pathlib import Path

from fastapi import Body, HTTPException, Request

from api.portal import _classify_text
from domovoy.real import importer as IM
from domovoy.real import intake as IN

MAX_B64 = IM.MAX_SIZE * 4 // 3 + 16
SCAN_SECONDS = 5.0
ROOT = Path(__file__).resolve().parents[1]


def register(app, ctx) -> None:
    data_dir = Path(getattr(app.state, "data_dir", None) or ROOT / "data" / "demo")
    default_folder = data_dir / "inbox"

    def resolve(address: str):
        fn = getattr(app.state, "resolve_address", None)
        return fn(address) if fn else None

    def classify(body: str) -> str:
        return _classify_text(body)["topic"]

    def content(name: str, b64: str) -> bytes:
        if len(b64) > MAX_B64:
            raise HTTPException(413, "Файл больше 5 МБ — разделите его на части")
        try:
            return base64.b64decode(b64, validate=True)
        except ValueError:
            raise HTTPException(422, "Содержимое файла не распознано")

    def guarded(fn):
        try:
            return fn()
        except IM.ImportError_ as e:
            raise HTTPException(422, str(e))
        except IN.IntakeError as e:
            raise HTTPException(e.status, str(e))

    def load(con, today, name: str, raw: bytes, origin: str, actor: int | None, mapping: dict | None = None) -> dict:
        return IM.run(con, name, raw, today, origin, actor, mapping, resolve, ctx.on_created, classify)

    # ------------------------------------------------------------- кнопка
    @app.post("/api/real/import/preview")
    def preview(request: Request, name: str = Body(...), content_b64: str = Body(...), mapping: dict | None = Body(None)):
        """Что будет загружено: колонка файла → наше поле, первые строки, сколько годится."""
        ctx.require(request, ctx.ADMINS)
        raw = content(name, content_b64)
        return ctx.J({"ok": True, **guarded(lambda: IM.preview(name, raw, ctx.now(), mapping))})

    @app.post("/api/real/import/run")
    def run(request: Request, name: str = Body(...), content_b64: str = Body(...), mapping: dict | None = Body(None)):
        """Загрузить файл: создаются заявки, в ответе — создано / повторы / с ошибкой."""
        sess = ctx.require(request, ctx.ADMINS)
        raw = content(name, content_b64)
        return ctx.J({"ok": True, **guarded(lambda: ctx.write(
            lambda con, today: load(con, today, name, raw, "button", int(sess["user_id"]), mapping)))})

    @app.get("/api/real/import/log")
    def log(request: Request):
        ctx.require(request, ctx.ADMINS)
        return ctx.J({"items": ctx.write(lambda con, today: IM.log(con))})

    # ------------------------------------------------------------- папка
    def folder_state(con) -> dict:
        path = Path(ctx.setting(con, "import_folder") or default_folder)
        on = ctx.setting(con, "import_watch") == "1"
        since = ctx.setting(con, "import_since") or None
        wait = len(IM.waiting(path, datetime.fromisoformat(since))) if on and since else 0
        return {"path": str(path), "default_path": str(default_folder), "enabled": on, "watch_since": since,
                "exists": path.is_dir(), "waiting": wait, "last_error": ctx.setting(con, "import_last_error") or None}

    @app.get("/api/real/import/folder")
    def folder(request: Request):
        ctx.require(request, ("admin",))
        return ctx.J(ctx.read(lambda con, today: folder_state(con)))

    @app.post("/api/real/import/folder")
    def set_folder(request: Request, path: str = Body(""), enabled: bool = Body(False)):
        """Сохранить папку и включить/выключить слежение. Файлы, которые уже лежат в папке, не читаются и не удаляются."""
        ctx.require(request, ("admin",))
        p = guarded(lambda: IM.check_folder(path or str(default_folder), ROOT))
        if enabled:
            try:
                p.mkdir(parents=True, exist_ok=True)
            except OSError:
                raise HTTPException(422, "Папку не удалось создать — проверьте путь и права")
            if not os.access(p, os.R_OK | os.W_OK):
                raise HTTPException(422, "В эту папку нет доступа на чтение и запись")

        def work(con, today):
            ctx.put_setting(con, "import_folder", str(p))
            ctx.put_setting(con, "import_watch", "1" if enabled else "0")
            ctx.put_setting(con, "import_since", datetime.now().isoformat(timespec="seconds"))
            ctx.put_setting(con, "import_last_error", "")
            return folder_state(con)
        return ctx.J({"ok": True, **ctx.write(work)})

    # ------------------------------------------------------------- фоновое слежение
    sizes: dict[str, int] = {}

    def scan_once() -> int:
        """Один проход по папке. Возвращает число обработанных файлов."""
        st = ctx.read(lambda con, today: folder_state(con))
        if not st["enabled"] or not st["watch_since"]:
            sizes.clear()
            return 0
        done = 0
        for p in IM.waiting(Path(st["path"]), datetime.fromisoformat(st["watch_since"])):
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if sizes.get(str(p)) != size:              # файл ещё дописывают — берём, когда размер устоится
                sizes[str(p)] = size
                continue
            sizes.pop(str(p), None)
            reason = None
            try:
                raw = p.read_bytes()
                res = ctx.write(lambda con, today: load(con, today, p.name, raw, "folder", None))
                if res["errors"]:
                    reason = (f"Загружено {res['created']}, повторов {res['duplicates']}, с ошибкой {res['errors']}.\n"
                              + "\n".join(f"Строка {x['row']}: {x['error']}" for x in res["problems"]))
            except (IM.ImportError_, IN.IntakeError, OSError) as e:
                reason = str(e)
            try:
                if reason:
                    IM.to_errors(p, reason)
                    ctx.write(lambda con, today: ctx.put_setting(
                        con, "import_last_error", f"{p.name}: {reason.splitlines()[0]} Файл перенесён в папку _errors."))
                else:
                    p.unlink()
            except OSError:
                pass
            done += 1
        return done

    app.state.import_scan = scan_once                  # для тестов и ручного запуска

    def watch(stop: threading.Event) -> None:
        while not stop.wait(SCAN_SECONDS):
            try:
                scan_once()
            except Exception:                          # noqa: BLE001 — сбой одного прохода слежение не останавливает
                pass

    if os.environ.get("DOMOVOY_TESTING") != "1" and os.environ.get("DOMOVOY_IMPORT_WATCH", "1") != "0":
        stop = threading.Event()
        threading.Thread(target=watch, args=(stop,), name="import-watch", daemon=True).start()
        app.state.import_watch_stop = stop
