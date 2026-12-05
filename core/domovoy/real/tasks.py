"""Заявки инспектора: состояния, сроки, серьёзность, объём работы, распределение, план дня.

Спека: docs/specs/04-raspredelenie-zayavok.md. Здесь — общая основа для всех четырёх частей:
таблицы t_*, единственный способ сменить состояние заявки (set_status) и чистые функции расчёта.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from .workdays import add_workdays, is_workday

HERE = Path(__file__).parent

# ------------------------------------------------------------------ настройки (стартовые значения)
ANSWER_DAYS = 3          # рабочих дней на ответ муниципалитета и УК
REDIRECT_DAYS = 7        # дней на перенаправление заявки не по теме
DUE_DAYS = 30            # общий срок заявки от поступления; три рабочих дня ожидания входят в него
VISIT_DAYS = 4           # желаемый срок выезда
RETURN_DAYS = 30         # окно «возврата» после «решено» и «принято»
EMERGENCY_FRESH_DAYS = 3  # сколько дней авария остаётся аварией
CAPACITY = 8             # условная норма баллов в день
RESERVE = 0.25           # доля дня под срочное
W_MIX = 0.5              # вес ровного состава по видам работы
W_PIN = 1.0              # вес занятости закреплёнными (для срочных заявок)
PIN_AFTER_DAYS = 4       # закрепление на 5-й день после первого сдвига
PIN_DEADLINE_DAYS = 7    # закрепление за 7 дней до срока
SEV_BASE = {5: 100, 4: 60, 3: 30, 2: 15, 1: 10}
AGE, DEADLINE, VISIT = 3, 15, 5
CANT_PER_DAY = 2
WINDOW_DAYS = 40         # за сколько дней до «сегодня» обращения становятся заявками при первом запуске

VISITS_PER_DAY = 3       # не больше стольких выездов на одного инспектора в один день; авария и угроза людям — сверх лимита
MOVE_AHEAD_DAYS = 2      # дату выезда можно менять не позже чем за столько дней
TOP_REST = 59            # потолок очков для заявок ниже «угрозы людям»: срок не поднимает их выше аварий

OPEN = ("assigned", "in_work", "unknown")
VISITING = ("in_work", "unknown")          # выезд назначен: ждём итог
CLOSED = ("resolved_reply", "accepted", "withdrawn", "rejected", "redirected", "done", "accident")
STATUS_NAMES = {
    "review": "На рассмотрении", "resolved_reply": "Решено по ответу", "accepted": "Принята исполнителем",
    "withdrawn": "Отозвана", "rejected": "Отклонена", "redirected": "Перенаправлена",
    "assigned": "У инспектора", "in_work": "В работе", "unknown": "Неизвестно", "done": "Закрыта",
    "accident": "Ответ дан: авария на сетях",
}
ABSENCE_KINDS = {"valid": "Уважительная причина", "sick": "Больничный"}
ABSENCE_MAX_DAYS = 365   # отсутствие дольше не отмечают: это уже не отсутствие
SEVERITY_NAMES = {5: "авария", 4: "угроза людям", 3: "серьёзно", 2: "обычная", 1: "мелочь"}
REPLY_NAMES = {"none": "нет ответа", "accepted": "принято", "solved": "решено", "not_solved": "не решено"}

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS t_tasks (
        task_id INTEGER PRIMARY KEY AUTOINCREMENT,
        appeal_id INTEGER NOT NULL UNIQUE,
        house_id INTEGER, municipality TEXT, address TEXT,
        group_code TEXT, channel TEXT,
        status TEXT NOT NULL,
        severity INTEGER NOT NULL, severity_evidence TEXT, norm_key TEXT,
        points INTEGER NOT NULL, points_manual INTEGER, class TEXT NOT NULL,
        out_of_scope INTEGER NOT NULL DEFAULT 0, returned INTEGER NOT NULL DEFAULT 0,
        self_answer INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, answer_until TEXT, redirect_until TEXT,
        promoted_at TEXT, due_at TEXT, visit_due TEXT, visited_at TEXT,
        assignee_id INTEGER, assigned_at TEXT, started_at TEXT, done_at TEXT, closed_at TEXT,
        planned_on TEXT, first_postponed_at TEXT, moves INTEGER NOT NULL DEFAULT 0,
        result TEXT, result_text TEXT, effort_mark TEXT,
        close_reason TEXT, withdrawn_by TEXT, applicant_email TEXT,
        cant_comment TEXT, cant_at TEXT,
        district TEXT, visit_planned TEXT, visit_no INTEGER NOT NULL DEFAULT 0, arrived_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS t_visits (
        visit_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, no INTEGER NOT NULL,
        planned_for TEXT NOT NULL, arrived_at TEXT, outcome TEXT, note TEXT, created_at TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_tv_task ON t_visits(task_id)",
    """CREATE TABLE IF NOT EXISTS t_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL, at TEXT NOT NULL, day TEXT,
        actor_id INTEGER, source TEXT NOT NULL, kind TEXT NOT NULL,
        from_user INTEGER, to_user INTEGER, reason TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS t_letters (
        letter_id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL, to_kind TEXT NOT NULL, to_email TEXT,
        subject TEXT, body TEXT, created_at TEXT, sent_at TEXT, answer_until TEXT,
        reply TEXT NOT NULL DEFAULT 'none', reply_at TEXT, reply_source TEXT, reply_actor INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS t_inspectors (
        user_id INTEGER PRIMARY KEY, capacity INTEGER NOT NULL DEFAULT 8, absent INTEGER NOT NULL DEFAULT 0,
        districts TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS t_load_daily (
        date TEXT NOT NULL, user_id INTEGER NOT NULL,
        points_open INTEGER, tasks_open INTEGER,
        n_paper INTEGER, n_simple INTEGER, n_survey INTEGER, n_heavy INTEGER,
        points_done INTEGER, tasks_done INTEGER,
        PRIMARY KEY (date, user_id)
    )""",
    "CREATE TABLE IF NOT EXISTS t_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS t_unparsed (
        unparsed_id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, subject TEXT, body TEXT,
        source TEXT, resolved INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS t_files (
        file_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
        visit_no INTEGER, name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL,
        sha256 TEXT NOT NULL, path TEXT NOT NULL, uploaded_by INTEGER, uploaded_at TEXT NOT NULL)
    """,
    "CREATE INDEX IF NOT EXISTS ix_tf_task ON t_files(task_id)",
    "CREATE INDEX IF NOT EXISTS ix_tt_status ON t_tasks(status)",
    "CREATE INDEX IF NOT EXISTS ix_tt_assignee ON t_tasks(assignee_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_tt_house ON t_tasks(house_id, group_code)",
    "CREATE INDEX IF NOT EXISTS ix_te_task ON t_events(task_id)",
    "CREATE INDEX IF NOT EXISTS ix_tl_task ON t_letters(task_id)",
)


# колонки, появившиеся позже: добавляются в уже существующие таблицы
MIGRATIONS = (
    ("t_tasks", "district", "TEXT"), ("t_tasks", "visit_planned", "TEXT"),
    ("t_tasks", "visit_no", "INTEGER NOT NULL DEFAULT 0"), ("t_tasks", "arrived_at", "TEXT"),
    ("t_inspectors", "districts", "TEXT"),
    ("t_inspectors", "calendar_view", "TEXT"),       # вид календаря инспектора: grid — сетка, list — список
    # отсутствие со сроком: вид (valid — уважительная причина, sick — больничный), с какого и по какой день, причина
    ("t_inspectors", "absent_kind", "TEXT"), ("t_inspectors", "absent_from", "TEXT"),
    ("t_inspectors", "absent_until", "TEXT"), ("t_inspectors", "absent_reason", "TEXT"),
)


def ensure_schema(con) -> None:
    for stmt in SCHEMA:
        con.execute(text(stmt))
    for table, column, kind in MIGRATIONS:
        if column not in {r[1] for r in con.execute(text(f"PRAGMA table_info({table})"))}:
            con.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {kind}"))


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def day(s: str | None) -> date | None:
    return date.fromisoformat(s[:10]) if s else None


# ------------------------------------------------------------------ словари
@lru_cache(maxsize=1)
def rules() -> dict:
    cfg = json.loads((HERE / "complexity.json").read_text(encoding="utf-8"))
    norms = json.loads((HERE / "norms.json").read_text(encoding="utf-8"))
    sev = cfg["severity"]

    def rx(words):
        return re.compile("|".join(f"(?:{w})" for w in words).replace("ё", "е"))

    return {
        "cfg": cfg,
        "group_names": cfg["group_names"],
        "out_of_scope": set(cfg["out_of_scope_groups"]),
        "demo_groups": cfg["demo_topic_to_group"],
        "classes": cfg["points"]["classes"],
        "by_group": cfg["points"]["by_group"],
        "paper": rx(cfg["points"]["paper_words"]),
        "heavy": rx(cfg["points"]["heavy_words"]),
        "serious": set(sev["serious_groups"]),
        "minor_groups": set(sev["minor_groups"]),
        "emergency": rx(sev["emergency"]), "threat": rx(sev["threat"]), "wear": rx(sev["wear"]),
        "minor": rx(sev["minor"]), "status": rx(sev["status"]),
        "negation": rx(sev["negation"]), "past": rx(sev["past"]), "vulnerable": rx(sev["vulnerable"]),
        "norms": [dict(n, rx=rx(n["words"])) for n in norms["items"]],
        "norm_source": norms["source"],
    }


def group_name(code: str | None) -> str:
    return rules()["group_names"].get(code or "other", code or "Прочее")


def norm_info(key: str | None) -> dict | None:
    if not key:
        return None
    for n in rules()["norms"]:
        if n["key"] == key:
            return {"key": key, "label": n["label"], "what": n["what"], "source": rules()["norm_source"]}
    return None


# ------------------------------------------------------------------ серьёзность и объём работы
def _live_match(rx: re.Pattern, low: str, r: dict) -> re.Match | None:
    """Первое совпадение, которое не отрицается и не относится к прошлому."""
    for m in rx.finditer(low):
        before = low[max(0, m.start() - 28):m.start()]
        start = max(low.rfind(".", 0, m.start()), low.rfind("!", 0, m.start()), low.rfind("?", 0, m.start())) + 1
        end = min([i for i in (low.find(".", m.end()), low.find("!", m.end()), low.find("?", m.end())) if i >= 0] or [len(low)])
        sentence = low[start:end]
        if r["negation"].search(before[-14:]) or r["past"].search(sentence):
            continue
        return m
    return None


def _quote(text_: str, m: re.Match, width: int = 70) -> str:
    a, b = max(0, m.start() - width), min(len(text_), m.end() + width)
    q = " ".join(text_[a:b].split())
    return ("…" if a > 0 else "") + q + ("…" if b < len(text_) else "")


@dataclass
class Grade:
    severity: int
    evidence: str | None
    norm_key: str | None
    points: int
    cls: str


def grade(text_: str, group_code: str | None, repeated: bool = False, many_voices: bool = False) -> Grade:
    """Серьёзность 1–5 и объём работы в баллах по тексту и группе тем.

    «Аварийное состояние» — статус, а не авария: само по себе даёт 3. Пятёрку даёт только то, что
    происходит сейчас; отрицание и прошедшее время не считаются.
    """
    r = rules()
    g = group_code or "other"
    src = text_ or ""
    low = src.lower().replace("ё", "е")          # длина строки не меняется — цитаты режем из исходного текста
    sev, ev = 2, None
    m = _live_match(r["emergency"], low, r)
    if m:
        sev, ev = 5, _quote(src, m)
    else:
        m = _live_match(r["threat"], low, r)
        if m:
            sev, ev = 4, _quote(src, m)
        else:
            m = _live_match(r["wear"], low, r) or r["status"].search(low)
            if m:
                sev, ev = 3, _quote(src, m)
            elif g in r["serious"]:
                sev = 3
            elif g in r["minor_groups"] or r["minor"].search(low):
                sev = 1
    norm_key = None
    for n in r["norms"]:
        nm = _live_match(n["rx"], low, r)
        if nm:
            norm_key = n["key"]
            if n["min_severity"] > sev:
                sev, ev = n["min_severity"], _quote(src, nm)
            elif ev is None:
                ev = _quote(src, nm)
            break
    if sev == 3:                             # усилитель: 3 → 4; выше четвёрки поднимает только «сейчас»
        vm = r["vulnerable"].search(low)
        if vm or many_voices:
            sev = 4
            if vm:
                ev = _quote(src, vm)
    cls = r["by_group"].get(g, "simple")
    if r["heavy"].search(low):
        cls = "heavy"
    elif r["paper"].search(low):
        cls = "paper"
    points = r["classes"][cls]["points"] + (1 if repeated else 0)
    return Grade(sev, ev, norm_key, min(points, 6), cls)


def effective_severity(severity: int, created: date, now: date) -> tuple[int, bool]:
    """Авария старше трёх дней — уже не пятёрка: уровень 3 и пометка «проверить, актуально ли»."""
    if severity == 5 and (now - created).days > EMERGENCY_FRESH_DAYS:
        return 3, True
    return severity, False


# ------------------------------------------------------------------ распределение (чистая функция)
@dataclass
class Inspector:
    user_id: int
    capacity: int = CAPACITY
    absent: bool = False
    load: int = 0
    by_class: dict = field(default_factory=dict)
    pinned_today: int = 0
    houses: set = field(default_factory=set)
    name: str = ""
    away: dict | None = None      # отметка отсутствия со сроком: вид, даты, причина; active — идёт ли оно сегодня


def distribute(tasks: list[dict], inspectors: list[Inspector]) -> list[tuple[int, int, str]]:
    """Кому отдать заявки. Возвращает [(task_id, user_id, причина)] и обновляет загрузку в inspectors.

    Сначала ровный состав по видам работы, затем ровная сумма баллов. Округ не учитывается.
    Без случайности: одинаковый вход даёт одинаковый результат.
    """
    pool = [i for i in inspectors if not i.absent]
    if not pool:
        return []
    out = []
    order = sorted(tasks, key=lambda t: (-int(t.get("severity") or 2), -int(t["points"]), int(t["task_id"])))
    for t in order:
        pts, cls, hid = int(t["points"]), t.get("class") or "simple", t.get("house_id")
        same = [i for i in pool if hid is not None and hid in i.houses]
        if same:
            best, why = min(same, key=lambda i: (i.load / max(i.capacity, 1), i.user_id)), "тот же дом уже у этого инспектора"
        else:
            # число заявок этого вида в пересчёте на норму: у кого норма вдвое меньше, тому и заявок вдвое меньше
            def share(i: Inspector) -> float:
                return i.by_class.get(cls, 0) * CAPACITY / max(i.capacity, 1)

            min_cls = min(share(i) for i in pool)
            urgent = int(t.get("severity") or 2) >= 4

            def cost(i: Inspector):
                c = (i.load + pts) / max(i.capacity, 1) + W_MIX * (share(i) - min_cls)
                if urgent:
                    c += W_PIN * i.pinned_today / max(i.capacity, 1)
                return (round(c, 6), i.user_id)

            best = min(pool, key=cost)
            why = "меньше всех таких заявок" if share(best) == min_cls and len({share(i) for i in pool}) > 1 \
                else "наименьшая загрузка"
        best.load += pts
        best.by_class[cls] = best.by_class.get(cls, 0) + 1
        if hid is not None:
            best.houses.add(hid)
        out.append((int(t["task_id"]), best.user_id, why))
    return out


# ------------------------------------------------------------------ план на день (чистая функция)
def is_pinned(t: dict, today: date) -> bool:
    fp, due = day(t.get("first_postponed_at")), day(t.get("due_at"))
    if fp and (today - fp).days >= PIN_AFTER_DAYS:
        return True
    return bool(due and (due - today).days <= PIN_DEADLINE_DAYS)


def priority(t: dict, today: date) -> float:
    sev, _ = effective_severity(int(t["severity"]), day(t["created_at"]), today)
    p = SEV_BASE.get(sev, 15)
    assigned, due, vd = day(t.get("assigned_at")), day(t.get("due_at")), day(t.get("visit_due"))
    if assigned:
        p += AGE * max(0, (today - assigned).days)
    if due:
        p += DEADLINE * max(0, PIN_DEADLINE_DAYS - (due - today).days)
    if vd and not t.get("visited_at") and today > vd:
        p += VISIT * (today - vd).days
    if t.get("returned"):
        p += 10
    # срок и возраст двигают заявку только внутри её ступени: обычная просроченная не обгоняет аварию и угрозу людям
    return float(p if sev >= 4 else min(p, TOP_REST))


def tier(sev_now: int) -> int:
    """Ступень очереди: 0 — авария, 1 — угроза людям, 2 — всё остальное. Между ступенями срок ничего не решает."""
    return 0 if sev_now >= 5 else 1 if sev_now == 4 else 2


def days_word(n: int) -> str:
    """«1 день», «3 дня», «5 дней»."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} день"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} дня"
    return f"{n} дней"


def why(t: dict, today: date) -> str:
    """Одна фраза: почему заявка стоит на этом месте."""
    sev, stale = effective_severity(int(t["severity"]), day(t["created_at"]), today)
    due, fp, vd = day(t.get("due_at")), day(t.get("first_postponed_at")), day(t.get("visit_due"))
    left = (due - today).days if due else None
    if t.get("status") == "unknown":
        return "В день выезда итог не отмечен — отметьте, решена ли проблема, или назначьте новую дату"
    if t.get("status") == "in_work":
        vp, repeat = day(t.get("visit_planned")), int(t.get("visit_no") or 0) > 1
        if vp and vp == today:
            return "Повторный выезд сегодня: проверить, устранено ли" if repeat else "Первый выезд сегодня"
        return "Повторный выезд: проверить, устранено ли" if repeat else "Первый выезд"
    if sev == 5:
        return "Авария: происходит сейчас"
    if sev == 4:
        return "Угроза людям"
    if left is not None and left < 0:
        return f"Срок истёк {days_word(-left)} назад — выше стоят только аварии и угроза людям"
    if left is not None and left <= PIN_DEADLINE_DAYS:
        return ("Сегодня последний день срока" if left == 0 else f"До срока {days_word(left)}") + " — закреплена, откладывать нельзя"
    if fp and (today - fp).days >= PIN_AFTER_DAYS:
        return "Её сдвигали срочными 4 дня — закреплена, сегодня нужно сделать"
    if stale:
        return "Была авария, прошло больше 3 дней — проверьте, актуально ли"
    if t.get("returned"):
        return "Повторное обращение: заявку по этому дому уже закрывали, а жалоба пришла снова"
    if vd and not t.get("visited_at") and today > vd:
        return f"Желаемый срок первого выезда прошёл {days_word((today - vd).days)} назад — возьмите в работу"
    if fp:
        return "Её уже сдвигали срочными — поднята выше"
    return "По очереди: серьёзность и срок"


def plan(tasks: list[dict], capacity: int, today: date) -> list[dict]:
    """Раскладка заявок инспектора на «сегодня», «завтра», «позже».

    Возвращает строки с полями bucket, pinned, priority, why, position. Закреплённые и взятые в работу
    идут первыми; новое срочное встаёт строкой ниже них. Четверть дня утром не занимается — под срочное.
    """
    rows = []
    for t in tasks:
        sev, stale = effective_severity(int(t["severity"]), day(t["created_at"]), today)
        rows.append(dict(t, pinned=is_pinned(t, today), priority=priority(t, today), sev_now=sev, stale=stale,
                         pts=int(t.get("points_manual") or t["points"])))
    def visit_now(r):          # итог не отмечен в день выезда, либо выезд сегодня
        vp = day(r.get("visit_planned"))
        return r["status"] == "unknown" or (r["status"] == "in_work" and (vp is None or vp <= today))

    def place(r):
        """Сверху — выезды на сегодня; затем новые; в конце — выезды на другие дни. Среди новых: авария,
        угроза людям, остальные — и только внутри ступени закрепление, срок и возраст."""
        if r["status"] in VISITING:
            if visit_now(r):
                return (0, 0 if r["status"] == "unknown" else 1, tier(r["sev_now"]), r.get("visit_planned") or "")
            return (2, 0, 0, r.get("visit_planned") or "")
        return (1, tier(r["sev_now"]), 0 if r["pinned"] else 1, "")

    rows.sort(key=lambda r: (*place(r), -r["priority"], r["task_id"]))
    cap = max(int(capacity), 1)
    soft = cap * (1 - RESERVE)
    used_today = used_tomorrow = new_today = 0
    for pos, r in enumerate(rows):
        pts = r["pts"]
        if r["status"] in VISITING:
            bucket = "today" if visit_now(r) else "scheduled"      # выезд на будущую дату сегодняшний день не занимает
        elif r["pinned"]:
            bucket = "today"
        elif new_today >= VISITS_PER_DAY:                          # в день — не больше трёх выездов: остальное на завтра и позже
            bucket = "tomorrow" if used_tomorrow + pts <= cap or used_tomorrow == 0 else "later"
        elif r["sev_now"] >= 4 and used_today + pts <= cap:
            bucket = "today"
        elif used_today + pts <= soft or used_today == 0:
            bucket = "today"
        elif used_tomorrow + pts <= cap or used_tomorrow == 0:
            bucket = "tomorrow"
        else:
            bucket = "later"
        if bucket == "today":
            used_today += pts
            new_today += r["status"] == "assigned"
        elif bucket == "tomorrow":
            used_tomorrow += pts
        r["bucket"], r["position"], r["why"] = bucket, pos, why(r, today)
    return rows


# ------------------------------------------------------------------ история и письма
def log_event(con, task_id: int, kind: str, actor_id: int | None = None, source: str = "system",
              reason: str | None = None, from_user: int | None = None, to_user: int | None = None,
              today: date | None = None) -> None:
    """Запись в историю заявки: кто, когда, что. Почту заявителя сюда не пишем."""
    con.execute(text(
        "INSERT INTO t_events (task_id, at, day, actor_id, source, kind, from_user, to_user, reason) "
        "VALUES (:t, :at, :day, :a, :s, :k, :f, :to, :r)"),
        {"t": task_id, "at": datetime.now().isoformat(timespec="seconds"), "day": iso(today), "a": actor_id,
         "s": source, "k": kind, "f": from_user, "to": to_user, "r": reason})


def queue_letter(con, task_id: int, to_kind: str, to_email: str | None, subject: str, body: str,
                 today: date | None = None, answer_until: date | None = None) -> int:
    """Кладёт письмо в t_letters неотправленным (sent_at пуст). Отправляет часть «Письма»."""
    res = con.execute(text(
        "INSERT INTO t_letters (task_id, to_kind, to_email, subject, body, created_at, answer_until) "
        "VALUES (:t, :k, :e, :s, :b, :c, :u)"),
        {"t": task_id, "k": to_kind, "e": to_email, "s": subject, "b": body, "c": iso(today), "u": iso(answer_until)})
    log_event(con, task_id, "letter_queued", reason=to_kind, today=today)
    return int(res.lastrowid)


def task_row(con, task_id: int) -> dict | None:
    r = con.execute(text("SELECT * FROM t_tasks WHERE task_id = :t"), {"t": task_id}).mappings().first()
    return dict(r) if r else None


class TaskError(Exception):
    """Действие невозможно; текст — для человека."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def set_status(con, task_id: int, status: str, today: date, actor_id: int | None = None, source: str = "system",
               kind: str | None = None, reason: str | None = None, **cols) -> dict:
    """Единственный способ сменить состояние заявки: пишет колонки и историю вместе."""
    if status not in STATUS_NAMES:
        raise TaskError("Неизвестное состояние заявки", 422)
    sets = {"status": status, **cols}
    if status in CLOSED and "closed_at" not in sets:
        sets["closed_at"] = iso(today)
    sql = ", ".join(f"{k} = :{k}" for k in sets)
    con.execute(text(f"UPDATE t_tasks SET {sql} WHERE task_id = :task_id"), {**sets, "task_id": task_id})
    log_event(con, task_id, kind or status, actor_id, source, reason, today=today)
    return task_row(con, task_id)


