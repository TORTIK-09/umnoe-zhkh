"""API контроля ответов ведомств (спека 2).

Маршруты:
  GET /api/real/answers/summary?date_from&date_to&agency&group&channel
  GET /api/real/answers/cases?kind&agency&municipality&group&org_id&no_serial&limit&offset
  GET /api/real/answers/filters
  GET /api/real/answers/appeals?outcome&agency&group&q&limit&offset
  GET /api/real/answers/proof

Все списки и сводки ограничены территориями пользователя (проверка здесь, на сервере); админ видит всё.
Отчёт о проверке (`/proof`) — по всей области. Если таблиц `a_*` в базе ещё нет, маршруты отвечают
200 с пустыми списками и признаком `ready: false`.
"""
from __future__ import annotations

import json
import re
from datetime import date as date_cls

from fastapi import HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from domovoy.real import answers as answers_mod

OUTCOMES = answers_mod.OUTCOME_ORDER
KINDS = answers_mod.CASE_KINDS
NOT_READY = ("Разбор ответов для этого города ещё не выполнен. "
             "Запустите: python -m domovoy.real.answers --data <папка с базой>.")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# какой исход подсвечивать в ответе для каждого вида случая
KIND_QUOTE = {"broken_promise": "promise", "open_promise": "promise", "returned": "done", "ping_pong": "redirect"}


def _missing(e: Exception) -> bool:
    """Ошибка «нет таблицы или колонки»: таблицы спеки 2 в этой базе не собраны."""
    s = str(e).lower()
    return "no such table" in s or "no such column" in s


