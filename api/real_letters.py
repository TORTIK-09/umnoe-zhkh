"""API части 2 «Письма» (спека 4): отправка подготовленных писем, ответы, вкладка «Письма».

ctx — общие средства из api/real_tasks.py. Отметить ответ может только администратор: ответ закрывает
заявку или передаёт её инспектору. Агент, читающий почту, будет вызывать тот же вход letters.incoming.
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import letters as L
from domovoy.real import tasks as T

TO_NAMES = {"municipality": "Муниципалитет", "uk": "Управляющая компания", "applicant": "Заявитель"}


def register(app, ctx) -> None:
    @app.post("/api/real/tasks/letters/reply")
    def reply(request: Request, task_id: int = Body(...), to_kind: str = Body(...), reply: str = Body(...)):
        """Отметить ответ вручную — если письмо не попало в систему."""
        sess = ctx.require(request, ctx.ADMINS)
        t = ctx.write(lambda con, today: T.apply_reply(con, task_id, to_kind, reply, today, "manual", int(sess["user_id"])))
        return ctx.J({"ok": True, "status": t["status"], "status_name": T.STATUS_NAMES.get(t["status"], t["status"])})

    @app.post("/api/real/tasks/letters/incoming")
    def incoming(request: Request, subject: str = Body(""), body: str = Body("")):
        """Вход для почтового агента (и для ручной вставки письма): разобрать ответ и учесть его."""
        sess = ctx.require(request, ctx.ADMINS)
        if len(subject) > 500 or len(body) > 20000:
            raise HTTPException(422, "Письмо слишком длинное")
        return ctx.J({"ok": True, **ctx.write(lambda con, today: L.incoming(con, subject, body, today, "manual", int(sess["user_id"])))})

    @app.get("/api/real/tasks/letters/unparsed")
    def unparsed(request: Request):
        ctx.require(request, ctx.ADMINS)
        return ctx.read(lambda con, today: ctx.J({"items": [dict(r) for r in con.execute(text(
            "SELECT unparsed_id, at, subject, body, source FROM t_unparsed WHERE resolved = 0 ORDER BY unparsed_id DESC LIMIT 200"
        )).mappings()]}))

    @app.post("/api/real/tasks/letters/unparsed/{unparsed_id}/done")
    def unparsed_done(request: Request, unparsed_id: int):
        ctx.require(request, ctx.ADMINS)
        ctx.write(lambda con, today: con.execute(text("UPDATE t_unparsed SET resolved = 1 WHERE unparsed_id = :u"), {"u": unparsed_id}))
        return ctx.J({"ok": True})

    @app.post("/api/real/tasks/letters/send")
    def send(request: Request, limit: int = Body(20, embed=True)):
        """Отправить подготовленные письма через почту портала. Пока пароль почты не задан, письма
        остаются во внутреннем ящике портала и наружу не уходят."""
        ctx.require(request, ctx.ADMINS)
        todo = ctx.read(lambda con, today: L.pending(con, max(1, min(int(limit), 100))))
        sent = []
        for x in todo:                                    # отправка — вне общей блокировки: почта портала пишет сама
            try:
                ctx.send_email(x["to_email"], x["subject"], "Здравствуйте!", x["body"].split("\n\n"), [],
                               kind="task_letter")
                sent.append(int(x["letter_id"]))
            except Exception:                             # noqa: BLE001 — одно неотправленное письмо не должно ронять остальные
                continue
        if sent:
            ctx.write(lambda con, today: L.mark_sent(con, sent, today))
        left = ctx.read(lambda con, today: con.execute(text(
            "SELECT COUNT(*) FROM t_letters WHERE sent_at IS NULL AND to_email IS NOT NULL AND subject IS NOT NULL")).scalar() or 0)
        return ctx.J({"ok": True, "sent": len(sent), "left": int(left)})

    def rows(con, where: str, params: dict, reply: str) -> list[dict]:
        out = []
        for r in con.execute(text(
                "SELECT l.letter_id, l.task_id, l.to_kind, l.sent_at, l.created_at, l.answer_until, l.reply, l.reply_at, "
                "l.reply_source, t.address, t.municipality, t.group_code, t.status FROM t_letters l "
                f"JOIN t_tasks t ON t.task_id = l.task_id WHERE {where} ORDER BY COALESCE(l.reply_at, l.created_at) DESC, "
                "l.letter_id DESC LIMIT 500"), params).mappings():
            if reply and r["reply"] != reply:
                continue
            out.append({
                "letter_id": int(r["letter_id"]), "task_id": int(r["task_id"]),
                "to_kind": r["to_kind"], "to_name": TO_NAMES.get(r["to_kind"], r["to_kind"]),
                "sent_at": r["sent_at"], "created_at": r["created_at"], "answer_until": r["answer_until"],
                "reply": r["reply"], "reply_name": T.REPLY_NAMES.get(r["reply"], r["reply"]), "reply_at": r["reply_at"],
                "reply_by": {"agent": "почтовый агент", "manual": "отметил администратор"}.get(r["reply_source"] or "", ""),
                "address": r["address"] or "Адрес не указан", "municipality": r["municipality"],
                "group_name": T.group_name(r["group_code"]), "status_name": T.STATUS_NAMES.get(r["status"], r["status"]),
            })
        return out

    @app.get("/api/real/tasks/my/letters")
    def my_letters(request: Request, reply: str = Query("")):
        """Вкладка «Письма» инспектора: переписка только по его открытым заявкам."""
        sess = ctx.require(request, ctx.INSPECTOR)
        if reply not in ("", "none", "accepted", "solved", "not_solved"):
            raise HTTPException(422, "Неверный отбор")
        return ctx.read(lambda con, today: ctx.J({"today": T.iso(today), "items": rows(
            con, "t.assignee_id = :u AND t.status IN ('assigned', 'in_work') AND l.to_kind IN ('municipality', 'uk')",
            {"u": int(sess["user_id"])}, reply)}))
