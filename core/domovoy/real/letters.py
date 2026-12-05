"""Письма (спека 4, часть 2; спека 5, пункт 4): письма муниципалитету и управляющей компании, шаблон для карточки,
разбор ответов, очередь отправки.

Настоящих адресов исполнителей пока нет: письма уходят на наш ящик, а кому они написаны — в первой строке «Кому: …».
Отправляет письма почта портала; здесь — только текст, очередь и разбор.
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


def common_box() -> str | None:
    return (os.environ.get("DOMOVOY_LETTERS_TO") or os.environ.get("SMTP_FROM") or "").strip() or None


def email_for(municipality: str | None) -> str | None:
    """Адрес муниципалитета. Пока настоящего адреса нет — общий ящик; неизвестный муниципалитет — письма нет."""
    known = municipalities()
    if not municipality or municipality not in known:
        return None
    return known[municipality] or common_box()


def uk_name_for(con, house_id) -> str | None:
    """Управляющая компания дома — по данным о домах. Нет данных — None."""
    if house_id is None or "uk_name" not in T._columns(con, "houses"):
        return None
    name = con.execute(text("SELECT uk_name FROM houses WHERE house_id = :h"), {"h": int(house_id)}).scalar()
    name = str(name or "").strip()
    return None if not name or "не определен" in name.lower().replace("ё", "е") else name


def to_line(to_kind: str, task: dict, uk_name: str | None = None) -> str:
    """Первая строка письма: кому оно написано. Письма идут на наш ящик, адресат виден из текста."""
    if to_kind == "uk":
        return f"Кому: {uk_name or 'управляющая компания дома'}"
    mun = task.get("municipality")
    return f"Кому: администрация — {mun}" if mun else "Кому: администрация муниципалитета"


def compose(task: dict, appeal_text: str = "", to_kind: str = "municipality", uk_name: str | None = None,
            label: bool = True) -> tuple[str, str]:
    """Тема и текст письма муниципалитету или управляющей компании. Метка в теме привязывает ответ к заявке.

    label=False — шаблон для карточки: тот же текст без метки, его отправляют вручную."""
    tid = int(task["task_id"])
    until = T.day(task.get("answer_until"))
    body = " ".join((appeal_text or "").split())
    if len(body) > 1500:
        body = body[:1500] + "…"
    address = task.get("address") or "адрес не указан"
    mark = "uk" if to_kind == "uk" else "mun"
    subject = (f"[Домовой #{tid} {mark}] " if label else "") + f"Обращение жителя: {address}"
    reply_how = "Просим ответить на это письмо" if label else "Просим ответить"
    lines = [
        to_line(to_kind, task, uk_name),
        "",
        "Здравствуйте!",
        "",
        "В министерство регионального контроля (надзора) поступило обращение жителя"
        + (" дома, которым вы управляете." if to_kind == "uk" else "."),
        f"Адрес: {task.get('address') or 'не указан'}",
        f"Тема: {T.group_name(task.get('group_code'))}",
        f"Номер заявки: {tid}",
        "",
        "Текст обращения:",
        body or "(текст не приложен)",
        "",
        reply_how + (f" до {until.strftime('%d.%m.%Y')}" if until else " в течение трёх рабочих дней")
        + (", не меняя тему." if label else ".") + " В первой строке ответа напишите одно из трёх:",
        "«принято» — вы взяли вопрос в работу;",
        "«решено» — проблема устранена;",
        "«не решено» — устранить не удалось или вопрос не в вашем ведении.",
    ]
    return subject, "\n".join(lines)


def template(con, task: dict, to_kind: str) -> dict:
    """Шаблон сообщения для карточки заявки «На рассмотрении»: готовый текст, который копируют и отправляют сами."""
    if to_kind not in ("municipality", "uk"):
        raise T.TaskError("Адресат — муниципалитет или управляющая компания", 422)
    txt = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""
    uk = uk_name_for(con, task.get("house_id"))
    subject, body = compose(task, txt, to_kind, uk, label=False)
    return {"to_kind": to_kind, "subject": subject, "body": body,
            "to_name": (uk if to_kind == "uk" else task.get("municipality")) or None}


def on_task_created(con, task: dict) -> int | None:
    """Точка входа из api/real_tasks.py: новая заявка по нашей теме → письма муниципалитету и управляющей компании.

    Настоящих адресов компаний нет, поэтому письмо для УК уходит на наш общий ящик — с первой строкой «Кому: …».
    Компания дома неизвестна или общего ящика нет — письма для УК нет, и в историю об этом не пишем."""
    if task.get("out_of_scope"):
        return None
    tid = int(task["task_id"])
    created = T.day(task.get("created_at"))
    until = T.day(task.get("answer_until"))
    txt = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""
    uk, box = uk_name_for(con, task.get("house_id")), common_box()
    if uk and box:
        subject, body = compose(task, txt, "uk", uk)
        T.queue_letter(con, tid, "uk", box, subject, body, today=created, answer_until=until)
    to = email_for(task.get("municipality"))
    if not to:
        T.log_event(con, tid, "letter_skipped", reason="адрес муниципалитета неизвестен", today=created)
        return None
    subject, body = compose(task, txt)
    return T.queue_letter(con, tid, "municipality", to, subject, body, today=created, answer_until=until)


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
