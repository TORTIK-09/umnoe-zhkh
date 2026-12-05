"""API помощника: вопрос человека → ответ цифрами из системы и ссылки на разделы.

Доступен каждому вошедшему, включая жителя: ответ собирается только из того, что этой роли и так видно.
Вопросы не сохраняются и никуда не отправляются. Расчёт — в core/domovoy/real/assistant.py.
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Request

from domovoy.real import assistant as AS

ROLES = ("user", "worker", "administrator", "admin")
PER_MINUTE = 40


def register(app, ctx) -> None:
    from api.portal import RateLimiter                               # noqa: PLC0415
    limiter = RateLimiter()

    @app.post("/api/real/assistant/ask")
    def ask(request: Request, question: str = Body(""), path: str = Body("")):
        sess = ctx.require(request, ROLES)
        if len(question) > 500 or len(path) > 200:
            raise HTTPException(422, "Вопрос слишком длинный — напишите короче")
        who = f"assistant:{sess['user_id']}"
        if not limiter.allowed(who, PER_MINUTE, 60):
            raise HTTPException(429, "Слишком много вопросов подряд. Подождите минуту")
        limiter.hit(who, PER_MINUTE, 60)
        return ctx.J({"ok": True, **ctx.read(lambda con, today: AS.ask(
            con, sess["role"], int(sess["user_id"]), today, question, path))})
