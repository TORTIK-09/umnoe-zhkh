"""API части 2 «Письма» (спека 4): письмо муниципалитету, разбор ответов, вкладка «Письма».

ctx — общие средства из api/real_tasks.py: eng, write_lock, J, require(request, роли), write(fn), read(fn),
today_of(con), decorate(con, rows, today), ADMINS, INSPECTOR, STAFF, send_email, letters_to, demo.
"""
from __future__ import annotations

from fastapi import Body, Query
from sqlalchemy import text

from domovoy.real import tasks as T
from domovoy.real import letters as L


def register(app, ctx) -> None:
    """Маршруты части. Каждый начинается с ctx.require(request, роли)."""

    @app.post("/api/real/tasks/letters/reply")
    def letters_reply(request, task_id: int = Body(...), to_kind: str = Body(...),
                     reply: str = Body(...)):
        """Отметить ответ на письмо (муниципалитет/УК).

        Вызывает apply_reply из tasks.py для изменения состояния заявки.
        """
        sess = ctx.require(request, ("administrator", "admin", "worker"))
        return ctx.write(lambda con, today: (
            T.apply_reply(con, task_id, to_kind, reply, today,
                          actor_id=int(sess["user_id"]), source="manual"),
            today
        ))

    @app.get("/api/real/tasks/my/letters")
    def my_letters(request):
        """Вкладка «Письма» у инспектора: кому писали, когда, что ответили."""
        sess = ctx.require(request, ("worker",))
        uid = int(sess["user_id"])
        return ctx.read(lambda con, today: {
            "ok": True,
            "letters": [
                {
                    "task_id": r["task_id"],
                    "to_kind": r["to_kind"],
                    "reply": r["reply"] or "none",
                    "reply_at": r["reply_at"],
                    "reply_source": r["reply_source"] or "",
                    "address": r["address"],
                    "group_code": r["group_code"],
                }
                for r in con.execute(text(
                    "SELECT t.task_id, l.to_kind, l.reply, l.reply_at, l.reply_source, "
                    "a.address, a.group_code "
                    "FROM t_tasks t "
                    "LEFT JOIN t_letters l ON l.task_id = t.task_id "
                    "LEFT JOIN appeals a ON a.appeal_id = t.appeal_id "
                    "WHERE t.assignee_id = :u AND t.status IN ('assigned', 'in_work') "
                    "AND l.to_kind IS NOT NULL "
                    "ORDER BY l.created_at DESC"),
                    {"u": uid}
                ).mappings().all()
            ]
        })

    @app.get("/api/real/tasks/review/letters")
    def review_letters(request, reply_mun: str = Query(""), reply_uk: str = Query("")):
        """Вкладка «Письма» у администратора: общая переписка."""
        ctx.require(request, ("administrator", "admin"))
        return ctx.read(lambda con, today: {
            "ok": True,
            "letters": [
                {
                    "task_id": r["task_id"],
                    "to_kind": r["to_kind"],
                    "reply": r["reply"] or "none",
                    "reply_at": r["reply_at"],
                    "reply_source": r["reply_source"] or "",
                    "address": r["address"],
                    "group_code": r["group_code"],
                }
                for r in con.execute(text(
                    "SELECT t.task_id, l.to_kind, l.reply, l.reply_at, l.reply_source, "
                    "a.address, a.group_code "
                    "FROM t_tasks t "
                    "LEFT JOIN t_letters l ON l.task_id = t.task_id "
                    "LEFT JOIN appeals a ON a.appeal_id = t.appeal_id "
                    "WHERE t.status = 'review' AND l.to_kind IS NOT NULL "
                    "ORDER BY l.created_at DESC"),
                ).mappings().all()
            ]
        })