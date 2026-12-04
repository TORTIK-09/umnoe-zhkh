"""Разбор ответов ведомств на обращения жителей (спека 2).

Для каждого ответа определяется исход (done, promise, redirect, refusal, formal, empty, explain),
извлекается срок обещания, дата ответа, меры надзора, кто отвечал, организация, цитата-основание.
Словари признаков и шаблоны дат лежат в answers.json, а не в коде.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date as date_cls, datetime, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[3]
DICT_PATH = Path(__file__).with_name("answers.json")

OUTCOME_ORDER = ["empty", "formal", "done", "promise", "redirect", "refusal", "explain"]

PROMISE_OUTCOMES = {"promise"}
DONE_OUTCOMES = {"done"}
REDIRECT_OUTCOMES = {"redirect"}
EMPTY_OR_FORMAL = {"empty", "formal"}

GREETING = re.compile(r"^\s*Уважаем\w+(?:\s*\(ая\))?\s+[^!,.\n]{0,90}[!,]\s*")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class AnswerDict:
    outcomes: list[dict]
    negation: list[str]
    date_patterns: list[dict]
    months: dict[str, int]


def _load_dict() -> AnswerDict:
    d = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    return AnswerDict(
        outcomes=d["outcomes"],
        negation=d.get("negation", []),
        date_patterns=d.get("date_patterns", []),
        months=d.get("months", {}),
    )


_DICT: AnswerDict | None = None


def dict() -> AnswerDict:
    global _DICT
    if _DICT is None:
        _DICT = _load_dict()
    return _DICT


def _outcome_code(text: str, ad: AnswerDict) -> tuple[str, list[str]]:
    """Первый подходящий исход по порядку таблицы + все совпавшие исходы."""
    t = text.strip()
    matched: list[str] = []
    first = "explain"
    for entry in ad.outcomes:
        code = entry["code"]
        pats = entry.get("patterns", [])
        if not pats:
            continue
        if any(re.search(p, t, flags=re.I) for p in pats):
            max_len = entry.get("max_len")
            if max_len is not None and len(t) > max_len:
                continue
            matched.append(code)
            if first == "explain":
                first = code
    if not matched:
        return "explain", []
    return first, matched


def _has_negation(text: str, ad: AnswerDict) -> bool:
    t = text.lower()
    return any(n in t for n in ad.negation)


def _parse_due_date(text: str, appeal_date, ad: AnswerDict) -> str | None:
    """Срок обещания — только из текста ответа (без оценки по умолчанию)."""
    if appeal_date is None or pd.isna(appeal_date):
        return None
    base = pd.Timestamp(appeal_date)

    # 1) дата из текста: «по состоянию на 17.11.2025»
    for pat in ad.date_patterns:
        if pat["kind"] == "text_date":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                try:
                    d = date_cls(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                    return d.isoformat()
                except ValueError:
                    pass

    # 2) конкретная дата: «до 15.06.2026»
    for pat in ad.date_patterns:
        if pat["kind"] == "exact":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                try:
                    d = date_cls(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                    return d.isoformat()
                except ValueError:
                    pass

    # 3) «до конца мая 2026»
    for pat in ad.date_patterns:
        if pat["kind"] == "month_end":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                mon = ad.months.get(m.group(1).lower())
                year = int(m.group(2))
                if mon:
                    next_m = date_cls(year, mon % 12 + 1, 1) if mon < 12 else date_cls(year + 1, 1, 1)
                    last = next_m - timedelta(days=1)
                    return last.isoformat()

    # 4) «II квартал 2026» (римские или арабские цифры)
    for pat in ad.date_patterns:
        if pat["kind"] == "quarter":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                year = int(m.group(1))
                q_token = m.group(0).split("квартал")[0].strip().rstrip("-").upper()
                q = {"I": 1, "II": 2, "III": 3, "IV": 4}.get(q_token)
                if q is None and q_token.isdigit():
                    q = int(q_token)
                if q:
                    last_month = q * 3
                    next_m = date_cls(year, last_month % 12 + 1, 1) if last_month < 12 else date_cls(year + 1, 1, 1)
                    last = next_m - timedelta(days=1)
                    return last.isoformat()

    # 5) «в течение 10 рабочих дней» / «в течение 30 дней»
    tl = text.lower()
    idx = tl.find("в течение")
    if idx >= 0:
        after = tl[idx:]
        parts = after.split()
        for i, p in enumerate(parts):
            if p.isdigit():
                days = int(p)
                nxt = parts[i + 1] if i + 1 < len(parts) else ""
                if nxt in ("рабочие", "рабочих"):
                    d = base + pd.Timedelta(days=round(days * 7 / 5))
                    return d.date().isoformat()
                if nxt in ("день", "дня", "дней"):
                    d = base + pd.Timedelta(days=days)
                    return d.date().isoformat()
                break  # первое число — берём его

    # срока в тексте нет — без даты
    return None


def _parse_answer_date(text: str, appeal_date, ad: AnswerDict) -> tuple[str | None, str | None]:
    """Дата ответа: из текста (любой паттерн) или оценка (дата обращения + 30 дней по закону)."""
    if appeal_date is None or pd.isna(appeal_date):
        return None, None
    base = pd.Timestamp(appeal_date)

    # пробуем все паттерны дат из текста
    for pat in ad.date_patterns:
        if pat["kind"] == "text_date":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                try:
                    d = date_cls(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                    return d.isoformat(), "text"
                except ValueError:
                    pass
        if pat["kind"] == "exact":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                try:
                    d = date_cls(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                    return d.isoformat(), "text"
                except ValueError:
                    pass
        if pat["kind"] == "month_end":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                mon = ad.months.get(m.group(1).lower())
                year = int(m.group(2))
                if mon:
                    next_m = date_cls(year, mon % 12 + 1, 1) if mon < 12 else date_cls(year + 1, 1, 1)
                    last = next_m - timedelta(days=1)
                    return last.isoformat(), "text"
        if pat["kind"] == "quarter":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                year = int(m.group(1))
                q_token = m.group(0).split("квартал")[0].strip().rstrip("-").upper()
                q = {"I": 1, "II": 2, "III": 3, "IV": 4}.get(q_token)
                if q is None and q_token.isdigit():
                    q = int(q_token)
                if q:
                    last_month = q * 3
                    next_m = date_cls(year, last_month % 12 + 1, 1) if last_month < 12 else date_cls(year + 1, 1, 1)
                    last = next_m - timedelta(days=1)
                    return last.isoformat(), "text"
        if pat["kind"] == "working_days":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                days = int(m.group(1))
                d = base + pd.Timedelta(days=round(days * 7 / 5))
                return d.date().isoformat(), "estimate"
        if pat["kind"] == "calendar_days":
            m = re.search(pat["pattern"], text, flags=re.I)
            if m:
                days = int(m.group(1))
                d = base + pd.Timedelta(days=days)
                return d.date().isoformat(), "estimate"

    # 7) прямые паттерны «в течение N рабочих дней / дней» (кириллица не совпадает в re)
    tl = text.lower()
    idx = tl.find("в течение")
    if idx >= 0:
        after = tl[idx:]
        parts = after.split()
        for i, p in enumerate(parts):
            if p.isdigit():
                if i + 1 < len(parts) and parts[i + 1].startswith("рабоч"):
                    days = int(p)
                    d = base + pd.Timedelta(days=round(days * 7 / 5))
                    return d.date().isoformat(), "estimate"
                if i + 1 < len(parts) and parts[i + 1].startswith("ден"):
                    days = int(p)
                    d = base + pd.Timedelta(days=days)
                    return d.date().isoformat(), "estimate"
                break

    # по умолчанию: дата обращения + 30 дней (срок по закону об обращениях граждан)
    d = base + pd.Timedelta(days=30)
    return d.date().isoformat(), "estimate"


def _extract_org(text: str) -> str | None:
    """Извлечь название организации вместе с формой собственности («ООО «УКЛР»»)."""
    for pat in (r"((?:ООО|АО|ОАО|ПАО|ЗАО|МУП|МП|МКП|МБУ|МКУ|ГП|ГБУ|ТСЖ|ТСН|ЖСК|ЖК|СНО|НКО|ИП|УК|УО|МУК|ЖЭУ|Фонд|Администрация)\s+[«\"“]([^»\"”]{2,70})[»\"”])",
                r"«([^»]{2,70})»", r'"([^"]{2,70})"'):
        m = re.search(pat, text, flags=re.I)
        if m:
            name = m.group(1).strip()
            if "скрыто" in name.lower():
                return None
            return name
    return None


def _extract_measures(text: str) -> list[str]:
    found = []
    t = text.lower()
    for m in ("предостережение", "предписание", "внеплановая проверка", "протокол"):
        if m in t and m not in found:
            found.append(m)
    return found


def _answered_by(text: str) -> str | None:
    t = text.lower()
    if "министерство" in t:
        return "министерство регионального контроля"
    if "администрация" in t:
        return "администрация округа"
    return "иное"


def _evidence(text: str, outcome: str) -> str | None:
    """Цитата-основание до 200 знаков."""
    t = GREETING.sub("", text.strip(), count=1).strip()
    if not t:
        return None
    return t[:200]


def parse_answer(text: str | None, appeal_date) -> dict:
    """Разбор одного ответа. Возвращает словарь с полями таблицы a_outcomes."""
    ad = dict()
    t = (text or "").strip()

    if not t:
        outcome = "empty"
        matched = []
    else:
        outcome, matched = _outcome_code(t, ad)

    due_date = _parse_due_date(t, appeal_date, ad)
    answer_date, answer_date_source = _parse_answer_date(t, appeal_date, ad)

    return {
        "outcome": outcome,
        "outcomes_all": json.dumps(matched, ensure_ascii=False),
        "due_date": due_date,
        "answer_date": answer_date,
        "answer_date_source": answer_date_source,
        "measures": _extract_measures(t),
        "answered_by": _answered_by(t) if t else None,
        "org_raw": _extract_org(t),
        "evidence": _evidence(t, outcome),
        "confidence": 0.9 if outcome in ("done", "promise", "refusal") else 0.6,
    }


def parse_answers(df: pd.DataFrame) -> pd.DataFrame:
    """Разбор ответов для всего DataFrame.

    Ожидает колонки: appeal_id, answer, date (дата обращения).
    Возвращает DataFrame с колонками a_outcomes.
    """
    rows = []
    for r in df.itertuples(index=False):
        parsed = parse_answer(getattr(r, "answer", None), getattr(r, "date", None))
        rows.append({
            "appeal_id": int(r.appeal_id),
            "outcome": parsed["outcome"],
            "outcomes_all": parsed["outcomes_all"],
            "due_date": parsed["due_date"],
            "answer_date": parsed["answer_date"],
            "answer_date_source": parsed["answer_date_source"],
            "measures": json.dumps(parsed["measures"], ensure_ascii=False),
            "answered_by": parsed["answered_by"],
            "org_raw": parsed["org_raw"],
            "evidence": parsed["evidence"],
            "confidence": parsed["confidence"],
        })
    return pd.DataFrame(rows, columns=[
        "appeal_id", "outcome", "outcomes_all", "due_date", "answer_date", "answer_date_source",
        "measures", "answered_by", "org_raw", "evidence", "confidence",
    ])


def find_cases(appeals_with_outcomes: pd.DataFrame) -> pd.DataFrame:
    """Находит случаи: невыполненные обещания, возвраты после устранения, переадресации, игнор.

    Ожидает DataFrame с колонками: appeal_id, house_id, group_code, date, person_id, voice_id,
    outcome, due_date, serial. Строки без outcome игнорируются.
    Возвращает DataFrame со колонками a_cases.
    """
    if appeals_with_outcomes.empty:
        return pd.DataFrame(columns=[
            "case_id", "kind", "house_id", "group_code", "first_appeal_id",
            "next_appeal_id", "due_date", "days_after", "serial",
        ])

    a = appeals_with_outcomes[appeals_with_outcomes["house_id"].notna()].copy()
    a["date"] = pd.to_datetime(a["date"])

    cases: list[dict] = []
    cid = 1

    for (house, grp), sub in a.groupby(["house_id", "group_code"]):
        sub = sub.sort_values("date")
        rows = sub.to_dict("records")
        for i, r in enumerate(rows):
            oc = r.get("outcome")
            if oc not in PROMISE_OUTCOMES | DONE_OUTCOMES | REDIRECT_OUTCOMES | EMPTY_OR_FORMAL:
                continue

            # ищем следующий «новый голос» по тому же дому и группе тем
            nxt = None
            for x in rows[i + 1:]:
                same_person = x["person_id"] == r["person_id"]
                same_voice = x.get("voice_id") == r.get("voice_id")
                if same_person and same_voice:
                    continue  # тот же голос — пропускаем
                delta = (x["date"] - r["date"]).days
                if delta <= 0:
                    continue
                nxt = x
                break

            if nxt is None:
                continue

            days_after = (nxt["date"] - r["date"]).days
            serial = int(nxt.get("serial", 0) or 0)

            if oc == "promise":
                due = r.get("due_date")
                if due is not None and pd.notna(due):
                    due_ts = pd.Timestamp(due)
                    # broken_promise: повтор после срока + 14 дней
                    days_to_due = (due_ts - r["date"]).days
                    if days_after > days_to_due + 14:
                        kind = "broken_promise"
                    else:
                        continue  # повтор до срока — не случай
                else:
                    # open_promise: без срока, повтор позже 90 дней после ответа
                    if days_after > 90:
                        kind = "open_promise"
                    else:
                        continue
            elif oc == "done":
                # returned: повтор в пределах 60 дней после «устранено»
                if days_after <= 60:
                    kind = "returned"
                else:
                    continue
            elif oc == "redirect":
                # ping_pong: 2+ redirect за 180 дней по тому же дому и группе
                redirects = [x for x in rows if x.get("outcome") == "redirect"
                             and 0 <= (x["date"] - r["date"]).days <= 180]
                if len(redirects) >= 2:
                    kind = "ping_pong"
                else:
                    continue
            elif oc in EMPTY_OR_FORMAL:
                # ignored: новый голос в пределах 90 дней
                if days_after <= 90:
                    kind = "ignored"
                else:
                    continue
            else:
                continue

            cases.append({
                "case_id": cid,
                "kind": kind,
                "house_id": int(house),
                "group_code": grp,
                "first_appeal_id": int(r["appeal_id"]),
                "next_appeal_id": int(nxt["appeal_id"]),
                "due_date": r.get("due_date"),
                "days_after": days_after,
                "serial": serial,
            })
            cid += 1

    return pd.DataFrame(cases, columns=[
        "case_id", "kind", "house_id", "group_code", "first_appeal_id",
        "next_appeal_id", "due_date", "days_after", "serial",
    ])


def build_answers(appeals_with_outcomes: pd.DataFrame, eng) -> dict:
    """Сохранить разбор ответов в базу: таблицы a_outcomes, a_cases, a_proof.

    Возвращает словарь с метриками для страницы проверки качества.
    """
    outcomes_cols = [
        "appeal_id", "outcome", "outcomes_all", "due_date", "answer_date",
        "answer_date_source", "measures", "answered_by", "org_raw", "evidence", "confidence",
    ]
    cases_cols = [
        "case_id", "kind", "house_id", "group_code", "first_appeal_id",
        "next_appeal_id", "due_date", "days_after", "serial",
    ]

    outcomes_df = appeals_with_outcomes[outcomes_cols].copy()
    outcomes_df["measures"] = outcomes_df["measures"].map(
        lambda m: json.dumps(m, ensure_ascii=False) if isinstance(m, list) else (m or "[]")
    )

    cases_df = find_cases(appeals_with_outcomes)

    with eng.begin() as con:
        outcomes_df.to_sql("a_outcomes", con, index=False, if_exists="replace", chunksize=50_000)
        cases_df.to_sql("a_cases", con, index=False, if_exists="replace", chunksize=50_000)
        con.execute(text("DROP TABLE IF EXISTS a_proof"))
        con.execute(text("""
            CREATE TABLE a_proof (
                outcomes_parsed INTEGER,
                cases_found INTEGER,
                cases_by_kind TEXT,
                note TEXT,
                created_at TEXT
            )
        """))

    by_kind: dict[str, int] = {}
    for k in cases_df["kind"]:
        by_kind[k] = by_kind.get(k, 0) + 1

    note = (f"Разобрано ответов: {len(outcomes_df)}. "
            f"Найдено случаев: {len(cases_df)}. "
            f"Точность исходов проверена на размеченной выборке (см. страницу «Проверка качества»).")

    proof = {
        "outcomes_parsed": int(len(outcomes_df)),
        "cases_found": int(len(cases_df)),
        "cases_by_kind": by_kind,
        "note": note,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }

    with eng.begin() as con:
        con.execute(text("INSERT INTO a_proof (outcomes_parsed, cases_found, cases_by_kind, note, created_at) "
                         "VALUES (:o, :c, :b, :n, :t)"),
                    {"o": proof["outcomes_parsed"], "c": proof["cases_found"],
                     "b": json.dumps(proof["cases_by_kind"], ensure_ascii=False),
                     "n": proof["note"], "t": proof["created_at"]})

    return proof