# ------------------------------------------------------------------ инспекторы и загрузка
def absence_of(r: dict, today: date) -> dict | None:
    """Отметка отсутствия со сроком из строки t_inspectors; None — её нет или она уже закончилась."""
    since, until = day(r.get("absent_from")), day(r.get("absent_until"))
    if not r.get("absent") or r.get("absent_kind") not in ABSENCE_KINDS or since is None or until is None or until < today:
        return None
    return {"kind": r["absent_kind"], "kind_name": ABSENCE_KINDS[r["absent_kind"]], "from": iso(since), "until": iso(until),
            "reason": r.get("absent_reason") or "", "active": since <= today}


def inspectors(con, today: date, with_load: bool = True) -> list[Inspector]:
    rows = con.execute(text(
        "SELECT u.user_id, u.full_name, COALESCE(i.capacity, :cap) AS capacity, COALESCE(i.absent, 0) AS absent, "
        "i.absent_kind, i.absent_from, i.absent_until, i.absent_reason "
        "FROM portal_users u LEFT JOIN t_inspectors i ON i.user_id = u.user_id "
        "WHERE u.role = 'worker' AND u.active = 1 ORDER BY u.user_id"), {"cap": CAPACITY}).mappings().all()
    out = {}
    for r in rows:
        away = absence_of(dict(r), today)
        # отсутствие со сроком действует только в свои дни: до начала и после конца инспектор на месте
        gone = bool(r["absent"]) and (away["active"] if away else not r["absent_until"])
        out[int(r["user_id"])] = Inspector(int(r["user_id"]), int(r["capacity"]), gone, name=str(r["full_name"]), away=away)
    if with_load and out:
        for t in con.execute(text(
                "SELECT assignee_id, house_id, class, COALESCE(points_manual, points) AS pts, status, due_at, "
                "first_postponed_at FROM t_tasks WHERE status IN ('assigned', 'in_work', 'unknown')")).mappings():
            i = out.get(int(t["assignee_id"] or 0))
            if not i:
                continue
            i.load += int(t["pts"])
            i.by_class[t["class"]] = i.by_class.get(t["class"], 0) + 1
            if t["house_id"] is not None:
                i.houses.add(int(t["house_id"]))
            if is_pinned(dict(t), today):
                i.pinned_today += int(t["pts"])
    return list(out.values())


