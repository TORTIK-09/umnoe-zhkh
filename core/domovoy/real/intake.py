"""Единый приём обращений из внешних систем: ПОС, ГИС ЖКХ, ОНФ, СЭД «Дело», файл, произвольная система.

Любой источник отдаёт запись со своими названиями полей. Здесь она приводится к нашим полям по справочнику
intake_fields.json, проверяется, отсекается как повтор, если уже приходила, и превращается в обращение и
заявку «на рассмотрении» — тем же путём, каким заявки создаются из остальных обращений.

Модуль ничего не знает о протоколах самих систем: обращение к их API — отдельный слой поверх accept().
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from . import tasks as T

HERE = Path(__file__).parent
BATCH_MAX = 500
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS t_intake (
        intake_id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT NOT NULL, key TEXT NOT NULL, external_id TEXT,
        appeal_id INTEGER NOT NULL, task_id INTEGER, received_at TEXT NOT NULL, day TEXT,
        UNIQUE (source, key)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_ti_ext ON t_intake(source, external_id)",
)
# наше состояние заявки → простое состояние для источника
STATES = {"review": "received", "assigned": "in_progress", "in_work": "in_progress", "unknown": "in_progress", "resolved_reply": "done",
          "accepted": "in_progress", "done": "done", "withdrawn": "withdrawn", "rejected": "rejected",
          "redirected": "redirected", "accident": "answered"}
STATE_NAMES = {"received": "принято, на рассмотрении", "in_progress": "в работе", "done": "решено",
               "withdrawn": "отозвано заявителем", "rejected": "отклонено", "redirected": "перенаправлено по принадлежности",
               "answered": "дан ответ: авария на сетях, сроки сообщены заявителю"}


class IntakeError(Exception):
    """Отказ с текстом для отправителя."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def ensure_schema(con) -> None:
    for stmt in SCHEMA:
        con.execute(text(stmt))


# ------------------------------------------------------------------ справочники
def norm_name(name) -> str:
    """Название поля для сравнения: без регистра, «ё», пробелов и знаков."""
    return re.sub(r"[^a-zа-я0-9]+", "", str(name or "").lower().replace("ё", "е"))


@lru_cache(maxsize=1)
def fields() -> list[dict]:
    return json.loads((HERE / "intake_fields.json").read_text(encoding="utf-8"))["fields"]


@lru_cache(maxsize=1)
def sources() -> dict[str, dict]:
    return {s["code"]: s for s in json.loads((HERE / "sources.json").read_text(encoding="utf-8"))["sources"]}


def outer_sources() -> dict[str, dict]:
    """Источники, которые подключаются снаружи по ключу. Внутренние (загрузка файла) сюда не входят."""
    return {c: s for c, s in sources().items() if not s.get("internal")}


@lru_cache(maxsize=16)
def aliases(source: str = "") -> dict[str, str]:
    """Название поля у источника → наше поле. Особые названия источника сильнее общих."""
    out: dict[str, str] = {}
    for f in fields():
        for n in [f["key"], *f.get("names", [])]:
            out.setdefault(norm_name(n), f["key"])
    for f in fields():
        for n in f.get("by_source", {}).get(source, []):
            out[norm_name(n)] = f["key"]
    return out


def map_columns(names: list[str], source: str = "") -> dict[str, str]:
    """Какие из названий колонок (или полей) какому нашему полю отвечают. Первое совпадение на поле."""
    known, out = aliases(source), {}
    for n in names:
        key = known.get(norm_name(n))
        if key and key not in out.values():
            out[n] = key
    return out


def schema() -> dict:
    """Описание входа для тех, кто подключается: поля, их другие названия, источники."""
    return {
        "fields": [{"key": f["key"], "title": f["title"], "required": bool(f.get("required")), "max_length": f.get("max"),
                    "also_accepted": f.get("names", [])} for f in fields()],
        "sources": [{"code": s["code"], "name": s["name"], "full": s["full"]} for s in outer_sources().values()],
        "groups": T.rules()["group_names"],
        "batch_max": BATCH_MAX,
        "states": STATE_NAMES,
    }


# ------------------------------------------------------------------ приведение записи к нашим полям
def _date(v, today: date) -> date:
    s = str(v or "").strip()
    if not s:
        return today
    d = None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        m = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
        if m:
            try:
                d = date(int(m[3]), int(m[2]), int(m[1]))
            except ValueError:
                d = None
    if d is None:
        raise IntakeError(f"Дата поступления не разобрана: «{s[:40]}». Нужен вид 2026-12-04 или 04.12.2026")
    return min(d, today)                      # дата из будущего — ошибка часов источника: считаем, что пришло сегодня


