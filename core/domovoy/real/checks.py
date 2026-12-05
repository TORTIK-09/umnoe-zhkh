"""Нейросеть-фильтр (спека 5, пункт 3): перепроверка алгоритма на контрольных пунктах.

Нейросеть ничего не решает и ничего не меняет. Она только поднимает флажки,
когда не согласна с алгоритмом. Решает человек.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from . import tasks as T

HERE = Path(__file__).parent

# ──────────────────────────────────────────────────────────────────────
# Настройки
# ──────────────────────────────────────────────────────────────────────

AI_ENABLED = os.environ.get("DOMOVOY_AI_ENABLED") == "1"
AI_MODEL = os.environ.get("DOMOVOY_AI_MODEL") or "gpt-4o-mini"
AI_TIMEOUT = float(os.environ.get("DOMOVOY_AI_TIMEOUT", "30"))

# Точки проверки
CHECK_POINTS = (
    "intake",          # заявка пришла: тема и серьёзность
    "noise",           # шум: пустой/бессмысленный/реклама/дубль
    "address",         # адрес: дом из разбора ↔ адрес в тексте
    "reply_mun",       # ответ муниципалитета: «решено» ↔ смысл
    "reply_uk",        # ответ УК: «решено» ↔ смысл
    "resolve",         # итог инспектора: «решено» ↔ пояснение
    "import",          # загрузка файла: колонки
)

POINT_LABELS = {
    "intake": "Заявка пришла",
    "noise": "Шум",
    "address": "Адрес",
    "reply_mun": "Ответ муниципалитета",
    "reply_uk": "Ответ УК",
    "resolve": "Итог инспектора",
    "import": "Загрузка файла",
}

# ──────────────────────────────────────────────────────────────────────
# Очередь проверок (в памяти, для простоты; при перезапуске теряется — это ок)
# ──────────────────────────────────────────────────────────────────────

_queue: list[dict] = []
_queue_lock = threading.Lock()
_worker_started = False


def _queue_check(task_id: int, point: str, algo_value: str, payload: dict) -> None:
    """Добавить проверку в очередь."""
    if point not in CHECK_POINTS:
        return
    with _queue_lock:
        _queue.append({
            "task_id": task_id,
            "point": point,
            "algo_value": algo_value,
            "payload": payload,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })


def _worker() -> None:
    """Фоновый воркер: забирает проверки из очереди и вызывает нейросеть."""
    global _worker_started
    _worker_started = True
    while True:
        item = None
        with _queue_lock:
            if _queue:
                item = _queue.pop(0)
        if item:
            try:
                _run_check(item)
            except Exception:  # noqa: BLE001 — одна ошибка не должна ронять воркер
                pass
        else:
            time.sleep(1)


def ensure_worker() -> None:
    """Запустить воркер, если ещё не запущен."""
    global _worker_started
    if not _worker_started and AI_ENABLED:
        t = threading.Thread(target=_worker, daemon=True)
        t.start()


# ──────────────────────────────────────────────────────────────────────
# Промпты для каждой точки проверки
# ──────────────────────────────────────────────────────────────────────

PROMPTS = {
    "intake": """Ты — аналитик ЖКХ. Сравни решение правил и нейросети по входящей заявке.

Правила определили:
- Тема: {group_name}
- Серьёзность: {severity_name} ({severity})

Текст обращения:
{text}

Дай краткий вывод (1-2 предложения): согласен ли ты с темой и серьёзностью?
Если нет — какую тему и серьёзность бы ты дал и почему (цитата из текста).
Ответ на русском, без лишних слов.""",

    "noise": """Ты — аналитик ЖКХ. Оцени, является ли текст обращения шумом.

Текст:
{text}

Шум — это: пустой текст, бессмыслица, реклама/спам, дубль уже открытой заявки.
Если это дубль — укажи номер похожей заявки.

Ответ в формате:
- Шум: да/нет
- Тип: пустой/бессмысленный/реклама/дубль
- Комментарий: ...
- Дубль заявки: №... (если дубль)""",

    "address": """Ты — аналитик ЖКХ. Сравни адрес из автоматического разбора и адрес в тексте обращения.

Адрес по разбору: {parsed_address}
Адрес в тексте: {text_address}
Полный текст: {text}

Совпадают ли они? Если нет — какой дом в тексте и в чём расхождение.
Ответ кратко, на русском.""",

    "reply_mun": """Ты — аналитик ЖКХ. Проверь, соответствует ли ответ муниципалитета фактическому смыслу письма.

Формальный ответ: {reply}
Текст ответа:
{body}

Словом «решено»unicipалитет может скрывать: «работы запланированы на март», «предписание выдано», «не в ведении».
Определи истинный смысл: решено / принято в работу / не решено.
Если формальный ответ «решено», а по смыслу — нет — укажи цитату.
Ответ кратко, на русском.""",

    "reply_uk": """Ты — аналитик ЖКХ. Проверь, соответствует ли ответ управляющей компании фактическому смыслу письма.

Формальный ответ: {reply}
Текст ответа:
{body}