def load_of(con, today: date) -> list[dict]:
    """Загрузка каждого инспектора на лету: сумма баллов открытых заявок. Нигде не хранится."""
    return [{"user_id": i.user_id, "name": i.name, "capacity": i.capacity, "absent": i.absent, "points": i.load,
             "days": round(i.load / max(i.capacity, 1), 1), "by_class": dict(i.by_class), "pinned_points": i.pinned_today}
            for i in inspectors(con, today)]


# ------------------------------------------------------------------ действия над заявками
def promote(con, ids: list[int], today: date, actor_id: int | None = None, source: str = "manual",
            dry_run: bool = False, reason: str | None = None) -> dict:
    """Передаёт заявки инспекторам через распределение. С этого дня идёт срок 30 дней."""
    if not ids:
        return {"promoted": 0, "by_inspector": []}
    marks = ", ".join(str(int(i)) for i in ids)
    rows = [dict(r) for r in con.execute(text(
        f"SELECT task_id, house_id, class, severity, COALESCE(points_manual, points) AS points, created_at "
        f"FROM t_tasks WHERE task_id IN ({marks}) AND status = 'review'")).mappings()]
    for r in rows:
        r["severity"] = effective_severity(int(r["severity"]), day(r["created_at"]), today)[0]
    insp = inspectors(con, today)
    if not [i for i in insp if not i.absent]:
        raise TaskError("Нет ни одного инспектора на месте — передавать некому")
    before = {i.user_id: i.load for i in insp}
    picks = distribute(rows, insp)
    names = {i.user_id: i.name for i in insp}
    caps = {i.user_id: max(i.capacity, 1) for i in insp}
    got: dict[int, dict] = {}
    pts = {int(r["task_id"]): int(r["points"]) for r in rows}
    for tid, uid, _ in picks:
        g = got.setdefault(uid, {"user_id": uid, "name": names[uid], "tasks": 0, "points": 0, "load_before": before[uid],
                                 "capacity": caps[uid]})
        g["tasks"] += 1
        g["points"] += pts[tid]
    summary = {"promoted": len(picks), "by_inspector": sorted(got.values(), key=lambda g: g["user_id"])}
    for g in summary["by_inspector"]:
        g["load_after"] = g["load_before"] + g["points"]
        g["days_before"] = round(g["load_before"] / g["capacity"], 1)
        g["days_after"] = round(g["load_after"] / g["capacity"], 1)
    if dry_run:
        return summary
    visit = iso(today + timedelta(days=VISIT_DAYS))
    for tid, uid, why_ in picks:                         # срок 30 дней идёт с поступления и здесь не меняется
        con.execute(text(
            "UPDATE t_tasks SET status = 'assigned', promoted_at = :d, visit_due = :v, "
            "assignee_id = :u, assigned_at = :d WHERE task_id = :t"),
            {"d": iso(today), "v": visit, "u": uid, "t": tid})
        log_event(con, tid, "promoted", actor_id, source, reason, today=today)
        log_event(con, tid, "assigned", None, "system", why_, to_user=uid, today=today)
    return summary


