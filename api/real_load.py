"""API части 4 «Нагрузка» (спека 4): загрузка инспекторов, история, сигналы, переброс, отсутствие.

Маршруты: роли ADMINS и STAFF. ctx — общие средства из api/real_tasks.py:
eng, write_lock, J, require(request, роли), write(fn), read(fn), today_of(con),
ADMINS, STAFF, demo, ensure_ready().
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import tasks as T
from domovoy.real import load as L

CLASS_NAMES = {"paper": "ответ и бумаги", "simple": "запрос и контроль",
               "survey": "выезд и предписание", "heavy": "большое обследование"}


def register(app, ctx) -> None:
    """Маршруты части. Каждый начинается с ctx.require(request, роли)."""

    def require_admin(request: Request) -> dict:
        return ctx.require(request, ctx.ADMINS)

    def require_staff(request: Request) -> dict:
        return ctx.require(request, ctx.STAFF)

    # ------------------------------------------------------------- загрузка на сегодня

    @app.get("/api/real/load/inspectors")
    def load_inspectors(request: Request):
        require_staff(request)

        def run(con, today):
            L.snapshot_load(con, today)
            data = T.load_of(con, today)
            return ctx.J({"today": T.iso(today), "inspectors": data})

        return ctx.read(run)

    # ------------------------------------------------------------- история загрузки

    @app.get("/api/real/load/history")
    def load_history(request: Request, days: int = Query(7, ge=1, le=90)):
        require_staff(request)

        def run(con, today):
            d0 = today - timedelta(days=days - 1)
            rows = con.execute(text(
                "SELECT date, user_id, points_open, tasks_open, n_paper, n_simple, n_survey, n_heavy, "
                "points_done, tasks_done FROM t_load_daily "
                "WHERE date >= :a AND date <= :d ORDER BY date DESC, user_id"),
                {"a": T.iso(d0), "d": T.iso(today)}).mappings().all()
            return ctx.J({
                "today": T.iso(today), "days": days,
                "rows": [dict(r) for r in rows],
            })

        return ctx.read(run)

    # ------------------------------------------------------------- статистика выезда к 4-му дню

    @app.get("/api/real/load/visit-stats")
    def load_visit_stats(request: Request):
        require_staff(request)

        def run(con, today):
            return ctx.J(L.visit_stats(con, today))

        return ctx.read(run)

    # ------------------------------------------------------------- сигналы

    def _signal_kind(t: dict, today, insp_by_user: dict) -> list[dict]:
        """Список сигналов для одной заявки."""
        out = []
        due = T.day(t.get("due_at"))
        if due:
            left = (due - today).days
            if left < 0:
                out.append({"kind": "overdue", "text": f"Срок истёк {-left} дн. назад"})
            elif left <= 2:
                out.append({"kind": "burning", "text": f"До срока {left} дн."})
        if t.get("cant_comment"):
            out.append({"kind": "cant", "text": str(t["cant_comment"])})
        vd = T.day(t.get("visit_due"))
        if vd and not t.get("visited_at") and today > vd:
            out.append({"kind": "visit_late", "text": f"Выезд просрочен на {(today - vd).days} дн."})
        uid = t.get("assignee_id")
        if uid is not None:
            i = insp_by_user.get(int(uid))
            if i and i.load > i.capacity:
                out.append({"kind": "overload",
                            "text": f"Перегруз: {i.load} баллов против нормы {i.capacity}"})
        return out

    @app.get("/api/real/load/signals")
    def load_signals(request: Request):
        require_staff(request)

        def run(con, today):
            insp = T.inspectors(con, today, with_load=True)
            insp_by_user = {i.user_id: i for i in insp}
            rows = con.execute(text(
                "SELECT t.task_id, t.appeal_id, t.house_id, t.address, t.severity, t.norm_key, "
                "t.points, t.class, t.days_left, t.assignee_id, t.cant_comment, "
                "t.visit_due, t.visited_at, t.due_at, u.full_name AS assignee_name "
                "FROM t_tasks t LEFT JOIN portal_users u ON u.user_id = t.assignee_id "
                "WHERE t.status IN ('assigned', 'in_work')")).mappings().all()
            signals = []
            for r in rows:
                t = dict(r)
                sigs = _signal_kind(t, today, insp_by_user)
                if not sigs:
                    continue
                due = T.day(t.get("due_at"))
                days_left = (due - today).days if due else None
                signals.append({
                    "task_id": int(t["task_id"]),
                    "appeal_id": int(t["appeal_id"]) if t.get("appeal_id") is not None else None,
                    "address": t.get("address") or "Адрес не указан",
                    "severity": int(t.get("severity") or 2),
                    "severity_name": T.SEVERITY_NAMES.get(int(t.get("severity") or 2), "обычная"),
                    "class": t.get("class"),
                    "class_name": CLASS_NAMES.get(t.get("class"), ""),
                    "points": int(t.get("points") or 0),
                    "days_left": days_left,
                    "assignee_id": int(t["assignee_id"]) if t.get("assignee_id") is not None else None,
                    "assignee": t.get("assignee_name"),
                    "signals": sigs,
                })
            signals.sort(key=lambda s: (-s["severity"], s["task_id"]))
            return ctx.J({"today": T.iso(today), "signals": signals})

        return ctx.read(run)

    # ------------------------------------------------------------- кандидаты на переброс

    @app.get("/api/real/load/rebalance-candidates")
    def load_rebalance_candidates(request: Request):
        require_staff(request)

        def run(con, today):
            return ctx.J({"candidates": L.rebalance_candidates(con, today)})

        return ctx.read(run)

    # ------------------------------------------------------------- переброс заявок

    @app.post("/api/real/load/rebalance")
    def load_rebalance(request: Request,
                       ids: list[int] = Body(...),
                       to_user_id: int = Body(...),
                       reason: str = Body("")):
        sess = require_admin(request)
        actor = int(sess["user_id"])
        want = []
        for i in (ids or []):
            try:
                want.append(int(i))
            except (TypeError, ValueError):
                raise HTTPException(422, "Неверный список заявок")
        if not want:
            raise HTTPException(422, "Отметьте хотя бы одну заявку")
        if len(want) > 1000:
            raise HTTPException(422, "Слишком много заявок за один раз")
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise HTTPException(422, "Напишите причину переноса")

        def run(con, today):
            to = con.execute(text(
                "SELECT user_id, absent FROM t_inspectors WHERE user_id = :u"), {"u": to_user_id}).mappings().first()
            if not to:
                raise HTTPException(404, "Целевой инспектор не найден")
            if bool(to["absent"]):
                raise HTTPException(409, "Целевой инспектор отмечен как отсутствующий")
            moved = 0
            for tid in want:
                t = T.task_row(con, tid)
                if not t or t["status"] not in T.OPEN:
                    continue
                if T.is_pinned(t, today):
                    continue
                if t.get("started_at"):
                    continue
                con.execute(text(
                    "UPDATE t_tasks SET assignee_id = :u, assigned_at = :d WHERE task_id = :t"),
                    {"u": to_user_id, "d": T.iso(today), "t": tid})
                T.log_event(con, tid, "moved", actor, "manual", reason,
                            from_user=t.get("assignee_id"), to_user=to_user_id, today=today)
                moved += 1
            return {"ok": True, "moved": moved, "to_user_id": to_user_id}

        return ctx.write(run)

    # ------------------------------------------------------------- отсутствие инспектора

    @app.post("/api/real/load/absent")
    def load_absent(request: Request,
                    user_id: int = Body(...),
                    absent: bool = Body(...),
                    reason: str = Body("")):
        sess = require_admin(request)
        actor = int(sess["user_id"])
        reason = (reason or "").strip()
        if len(reason) < 3:
            raise HTTPException(422, "Напишите причину")

        def run(con, today):
            me = con.execute(text(
                "SELECT user_id FROM portal_users WHERE user_id = :u AND role = 'worker' AND active = 1"),
                {"u": user_id}).mappings().first()
            if not me:
                raise HTTPException(404, "Инспектор не найден")
            con.execute(text(
                "INSERT INTO t_inspectors (user_id, capacity, absent) VALUES (:u, :cap, :a) "
                "ON CONFLICT(user_id) DO UPDATE SET absent = excluded.absent"),
                {"u": user_id, "cap": T.CAPACITY, "a": 1 if absent else 0})
            moved = 0
            if absent:
                rows = con.execute(text(
                    "SELECT task_id FROM t_tasks WHERE assignee_id = :u AND status IN ('assigned', 'in_work')"),
                    {"u": user_id}).mappings().all()
                ids_abs = [int(r["task_id"]) for r in rows]
                if ids_abs:
                    insp = [i for i in T.inspectors(con, today)
                            if i.user_id != user_id and not i.absent]
                    if insp:
                        to = insp[0].user_id
                        for tid in ids_abs:
                            t = T.task_row(con, tid)
                            if not t or t["status"] not in T.OPEN or T.is_pinned(t, today):
                                continue
                            con.execute(text(
                                "UPDATE t_tasks SET assignee_id = :u, assigned_at = :d WHERE task_id = :t"),
                                {"u": to, "d": T.iso(today), "t": tid})
                            T.log_event(con, tid, "moved", actor, "manual",
                                        f"инспектор отсутствует: {reason}",
                                        from_user=user_id, to_user=to, today=today)
                            moved += 1
            return {"ok": True, "absent": bool(absent), "user_id": user_id, "moved": moved}

        return ctx.write(run)

    # ------------------------------------------------------------- демо 5000 заявок

    @app.post("/api/real/load/demo/5000")
    def load_demo_5000(request: Request):
        require_admin(request)
        if not ctx.demo:
            raise HTTPException(403, "Доступно только в режиме показа")

        def run(con, today):
            T.ensure_schema(con)
            apps = T.source_appeals(con, today - timedelta(days=T.WINDOW_DAYS), today)
            if not apps:
                return {"ok": False, "created": 0, "total": 0}
            taken = apps[:5000]
            n = 0
            for a in taken:
                t = {**T.TASK_DEFAULTS, **T.new_task(a)}
                t["task_id"] = int(con.execute(text(T.INSERT_TASK), t).lastrowid)
                T.log_event(con, t["task_id"], "created", today=today)
                n += 1
            T.tick(con, today)
            return {"ok": True, "created": n, "total": n}

        return ctx.write(run)