def normalize(payload: dict, source: str, today: date) -> dict:
    """Запись источника → наши поля. Лишние поля отбрасываются и нигде не сохраняются."""
    if not isinstance(payload, dict):
        raise IntakeError("Обращение должно быть объектом с полями")
    known = map_columns([str(k) for k in payload], source)
    item = {}
    for name, key in known.items():
        v = payload.get(name)
        if v is None or isinstance(v, (dict, list)):
            continue
        item[key] = " ".join(str(v).split()) if key != "text" else str(v).strip()
    spec = {f["key"]: f for f in fields()}
    missing = [f["title"].lower() for f in fields() if f.get("required") and len(item.get(f["key"]) or "") < (5 if f["key"] == "text" else 3)]
    if missing:
        raise IntakeError("Не хватает обязательных полей: " + ", ".join(missing))
    for key, v in item.items():
        if len(v) > int(spec[key].get("max") or 1000):
            raise IntakeError(f"Поле «{spec[key]['title'].lower()}» слишком длинное")
    email = (item.get("applicant_email") or "").lower()
    item["applicant_email"] = email if EMAIL.match(email) else None       # кривую почту не храним, обращение принимаем
    item["day"] = _date(item.get("registered_at"), today)
    group = (item.get("group") or "").strip().lower()
    if group not in T.rules()["group_names"]:
        group = _group(item.get("subject") or "", item.get("subsubject") or "")
    item["group"], item["topic"] = group, "other"
    return item


@lru_cache(maxsize=1)
def _group_rules() -> list[tuple]:
    from .base import load_groups          # noqa: PLC0415 — тянет pandas, нужен только здесь
    return load_groups()[1]


def _group(subject: str, subsubject: str) -> str:
    if not subject:
        return "other"
    from .base import group_of             # noqa: PLC0415
    return group_of(subject, subsubject, _group_rules())[0]


def fingerprint(item: dict) -> str:
    """Отпечаток для записи без номера: тот же текст по тому же адресу в тот же день — то же обращение."""
    raw = "|".join((norm_name(item["text"]), norm_name(item["address"]), T.iso(item["day"])))
    return "fp:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


# ------------------------------------------------------------------ приём
def _house(con, item: dict, resolve) -> tuple[int | None, float, str | None]:
    """Дом по адресу: (номер дома, уверенность, муниципалитет дома). Дом из чужого муниципалитета не берём."""
    if not resolve:
        return None, 0.0, None
    res = resolve(item["address"])
    hid = getattr(res, "house_id", None)
    if hid is None:
        return None, 0.0, None
    row = con.execute(text("SELECT district FROM houses WHERE house_id = :h"), {"h": int(hid)}).first()
    if not row:
        return None, 0.0, None
    want = norm_name(item.get("municipality"))
    if want and row[0] and want not in norm_name(row[0]) and norm_name(row[0]) not in want:
        return None, 0.0, None
    return int(hid), float(getattr(res, "confidence", 0.0) or 0.0), row[0]


def accept(con, source: str, payload: dict, today: date, resolve=None, on_created=None, classify=None) -> dict:
    """Принять одно обращение. Повторная отправка той же записи заявку не дублирует.

    resolve(адрес) — разбор адреса в дом; classify(текст) — тема по словарю: по ней выбирается группа,
    когда источник темы не прислал или прислал в своих словах."""
    src = sources().get(source)
    if not src:
        raise IntakeError("Источник не известен", 404)
    ensure_schema(con)
    item = normalize(payload, source, today)
    ext = (item.get("external_id") or "").strip() or None
    key = f"id:{ext}" if ext else fingerprint(item)
    seen = con.execute(text("SELECT appeal_id, task_id FROM t_intake WHERE source = :s AND key = :k"),
                       {"s": source, "k": key}).first()
    if seen:
        return {"created": False, "duplicate": True, "external_id": ext, "appeal_id": int(seen[0]),
                "task_id": int(seen[1]) if seen[1] is not None else None}

    if item["group"] == "other" and classify:
        item["topic"] = str(classify(item["text"]) or "other")
        item["group"] = T.rules()["demo_groups"].get(item["topic"], "other")
    hid, conf, district = _house(con, item, resolve)
    cols = T._columns(con, "appeals")
    aid = int(con.execute(text("SELECT COALESCE(MAX(appeal_id), 0) FROM appeals")).scalar() or 0) + 1
    day = T.iso(item["day"])
    row = {
        "appeal_id": aid, "source_key": f"{source}:{ext or key[3:15]}", "channel": src["channel"],
        "registered_at": f"{day}T00:00:00", "day": day, "text": item["text"], "raw_address": item["address"],
        "house_id": hid, "addr_confidence": round(conf, 3), "confident_address": int(conf >= 0.8),
        "municipality": item.get("municipality") or district, "group_code": item["group"],
        "subject": item.get("subject"), "subsubject": item.get("subsubject"), "topic": item["topic"],
    }
    row = {k: v for k, v in row.items() if k in cols}
    con.execute(text(f"INSERT INTO appeals ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})"), row)

    a = T.source_appeals(con, item["day"], item["day"], only=aid)[0]
    a["address"] = a.get("address") or item["address"]
    if "group_code" not in cols:                      # вымышленный город: группы в обращениях нет
        a["group_code"] = item["group"]
    task = T.create_task(con, a, today, on_created=on_created, applicant_email=item["applicant_email"])
    con.execute(text("INSERT INTO t_intake (source, key, external_id, appeal_id, task_id, received_at, day) "
                     "VALUES (:s, :k, :e, :a, :t, :at, :d)"),
                {"s": source, "k": key, "e": ext, "a": aid, "t": task["task_id"],
                 "at": datetime.now().isoformat(timespec="seconds"), "d": T.iso(today)})
    return {"created": True, "duplicate": False, "external_id": ext, "appeal_id": aid, "task_id": task["task_id"],
            "house_found": hid is not None, "out_of_scope": bool(task["out_of_scope"])}