def apply_reply(con, task_id: int, to_kind: str, reply: str, today: date, source: str = "manual",
                actor_id: int | None = None) -> dict:
    """Учитывает ответ муниципалитета или УК и меняет состояние заявки.

    «решено» — заявка закрыта; «принято» — исполнитель забрал её себе, для нас закрыта;
    «не решено» — передаётся инспектору, не дожидаясь срока.
    """
    if to_kind not in ("municipality", "uk") or reply not in ("accepted", "solved", "not_solved"):
        raise TaskError("Неверный вид ответа", 422)
    t = task_row(con, task_id)
    if not t:
        raise TaskError("Заявка не найдена", 404)
    row = con.execute(text("SELECT letter_id FROM t_letters WHERE task_id = :t AND to_kind = :k ORDER BY letter_id LIMIT 1"),
                      {"t": task_id, "k": to_kind}).first()
    p = {"r": reply, "at": iso(today), "s": source, "a": actor_id}
    if row:
        con.execute(text("UPDATE t_letters SET reply = :r, reply_at = :at, reply_source = :s, reply_actor = :a "
                         "WHERE letter_id = :id"), {**p, "id": row[0]})
    else:
        con.execute(text("INSERT INTO t_letters (task_id, to_kind, created_at, reply, reply_at, reply_source, reply_actor) "
                         "VALUES (:t, :k, :at, :r, :at, :s, :a)"), {**p, "t": task_id, "k": to_kind})
    who = "муниципалитет" if to_kind == "municipality" else "управляющая компания"
    log_event(con, task_id, "reply", actor_id, source, f"{who}: {REPLY_NAMES[reply]}", today=today)
    if t["status"] != "review":
        return t
    if reply == "solved":
        return set_status(con, task_id, "resolved_reply", today, actor_id, source, reason=who)
    if reply == "accepted":
        return set_status(con, task_id, "accepted", today, actor_id, source, reason=who)
    promote(con, [task_id], today, actor_id, source, reason=f"{who} ответил «не решено»")
    return task_row(con, task_id)


def withdraw(con, task_id: int, today: date, by: str = "applicant", actor_id: int | None = None, source: str = "manual") -> dict:
    t = task_row(con, task_id)
    if not t or t["status"] != "review":
        raise TaskError("Отозвать можно только заявку на рассмотрении")
    if by not in ("applicant", "uk", "municipality"):
        raise TaskError("Укажите, кто отозвал заявку", 422)
    return set_status(con, task_id, "withdrawn", today, actor_id, source, withdrawn_by=by,
                      reason={"applicant": "заявитель", "uk": "управляющая компания", "municipality": "муниципалитет"}[by])


def reject(con, task_id: int, today: date, reason: str, actor_id: int | None = None, source: str = "manual") -> dict:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise TaskError("Напишите причину отклонения", 422)
    t = task_row(con, task_id)
    if not t or t["status"] != "review":
        raise TaskError("Отклонить можно только заявку на рассмотрении")
    return set_status(con, task_id, "rejected", today, actor_id, source, close_reason=reason[:500], reason=reason[:500])


def _own(con, task_id: int, user_id: int, statuses: tuple[str, ...]) -> dict:
    t = task_row(con, task_id)
    if not t or int(t["assignee_id"] or 0) != int(user_id):
        raise TaskError("Заявка не найдена", 404)      # чужую заявку не показываем даже отказом
    if t["status"] not in statuses:
        raise TaskError("Это действие для заявки сейчас недоступно")
    return t


def _date(v, today: date, what: str, min_ahead: int = 0) -> date:
    try:
        d = v if isinstance(v, date) else date.fromisoformat(str(v or "")[:10])
    except ValueError:
        raise TaskError(f"Укажите {what}", 422)
    if (d - today).days < min_ahead:
        raise TaskError(f"{what.capitalize()} не может быть " + ("раньше завтрашнего дня" if min_ahead else "в прошлом"), 422)
    if (d - today).days > 120:
        raise TaskError(f"{what.capitalize()} слишком далеко", 422)
    return d


def _visit(con, task_id: int, no: int, planned: date, today: date) -> None:
    con.execute(text("INSERT INTO t_visits (task_id, no, planned_for, created_at) VALUES (:t, :n, :p, :c)"),
                {"t": task_id, "n": no, "p": iso(planned), "c": iso(today)})


def busy_days(con, user_id: int, since: date, until: date, skip_task: int | None = None) -> dict[str, int]:
    """Сколько выездов у инспектора назначено на каждый день отрезка."""
    return {r[0]: int(r[1]) for r in con.execute(text(
        "SELECT visit_planned, COUNT(*) FROM t_tasks WHERE assignee_id = :u AND status = 'in_work' AND visit_planned >= :a "
        "AND visit_planned <= :b AND task_id != :skip GROUP BY visit_planned"),
        {"u": user_id, "a": iso(since), "b": iso(until), "skip": skip_task or 0})}


def over_limit(t: dict, today: date) -> bool:
    """Аварию и угрозу людям можно назначить на день и сверх трёх выездов."""
    return effective_severity(int(t["severity"]), day(t["created_at"]), today)[0] >= 4


def day_is_full(con, user_id: int, planned: date, t: dict, today: date) -> bool:
    """Занят ли день у инспектора для этой заявки (её собственный выезд в счёт не идёт)."""
    if over_limit(t, today):
        return False
    return busy_days(con, user_id, planned, planned, int(t["task_id"])).get(iso(planned), 0) >= VISITS_PER_DAY


def _free_day(con, user_id: int, planned: date, today: date, t: dict) -> None:
    """Отказ, если на этот день у инспектора уже три выезда; в отказе — ближайший свободный день.
    Для аварии и угрозы людям ограничения нет. На дни своего отсутствия выезд не назначают никому."""
    row = con.execute(text("SELECT absent, absent_kind, absent_from, absent_until, absent_reason FROM t_inspectors "
                           "WHERE user_id = :u"), {"u": user_id}).mappings().first()
    away = absence_of(dict(row), today) if row else None
    if away and away["from"] <= iso(planned) <= away["until"]:
        raise TaskError(f"На {planned.strftime('%d.%m')} выезд назначить нельзя: отмечено отсутствие ({away['kind_name'].lower()}) "
                        f"по {day(away['until']).strftime('%d.%m.%Y')}. Выберите день после этой даты")
    if over_limit(t, today):
        return
    skip_task = int(t["task_id"])
    busy = busy_days(con, user_id, planned, planned + timedelta(days=60), skip_task)
    if busy.get(iso(planned), 0) < VISITS_PER_DAY:
        return
    d = planned + timedelta(days=1)
    while busy.get(iso(d), 0) >= VISITS_PER_DAY or not is_workday(d):
        d += timedelta(days=1)
    raise TaskError(f"На {planned.strftime('%d.%m')} у вас уже {VISITS_PER_DAY} выезда — больше на один день назначить нельзя. "
                    f"Ближайший свободный рабочий день — {d.strftime('%d.%m')}")


