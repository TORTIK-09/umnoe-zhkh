"""Выгрузка в Excel из помощника: список заявок по тем же условиям, что в ответе, нагрузка по инспекторам, сводка.

В файл попадает только то, что роли и так видно: инспектору — его заявки. Почты и имён заявителей в файле нет.
"""
from __future__ import annotations

import io
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from . import assistant as AS
from . import load as LD
from . import tasks as T

MAX_ROWS = 5000
HEAD_FILL = PatternFill("solid", fgColor="E9DFCB")
ADMINS = ("administrator", "admin")


def _sheet(wb: Workbook, title: str, note: str, heads: list[str], rows: list[list], widths: list[int]):
    ws = wb.create_sheet(title[:31])
    ws.append([note])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([])
    ws.append(heads)
    for c in ws[3]:
        c.font = Font(bold=True)
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"
    if rows:
        ws.auto_filter.ref = f"A3:{get_column_letter(len(heads))}{3 + len(rows)}"
    return ws


def _d(v) -> date | None:
    return T.day(v) if v else None


def tasks_book(con, role: str, user_id: int, today: date, f: dict) -> tuple[str, bytes, int]:
    rows, head = AS.run_filter(con, role, user_id, today, dict(f), raw=True)
    rows = rows[:MAX_ROWS]
    who = {int(r[0]): r[1] for r in con.execute(text("SELECT user_id, full_name FROM portal_users"))}
    data = []
    for t in rows:
        left = (T.day(t["due_at"]) - today).days if t.get("due_at") and t["status"] in T.OPEN else None
        data.append([
            int(t["task_id"]), t["address"] or "", t["municipality"] or "", t.get("district") or "", T.group_name(t["group_code"]),
            int(t["severity"]), T.SEVERITY_NAMES.get(int(t["severity"]), ""), T.STATUS_NAMES.get(t["status"], t["status"]),
            _d(t["created_at"]), _d(t.get("answer_until")) if t["status"] == "review" else _d(t.get("due_at")), left,
            _d(t.get("visit_planned")) if t["status"] in ("in_work", "unknown") else None,
            who.get(int(t["assignee_id"])) if t.get("assignee_id") else "", _d(t.get("done_at") or t.get("closed_at")),
        ])
    wb = Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, "Заявки", f"{head} — {len(rows)}. Выгружено {today.strftime('%d.%m.%Y')}.",
                ["№", "Адрес", "Округ", "Район", "Тема", "Серьёзность", "Серьёзность словами", "Состояние", "Поступила", "Срок",
                 "Дней до срока", "Выезд", "Инспектор", "Закрыта"], data, [8, 42, 24, 22, 28, 12, 18, 22, 12, 12, 10, 12, 30, 12])
    for row in ws.iter_rows(min_row=4, min_col=9, max_col=14):
        for c in row:
            if isinstance(c.value, date):
                c.number_format = "DD.MM.YYYY"
    buf = io.BytesIO()
    wb.save(buf)
    return f"zayavki-{today.isoformat()}.xlsx", buf.getvalue(), len(rows)


def load_book(con, today: date) -> tuple[str, bytes, int]:
    rows = sorted(LD.overview(con, today), key=lambda r: -r["days"])
    data = [[r["name"], r["tasks"], r["in_work"], r["unknown"], r["overdue"], r["burning"], r["cant"], r["days"], r["capacity"],
             "да" if r["overloaded"] else "", r["done_week"], r["done_month"], "да" if r["absent"] else "",
             ", ".join(r["districts"] or r["territories"])] for r in rows]
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Нагрузка", f"Нагрузка по инспекторам на {today.strftime('%d.%m.%Y')}.",
           ["Инспектор", "Открытых заявок", "В работе", "Без отметки о выезде", "Просрочено", "Срок горит", "«Не успеваю»",
            "Работы, дней", "Норма, ед. в день", "Перегружен сегодня", "Закрыто за 7 дней", "Закрыто за 30 дней", "Отсутствует",
            "Закреплено"], data, [34, 12, 10, 14, 12, 10, 12, 10, 10, 12, 12, 12, 12, 40])
    buf = io.BytesIO()
    wb.save(buf)
    return f"nagruzka-{today.isoformat()}.xlsx", buf.getvalue(), len(rows)


