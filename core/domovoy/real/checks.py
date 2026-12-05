"""Нейросеть-фильтр (спека 5, пункт 3): нейросеть перепроверяет правила и поднимает флажок, когда не согласна.

Нейросеть ничего не решает и ничего не меняет — решает человек. Служба нейросети умеет одно: назвать тему
обращения (docs/ai-service.md), поэтому сделан контрольный пункт «Заявка пришла»: тема по правилам ↔ тема по
нейросети, и следом «по теме / не по теме». Остальные пункты спеки (шум, адрес, смысл ответа, итог инспектора,
колонки файла) требуют от службы разбора текста, которого у неё нет: в POINTS они названы, проверок по ним нет.

Нейросеть выключена или не отвечает — проверка пропускается, работа не останавливается.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import text

from . import tasks as T

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS t_checks (check_id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, point TEXT NOT NULL, "
    "algo_value TEXT, ai_value TEXT, confidence REAL, note TEXT, differs INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, "
    "decided TEXT, decided_by INTEGER, decided_at TEXT)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_checks_task_point ON t_checks(task_id, point)",
)
POINTS = {
    "intake": "Заявка пришла: тема", "noise": "Шум", "address": "Адрес", "reply": "Ответ УК / муниципалитета",
    "resolve": "Итог инспектора", "import": "Загрузка файла",
}
WORKING = ("intake",)
MIN_SCORE = 0.6          # ниже — нейросеть сама не уверена, флажок не поднимаем
BATCH = 32
DECISIONS = {"algo": "Прав алгоритм", "ai": "Права нейросеть"}


def ensure_schema(con) -> None:
    for stmt in SCHEMA:
        con.execute(text(stmt))


def todo(con, limit: int = BATCH) -> list[dict]:
    """Заявки «На рассмотрении», которые нейросеть ещё не смотрела."""
    return [dict(r) for r in con.execute(text(
        "SELECT t.task_id, t.group_code, t.out_of_scope, a.text FROM t_tasks t JOIN appeals a ON a.appeal_id = t.appeal_id "
        "WHERE t.status = 'review' AND NOT EXISTS (SELECT 1 FROM t_checks c WHERE c.task_id = t.task_id AND c.point = 'intake') "
        "AND LENGTH(COALESCE(a.text, '')) >= 10 ORDER BY t.task_id DESC LIMIT :n"), {"n": int(limit)}).mappings()]


def compare(task: dict, label: str, score: float | None) -> dict:
    """Тема по правилам ↔ тема по нейросети. Расхождение — только когда нейросеть уверена."""
    r = T.rules()
    ai_group = r["demo_groups"].get(label or "", "other")
    algo_group = task.get("group_code") or "other"
    sure = score is not None and score >= MIN_SCORE
    differs = bool(sure and ai_group != algo_group and "other" not in (ai_group, algo_group))
    note = None
    if differs:
        ours, theirs = T.group_name(algo_group), T.group_name(ai_group)
        note = f"Правила: «{ours}». Нейросеть: «{theirs}» (уверенность {round(score * 100)}%)."
        was_out, now_out = bool(task.get("out_of_scope")), ai_group in r["out_of_scope"]
        if was_out != now_out:
            note += " По теме нейросети заявка " + ("не по нашей части." if now_out else "по нашей части.")
    return {"algo_value": T.group_name(algo_group), "ai_value": T.group_name(ai_group), "confidence": score,
            "differs": int(differs), "note": note}


def save(con, task_id: int, point: str, res: dict, today: date) -> None:
    con.execute(text(
        "INSERT OR IGNORE INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, differs, created_at) "
        "VALUES (:t, :p, :a, :ai, :c, :n, :d, :at)"),
        {"t": int(task_id), "p": point, "a": res["algo_value"], "ai": res["ai_value"], "c": res["confidence"],
         "n": res["note"], "d": int(res["differs"]), "at": T.iso(today)})


def run_intake(con, today: date, classify, limit: int = BATCH) -> dict:
    """Один проход: classify(тексты) → [{label, score}]. Сбой нейросети поднимается наверх — вызывающий его гасит."""
    rows = todo(con, limit)
    if not rows:
        return {"checked": 0, "flags": 0}
    answers = classify([r["text"] for r in rows])
    flags = 0
    for r, a in zip(rows, answers):
        res = compare(r, a.get("label") or "", a.get("score"))
        save(con, r["task_id"], "intake", res, today)
        flags += res["differs"]
    return {"checked": len(rows), "flags": flags}


def open_flags(con) -> dict[int, str]:
    """Заявки с нерешённым расхождением: номер → что именно не сошлось."""
    return {int(r[0]): r[1] for r in con.execute(text(
        "SELECT task_id, note FROM t_checks WHERE differs = 1 AND decided IS NULL"))}


def listing(con, scope: str = "open", limit: int = 200) -> list[dict]:
    where = "c.decided IS NULL" if scope == "open" else "c.decided IS NOT NULL"
    return [{**dict(r), "point_name": POINTS.get(r["point"], r["point"]), "decided_name": DECISIONS.get(r["decided"] or "")}
            for r in con.execute(text(
                f"SELECT c.*, t.address, t.status, t.municipality, u.full_name AS decided_by_name FROM t_checks c "
                f"JOIN t_tasks t ON t.task_id = c.task_id LEFT JOIN portal_users u ON u.user_id = c.decided_by "
                f"WHERE c.differs = 1 AND {where} ORDER BY c.check_id DESC LIMIT :n"), {"n": int(limit)}).mappings()]


def decide(con, check_id: int, decision: str, actor_id: int, today: date) -> dict:
    """Администратор решил, кто прав. Само ничего не меняется: решение только записывается."""
    if decision not in DECISIONS:
        raise T.TaskError("Решение — algo или ai", 422)
    row = con.execute(text("SELECT * FROM t_checks WHERE check_id = :c"), {"c": int(check_id)}).mappings().first()
    if not row or not row["differs"]:
        raise T.TaskError("Проверка не найдена", 404)
    if row["decided"]:
        raise T.TaskError("По этой проверке решение уже принято", 409)
    con.execute(text("UPDATE t_checks SET decided = :d, decided_by = :u, decided_at = :at WHERE check_id = :c"),
                {"d": decision, "u": actor_id, "at": datetime.now().isoformat(timespec="seconds"), "c": int(check_id)})
    T.log_event(con, int(row["task_id"]), "check_decided", actor_id, "manual",
                f"{DECISIONS[decision].lower()} — {row['note'] or ''}".strip(" —"), today=today)
    return {"check_id": int(check_id), "decided": decision}


def stats(con) -> dict:
    """Как часто была права нейросеть — по каждому контрольному пункту."""
    by = {r["point"]: dict(r) for r in con.execute(text(
        "SELECT point, COUNT(*) AS checked, SUM(differs) AS flags, "
        "SUM(CASE WHEN decided = 'ai' THEN 1 ELSE 0 END) AS ai_right, "
        "SUM(CASE WHEN decided = 'algo' THEN 1 ELSE 0 END) AS algo_right FROM t_checks GROUP BY point")).mappings()}
    out = []
    for code, name in POINTS.items():
        s = by.get(code, {})
        out.append({"point": code, "name": name, "working": code in WORKING, "checked": int(s.get("checked") or 0),
                    "flags": int(s.get("flags") or 0), "ai_right": int(s.get("ai_right") or 0),
                    "algo_right": int(s.get("algo_right") or 0)})
    return {"points": out, "waiting": int(con.execute(text(
        "SELECT COUNT(*) FROM t_tasks t WHERE t.status = 'review' AND NOT EXISTS "
        "(SELECT 1 FROM t_checks c WHERE c.task_id = t.task_id AND c.point = 'intake')")).scalar() or 0)}