def can_reschedule(t: dict, today: date) -> bool:
    """Дату выезда можно менять не позже чем за два дня до него."""
    vp = day(t.get("visit_planned"))
    return t.get("status") == "in_work" and vp is not None and (vp - today).days >= MOVE_AHEAD_DAYS


def start(con, task_id: int, user_id: int, today: date, visit_date=None) -> dict:
    """«Взять в работу»: дата планируемого выезда обязательна."""
    t = _own(con, task_id, user_id, ("assigned",))
    planned = _date(visit_date, today, "дату выезда")
    _free_day(con, user_id, planned, today, t)
    no = max(int(t["visit_no"] or 0), 1)          # после отмены выезда из-за отсутствия номер выезда сохраняется
    _visit(con, task_id, no, planned, today)
    return set_status(con, task_id, "in_work", today, user_id, "manual", kind="started", started_at=t["started_at"] or iso(today),
                      visit_planned=iso(planned), visit_no=no, arrived_at=None,
                      reason=f"{'повторный выезд' if no > 1 else 'выезд'} назначен на {planned.strftime('%d.%m.%Y')}")


def cancel_visits(con, user_id: int, since: date, until: date, today: date, actor_id: int | None, why_: str,
                  dry_run: bool = False) -> list[dict]:
    """Отсутствие инспектора: его выезды на эти дни отменяются, заявка возвращается в «у инспектора» — дату
    выезда назначат заново. Возвращает отменённые выезды."""
    rows = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE assignee_id = :u AND status = 'in_work' AND visit_planned >= :a AND visit_planned <= :b "
        "ORDER BY visit_planned, task_id"), {"u": user_id, "a": iso(since), "b": iso(until)}).mappings()]
    out = []
    for t in rows:
        when, no = day(t["visit_planned"]), int(t["visit_no"] or 1)
        out.append({"task_id": int(t["task_id"]), "address": t.get("address"), "date": iso(when), "repeat": no > 1})
        if dry_run:
            continue
        _close_visit(con, int(t["task_id"]), no, "cancelled", why_[:2000], today)
        set_status(con, int(t["task_id"]), "assigned", today, actor_id, "manual", kind="visit_cancelled", visit_planned=None,
                   reason=f"{'повторный выезд' if no > 1 else 'выезд'} {when.strftime('%d.%m.%Y')} отменён — {why_[:300]}")
    return out


def reschedule(con, task_id: int, user_id: int, today: date, visit_date) -> dict:
    """Перенести дату выезда — первого или повторного. Не позже чем за два дня до выезда."""
    t = _own(con, task_id, user_id, ("in_work",))
    if not can_reschedule(t, today):
        raise TaskError(f"Дату выезда можно менять не позже чем за {MOVE_AHEAD_DAYS} дня до него. "
                        "Если не успеваете — нажмите «Не успеваю», решит администратор")
    planned = _date(visit_date, today, "новую дату выезда")
    old = day(t["visit_planned"])
    if old == planned:
        return t
    _free_day(con, user_id, planned, today, t)
    con.execute(text("UPDATE t_tasks SET visit_planned = :p WHERE task_id = :t"), {"p": iso(planned), "t": task_id})
    con.execute(text("UPDATE t_visits SET planned_for = :p WHERE task_id = :t AND no = :n AND outcome IS NULL"),
                {"p": iso(planned), "t": task_id, "n": int(t["visit_no"] or 1)})
    log_event(con, task_id, "rescheduled", user_id, "manual",
              f"выезд перенесён с {old.strftime('%d.%m.%Y') if old else '—'} на {planned.strftime('%d.%m.%Y')}", today=today)
    return task_row(con, task_id)


def _close_visit(con, task_id: int, no: int, outcome: str, note: str | None, today: date) -> None:
    """Итог текущего выезда: пишется в последнюю запись этого выезда (после «выезда не было» их несколько)."""
    con.execute(text("UPDATE t_visits SET outcome = :o, note = :n, arrived_at = COALESCE(arrived_at, :d) WHERE visit_id = "
                     "(SELECT MAX(visit_id) FROM t_visits WHERE task_id = :t AND no = :no)"),
                {"o": outcome, "n": note or None, "d": iso(today) if outcome not in ("missed", "cancelled") else None, "t": task_id, "no": no})


def resolve(con, task_id: int, user_id: int, today: date, solved: bool, note: str = "", next_date=None,
            effort_mark: str | None = None, file_ids: list[int] | None = None) -> dict:
    """Итог выезда. Решено — заявка закрыта. Не решено — назначается повторный выезд, и так до решения.
    Из «Неизвестно» итог отмечается так же, но с обязательным пояснением и пометкой «отмечено позже».
    file_ids — файлы, прикреплённые к этому выезду (пункт 11)."""
    t = _own(con, task_id, user_id, VISITING)
    note = (note or "").strip()
    no = int(t["visit_no"] or 1)
    late = t["status"] == "unknown"
    if effort_mark not in (None, "", "easier", "as_rated", "harder"):
        raise TaskError("Неверная оценка объёма работы", 422)
    if late and len(note) < 5:
        raise TaskError("Итог отмечается позже дня выезда — напишите, что было на месте", 422)
    stamp = f"Отмечено позже, {today.strftime('%d.%m.%Y')}. " if late else ""
    if solved:
        _close_visit(con, task_id, no, "solved", (stamp + note)[:2000], today)
        if file_ids:
            con.execute(text(
                "UPDATE t_files SET visit_no = :n WHERE file_id = :f AND task_id = :t AND visit_no IS NULL"),
                [{"n": no, "f": fid, "t": task_id} for fid in file_ids])
        return set_status(con, task_id, "done", today, user_id, "manual", done_at=iso(today), result="solved",
                          visited_at=t["visited_at"] or iso(today),
                          result_text=note[:2000], effort_mark=effort_mark or None, cant_comment=None, cant_at=None,
                          reason=stamp + "проблема решена")
    if len(note) < 5:
        raise TaskError("Напишите, что сделано и что должна исправить управляющая компания", 422)
    planned = _date(next_date, today, "дату повторного выезда", min_ahead=1)
    _free_day(con, user_id, planned, today, t)
    _close_visit(con, task_id, no, "not_solved", (stamp + note)[:2000], today)
    _visit(con, task_id, no + 1, planned, today)
    if file_ids:
        con.execute(text(
            "UPDATE t_files SET visit_no = :n WHERE file_id = :f AND task_id = :t AND visit_no IS NULL"),
            [{"n": no, "f": fid, "t": task_id} for fid in file_ids])
    return set_status(con, task_id, "in_work", today, user_id, "manual", kind="not_solved", visit_no=no + 1,
                      visit_planned=iso(planned), visited_at=t["visited_at"] or iso(today), result_text=note[:2000],
                      reason=f"{stamp}не решено: {note[:300]}. Повторный выезд {planned.strftime('%d.%m.%Y')}")


def no_visit(con, task_id: int, user_id: int, today: date, reason: str, visit_date) -> dict:
    """Из «Неизвестно»: выезда не было — причина и новая дата. Номер выезда не растёт: тот выезд не состоялся."""
    t = _own(con, task_id, user_id, ("unknown",))
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise TaskError("Напишите, почему выезда не было", 422)
    planned = _date(visit_date, today, "новую дату выезда")
    _free_day(con, user_id, planned, today, t)
    no = int(t["visit_no"] or 1)
    _close_visit(con, task_id, no, "missed", reason[:2000], today)
    _visit(con, task_id, no, planned, today)
    return set_status(con, task_id, "in_work", today, user_id, "manual", kind="no_visit", visit_planned=iso(planned),
                      reason=f"выезда не было: {reason[:300]}. Новая дата {planned.strftime('%d.%m.%Y')}")


def mark_unknown(con, today: date) -> int:
    """День выезда прошёл, а итог не отмечен — заявка становится «Неизвестно». Возвращает число таких заявок."""
    late = [dict(r) for r in con.execute(text(
        "SELECT task_id, visit_no, visit_planned FROM t_tasks WHERE status = 'in_work' AND visit_planned IS NOT NULL "
        "AND visit_planned < :d"), {"d": iso(today)}).mappings()]
    for t in late:
        when = day(t["visit_planned"])
        con.execute(text("UPDATE t_visits SET outcome = 'unknown' WHERE visit_id = (SELECT MAX(visit_id) FROM t_visits "
                         "WHERE task_id = :t AND no = :n) AND outcome IS NULL"), {"t": t["task_id"], "n": int(t["visit_no"] or 1)})
        set_status(con, int(t["task_id"]), "unknown", today, None, "system",
                   reason=f"в день выезда {when.strftime('%d.%m.%Y')} инспектор не отметил, решена ли проблема: "
                          "возможно, забыл отметиться или не приехал")
    return len(late)


def visits_of(con, task_id: int) -> list[dict]:
    return [dict(r) for r in con.execute(text("SELECT no, planned_for, arrived_at, outcome, note FROM t_visits WHERE task_id = :t ORDER BY no"),
                                         {"t": task_id}).mappings()]