def stats_book(con, today: date) -> tuple[str, bytes, int]:
    wb = Workbook()
    wb.remove(wb.active)
    by_status = [[T.STATUS_NAMES.get(s, s) + (" (не по теме)" if o else ""), int(n)] for s, o, n in con.execute(text(
        "SELECT status, out_of_scope AND status = 'review', COUNT(*) FROM t_tasks GROUP BY 1, 2 ORDER BY 3 DESC"))]
    _sheet(wb, "Состояния", f"Заявки по состояниям на {today.strftime('%d.%m.%Y')}.", ["Состояние", "Заявок"], by_status, [36, 12])
    topics = [[T.group_name(g), int(a or 0), int(b or 0), int(c or 0), int(d or 0)] for g, a, b, c, d in con.execute(text(
        "SELECT group_code, SUM(status = 'review'), SUM(status IN ('assigned', 'in_work', 'unknown')), "
        "SUM(severity >= 4 AND status IN ('review', 'assigned', 'in_work', 'unknown')), COUNT(*) FROM t_tasks GROUP BY 1 ORDER BY 5 DESC"))]
    _sheet(wb, "Темы", "Заявки по темам.", ["Тема", "На рассмотрении", "У инспекторов", "Из них серьёзных", "Всего за всё время"],
           topics, [34, 16, 16, 16, 18])
    since = today - timedelta(days=29)
    came = dict(con.execute(text("SELECT created_at, COUNT(*) FROM t_tasks WHERE created_at >= :d GROUP BY 1"), {"d": T.iso(since)}).fetchall())
    done = dict(con.execute(text("SELECT done_at, COUNT(*) FROM t_tasks WHERE status = 'done' AND done_at >= :d GROUP BY 1"),
                            {"d": T.iso(since)}).fetchall())
    days = [[since + timedelta(days=i), int(came.get(T.iso(since + timedelta(days=i)), 0)), int(done.get(T.iso(since + timedelta(days=i)), 0))]
            for i in range(30)]
    ws = _sheet(wb, "По дням", "Поступило и закрыто инспекторами за 30 дней.", ["День", "Поступило", "Закрыто инспекторами"], days, [14, 12, 22])
    for (c,) in ws.iter_rows(min_row=4, min_col=1, max_col=1):
        c.number_format = "DD.MM.YYYY"
    buf = io.BytesIO()
    wb.save(buf)
    return f"svodka-{today.isoformat()}.xlsx", buf.getvalue(), 30


def build(con, role: str, user_id: int, today: date, spec: dict) -> tuple[str, bytes, int]:
    """spec — то, что помощник вернул в поле export. Возвращает (имя файла, содержимое, число строк)."""
    what = spec.get("what") if isinstance(spec, dict) else None
    if role not in ("worker",) + ADMINS:
        raise T.TaskError("Выгрузка доступна только сотрудникам", 403)
    if what == "tasks":
        f = spec.get("f") if isinstance(spec.get("f"), dict) else {}
        f = {k: v for k, v in f.items() if k in AS.FILTER_KEYS and isinstance(v, (str, int))}
        if role == "worker":
            f.pop("insp", None)                                   # инспектор выгружает только своё
        return tasks_book(con, role, user_id, today, f)
    if what in ("load", "stats") and role not in ADMINS:
        raise T.TaskError("Эта выгрузка доступна только администраторам", 403)
    if what == "load":
        return load_book(con, today)
    if what == "stats":
        return stats_book(con, today)
    raise T.TaskError("Такой выгрузки нет", 422)
