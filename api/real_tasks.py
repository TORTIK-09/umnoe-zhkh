"""API заявок инспектора (спека 4, часть 1): список инспектора и список «На рассмотрении».

Части «Письма», «Не по теме» и «Нагрузка» лежат в своих файлах real_letters.py, real_redirect.py,
real_load.py и получают тот же ctx. Роль проверяет каждый маршрут — через ctx.require_user.
"""
from __future__ import annotations

import os
import re
import threading
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import districts as DS
from domovoy.real import holidays as H
from domovoy.real import tasks as T
from domovoy.real import workdays as W
from domovoy.real.workdays import is_workday

ADMINS = ("administrator", "admin")
INSPECTOR = ("worker",)
STAFF = INSPECTOR + ADMINS


def workdays_data() -> tuple[frozenset, frozenset]:
    """Нерабочие дни и рабочие субботы: свои файлы года плюс встроенный список."""
    return W.calendar()

EVENT_NAMES = {
    "created": "Заявка поступила", "letter_queued": "Подготовлено письмо", "letter_sent": "Письмо отправлено",
    "letter_skipped": "Письмо не подготовлено",
    "reply": "Пришёл ответ", "promoted": "Передана инспекторам", "assigned": "Назначена инспектору",
    "moved": "Передана другому инспектору", "postponed": "Сдвинута более срочной", "pinned": "Закреплена",
    "started": "Взята в работу", "visited": "Инспектор прибыл на место", "unknown": "Итог выезда не отмечен",
    "no_visit": "Выезда не было, назначена новая дата", "cant": "Инспектор сообщил «не успеваю»",
    "file_added": "Добавлен файл", "file_removed": "Удалён файл",
    "rescheduled": "Перенесена дата выезда", "visit_cancelled": "Выезд отменён: инспектор отсутствует", "not_solved": "Проблема не решена, назначен повторный выезд",
    "done": "Закрыта инспектором", "points_changed": "Изменён объём работы", "withdrawn": "Отозвана",
    "rejected": "Отклонена", "redirected": "Запрос перенаправлен", "accident": "Закрыта: ответ по аварии на сетях",
    "check_decided": "Проверка нейросетью: решение", "resolved_reply": "Закрыта: ответили «решено»",
    "accepted": "Закрыта: исполнитель принял в работу", "scope": "Перенесена между списками",
    "applicant_email_changed": "Изменена почта заявителя",
}
CLASS_NAMES = {"paper": "ответ и бумаги", "simple": "запрос и контроль", "survey": "выезд и предписание",
               "heavy": "большое обследование"}


