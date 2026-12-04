"""API контроля ответов ведомств (спека 2).

Маршруты:
  GET /api/real/answers/summary?date_from&date_to&agency&group&channel
  GET /api/real/answers/cases?kind&agency&municipality&group&org_id&no_serial&limit&offset
  GET /api/real/answers/appeals?outcome&agency&group&q&limit&offset
  GET /api/real/answers/proof
"""
from __future__ import annotations

import json
from datetime import date as date_cls
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import text

router = APIRouter()


def register_answers(app, eng, write_lock, J, meta: dict, d_max: date_cls) -> None:
    """Регистрация маршрутов на приложении. Вызывается из api/app.py."""

    def territories(request: Request):
        t = getattr(request.state, "territories", None)
        return set(t) if t else None

    @app.get("/api/real/answers/summary")
    def answers_summary(request: Request,
                        date_from: str | None = None,
                        date_to: str | None = None,
                        agency: str | None = None,
                        group: str | None = None,
                        channel: str | None = None):
        own = territories(request)
        try:
            with eng.connect() as con:
                sql = """
                    SELECT a.outcome, a.answer_date, a.measures, a.org_raw, a.evidence,
                           ap.house_id, ap.group_code, ap.municipality, ap.agency, ap.channel
                    FROM a_outcomes a
                    JOIN appeals ap ON ap.appeal_id = a.appeal_id
                    WHERE 1=1
                """
                params: dict = {}
                if date_from:
                    sql += " AND a.answer_date >= :df"
                    params["df"] = date_from
                if date_to:
                    sql += " AND a.answer_date <= :dt"
                    params["dt"] = date_to
                if agency:
                    sql += " AND ap.agency = :ag"
                    params["ag"] = agency
                if group:
                    sql += " AND ap.group_code = :g"
                    params["g"] = group
                if channel:
                    sql += " AND ap.channel = :ch"
                    params["ch"] = channel
                if own is not None:
                    names = sorted(own)
                    keys = ", ".join(f":own{i}" for i in range(len(names)))
                    params.update({f"own{i}": n for i, n in enumerate(names)})
                    sql += f" AND ap.house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"

                rows = con.execute(text(sql), params).mappings().all()
        except Exception:
            return J({
                "total": 0, "by_outcome": {},
                "share_done": 0, "share_promise": 0, "share_redirect": 0,
                "share_refusal": 0, "share_formal": 0, "share_empty": 0, "share_explain": 0,
                "agency_by": [], "cases_total": 0, "cases_by_kind": {},
            })

        total = len(rows)
        by_outcome: dict[str, int] = {}
        for r in rows:
            by_outcome[r["outcome"]] = by_outcome.get(r["outcome"], 0) + 1

        def share(code: str) -> float:
            return round(by_outcome.get(code, 0) / total, 3) if total else 0.0

        by_agency: dict[str, dict] = {}
        for r in rows:
            ag = r["agency"] or "неизвестно"
            e = by_agency.setdefault(ag, {"total": 0})
            e["total"] += 1
            e[r["outcome"]] = e.get(r["outcome"], 0) + 1
        agency_rows = []
        for ag, e in by_agency.items():
            t = e["total"]
            agency_rows.append({
                "agency": ag, "total": t,
                "share_done": round(e.get("done", 0) / t, 3) if t else 0,
                "share_promise": round(e.get("promise", 0) / t, 3) if t else 0,
                "share_redirect": round(e.get("redirect", 0) / t, 3) if t else 0,
                "share_refusal": round(e.get("refusal", 0) / t, 3) if t else 0,
                "share_formal": round(e.get("formal", 0) / t, 3) if t else 0,
            })
        agency_rows.sort(key=lambda x: x["total"], reverse=True)

        cases_by_kind: dict[str, int] = {}
        try:
            cases_sql = "SELECT kind, house_id FROM a_cases"
            cparams: dict = {}
            if own is not None:
                names = sorted(own)
                keys = ", ".join(f":own{i}" for i in range(len(names)))
                cparams.update({f"own{i}": n for i, n in enumerate(names)})
                cases_sql += f" WHERE house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
            with eng.connect() as con:
                case_rows = con.execute(text(cases_sql), cparams).mappings().all()
            cases_by_kind: dict[str, int] = {}
            for r in case_rows:
                cases_by_kind[r["kind"]] = cases_by_kind.get(r["kind"], 0) + 1
        except Exception:
            case_rows = []
            cases_by_kind = {}

        return J({
            "total": total, "by_outcome": by_outcome,
            "share_done": share("done"), "share_promise": share("promise"),
            "share_redirect": share("redirect"), "share_refusal": share("refusal"),
            "share_formal": share("formal"), "share_empty": share("empty"),
            "share_explain": share("explain"),
            "agency_by": agency_rows,
            "cases_total": len(case_rows), "cases_by_kind": cases_by_kind,
        })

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
        own = territories(request)
        sql = """
            SELECT c.case_id, c.kind, c.house_id, c.group_code, c.first_appeal_id,
                   c.next_appeal_id, c.due_date, c.days_after, c.serial,
                   h.address, h.district, h.municipality,
                   a1.outcome AS first_outcome, a1.evidence AS first_evidence, a1.due_date AS first_due_date,
                   a2.outcome AS next_outcome, a2.evidence AS next_evidence,
                   ap1.text AS first_text, ap2.text AS next_text,
                   ap1.date AS first_date, ap2.date AS next_date,
                   ap1.agency AS first_agency
            FROM a_cases c
            JOIN houses h ON h.house_id = c.house_id
            JOIN a_outcomes a1 ON a1.appeal_id = c.first_appeal_id
            JOIN a_outcomes a2 ON a2.appeal_id = c.next_appeal_id
            JOIN appeals ap1 ON ap1.appeal_id = c.first_appeal_id
            JOIN appeals ap2 ON ap2.appeal_id = c.next_appeal_id
            WHERE 1=1
        """
        params: dict = {}
        if kind:
            sql += " AND c.kind = :k"
            params["k"] = kind
        if agency:
            sql += " AND ap1.agency = :ag"
            params["ag"] = agency
        if group:
            sql += " AND ap1.group_code = :g"
            params["g"] = group
        if municipality:
            sql += " AND h.municipality = :m"
            params["m"] = municipality
        if org_id:
            sql += " AND (a1.org_raw = :o OR a2.org_raw = :o)"
            params["o"] = org_id
        if no_serial:
            sql += " AND c.serial = 0"
        if own is not None:
            names = sorted(own)
            keys = ", ".join(f":own{i}" for i in range(len(names)))
            params.update({f"own{i}": n for i, n in enumerate(names)})
            sql += f" AND c.house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
        sql += " ORDER BY c.case_id LIMIT :l OFFSET :o"
        params["l"] = limit
        params["o"] = offset

        try:
            with eng.connect() as con:
                rows = con.execute(text(sql), params).mappings().all()
        except Exception:
            return J({"total": 0, "items": []})

        return J({
            "total": len(rows),
            "items": [
                {
                    "case_id": r["case_id"], "kind": r["kind"],
                    "house_id": r["house_id"], "address": r["address"],
                    "district": r["district"], "municipality": r["municipality"],
                    "group_code": r["group_code"],
                    "first_appeal_id": r["first_appeal_id"],
                    "next_appeal_id": r["next_appeal_id"],
                    "first_date": r["first_date"], "next_date": r["next_date"],
                    "first_outcome": r["first_outcome"], "next_outcome": r["next_outcome"],
                    "first_evidence": r["first_evidence"], "next_evidence": r["next_evidence"],
                    "first_text": r["first_text"], "next_text": r["next_text"],
                    "first_agency": r["first_agency"],
                    "due_date": r["due_date"], "days_after": r["days_after"],
                    "serial": bool(r["serial"]),
                }
                for r in rows
            ],
        })

    @app.get("/api/real/answers/appeals")
    def answers_appeals(request: Request,
                        outcome: str | None = None,
                        agency: str | None = None,
                        group: str | None = None,
                        q: str | None = None,
                        limit: int = Query(50, ge=1, le=500),
                        offset: int = Query(0, ge=0)):
        own = territories(request)
        sql = """
            SELECT a.appeal_id, a.outcome, a.outcomes_all, a.due_date, a.answer_date, a.evidence, a.org_raw,
                   ap.text, ap.address_raw, ap.house_id, ap.group_code, ap.municipality, ap.agency,
                   ap.date, h.address AS house_address
            FROM a_outcomes a
            JOIN appeals ap ON ap.appeal_id = a.appeal_id
            LEFT JOIN houses h ON h.house_id = ap.house_id
            WHERE 1=1
        """
        params: dict = {}
        if outcome:
            sql += " AND a.outcome = :oc"
            params["oc"] = outcome
        if agency:
            sql += " AND ap.agency = :ag"
            params["ag"] = agency
        if group:
            sql += " AND ap.group_code = :g"
            params["g"] = group
        if q:
            sql += " AND (ap.text LIKE :qq OR ap.address_raw LIKE :qq)"
            params["qq"] = f"%{q}%"
        if own is not None:
            names = sorted(own)
            keys = ", ".join(f":own{i}" for i in range(len(names)))
            params.update({f"own{i}": n for i, n in enumerate(names)})
            sql += f" AND ap.house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
        sql += " ORDER BY ap.date DESC LIMIT :l OFFSET :o"
        params["l"] = limit
        params["o"] = offset

        with eng.connect() as con:
            rows = con.execute(text(sql), params).mappings().all()

        return J({
            "total": len(rows),
            "items": [
                {
                    "appeal_id": r["appeal_id"], "outcome": r["outcome"],
                    "outcomes_all": r["outcomes_all"],
                    "due_date": r["due_date"], "answer_date": r["answer_date"],
                    "evidence": r["evidence"], "org_raw": r["org_raw"],
                    "text": r["text"], "address_raw": r["address_raw"],
                    "house_id": r["house_id"], "house_address": r["house_address"],
                    "group_code": r["group_code"], "municipality": r["municipality"],
                    "agency": r["agency"], "date": r["date"],
                }
                for r in rows
            ],
        })

    @app.get("/api/real/answers/proof")
    def answers_proof():
        try:
            with eng.connect() as con:
                row = con.execute(text("""
                    SELECT outcomes_parsed, cases_found, cases_by_kind, note, created_at
                    FROM a_proof ORDER BY created_at DESC LIMIT 1
                """)).mappings().first()
        except Exception:
            return J({
                "outcomes_parsed": 0, "cases_found": 0, "cases_by_kind": {},
                "note": "Таблицы контроля ответов ещё не созданы. Запустите сборку базы (спека 2).",
            })
        if row is None:
            return J({
                "outcomes_parsed": 0, "cases_found": 0, "cases_by_kind": {},
                "note": "Разбор ответов ещё не выполнен. Запустите сборку базы (спека 2).",
            })
        return J({
            "outcomes_parsed": int(row["outcomes_parsed"]),
            "cases_found": int(row["cases_found"]),
            "cases_by_kind": json.loads(row["cases_by_kind"] or "{}"),
            "note": row["note"],
        })