VISIT_OUTCOMES = {"solved": "решено", "not_solved": "не решено", "unknown": "неизвестно", "missed": "выезда не было"}


def calendar(con, user_id: int, start: date, days: int = 14, today: date | None = None) -> list[dict]:
    """Календарь выездов инспектора с дня start: по дням, первые выезды и повторные отдельно.

    Сегодня и дальше — назначенные выезды. Прошлые дни — выезды из истории (t_visits) с исходом:
    решено, не решено, неизвестно, выезда не было; у строки прошлого выезда есть visit_outcome.
    Выезд, итог которого не отметили в его день, остаётся на своей дате как «неизвестно», а не
    переезжает в сегодня. Отменённые из-за отсутствия выезды в календарь не попадают."""
    today = today or start
    end = start + timedelta(days=days - 1)
    planned = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE assignee_id = :u AND status = 'in_work' AND visit_planned >= :a AND visit_planned <= :b"),
        {"u": user_id, "a": iso(max(start, today)), "b": iso(end)}).mappings()]
    past: list[dict] = []
    if start < today:
        tasks: dict[int, dict] = {}
        for v in con.execute(text(
                "SELECT v.task_id, v.no, v.planned_for, v.arrived_at, v.outcome, v.note FROM t_visits v "
                "JOIN t_tasks t ON t.task_id = v.task_id WHERE t.assignee_id = :u AND v.outcome IN "
                "('solved', 'not_solved', 'unknown', 'missed') ORDER BY v.visit_id"), {"u": user_id}).mappings():
            # состоявшийся выезд стоит на дне, когда отмечен итог; несостоявшийся — на дне, на который был назначен
            when = day(v["arrived_at"] if v["outcome"] in ("solved", "not_solved") and v["arrived_at"] else v["planned_for"])
            if when is None or not start <= when < today or when > end:
                continue
            tid = int(v["task_id"])
            if tid not in tasks:
                tasks[tid] = task_row(con, tid)
            past.append({**tasks[tid], "visit_no": int(v["no"] or 1), "visit_planned": iso(when),
                         "visit_outcome": v["outcome"], "visit_outcome_name": VISIT_OUTCOMES[v["outcome"]], "visit_note": v["note"]})
    out = []
    for n in range(days):
        d = start + timedelta(days=n)
        mine = [r for r in (past if d < today else planned) if day(r["visit_planned"]) == d]
        mine.sort(key=lambda r: (-priority(r, today), r["task_id"]))
        out.append({"date": iso(d), "workday": is_workday(d),
                    "first": [r for r in mine if int(r["visit_no"] or 1) <= 1],
                    "repeat": [r for r in mine if int(r["visit_no"] or 1) > 1]})
    return out


CALENDAR_VIEWS = ("grid", "list")


def calendar_view(con, user_id: int) -> str:
    v = con.execute(text("SELECT calendar_view FROM t_inspectors WHERE user_id = :u"), {"u": user_id}).scalar()
    return v if v in CALENDAR_VIEWS else "grid"


def set_calendar_view(con, user_id: int, view: str) -> str:
    """Вид календаря закрепляется за инспектором: откроет с другого компьютера — увидит так же."""
    if view not in CALENDAR_VIEWS:
        raise TaskError("Вид календаря: grid или list", 422)
    con.execute(text("INSERT OR IGNORE INTO t_inspectors (user_id) VALUES (:u)"), {"u": user_id})
    con.execute(text("UPDATE t_inspectors SET calendar_view = :v WHERE user_id = :u"), {"v": view, "u": user_id})
    return view


def cant(con, task_id: int, user_id: int, today: date, comment: str) -> dict:
    """«Не успеваю»: комментарий обязателен, заявка остаётся у инспектора, решает администратор."""
    comment = (comment or "").strip()
    if len(comment) < 5:
        raise TaskError("Напишите, почему не успеваете", 422)
    _own(con, task_id, user_id, OPEN)
    n = con.execute(text("SELECT COUNT(*) FROM t_events WHERE kind = 'cant' AND actor_id = :u AND day = :d"),
                    {"u": user_id, "d": iso(today)}).scalar() or 0
    if n >= CANT_PER_DAY:
        raise TaskError(f"Сегодня вы уже сообщили «не успеваю» по {CANT_PER_DAY} заявкам. Обратитесь к администратору")
    con.execute(text("UPDATE t_tasks SET cant_comment = :c, cant_at = :d WHERE task_id = :t"),
                {"c": comment[:1000], "d": iso(today), "t": task_id})
    log_event(con, task_id, "cant", user_id, "manual", comment[:1000], today=today)
    return task_row(con, task_id)


def set_points(con, task_id: int, points: int, today: date, actor_id: int) -> dict:
    if not 1 <= int(points) <= 6:
        raise TaskError("Баллы — от 1 до 6", 422)
    t = task_row(con, task_id)
    if not t:
        raise TaskError("Заявка не найдена", 404)
    con.execute(text("UPDATE t_tasks SET points_manual = :p WHERE task_id = :t"), {"p": int(points), "t": task_id})
    log_event(con, task_id, "points_changed", actor_id, "manual", f"{t['points_manual'] or t['points']} → {int(points)}", today=today)
    return task_row(con, task_id)


def replan(con, user_id: int, today: date, capacity: int | None = None) -> list[dict]:
    """План инспектора на сегодня с учётом сдвигов: запоминает, что стояло в «сегодня», и отмечает первый сдвиг."""
    if capacity is None:
        capacity = con.execute(text("SELECT capacity FROM t_inspectors WHERE user_id = :u"), {"u": user_id}).scalar() or CAPACITY
    rows = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE assignee_id = :u AND status IN ('assigned', 'in_work', 'unknown')"), {"u": user_id}).mappings()]
    out = plan(rows, int(capacity), today)
    for r in out:
        po = day(r.get("planned_on"))
        if r["bucket"] == "today":
            if po != today:
                con.execute(text("UPDATE t_tasks SET planned_on = :d WHERE task_id = :t"), {"d": iso(today), "t": r["task_id"]})
        elif po and not r.get("first_postponed_at") and r["status"] == "assigned":
            # стояла в «сегодня» раньше, а теперь нет — её сдвинули
            con.execute(text("UPDATE t_tasks SET first_postponed_at = :d WHERE task_id = :t"), {"d": iso(today), "t": r["task_id"]})
            log_event(con, r["task_id"], "postponed", None, "system", today=today)
            r["first_postponed_at"] = iso(today)
    return out


def tick(con, today: date) -> dict:
    """Что происходит само с наступлением дня: истёк срок ответа — заявка идёт инспектору;
    заявку не по теме не перенаправили за 7 дней — отвечаем сами."""
    late = [int(r[0]) for r in con.execute(text(
        "SELECT task_id FROM t_tasks WHERE status = 'review' AND out_of_scope = 0 AND answer_until < :d"), {"d": iso(today)})]
    own = [int(r[0]) for r in con.execute(text(
        "SELECT task_id FROM t_tasks WHERE status = 'review' AND out_of_scope = 1 AND redirect_until < :d"), {"d": iso(today)})]
    if own:
        con.execute(text(f"UPDATE t_tasks SET self_answer = 1 WHERE task_id IN ({', '.join(map(str, own))})"))
    n = 0
    try:
        if late:
            n += promote(con, late, today, None, "system", reason="за 3 рабочих дня никто не ответил")["promoted"]
        if own:
            n += promote(con, own, today, None, "system", reason="не перенаправлена за 7 дней — отвечаем сами")["promoted"]
    except TaskError:
        pass                                   # инспекторов нет — заявки ждут на рассмотрении
    # отсутствие со сроком закончилось — инспектор снова на месте
    con.execute(text("UPDATE t_inspectors SET absent = 0, absent_kind = NULL, absent_from = NULL, absent_until = NULL, "
                     "absent_reason = NULL WHERE absent_until IS NOT NULL AND absent_until < :d"), {"d": iso(today)})
    return {"promoted": n, "unknown": mark_unknown(con, today)}


# ------------------------------------------------------------------ создание заявок из обращений
def _columns(con, table: str) -> set[str]:
    return {r[1] for r in con.execute(text(f"PRAGMA table_info({table})"))}


def source_appeals(con, since: date, until: date, only: int | None = None) -> list[dict]:
    """Обращения, из которых делаются заявки. Работает и в настоящем, и в вымышленном городе.
    only — взять одно обращение по номеру, не глядя на даты."""
    ac, hc = _columns(con, "appeals"), _columns(con, "houses")
    grp = "a.group_code" if "group_code" in ac else "NULL"
    mun = "COALESCE(a.municipality, h.district)" if "municipality" in ac else "h.district"
    addr = "COALESCE(h.address, a.raw_address)" if "address" in hc else "a.raw_address"
    street = "h.street" if "street" in hc else "NULL"
    from . import districts as DS                      # noqa: PLC0415 — справочник «улица → район»
    DS.ensure(con)
    where = DS.lookup(con)
    rows = con.execute(text(
        f"SELECT a.appeal_id, a.day, a.house_id, {mun} AS municipality, {grp} AS group_code, a.topic, a.channel, "
        f"a.text, {addr} AS address, {street} AS street FROM appeals a LEFT JOIN houses h ON h.house_id = a.house_id "
        f"WHERE {'a.appeal_id = :only' if only is not None else 'a.day >= :a AND a.day <= :b'} "
        f"AND a.appeal_id NOT IN (SELECT appeal_id FROM t_tasks) "
        f"ORDER BY a.day, a.appeal_id"), {"a": iso(since), "b": iso(until), "only": only}).mappings().all()
    demo = rules()["demo_groups"]
    out = []
    for r in rows:
        d = dict(r)
        d["day"] = str(d["day"])[:10]
        if not d["group_code"]:
            d["group_code"] = demo.get(d.get("topic") or "other", "other")
        d["district"] = where.get(d.get("municipality"), d.pop("street", None))
        out.append(d)
    return out


