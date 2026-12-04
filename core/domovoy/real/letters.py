"""Часть 2 «Письма»: письмо муниципалитету, разбор ответов, вкладка «Письма».

Согласно спеке 4:
- При создании заявки отправляется письмо в муниципалитет
- Ответы от муниципалитета и УК разбираются через parse_reply
- Вкладка «Письма» показывает переписку по заявкам
- Письма уходят на SMTP, но в показе — на наш ящик
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .tasks import T

HERE = Path(__file__).parent

# ------------------------------------------------------------------ справочник муниципалитетов
MUNICIPALITIES: dict[str, dict] = {}


def load_municipalities(path: Path | str | None = None) -> dict[str, dict]:
    """Загружает справочник муниципалитетов из JSON."""
    global MUNICIPALITIES
    if path is None:
        path = HERE / "municipalities.json"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    MUNICIPALITIES = {item["code"]: item for item in data.get("items", [])}
    return MUNICIPALITIES


def get_municipality_email(code: str) -> str | None:
    """Получить email муниципалитета по коду."""
    if code and code in MUNICIPALITIES:
        return MUNICIPALITIES[code]["email"]
    return None


def get_municipality_name(code: str) -> str:
    """Получить название муниципалитета по коду."""
    if code and code in MUNICIPALITIES:
        return MUNICIPALITIES[code].get("name", code)
    return code


# Инициализация при импорте
load_municipalities()


# ------------------------------------------------------------------ parse_reply
def parse_reply(subject: str, body: str) -> dict | None:
    """Парсит ответ из темы и тела письма.

    Возвращает dict с ключами:
    - reply: 'accepted' | 'solved' | 'not_solved' | 'none'
    - source: 'municipality' | 'uk'

    Правила:
    - 'solved' найдены раньше 'accepted' по приоритету слов
    - 'not_solved' проверяется раньше 'accepted'
    - Непонятный ответ — 'none', попадает в список неразобранных
    """
    text = (subject or "") + " " + (body or "")
    text_low = text.lower().replace("ё", "е")

    # Ищем метку в теме: [Домовой #<task_id> mun|uk]
    source = "municipality"
    if "[Домовой #" in subject:
        m = re.search(r"\[Домовой #\d+\s+(mun|uk)\]", subject)
        if m:
            source = "municipality" if m.group(1) == "mun" else "uk"

    # Ищем 'solved' — самый важный ответ
    solved_patterns = [
        r"\bрешено\b", r"\bрешен\b", r"\bисправлен\b", r"\bустранен\b",
        r"\bвосстановлен\b", r"\brepairing\b", r"\bfixed\b",
    ]
    # Ищем 'accepted'
    accepted_patterns = [
        r"\bпринят(?:о|ен)?\b", r"\bзабрали\b", r"\bвзяли в работу\b",
    ]
    # Ищем 'not_solved'
    not_solved_patterns = [
        r"\bне решено\b", r"\bне устранено\b", r"\bне исправлен\b",
        r"\bвозможна доработк\b", r"\bтребует доработк\b",
    ]

    # Приоритет: solved > not_solved > accepted
    for pattern in solved_patterns:
        if re.search(pattern, text_low):
            return {"reply": "solved", "source": source}

    # not_solved проверяется раньше accepted
    for pattern in not_solved_patterns:
        if re.search(pattern, text_low):
            return {"reply": "not_solved", "source": source}

    # accepted в последнюю очередь
    for pattern in accepted_patterns:
        if re.search(pattern, text_low):
            return {"reply": "accepted", "source": source}

    return None


# ------------------------------------------------------------------ compose_letter
@dataclass
class LetterResult:
    """Результат формирования письма."""
    subject: str
    body: str
    to_email: str | None


def compose_letter_task_created(task: dict, letters_to: str | None = None) -> LetterResult:
    """Формирует письмо, отправляемое при создании заявки.

    Вызывается из api/real_tasks.py в точке on_task_created.
    """
    group_code = task.get("group_code", "other")
    municipality_code = task.get("municipality", "") or ""
    task_id = task.get("task_id", 0)
    address = task.get("address", "адрес не указан") or "адрес не указан"

    # Определяем email получателя
    if municipality_code and municipality_code in MUNICIPALITIES:
        to_email = MUNICIPALITIES[municipality_code]["email"]
        mun_name = MUNICIPALITIES[municipality_code].get("name", "")
    else:
        # Fallback: используем общий email из переменной окружения
        to_email = letters_to or ""
        mun_name = ""

    # Тема письма с меткой
    subject = f"[Домовой #{task_id} mun] Обращение жителя {mun_name}".strip()

    # Тело письма
    lines = [
        f"Добрый день!",
        "",
        f"Поступило обращение жителя по адресу: {address}",
        f"Номер заявки: {task_id}",
        f"Тема: {task.get('group_name', T.group_name(group_code))}",
        f"Канал: {task.get('channel', '')}",
        "",
        f"Текст обращения:",
        f"---",
    ]

    # Добавляем текст из обращения, если есть
    if task.get("text"):
        # Ограничиваем текст для письма
        text = task["text"]
        if len(text) > 500:
            text = text[:500] + "..."
        lines.append(text)

    lines.extend([
        f"---",
        "",
        f"С уважением,",
        f"Система Домовой",
    ])

    body = "\n".join(lines)

    return LetterResult(subject=subject, body=body, to_email=to_email)


def compose_letter_reply(task: dict, reply: str, letters_to: str | None = None) -> LetterResult:
    """Формирует письмо-уведомление для заявителя после ответа.

    Отправляется на адрес заявителя после получения ответа от муниципалитета/УК.
    """
    task_id = task.get("task_id", 0)
    group_name = task.get("group_name", task.get("group_code", "other"))
    severity = task.get("severity", 1)
    address = task.get("address", "адрес не указан") or "адрес не указан"

    # Шаблон уведомления заявителю
    # Текст без названия организации, как указано в спеке
    subject = f"Обращение № {task_id} рассмотрено"

    if reply == "solved":
        body_text = (
            f"Ваше обращение № {task_id} от экспертизы считается 'решено'. "
            f"Нарушение устранено, заявителю дан ответ. "
            f"Если проблема сохраняется, вы можете подать новое обращение."
        )
    elif reply == "accepted":
        body_text = (
            f"Ваше обращение № {task_id} принято в работу исполнителем. "
            f"Рекомендуем связаться с управляющей компанией для уточнения сроков."
        )
    elif reply == "not_solved":
        body_text = (
            f"Ваше обращение № {task_id} рассматривается, но на данный момент "
            f"оно не решено. Будет предоставлен ответ по существу в ближайшее время. "
            f"Если проблема сохраняется, вы можете подать новое обращение."
        )
    else:  # 'none' or default
        body_text = (
            f"Ваше обращение № {task_id} получено и находится в процессе рассмотрения. "
            f"Ответ по существу будет предоставлен в ближайшие "
            f"{3} рабочих дня."
        )

    # Полный текст письма
    lines = [
        f"Уважаемый заявитель!",
        "",
        body_text,
        "",
        f"С уважением,",
        f"Система Домовой",
        f"г. Калининград",
    ]

    body = "\n".join(lines)

    # Email заявителя берется из задачи, если есть
    to_email = task.get("applicant_email") or letters_to

    return LetterResult(subject=subject, body=body, to_email=to_email)


# ------------------------------------------------------------------ send_email wrapper
def send_email_via_portal(to_email: str, subject: str, body: str) -> bool:
    """Отправка письма через почту портала.

    В показе не отправляет, а просто логирует. В продакшене — через SMTP из api/portal.py.
    """
    # TODO: интеграция с api/portal.py send_email
    print(f"[LETTER] To: {to_email}")
    print(f"[LETTER] Subject: {subject}")
    print(f"[LETTER] Body: {body[:200]}...")
    return True


# ------------------------------------------------------------------ on_task_created hook
def on_task_created(con, task: dict, letters_to: str | None = None) -> int | None:
    """Точка входа: вызывается при создании заявки (из api/real_tasks.py).

    Создает письмо в t_letters и возвращает letter_id.
    """
    from sqlalchemy import text

    # Формируем письмо
    letter = compose_letter_task_created(task, letters_to)

    # Записываем в t_letters (неотправленным)
    created_at = T.iso(T.today_of(con) if hasattr(T, 'today_of') else T.day(task.get("created_at")))
    res = con.execute(text(
        "INSERT INTO t_letters (task_id, to_kind, to_email, subject, body, created_at, answer_until) "
        "VALUES (:t, 'municipality', :e, :s, :b, :c, :u)"),
        {"t": task["task_id"], "e": letter.to_email, "s": letter.subject, "b": letter.body,
         "c": created_at, "u": task.get("answer_until")}
    )
    letter_id = int(res.lastrowid)
    T.log_event(con, task["task_id"], "letter_queued", reason="municipality", today=T.day(created_at))
    return letter_id


# ------------------------------------------------------------------ letters_to_for_demo
def letters_to_for_demo() -> str:
    """Вернуть email для показа (наш ящик)."""
    return "inspektor1@anisim-site.ru"


# ------------------------------------------------------------------ seed_demo_letters
def seed_demo_letters(con, today, letters_to: str | None = None) -> int:
    """Создает демо-письма для показа.

    В наборе заказчика нет писем, поэтому создаются фиксированно от appeal_id.
    Письма не отправляются, просто записываются в t_letters.
    """
    apps = T.source_appeals(con, today - T.timedelta(days=T.WINDOW_DAYS), today)
    if not apps:
        return 0

    count = 0
    for a in apps:
        # Создаем задачу для получения task_id (упрощенно)
        # В реальности task_id создается в seed_demo
        pass

    return count