Словом «решено» УК может скрывать: «работы запланированы», «материалы заказаны», «не в компетенции».
Определи истинный смысл: решено / принято в работу / не решено.
Если формальный ответ «решено», а по смыслу — нет — укажи цитату.
Ответ кратко, на русском.""",

    "resolve": """Ты — аналитик ЖКХ. Проверь, соответствует ли отметка инспектора «решено» смыслу пояснения.

Отметка: {outcome}
Пояснение инспектора:
{note}

Если отмечено «решено», а в пояснении — «предписание выдано», «работы не начаты», «ждём УК» — это расхождение.
Ответ: расхождение есть/нет. Если есть — цитата из пояснения.""",

    "import": """Ты — аналитик ЖКХ. Проверь, правильно ли определены колонки в загружаемом файле.

Заголовки колонок: {headers}
Примеры первых 3 строк:
{sample_rows}

Справочник наших полей (intake_fields.json):
{fields_ref}

Для каждой колонки укажи: наше поле / уверенность (0-1) / комментарий.
Если колонка не нужна (фамилии, телефоны) — отметь «пропустить».
Ответ в JSON: {{"колонка": {{"field": "...", "confidence": 0.9, "note": "..."}}}}""",
}


# ──────────────────────────────────────────────────────────────────────
# Вызов нейросети
# ──────────────────────────────────────────────────────────────────────

_ai_client = None
_ai_client_lock = threading.Lock()


def _get_ai_client():
    global _ai_client
    if _ai_client is not None:
        return _ai_client
    with _ai_client_lock:
        if _ai_client is not None:
            return _ai_client
        try:
            from ai.client import AIClient  # noqa: PLC0415
            _ai_client = AIClient(model=AI_MODEL, timeout=AI_TIMEOUT)
        except Exception:  # noqa: BLE001
            _ai_client = False  # маркер: клиент недоступен
    return _ai_client


def _call_ai(prompt: str) -> str | None:
    """Вызвать нейросеть. Возвращает текст ответа или None если нейросеть недоступна."""
    client = _get_ai_client()
    if not client:
        return None
    try:
        return client.chat(prompt, max_tokens=500)
    except Exception:  # noqa: BLE001
        return None


# ──────────────────────────────────────────────────────────────────────
# Запуск проверок
# ──────────────────────────────────────────────────────────────────────

def check_intake(con, task: dict) -> None:
    """Точка 1: заявка пришла — тема и серьёзность."""
    if not AI_ENABLED:
        return
    r = T.rules()
    group_name = r["group_names"].get(task.get("group_code") or "other", task.get("group_code") or "Прочее")
    sev_name = T.SEVERITY_NAMES.get(task.get("severity"), "")
    text_ = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""
    prompt = PROMPTS["intake"].format(
        group_name=group_name,
        severity_name=sev_name,
        severity=task.get("severity"),
        text=text_[:2000],
    )
    _queue_check(task["task_id"], "intake", f"{group_name} / {sev_name}", {"prompt": prompt, "text": text_[:2000]})


def check_noise(con, task: dict) -> None:
    """Точка 2: шум."""
    if not AI_ENABLED:
        return
    text_ = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""
    prompt = PROMPTS["noise"].format(text=text_[:2000])
    _queue_check(task["task_id"], "noise", "check_noise", {"prompt": prompt, "text": text_[:2000]})


def check_address(con, task: dict) -> None:
    """Точка 3: адрес."""
    if not AI_ENABLED:
        return
    parsed = task.get("address") or "не определён"
    text_ = con.execute(text("SELECT text FROM appeals WHERE appeal_id = :a"), {"a": int(task["appeal_id"])}).scalar() or ""
    prompt = PROMPTS["address"].format(parsed_address=parsed, text_address=parsed, text=text_[:2000])
    _queue_check(task["task_id"], "address", parsed, {"prompt": prompt, "text": text_[:2000]})


def check_reply(con, task_id: int, to_kind: str, reply: str, body: str) -> None:
    """Точки 4-5: ответы муниципалитета и УК."""
    if not AI_ENABLED:
        return
    point = "reply_mun" if to_kind == "municipality" else "reply_uk"
    prompt = PROMPTS[point].format(reply=reply, body=body[:2000])
    _queue_check(task_id, point, reply, {"prompt": prompt, "body": body[:2000]})


def check_resolve(con, task_id: int, outcome: str, note: str) -> None:
    """Точка 6: итог инспектора."""
    if not AI_ENABLED:
        return
    prompt = PROMPTS["resolve"].format(outcome=outcome, note=note[:2000])
    _queue_check(task_id, "resolve", outcome, {"prompt": prompt, "note": note[:2000]})


def check_import(headers: list[str], sample_rows: list[list]) -> dict:
    """Точка 7: загрузка файла (синхронно, так как ждём результат для превью)."""
    if not AI_ENABLED:
        return {"columns": {}, "note": "Нейросеть выключена, проверка пропущена"}
    fields_ref = _load_fields_ref()
    prompt = PROMPTS["import"].format(
        headers=", ".join(headers),
        sample_rows="\n".join(" | ".join(str(c) for c in row) for row in sample_rows[:3]),
        fields_ref=fields_ref[:2000],
    )
    # Для импорта вызываем синхронно, не через очередь
    return _run_import_check(headers, sample_rows, prompt)


def _load_fields_ref() -> str:
    try:
        import json
        from pathlib import Path
        data = json.loads((HERE / "intake_fields.json").read_text(encoding="utf-8"))
        return "\n".join(f"{k}: {v}" for k, v in data.items())
    except Exception:  # noqa: BLE001
        return "справочник недоступен"


# ──────────────────────────────────────────────────────────────────────
# Обработка результатов проверки
# ──────────────────────────────────────────────────────────────────────

def _run_check(item: dict) -> None:
    """Выполнить проверку и сохранить результат в t_checks."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///data/real/domovoy.db")
    Session = sessionmaker(bind=engine)

    with Session() as con:
        ai_value = _call_ai(item["prompt"])
        if ai_value is None:
            ai_value = "не проверено (нейросеть недоступна)"
            confidence = 0.0
        else:
            confidence = 0.8  # упрощённо

        con.execute(text("""
            INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
            VALUES (:t, :p, :a, :ai, :c, :n, :d)
        """), {
            "t": item["task_id"],
            "p": item["point"],
            "a": item["algo_value"],
            "ai": ai_value,
            "c": confidence,
            "n": item["payload"].get("note", ""),
            "d": item["created_at"],
        })
        con.commit()


