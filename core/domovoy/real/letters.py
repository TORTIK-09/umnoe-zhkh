"""Письма (спека 4 часть 2 + спека 5 пункт 4): письма муниципалитету и УК, шаблоны для карточки, разбор ответов, очередь отправки.

Письмо по заявке составляется двум адресатам: муниципалитету и управляющей компании.
Отправляется на наш ящик (DOMOVOY_LETTERS_TO), в первой строке — «Кому: …».
Режим: self (внутрь портала) или real (наружу) — в настройках.
В карточке заявки на рассмотрении — блок «Шаблон сообщения» с готовым текстом для УК и муниципалитета.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from . import tasks as T

HERE = Path(__file__).parent
LABEL = re.compile(r"\[Домовой\s*#\s*(\d+)\s+(mun|uk)\]", re.I)
KIND = {"mun": "municipality", "uk": "uk"}
# «не решено» проверяется раньше «решено»: иначе отказ читался бы как успех
NOT_SOLVED = re.compile(r"\bне\s+(решен|устранен|исправлен|выполнен)|\bне\s+в\s+(нашей\s+)?компетенции|\bне\s+относится\s+к")
SOLVED = re.compile(r"\b(решено|решена|решен|устранено|устранена|устранен|исправлено|выполнено|работы\s+выполнены)\b")
ACCEPTED = re.compile(r"\b(принято|принята|принят|взято\s+в\s+работу|взяли\s+в\s+работу|в\s+работе)\b")
QUOTE = re.compile(r"^\s*(>|-{2,}\s*(original|исходное|пересылаемое)|от:|from:|\d{1,2}[./]\d{1,2}[./]\d{2,4}.*(пишет|написал)|.*\bwrote:\s*$)", re.I)


@lru_cache(maxsize=1)
def municipalities() -> dict[str, str | None]:
    data = json.loads((HERE / "municipalities.json").read_text(encoding="utf-8"))
    return {i["name"]: (i.get("email") or None) for i in data["items"]}


@lru_cache(maxsize=1)
def uk_contacts() -> dict[int, dict]:
    """UK по домам: {house_id: {name, email}}."""
    import csv
    out = {}
    try:
        with open(HERE / "orgs.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                # orgs.csv has columns: alias, name, type
                # We need house_id mapping - for now return empty dict
                pass
    except Exception:
        pass
    return out


def common_box() -> str | None:
    return (os.environ.get("DOMOVOY_LETTERS_TO") or os.environ.get("SMTP_FROM") or "").strip() or None


def email_for(municipality: str | None) -> str | None:
    """Адрес муниципалитета. Пока настоящего адреса нет — общий ящик; неизвестный муниципалитет — письма нет."""
    known = municipalities()
    if not municipality or municipality not in known:
        return None
    return known[municipality] or common_box()


def uk_email_for(house_id: int | None) -> str | None:
    """Адрес УК по дому. Если нет конкретного адреса — None (в общий ящик УК не пишем)."""
    if not house_id:
        return None
    known = uk_contacts()
    if house_id in known and known[house_id].get("email"):
        return known[house_id]["email"]
    return None


def compose(task: dict, appeal_text: str = "", to_kind: str = "municipality") -> tuple[str, str]:
    """Тема и текст письма. to_kind: 'municipality' или 'uk'. Метка в теме привязывает ответ к заявке."""
    tid = int(task["task_id"])
    until = T.day(task.get("answer_until"))
    body = " ".join((appeal_text or "").split())
    if len(body) > 1500:
        body = body[:1500] + "…"

    if to_kind == "uk":
        subject = f"[Домовой #{tid} uk] Обращение жителя: {task.get('address') or 'адрес не указан'}"
        to_name = "Управляющая компания"
        uk = uk_contacts().get(int(task["house_id"])) if task.get("house_id") else None
        uk_name = uk["name"] if uk else "Управляющая компания"
        lines = [
            f"Кому: {uk_name}",
            "",
            "Здравствуйте!",
            "",
            f"Поступило обращение жителя по дому: {task.get('address') or 'адрес не указан'}",
            f"Тема: {T.group_name(task.get('group_code'))}",
            f"Номер заявки: {tid}",
            "",
            "Текст обращения:",
            body or "(текст не приложен)",
            "",
            "Просим ответить на это письмо" + (f" до {until.strftime('%d.%m.%Y')}" if until else " в течение трёх рабочих дней")
            + ", не меняя тему. В первой строке ответа напишите одно из трёх:",
            "«принято» — вы взяли вопрос в работу;",
            "«решено» — проблема устранена;",
            "«не решено» — устранить не удалось или вопрос не в вашем ведении.",
        ]
    else:
        subject = f"[Домовой #{tid} mun] Обращение жителя: {task.get('address') or 'адрес не указан'}"
        lines = [
            "Кому: администрация муниципалитета",
            "",
            "Здравствуйте!",
            "",
            "В министерство регионального контроля (надзора) поступило обращение жителя.",
            f"Адрес: {task.get('address') or 'не указан'}",
            f"Тема: {T.group_name(task.get('group_code'))}",
            f"Номер заявки: {tid}",
            "",
            "Текст обращения:",
            body or "(текст не приложен)",
            "",
            "Просим ответить на это письмо" + (f" до {until.strftime('%d.%m.%Y')}" if until else " в течение трёх рабочих дней")
            + ", не меняя тему. В первой строке ответа напишите одно из трёх:",
            "«принято» — вы взяли вопрос в работу;",
            "«решено» — проблема устранена;",
            "«не решено» — устранить не удалось или вопрос не в вашем ведении.",
        ]
    return subject, "\n".join(lines)


def compose_template(task: dict, appeal_text: str = "", to_kind: str = "municipality") -> tuple[str, str]:
    """Шаблон сообщения для карточки заявки (пункт 4 спеки 5).
    Возвращает (subject, body) — готовый текст для копирования и ручной отправки.
    to_kind: 'municipality' или 'uk'.
    """
    tid = int(task["task_id"])
    until = T.day(task.get("answer_until"))
    body = " ".join((appeal_text or "").split())
    if len(body) > 1500:
        body = body[:1500] + "…"

    if to_kind == "uk":
        uk = uk_contacts().get(int(task["house_id"])) if task.get("house_id") else None
        uk_name = uk["name"] if uk else "Управляющая компания"
        subject = f"Обращение жителя №{tid}: {task.get('address') or 'адрес не указан'}"
        lines = [
            f"Кому: {uk_name}",
            "",
            "Уважаемые коллеги!",
            "",
            f"Поступило обращение жителя по адресу: {task.get('address') or 'адрес не указан'}",
            f"Тема: {T.group_name(task.get('group_code'))}",
            f"Номер заявки в системе «Домовой»: {tid}",
            "",
            "Текст обращения:",
            body or "(текст не приложен)",
            "",
            "Просим рассмотреть и ответить в течение трёх рабочих дней.",
            "В ответе укажите одно из трёх:",
            "«принято» — вопрос взят в работу;",
            "«решено» — проблема устранена;",
            "«не решено» — устранить не удалось или вопрос не в ведении.",
            "",
            "—",
            "Система «Домовой» (автоматический шаблон)",
        ]
    else:
        subject = f"Обращение жителя №{tid}: {task.get('address') or 'адрес не указан'}"
        lines = [
            "Кому: администрация муниципалитета",
            "",
            "Уважаемые коллеги!",
            "",
            "В министерство регионального контроля (надзора) поступило обращение жителя.",
            f"Адрес: {task.get('address') or 'не указан'}",
            f"Тема: {T.group_name(task.get('group_code'))}",
            f"Номер заявки в системе «Домовой»: {tid}",
            "",
            "Текст обращения:",
            body or "(текст не приложен)",
            "",
            "Просим рассмотреть и ответить в течение трёх рабочих дней.",
            "В ответе укажите одно из трёх:",
            "«принято» — вопрос взят в работу;",
            "«решено» — проблема устранена;",
            "«не решено» — устранить не удалось или вопрос не в ведении.",
            "",
            "—",
            "Система «Домовой» (автоматический шаблон)",
        ]
    return subject, "\n".join(lines)


def on_task_created(con, task: dict) -> tuple[int | None, int | None]:
    """Точка входа из api/real_tasks.py: новая заявка по нашей теме → письма муниципалитету И УК в очередь.
    Возвращает (mun_letter_id, uk_letter_id)."""
    if task.get("out_of_scope"):
        return (None, None)
    created = T.day(task.get("created_at"))
    txt = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""

    # Письмо муниципалитету
    mun_id = None
    to_mun = email_for(task.get("municipality"))
    if to_mun:
        subject, body = compose(task, txt, "municipality")
        mun_id = T.queue_letter(con, int(task["task_id"]), "municipality", to_mun, subject, body, today=created,
                                answer_until=T.day(task.get("answer_until")))
    else:
        T.log_event(con, int(task["task_id"]), "letter_skipped", reason="адрес муниципалитета неизвестен", today=created)

    # Письмо УК
    uk_id = None
    to_uk = uk_email_for(task.get("house_id"))
    if to_uk:
        subject, body = compose(task, txt, "uk")
        uk_id = T.queue_letter(con, int(task["task_id"]), "uk", to_uk, subject, body, today=created,
                               answer_until=T.day(task.get("answer_until")))
    else:
        T.log_event(con, int(task["task_id"]), "letter_skipped", reason="адрес УК неизвестен", today=created)

    return (mun_id, uk_id)


def own_text(body: str) -> str:
    """Текст самого ответа без цитаты нашего письма: в цитате есть все три слова-ответа."""
    out = []
    for line in (body or "").splitlines():
        if QUOTE.search(line):
            break
        out.append(line)
    return "\n".join(out)


def parse_reply(subject: str, body: str) -> dict | None:
    """Ответ на письмо → {task_id, to_kind, reply}. None — разобрать не удалось (нет метки или слова-ответа)."""
    m = LABEL.search(subject or "")
    if not m:
        return None
    low = own_text(body).lower().replace("ё", "е")
    if NOT_SOLVED.search(low):
        reply = "not_solved"
    elif SOLVED.search(low):
        reply = "solved"
    elif ACCEPTED.search(low):
        reply = "accepted"
    else:
        return None
    return {"task_id": int(m.group(1)), "to_kind": KIND[m.group(2).lower()], "reply": reply}


def incoming(con, subject: str, body: str, today: date, source: str = "agent", actor_id: int | None = None) -> dict:
    """Входящее письмо: разобрать и учесть. Непонятное кладётся в список неразобранных."""
    parsed = parse_reply(subject, body)
    if parsed and T.task_row(con, parsed["task_id"]):
        t = T.apply_reply(con, parsed["task_id"], parsed["to_kind"], parsed["reply"], today, source, actor_id)
        return {"parsed": True, **parsed, "status": t["status"]}
    con.execute(text("INSERT INTO t_unparsed (at, subject, body, source) VALUES (:at, :s, :b, :src)"),
                {"at": datetime.now().isoformat(timespec="seconds"), "s": (subject or "")[:300], "b": (body or "")[:4000], "src": source})
    return {"parsed": False}


def pending(con, limit: int = 50) -> list[dict]:
    return [dict(r) for r in con.execute(text(
        "SELECT letter_id, task_id, to_kind, to_email, subject, body FROM t_letters "
        "WHERE sent_at IS NULL AND to_email IS NOT NULL AND subject IS NOT NULL ORDER BY letter_id LIMIT :n"), {"n": int(limit)}).mappings()]


def mark_sent(con, letter_ids: list[int], today: date) -> None:
    for lid in letter_ids:
        row = con.execute(text("SELECT task_id, to_kind FROM t_letters WHERE letter_id = :l AND sent_at IS NULL"), {"l": lid}).first()
        if not row:
            continue
        con.execute(text("UPDATE t_letters SET sent_at = :d WHERE letter_id = :l"), {"d": T.iso(today), "l": lid})
        T.log_event(con, int(row[0]), "letter_sent", reason=row[1], today=today)