def register_answers(app, eng, write_lock, J, meta: dict, d_max: date_cls) -> None:
    """Регистрация маршрутов на приложении. Вызывается из api/app.py."""

    def territories(request: Request):
        t = getattr(request.state, "territories", None)
        return set(t) if t else None

    def columns(con, table: str) -> set[str]:
        return {r[1] for r in con.execute(text(f"PRAGMA table_info({table})"))}

    def is_ready(con) -> bool:
        return ({"appeal_id", "outcome", "outcomes_all", "evidence"} <= columns(con, "a_outcomes")
                and {"kind", "first_appeal_id", "next_appeal_id"} <= columns(con, "a_cases")
                and {"day", "answer", "group_code", "agency", "municipality"} <= columns(con, "appeals"))

    def own_houses(own, params: dict, col: str, municipality: str | None = None) -> str:
        """Условие «только свои территории». Обращения без дома — по муниципалитету из источника."""
        if own is None:
            return ""
        names = sorted(own)
        keys = ", ".join(f":own{i}" for i in range(len(names)))
        params.update({f"own{i}": n for i, n in enumerate(names)})
        cond = f"{col} IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
        if municipality:
            cond = f"({cond} OR ({col} IS NULL AND {municipality} IN ({keys})))"
        return f" AND {cond}"

    def day(value: str | None, name: str) -> str | None:
        if value is not None and not _DAY.match(value):
            raise HTTPException(422, f"Дата {name} должна быть в виде ГГГГ-ММ-ДД")
        return value

    def group_names(con) -> dict[str, str]:
        if not {"code", "name"} <= columns(con, "r_groups"):
            return {}
        return {r[0]: r[1] for r in con.execute(text("SELECT code, name FROM r_groups"))}

    def appeal_filters(params: dict, ap: str, date_from, date_to, agency, group, channel) -> str:
        sql = ""
        for value, cond, key in ((date_from, f"{ap}.day >= :df", "df"), (date_to, f"{ap}.day <= :dt", "dt"),
                                 (agency, f"{ap}.agency = :ag", "ag"), (group, f"{ap}.group_code = :g", "g"),
                                 (channel, f"{ap}.channel = :ch", "ch")):
            if value:
                sql += f" AND {cond}"
                params[key] = value
        return sql

    def empty_summary() -> dict:
        return {"ready": False, "note": NOT_READY, "total": 0, "by_outcome": {c: 0 for c in OUTCOMES},
                **{f"share_{c}": 0.0 for c in OUTCOMES}, "promises": 0, "promises_with_due": 0,
                "agency_by": [], "group_by": [], "quarters": [], "cases_total": 0,
                "cases_by_kind": {k: 0 for k in KINDS}}

    # ------------------------------------------------------------------ сводка
    @app.get("/api/real/answers/summary")
    def answers_summary(request: Request,
                        date_from: str | None = None,
                        date_to: str | None = None,
                        agency: str | None = None,
                        group: str | None = None,
                        channel: str | None = None):
        """Доли исходов по ведомствам и группам тем, число случаев каждого вида. Даты — по дате обращения."""
        own = territories(request)
        date_from, date_to = day(date_from, "date_from"), day(date_to, "date_to")
        try:
            with eng.connect() as con:
                if not is_ready(con):
                    return J(empty_summary())
                p: dict = {}
                where = appeal_filters(p, "ap", date_from, date_to, agency, group, channel)
                where += own_houses(own, p, "ap.house_id", "ap.municipality")
                promise = "a.outcomes_all LIKE '%\"promise\"%'"
                rows = con.execute(text(f"""
                    SELECT ap.agency AS agency, ap.group_code AS group_code, a.outcome AS outcome, COUNT(*) AS n,
                           SUM(CASE WHEN {promise} THEN 1 ELSE 0 END) AS promises,
                           SUM(CASE WHEN {promise} AND a.due_date IS NOT NULL THEN 1 ELSE 0 END) AS with_due
                    FROM a_outcomes a JOIN appeals ap ON ap.appeal_id = a.appeal_id
                    WHERE 1=1 {where}
                    GROUP BY ap.agency, ap.group_code, a.outcome"""), p).mappings().all()
                case_rows = con.execute(text(f"""
                    SELECT c.kind AS kind, ap.agency AS agency, COUNT(*) AS n
                    FROM a_cases c JOIN appeals ap ON ap.appeal_id = c.first_appeal_id
                    WHERE 1=1 {where}
                    GROUP BY c.kind, ap.agency"""), p).mappings().all()
                pq: dict = {}
                quarters = [r[0] for r in con.execute(text(f"""
                    SELECT DISTINCT substr(ap.day, 1, 4) || '-' || ((CAST(substr(ap.day, 6, 2) AS INTEGER) + 2) / 3) AS q
                    FROM a_outcomes a JOIN appeals ap ON ap.appeal_id = a.appeal_id
                    WHERE ap.day IS NOT NULL {own_houses(own, pq, 'ap.house_id', 'ap.municipality')}
                    ORDER BY q DESC"""), pq)]
                names = group_names(con)
        except OperationalError as e:
            if _missing(e):
                return J(empty_summary())
            raise

        by_outcome = {c: 0 for c in OUTCOMES}
        by_agency: dict[str, dict] = {}
        by_group: dict[str, dict] = {}
        promises = with_due = 0
        for r in rows:
            n = int(r["n"])
            by_outcome[r["outcome"]] = by_outcome.get(r["outcome"], 0) + n
            promises += int(r["promises"] or 0)
            with_due += int(r["with_due"] or 0)
            for key, bucket in ((r["agency"] or "не указано", by_agency), (r["group_code"] or "other", by_group)):
                e = bucket.setdefault(key, {"total": 0, "promises": 0})
                e["total"] += n
                e["promises"] += int(r["promises"] or 0)
                e[r["outcome"]] = e.get(r["outcome"], 0) + n
        total = sum(by_outcome.values())

        cases_by_kind = {k: 0 for k in KINDS}
        broken_by_agency: dict[str, int] = {}
        for r in case_rows:
            cases_by_kind[r["kind"]] = cases_by_kind.get(r["kind"], 0) + int(r["n"])
            if r["kind"] == "broken_promise":
                key = r["agency"] or "не указано"
                broken_by_agency[key] = broken_by_agency.get(key, 0) + int(r["n"])

        def share(n: int, of: int) -> float:
            return round(n / of, 3) if of else 0.0

        def line(e: dict) -> dict:
            return {"total": e["total"], "promises": e["promises"],
                    **{f"share_{c}": share(e.get(c, 0), e["total"]) for c in OUTCOMES}}

        agency_rows = [{"agency": ag, **line(e), "broken": broken_by_agency.get(ag, 0),
                        # доля невыполненных — от числа ответов с обещанием
                        "share_broken": share(broken_by_agency.get(ag, 0), e["promises"])}
                       for ag, e in by_agency.items()]
        agency_rows.sort(key=lambda x: (-x["total"], x["agency"]))
        group_rows = [{"group_code": g, "group_name": names.get(g, g), **line(e)} for g, e in by_group.items()]
        group_rows.sort(key=lambda x: (-x["total"], x["group_code"]))

        return J({
            "ready": True, "total": total, "by_outcome": by_outcome,
            **{f"share_{c}": share(by_outcome[c], total) for c in OUTCOMES},
            "promises": promises, "promises_with_due": with_due,
            "agency_by": agency_rows, "group_by": group_rows, "quarters": quarters,
            "cases_total": sum(cases_by_kind.values()), "cases_by_kind": cases_by_kind,
        })

    # ------------------------------------------------------------------ случаи
    @app.get("/api/real/answers/cases")
    def answers_cases(request: Request,
                      kind: str | None = None,
                      agency: str | None = None,
                      municipality: str | None = None,
                      group: str | None = None,
                      org_id: str | None = None,
                      no_serial: bool = False,
                      limit: int = Query(50, ge=1, le=500),
                      offset: int = Query(0, ge=0)):
        """Список случаев: оба обращения с ответами (без обращений к заявителю), срок, цитата-основание."""
        own = territories(request)
        if kind and kind not in KINDS:
            raise HTTPException(422, "Неизвестный вид случая")
        empty = {"ready": False, "note": NOT_READY, "total": 0, "items": [], "org_filter": False}
        try:
            with eng.connect() as con:
                if not is_ready(con):
                    return J(empty)
                p: dict = {}
                where = ""
                if kind:
                    where += " AND c.kind = :kind"
                    p["kind"] = kind
                if agency:
                    where += " AND ap1.agency = :agency"
                    p["agency"] = agency
                if group:
                    where += " AND c.group_code = :grp"
                    p["grp"] = group
                if municipality:
                    where += " AND h.district = :mun"
                    p["mun"] = municipality
                # фильтр по компании работает, когда готова привязка домов спеки 3
                org_filter = {"house_id", "org_id"} <= columns(con, "o_house_org")
                if org_id and org_filter:
                    where += " AND c.house_id IN (SELECT house_id FROM o_house_org WHERE org_id = :org)"
                    p["org"] = org_id
                if no_serial:
                    where += " AND c.serial = 0"
                where += own_houses(own, p, "c.house_id")

                urgency = {"appeal_id", "urgency"} <= columns(con, "q_urgency")
                source = f"""
                    FROM a_cases c
                    JOIN houses h ON h.house_id = c.house_id
                    JOIN appeals ap1 ON ap1.appeal_id = c.first_appeal_id
                    JOIN appeals ap2 ON ap2.appeal_id = c.next_appeal_id
                    LEFT JOIN a_outcomes a1 ON a1.appeal_id = c.first_appeal_id
                    LEFT JOIN a_outcomes a2 ON a2.appeal_id = c.next_appeal_id
                    {"LEFT JOIN q_urgency q ON q.appeal_id = c.first_appeal_id" if urgency else ""}
                    WHERE 1=1 {where}"""
                total = int(con.execute(text("SELECT COUNT(*) " + source), p).scalar() or 0)
                # срочные (авария, угроза) — первыми; дальше — самые свежие повторные жалобы
                order = ("CASE q.urgency WHEN 'emergency' THEN 0 WHEN 'threat' THEN 1 ELSE 2 END, "
                         if urgency else "") + "ap2.day DESC, c.case_id"
                rows = con.execute(text(f"""
                    SELECT c.case_id, c.kind, c.house_id, c.group_code, c.first_appeal_id, c.next_appeal_id,
                           c.due_date, c.days_after, c.serial, h.address, h.district,
                           {"q.urgency" if urgency else "NULL"} AS urgency,
                           ap1.day AS first_date, ap1.text AS first_text, ap1.answer AS first_answer,
                           ap1.agency AS agency, ap1.subject AS subject, ap1.subsubject AS subsubject,
                           a1.outcome AS first_outcome, a1.evidence AS first_evidence,
                           a1.answer_date AS answer_date, a1.answer_date_source AS answer_date_source,
                           ap2.day AS next_date, ap2.text AS next_text, ap2.answer AS next_answer,
                           a2.outcome AS next_outcome, a2.evidence AS next_evidence
                    {source} ORDER BY {order} LIMIT :lim OFFSET :off"""),
                    {**p, "lim": limit, "off": offset}).mappings().all()
                names = group_names(con)
        except OperationalError as e:
            if _missing(e):
                return J(empty)
            raise

        items = []
        for r in rows:
            code = KIND_QUOTE.get(r["kind"])
            quote = r["first_evidence"]
            if code and r["first_outcome"] != code:        # обещание внутри ответа с другим основным исходом
                quote = answers_mod.evidence_for(r["first_answer"], code) or quote
            items.append({
                "case_id": r["case_id"], "kind": r["kind"], "serial": bool(r["serial"]),
                "house_id": r["house_id"], "address": r["address"], "district": r["district"],
                "group_code": r["group_code"], "group_name": names.get(r["group_code"], r["group_code"]),
                "subject": r["subsubject"] or r["subject"], "agency": r["agency"], "urgency": r["urgency"],
                "due_date": r["due_date"], "days_after": r["days_after"],
                "answer_date": r["answer_date"], "answer_date_source": r["answer_date_source"],
                "first_appeal_id": r["first_appeal_id"], "first_date": r["first_date"],
                "first_text": r["first_text"] or "",
                "first_answer": answers_mod.strip_greetings(r["first_answer"]),
                "first_outcome": r["first_outcome"], "first_evidence": quote,
                "next_appeal_id": r["next_appeal_id"], "next_date": r["next_date"],
                "next_text": r["next_text"] or "",
                "next_answer": answers_mod.strip_greetings(r["next_answer"]),
                "next_outcome": r["next_outcome"], "next_evidence": r["next_evidence"],
            })
        return J({"ready": True, "total": total, "items": items, "org_filter": org_filter})

    @app.get("/api/real/answers/filters")
    def answers_filters(request: Request):
        """Значения для фильтров списка случаев — только те, что встречаются в случаях своих территорий."""
        own = territories(request)
        empty = {"ready": False, "agencies": [], "municipalities": [], "groups": []}
        try:
            with eng.connect() as con:
                if not is_ready(con):
                    return J(empty)
                p: dict = {}
                where = own_houses(own, p, "c.house_id")
                agencies = [r[0] for r in con.execute(text(
                    f"SELECT ap.agency, COUNT(*) FROM a_cases c JOIN appeals ap ON ap.appeal_id = c.first_appeal_id "
                    f"WHERE ap.agency IS NOT NULL {where} GROUP BY ap.agency ORDER BY COUNT(*) DESC"), p)]
                municipalities = [r[0] for r in con.execute(text(
                    f"SELECT DISTINCT h.district FROM a_cases c JOIN houses h ON h.house_id = c.house_id "
                    f"WHERE h.district IS NOT NULL {where} ORDER BY h.district"), p)]
                codes = [r[0] for r in con.execute(text(
                    f"SELECT c.group_code, COUNT(*) FROM a_cases c WHERE c.group_code IS NOT NULL {where} "
                    f"GROUP BY c.group_code ORDER BY COUNT(*) DESC"), p)]
                names = group_names(con)
        except OperationalError as e:
            if _missing(e):
                return J(empty)
            raise
        return J({"ready": True, "agencies": agencies, "municipalities": municipalities,
                  "groups": [{"code": c, "name": names.get(c, c)} for c in codes]})

    # ------------------------------------------------------------------ лента обращений
    @app.get("/api/real/answers/appeals")
    def answers_appeals(request: Request,
                        outcome: str | None = None,
                        agency: str | None = None,
                        group: str | None = None,
                        q: str | None = None,
                        limit: int = Query(50, ge=1, le=500),
                        offset: int = Query(0, ge=0)):
        """Лента обращений с исходом ответа и цитатой-основанием."""
        own = territories(request)
        if outcome and outcome not in OUTCOMES:
            raise HTTPException(422, "Неизвестный исход")
        empty = {"ready": False, "note": NOT_READY, "total": 0, "items": []}
        try:
            with eng.connect() as con:
                if not is_ready(con):
                    return J(empty)
                p: dict = {}
                where = appeal_filters(p, "ap", None, None, agency, group, None)
                if outcome:
                    where += " AND a.outcome = :oc"
                    p["oc"] = outcome
                if q:
                    where += " AND (ap.text LIKE :qq OR ap.raw_address LIKE :qq)"
                    p["qq"] = f"%{q}%"
                where += own_houses(own, p, "ap.house_id", "ap.municipality")
                source = f"""
                    FROM a_outcomes a
                    JOIN appeals ap ON ap.appeal_id = a.appeal_id
                    LEFT JOIN houses h ON h.house_id = ap.house_id
                    WHERE 1=1 {where}"""
                total = int(con.execute(text("SELECT COUNT(*) " + source), p).scalar() or 0)
                rows = con.execute(text(f"""
                    SELECT a.appeal_id, a.outcome, a.outcomes_all, a.due_date, a.answer_date, a.answer_date_source,
                           a.evidence, a.org_raw, ap.text, ap.raw_address, ap.house_id, ap.group_code,
                           ap.municipality, ap.agency, ap.day, h.address AS house_address
                    {source} ORDER BY ap.day DESC, a.appeal_id DESC LIMIT :lim OFFSET :off"""),
                    {**p, "lim": limit, "off": offset}).mappings().all()
        except OperationalError as e:
            if _missing(e):
                return J(empty)
            raise

        def codes(v) -> list[str]:
            try:
                return list(json.loads(v or "[]"))
            except (TypeError, ValueError):
                return []

        return J({
            "ready": True, "total": total,
            "items": [{
                "appeal_id": r["appeal_id"], "date": r["day"], "outcome": r["outcome"],
                "outcomes_all": codes(r["outcomes_all"]), "due_date": r["due_date"],
                "answer_date": r["answer_date"], "answer_date_source": r["answer_date_source"],
                "evidence": r["evidence"], "org_raw": r["org_raw"],
                "text": r["text"] or "", "address_raw": r["raw_address"],
                "house_id": r["house_id"], "house_address": r["house_address"],
                "group_code": r["group_code"], "municipality": r["municipality"], "agency": r["agency"],
            } for r in rows],
        })

    # ------------------------------------------------------------------ отчёт о проверке
    @app.get("/api/real/answers/proof")
    def answers_proof():
        """Отчёт о разборе по всей области: только подсчёты; точность на разметке не измерялась."""
        empty = {"ready": False, "note": NOT_READY, "accuracy_measured": False, "outcomes_parsed": 0,
                 "by_outcome": {c: 0 for c in OUTCOMES}, "promises": 0, "promises_with_due": 0,
                 "answer_date_from_text": 0, "cases_found": 0, "cases_by_kind": {k: 0 for k in KINDS},
                 "cases_serial_by_kind": {k: 0 for k in KINDS}, "created_at": None}
        try:
            with eng.connect() as con:
                cols = columns(con, "a_proof")
                if not cols:
                    return J(empty)
                row = con.execute(text("SELECT * FROM a_proof ORDER BY created_at DESC LIMIT 1")).mappings().first()
        except OperationalError as e:
            if _missing(e):
                return J(empty)
            raise
        if row is None:
            return J(empty)
        report = dict(empty)
        try:
            report.update(json.loads(row["report"]) if "report" in cols and row["report"] else {})
        except (TypeError, ValueError):
            pass
        if not report["outcomes_parsed"]:                       # таблица прежнего вида, без подробного отчёта
            report.update(outcomes_parsed=int(row["outcomes_parsed"] or 0), cases_found=int(row["cases_found"] or 0),
                          created_at=row["created_at"])
            try:
                report["cases_by_kind"] = {**report["cases_by_kind"], **json.loads(row["cases_by_kind"] or "{}")}
            except (TypeError, ValueError):
                pass
            report["note"] = ("Точность правил не измерена: размеченной вручную выборки ответов пока нет. "
                              "Подробные подсчёты появятся после пересчёта разбора ответов.")
        report["ready"] = True
        report["accuracy_measured"] = False
        return J(report)
