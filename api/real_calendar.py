"""API производственного календаря (спека 5, пункт 1): что система знает о годе, обновить сейчас,
загрузить файл вручную — для закрытой сети, где до источника не добраться.

Только администратору: правит расписание сроков, поэтому и меняет его он же.
"""
from __future__ import annotations

import json
from datetime import date, datetime

from fastapi import Body, HTTPException, Request

from domovoy.real import holidays as H
from domovoy.real import workdays as W

MAX_FILE = 512 * 1024          # календарь года — это список дат, большой файл тут лишний


def _check_year(year: int) -> int:
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "Год должен быть от 2000 до 2100")
    return year


def _bad_file(exc: ValueError) -> None:
    raise HTTPException(422, f"Файл календаря не читается: {exc}")


def register(app, ctx) -> None:
    def read_state() -> dict:
        st = H.load_state()
        st["state_file"] = str(H._state_path())
        return st

    @app.get("/api/admin/calendar")
    def view(request: Request):
        """Что знает система: какие годы откуда, где не хватает переносов, когда тянет сама."""
        ctx.require(request, ctx.ADMINS)
        st = read_state()
        return ctx.J({
            "status": H.status(),
            "state": {k: st.get(k) for k in ("last_year", "last_ok", "fails", "next_try", "probing", "alerted")},
            "sources": H.SOURCES,
            "data_dir": str(H.data_dir()),
            "next_year": H.next_year_to_probe(date.today()),
        })

    @app.post("/api/admin/calendar/refresh")
    def refresh(request: Request, year: int = Body(..., embed=True)):
        """«Обновить сейчас»: тянет год из источника немедленно, вне расписания."""
        ctx.require(request, ctx.ADMINS)
        _check_year(year)
        try:
            res = H.run(force_year=year)
        except H.CalendarError as e:
            raise HTTPException(502, str(e))
        return ctx.J({"ok": True, **res, "status": H.status()})

    @app.post("/api/admin/calendar/upload")
    def upload(request: Request, year: int = Body(...), filename: str = Body(""), content: str = Body(...)):
        """«Загрузить файл»: календарь года с компьютера — для закрытой сети.

        Страница читает выбранный файл сама и присылает его текстом: multipart в проекте не
        подключён, а календарь года — это список дат, ему multipart не нужен.
        Формат: JSON {"days": [...], "working_weekends": [...]} или тот же JSON строкой.
        Год задаётся отдельно; дата чужого года не принимается."""
        ctx.require(request, ctx.ADMINS)
        _check_year(year)
        content = content or ""
        if len(content.encode("utf-8")) > MAX_FILE:
            raise HTTPException(422, "Файл календаря слишком большой")
        try:
            payload = _parse_upload(content, year)
        except ValueError as e:
            _bad_file(e)
        payload = H._pack(payload["days"], payload["working_weekends"])      # даты — строками, как в скачанных годах
        H.save_year(year, payload)
        W.reload()
        st = H.load_state()
        st.update({"last_year": year, "fails": 0, "next_try": None, "alerted": False})
        H.save_state(st)
        return ctx.J({"ok": True, "year": year, "days": len(payload["days"]),
                      "working_weekends": len(payload["working_weekends"]), "status": H.status()})

    @app.post("/api/admin/calendar/alert-dismiss")
    def dismiss(request: Request, key: str = Body("")):
        """Крестик на тосте: эта причина в этой сессии больше не всплывает."""
        ctx.require(request, ctx.ADMINS)
        from domovoy.real import health                  # noqa: PLC0415
        health.dismiss(key or "*")
        H.clear_alert()
        return ctx.J({"ok": True})

    @app.get("/api/admin/health")
    def health_alerts(request: Request):
        """Технические проблемы для тоста в правом нижнем углу: календарь, нейросеть, диск."""
        sess = ctx.require(request, ctx.ADMINS)
        from domovoy.real import health                  # noqa: PLC0415
        return ctx.J({"items": health.collect(), **health.as_json()})


def _parse_upload(raw: str, year: int) -> dict:
    """Читает содержимое файла календаря: JSON объектом или список дат текстом."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("файл пустой")
    try:
        data = json.loads(text)
    except ValueError:
        days, ww = [], []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                d = date.fromisoformat(line[:10])
            except ValueError:
                raise ValueError(f"не Дата: {line[:40]}")
            if d.year != year:
                raise ValueError(f"дата не {year} года: {d.isoformat()}")
            (days if d.weekday() < 5 else ww).append(d)
        if not days:
            raise ValueError("не нашёл ни одной даты")
        return {"days": days, "working_weekends": ww}
    if isinstance(data, dict):
        days, ww = [], []
        for key, box in (("days", days), ("working_weekends", ww)):
            for x in data.get(key, []) or []:
                try:
                    d = date.fromisoformat(str(x)[:10])
                except ValueError:
                    raise ValueError(f"не Дата в «{key}»: {str(x)[:40]}")
                if d.year != year:
                    raise ValueError(f"дата не {year} года: {d.isoformat()}")
                box.append(d)
        if not days:
            raise ValueError("в файле нет поля «days»")
        return {"days": days, "working_weekends": ww}
    if isinstance(data, list):
        days = [date.fromisoformat(str(x)[:10]) for x in data]
        if not days:
            raise ValueError("не нашёл ни одной даты")
        if any(d.year != year for d in days):
            raise ValueError(f"в файле есть даты не {year} года")
        return {"days": [d for d in days if d.weekday() < 5], "working_weekends": [d for d in days if d.weekday() >= 5]}
    raise ValueError("ожидался объект с полями «days» и «working_weekends»")