def register_tasks(app, eng, write_lock, J, meta: dict, d_max: date) -> None:
    demo = os.environ.get("DOMOVOY_DEMO") == "1"
    ready = {"ok": False}
    ready_lock = threading.Lock()

    def require(request: Request, roles: tuple[str, ...]) -> dict:
        return app.state.require_user(request, allowed_roles=roles)

    def setting(con, key: str, default: str = "") -> str:
        v = con.execute(text("SELECT value FROM t_settings WHERE key = :k"), {"k": key}).scalar()
        return default if v is None else str(v)

    def put_setting(con, key: str, value: str) -> None:
        con.execute(text("INSERT INTO t_settings (key, value) VALUES (:k, :v) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value"), {"k": key, "v": value})

    def today_of(con) -> date:
        """«Сегодня» системы: последний день данных плюс сдвиг, которым в показе листают дни."""
        return d_max + timedelta(days=int(setting(con, "day_shift", "0") or 0))

    def letters_to() -> str | None:
        return (os.environ.get("DOMOVOY_LETTERS_TO") or os.environ.get("SMTP_FROM") or "").strip() or None

    def on_created(con, task: dict) -> None:
        """Точка входа части «Письма»: письмо муниципалитету по новой заявке."""
        try:
            from domovoy.real import letters                      # noqa: PLC0415 — модуль появится с частью 2
        except ImportError:
            return
        hook = getattr(letters, "on_task_created", None)
        if hook:
            hook(con, task)

    def ensure_users() -> None:
        """Учебные инспекторы для показа: создаются сразу, чтобы под ними можно было войти."""
        if not demo:
            return
        with write_lock, eng.begin() as con:
            T.ensure_schema(con)
            from api.portal import _hash_password, _now_iso      # noqa: PLC0415
            have = con.execute(text("SELECT COUNT(*) FROM portal_users WHERE role = 'worker' AND active = 1")).scalar() or 0
            if have < 6:
                DS.ensure(con)
                known = [r[0] for r in con.execute(text(
                    "SELECT district FROM houses WHERE district IS NOT NULL GROUP BY district ORDER BY COUNT(*) DESC, district"))]
                names = DS.districts_of(con)
                for n, (email, name, terr) in enumerate(T.DEMO_INSPECTORS):
                    if con.execute(text("SELECT 1 FROM portal_users WHERE lower(email) = :e"), {"e": email}).first():
                        continue
                    own = [t for t in terr.split(";") if t in known]
                    if not own and known:                 # вымышленный город: свои названия муниципалитетов
                        own = [known[n % len(known)]] if n < 2 else [known[(n + 1) % len(known)], known[(n + 5) % len(known)]]
                    res = con.execute(text(
                        "INSERT INTO portal_users (email, password_hash, full_name, role, district, created_at, active) "
                        "VALUES (:e, :p, :n, 'worker', :d, :c, 1)"),
                        {"e": email, "p": _hash_password("worker123"), "n": name, "d": ";".join(dict.fromkeys(own)) or None, "c": _now_iso()})
                    # первым двум — районы большого города; остальные закреплены просто за муниципалитетом
                    mine = [d for m in own for d in names.get(m, [])]
                    if n < 2 and mine:
                        pick = mine[:1] if n == 0 else mine[1:3]
                        con.execute(text("INSERT INTO t_inspectors (user_id, districts) VALUES (:u, :d) "
                                         "ON CONFLICT(user_id) DO UPDATE SET districts = excluded.districts"),
                                    {"u": int(res.lastrowid), "d": ";".join(pick) or None})

    ensure_users()

    def ensure_ready() -> None:
        if ready["ok"]:
            return
        with ready_lock, write_lock:
            if ready["ok"]:
                return
            with eng.begin() as con:
                T.ensure_schema(con)
                from domovoy.real import accidents, checks, importer      # noqa: PLC0415 — таблицы частей спеки 5
                for part in (accidents, checks, importer):
                    part.ensure_schema(con)
                empty = not (con.execute(text("SELECT COUNT(*) FROM t_tasks")).scalar() or 0)
                today = today_of(con)
                if empty and demo:
                    T.seed_demo(con, today, letters_to())
                elif empty:
                    T.sync(con, today)                     # первый запуск: писем по старым обращениям не шлём
                    T.tick(con, today)
                put_setting(con, "last_tick", T.iso(today))
            ready["ok"] = True

    def write(fn):
        """Действие с записью: одна транзакция, ошибки расчёта — человеческим текстом."""
        ensure_ready()
        try:
            with write_lock, eng.begin() as con:
                return fn(con, today_of(con))
        except T.TaskError as e:
            raise HTTPException(e.status, str(e))

    def read(fn):
        ensure_ready()
        with eng.connect() as con:
            return fn(con, today_of(con))

    # ------------------------------------------------------------- представление заявки
    def uk_names(con, house_ids: set) -> dict:
        if not house_ids or "uk_name" not in T._columns(con, "houses"):
            return {}
        marks = ", ".join(str(int(h)) for h in house_ids)
        return {int(r[0]): r[1] for r in con.execute(text(
            f"SELECT house_id, uk_name FROM houses WHERE house_id IN ({marks}) AND uk_name IS NOT NULL"))}

    def texts(con, appeal_ids: list[int]) -> dict:
        if not appeal_ids:
            return {}
        marks = ", ".join(str(int(a)) for a in appeal_ids)
        return {int(r[0]): r[1] or "" for r in con.execute(text(f"SELECT appeal_id, text FROM appeals WHERE appeal_id IN ({marks})"))}

    def replies(con, task_ids: list[int]) -> dict:
        out: dict[int, dict] = {}
        if not task_ids:
            return out
        marks = ", ".join(str(int(t)) for t in task_ids)
        for r in con.execute(text(f"SELECT task_id, to_kind, reply FROM t_letters WHERE task_id IN ({marks}) "
                                  "AND to_kind IN ('municipality', 'uk')")).mappings():
            out.setdefault(int(r["task_id"]), {})[r["to_kind"]] = r["reply"]
        return out

    def workdays_left(until: date | None, today: date) -> int | None:
        if not until:
            return None
        n, d = 0, today
        while d < until:
            d += timedelta(days=1)
            n += 1 if is_workday(d) else 0
        return n if until >= today else -1

    def view(t: dict, today: date, txt: dict, uks: dict, rep: dict | None = None, full: bool = False) -> dict:
        sev, stale = T.effective_severity(int(t["severity"]), T.day(t["created_at"]), today)
        due, vd = T.day(t.get("due_at")), T.day(t.get("visit_due"))
        body = " ".join((txt.get(int(t["appeal_id"])) or "").split())
        pts = int(t.get("points_manual") or t["points"])
        out = {
            "task_id": int(t["task_id"]), "appeal_id": int(t["appeal_id"]),
            "house_id": int(t["house_id"]) if t.get("house_id") is not None else None,
            "address": t.get("address") or "Адрес не указан", "municipality": t.get("municipality"),
            "group": t.get("group_code"), "group_name": T.group_name(t.get("group_code")),
            "channel": t.get("channel"),
            "status": t["status"], "status_name": T.STATUS_NAMES.get(t["status"], t["status"]),
            "severity": sev, "severity_name": T.SEVERITY_NAMES[sev], "stale": stale,
            "evidence": t.get("severity_evidence"), "norm": T.norm_info(t.get("norm_key")),
            "points": pts, "class": t.get("class"), "class_name": CLASS_NAMES.get(t.get("class"), ""),
            "returned": bool(t.get("returned")), "repeat_appeal": bool(t.get("returned")), "self_answer": bool(t.get("self_answer")),
            "out_of_scope": bool(t.get("out_of_scope")),
            "created_at": t["created_at"], "answer_until": t.get("answer_until"),
            "workdays_left": workdays_left(T.day(t.get("answer_until")), today) if t["status"] == "review" else None,
            "promoted_at": t.get("promoted_at"), "due_at": t.get("due_at"),
            "days_left": (due - today).days if due else None,
            "visit_due": t.get("visit_due"), "visited_at": t.get("visited_at"),
            "visit_late": bool(t["status"] == "assigned" and vd and today > vd),
            "uk_name": uks.get(int(t["house_id"])) if t.get("house_id") is not None else None,
            "excerpt": body if full else (body[:240] + ("…" if len(body) > 240 else "")),
            "cant_comment": t.get("cant_comment"), "cant_at": t.get("cant_at"),
            "district": t.get("district"),
            "visit_planned": t.get("visit_planned"), "visit_no": int(t.get("visit_no") or 0),
            "repeat": int(t.get("visit_no") or 0) > 1, "repeat_visit": int(t.get("visit_no") or 0) > 1,
            # итог не отмечен в день выезда: что именно случилось, неизвестно
            "unknown": t["status"] == "unknown",
            "unknown_text": (f"В день назначенного выезда ({T.day(t['visit_planned']).strftime('%d.%m.%Y')}) инспектор не отметил, "
                             "устранено ли нарушение. Возможно, он забыл отметиться или не приехал.")
            if t["status"] == "unknown" and t.get("visit_planned") else None,
            "visit_overdue_days": max(0, (today - T.day(t["visit_planned"])).days) if t.get("visit_planned") and t["status"] == "unknown" else 0,
            "can_reschedule": T.can_reschedule(t, today),
            # что инспектору делать дальше: взять в работу → отметить итог
            "next_step": ("take" if t["status"] == "assigned" else "resolve") if t["status"] in T.OPEN else None,
            "last_note": t.get("result_text") if t["status"] in T.VISITING else None,
            "result": t.get("result"), "result_text": t.get("result_text"), "close_reason": t.get("close_reason"),
        }
        if rep is not None:
            r = rep.get(int(t["task_id"]), {})
            out["reply_mun"] = r.get("municipality", "none")
            out["reply_uk"] = r.get("uk", "none")
            out["reply_mun_name"] = T.REPLY_NAMES[out["reply_mun"]]
            out["reply_uk_name"] = T.REPLY_NAMES[out["reply_uk"]]
        for k in ("bucket", "pinned", "why", "position", "visit_outcome", "visit_outcome_name", "visit_note"):
            if k in t:
                out[k] = t[k]
        return out

    def decorate(con, rows: list[dict], today: date, with_replies: bool = False, full: bool = False) -> list[dict]:
        txt = texts(con, [int(r["appeal_id"]) for r in rows])
        uks = uk_names(con, {int(r["house_id"]) for r in rows if r.get("house_id") is not None})
        rep = replies(con, [int(r["task_id"]) for r in rows]) if with_replies else None
        return [view(r, today, txt, uks, rep, full) for r in rows]

    def daily_tick(con, today: date) -> None:
        if setting(con, "last_tick") != T.iso(today):
            T.sync(con, today, on_created)
            T.tick(con, today)
            from domovoy.real import load as LD                       # noqa: PLC0415
            LD.rebalance(con, today)                                  # после новой пачки — выровнять свежие заявки
            put_setting(con, "last_tick", T.iso(today))

    # ------------------------------------------------------------- инспектор
    @app.get("/api/real/tasks/my")
    def my_tasks(request: Request, municipality: str = Query(""), district: str = Query(""),
                 severity: int = Query(0, ge=0, le=5), due: str = Query("")):
        """Список инспектора: сверху выезды на сегодня (первые и повторные отдельно), затем новые, затем назначенные на другие дни."""
        sess = require(request, INSPECTOR)
        uid = int(sess["user_id"])

        def run(con, today):
            daily_tick(con, today)
            rows = T.replan(con, uid, today)
            items = decorate(con, rows, today)
            all_mun = sorted({i["municipality"] for i in items if i["municipality"]})
            all_dis = sorted({i["district"] for i in items if i["district"]})
            if municipality:
                wanted = set(T_split(municipality))
                items = [i for i in items if i["municipality"] in wanted]
            if district:
                wanted = set(T_split(district))
                items = [i for i in items if i["district"] in wanted]
            if severity:
                items = [i for i in items if i["severity"] >= severity]
            if due == "week":
                items = [i for i in items if i["days_left"] is not None and i["days_left"] <= 7]
            cap = con.execute(text("SELECT capacity FROM t_inspectors WHERE user_id = :u"), {"u": uid}).scalar() or T.CAPACITY
            total = sum(int(r.get("points_manual") or r["points"]) for r in rows)
            week = T.iso(today - timedelta(days=7))
            done = con.execute(text("SELECT COUNT(*), COALESCE(SUM(COALESCE(points_manual, points)), 0) FROM t_tasks "
                                    "WHERE assignee_id = :u AND status = 'done' AND done_at > :d"), {"u": uid, "d": week}).first()
            now = [i for i in items if i["status"] == "in_work" and i["bucket"] == "today"]
            sections = {
                "unknown": [i for i in items if i["status"] == "unknown"],
                "visits_first": [i for i in now if not i["repeat"]],
                "visits_repeat": [i for i in now if i["repeat"]],
                "new": [i for i in items if i["status"] == "assigned"],
                "scheduled": [i for i in items if i["status"] == "in_work" and i["bucket"] == "scheduled"],
            }
            return J({
                "today": T.iso(today), "sections": sections, "shown": len(items), "total": len(rows),
                "me": {"points": total, "capacity": int(cap), "days": round(total / max(int(cap), 1), 1),
                       "visits_today": sum(1 for r in rows if r["status"] == "in_work" and r["bucket"] == "today"),
                       "new": sum(1 for r in rows if r["status"] == "assigned"),
                       "unknown": sum(1 for r in rows if r["status"] == "unknown"),
                       "visits_per_day": T.VISITS_PER_DAY,
                       "scheduled": sum(1 for r in rows if r["bucket"] == "scheduled"),
                       "done_week": int(done[0]), "done_week_points": int(done[1])},
                "municipalities": all_mun, "districts": all_dis,
                "my_territories": T_split(sess.get("district") or ""), "my_districts": DS.inspector_districts(con, uid),
                "demo": demo,
            })
        return write(run)                          # план запоминает, что стояло в «сегодня», — нужна запись

    @app.get("/api/real/tasks/my/calendar")
    def my_calendar(request: Request, days: int = Query(14, ge=1, le=366), month: str = Query("")):
        """Календарь выездов: по дням, первые и повторные отдельно.

        days — сколько дней показать (сетка месяца считает сама). month=ГГГГ-ММ — показать
        ровно этот месяц: дни до «сегодня» берут прошлые выезды из истории, дни после — назначенные.
        Спека 5, пункт 6а."""
        sess = require(request, INSPECTOR)
        if month:
            if re.fullmatch(r"\d{4}-\d{2}", month) is None:
                raise HTTPException(422, "Месяц — в виде ГГГГ-ММ")
            y, m = int(month[:4]), int(month[5:])
            if not 1 <= m <= 12 or not 2000 <= y <= 2100:
                raise HTTPException(422, "Месяц — от 01 до 12, год — от 2000 до 2100")
            days = (date(y + (m == 12), (m % 12) + 1, 1) - date(y, m, 1)).days
        else:
            y = m = None

        def run(con, today):
            start = date(y, m, 1) if y else today
            cal = T.calendar(con, int(sess["user_id"]), start, days, today)
            off, _ = workdays_data()
            for d in cal:
                d["first"], d["repeat"] = decorate(con, d["first"], today), decorate(con, d["repeat"], today)
                day = T.day(d["date"])
                d["holiday"] = H.name_of(day, off) if day else None
            new = con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE assignee_id = :u AND status = 'assigned'"),
                              {"u": int(sess["user_id"])}).scalar() or 0
            # занятость дней месяца: в клетке «2 из 3», полный день — отмечен (пункт 8)
            first = T.day(cal[0]["date"]) if cal else today
            last = T.day(cal[-1]["date"]) if cal else today
            busy = T.busy_days(con, int(sess["user_id"]), max(first, today), last) if cal and last >= today else {}
            for d in cal:
                # прошлый день: сколько выездов было; сегодня и дальше — сколько назначено из трёх
                used = int(busy.get(d["date"], 0)) if d["date"] >= T.iso(today) else len(d["first"]) + len(d["repeat"])
                d["busy"] = used
                d["limit"] = T.VISITS_PER_DAY
                d["past"] = d["date"] < T.iso(today)
                d["full"] = not d["past"] and used >= T.VISITS_PER_DAY
            return J({"today": T.iso(today), "month": month or None, "days": cal, "new_without_date": int(new),
                      "view": T.calendar_view(con, int(sess["user_id"]))})
        return read(run)

    @app.get("/api/real/tasks/my/busy-days")
    def my_busy_days(request: Request, task_id: int = Query(0, ge=0)):
        """Сколько выездов уже назначено на каждый из ближайших дней: на полный день новый выезд не поставить."""
        sess = require(request, INSPECTOR)
        return read(lambda con, today: J({
            "today": T.iso(today), "limit": T.VISITS_PER_DAY,
            "days": T.busy_days(con, int(sess["user_id"]), today, today + timedelta(days=120), task_id or None)}))

    @app.post("/api/real/tasks/my/calendar/view")
    def my_calendar_view(request: Request, view: str = Body(..., embed=True)):
        """Сетка или список — выбор запоминается за инспектором."""
        sess = require(request, INSPECTOR)
        return write(lambda con, today: J({"ok": True, "view": T.set_calendar_view(con, int(sess["user_id"]), view)}))

    def T_split(v: str) -> list[str]:
        return [p.strip() for p in str(v or "").split(";") if p.strip()]

    def act(request: Request, fn):
        sess = require(request, INSPECTOR)
        return J({"ok": True, "task": decorate_one(write(lambda con, today: (fn(con, int(sess["user_id"]), today), today)))})

    @app.post("/api/real/tasks/{task_id}/start")
    def start(request: Request, task_id: int, visit_date: str = Body("", embed=True)):
        """«Взять в работу»: дата планируемого выезда обязательна."""
        return act(request, lambda con, uid, today: T.start(con, task_id, uid, today, visit_date))

    @app.post("/api/real/tasks/{task_id}/reschedule")
    def reschedule(request: Request, task_id: int, visit_date: str = Body("", embed=True)):
        return act(request, lambda con, uid, today: T.reschedule(con, task_id, uid, today, visit_date))

    @app.post("/api/real/tasks/{task_id}/no-visit")
    def no_visit(request: Request, task_id: int, reason: str = Body(""), visit_date: str = Body("")):
        """Из «Неизвестно»: выезда не было — причина и новая дата."""
        return act(request, lambda con, uid, today: T.no_visit(con, task_id, uid, today, reason, visit_date))

    @app.post("/api/real/tasks/{task_id}/resolve")
    def resolve(request: Request, task_id: int, solved: bool = Body(...), note: str = Body(""),
                next_date: str | None = Body(None), effort_mark: str | None = Body(None),
                file_ids: list[int] | None = Body(None)):
        """Итог выезда: решено — заявка закрыта; не решено — нужна дата повторного выезда.
        file_ids — файлы, прикреплённые к выезду (пункт 11)."""
        return act(request, lambda con, uid, today: T.resolve(con, task_id, uid, today, solved, note,
                                                              next_date, effort_mark, file_ids))

    @app.post("/api/real/tasks/{task_id}/cant")
    def cant(request: Request, task_id: int, comment: str = Body("", embed=True)):
        sess = require(request, INSPECTOR)
        return J({"ok": True, "task": decorate_one(write(
            lambda con, today: (T.cant(con, task_id, int(sess["user_id"]), today, comment), today)))})

    def decorate_one(pair) -> dict:
        t, today = pair
        return read(lambda con, _: decorate(con, [t], today)[0])

    def checks_of(con) -> dict:
        from domovoy.real import checks                               # noqa: PLC0415
        return checks.open_flags(con)

    # ------------------------------------------------------------- администратор: «На рассмотрении»
    @app.get("/api/real/tasks/review")
    def review(request: Request, municipality: str = Query(""), severity: int = Query(0, ge=0, le=5),
               reply_mun: str = Query(""), reply_uk: str = Query(""), channel: str = Query(""), q: str = Query(""),
               limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
        require(request, ADMINS)

        def run(con, today):
            daily_tick(con, today)
            rows = [dict(r) for r in con.execute(text(
                "SELECT * FROM t_tasks WHERE status = 'review' AND out_of_scope = 0")).mappings()]
            items = decorate(con, rows, today, with_replies=True)
            municipalities = sorted({i["municipality"] for i in items if i["municipality"]})
            channels = sorted({i["channel"] for i in items if i["channel"]})
            needle = q.strip().lower()
            all_urgent = sum(1 for i in items if i["severity"] >= 4)
            all_returned = sum(1 for i in items if i["returned"])
            if municipality:
                items = [i for i in items if i["municipality"] == municipality]
            if severity:
                items = [i for i in items if i["severity"] >= severity]
            if reply_mun:
                items = [i for i in items if i["reply_mun"] == reply_mun]
            if reply_uk:
                items = [i for i in items if i["reply_uk"] == reply_uk]
            if channel:
                items = [i for i in items if i["channel"] == channel]
            if needle:
                items = [i for i in items if needle in (i["address"] or "").lower() or needle in i["excerpt"].lower()]
            flags = checks_of(con)
            for i in items:
                i["check_note"] = flags.get(i["task_id"])
            # сверху — серьёзные и «возврат», затем те, у кого срок ответа ближе
            items.sort(key=lambda i: (-(i["severity"] if i["severity"] >= 4 else 0), not i["returned"],
                                      i["answer_until"] or "", i["task_id"]))
            n_out = con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'review' AND out_of_scope = 1")).scalar() or 0
            return J({
                "today": T.iso(today), "total": len(items), "items": items[offset:offset + limit],
                "all_ids": [i["task_id"] for i in items],
                "counts": {"review": len(rows), "urgent": all_urgent, "returned": all_returned, "out_of_scope": int(n_out),
                           "shown_urgent": sum(1 for i in items if i["severity"] >= 4),
                           "shown_returned": sum(1 for i in items if i["returned"])},
                "municipalities": municipalities, "channels": channels, "demo": demo,
            })
        return write(run)

    def ids_of(ids) -> list[int]:
        try:
            out = sorted({int(i) for i in (ids or [])})
        except (TypeError, ValueError):
            raise HTTPException(422, "Неверный список заявок")
        if not out:
            raise HTTPException(422, "Отметьте хотя бы одну заявку")
        if len(out) > 10000:
            raise HTTPException(422, "Слишком много заявок за один раз")
        return out

    @app.post("/api/real/tasks/promote")
    def promote(request: Request, ids: list[int] = Body(...), dry_run: bool = Body(False)):
        sess = require(request, ADMINS)
        want = ids_of(ids)
        res = write(lambda con, today: T.promote(con, want, today, int(sess["user_id"]), "manual", dry_run=dry_run,
                                                 reason="передал администратор"))
        return J({"ok": True, "dry_run": dry_run, **res})

    @app.post("/api/real/tasks/withdraw")
    def withdraw(request: Request, ids: list[int] = Body(...), by: str = Body("applicant")):
        sess = require(request, ADMINS)
        want = ids_of(ids)
        write(lambda con, today: [T.withdraw(con, i, today, by, int(sess["user_id"])) for i in want])
        return J({"ok": True, "n": len(want)})

    @app.post("/api/real/tasks/reject")
    def reject(request: Request, ids: list[int] = Body(...), reason: str = Body("")):
        sess = require(request, ADMINS)
        want = ids_of(ids)
        if len((reason or "").strip()) < 3:
            raise HTTPException(422, "Напишите причину отклонения")
        write(lambda con, today: [T.reject(con, i, today, reason, int(sess["user_id"])) for i in want])
        return J({"ok": True, "n": len(want)})

    @app.post("/api/real/tasks/{task_id}/points")
    def points(request: Request, task_id: int, points: int = Body(..., embed=True)):
        sess = require(request, ADMINS)
        write(lambda con, today: T.set_points(con, task_id, points, today, int(sess["user_id"])))
        return J({"ok": True})

    # ------------------------------------------------------------- общее
    @app.get("/api/real/tasks/summary")
    def summary(request: Request):
        sess = require(request, STAFF)

        def run(con, today):
            out = {"today": T.iso(today), "role": sess["role"], "demo": demo,
                   "weekday": ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")[today.weekday()]}
            c = dict(con.execute(text(
                "SELECT CASE WHEN status = 'review' AND out_of_scope = 1 THEN 'out_of_scope' ELSE status END AS s, COUNT(*) "
                "FROM t_tasks GROUP BY 1")).fetchall())
            out["out_of_scope"] = int(c.get("out_of_scope", 0))
            if sess["role"] in ADMINS:
                out["review"] = int(c.get("review", 0))
                out["open"] = int(c.get("assigned", 0)) + int(c.get("in_work", 0)) + int(c.get("unknown", 0))
                out["checks"] = len(checks_of(con))
            else:
                mine, visits_today = con.execute(text(
                    "SELECT COUNT(*), COUNT(CASE WHEN status = 'in_work' AND visit_planned = :d THEN 1 END) "
                    "FROM t_tasks WHERE assignee_id = :u AND status IN ('assigned', 'in_work', 'unknown')"
                ), {"u": int(sess["user_id"]), "d": T.iso(today)}).one()
                out.update(mine=mine, visits_today=visits_today)
            return J(out)
        return read(run)

    @app.post("/api/real/tasks/demo/next-day")
    def next_day(request: Request):
        """Только для показа: перевести «сегодня» на день вперёд, чтобы увидеть сроки и закрепление."""
        require(request, ("admin",))
        if not demo:
            raise HTTPException(403, "Доступно только в режиме показа")

        def run(con, _):
            shift = int(setting(con, "day_shift", "0") or 0) + 1
            put_setting(con, "day_shift", str(shift))
            today = today_of(con)
            res = T.tick(con, today)
            put_setting(con, "last_tick", T.iso(today))
            return J({"ok": True, "today": T.iso(today), **res})
        return write(run)

    # ------------------------------------------------------------- части 2–4
    ctx = SimpleNamespace(app=app, eng=eng, write_lock=write_lock, J=J, meta=meta, demo=demo, require=require,
                          require_user=lambda request, roles: require(request, roles),
                          ADMINS=ADMINS, INSPECTOR=INSPECTOR, STAFF=STAFF, write=write, read=read,
                          today_of=today_of, now=lambda: read(lambda con, today: today), ensure_ready=ensure_ready,
                          decorate=decorate, on_created=on_created, setting=setting, put_setting=put_setting, letters_to=letters_to,
                          send_email=lambda *a, **k: app.state.send_portal_email(*a, **k))
    from api import (real_accidents, real_assistant, real_checks, real_districts, real_import, real_intake, real_letters,   # noqa: PLC0415
                     real_load, real_redirect)
    for part in (real_letters, real_redirect, real_load, real_districts, real_intake, real_import, real_accidents, real_checks, real_assistant):
        part.register(app, ctx)

    # ------------------------------------------------------------- история дома (спека 5, пункт 8б; нужна приложению)
    @app.get("/api/real/houses/{house_id}/tasks")
    def house_tasks(request: Request, house_id: int, limit: int = Query(50, ge=1, le=200)):
        """Заявки и их исходы по одному дому — чтобы инспектор перед выездом видел, что здесь уже было.

        Видит любой сотрудник: история дома не чужая тайна, а чужие заявки открыть из неё всё равно нельзя."""
        require(request, STAFF)

        def run(con, today):
            house = con.execute(text("SELECT address FROM houses WHERE house_id = :h"), {"h": house_id}).first()
            if not house:
                raise HTTPException(404, "Такого дома нет")
            rows = [dict(r) for r in con.execute(text(
                "SELECT * FROM t_tasks WHERE house_id = :h ORDER BY created_at DESC, task_id DESC LIMIT :n"),
                {"h": house_id, "n": limit}).mappings()]
            who = {int(r[0]): r[1] for r in con.execute(text("SELECT user_id, full_name FROM portal_users"))}
            visits: dict[int, list[dict]] = {}
            if rows:
                marks = ", ".join(str(int(r["task_id"])) for r in rows)
                for v in con.execute(text(
                        f"SELECT task_id, no, planned_for, arrived_at, outcome, note FROM t_visits WHERE task_id IN ({marks}) "
                        f"ORDER BY task_id, no")).mappings():
                    visits.setdefault(int(v["task_id"]), []).append({
                        "no": v["no"], "planned_for": v["planned_for"], "arrived_at": v["arrived_at"], "outcome": v["outcome"],
                        "outcome_name": {**T.VISIT_OUTCOMES, "cancelled": "отменён"}.get(v["outcome"] or ""), "note": v["note"]})
            items = []
            for t, shown in zip(rows, decorate(con, rows, today)):
                items.append({
                    "task_id": shown["task_id"], "created_at": shown["created_at"], "group_name": shown["group_name"],
                    "severity": shown["severity"], "severity_name": shown["severity_name"], "status": shown["status"],
                    "status_name": shown["status_name"], "open": t["status"] in ("review",) + T.OPEN, "excerpt": shown["excerpt"],
                    "closed_at": t.get("done_at") or t.get("closed_at"), "result_text": t.get("result_text"),
                    "close_reason": t.get("close_reason"), "assignee": who.get(int(t["assignee_id"])) if t.get("assignee_id") else None,
                    "visits": visits.get(int(t["task_id"]), [])})
            return J({"house_id": house_id, "address": house[0], "total": len(items),
                      "open": sum(1 for i in items if i["open"]), "items": items})
        return read(run)

    # карточка — последней: её адрес «/{номер}» иначе перехватит адреса частей 2–4
    @app.get("/api/real/tasks/{task_id}")
    def card(request: Request, task_id: int):
        sess = require(request, STAFF)

        def run(con, today):
            t = T.task_row(con, task_id)
            if not t or (sess["role"] not in ADMINS and int(t["assignee_id"] or 0) != int(sess["user_id"])):
                raise HTTPException(404, "Заявка не найдена")
            out = decorate(con, [t], today, with_replies=True, full=True)[0]
            names = {int(r[0]): r[1] for r in con.execute(text("SELECT user_id, full_name FROM portal_users"))}
            out["assignee"] = names.get(int(t["assignee_id"])) if t.get("assignee_id") else None
            out["why"] = T.why(t, today) if t["status"] in T.OPEN else None
            out["pinned"] = T.is_pinned(t, today) if t["status"] in T.OPEN else False
            out["history"] = [{
                "day": e["day"] or (e["at"] or "")[:10], "kind": e["kind"], "name": EVENT_NAMES.get(e["kind"], e["kind"]),
                "who": names.get(int(e["actor_id"])) if e["actor_id"] else ("почтовый агент" if e["source"] == "agent" else "система"),
                "to": names.get(int(e["to_user"])) if e["to_user"] else None, "reason": e["reason"],
            } for e in con.execute(text("SELECT * FROM t_events WHERE task_id = :t ORDER BY event_id"), {"t": task_id}).mappings()]
            out["visits"] = [{"no": v["no"], "planned_for": v["planned_for"], "arrived_at": v["arrived_at"], "outcome": v["outcome"],
                              "outcome_name": {"solved": "проблема решена", "not_solved": "не решена, назначен повторный выезд",
                                               "unknown": "итог не отмечен в день выезда", "missed": "выезда не было",
                                               "cancelled": "отменён: инспектор отсутствует"}.get(v["outcome"]),
                              "note": v["note"]} for v in T.visits_of(con, task_id)]
            out["letters"] = [{
                "to_kind": r["to_kind"], "to_name": {"municipality": "Муниципалитет", "uk": "Управляющая компания",
                                                     "applicant": "Заявитель"}.get(r["to_kind"], r["to_kind"]),
                "sent_at": r["sent_at"], "answer_until": r["answer_until"], "reply": r["reply"],
                "reply_name": T.REPLY_NAMES.get(r["reply"], r["reply"]), "reply_at": r["reply_at"],
            } for r in con.execute(text("SELECT * FROM t_letters WHERE task_id = :t ORDER BY letter_id"), {"t": task_id}).mappings()]
            return J(out)
        return read(run)
