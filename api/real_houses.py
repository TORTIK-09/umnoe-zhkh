"""История заявок и решений внутри дома (спека 5, пункт 8б).

GET /api/real/houses/{house_id}/tasks — все заявки по дому, свежие сверху.
Каждая строка: дата, тема, серьёзность, знаки «повторное обращение» /
«повторный выезд», кто решал, сколько дней заняло, исход
(решено / не решено / неизвестно / в работе).
Раскрытие строки: выезды с пояснениями инспектора и приложенные файлы (пункт 11).

Один маршрут на всех: страница дома на сайте, блок «История заявок дома» в карточке заявки и мобильное
приложение (спека 6). Почты и имён заявителей в ответе нет.
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import mean

from fastapi import HTTPException, Request
from sqlalchemy import text

from domovoy.real import tasks as T
from domovoy.real import files as F

OUTCOME_RESOLVED = "resolved"
OUTCOME_NOT_RESOLVED = "not_resolved"
OUTCOME_UNKNOWN = "unknown"
OUTCOME_IN_WORK = "in_work"

STAFF = ("worker", "administrator", "admin")

OUTCOME_NAMES = {
    OUTCOME_RESOLVED: "решено",
    OUTCOME_NOT_RESOLVED: "не решено",
    OUTCOME_UNKNOWN: "неизвестно",
    OUTCOME_IN_WORK: "в работе",
}


def _outcome_of(status: str) -> str:
    if status in T.CLOSED:
        if status in ("resolved_reply", "accepted", "done"):
            return OUTCOME_RESOLVED
        return OUTCOME_NOT_RESOLVED
    if status == "unknown":
        return OUTCOME_UNKNOWN
    if status in T.OPEN:
        return OUTCOME_IN_WORK
    return OUTCOME_IN_WORK


def register(app, eng, write_lock, J, meta: dict, d_max: date) -> None:
    def require(request: Request, roles: tuple[str, ...]) -> dict:
        return app.state.require_user(request, allowed_roles=roles)

    def today_of(con) -> date:
        v = con.execute(text("SELECT value FROM t_settings WHERE key = :k"), {"k": "day_shift"}).scalar()
        return d_max + timedelta(days=int(v or 0) if v is not None else 0)

    def read(fn):
        with eng.connect() as con:
            return fn(con, today_of(con))

    @app.get("/api/real/houses/{house_id}/tasks")
    def house_tasks(request: Request, house_id: int):
        """История заявок по дому: все заявки, свежие сверху, с исходами и итогом."""
        require(request, STAFF)

        def run(con, today):
            T.ensure_schema(con)
            house = con.execute(text(
                "SELECT * FROM houses WHERE house_id = :h"), {"h": house_id}).mappings().first()
            if not house:
                raise HTTPException(404, "Дом не найден")

            rows = [dict(r) for r in con.execute(text(
                "SELECT * FROM t_tasks WHERE house_id = :h ORDER BY created_at DESC, task_id DESC LIMIT 200"),
                {"h": house_id}).mappings()]
            texts = {}
            if rows:
                marks = ", ".join(str(int(r["appeal_id"])) for r in rows)
                texts = {int(r[0]): " ".join((r[1] or "").split()) for r in con.execute(
                    text(f"SELECT appeal_id, text FROM appeals WHERE appeal_id IN ({marks})"))}

            names = {int(r[0]): r[1] for r in con.execute(
                text("SELECT user_id, full_name FROM portal_users"))}

            items = []
            for t in rows:
                item = _task_summary(con, t, today, names)
                body = texts.get(int(t["appeal_id"]), "")
                item["excerpt"] = body[:240] + ("…" if len(body) > 240 else "")
                items.append(item)

            resolved = sum(1 for i in items if i["outcome"] == OUTCOME_RESOLVED)
            not_resolved = sum(1 for i in items if i["outcome"] == OUTCOME_NOT_RESOLVED)
            unknown = sum(1 for i in items if i["outcome"] == OUTCOME_UNKNOWN)
            in_work = sum(1 for i in items if i["outcome"] == OUTCOME_IN_WORK)
            durations = [i["days_spent"] for i in items if i["days_spent"] is not None]
            avg_days = round(mean(durations), 1) if durations else None

            return J({
                "house": {"house_id": house_id, "address": house.get("address"),
                          "district": house.get("district")},
                "house_id": house_id, "address": house.get("address"),
                "open": sum(1 for i in items if i["open"]),
                "today": T.iso(today),
                "total": len(items),
                "counts": {"resolved": resolved, "not_resolved": not_resolved,
                           "unknown": unknown, "in_work": in_work},
                "avg_days": avg_days,
                "items": items,
            })

        return read(run)


def _task_summary(con, t: dict, today: date, names: dict) -> dict:
    status = t["status"]
    created = T.day(t["created_at"])
    closed = T.day(t.get("closed_at") or t.get("done_at"))
    outcome = _outcome_of(status)

    solved_by = None
    if status in T.CLOSED and t.get("assignee_id"):
        solved_by = names.get(int(t["assignee_id"]))

    days_spent = None
    if closed and created:
        days_spent = (closed - created).days
    elif outcome in (OUTCOME_IN_WORK, OUTCOME_UNKNOWN) and created:
        days_spent = (today - created).days

    sev, _ = T.effective_severity(int(t["severity"]), created or today, today)

    # визиты (выезды с пояснениями инспектора)
    visit_names = {**T.VISIT_OUTCOMES, "cancelled": "отменён"}
    visits = [{**dict(v), "outcome_name": visit_names.get(v["outcome"] or "")} for v in con.execute(text(
        "SELECT no, planned_for, arrived_at, outcome, note FROM t_visits WHERE task_id = :t "
        "ORDER BY no"), {"t": int(t["task_id"])}).mappings()]

    # файлы к выездам (пункт 11)
    files = F.list_files(con, int(t["task_id"]))

    return {
        "task_id": int(t["task_id"]),
        "date": t["created_at"][:10] if t.get("created_at") else None,
        "theme": T.group_name(t.get("group_code")),
        "severity": sev,
        "severity_name": T.SEVERITY_NAMES.get(sev, str(sev)),
        "repeat_appeal": bool(t.get("returned")),
        "repeat_visit": int(t.get("visit_no") or 0) > 1,
        "solved_by": solved_by,
        "days_spent": days_spent,
        "outcome": outcome,
        "outcome_name": OUTCOME_NAMES[outcome],
        "status": status,
        "status_name": T.STATUS_NAMES.get(status, status),
        "open": status in ("review",) + T.OPEN,
        "created_at": t.get("created_at"),
        "group_name": T.group_name(t.get("group_code")),
        "assignee": names.get(int(t["assignee_id"])) if t.get("assignee_id") else None,
        "closed_at": t.get("done_at") or t.get("closed_at"),
        "result": t.get("result"),
        "result_text": t.get("result_text"),
        "close_reason": t.get("close_reason"),
        "visits": visits,
        "files": [{"file_id": f["file_id"], "name": f["name"], "mime": f["mime"],
                   "size": f["size"], "uploaded_at": f["uploaded_at"]} for f in files],
    }
