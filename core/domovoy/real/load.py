"""Часть 4 «Нагрузка»: расчёт загрузки инспекторов, сигналы, выезд к 4-му дню.

Спека: docs/specs/04-razdelenie.md, раздел «Часть 4. Нагрузка (Миша)».
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from . import tasks as T


def snapshot_load(con, today: date) -> None:
    """Пишет загрузку каждого инспектора на сегодня в t_load_daily (PK date,user_id)."""
    d = today.isoformat()
    con.execute(text("DELETE FROM t_load_daily WHERE date = :d"), {"d": d})
    rows = []
    for i in T.inspectors(con, today, with_load=True):
        done_week = con.execute(text(
            "SELECT COUNT(*), COALESCE(SUM(COALESCE(points_manual, points)), 0) FROM t_tasks "
            "WHERE assignee_id = :u AND status = 'done' AND done_at >= :a AND done_at <= :d"),
            {"u": i.user_id, "a": iso(today - timedelta(days=7)), "d": iso(today)}).first()
        done_month = con.execute(text(
            "SELECT COUNT(*), COALESCE(SUM(COALESCE(points_manual, points)), 0) FROM t_tasks "
            "WHERE assignee_id = :u AND status = 'done' AND done_at >= :a AND done_at <= :d"),
            {"u": i.user_id, "a": iso(today - timedelta(days=30)), "d": iso(today)}).first()
        rows.append({
            "date": d, "user_id": i.user_id,
            "points_open": i.load, "tasks_open": sum(i.by_class.values()),
            "n_paper": i.by_class.get("paper", 0), "n_simple": i.by_class.get("simple", 0),
            "n_survey": i.by_class.get("survey", 0), "n_heavy": i.by_class.get("heavy", 0),
            "points_done": int(done_week[1] or 0), "tasks_done": int(done_week[0] or 0),
        })
    if rows:
        con.execute(text(
            "INSERT INTO t_load_daily (date, user_id, points_open, tasks_open, n_paper, n_simple, "
            "n_survey, n_heavy, points_done, tasks_done) "
            "VALUES (:date, :user_id, :points_open, :tasks_open, :n_paper, :n_simple, :n_survey, "
            ":n_heavy, :points_done, :tasks_done)"), rows)


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def visit_stats(con, today: date) -> dict:
    """Выезд к 4-му дню: доля выездов в срок и среднее ожидание."""
    rows = con.execute(text(
        "SELECT visit_due, visited_at, due_at FROM t_tasks "
        "WHERE visit_due IS NOT NULL AND status IN ('assigned', 'in_work', 'done')")).mappings().all()
    total = len(rows)
    on_time = 0
    delays = []
    for r in rows:
        vd = T.day(r["visit_due"])
        va = T.day(r["visited_at"])
        if va and vd and va <= vd:
            on_time += 1
        if va and vd:
            delays.append((va - vd).days)
    avg_delay = round(sum(delays) / max(len(delays), 1), 1) if delays else 0.0
    share = round(on_time / max(total, 1) * 100, 1) if total else 0.0
    return {"total": total, "on_time": on_time, "share_pct": share, "avg_delay_days": avg_delay}


def rebalance_candidates(con, today: date) -> list[dict]:
    """Заявки, которые можно перебросить: свежие, не начатые, не закреплённые."""
    rows = con.execute(text(
        "SELECT t.task_id, t.appeal_id, t.address, t.severity, t.points, t.class, t.due_at, "
        "t.assignee_id, u.full_name AS assignee_name, t.promoted_at "
        "FROM t_tasks t LEFT JOIN portal_users u ON u.user_id = t.assignee_id "
        "WHERE t.status IN ('assigned', 'in_work')")).mappings().all()
    out = []
    for r in rows:
        t = dict(r)
        if T.is_pinned(t, today):
            continue
        if t.get("started_at"):
            continue
        out.append({
            "task_id": int(t["task_id"]),
            "appeal_id": int(t["appeal_id"]) if t.get("appeal_id") is not None else None,
            "address": t.get("address") or "Адрес не указан",
            "severity": int(t.get("severity") or 2),
            "points": int(t.get("points") or 0),
            "class": t.get("class"),
            "assignee_id": int(t["assignee_id"]) if t.get("assignee_id") is not None else None,
            "assignee_name": t.get("assignee_name"),
        })
    out.sort(key=lambda x: (-x["severity"], x["task_id"]))
    return out