def _run_import_check(headers: list[str], sample_rows: list[list], prompt: str) -> dict:
    """Синхронная проверка импорта, возвращает результат для превью."""
    ai_value = _call_ai(prompt)
    if ai_value is None:
        return {"columns": {}, "note": "Нейросеть недоступна, проверка пропущена"}
    try:
        import json
        result = json.loads(ai_value)
        return {"columns": result, "note": "Проверка нейросетью выполнена"}
    except Exception:  # noqa: BLE001
        return {"columns": {}, "note": f"Ошибка парсинга ответа нейросети: {ai_value[:200]}"}


# ──────────────────────────────────────────────────────────────────────
# API для получения результатов
# ──────────────────────────────────────────────────────────────────────

def get_checks(con, task_id: int) -> list[dict]:
    """Все проверки по заявке."""
    return [dict(r) for r in con.execute(text("""
        SELECT check_id, point, algo_value, ai_value, confidence, note, created_at, decided, decided_by, decided_at
        FROM t_checks WHERE task_id = :t ORDER BY check_id
    """), {"t": task_id}).mappings()]


def get_checks_summary(con) -> list[dict]:
    """Сводка для вкладки «Проверка»: расхождения по всем заявкам."""
    rows = con.execute(text("""
        SELECT c.task_id, c.point, c.algo_value, c.ai_value, c.confidence, c.note, c.created_at,
               t.address, t.status, t.severity
        FROM t_checks c
        JOIN t_tasks t ON t.task_id = c.task_id
        WHERE c.confidence > 0.5 AND c.ai_value NOT LIKE '%не проверено%'
        ORDER BY c.created_at DESC LIMIT 200
    """)).mappings().all()
    return [dict(r) for r in rows]


def decide_check(con, check_id: int, decision: str, actor_id: int, today: date) -> dict:
    """Администратор решил: «Прав алгоритм» или «Права нейросеть»."""
    if decision not in ("algo", "ai"):
        raise T.TaskError("Решение: algo или ai", 422)
    con.execute(text("""
        UPDATE t_checks SET decided = :d, decided_by = :u, decided_at = :dt
        WHERE check_id = :c
    """), {"d": decision, "u": actor_id, "dt": T.iso(today), "c": check_id})
    row = con.execute(text("SELECT * FROM t_checks WHERE check_id = :c"), {"c": check_id}).mappings().first()
    return dict(row) if row else {}


def check_stats(con) -> dict:
    """Статистика: как часто была права нейросеть по каждому пункту."""
    rows = con.execute(text("""
        SELECT point,
               COUNT(*) as total,
               SUM(CASE WHEN decided = 'ai' THEN 1 ELSE 0 END) as ai_right,
               SUM(CASE WHEN decided = 'algo' THEN 1 ELSE 0 END) as algo_right,
               SUM(CASE WHEN decided IS NULL THEN 1 ELSE 0 END) as undecided
        FROM t_checks
        WHERE confidence > 0.5
        GROUP BY point
    """)).mappings().all()
    return {r["point"]: dict(r) for r in rows}


# ──────────────────────────────────────────────────────────────────────
# Инициализация таблицы
# ──────────────────────────────────────────────────────────────────────

CHECKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS t_checks (
    check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    point TEXT NOT NULL,
    algo_value TEXT,
    ai_value TEXT,
    confidence REAL NOT NULL DEFAULT 0,
    note TEXT,
    created_at TEXT NOT NULL,
    decided TEXT,          -- 'algo' | 'ai'
    decided_by INTEGER,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_tc_task ON t_checks(task_id);
CREATE INDEX IF NOT EXISTS ix_tc_point ON t_checks(point);
"""

def ensure_checks_schema(con) -> None:
    for stmt in CHECKS_SCHEMA.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            con.execute(text(stmt))