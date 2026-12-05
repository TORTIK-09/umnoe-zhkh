"""Сетевые аварии: одна авария на сетях — десятки одинаковых обращений с соседних улиц.

Администратор заводит аварию (что случилось, какие улицы, сроки). Система подбирает заявки «На рассмотрении»
с этих улиц; администратор отмечает нужные — заявителям уходит один и тот же ответ со сроками, заявки закрываются
состоянием «Ответ дан: авария на сетях». Сама система ничего не закрывает: подбор — подсказка, решает человек.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from sqlalchemy import text

from . import tasks as T

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS t_accidents (accident_id INTEGER PRIMARY KEY, title TEXT NOT NULL, streets TEXT NOT NULL, "
    "date_from TEXT NOT NULL, date_to TEXT, note TEXT, created_at TEXT NOT NULL, created_by INTEGER, "
    "closed_at TEXT, closed_by INTEGER, close_note TEXT)",
    "CREATE TABLE IF NOT EXISTS t_accident_tasks (accident_id INTEGER NOT NULL, task_id INTEGER NOT NULL, at TEXT NOT NULL, "
    "by_email INTEGER NOT NULL DEFAULT 0, actor_id INTEGER, PRIMARY KEY (accident_id, task_id))",
    "CREATE INDEX IF NOT EXISTS ix_accident_tasks_task ON t_accident_tasks(task_id)",
)
STREETS_MAX = 30
# темы, по которым обращение вероятнее всего вызвано аварией на сетях
NETWORK_GROUPS = ("utility", "heating", "water")
KIND = re.compile(r"\b(улица|ул|проспект|пр-?кт|пр|переулок|пер|бульвар|б-р|шоссе|ш|набережная|наб|площадь|пл|проезд|пр-д|"
                  r"тупик|аллея)\b\.?", re.I)


def ensure_schema(con) -> None:
    for stmt in SCHEMA:
        con.execute(text(stmt))


def street_key(name: str) -> str:
    """Название улицы для сравнения: без «ул.», регистра, «ё» и знаков."""
    low = KIND.sub(" ", str(name or "").lower().replace("ё", "е"))
    return " ".join(re.sub(r"[^a-zа-я0-9 ]+", " ", low).split())


def _streets(v) -> list[str]:
    if not isinstance(v, list):
        raise T.TaskError("Улицы — списком", 422)
    out = []
    for s in v:
        name = " ".join(str(s or "").split())[:120]
        if name and len(street_key(name)) >= 3 and name not in out:
            out.append(name)
    if not out:
        raise T.TaskError("Укажите хотя бы одну улицу (не короче трёх букв)", 422)
    if len(out) > STREETS_MAX:
        raise T.TaskError(f"Не больше {STREETS_MAX} улиц на одну аварию", 422)
    return out


def _day(v, what: str, required: bool = True) -> date | None:
    s = str(v or "").strip()
    if not s:
        if required:
            raise T.TaskError(f"Укажите дату «{what}»", 422)
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        raise T.TaskError(f"Дата «{what}» не разобрана", 422)


def _row(r) -> dict:
    d = dict(r)
    d["streets"] = json.loads(d["streets"] or "[]")
    d["active"] = d["closed_at"] is None
    return d


def get(con, accident_id: int) -> dict:
    ensure_schema(con)
    r = con.execute(text("SELECT * FROM t_accidents WHERE accident_id = :a"), {"a": int(accident_id)}).mappings().first()
    if not r:
        raise T.TaskError("Авария не найдена", 404)
    return _row(r)


def create(con, today: date, actor_id: int, title: str, streets, date_from, date_to=None, note: str = "") -> dict:
    ensure_schema(con)
    title = " ".join(str(title or "").split())
    if len(title) < 5:
        raise T.TaskError("Напишите, что случилось (не короче пяти букв)", 422)
    if len(title) > 200 or len(note or "") > 2000:
        raise T.TaskError("Слишком длинный текст", 422)
    names = _streets(streets)
    d1, d2 = _day(date_from, "с"), _day(date_to, "по", required=False)
    if d2 and d2 < d1:
        raise T.TaskError("Дата «по» раньше даты «с»", 422)
    res = con.execute(text(
        "INSERT INTO t_accidents (title, streets, date_from, date_to, note, created_at, created_by) "
        "VALUES (:t, :s, :a, :b, :n, :at, :u)"),
        {"t": title, "s": json.dumps(names, ensure_ascii=False), "a": T.iso(d1), "b": T.iso(d2),
         "n": (note or "").strip() or None, "at": T.iso(today), "u": actor_id})
    return get(con, int(res.lastrowid))


def close(con, accident_id: int, today: date, actor_id: int, note: str = "") -> dict:
    a = get(con, accident_id)
    if not a["active"]:
        raise T.TaskError("Авария уже закрыта", 409)
    con.execute(text("UPDATE t_accidents SET closed_at = :d, closed_by = :u, close_note = :n WHERE accident_id = :a"),
                {"d": T.iso(today), "u": actor_id, "n": (note or "").strip()[:1000] or None, "a": int(accident_id)})
    return get(con, accident_id)


def listing(con, scope: str = "active") -> list[dict]:
    ensure_schema(con)
    where = {"active": "WHERE a.closed_at IS NULL", "history": "WHERE a.closed_at IS NOT NULL"}.get(scope, "")
    rows = [_row(r) for r in con.execute(text(
        f"SELECT a.*, u.full_name AS author, (SELECT COUNT(*) FROM t_accident_tasks x WHERE x.accident_id = a.accident_id) AS answered "
        f"FROM t_accidents a LEFT JOIN portal_users u ON u.user_id = a.created_by {where} "
        f"ORDER BY a.accident_id DESC LIMIT 200")).mappings()]
    for a in rows:
        a["waiting"] = len(candidates(con, a)) if a["active"] else 0
    return rows


def candidates(con, accident: dict) -> list[dict]:
    """Заявки «На рассмотрении» с улиц аварии. Сверху — те, чья тема связана с сетями."""
    keys = [k for k in (street_key(s) for s in accident["streets"]) if len(k) >= 3]
    out = []
    for r in con.execute(text("SELECT * FROM t_tasks WHERE status = 'review'")).mappings():
        addr = street_key(r["address"])
        hit = next((s for s, k in zip(accident["streets"], keys) if re.search(rf"(^| ){re.escape(k)}( |$)", addr)), None)
        if hit:
            out.append({**dict(r), "street": hit, "by_topic": r["group_code"] in NETWORK_GROUPS})
    out.sort(key=lambda t: (not t["by_topic"], t["created_at"] or "", t["task_id"]))
    return out


def answered(con, accident_id: int) -> list[dict]:
    ensure_schema(con)
    return [dict(r) for r in con.execute(text(
        "SELECT t.*, x.at AS answered_at, x.by_email FROM t_accident_tasks x JOIN t_tasks t ON t.task_id = x.task_id "
        "WHERE x.accident_id = :a ORDER BY x.at DESC, t.task_id DESC"), {"a": int(accident_id)}).mappings()]


def reply_text(accident: dict, task: dict) -> tuple[str, str]:
    """Тема и текст ответа заявителю. Один текст для всех обращений по аварии — меняются номер, дата и адрес."""
    d = lambda s: T.day(s).strftime("%d.%m.%Y")                                   # noqa: E731
    tid = int(task["task_id"])
    term = f"Плановый срок завершения работ — {d(accident['date_to'])}." if accident.get("date_to") \
        else "Срок завершения работ уточняется."
    lines = [
        "Здравствуйте!",
        "",
        f"Ваше обращение № {tid} от {d(task['created_at'])} по адресу: {task.get('address') or 'адрес не указан'} — рассмотрено.",
        "",
        f"Причина — авария на сетях: {accident['title']}.",
        f"Затронуты улицы: {', '.join(accident['streets'])}.",
        f"Работы ведутся с {d(accident['date_from'])}. {term}",
    ]
    if accident.get("note"):
        lines += [accident["note"]]
    lines += [
        "",
        "После завершения работ подача должна восстановиться. Если этого не произойдёт, напишите нам снова — "
        "обращение вернётся в работу.",
        "",
        "Министерство регионального контроля (надзора)",
    ]
    return f"Ответ на обращение № {tid}: авария на сетях", "\n".join(lines)


def answer(con, accident_id: int, task_ids: list[int], today: date, actor_id: int) -> dict:
    """Ответить по выбранным заявкам и закрыть их. Есть почта заявителя — письмо уходит само; нет — заявка
    закрывается с пометкой, что ответ отправляют вручную (текст — в карточке аварии)."""
    a = get(con, accident_id)
    if not a["active"]:
        raise T.TaskError("Авария закрыта — ответы по ней больше не отправляются", 409)
    if not task_ids:
        raise T.TaskError("Выберите хотя бы одну заявку", 422)
    if len(task_ids) > 500:
        raise T.TaskError("За один раз — не больше 500 заявок", 422)
    out = {"closed": 0, "sent": 0, "by_hand": 0, "skipped": 0}
    for tid in dict.fromkeys(int(i) for i in task_ids):
        t = T.task_row(con, tid)
        if not t or t["status"] != "review":
            out["skipped"] += 1
            continue
        email = (t.get("applicant_email") or "").strip()
        if email:
            subject, body = reply_text(a, t)
            T.queue_letter(con, tid, "applicant", email, subject, body, today=today)
            out["sent"] += 1
        else:
            out["by_hand"] += 1
        T.set_status(con, tid, "accident", today, actor_id, "manual",
                     reason=f"авария № {a['accident_id']}: {a['title']}" + ("" if email else " — почты заявителя нет, ответ вручную"),
                     close_reason=f"Авария на сетях: {a['title']}"[:300])
        con.execute(text("INSERT OR IGNORE INTO t_accident_tasks (accident_id, task_id, at, by_email, actor_id) "
                         "VALUES (:a, :t, :at, :e, :u)"),
                    {"a": a["accident_id"], "t": tid, "at": datetime.now().isoformat(timespec="seconds"),
                     "e": int(bool(email)), "u": actor_id})
        out["closed"] += 1
    return out