def new_task(a: dict, repeated: bool = False, returned: bool = False) -> dict:
    """Заявка из обращения: оценки и сроки. Состояние — «на рассмотрении»."""
    from .redirect import matches_keywords

    created = day(a["day"])
    description = a.get("text") or ""
    g = grade(description, a["group_code"], repeated=repeated)
    sev = min(5, g.severity + 1) if returned and g.severity < 4 else g.severity
    # слова «не по теме» не уводят из общего списка серьёзные заявки: аварию и угрозу людям должен увидеть администратор
    oos = a["group_code"] in rules()["out_of_scope"] or (g.severity < 4 and matches_keywords(description))
    return {
        "appeal_id": int(a["appeal_id"]), "house_id": a.get("house_id"), "municipality": a.get("municipality"),
        "address": a.get("address"), "group_code": a["group_code"], "channel": a.get("channel"), "status": "review",
        "severity": sev, "severity_evidence": g.evidence, "norm_key": g.norm_key, "points": g.points, "class": g.cls,
        "out_of_scope": int(oos), "returned": int(returned), "created_at": iso(created),
        "answer_until": iso(add_workdays(created, ANSWER_DAYS)),
        "due_at": iso(created + timedelta(days=DUE_DAYS)), "district": a.get("district"),
        "redirect_until": iso(created + timedelta(days=REDIRECT_DAYS)) if oos else None,
    }


INSERT_TASK = (
    "INSERT INTO t_tasks (appeal_id, house_id, municipality, address, group_code, channel, status, severity, "
    "severity_evidence, norm_key, points, class, out_of_scope, returned, self_answer, created_at, answer_until, "
    "redirect_until, promoted_at, due_at, visit_due, visited_at, assignee_id, assigned_at, started_at, done_at, "
    "closed_at, result, result_text, withdrawn_by, close_reason, applicant_email, district, visit_planned, visit_no, "
    "arrived_at) VALUES (:appeal_id, :house_id, "
    ":municipality, :address, :group_code, :channel, :status, :severity, :severity_evidence, :norm_key, :points, "
    ":class, :out_of_scope, :returned, :self_answer, :created_at, :answer_until, :redirect_until, :promoted_at, "
    ":due_at, :visit_due, :visited_at, :assignee_id, :assigned_at, :started_at, :done_at, :closed_at, :result, "
    ":result_text, :withdrawn_by, :close_reason, :applicant_email, :district, :visit_planned, :visit_no, :arrived_at)"
)
TASK_DEFAULTS = dict(self_answer=0, promoted_at=None, due_at=None, visit_due=None, visited_at=None, assignee_id=None,
                     assigned_at=None, started_at=None, done_at=None, closed_at=None, result=None, result_text=None,
                     withdrawn_by=None, close_reason=None, applicant_email=None, district=None, visit_planned=None,
                     visit_no=0, arrived_at=None)


def _recent_closed(con) -> dict:
    """(дом, группа) → последняя дата закрытия ответом «решено» или «принято»."""
    return {(r[0], r[1]): r[2] for r in con.execute(text(
        "SELECT house_id, group_code, MAX(COALESCE(closed_at, done_at)) FROM t_tasks WHERE status IN ('resolved_reply', 'accepted', 'done') "
        "AND house_id IS NOT NULL GROUP BY house_id, group_code"))}


def _repeat_counts(con, since: date) -> dict:
    return {(r[0], r[1]): int(r[2]) for r in con.execute(text(
        "SELECT house_id, group_code, COUNT(*) FROM t_tasks WHERE house_id IS NOT NULL AND created_at >= :d "
        "GROUP BY house_id, group_code"), {"d": iso(since)})}


def sync(con, today: date, on_created=None) -> int:
    """Новые обращения → заявки «на рассмотрении». Возвращает число созданных."""
    last = con.execute(text("SELECT MAX(created_at) FROM t_tasks")).scalar()
    since = day(last) if last else today - timedelta(days=WINDOW_DAYS)
    fresh = source_appeals(con, since, today)
    if not fresh:
        return 0
    closed, counts = _recent_closed(con), _repeat_counts(con, today - timedelta(days=90))
    n = 0
    for a in fresh:
        key = (a.get("house_id"), a["group_code"])
        prev = closed.get(key) if a.get("house_id") is not None else None
        returned = bool(prev and 0 <= (day(a["day"]) - day(prev)).days <= RETURN_DAYS)
        t = {**TASK_DEFAULTS, **new_task(a, repeated=counts.get(key, 0) >= 2, returned=returned)}
        res = con.execute(text(INSERT_TASK), t)
        t["task_id"] = int(res.lastrowid)
        log_event(con, t["task_id"], "created", today=today)
        counts[key] = counts.get(key, 0) + 1
        if on_created and not t["out_of_scope"]:
            on_created(con, t)
        n += 1
    return n


def create_task(con, a: dict, today: date, on_created=None, applicant_email: str | None = None) -> dict:
    """Одна заявка из одного обращения — для приёма из внешних систем (intake.py). Те же правила, что в sync."""
    hid, grp, created = a.get("house_id"), a["group_code"], day(a["day"])
    prev, n = None, 0
    if hid is not None:
        prev = con.execute(text("SELECT MAX(COALESCE(closed_at, done_at)) FROM t_tasks WHERE status IN ('resolved_reply', 'accepted', 'done') "
                                "AND house_id = :h AND group_code = :g"), {"h": hid, "g": grp}).scalar()
        n = con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE house_id = :h AND group_code = :g AND created_at >= :d"),
                        {"h": hid, "g": grp, "d": iso(today - timedelta(days=90))}).scalar() or 0
    returned = bool(prev and 0 <= (created - day(prev)).days <= RETURN_DAYS)
    t = {**TASK_DEFAULTS, **new_task(a, repeated=n >= 2, returned=returned), "applicant_email": applicant_email}
    t["task_id"] = int(con.execute(text(INSERT_TASK), t).lastrowid)
    log_event(con, t["task_id"], "created", today=today)
    if on_created and not t["out_of_scope"]:
        on_created(con, t)
    return t


# ------------------------------------------------------------------ данные для показа
DEMO_INSPECTORS = (
    ("inspektor1@anisim-site.ru", "Инспектор Орлова Н. В.", "Калининград"),
    ("inspektor2@anisim-site.ru", "Инспектор Гусев П. А.", "Калининград"),
    ("inspektor3@anisim-site.ru", "Инспектор Лебедева О. С.", "Зеленоградский округ;Светлогорский округ"),
    ("inspektor4@anisim-site.ru", "Инспектор Соколов Д. И.", "Гурьевский округ;Гвардейский округ"),
    ("inspektor5@anisim-site.ru", "Инспектор Воронина Е. М.", "Советский округ;Неманский округ"),
    ("inspektor6@anisim-site.ru", "Инспектор Журавлёв А. К.", "Балтийский округ;Светловский округ"),
)


