"""API части 4 «Нагрузка» (спека 4): загрузка инспекторов, история, сигналы, переброс, отсутствие, сцена показа.

Всё — только администратору: здесь видны чужие заявки и комментарии «не успеваю».
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import load as LD
from domovoy.real import tasks as T


def register(app, ctx) -> None:
    def names(con) -> dict:
        return {int(r[0]): r[1] for r in con.execute(text("SELECT user_id, full_name FROM portal_users"))}

    def with_owner(con, rows: list[dict], today) -> list[dict]:
        who = names(con)
        out = ctx.decorate(con, rows, today)
        for o, r in zip(out, rows):
            o["assignee_id"] = int(r["assignee_id"]) if r.get("assignee_id") else None
            o["assignee"] = who.get(o["assignee_id"]) if o["assignee_id"] else None
            o["movable"] = LD.movable(r, today)
            o["pinned"] = T.is_pinned(r, today)
        return out

    @app.get("/api/real/tasks/load")
    def load(request: Request, history_days: int = Query(30, ge=7, le=90)):
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            if ctx.setting(con, "last_snapshot") != T.iso(today):           # снимок — раз в день
                LD.snapshot(con, today)
                ctx.put_setting(con, "last_snapshot", T.iso(today))
            sig = LD.signals(con, today)
            return ctx.J({
                "today": T.iso(today), "demo": ctx.demo, "inspectors": LD.overview(con, today),
                "signals": {k: with_owner(con, sig[k], today) for k in ("unknown", "cant", "burning", "overdue")},
                "signal_counts": sig["counts"], "visits": LD.visits(con, today),
                "history": LD.history(con, today, history_days), "gap_limit": LD.REBALANCE_GAP,
            })
        return ctx.write(run)

    @app.get("/api/real/tasks/load/inspector/{user_id}")
    def inspector_tasks(request: Request, user_id: int):
        """Открытые заявки инспектора — чтобы выбрать, какие перенести."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            rows = [dict(r) for r in con.execute(text(
                "SELECT * FROM t_tasks WHERE assignee_id = :u AND status IN ('assigned', 'in_work', 'unknown') ORDER BY due_at, task_id"),
                {"u": user_id}).mappings()]
            return ctx.J({"items": with_owner(con, rows, today)})
        return ctx.read(run)

    @app.post("/api/real/tasks/reassign")
    def reassign(request: Request, ids: list[int] = Body(...), to: int | None = Body(None), reason: str = Body("")):
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, **ctx.write(lambda con, today: LD.reassign(con, ids, to, reason, today, int(sess["user_id"])))})

    @app.post("/api/real/tasks/rebalance")
    def rebalance(request: Request, dry_run: bool = Body(False, embed=True)):
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, "dry_run": dry_run,
                      **ctx.write(lambda con, today: LD.rebalance(con, today, int(sess["user_id"]), dry_run=dry_run))})

    @app.post("/api/real/inspectors/{user_id}")
    def inspector(request: Request, user_id: int, capacity: int | None = Body(None), absent: bool | None = Body(None),
                  districts: list[str] | None = Body(None)):
        sess = ctx.require(request, ctx.ADMINS)
        if capacity is None and absent is None and districts is None:
            raise HTTPException(422, "Укажите норму, отметку отсутствия или районы")
        return ctx.J({"ok": True, **ctx.write(
            lambda con, today: LD.set_inspector(con, user_id, today, int(sess["user_id"]), capacity, absent, districts))})

    @app.post("/api/real/inspectors/{user_id}/absence")
    def absence(request: Request, user_id: int, kind: str = Body(...), date_until: str = Body(...), date_from: str = Body(""),
                reason: str = Body(""), dry_run: bool = Body(False)):
        """Отсутствие по уважительной причине или больничный: срок и причина. dry_run — показать, что произойдёт."""
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, "dry_run": dry_run, **ctx.write(lambda con, today: LD.set_absence(
            con, user_id, today, int(sess["user_id"]), kind, date_from, date_until, reason, dry_run=dry_run))})

    @app.post("/api/real/tasks/demo/flood")
    def flood(request: Request, n: int = Body(5000, embed=True)):
        """Только для показа и только главному админу: «утром пришло n заявок»."""
        ctx.require(request, ("admin",))
        if not ctx.demo:
            raise HTTPException(403, "Доступно только в режиме показа")
        if not 1 <= int(n) <= 5000:
            raise HTTPException(422, "Число заявок — от 1 до 5000")
        res = ctx.write(lambda con, today: LD.flood(con, today, int(n)))
        if not res["created"]:
            raise HTTPException(409, "Прошлых обращений для этой сцены не осталось")
        return ctx.J({"ok": True, **res})
