"""Производственный календарь РФ: праздники статьи 112 ТК и переносы выходных.

Переносы каждый год задаёт постановление Правительства, поэтому год подтягивается сам:
refresh(year) скачивает производственный календарь и кладёт его в data/holidays/<год>.json —
не в исходный код. Сам файл holidays.json остаётся запасным вариантом и работает без сети.

Спека 5, пункт 1: docs/specs/05-dorabotki.md.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[2]

# Неизменные нерабочие дни статьи 112 Трудового кодекса. От года к году не меняются —
# именно переносы выходных надо подтягивать, а не эти даты. Пасха нерабочим днём не является.
ARTICLE_112 = (
    (1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6),              # новогодние каникулы
    (1, 7),                                                      # Рождество
    (1, 8),                                                      # новогодние каникулы
    (2, 23), (3, 8), (5, 1), (5, 9), (6, 12), (11, 4),
)

# Откуда брать переносы, по порядку. Спека называла xmlcalendar.ru и isdayoff.ru;
# проверка при внедрении показала, что xmlcalendar.ru отдаёт 404 на всех вариантах адреса,
# поэтому рабочим источником стал isdayoff.ru. Вторым оставлен запасной адрес isdayoff
# в том же коде — если первый не ответит. Наши данные в запрос не попадают.
SOURCES = ("https://isdayoff.ru/api/getdata?country=Russia&year={year}",
           "https://isdayoff.ru/api/getdata?year={year}&cc=ru")

TIMEOUT = 10.0
USER_AGENT = "DomovoyCalendar/1.0 (+production-calendar)"

_lock = threading.RLock()
_io_lock = threading.Lock()


class CalendarError(Exception):
    """Календарь года получить не удалось; текст — для администратора."""


# ------------------------------------------------------------------ свои файлы
def data_dir() -> Path:
    """Папка скачанных календарей. DOMOVOY_HOLIDAYS_DIR — для тестов."""
    return Path(os.environ.get("DOMOVOY_HOLIDAYS_DIR") or ROOT / "data" / "holidays")


def year_path(year: int) -> Path:
    return data_dir() / f"{year}.json"


def _pack(off: list[date], work_weekends: list[date]) -> dict:
    return {"days": sorted(d.isoformat() for d in off),
            "working_weekends": sorted(d.isoformat() for d in work_weekends)}


def save_year(year: int, payload: dict) -> Path:
    """Кладёт календарь года в data/holidays. Пишется через временный файл: двух городов,
    подтягивающих календарь одновременно, не должно складываться в один файл."""
    with _io_lock:
        data_dir().mkdir(parents=True, exist_ok=True)
        path = year_path(year)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    return path


def read_year(year: int) -> dict | None:
    """Календарь года из своего файла. Нет файла — None: год ещё не подтянут."""
    path = year_path(year)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _pack([date.fromisoformat(d) for d in data.get("days", [])],
                     [date.fromisoformat(d) for d in data.get("working_weekends", [])])
    except (ValueError, OSError):
        return None


# ------------------------------------------------------------------ источник
def _fetch(year: int) -> dict:
    """Производственный календарь года с открытого календаря. Без наших данных в запросе.

    isdayoff отдаёт строку из 0 и 1 — по знаку на каждый день года:
    1 — нерабочий, 0 — рабочий. Рабочая суббота в их записи — 0, поэтому переносы
    получаются сами: нерабочие дни, выпадающие на будни, и рабочие дни из выходных.
    """
    last = ""
    for template in SOURCES:
        url = template.format(year=year)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                raw = res.read().decode("utf-8", "replace").strip()
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = f"{url}: {e}"
            continue
        if len(raw) < 360 or re.fullmatch(r"[01]*", raw) is None:
            last = f"{url}: ответ не похож на календарь года ({len(raw)} знаков)"
            continue
        start = date(year, 1, 1)
        off, work_weekends = [], []
        for i, ch in enumerate(raw):
            day = start + timedelta(days=i)
            if day.year != year:
                continue
            if day.weekday() < 5:
                if ch == "1":
                    off.append(day)
            elif ch == "0":
                work_weekends.append(day)
        if not off:
            last = f"{url}: в ответе нет нерабочих дней"
            continue
        return _pack(off, work_weekends)
    raise CalendarError(f"Календарь {year} года не получен: {last}")


def from_article_112(year: int) -> dict:
    """Год без переносов — только даты статьи 112. Для закрытой сети и когда источник молчит."""
    off = [date(year, m, d) for m, d in ARTICLE_112 if date(year, m, d).year == year]
    return _pack(off, [])


def refresh(year: int, force: bool = False) -> dict:
    """Подтягивает год из источника. Уже скачанный не трогаем, если не сказано force.

    Возвращает {'year', 'source', 'days', 'working_weekends', 'incomplete', 'saved_to'}.
    Источник не ответил — CalendarError: год остаётся каким был. Откат на статью 112 делает
    отдельная safe_year(), чтобы «источник молчит» и «год получен» не путались: по первому
    расписание пробует снова ночью, по второму — нет.
    """
    with _lock:
        if year < 2000 or year > 2100:
            raise CalendarError("Год должен быть от 2000 до 2100")
        have = read_year(year) if not force else None
        if have is not None:
            return {"year": year, "source": "файл", **have, "incomplete": False, "saved_to": str(year_path(year))}
        payload = _fetch(year)                       # не ответил — CalendarError наверх
        save_year(year, payload)
        return {"year": year, "source": "isdayoff", **payload, "incomplete": False, "saved_to": str(year_path(year))}


def safe_year(year: int) -> dict:
    """Чем считать год, если источником его получить не удалось: своими файлами, потом
    встроенным списком, потом датами статьи 112 без переносов. Никогда не бросает."""
    own = read_year(year)
    if own is not None:
        return {"year": year, "source": "файл", **own, "incomplete": False, "saved_to": str(year_path(year))}
    return {"year": year, "source": "статья 112", **from_article_112(year), "incomplete": True, "saved_to": None}


# ------------------------------------------------------------------ чтение: свой файл, потом встроенный
def years_on_disk() -> list[int]:
    if not data_dir().is_dir():
        return []
    out = []
    for p in data_dir().glob("*.json"):
        if re.fullmatch(r"\d{4}", p.stem):
            try:
                json.loads(p.read_text(encoding="utf-8"))
                out.append(int(p.stem))
            except (ValueError, OSError):
                continue
    return sorted(out)


@lru_cache(maxsize=1)
def _builtin() -> dict[int, tuple[list[date], list[date]]]:
    with _lock:
        data = json.loads((HERE / "holidays.json").read_text(encoding="utf-8"))
        out: dict[int, tuple[list[date], list[date]]] = {}
        for key in ("days", "working_weekends"):
            for d in data.get(key, []):
                y = int(d[:4])
                off, ww = out.setdefault(y, ([], []))
                (off if key == "days" else ww).append(date.fromisoformat(d))
        return out


def _owner() -> str:
    """data/ принадлежит серверу, а исходник — репозиторию: показываем, откуда год."""
    return "файл data/holidays"


def lookup(year: int) -> tuple[list[date], list[date], str] | None:
    """Календарь года: сначала свой файл, потом встроенный holidays.json."""
    own = read_year(year)
    if own is not None:
        return ([date.fromisoformat(x) for x in own["days"]],
                [date.fromisoformat(x) for x in own.get("working_weekends", [])], _owner())
    b = _builtin().get(year)
    if b is not None:
        return b[0], b[1], "holidays.json"
    return None


def calendar() -> tuple[frozenset[date], frozenset[date]]:
    """Все известные нерабочие дни и рабочие субботы: свои файлы плюс встроенный список."""
    off: set[date] = set()
    ww: set[date] = set()
    own = years_on_disk()
    for y in own:
        d = read_year(y)
        if d:                                         # в файле даты записаны строками
            off |= {date.fromisoformat(x) for x in d["days"]}
            ww |= {date.fromisoformat(x) for x in d.get("working_weekends", [])}
    for y, (o, w) in _builtin().items():
        if y in own:                                  # свой файл года главнее встроенного списка
            continue
        off |= set(o)
        ww |= set(w)
    return frozenset(off), frozenset(ww)


def known_years() -> frozenset[int]:
    """Годы, для которых есть календарь — свой файл или встроенный список."""
    return frozenset(years_on_disk()) | frozenset(_builtin())


def _forget() -> None:
    """Календарь изменился: рабочие дни считаются заново (workdays держит его в памяти)."""
    from . import workdays                                  # noqa: PLC0415 — workdays сам импортирует этот модуль
    workdays.reload()


def working_weekend_years() -> set[int]:
    """Годы, для которых известны переносы (есть рабочие субботы). Для них сроки считаются точно."""
    return {d.year for d in calendar()[1]}


def status(today: date | None = None) -> dict:
    """Что знает система о календаре — для страницы «Настройки системы → Календарь».

    incomplete — годы, для которых нет переносов: сроки по ним считаются только по статье 112.
    """
    today = today or date.today()
    off, ww = calendar()
    own, embedded = sorted(years_on_disk()), sorted(_builtin())
    return {"today": today.isoformat(),
            "years": sorted(set(own) | set(embedded)),
            "from_files": own,
            "from_builtin": [y for y in embedded if y not in set(own)],
            "incomplete_years": [y for y in sorted(set(own) | set(embedded)) if y not in working_weekend_years()],
            "days": len(off)}


def name_of(d: date, off: frozenset[date]) -> str | None:
    """Подпись праздника для календаря инспектора; рабочему дню подписи нет.

    Переносы сдвигают дату праздника (в 2027-м День России — 14 июня, а не 12), поэтому ищем
    ближайший праздник статьи 112: день сдвигают на пару дней, дальше — это уже не он."""
    if d not in off:
        return None
    best = None
    for m, dd, name in ARTICLE_112_NAMED:
        try:
            holiday = date(d.year, m, dd)
        except ValueError:
            continue
        gap = abs((d - holiday).days)
        if gap <= 3 and (best is None or gap < best[0]):
            best = (gap, name)
    return best[1] if best else None


# праздничные дни статьи 112 с подписями: месяц, день, название
ARTICLE_112_NAMED = (
    (1, 1, "Новый год"), (1, 2, "Новогодние каникулы"), (1, 3, "Новогодние каникулы"),
    (1, 4, "Новогодние каникулы"), (1, 5, "Новогодние каникулы"), (1, 6, "Новогодние каникулы"),
    (1, 7, "Рождество"), (1, 8, "Новогодние каникулы"), (2, 23, "День защитника Отечества"),
    (3, 8, "Восьмое марта"), (5, 1, "Праздник Весны и Труда"), (5, 9, "День Победы"),
    (6, 12, "День России"), (11, 4, "День народного единства"),
)


def next_year_to_probe(today: date) -> int | None:
    """Какой год тянуть в первую очередь. В декабре — следующий: срок заявки, пришедшей
    20 декабря, считается через январские праздники. В январе до конца месяца — свой год:
    источник к январю обычно уже знает его, и лёгкий запрос лишь проверяет, не появился ли.
    В остальные месяцы тянуть нечего: очередной декабрь далеко."""
    if today.month == 12:
        return today.year + 1
    if today.month == 1:
        return today.year
    return None


def is_control_sunday(today: date) -> bool:
    """Контрольный раз: воскресенье во второй половине января, когда источник уже опубликовал
    календарь года. Дата каждый год разная — определяется по дню недели, а не числом."""
    return today.month == 1 and today.day >= 16 and today.weekday() == 6


# ------------------------------------------------------------------ фоновый шедулер
_watch_started = False


def start_watch() -> None:
    """Запускает фоновый поток, который держит календарь подтянутым по расписанию.

    Один поток на процесс, даже если городов два (у них общий data/holidays): календарь
    один на всю систему. Поток тихий: раз в час проверяет, не пора ли, и молчит, если нет.
    """
    global _watch_started
    with _lock:
        if _watch_started:
            return
        _watch_started = True
    t = threading.Thread(target=_watch_loop, name="domovoy-calendar", daemon=True)
    t.start()


def _watch_loop() -> None:
    """Раз в час — проход расписания. Ошибки не убивают поток: следующая попытка через час."""
    while True:
        try:
            run()
        except Exception:                                     # noqa: BLE001 — фоновый поток не должен умирать
            pass
        time.sleep(3600)


def now_local() -> datetime:
    """Сегодня по времени сервера: от него зависят и сроки, и расписание подтяжки года."""
    return datetime.now()


# ------------------------------------------------------------------ расписание подтяжки года
STATE_PATH = "state.json"          # внутри папки календарей: сколько попыток, когда снимали сигнал
TRY_NIGHTS = 5                     # столько ночных повторов после неудачи, потом сигнал администратору

DEFAULT_STATE = {"last_year": None, "last_ok": None, "fails": 0, "next_try": None,
                 "probing": None, "alerted": False}


def _state_path() -> Path:
    return data_dir() / STATE_PATH


def load_state() -> dict:
    p = _state_path()
    if not p.is_file():
        return dict(DEFAULT_STATE)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return dict(DEFAULT_STATE)
    return {**DEFAULT_STATE, **{k: data.get(k, v) for k, v in DEFAULT_STATE.items()}}


def save_state(state: dict) -> None:
    with _io_lock:
        data_dir().mkdir(parents=True, exist_ok=True)
        p = _state_path()
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)


def clear_alert() -> dict:
    """Сигнал снят: администратор нажал «Закрыть». Снова покажем при новой неудаче."""
    st = load_state()
    st["alerted"] = False
    save_state(st)
    return st


def run(now: datetime | None = None, force_year: int | None = None) -> dict:
    """Один проход расписания. Возвращает, что произошло: {'year', 'source', 'again', 'alert'}.

    Когда тянем:
      1 декабря — раз в сутки следующий год (лёгкий запрос, система работает как обычно);
      1 января в 02:00 — обязательная проверка текущего года;
      воскресенье во второй половине января — контрольный раз: сверяем с источником.
    Не вышло в назначенный срок — повторяем ночью следующего дня, и так {TRY_NIGHTS} ночей.
    После пятой неудачи — сигнал администраторам; снимается только вручную.
    """
    now = now or now_local()
    today = now.date()
    st = load_state()
    out = {"year": None, "source": None, "again": False, "alert": False, "reason": None}

    if force_year is not None:                       # кнопка «Обновить сейчас» — вне расписания
        res = refresh(force_year, force=True)
        st.update({"last_year": force_year, "last_ok": now.isoformat(), "fails": 0,
                   "next_try": None, "probing": None, "alerted": False})
        save_state(st)
        _forget()
        return {**out, **res, "reason": "обновлено вручную"}

    # год, который нужно держать подтянутым
    want = today.year if (today.month == 1 and today.day == 1 and now.hour >= 2) else next_year_to_probe(today)
    if want is None and today.month == 1 and today.day == 1:
        want = today.year                            # до 02:00 1 января ещё не время
    if want is None and is_control_sunday(today):
        want = today.year                            # контрольный раз: сверяем январь
    if want is None and today.month == 1 and st.get("probing"):
        want = st["probing"]                          # месяц ещё идёт — следим за дотягиванием

    due = False
    if want is not None:
        if st.get("probing") != want:
            due = True                                # новый год в работе — тянем сразу
        if today.month == 12 and st.get("last_day") != today.isoformat():
            due = True                                # декабрь: раз в сутки
        if today.month == 1 and today.day == 1 and now.hour >= 2:
            due = True                                # 1 января в 02:00 — обязательная проверка
        if is_control_sunday(today):
            due = True                                # контрольное воскресенье
        if st.get("next_try") and _iso_date(st["next_try"]) <= today:
            due = True                                # ночной повтор после неудачи

    if want is not None and due:
        st["last_day"] = today.isoformat()
        st["probing"] = want
        again = bool(st.get("next_try"))
        try:
            res = refresh(want)
            st.update({"last_year": want, "last_ok": now.isoformat(), "fails": 0,
                       "next_try": None, "probing": None, "alerted": False})
            save_state(st)
            _forget()
            return {**out, **res, "again": again, "reason": "повтор" if again else "по расписанию"}
        except CalendarError as e:
            st["fails"] = int(st.get("fails") or 0) + 1
            if st["fails"] >= TRY_NIGHTS:
                st["alerted"] = True
                out["alert"] = True
            else:
                st["next_try"] = (now + timedelta(days=1)).date().isoformat()
            save_state(st)
            return {**out, "year": want, "reason": str(e), "again": again}
    save_state(st)
    return out


def _iso_date(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def alert_text() -> dict:
    """Текст сигнала для тоста: что случилось и куда идти."""
    st = load_state()
    year = st.get("probing") or st.get("last_year")
    return {"kind": "calendar", "title": "Техническая проблема",
            "text": (f"Не удалось получить производственный календарь"
                     f"{f' на {year} год' if year else ''}: сроки считаются только по статье 112 ТК "
                     f"без переносов выходных. Свяжитесь с техническим специалистом для выяснения обстоятельства."),
            "can_close": True, "year": year}