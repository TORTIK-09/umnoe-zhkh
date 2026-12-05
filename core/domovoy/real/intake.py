"""Единый приём обращения (спека 5, пункт 12): приведение полей, проверки, защита от дублей, создание заявки.
Используется и для загрузки файлов (пункт 9б), и для API интеграций, и для портала.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import text

from . import tasks as T

# ──────────────────────────────────────────────────────────────────────
# Схема таблицы для интеграций
# ──────────────────────────────────────────────────────────────────────

INTAKE_SCHEMA = """
CREATE TABLE IF NOT EXISTS t_intake_sources (
    source_id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,          -- 'api', 'pos', 'gis', 'onf', 'delo', ...
    name TEXT NOT NULL,                 -- название источника
    channel TEXT NOT NULL,              -- 'api', 'email', 'webhook', ...
    api_key TEXT,                       -- ключ для авторизации
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tis_code ON t_intake_sources(code);
"""

API_SCHEMA = """
CREATE TABLE IF NOT EXISTS t_intake_appeals (
    intake_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    their_number TEXT,                  -- номер в их системе
    appeal_id INTEGER,                  -- наш appeal_id (после создания)
    task_id INTEGER,                    -- наш task_id (после создания)
    payload TEXT NOT NULL,              -- исходный JSON
    status TEXT NOT NULL DEFAULT 'pending',  -- 'pending' | 'created' | 'duplicate' | 'error'
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tia_source ON t_intake_appeals(source_id);
CREATE INDEX IF NOT EXISTS ix_tia_their ON t_intake_appeals(source_id, their_number);
"""


def ensure_intake_schema(con) -> None:
    for schema in (INTAKE_SCHEMA, API_SCHEMA):
        for stmt in schema.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                con.execute(text(stmt))


# ──────────────────────────────────────────────────────────────────────
# Приём обращения: accept()
# ──────────────────────────────────────────────────────────────────────

REQUIRED_FIELDS = ("text", "address")


def accept(con, a: dict, today: date) -> dict:
    """
    Создаёт заявку из обращения. Использует ту же логику, что и portal → sync().
    a должен содержать: appeal_id, house_id, municipality, address, group_code, channel, text, day, district
    Возвращает созданную заявку (task_row).
    """
    # Проверка обязательных полей
    for f in REQUIRED_FIELDS:
        if not a.get(f):
            raise ValueError(f"Обязательное поле отсутствует: {f}")

    appeal_id = int(a["appeal_id"])

    # Проверка на дубль по appeal_id (уже есть заявка из этого обращения)
    existing = con.execute(text("SELECT task_id FROM t_tasks WHERE appeal_id = :a"), {"a": appeal_id}).first()
    if existing:
        raise ValueError(f"Заявка из обращения {appeal_id} уже существует (task_id={existing[0]})")

    # Оценка серьёзности и баллов через ту же функцию grade
    description = a.get("text") or ""
    # repeated и returned определяются выше, здесь по умолчанию False
    g = T.grade(description, a.get("group_code") or "other", repeated=False, many_voices=False)

    # out_of_scope: не по теме
    from .redirect import matches_keywords
    oos = int(a.get("group_code") in T.rules()["out_of_scope"] or (g.severity < 4 and matches_keywords(description)))

    # returned: повторное обращение (проверяется в sync через _recent_closed)
    returned = int(a.get("returned", 0))

    # Создаём заявку
    created = T.day(a.get("day"))
    sev = g.severity
    # severity может быть скорректирована для returned
    if returned and sev < 4:
        sev = min(5, sev + 1)

    t = {
        "appeal_id": appeal_id,
        "house_id": a.get("house_id"),
        "municipality": a.get("municipality"),
        "address": a.get("address"),
        "group_code": a.get("group_code") or "other",
        "channel": a.get("channel") or "import",
        "status": "review",
        "severity": sev,
        "severity_evidence": g.evidence,
        "norm_key": g.norm_key,
        "points": g.points,
        "class": g.cls,
        "out_of_scope": oos,
        "returned": returned,
        "self_answer": 0,
        "created_at": T.iso(created),
        "answer_until": T.iso(T.add_workdays(created, T.ANSWER_DAYS)),
        "due_at": T.iso(created + T.timedelta(days=T.DUE_DAYS)),
        "district": a.get("district"),
        "redirect_until": T.iso(created + T.timedelta(days=T.REDIRECT_DAYS)) if oos else None,
        "promoted_at": None, "due_at": None, "visit_due": None, "visited_at": None,
        "assignee_id": None, "assigned_at": None, "started_at": None, "done_at": None, "closed_at": None,
        "result": None, "result_text": None, "withdrawn_by": None, "close_reason": None,
        "applicant_email": None, "visit_planned": None, "visit_no": 0, "arrived_at": None,
    }

    # Вставляем задачу
    INSERT_TASK = (
        "INSERT INTO t_tasks (appeal_id, house_id, municipality, address, group_code, channel, status, severity, "
        "severity_evidence, norm_key, points, class, out_of_scope, returned, self_answer, created_at, answer_until, "
        "redirect_until, promoted_at, due_at, visit_due, visited_at, assignee_id, assigned_at, started_at, done_at, "
        "closed_at, result, result_text, withdrawn_by, close_reason, applicant_email, district, visit_planned, visit_no, "
        "arrived_at) VALUES (:appeal_id, :house_id, :municipality, :address, :group_code, :channel, :status, :severity, "
        ":severity_evidence, :norm_key, :points, :class, :out_of_scope, :returned, :self_answer, :created_at, :answer_until, "
        ":redirect_until, :promoted_at, :due_at, :visit_due, :visited_at, :assignee_id, :assigned_at, :started_at, :done_at, "
        ":closed_at, :result, :result_text, :withdrawn_by, :close_reason, :applicant_email, :district, :visit_planned, :visit_no, :arrived_at)"
    )

    res = con.execute(text(INSERT_TASK), t)
    task_id = int(res.lastrowid)

    # Лог события
    T.log_event(con, task_id, "created", today=today)

    # Если не out_of_scope — очередь писем (будут отправлены через on_task_created в tasks.py)
    # Здесь не вызываем on_created, так как это делается в sync() или API интеграций

    return T.task_row(con, task_id)


def register_source(con, code: str, name: str, channel: str, api_key: str | None = None, enabled: bool = True) -> int:
    """Регистрирует источник интеграции."""
    res = con.execute(text("""
        INSERT INTO t_intake_sources (code, name, channel, api_key, enabled, created_at)
        VALUES (:c, :n, :ch, :k, :e, datetime('now'))
        ON CONFLICT(code) DO UPDATE SET name=excluded.name, channel=excluded.channel, api_key=excluded.api_key, enabled=excluded.enabled
    """), {"c": code, "n": name, "ch": channel, "k": api_key, "e": int(enabled)})
    return int(res.lastrowid)


def list_sources(con) -> list[dict]:
    return [dict(r) for r in con.execute(text("SELECT * FROM t_intake_sources ORDER BY source_id")).mappings()]


def log_appeal(con, source_id: int, their_number: str | None, payload: dict, status: str = "pending", error: str | None = None) -> int:
    """Логирует входящее обращение от внешней системы."""
    import json
    res = con.execute(text("""
        INSERT INTO t_intake_appeals (source_id, their_number, payload, status, error, created_at)
        VALUES (:s, :tn, :p, :st, :e, datetime('now'))
    """), {"s": source_id, "tn": their_number, "p": json.dumps(payload, ensure_ascii=False), "st": status, "e": error})
    return int(res.lastrowid)


def update_appeal_status(con, intake_id: int, status: str, appeal_id: int | None = None, task_id: int | None = None, error: str | None = None) -> None:
    """Обновляет статус обработки обращения."""
    sets = ["status = :st"]
    params = {"st": status, "id": intake_id}
    if appeal_id is not None:
        sets.append("appeal_id = :ai")
        params["ai"] = appeal_id
    if task_id is not None:
        sets.append("task_id = :ti")
        params["ti"] = task_id
    if error is not None:
        sets.append("error = :e")
        params["e"] = error
    con.execute(text(f"UPDATE t_intake_appeals SET {', '.join(sets)} WHERE intake_id = :id"), params)