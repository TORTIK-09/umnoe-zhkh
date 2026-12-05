"""API сетевых аварий: завести аварию, подобрать заявки с её улиц, ответить заявителям разом, закрыть.

Только администратору. Расчёт — в core/domovoy/real/accidents.py.
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Query, Request

from domovoy.real import accidents as A
from domovoy.real import tasks as T


def register(app, ctx) -> None:
    def read(fn):
        try:
            return ctx.read(fn)
        except T.TaskError as e:
            raise HTTPException(e.status, str(e))

    def shown(con, rows: list[dict], today) -> list[dict]:
        out = ctx.decorate(con, rows, today)
        for o, r in zip(out, rows):
            o["has_email"] = bool((r.get("applicant_email") or "").strip())
            for k in ("street", "by_topic", "answered_at", "by_email"):
                if k in r:
                    o[k] = r[k]
        return out

    @app.get("/api/real/accidents")
    def listing(request: Request, scope: str = Query("active", pattern="^(active|history)$")):
        ctx.require(request, ctx.ADMINS)
        return ctx.J(ctx.write(lambda con, today: {"today": T.iso(today), "items": A.listing(con, scope)}))

    @app.post("/api/real/accidents")
    def create(request: Request, title: str = Body(...), streets: list[str] = Body(...), date_from: str = Body(...),
               date_to: str = Body(""), note: str = Body("")):
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, "accident": ctx.write(
            lambda con, today: A.create(con, today, int(sess["user_id"]), title, streets, date_from, date_to, note))})

    @app.get("/api/real/accidents/{accident_id}")
    def card(request: Request, accident_id: int):
        """Авария, заявки с её улиц (ждут ответа), уже отвеченные и образец ответа."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            a = A.get(con, accident_id)
            wait = A.candidates(con, a) if a["active"] else []
            sample = wait[0] if wait else {"task_id": 0, "created_at": T.iso(today), "address": "адрес заявителя"}
            return {"today": T.iso(today), "accident": a, "waiting": shown(con, wait, today),
                    "answered": shown(con, A.answered(con, accident_id), today),
                    "reply_sample": A.reply_text(a, sample)[1]}
        return ctx.J(read(run))

    @app.post("/api/real/accidents/{accident_id}/answer")
    def answer(request: Request, accident_id: int, task_ids: list[int] = Body(..., embed=True)):
        """Ответить по выбранным заявкам и закрыть их."""
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, **ctx.write(lambda con, today: A.answer(con, accident_id, task_ids, today, int(sess["user_id"])))})

    @app.post("/api/real/accidents/{accident_id}/close")
    def close(request: Request, accident_id: int, note: str = Body("", embed=True)):
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, "accident": ctx.write(lambda con, today: A.close(con, accident_id, today, int(sess["user_id"]), note))})
