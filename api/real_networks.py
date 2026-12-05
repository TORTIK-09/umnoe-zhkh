"""API для сетевых аварий (Network Accidents) — спека: отдельная страница для админа+."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional
from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import tasks as T


def register(app, eng, write_lock, J, meta: dict, d_max: date) -> None:
    # ------------------------------------------------------------ вспомогательные
    ADMINS = ("administrator", "admin")

    def require_user(request: Request, roles: tuple[str, ...]) -> dict:
        return app.state.require_user(request, allowed_roles=roles)

    def today_of(con) -> date:
        """«Сегодня» системы: последний день данных плюс сдвиг."""
        return d_max + timedelta(days=int(
            con.execute(text("SELECT value FROM t_settings WHERE key = :k")),
                       {"k": "day_shift"}).scalar() or 0
        ))

    def now_iso() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def rows_to_list(cur):
        return [dict(r) for r in cur.mappings()]

    def ensure_schema(con):
        con.execute(text("""
            CREATE TABLE IF NOT EXISTS t_net_accidents (
                net_accident_id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,              -- название/причина аварии
                streets TEXT NOT NULL,            -- JSON: список улиц [{"from": "ул. Ленина", "to": "ул. Мира"}, ...]
                date_from TEXT NOT NULL,          -- дата начала
                date_to TEXT,                     -- дата окончания (null = неизвестно)
                unknown_end INTEGER NOT NULL DEFAULT 0,  -- 1 = "неизвестно когда решат"
                reason TEXT,                      -- дополнительная причина/описание
                created_at TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                closed_at TEXT,                   -- когда аварию закрыли
                closed_by INTEGER,
                close_reason TEXT                 -- причина закрытия
            )
        """))
        con.execute(text("""
            CREATE TABLE IF NOT EXISTS t_net_accident_tasks (
                net_accident_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                matched_at TEXT NOT NULL,
                matched_by TEXT NOT NULL,         -- 'auto' | 'manual'
                PRIMARY KEY (net_accident_id, task_id)
            )
        """))
        con.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_nat_net ON t_net_accident_tasks(net_accident_id)
        """))
        con.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_nat_task ON t_net_accident_tasks(task_id)
        """))

    def write(fn):
        """Действие с записью: одна транзакция, ошибки расчёта — человеческим текстом."""
        try:
            with write_lock, eng.begin() as con:
                return fn(con, today_of(con))
        except T.TaskError as e:
            raise HTTPException(e.status, str(e))

    def read(fn):
        with eng.connect() as con:
            return fn(con, today_of(con))

    # ------------------------------------------------------------ список аварий
    @app.get("/api/real/network-accidents")
    def list_accidents(request: Request, status: str = Query("active", pattern="^(active|history|all)$")):
        """Список сетевых аварий: active — текущие, history — история, all — все."""
        sess = require_user(request, ADMINS)

        def run(con, today):
            ensure_schema(con)

            if status == "active":
                where = "WHERE closed_at IS NULL"
            elif status == "history":
                where = "WHERE closed_at IS NOT NULL"
            else:
                where = ""

            rows = rows_to_list(con.execute(text(f"""
                SELECT na.*, u.full_name as creator_name
                FROM t_net_accidents na
                LEFT JOIN portal_users u ON u.user_id = na.created_by
                {where}
                ORDER BY na.created_at DESC
            """)))

            # Для каждой аварии считаем связанные заявки
            for row in rows:
                count = con.execute(text("""
                    SELECT COUNT(*) FROM t_net_accident_tasks WHERE net_accident_id = :id
                """), {"id": row["net_accident_id"]}).scalar() or 0
                row["tasks_count"] = count

            return J({"today": T.iso(today), "items": rows})

        return read(run)

    # ------------------------------------------------------------ создать аварию
    @app.post("/api/real/network-accidents")
    def create_accident(request: Request,
                        title: str = Body(..., embed=True, max_length=200),
                        streets: list[dict] = Body(..., embed=True),  # [{"from": "...", "to": "..."}, ...]
                        date_from: str = Body(..., embed=True),
                        date_to: str | None = Body(None, embed=True),
                        unknown_end: bool = Body(False, embed=True),
                        reason: str = Body("", embed=True, max_length=2000)):
        """Создать новую сетевую аварию. Только admin/administrator."""
        sess = require_user(request, ADMINS)
        if not streets or not any(s.get("from") for s in streets):
            raise HTTPException(422, "Укажите хотя бы одну улицу (поле «От»)")

        try:
            df = date.fromisoformat(date_from)
        except ValueError:
            raise HTTPException(422, "Неверный формат даты «С»")
        if date_to:
            try:
                dt = date.fromisoformat(date_to)
                if dt < df:
                    raise HTTPException(422, "Дата «По» не может быть раньше даты «С»")
            except ValueError:
                raise HTTPException(422, "Неверный формат даты «По»")

        def run(con, today):
            ensure_schema(con)
            import json
            res = con.execute(text("""
                INSERT INTO t_net_accidents (title, streets, date_from, date_to, unknown_end, reason, created_at, created_by)
                VALUES (:title, :streets, :df, :dt, :ue, :reason, :created, :by)
            """), {
                "title": title.strip(),
                "streets": json.dumps(streets, ensure_ascii=False),
                "df": date_from,
                "dt": date_to,
                "ue": 1 if unknown_end else 0,
                "reason": reason.strip() or None,
                "created": now_iso(),
                "by": int(sess["user_id"]),
            })
            return J({"ok": True, "net_accident_id": int(res.lastrowid)})

        return write(run)

    # ------------------------------------------------------------ закрыть аварию
    @app.post("/api/real/network-accidents/{accident_id}/close")
    def close_accident(request: Request, accident_id: int, close_reason: str = Body("", embed=True, max_length=1000)):
        """Закрыть сетевую аварию."""
        sess = require_user(request, ADMINS)

        def run(con, today):
            ensure_schema(con)
            row = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not row:
                raise HTTPException(404, "Авария не найдена")
            if row["closed_at"]:
                raise HTTPException(409, "Авария уже закрыта")

            con.execute(text("""
                UPDATE t_net_accidents SET closed_at = :ca, closed_by = :cb, close_reason = :cr
                WHERE net_accident_id = :id
            """), {"ca": now_iso(), "cb": int(sess["user_id"]), "cr": close_reason.strip() or None, "id": accident_id})
            return J({"ok": True})

        return write(run)

    # ------------------------------------------------------------ получить заявки для аварии (подбор по улице/теме)
    @app.get("/api/real/network-accidents/{accident_id}/tasks")
    def accident_tasks(request: Request, accident_id: int,
                       scope: str = Query("matched", pattern="^(matched|all)$")):
        """
        Заявки, связанные с аварией.
        scope=matched — только заявки, уже привязанные к аварии
        scope=all — все заявки на рассмотрении, которые подходят по улице/теме (для подбора)
        """
        sess = require_user(request, ADMINS)

        def run(con, today):
            ensure_schema(con)
            acc = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not acc:
                raise HTTPException(404, "Авария не найдена")

            import json
            streets_data = json.loads(acc["streets"])
            street_names = [s.get("from", "") for s in streets_data if s.get("from")]
            street_names.extend([s.get("to", "") for s in streets_data if s.get("to")])
            street_names = [s for s in street_names if s]

            if scope == "matched":
                # Уже привязанные заявки
                rows = con.execute(text("""
                    SELECT t.*, nat.matched_at, nat.matched_by
                    FROM t_tasks t
                    JOIN t_net_accident_tasks nat ON nat.task_id = t.task_id
                    WHERE nat.net_accident_id = :id
                    ORDER BY t.created_at DESC
                """), {"id": accident_id}).mappings()
                items = [dict(r) for r in rows]
                for item in items:
                    item["status_name"] = T.STATUS_NAMES.get(item["status"], item["status"])
                    item["group_name"] = T.group_name(item.get("group_code"))
            else:
                # Подборка: заявки на рассмотрении, подходящие по улице
                # Ищем в t_tasks где address содержит одну из улиц аварии
                # Также ищем по group_code "network"
                streets_json = json.dumps(street_names, ensure_ascii=False)
                rows = con.execute(text(f"""
                    SELECT t.*
                    FROM t_tasks t
                    WHERE t.status = 'review' AND t.out_of_scope = 0
                    AND (t.group_code = 'network'
                         OR t.address LIKE ANY (SELECT value FROM json_each(:streets_json)))
                    ORDER BY t.created_at DESC
                    LIMIT 200
                """), {"streets_json": streets_json}).mappings()
                items = [dict(r) for r in rows]
                for item in items:
                    item["status_name"] = T.STATUS_NAMES.get(item["status"], item["status"])
                    item["group_name"] = T.group_name(item.get("group_code"))

            return J({"today": T.iso(today), "accident": dict(acc), "items": items})

        return read(run)

    # ------------------------------------------------------------ привязать заявки к аварии (автоподбор)
    @app.post("/api/real/network-accidents/{accident_id}/match-tasks")
    def match_tasks(request: Request, accident_id: int, task_ids: list[int] = Body(..., embed=True)):
        """Привязать выбранные заявки к аварии."""
        sess = require_user(request, ADMINS)
        if not task_ids:
            raise HTTPException(422, "Выберите хотя бы одну заявку")

        def run(con, today):
            ensure_schema(con)
            acc = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not acc:
                raise HTTPException(404, "Авария не найдена")
            if acc["closed_at"]:
                raise HTTPException(409, "Нельзя привязывать заявки к закрытой аварии")

            matched = 0
            for tid in task_ids:
                task = T.task_row(con, tid)
                if not task or task["status"] != "review":
                    continue
                try:
                    con.execute(text("""
                        INSERT INTO t_net_accident_tasks (net_accident_id, task_id, matched_at, matched_by)
                        VALUES (:aid, :tid, :at, 'manual')
                    """), {"aid": accident_id, "tid": tid, "at": now_iso()})
                    matched += 1
                except Exception:
                    pass  # уже привязана

            return J({"ok": True, "matched": matched})

        return write(run)

    # ------------------------------------------------------------ генерация шаблона ответа для заявки
    @app.get("/api/real/network-accidents/{accident_id}/template")
    def get_template(request: Request, accident_id: int, task_id: int):
        """Сгенерировать шаблон ответа для конкретной заявки в рамках аварии."""
        sess = require_user(request, ADMINS)

        def run(con, today):
            ensure_schema(con)
            acc = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not acc:
                raise HTTPException(404, "Авария не найдена")

            task = T.task_row(con, task_id)
            if not task:
                raise HTTPException(404, "Заявка не найдена")

            import json
            streets_data = json.loads(acc["streets"])
            street_list = ", ".join(
                f'{s.get("from", "")}{" — " + s["to"] if s.get("to") else ""}' for s in streets_data
            )

            # Шаблон ответа
            template = (
                f"Уважаемый житель!\n\n"
                f"Ваше обращение от {task['created_at'][:10]} № {task['appeal_id']} рассмотрено.\n\n"
                f"По адресу {task['address'] or 'не указан'} проводится ремонтная работа / аварийное восстановление "
                f"на участке: {street_list}.\n"
                f"Сроки устранения: с {acc['date_from']} "
                f"{'по ' + acc['date_to'] if acc['date_to'] else '(сроки уточняются)'}.\n\n"
                f"Причина: {acc['title']}. {acc['reason'] or ''}\n\n"
                f"После завершения работ проблема будет устранена.\n"
                f"С уважением, администрация."
            ).strip()

            return J({
                "ok": True,
                "template": template,
                "task_id": task_id,
                "has_email": bool(task.get("applicant_email")),
            })

        return read(run)

    # ------------------------------------------------------------ массовая автоматическая отбивка
    @app.post("/api/real/network-accidents/{accident_id}/auto-reply")
    def auto_reply(request: Request, accident_id: int, task_ids: list[int] = Body(..., embed=True)):
        """Массовая автоматическая отправка ответов на почту заявителей."""
        sess = require_user(request, ADMINS)
        if not task_ids:
            raise HTTPException(422, "Выберите хотя бы одну заявку")

        def run(con, today):
            ensure_schema(con)
            acc = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not acc:
                raise HTTPException(404, "Авария не найдена")

            import json
            streets_data = json.loads(acc["streets"])
            street_list = ", ".join(
                f'{s.get("from", "")}{" — " + s["to"] if s.get("to") else ""}' for s in streets_data
            )

            sent = 0
            no_email = 0
            errors = []

            for tid in task_ids:
                task = T.task_row(con, tid)
                if not task or task["status"] != "review":
                    continue

                email = (task.get("applicant_email") or "").strip()
                if not email:
                    no_email += 1
                    continue

                template = (
                    f"Уважаемый житель!\n\n"
                    f"Ваше обращение от {task['created_at'][:10]} № {task['appeal_id']} рассмотрено.\n\n"
                    f"По адресу {task['address'] or 'не указан'} проводится ремонтная работа / аварийное восстановление "
                    f"на участке: {street_list}.\n"
                    f"Сроки устранения: с {acc['date_from']} "
                    f"{'по ' + acc['date_to'] if acc['date_to'] else '(сроки уточняются)'}.\n\n"
                    f"Причина: {acc['title']}. {acc['reason'] or ''}\n\n"
                    f"После завершения работ проблема будет устранена.\n"
                    f"С уважением, администрация."
                )

                try:
                    # Отправляем письмо через почтовый агент
                    T.queue_letter(
                        con, tid, "applicant", email,
                        f"Ответ по обращению № {task['appeal_id']}: сетевая авария",
                        template,
                        today=today
                    )
                    # Отмечаем ответ как "auto_reply" — закрываем заявку
                    T.set_status(
                        con, tid, "resolved_reply", today,
                        int(sess["user_id"]), "auto_reply",
                        reason=f"Автоответ по сетевой аварии #{accident_id}"
                    )
                    sent += 1
                except Exception as e:
                    errors.append(f"Заявка {tid}: {str(e)}")

            return J({
                "ok": True,
                "sent": sent,
                "no_email": no_email,
                "errors": errors,
            })

        return write(run)

    # ------------------------------------------------------------ закрыть заявки по кнопке "Отработано"
    @app.post("/api/real/network-accidents/{accident_id}/mark-done")
    def mark_done(request: Request, accident_id: int, task_ids: list[int] = Body(..., embed=True)):
        """Закрыть заявки как отработанные (после ручной отправки шаблона)."""
        sess = require_user(request, ADMINS)
        if not task_ids:
            raise HTTPException(422, "Выберите хотя бы одну заявку")

        def run(con, today):
            ensure_schema(con)
            acc = con.execute(text("SELECT * FROM t_net_accidents WHERE net_accident_id = :id"), {"id": accident_id}).mappings().first()
            if not acc:
                raise HTTPException(404, "Авария не найдена")

            closed = 0
            for tid in task_ids:
                task = T.task_row(con, tid)
                if not task or task["status"] != "review":
                    continue
                T.set_status(
                    con, tid, "resolved_reply", today,
                    int(sess["user_id"]), "manual",
                    reason=f"Отработано по сетевой аварии #{accident_id} (шаблон отправлен вручную)"
                )
                closed += 1

            return J({"ok": True, "closed": closed})

        return write(run)