def accept_many(con, source: str, items: list, today: date, resolve=None, on_created=None, classify=None) -> dict:
    """Пачка обращений: негодная запись не срывает остальные, по каждой — свой ответ."""
    if not isinstance(items, list) or not items:
        raise IntakeError("Нет обращений для приёма")
    if len(items) > BATCH_MAX:
        raise IntakeError(f"За один запрос — не больше {BATCH_MAX} обращений")
    out, n = [], {"created": 0, "duplicates": 0, "errors": 0}
    for i, p in enumerate(items):
        try:
            r = accept(con, source, p, today, resolve, on_created, classify)
            n["created" if r["created"] else "duplicates"] += 1
        except IntakeError as e:
            if e.status == 404:
                raise
            ext = p.get(next((k for k, v in map_columns(list(map(str, p)), source).items() if v == "external_id"), ""), None) \
                if isinstance(p, dict) else None
            r = {"created": False, "error": str(e), "external_id": str(ext) if ext is not None else None}
            n["errors"] += 1
        out.append({"index": i, **r})
    return {**n, "items": out}


# ------------------------------------------------------------------ состояние для источника
def status_for(con, source: str, external_id: str, today: date) -> dict | None:
    """Что стало с обращением — простыми состояниями, понятными чужой системе."""
    ensure_schema(con)
    row = con.execute(text("SELECT task_id, received_at FROM t_intake WHERE source = :s AND external_id = :e"),
                      {"s": source, "e": external_id}).first()
    if not row or row[0] is None:
        return None
    t = T.task_row(con, int(row[0]))
    if not t:
        return None
    state = STATES.get(t["status"], "in_progress")
    return {"external_id": external_id, "task_id": int(t["task_id"]), "state": state, "state_name": STATE_NAMES[state],
            "status": t["status"], "status_name": T.STATUS_NAMES.get(t["status"], t["status"]),
            "received_at": row[1], "registered_on": t["created_at"], "due_on": t.get("due_at"),
            "closed_on": t.get("closed_at") or t.get("done_at"), "result_text": t.get("result_text") if state == "done" else None}


# ------------------------------------------------------------------ ключи и учёт
def _setting(con, key: str) -> str | None:
    return con.execute(text("SELECT value FROM t_settings WHERE key = :k"), {"k": key}).scalar()


def _put(con, key: str, value: str) -> None:
    con.execute(text("INSERT INTO t_settings (key, value) VALUES (:k, :v) ON CONFLICT(key) DO UPDATE SET value = excluded.value"),
                {"k": key, "v": value})


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_key(con, source: str) -> str:
    """Новый ключ источника. Хранится только отпечаток: показать ключ второй раз нельзя, прежний перестаёт работать."""
    if source not in outer_sources():
        raise IntakeError("Источник не известен", 404)
    raw = f"dmv_{source}_{secrets.token_urlsafe(32)}"
    _put(con, f"intake_key:{source}", _digest(raw))
    _put(con, f"intake_key_at:{source}", datetime.now().isoformat(timespec="seconds"))
    _put(con, f"intake_on:{source}", "1")
    return raw


def set_enabled(con, source: str, on: bool) -> None:
    if source not in outer_sources():
        raise IntakeError("Источник не известен", 404)
    if on and not _setting(con, f"intake_key:{source}"):
        raise IntakeError("Сначала выпустите ключ для этого источника")
    _put(con, f"intake_on:{source}", "1" if on else "0")


def check_key(con, source: str, raw: str) -> bool:
    """Верен ли ключ и включён ли источник. Сравнение за постоянное время."""
    if source not in outer_sources() or not raw or _setting(con, f"intake_on:{source}") != "1":
        return False
    saved = _setting(con, f"intake_key:{source}") or ""
    return bool(saved) and hmac.compare_digest(saved, _digest(raw))


def overview(con) -> list[dict]:
    ensure_schema(con)
    stat = {r[0]: (int(r[1]), r[2]) for r in con.execute(text(
        "SELECT source, COUNT(*), MAX(received_at) FROM t_intake GROUP BY source"))}
    return [{"code": s["code"], "name": s["name"], "full": s["full"],
             "has_key": bool(_setting(con, f"intake_key:{s['code']}")), "key_issued_at": _setting(con, f"intake_key_at:{s['code']}"),
             "enabled": _setting(con, f"intake_on:{s['code']}") == "1",
             "received": stat.get(s["code"], (0, None))[0], "last_at": stat.get(s["code"], (0, None))[1]}
            for s in outer_sources().values()]
