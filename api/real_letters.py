"""API части 2 «Письма» (спека 4) + спека 5 пункт 4: отправка подготовленных писем, ответы, вкладка «Письма», шаблон сообщения в карточке.

ctx — общие средства из api/real_tasks.py. Отметить ответ может только администратор: ответ закрывает
заявку или передаёт её инспектору. Агент, читающий почту, будет вызывать тот же вход letters.incoming.
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Request, Query
from sqlalchemy import text

from domovoy.real import letters as L
from domovoy.real import tasks as T

def register(app, ctx) -> None:
    @app.get("/api/real/tasks/{task_id}/letter-template")
    def letter_template(request: Request, task_id: int, to: str = Query("municipality")):
        """Шаблон сообщения для карточки заявки (пункт 4 спеки 5).
        Пока заявка «На рассмотрении» — выдаёт готовый текст для УК или муниципалитета.
        to: 'municipality' или 'uk'
        """
        sess = ctx.require(request, ctx.STAFF)

        def run(con, today):
            t = T.task_row(con, task_id)
            if not t or (sess["role"] not in ctx.ADMINS and int(t["assignee_id"] or 0) != int(sess["user_id"])):
                raise HTTPException(404, "Заявка не найдена")
            if t["status"] != "review":
                raise HTTPException(409, "Шаблон доступен только для заявок на рассмотрении")
            if to not in ("municipality", "uk"):
                raise HTTPException(422, "to: municipality или uk")

            txt = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(t["appeal_id"])}).scalar() or ""
            subject, body = L.compose_template(t, txt, to)
            return {"subject": subject, "body": body, "to_kind": to}

        return ctx.read(run)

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