def seed_demo(con, today: date, letters_to: str | None = None) -> dict:
    """Наполняет пустые t_* состоянием «как будто система работала последние 40 дней».

    В наборе заказчика нет статусов, писем и ответов, поэтому ответы расставляются по фиксированному
    правилу от номера обращения, а закрытие заявок инспекторами проигрывается по дням. Писем не отправляет.
    """
    apps = source_appeals(con, today - timedelta(days=WINDOW_DAYS), today)
    insp = inspectors(con, today, with_load=False)
    if not apps:
        return {"tasks": 0}
    tasks, letters, events, visits = [], [], [], []
    closed: dict = {}
    counts: dict = {}
    stamp = datetime.now().isoformat(timespec="seconds")

    def ev(i, kind, d, reason=None, to_user=None, actor=None, source="system"):
        events.append({"i": i, "at": stamp, "day": iso(d), "a": actor, "s": source, "k": kind, "to": to_user, "r": reason})

    for a in apps:
        key = (a.get("house_id"), a["group_code"])
        created = day(a["day"])
        prev = closed.get(key) if a.get("house_id") is not None else None
        returned = bool(prev and 0 <= (created - prev).days <= RETURN_DAYS)
        t = {**TASK_DEFAULTS, **new_task(a, repeated=counts.get(key, 0) >= 2, returned=returned)}
        t["applicant_email"] = letters_to
        counts[key] = counts.get(key, 0) + 1
        i = len(tasks)
        tasks.append(t)
        h = (int(a["appeal_id"]) * 2654435761) % 100
        if t["out_of_scope"]:
            when = created + timedelta(days=1 + h % 6)
            if h < 80 and when <= today:
                t.update(status="redirected", closed_at=iso(when))
                ev(i, "redirected", when, source="manual")
            elif day(t["redirect_until"]) < today:
                t.update(self_answer=1, _promote=day(t["redirect_until"]) + timedelta(days=1),
                         _why="не перенаправлена за 7 дней — отвечаем сами")
            continue
        until = day(t["answer_until"])
        letter = {"i": i, "k": "municipality", "e": letters_to, "c": iso(created), "s": iso(created), "u": iso(until),
                  "r": "none", "ra": None, "rs": None}
        letters.append(letter)
        when = add_workdays(created, 1 + h % 2)
        if h < 30 and when <= today:
            reply = "solved" if h < 12 else "accepted" if h < 22 else "not_solved"
            letter.update(r=reply, ra=iso(when), rs="agent")
            ev(i, "reply", when, f"муниципалитет: {REPLY_NAMES[reply]}", source="agent")
            if reply == "not_solved":
                t.update(_promote=when, _why="муниципалитет ответил «не решено»")
            else:
                t.update(status="resolved_reply" if reply == "solved" else "accepted", closed_at=iso(when))
                if a.get("house_id") is not None:
                    closed[key] = when
        elif until < today:
            t.update(_promote=until + timedelta(days=1), _why="за 3 рабочих дня никто не ответил")

    # проигрываем работу инспекторов по дням: передача → распределение → закрытие по плану
    by_day: dict[date, list[int]] = {}
    for i, t in enumerate(tasks):
        if t.get("_promote"):
            by_day.setdefault(min(t["_promote"], today), []).append(i)
    pool = {x.user_id: x for x in insp}
    held: dict[int, list[int]] = {u: [] for u in pool}
    d = min(by_day) if by_day else today
    # в городе, где обращений намного больше, чем успевают инспекторы, закрываем быстрее — иначе очередь для показа бессмысленна
    inflow = sum(tasks[i]["points"] for idx in by_day.values() for i in idx) / max((today - d).days, 1)
    boost = max(0, round(0.85 * inflow * 7 / 5 / max(len(pool), 1)) - CAPACITY)
    while d <= today and pool:
        idx = by_day.get(d, [])
        if idx:
            batch = [{"task_id": i, "house_id": tasks[i]["house_id"], "class": tasks[i]["class"],
                      "severity": tasks[i]["severity"], "points": tasks[i]["points"]} for i in idx]
            for i, uid, why_ in distribute(batch, list(pool.values())):
                t = tasks[i]
                t.update(status="assigned", promoted_at=iso(d), assigned_at=iso(d), assignee_id=uid,
                         visit_due=iso(d + timedelta(days=VISIT_DAYS)))
                ev(i, "promoted", d, t.pop("_why", None))
                ev(i, "assigned", d, why_, to_user=uid)
                held[uid].append(i)
        if d < today and is_workday(d):
            for uid, mine in held.items():
                if not mine:
                    continue
                rows = plan([dict(tasks[i], task_id=i) for i in mine], pool[uid].capacity, d)
                budget = pool[uid].capacity - 2 + (uid + d.toordinal()) % 3 + boost      # в день закрывает 6–8 баллов
                for r in rows:
                    if budget < r["pts"] or (r["bucket"] != "today" and not boost):
                        continue
                    i = r["task_id"]
                    t = tasks[i]
                    budget -= r["pts"]
                    # каждая пятая заявка решена со второго выезда: первый кончился предписанием
                    first = max(day(t["assigned_at"]), d - timedelta(days=7)) if t["appeal_id"] % 5 == 0 and day(t["assigned_at"]) < d else d
                    if first < d:
                        visits.append({"i": i, "no": 1, "p": iso(first), "a": iso(first), "o": "not_solved",
                                       "n": "Нарушение подтверждено, управляющей компании выдано предписание."})
                        visits.append({"i": i, "no": 2, "p": iso(d), "a": iso(d), "o": "solved", "n": "Предписание исполнено."})
                    else:
                        visits.append({"i": i, "no": 1, "p": iso(d), "a": iso(d), "o": "solved", "n": "Нарушение устранено."})
                    t.update(status="done", done_at=iso(d), closed_at=iso(d), started_at=iso(first), visited_at=iso(first),
                             visit_planned=iso(d), visit_no=2 if first < d else 1, arrived_at=iso(d), result="solved",
                             result_text="Нарушение устранено, заявителю дан ответ.")
                    ev(i, "done", d, "проблема решена", actor=uid, source="manual")
                    mine.remove(i)
                    pool[uid].load -= r["pts"]
                    pool[uid].by_class[t["class"]] -= 1
                    if t["house_id"] is not None and not any(tasks[j]["house_id"] == t["house_id"] for j in mine):
                        pool[uid].houses.discard(t["house_id"])
        d += timedelta(days=1)

    # просрочки в учебных данных инспектора нет: заявки, у которых истёк общий срок, закрыты накануне
    eve = today - timedelta(days=1)
    while not is_workday(eve):
        eve -= timedelta(days=1)
    for uid, mine in held.items():
        for i in [i for i in mine if day(tasks[i]["due_at"]) <= today]:
            t = tasks[i]
            when = max(eve, day(t["assigned_at"]))
            visits.append({"i": i, "no": 1, "p": iso(when), "a": iso(when), "o": "solved", "n": "Нарушение устранено."})
            t.update(status="done", done_at=iso(when), closed_at=iso(when), started_at=iso(when), visited_at=iso(when),
                     visit_planned=iso(when), visit_no=1, result="solved", result_text="Нарушение устранено, заявителю дан ответ.")
            ev(i, "done", when, "проблема решена", actor=uid, source="manual")
            mine.remove(i)

    # часть заявок уже взята в работу: выезды на сегодня (первый и повторный) и несколько на ближайшие дни
    for uid, mine in held.items():
        rows = [r for r in plan([dict(tasks[i], task_id=i) for i in mine], pool[uid].capacity, today)]
        for n, r in enumerate(rows[:7]):
            i = r["task_id"]
            t = tasks[i]
            since = day(t["assigned_at"])
            if n == 0 and since < today - timedelta(days=3):           # повторный выезд на сегодня
                first = today - timedelta(days=3)
                visits.append({"i": i, "no": 1, "p": iso(first), "a": iso(first), "o": "not_solved",
                               "n": "Нарушение подтверждено, управляющей компании выдано предписание."})
                visits.append({"i": i, "no": 2, "p": iso(today), "a": None, "o": None, "n": None})
                t.update(status="in_work", started_at=iso(first), visited_at=iso(first), visit_planned=iso(today), visit_no=2,
                         result_text="Нарушение подтверждено, управляющей компании выдано предписание.")
                ev(i, "not_solved", first, f"не решено. Повторный выезд {today.strftime('%d.%m.%Y')}", actor=uid, source="manual")
                continue
            planned = today + timedelta(days=(0, 0, 1, 1, 2, 2, 3)[n])      # на день — не больше трёх выездов
            planned = max(planned, since)
            visits.append({"i": i, "no": 1, "p": iso(planned), "a": None, "o": None, "n": None})
            t.update(status="in_work", started_at=iso(min(since, today)), visit_planned=iso(planned), visit_no=1)
            ev(i, "started", min(since, today), f"выезд назначен на {planned.strftime('%d.%m.%Y')}", actor=uid, source="manual")

    # и пропущенного «выезда к 4-му дню» тоже нет: у оставшихся открытых заявок желаемый срок выезда — не раньше сегодняшнего
    for mine in held.values():
        for n, i in enumerate(mine):
            if tasks[i]["visit_due"] and day(tasks[i]["visit_due"]) < today:
                tasks[i]["visit_due"] = iso(today + timedelta(days=n % 3))

    ids = []
    for t in tasks:
        t.pop("_promote", None)
        t.pop("_why", None)
        ids.append(int(con.execute(text(INSERT_TASK), t).lastrowid))
    if letters:
        con.execute(text(
            "INSERT INTO t_letters (task_id, to_kind, to_email, subject, created_at, sent_at, answer_until, reply, reply_at, "
            "reply_source) VALUES (:t, :k, :e, :subj, :c, :s, :u, :r, :ra, :rs)"),
            [{**x, "t": ids[x["i"]], "subj": f"[Домовой #{ids[x['i']]} mun] Обращение жителя"} for x in letters])
    if events:
        con.execute(text(
            "INSERT INTO t_events (task_id, at, day, actor_id, source, kind, to_user, reason) "
            "VALUES (:t, :at, :day, :a, :s, :k, :to, :r)"), [{**e, "t": ids[e["i"]]} for e in events])
    if visits:
        con.execute(text("INSERT INTO t_visits (task_id, no, planned_for, arrived_at, outcome, note, created_at) "
                         "VALUES (:t, :no, :p, :a, :o, :n, :p)"), [{**v, "t": ids[v["i"]]} for v in visits])
    return {"tasks": len(tasks), "inspectors": len(pool)}
