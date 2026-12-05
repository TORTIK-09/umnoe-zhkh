"""API сводки: показатели за период — число обращений, заявки в работе, главные темы, нагрузка, ряд по дням.

Доступно администратору и инспекторам (инспектору — по своим территориям). Экрана у сводки пока нет:
те же цифры словами даёт помощник, а таблицей — его выгрузка в Excel."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import Query, Request
from sqlalchemy import text

from domovoy.real import tasks as T


def register(app, ctx) -> None:
    J = ctx.J

    def group_col(con) -> str:
        """Тема обращения: у настоящих данных — группа, у вымышленного города — тема словаря."""
        return "a.group_code" if "group_code" in T._columns(con, "appeals") else "a.topic"

    def group_title(code) -> str:
        return T.rules()["group_names"].get(code or "", code or "Прочее")

    ADMINS = ("administrator", "admin")
    INSPECTOR = ("worker",)
    STAFF = INSPECTOR + ADMINS

    def require(request: Request, roles: tuple[str, ...]) -> dict:
        return app.state.require_user(request, allowed_roles=roles)

    def territories(request: Request):
        t = getattr(request.state, "territories", None)
        return set(t) if t else None

    def read(fn):
        return ctx.read(fn)

    def get_period_dates(period: str, today: date) -> tuple[date, date]:
        """Возвращает (date_from, date_to) для заданного периода."""
        if period == "week":
            # Прошлая неделя (понедельник-воскресенье)
            days_since_monday = today.weekday()
            date_to = today - timedelta(days=days_since_monday + 1)
            date_from = date_to - timedelta(days=6)
        elif period == "quarter":
            # Прошлый квартал
            quarter = (today.month - 1) // 3
            if quarter == 0:
                date_to = date(today.year - 1, 12, 31)
                date_from = date(today.year - 1, 10, 1)
            else:
                date_to = date(today.year, quarter * 3, {3: 31, 6: 30, 9: 30}[quarter * 3])
                date_from = date(today.year, quarter * 3 - 2, 1)
        elif period == "month":
            # Прошлый месяц
            first_this_month = today.replace(day=1)
            date_to = first_this_month - timedelta(days=1)
            date_from = date_to.replace(day=1)
        elif period == "year":
            # Прошлый год
            date_to = date(today.year - 1, 12, 31)
            date_from = date(today.year - 1, 1, 1)
        else:
            # По умолчанию — последние 30 дней
            date_to = today
            date_from = today - timedelta(days=30)
        return date_from, date_to

    @app.get("/api/real/summary")
    def get_summary(
        request: Request,
        period: str = Query("week", pattern="^(week|month|quarter|year|custom)$"),
        date_from: Optional[str] = Query(None, description="ГГГГ-ММ-ДД, для custom"),
        date_to: Optional[str] = Query(None, description="ГГГГ-ММ-ДД, для custom"),
    ):
        """Сводка за период: обращения, в работе, топ темы, нагрузка."""
        sess = require(request, STAFF)
        own = territories(request)
        is_admin = sess["role"] in ADMINS
        uid = int(sess["user_id"])

        def run(con, today):
            # Определяем период
            if period == "custom" and date_from and date_to:
                try:
                    df = date.fromisoformat(date_from)
                    dt = date.fromisoformat(date_to)
                except ValueError:
                    from fastapi import HTTPException
                    raise HTTPException(422, "Неверный формат даты")
            else:
                df, dt = get_period_dates(period, today)

            # Условие по территориям
            where_territory = ""
            params = {"df": df.isoformat(), "dt": dt.isoformat(), "uid": uid}
            if own is not None and not is_admin:
                names = sorted(own)
                keys = ", ".join(f":own{i}" for i in range(len(names)))
                params.update({f"own{i}": n for i, n in enumerate(names)})
                by_house = f"a.house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
                # у вымышленного города в обращениях нет округа: тогда территория — только по дому
                by_mun = f" OR (a.house_id IS NULL AND a.municipality IN ({keys}))" if "municipality" in T._columns(con, "appeals") else ""
                where_territory = f"AND ({by_house}{by_mun})"

            # 1. Кол-во обращений за период
            appeals_total = con.execute(text(f"""
                SELECT COUNT(*) FROM appeals a
                WHERE a.day >= :df AND a.day <= :dt {where_territory}
            """), params).scalar() or 0

            # 2. Заявки в работе (open states) — на конец периода
            tasks_in_work = con.execute(text(f"""
                SELECT COUNT(*) FROM t_tasks t
                JOIN appeals a ON a.appeal_id = t.appeal_id
                WHERE t.status IN ('assigned', 'in_work', 'review')
                AND a.day >= :df AND a.day <= :dt {where_territory}
            """), params).scalar() or 0

            # 3. Топ тем (групп) за период
            top_topics = con.execute(text(f"""
                SELECT {group_col(con)} AS group_code, COUNT(*) as cnt
                FROM appeals a
                WHERE a.day >= :df AND a.day <= :dt {where_territory}
                GROUP BY 1
                ORDER BY cnt DESC
                LIMIT 10
            """), params).mappings().all()

            # Названия тем
            top_topics_formatted = [
                {"group_code": r["group_code"], "group_name": group_title(r["group_code"]), "count": r["cnt"]}
                for r in top_topics
            ]

            # 4. Нагрузка инспекторов (только для админа)
            load_data = []
            if is_admin:
                load_rows = con.execute(text(f"""
                    SELECT t.assignee_id, u.full_name, COUNT(*) as cnt,
                           SUM(CASE WHEN t.status = 'in_work' AND t.visit_planned = :today THEN 1 ELSE 0 END) as visits_today
                    FROM t_tasks t
                    JOIN portal_users u ON u.user_id = t.assignee_id
                    JOIN appeals a ON a.appeal_id = t.appeal_id
                    WHERE t.status IN ('assigned', 'in_work')
                    AND a.day >= :df AND a.day <= :dt {where_territory}
                    GROUP BY t.assignee_id, u.full_name
                    ORDER BY cnt DESC
                """), {**params, "today": today.isoformat()}).mappings().all()
                load_data = [dict(r) for r in load_rows]

            # 5. Обращения по дням (для спарклайна)
            daily = con.execute(text(f"""
                SELECT a.day, COUNT(*) as cnt
                FROM appeals a
                WHERE a.day >= :df AND a.day <= :dt {where_territory}
                GROUP BY a.day
                ORDER BY a.day
            """), params).mappings().all()

            # Заполняем пропуски нулями
            daily_map = {r["day"]: r["cnt"] for r in daily}
            current = df
            daily_series = []
            while current <= dt:
                daily_series.append({"date": current.isoformat(), "count": daily_map.get(current.isoformat(), 0)})
                current += timedelta(days=1)

            # 6. По статусам (для круговой диаграммы)
            by_status = con.execute(text(f"""
                SELECT t.status, COUNT(*) as cnt
                FROM t_tasks t
                JOIN appeals a ON a.appeal_id = t.appeal_id
                WHERE a.day >= :df AND a.day <= :dt {where_territory}
                GROUP BY t.status
            """), params).mappings().all()
            by_status_formatted = [
                {"status": r["status"], "status_name": T.STATUS_NAMES.get(r["status"], r["status"]), "count": r["cnt"]}
                for r in by_status
            ]

            return J({
                "period": period,
                "date_from": df.isoformat(),
                "date_to": dt.isoformat(),
                "appeals_total": appeals_total,
                "tasks_in_work": tasks_in_work,
                "top_topics": top_topics_formatted,
                "daily_series": daily_series,
                "by_status": by_status_formatted,
                "inspector_load": load_data,
                "is_admin": is_admin,
            })

        return read(run)

    @app.get("/api/real/summary/inspector/{user_id}")
    def get_inspector_summary(request: Request, user_id: int, period: str = Query("week")):
        """Сводка по конкретному инспектору (для админа)."""
        sess = require(request, ADMINS)

        def run(con, today):
            df, dt = get_period_dates(period, today)

            # Заявки инспектора за период
            rows = con.execute(text(f"""
                SELECT t.*, a.day as appeal_day
                FROM t_tasks t
                JOIN appeals a ON a.appeal_id = t.appeal_id
                WHERE t.assignee_id = :uid AND a.day >= :df AND a.day <= :dt
            """), {"uid": user_id, "df": df.isoformat(), "dt": dt.isoformat()}).mappings().all()

            total = len(rows)
            by_status = {}
            by_topic = {}
            visits_today = 0
            for r in rows:
                by_status[r["status"]] = by_status.get(r["status"], 0) + 1
                by_topic[r["group_code"]] = by_topic.get(r["group_code"], 0) + 1
                if r["status"] == "in_work" and r["visit_planned"] == today.isoformat():
                    visits_today += 1

            by_topic_formatted = [
                {"group_code": k, "group_name": group_title(k), "count": v}
                for k, v in sorted(by_topic.items(), key=lambda x: -x[1])
            ]

            return J({
                "user_id": user_id,
                "period": period,
                "date_from": df.isoformat(),
                "date_to": dt.isoformat(),
                "total": total,
                "by_status": [{"status": k, "status_name": T.STATUS_NAMES.get(k, k), "count": v} for k, v in by_status.items()],
                "by_topic": by_topic_formatted,
                "visits_today": visits_today,
            })

        return read(run)