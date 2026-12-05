"""API нейросеть-фильтр (спека 5, пункт 3): проверки, вкладка «Проверка», решения."""
from __future__ import annotations

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import checks as C
from domovoy.real import tasks as T


def register(app, ctx) -> None:
    @app.get("/api/real/tasks/{task_id}/checks")
    def task_checks(request: Request, task_id: int):
        """Все проверки по заявке."""
        sess = ctx.require(request, ctx.STAFF)

        def run(con, today):
            t = T.task_row(con, task_id)
            if not t or (sess["role"] not in ctx.ADMINS and int(t["assignee_id"] or 0) != int(sess["user_id"])):
                raise HTTPException(404, "Заявка не найдена")
            items = C.get_checks(con, task_id)
            return {"items": items}
        return ctx.read(run)

    @app.get("/api/real/checks/summary")
    def checks_summary(request: Request, limit: int = Query(200, ge=1, le=1000)):
        """Сводка расхождений для вкладки «Проверка» (администратор)."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            items = C.get_checks_summary(con)
            stats = C.check_stats(con)
            return {"items": items, "stats": stats}
        return ctx.read(run)

    @app.post("/api/real/checks/{check_id}/decide")
    def decide_check(request: Request, check_id: int, decision: str = Body(..., embed=True)):
        """Администратор решил: 'Прав алгоритм' (algo) или 'Права нейросеть' (ai)."""
        sess = ctx.require(request, ctx.ADMINS)

        def run(con, today):
            if decision not in ("algo", "ai"):
                raise HTTPException(422, "decision: algo или ai")
            res = C.decide_check(con, check_id, decision, int(sess["user_id"]), today)
            return {"ok": True, "check": res}
        return ctx.write(run)

    @app.get("/api/real/checks/stats")
    def checks_stats(request: Request):
        """Статистика: как часто была права нейросеть по каждому пункту."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            return {"stats": C.check_stats(con)}
        return ctx.read(run)