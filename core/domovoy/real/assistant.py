"""Помощник: отвечает на вопрос человека живыми цифрами из системы и ведёт в нужный раздел.

Языковой модели здесь нет: вопрос разбирается по словам (без регистра, «ё» и окончаний), ответ собирается
из тех же расчётов, что и страницы. Поэтому помощник работает без сети, ничего не отправляет наружу и не
выдумывает: чего не знает — говорит прямо и предлагает раздел, где это видно.

Если подключена служба нейросети, она помогает понять вопрос там, где слова не сработали: выбирает из готового списка
намерений самое близкое по смыслу и называет тему проблемы. Ответ всё равно собирает алгоритм из данных системы —
нейросеть текст ответа не пишет и цифр не называет. Не уверена или недоступна — помощник отвечает «этого я не знаю».

Ответ: {"text": строки, "links": [{to, label}], "chips": подсказки следующих вопросов, "by": "ai" — если понять помогла нейросеть}.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import text

from . import load as LD
from .assistant_kb import HOW, HOWTO, STAFF, TERMS
from . import tasks as T
from . import workdays as W

ADMINS = ("administrator", "admin")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")

# Разделы сайта: кому доступны, как их называют люди и для чего они. Порядок — от частого к редкому.
SECTIONS = (
    ("/tasks/my", "Мои заявки", ("worker",), "заяв задач работ списо журна мои взять",
     "Здесь ваши заявки: что нужно сделать сегодня, новые и назначенные выезды. Заявку открывают, берут в работу и отмечают итог."),
    ("/tasks/calendar", "Календарь выездов", ("worker",), "календ выезд распис когда дата перен план недел месяц",
     "Здесь выезды по дням: что было, что сегодня и что впереди. Отсюда же видно, какие дни заняты."),
    ("/tasks/review", "На рассмотрении", ADMINS, "рассм новые заяв ответ муниц управл переда инспек отклон загруз файл excel письм",
     "Здесь новые заявки, пока ждём ответ муниципалитета и управляющей компании. Отсюда их передают инспектору, отклоняют, "
     "отмечают ответ и загружают заявки из файла."),
    ("/tasks/out-of-scope", "Не по теме", ADMINS, "теме чужие перенаправ полномоч ведомств",
     "Здесь заявки не по нашей части: их перенаправляют в нужное ведомство."),
    ("/tasks/load", "Нагрузка", ADMINS, "нагрузк загружен перегр инспектор свобод отсутств больничн перебр передат успева сигнал",
     "Здесь видно, кто из инспекторов сколько несёт, кто перегружен, кто отсутствует, и сигналы: «не успеваю», «срок горит»."),
    ("/tasks/districts", "Районы", ADMINS, "район террит закреп округ",
     "Здесь закрепляют районы и округа за инспекторами."),
    ("/tasks/accidents", "Сетевые аварии", ADMINS, "авари сети сетев прорыв отключ водов массов",
     "Здесь заводят аварию на сетях и разом отвечают всем заявителям с её улиц."),
    ("/tasks/checks", "Проверка", ADMINS, "провер нейрос расхож флаг алгори",
     "Здесь заявки, где нейросеть не согласилась с правилами. Кто прав — решаете вы."),
    ("/", "Приоритеты проверок", ADMINS, "приори риск дома опасн очеред какие дома провер главн",
     "Здесь дома по очереди проверки: какие проверять в первую очередь и почему."),
    ("/map", "Карта", ADMINS, "карт",
     "Здесь дома на карте."),
    ("/appeals", "Обращения", ADMINS, "обращен жалоб жител",
     "Здесь все обращения жителей с поиском и темами."),
    ("/topics", "Новые темы", ADMINS, "темы тренд всплес чаще рост",
     "Здесь видно, о чём жители начали писать чаще обычного."),
    ("/proof", "Доказательство", ADMINS, "доказательств точност качеств расчет",
     "Здесь проверка самого расчёта: насколько точно оценка риска предсказывает, по каким домам жители напишут снова."),
    ("/answers", "Контроль ответов", ADMINS, "контро ответ отписк сроки ответа не ответ",
     "Здесь видно, как организации отвечают жителям: вовремя ли и по существу ли."),
    ("/orgs", "Рейтинг управляющих компаний", ADMINS, "рейтинг управляющ компани ук жэу худш хуже лучш предписан",
     "Здесь управляющие компании по порядку: у кого больше нерешённых проблем."),
    ("/worker", "Обработка жалоб", ("worker",) + ADMINS, "жалоб портал обработ принять",
     "Здесь жалобы, поданные жителями через портал: их принимают в работу и отмечают выполненными."),
    ("/admin", "Пользователи и почта", ("admin",), "пользо сотруд аккаун учетн роль роли заблок создат добав пароль",
     "Здесь учётные записи сотрудников: создать, сменить роль, заблокировать."),
    ("/settings", "Настройки системы", ("admin",), "настро почта smtp нейрос интегр ключ папка",
     "Здесь почта, нейросеть, интеграции с внешними системами и папка для загрузки заявок."),
    ("/portal", "Мои обращения", ("user",), "обращ жалоб подать написа заявл статус ответ",
     "Здесь вы подаёте обращение и следите, что с ним происходит."),
    ("/profile", "Профиль", ("worker", "user") + ADMINS, "профил пароль аккаунт тему темн светл оформлен",
     "Здесь ваши данные, смена пароля и тема оформления — светлая или тёмная."),
)

CHIPS = {
    "worker": ["Что у меня сегодня?", "Когда ближайший выезд?", "Какие сроки горят?", "Когда выходные?"],
    "administrator": ["Что требует внимания?", "Кто перегружен?", "Сколько заявок на рассмотрении?", "Есть ли аварии?"],
    "admin": ["Что требует внимания?", "Кто перегружен?", "Сколько заявок на рассмотрении?", "Где настройки почты?"],
    "user": ["Как подать обращение?", "Что с моими обращениями?", "Где сменить пароль?"],
}


def glossary(q: set[str], role: str) -> dict | None:
    if not (has(q, "значит означа такое зачем расшифр объясни поясни смысл отлич разниц") or (has(q, "что") and has(q, "это"))
            or (has(q, "как") and has(q, "считает рассчит определя понима"))):
        return None
    best, best_len = None, 0
    for roles, keys, answer in TERMS:
        if role in roles:
            hit = max((len(k) for k in keys.split() if _hit(q, k)), default=0)
            if hit > best_len:
                best, best_len = answer, hit
    return {"text": [best], "links": []} if best else None


def howto(q: set[str], role: str) -> dict | None:
    """Лучшая инструкция «как сделать»: нужны слово предмета и слово действия; из подходящих — та, где совпало больше слов."""
    best, best_score = None, 0
    for roles, subject, action, answer, to in HOWTO:
        if role not in roles:
            continue
        subj = sum(1 for k in subject.split() if _hit(q, k))
        act = sum(1 for k in action.split() if _hit(q, k)) if action else 0
        if not subj or (action and not act):
            continue
        score = subj + 2 * act + (0 if action else 1)
        if score > best_score:
            best, best_score = (answer, to), score
    return {"text": [best[0]], "links": [link(*best[1])]} if best else None



# ------------------------------------------------------------------ слова
def norm(s: str) -> str:
    return re.sub(r"[^a-zа-я0-9 ]+", " ", str(s or "").lower().replace("ё", "е")).strip()


def stems(s: str) -> set[str]:
    """Слова вопроса. Сравниваются с ключами по началу слова: ключ «перегр» ловит «перегружен», «перегрузка»."""
    return {w for w in norm(s).split() if len(w) >= 2}


def _near(a: str, b: str) -> bool:
    """Строки одной длины ±1 отличаются не больше чем одной буквой (опечатка, пропуск, лишняя)."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) <= 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if len(a) > len(b):
        a, b = b, a
    i = next((i for i in range(len(a)) if a[i] != b[i]), len(a))
    return a[i:] == b[i + 1:]


def _hit(q: set[str], key: str) -> bool:
    if len(key) < 3:
        return key in q
    if any(w.startswith(key) for w in q):
        return True
    # опечатка: только для длинных ключей и только если первая буква верна
    return len(key) >= 7 and any(w[0] == key[0] and (_near(w[:len(key)], key) or _near(w[:len(key) + 1], key) or _near(w[:len(key) - 1], key))
                                 for w in q if len(w) >= len(key) - 1)


def has(q: set[str], words: str) -> bool:
    return any(_hit(q, k) for k in words.split())


def day_words(d: date, today: date) -> str:
    if d == today:
        return "сегодня"
    if d == today + timedelta(days=1):
        return "завтра"
    return f"{d.day} {MONTHS[d.month - 1]}, {WEEKDAYS[d.weekday()]}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = abs(n) % 10, abs(n) % 100
    word = one if n10 == 1 and n100 != 11 else few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many
    return f"{n} {word}"


def tasks_word(n: int) -> str:
    return plural(n, "заявка", "заявки", "заявок")


def link(to: str, label: str) -> dict:
    return {"to": to, "label": label}


def allowed(role: str) -> list[tuple]:
    return [s for s in SECTIONS if role in s[2]]


def find_sections(q: set[str], role: str, limit: int = 3) -> list[tuple]:
    scored = []
    for s in allowed(role):
        keys = set(s[3].split()) | {w[:5] for w in norm(s[1]).split() if len(w) >= 4}
        score = sum(1 for k in keys if _hit(q, k))
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:limit]]


def section_of(path: str, role: str) -> tuple | None:
    path = "/" + (path or "").strip("/")
    best = None
    for s in allowed(role):
        if s[0] == path or (s[0] != "/" and path.startswith(s[0])):
            if best is None or len(s[0]) > len(best[0]):
                best = s
    return best


# ------------------------------------------------------------------ ответы инспектору
def _mine(con, user_id: int) -> list[dict]:
    return [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE assignee_id = :u AND status IN ('assigned', 'in_work', 'unknown')"), {"u": user_id}).mappings()]


def inspector_today(con, user_id: int, today: date) -> dict:
    rows = _mine(con, user_id)
    visits = [t for t in rows if t["status"] == "in_work" and t.get("visit_planned") == T.iso(today)]
    unknown = [t for t in rows if t["status"] == "unknown"]
    new = [t for t in rows if t["status"] == "assigned"]
    out = [f"Сегодня {today.day} {MONTHS[today.month - 1]}, {WEEKDAYS[today.weekday()]}. Открытых заявок у вас — {len(rows)}."]
    if unknown:
        out.append(f"Сначала отметьте итог по {plural(len(unknown), 'выезду', 'выездам', 'выездам')}, дата которых прошла: "
                   + "; ".join(t["address"] or "адрес не указан" for t in unknown[:3]) + ".")
    if visits:
        out.append(f"Выездов на сегодня — {len(visits)}: " + "; ".join(t["address"] or "адрес не указан" for t in visits[:5]) + ".")
    else:
        out.append("Выездов на сегодня нет.")
    if new:
        out.append(f"Новых заявок, по которым ещё не назначен выезд, — {len(new)}.")
    if not rows:
        out = ["Открытых заявок у вас сейчас нет."]
    return {"text": out, "links": [link("/tasks/my", "Открыть мои заявки"), link("/tasks/calendar", "Календарь выездов")]}


DAY_KEYS = (("понедельник", 0), ("вторник", 1), ("сред", 2), ("четверг", 3), ("пятниц", 4), ("суббот", 5), ("воскресень", 6))


def day_asked(q: set[str], today: date) -> date | None:
    """Про какой день спрашивают: «завтра», «послезавтра», «в пятницу». None — день не назван."""
    if has(q, "послезавтра"):
        return today + timedelta(days=2)
    if has(q, "завтра"):
        return today + timedelta(days=1)
    for key, wd in DAY_KEYS:
        if has(q, key):
            return today + timedelta(days=(wd - today.weekday()) % 7 or 7)
    return None


def inspector_day(con, user_id: int, today: date, d: date) -> dict:
    rows = [t for t in _mine(con, user_id) if t["status"] == "in_work" and t.get("visit_planned") == T.iso(d)]
    name = day_words(d, today).capitalize()
    off = "" if W.is_workday(d) else " Это нерабочий день."
    if not rows:
        return {"text": [f"{name} выездов нет.{off}"], "links": [link("/tasks/calendar", "Открыть календарь")]}
    return {"text": [f"{name} — {plural(len(rows), 'выезд', 'выезда', 'выездов')}: "
                     + "; ".join(t["address"] or "адрес не указан" for t in rows) + f".{off}",
                     "В день — не больше трёх выездов." if len(rows) >= 3 else f"На этот день можно назначить ещё {3 - len(rows)}."],
            "links": [link("/tasks/calendar", "Открыть календарь")]}


def inspector_next_visit(con, user_id: int, today: date) -> dict:
    rows = sorted((t for t in _mine(con, user_id) if t["status"] == "in_work" and t.get("visit_planned") and t["visit_planned"] >= T.iso(today)),
                  key=lambda t: (t["visit_planned"], t["task_id"]))
    if not rows:
        return {"text": ["Назначенных выездов впереди нет. Чтобы назначить, откройте заявку и нажмите «Взять в работу»."],
                "links": [link("/tasks/my", "Открыть мои заявки")]}
    by_day: dict[str, list[dict]] = {}
    for t in rows:
        by_day.setdefault(t["visit_planned"], []).append(t)
    out = []
    for d, items in list(by_day.items())[:4]:
        out.append(f"{day_words(T.day(d), today).capitalize()} — {plural(len(items), 'выезд', 'выезда', 'выездов')}: "
                   + "; ".join(t["address"] or "адрес не указан" for t in items[:3]) + ".")
    out.append("В день — не больше трёх выездов. Дату можно изменить не позже чем за два дня до выезда.")
    return {"text": out, "links": [link("/tasks/calendar", "Открыть календарь")]}


def inspector_deadlines(con, user_id: int, today: date) -> dict:
    rows = [(t, (T.day(t["due_at"]) - today).days) for t in _mine(con, user_id) if t.get("due_at")]
    late = sorted((x for x in rows if x[1] < 0), key=lambda x: x[1])
    hot = sorted((x for x in rows if 0 <= x[1] <= LD.BURNING_DAYS), key=lambda x: x[1])
    if not late and not hot:
        return {"text": ["Горящих сроков нет: по всем вашим заявкам до срока больше "
                         f"{plural(LD.BURNING_DAYS, 'дня', 'дней', 'дней')}."], "links": [link("/tasks/my", "Открыть мои заявки")]}
    out = []
    if late:
        out.append(f"Срок прошёл — {tasks_word(len(late))}: " + "; ".join(f"{t['address']} (на {plural(-n, 'день', 'дня', 'дней')})" for t, n in late[:3]) + ".")
    if hot:
        out.append(f"Срок близко — {tasks_word(len(hot))}: " + "; ".join(
            f"{t['address']} ({'сегодня' if n == 0 else 'осталось ' + plural(n, 'день', 'дня', 'дней')})" for t, n in hot[:3]) + ".")
    out.append("Если не успеваете — в заявке есть кнопка «Не успеваю»: администратор увидит и передаст её другому.")
    return {"text": out, "links": [link("/tasks/my", "Открыть мои заявки")]}


def days_off(today: date, asked: date | None = None) -> dict:
    if asked:
        kind = "рабочий день" if W.is_workday(asked) else "нерабочий день"
        return {"text": [f"{day_words(asked, today).capitalize()} — {kind}." + ("" if W.is_workday(asked) else " Выезды на него не назначаются.")],
                "links": []}
    out, d, run = [], today, []
    for _ in range(45):
        if not W.is_workday(d):
            run.append(d)
        elif run:
            out.append(run)
            run = []
            if len(out) == 3:
                break
        d += timedelta(days=1)
    lines = []
    for r in out:
        a, b = r[0], r[-1]
        kind = "выходные" if len(r) <= 2 and all(x.weekday() >= 5 for x in r) else "нерабочие дни"
        lines.append(f"{kind.capitalize()}: {a.day} {MONTHS[a.month - 1]}" + (f" — {b.day} {MONTHS[b.month - 1]}" if b != a else "") + ".")
    lines.append("Сегодня " + ("рабочий день." if W.is_workday(today) else "нерабочий день.") + " Сроки заявок считаются в рабочих днях.")
    return {"text": lines, "links": []}


# ------------------------------------------------------------------ ответы администратору
def _review(con) -> dict:
    r = con.execute(text(
        "SELECT SUM(out_of_scope = 0), SUM(out_of_scope = 0 AND severity >= 4), SUM(out_of_scope = 1) "
        "FROM t_tasks WHERE status = 'review'")).first()
    return {"review": int(r[0] or 0), "urgent": int(r[1] or 0), "oos": int(r[2] or 0)}


def admin_review(con, today: date) -> dict:
    r = _review(con)
    last = int(con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'review' AND out_of_scope = 0 AND answer_until <= :d"),
                           {"d": T.iso(today)}).scalar() or 0)
    out = [f"На рассмотрении — {tasks_word(r['review'])}, из них серьёзных (авария или угроза людям) — {r['urgent']}."]
    if last:
        out.append(f"У {plural(last, 'заявки', 'заявок', 'заявок')} срок ожидания ответа истекает сегодня или уже прошёл — они сами уйдут инспекторам.")
    if r["oos"]:
        out.append(f"Ещё {tasks_word(r['oos'])} — не по нашей теме, ждут перенаправления.")
    return {"text": out, "links": [link("/tasks/review", "Открыть «На рассмотрении»")] + ([link("/tasks/out-of-scope", "Не по теме")] if r["oos"] else [])}


def admin_load(con, today: date) -> dict:
    rows = LD.overview(con, today)
    if not rows:
        return {"text": ["Инспекторов в системе пока нет."], "links": [link("/admin", "Пользователи")]}
    work = [r for r in rows if not r["absent"]]
    over = sorted((r for r in work if r["overloaded"]), key=lambda r: -r["days"])
    free = sorted(work, key=lambda r: r["days"])[:2]
    away = [r for r in rows if r["absent"]]
    out = [f"Инспекторов — {len(rows)}, открытых заявок у них — {sum(r['tasks'] for r in rows)}."]
    if over:
        out.append("Перегружены: " + "; ".join(f"{r['name']} — {tasks_word(r['tasks'])}, работы на {r['days']} дн." for r in over[:3]) + ".")
    else:
        out.append("Перегруженных сегодня нет.")
    if free and (over or len(work) > 2):
        out.append("Свободнее всех: " + "; ".join(f"{r['name']} — {tasks_word(r['tasks'])}" for r in free) + ".")
    if away:
        out.append("Отсутствуют: " + "; ".join(
            r["name"] + (f" (до {day_words(T.day(r['away']['until']), today)})" if r.get("away") and r["away"].get("until") else "") for r in away) + ".")
    return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»")]}


def admin_attention(con, today: date) -> dict:
    sig = LD.signals(con, today)["counts"]
    r = _review(con)
    out, links = [], []
    names = (("unknown", "нет отметки о выезде"), ("overdue", "срок прошёл"), ("burning", "срок горит"), ("cant", "инспектор не успевает"))
    hot = [f"{label} — {int(sig.get(k) or 0)}" for k, label in names if int(sig.get(k) or 0)]
    if hot:
        out.append("У инспекторов: " + "; ".join(hot) + ".")
        links.append(link("/tasks/load", "Сигналы в «Нагрузке»"))
    if r["urgent"]:
        out.append(f"На рассмотрении {plural(r['urgent'], 'серьёзная заявка', 'серьёзные заявки', 'серьёзных заявок')} (авария или угроза людям).")
        links.append(link("/tasks/review", "На рассмотрении"))
    acc = _accidents(con)
    if acc["waiting"]:
        out.append(f"По авариям на сетях ждут ответа {tasks_word(acc['waiting'])}.")
        links.append(link("/tasks/accidents", "Сетевые аварии"))
    flags = _flags(con)
    if flags:
        out.append(f"Нейросеть не согласна с правилами по {plural(flags, 'заявке', 'заявкам', 'заявкам')}.")
        links.append(link("/tasks/checks", "Проверка"))
    letters = _letters(con)
    if letters:
        out.append(f"Подготовлено и не отправлено писем — {letters}.")
    if not out:
        out = ["Срочного нет: сигналов от инспекторов, серьёзных заявок и аварий сейчас нет."]
        links = [link("/tasks/review", "На рассмотрении")]
    return {"text": out, "links": links[:4]}


def _table(con, name: str) -> bool:
    return bool(con.execute(text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :n"), {"n": name}).first())


def _accidents(con) -> dict:
    if not _table(con, "t_accidents"):
        return {"active": [], "waiting": 0}
    from . import accidents as A                                       # noqa: PLC0415
    items = A.listing(con, "active")
    return {"active": items, "waiting": sum(int(a.get("waiting") or 0) for a in items)}


def _flags(con) -> int:
    return int(con.execute(text("SELECT COUNT(*) FROM t_checks WHERE differs = 1 AND decided IS NULL")).scalar() or 0) \
        if _table(con, "t_checks") else 0


def _letters(con) -> int:
    return int(con.execute(text(
        "SELECT COUNT(*) FROM t_letters WHERE sent_at IS NULL AND to_email IS NOT NULL AND subject IS NOT NULL")).scalar() or 0)


def admin_accidents(con, today: date) -> dict:
    acc = _accidents(con)
    if not acc["active"]:
        return {"text": ["Аварий на сетях сейчас не заведено. Если что-то случилось — заведите аварию: система подберёт заявки "
                         "с её улиц, и вы ответите всем заявителям разом."], "links": [link("/tasks/accidents", "Сетевые аварии")]}
    out = [f"Идёт {plural(len(acc['active']), 'авария', 'аварии', 'аварий')}."]
    for a in acc["active"][:3]:
        out.append(f"«{a['title']}» ({', '.join(a['streets'][:3])}): ждут ответа — {int(a.get('waiting') or 0)}, ответ дан — {int(a.get('answered') or 0)}.")
    return {"text": out, "links": [link("/tasks/accidents", "Открыть аварии")]}


def admin_stats(con, today: date) -> dict:
    week = T.iso(today - timedelta(days=7))
    c = dict(con.execute(text("SELECT status, COUNT(*) FROM t_tasks GROUP BY status")).fetchall())
    new = int(con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE created_at > :w"), {"w": week}).scalar() or 0)
    done = int(con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'done' AND done_at > :w"), {"w": week}).scalar() or 0)
    closed = int(con.execute(text(
        "SELECT COUNT(*) FROM t_tasks WHERE status IN ('resolved_reply', 'accepted', 'accident') AND closed_at > :w"), {"w": week}).scalar() or 0)
    at_work = sum(int(c.get(k, 0)) for k in T.OPEN)
    r = _review(con)
    out = [
        f"Сейчас: на рассмотрении — {r['review']}, не по теме — {r['oos']}, у инспекторов — {at_work}.",
        f"За семь дней: пришло — {new}, инспекторы закрыли — {done}, закрыто по ответам исполнителей — {closed}.",
        "Подробные графики — в «Нагрузке»; по домам и компаниям — в «Приоритетах» и «Рейтинге компаний».",
    ]
    return {"text": out, "links": [link("/tasks/load", "Нагрузка"), link("/", "Приоритеты проверок"), link("/orgs", "Рейтинг компаний")],
            "export": {"what": "stats"}}


def find_inspector(con, today: date, q: set[str], user_id: int | None = None) -> dict | None:
    """Инспектор, названный в вопросе по фамилии (в любом падеже), или с данным номером."""
    skip = {"инспектор", "инспектора", "инспектору", "мастер"}
    for r in LD.overview(con, today):
        if user_id is not None:
            if r["user_id"] == user_id:
                return r
            continue
        names = [w for w in norm(r["name"]).split() if len(w) >= 5 and w not in skip]
        if any(len(w) >= 5 and any(w[:max(5, len(n) - 2)] == n[:max(5, len(n) - 2)] for n in names) for w in q):
            return r
    return None


def admin_inspector(con, today: date, q: set[str], row: dict | None = None) -> dict | None:
    """Вопрос про одного инспектора по фамилии: «что у Орловой», «сколько заявок у Гусева»."""
    for r in [row or find_inspector(con, today, q)]:
        if r:
            a = r.get("away") or {}
            out = [f"{r['name'].rstrip('. ')}: открытых заявок — {r['tasks']}, работы на {r['days']} дн. при норме {r['capacity']} ед. в день."
                   + (" Сегодня перегружен." if r["overloaded"] else "")]
            bits = [f"в работе — {r['in_work']}"] + [f"{label} — {r[k]}" for k, label in (
                ("unknown", "без отметки о выезде"), ("overdue", "просрочено"), ("burning", "срок горит"), ("cant", "«не успеваю»")) if r[k]]
            out.append("Из них: " + "; ".join(bits) + f". За неделю закрыто — {r['done_week']}.")
            if r["absent"]:
                out.append("Сейчас отсутствует" + (f": {a.get('kind_name', '').lower()}, до {day_words(T.day(a['until']), today)}." if a.get("until") else "."))
            where = r["districts"] or r["territories"]
            if where:
                out.append("Закреплено: " + ", ".join(where[:5]) + ".")
            return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»")], "ctx": {"insp": r["user_id"]}}
    return None


def admin_oldest(con, today: date) -> dict:
    rows = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE status IN ('review', 'assigned', 'in_work', 'unknown') AND out_of_scope = 0 "
        "ORDER BY created_at, task_id LIMIT 4")).mappings()]
    if not rows:
        return {"text": ["Незакрытых заявок нет."], "links": []}
    out = ["Самые давние незакрытые заявки:"]
    for t in rows:
        n = (today - T.day(t["created_at"])).days
        out.append(f"{plural(n, 'день', 'дня', 'дней')} назад — " + _task_line(con, t, today, True))
    return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»"), link("/tasks/review", "На рассмотрении")]}


def admin_everyone(con, today: date, best: bool = False) -> dict:
    rows = LD.overview(con, today)
    if not rows:
        return {"text": ["Инспекторов в системе пока нет."], "links": []}
    if best:
        rows = sorted(rows, key=lambda r: -r["done_week"])
        out = ["Закрыто за семь дней:"] + [f"{r['name'].rstrip('. ')} — {r['done_week']} (за 30 дней — {r['done_month']})." for r in rows[:8]]
    else:
        rows = sorted(rows, key=lambda r: -r["days"])
        out = ["Нагрузка по инспекторам:"] + [
            f"{r['name'].rstrip('. ')} — {tasks_word(r['tasks'])}, работы на {r['days']} дн." + (" Отсутствует." if r["absent"] else "")
            for r in rows[:10]]
    return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»")], "export": {"what": "load"}}


def admin_overdue(con, today: date) -> dict:
    sig = LD.signals(con, today)
    late = sig["overdue"]
    if not late:
        return {"text": [f"Просроченных заявок у инспекторов нет. Срок горит (семь дней и меньше) — у {int(sig['counts'].get('burning') or 0)}."],
                "links": [link("/tasks/load", "Открыть «Нагрузку»")]}
    out = [f"Просрочено — {tasks_word(len(late))}. Самые давние:"] + [_task_line(con, t, today, True) for t in late[:4]]
    return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»")]}


def admin_urgent(con, today: date) -> dict:
    rows = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE severity >= 4 AND status IN ('review', 'assigned', 'in_work', 'unknown') "
        "ORDER BY severity DESC, created_at LIMIT 200")).mappings()]
    if not rows:
        return {"text": ["Незакрытых аварий и угроз людям сейчас нет."], "links": [link("/tasks/review", "На рассмотрении")]}
    n5 = sum(1 for t in rows if int(t["severity"]) == 5)
    out = [f"Незакрытых серьёзных заявок — {len(rows)}: аварий — {n5}, угроз людям — {len(rows) - n5}."]
    out += [_task_line(con, t, today, True) for t in rows[:4]]
    return {"text": out, "links": [link("/tasks/review", "На рассмотрении"), link("/tasks/load", "Нагрузка")]}


def inspector_top(con, user_id: int, today: date) -> dict:
    rows = sorted(_mine(con, user_id), key=lambda t: (-int(t["severity"]), t.get("due_at") or "9999", t["task_id"]))
    if not rows:
        return {"text": ["Открытых заявок у вас сейчас нет."], "links": []}
    out = ["Начните с этих — по серьёзности и сроку:"] + [_task_line(con, t, today, False) for t in rows[:3]]
    return {"text": out, "links": [link("/tasks/my", "Открыть мои заявки")]}


def inspector_done(con, user_id: int, today: date) -> dict:
    week, month = T.iso(today - timedelta(days=7)), T.iso(today - timedelta(days=30))
    w, m = con.execute(text("SELECT SUM(done_at > :w), COUNT(*) FROM t_tasks WHERE status = 'done' AND assignee_id = :u AND done_at > :m"),
                       {"w": week, "m": month, "u": user_id}).first()
    return {"text": [f"За семь дней вы закрыли {tasks_word(int(w or 0))}, за тридцать — {int(m or 0)}. Открытых сейчас — {len(_mine(con, user_id))}."],
            "links": [link("/tasks/my", "Открыть мои заявки")]}


def admin_flags(con) -> dict:
    n = _flags(con)
    if not _table(con, "t_checks"):
        return {"text": ["Проверка нейросетью ещё не запускалась."], "links": [link("/tasks/checks", "Проверка")]}
    checked = int(con.execute(text("SELECT COUNT(*) FROM t_checks")).scalar() or 0)
    if n:
        return {"text": [f"Нейросеть не согласна с правилами по {plural(n, 'заявке', 'заявкам', 'заявкам')} — решите, кто прав. "
                         f"Всего она перечитала {tasks_word(checked)}."], "links": [link("/tasks/checks", "Открыть «Проверку»")]}
    return {"text": [f"Расхождений нет. Нейросеть перечитала {tasks_word(checked)}." if checked else
                     "Расхождений нет: нейросеть пока не проверила ни одной заявки (она выключена или не отвечает)."],
            "links": [link("/tasks/checks", "Открыть «Проверку»")]}


def admin_absent(con, today: date) -> dict:
    away = [r for r in LD.overview(con, today) if r["absent"]]
    if not away:
        return {"text": ["Сегодня все инспекторы на месте."], "links": [link("/tasks/load", "Открыть «Нагрузку»")]}
    out = [f"Отсутствуют — {len(away)}:"]
    for r in away[:6]:
        a = r.get("away") or {}
        out.append(f"{r['name']}" + (f" — {a.get('kind_name', 'отсутствует').lower()}" if a else " — отсутствует")
                   + (f", до {day_words(T.day(a['until']), today)}" if a.get("until") else "") + f"; за ним {tasks_word(r['tasks'])}.")
    return {"text": out, "links": [link("/tasks/load", "Открыть «Нагрузку»")]}


# ------------------------------------------------------------------ заявка по номеру и по адресу
def _task_line(con, t: dict, today: date, with_owner: bool) -> str:
    bits = [f"№ {t['task_id']}", t["address"] or "адрес не указан", T.STATUS_NAMES.get(t["status"], t["status"]).lower(),
            f"серьёзность {t['severity']} — {T.SEVERITY_NAMES.get(int(t['severity']), '')}"]
    if t["status"] == "review" and t.get("answer_until"):
        d = T.day(t["answer_until"])
        bits.append("срок ответа прошёл" if d < today else "ответа ждём сегодня" if d == today else f"ответа ждём до {day_words(d, today)}")
    if t["status"] in T.OPEN and t.get("due_at"):
        n = (T.day(t["due_at"]) - today).days
        bits.append("срок прошёл" if n < 0 else f"до срока {plural(n, 'день', 'дня', 'дней')}")
    if t.get("visit_planned") and t["status"] in ("in_work", "unknown"):
        bits.append(f"выезд {day_words(T.day(t['visit_planned']), today)}")
    if with_owner and t.get("assignee_id"):
        name = con.execute(text("SELECT full_name FROM portal_users WHERE user_id = :u"), {"u": t["assignee_id"]}).scalar()
        if name:
            bits.append(f"инспектор — {str(name).rstrip('. ')}")
    return "; ".join(bits) + "."


def _where(t: dict, role: str) -> dict:
    if role == "worker":
        return link("/tasks/my", "Открыть мои заявки")
    if t["status"] == "review":
        return link("/tasks/out-of-scope", "Не по теме") if t.get("out_of_scope") else link("/tasks/review", "Открыть «На рассмотрении»")
    return link("/tasks/load", "Открыть «Нагрузку»")


def task_by_number(con, role: str, user_id: int, today: date, question: str) -> dict | None:
    m = re.search(r"(?:заявк\w*|номер\w*|№|#)\s*(?:№|#|номер)?\s*(\d{1,7})\b", question.lower()) or re.fullmatch(r"\s*№?\s*(\d{3,7})\s*\??\s*", question)
    if not m:
        return None
    t = T.task_row(con, int(m.group(1)))
    if not t or (role == "worker" and int(t["assignee_id"] or 0) != user_id):
        return {"text": [f"Заявки № {m.group(1)} " + ("среди ваших нет." if role == "worker" else "в системе нет.")],
                "links": [link("/tasks/my", "Открыть мои заявки")] if role == "worker" else []}
    out = [_task_line(con, t, today, role in ADMINS)]
    if role in ADMINS and t["status"] == "review":
        out.append("Найти её в списке можно поиском по адресу во вкладке «На рассмотрении».")
    links = [_where(t, role)]
    if role in ADMINS and t.get("house_id") is not None:
        links.append(link(f"/house/{int(t['house_id'])}", "Карточка дома"))
    return {"text": out, "links": links}


ADDRESS_STOP = set("заяв заявки заявка обращ дом дома улиц улица адрес адресу есть было что там какие сколько покажи найди найти "
                   "проспект переулок шоссе город калининград область".split())


def tasks_by_address(con, role: str, user_id: int, today: date, question: str) -> dict | None:
    """Вопрос похож на адрес («Куйбышева 85») — показываем незакрытые заявки по нему."""
    words = [w for w in norm(question).split() if (len(w) >= 5 and w not in ADDRESS_STOP and not w.isdigit())]
    nums = [w for w in norm(question).split() if re.fullmatch(r"\d{1,4}[а-я]?", w)]
    if not words or len(words) > 3:
        return None
    where = "status IN ('review', 'assigned', 'in_work', 'unknown')" + (" AND assignee_id = :u" if role == "worker" else "")
    found = []
    for r in con.execute(text(f"SELECT * FROM t_tasks WHERE {where}"), {"u": user_id} if role == "worker" else {}).mappings():
        addr = norm(r["address"]).split()
        if all(any(a.startswith(w[:max(5, len(w) - 2)]) for a in addr) for w in words) and all(n in addr for n in nums):
            found.append(dict(r))
    if not found:
        return None
    found.sort(key=lambda t: (-int(t["severity"]), t["task_id"]))
    out = [f"По этому адресу незакрытых заявок — {len(found)}."] + [_task_line(con, t, today, role in ADMINS) for t in found[:4]]
    if len(found) > 4:
        out.append(f"И ещё {len(found) - 4}.")
    links = [_where(found[0], role)]
    houses = {t["house_id"] for t in found if t.get("house_id") is not None}
    if role in ADMINS and len(houses) == 1:
        links.append(link(f"/house/{int(houses.pop())}", "Карточка дома"))
    return {"text": out, "links": links}


# ------------------------------------------------------------------ ответы жителю
def citizen_mine(con, user_id: int) -> dict:
    if not _table(con, "portal_complaints"):
        return {"text": ["Ваши обращения — в разделе «Мои обращения»."], "links": [link("/portal", "Мои обращения")]}
    c = dict(con.execute(text("SELECT status, COUNT(*) FROM portal_complaints WHERE user_id = :u GROUP BY status"), {"u": user_id}).fetchall())
    total = sum(int(v) for v in c.values())
    if not total:
        return {"text": ["Обращений от вас пока нет. Чтобы подать, откройте «Мои обращения», укажите адрес и опишите, что случилось."],
                "links": [link("/portal", "Подать обращение")]}
    out = [f"Ваших обращений — {total}: новых — {int(c.get('new', 0))}, в работе — {int(c.get('in_progress', 0))}, "
           f"выполнено — {int(c.get('resolved', 0))}.", "Когда состояние меняется, на вашу почту приходит письмо."]
    return {"text": out, "links": [link("/portal", "Открыть мои обращения")]}


CITIZEN_HOW = {"text": [
    "Откройте «Мои обращения» и заполните форму: адрес дома, тема и что случилось — своими словами.",
    "После отправки обращение получит номер. Что с ним происходит, видно там же; об изменениях придёт письмо.",
    "Если есть угроза людям (искрит щиток, запах газа, обрушение) — сначала звоните 112."],
    "links": [link("/portal", "Подать обращение")]}


# ------------------------------------------------------------------ тема проблемы
def topic_answer(con, role: str, user_id: int, group: str) -> dict | None:
    """Вопрос про одну тему («жалобы на отопление», «у меня течёт крыша»): цифры по этой теме."""
    if group in ("other", "", None) or group not in T.rules()["group_names"]:
        return None
    name = T.group_name(group)
    if role == "user":
        return {"text": [f"Похоже, это тема «{name}». Подайте обращение: укажите адрес дома и опишите, что случилось, — эту тему "
                         "система подставит сама, её можно поправить.", CITIZEN_HOW["text"][2]], "links": CITIZEN_HOW["links"]}
    mine = " AND assignee_id = :u" if role == "worker" else ""
    c = dict(con.execute(text(f"SELECT status, COUNT(*) FROM t_tasks WHERE group_code = :g{mine} GROUP BY status"),
                         {"g": group, "u": user_id}).fetchall())
    at_work = sum(int(c.get(k, 0)) for k in T.OPEN)
    if role == "worker":
        return {"text": [f"По теме «{name}» открытых заявок у вас — {at_work}."], "links": [link("/tasks/my", "Открыть мои заявки")],
                "ctx": {"group": group}}
    urgent = int(con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE group_code = :g AND severity >= 4 AND status IN "
                                  "('review', 'assigned', 'in_work', 'unknown')"), {"g": group}).scalar() or 0)
    out = [f"Тема «{name}»: на рассмотрении — {int(c.get('review', 0))}, у инспекторов — {at_work}"
           + (f", из них серьёзных — {urgent}." if urgent else ".")]
    out.append("Где по этой теме пишут чаще обычного — в «Новых темах»; сами обращения — в «Обращениях».")
    return {"text": out, "links": [link("/tasks/review", "На рассмотрении"), link("/topics", "Новые темы"), link("/appeals", "Обращения")],
            "ctx": {"group": group}}


def group_of(topic: str | None) -> str:
    return T.rules()["demo_groups"].get(topic or "", "other")


# Бытовые слова → группа тем. Нужны там, где словарь обращений молчит: он настроен на жалобы («нет горячей воды»),
# а не на вопросы («что с водой»).
TOPIC_WORDS = (
    ("heating", "отоплен батаре тепло тепла теплом холодно радиатор"),
    ("water", "вода воды воде водой воду водоснабж канализац засор протечк течь труб трубы"),
    ("roof", "крыш кровл чердак"),
    ("elevator", "лифт"),
    ("electric", "электри проводк щиток щитк"),
    ("gas", "газ газа газом вентиляц"),
    ("common", "подъезд подвал уборк лестниц"),
    ("facade", "фасад стены стена трещин балкон"),
    ("yard", "двор двора дворе парковк площадк"),
    ("waste", "мусор контейнер свалк"),
    ("uk", "квитанц плата тариф начислен перерасчет"),
)


def topic_group(question: str, topic_of=None) -> str:
    """Группа тем, о которой вопрос: словарь обращений, а если он не узнал — бытовые слова."""
    g = group_of(topic_of(question)) if topic_of else "other"
    if g != "other":
        return g
    q = stems(question)
    return next((code for code, keys in TOPIC_WORDS if has(q, keys)), "other")


# ------------------------------------------------------------------ несколько условий сразу и нить разговора
KINDS = (
    ("overdue", "просроч опозда истек", "просроченные"),
    ("burning", "горит горят горящ", "срок горит"),
    ("urgent", "серьезн авари аварийн угроз срочн", "серьёзные (авария или угроза людям)"),
    ("unknown", "неизвестн отметки", "без отметки о выезде"),
    ("cant", "успева", "с пометкой «не успеваю»"),
    ("review", "рассмотрен", "на рассмотрении"),
    ("new", "новые новых новая", "новые, выезд не назначен"),
    ("in_work", "работе", "в работе"),
    ("done", "закрыт закрыл решен решил выполнен", "закрытые за семь дней"),
)
FILTER_KEYS = ("insp", "group", "kind", "day", "from", "to", "mun", "district", "street", "house")
PRONOUNS = {"нее", "него", "них", "ней", "нему", "ним", "ее", "его", "их", "ему", "ей", "он", "она", "они"}
RESET = {"все", "всё", "вообще", "целиком", "полностью", "всего"}          # «а всё по нему» — снять прежние уточнения
MONTH_KEYS = ("январ", "феврал", "март", "апрел", "мая", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр")
PLACE_STOP = {"заявки", "заявка", "заявок", "заявках", "улице", "улица", "адресу", "адрес", "округе", "округ", "районе", "район",
              "рассмотрении", "работе", "сегодня", "завтра", "неделю", "месяц", "теме", "инспектора", "инспектору"}


def _month(year: int, month: int) -> tuple[date, date]:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return date(year, month, 1), nxt - timedelta(days=1)


def period(question: str, today: date) -> tuple[date, date] | None:
    """Отрезок времени из вопроса: «вчера», «за 10 дней», «за прошлый месяц», «в октябре», «с 1 по 10 ноября»."""
    t = " " + norm(question) + " "
    m = re.search(r" с (\d{1,2})( [а-я]+)? по (\d{1,2}) ([а-я]+) ", t)
    if m:
        mon = next((i for i, k in enumerate(MONTH_KEYS, 1) if m.group(4).startswith(k[:3]) and (k != "мая" or m.group(4) in ("мая", "май"))), None)
        if mon:
            mon1 = next((i for i, k in enumerate(MONTH_KEYS, 1) if m.group(2) and m.group(2).strip().startswith(k[:3])), mon)
            try:
                a, b = date(today.year, mon1, int(m.group(1))), date(today.year, mon, int(m.group(3)))
                if a > today:
                    a, b = a.replace(year=a.year - 1), b.replace(year=b.year - 1)
                if a <= b:
                    return a, b
            except ValueError:
                pass
    if " позавчера " in t:
        return today - timedelta(days=2), today - timedelta(days=2)
    if " вчера " in t:
        return today - timedelta(days=1), today - timedelta(days=1)
    m = re.search(r" за (?:последн[а-я]+ )?(\d{1,3}) (дн|ден|сут|недел|месяц)", t)
    if m:
        n = int(m.group(1)) * {"дн": 1, "ден": 1, "сут": 1, "недел": 7, "месяц": 30}[m.group(2)]
        return today - timedelta(days=min(n, 3650)), today
    monday = today - timedelta(days=today.weekday())
    if re.search(r" (за|на|в) прошл[а-я]+ недел", t):
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if re.search(r" (на|в) эт[а-я]+ недел| за эту недел", t):
        return monday, today
    if re.search(r" за (последн[а-я]+ )?недел", t):
        return today - timedelta(days=7), today
    if re.search(r" (за|в) прошл[а-я]+ месяц", t):
        return _month(today.year - (today.month == 1), (today.month - 2) % 12 + 1)
    if re.search(r" (за|в) эт[а-я]+ месяц", t):
        return today.replace(day=1), today
    if re.search(r" за (последн[а-я]+ )?месяц", t):
        return today - timedelta(days=30), today
    if re.search(r" (за|в) прошл[а-я]+ год", t):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if re.search(r" (за|в) эт[а-я]+ год| за год ", t):
        return date(today.year, 1, 1), today
    m = re.search(r" (?:в|за) ([а-я]{3,9}) ", t)
    if m:
        mon = next((i for i, k in enumerate(MONTH_KEYS, 1) if m.group(1).startswith(k[:4] if len(k) > 3 else k) and m.group(1) not in ("марте",) or
                    (k == "март" and m.group(1) in ("марте", "март")) or (k == "мая" and m.group(1) in ("мае", "май"))), None)
        if mon:
            a, b = _month(today.year, mon)
            if a > today:
                a, b = _month(today.year - 1, mon)
            return a, min(b, today) if a.year == today.year and a.month == today.month else b
    return None


def places(con) -> dict:
    """Округа и районы, которые есть в заявках: для вопросов «по Гвардейскому округу», «в Ленинградском районе»."""
    out = {"mun": set(), "district": set()}
    for mun, dist in con.execute(text("SELECT DISTINCT municipality, district FROM t_tasks")):
        if mun:
            out["mun"].add(mun)
        if dist:
            out["district"].add(dist)
    return out


def _named(q: set[str], names: set[str], skip: set[str]) -> str | None:
    """Название (округа, района), слово из которого есть в вопросе в любом падеже."""
    for name in sorted(names):
        for w in norm(name).split():
            if len(w) >= 6 and w not in skip and any(len(x) >= 6 and x[:max(5, len(w) - 3)] == w[:max(5, len(w) - 3)] for x in q):
                return name
    return None


def street_asked(con, question: str, taken: set[str]) -> dict:
    """Улица (и дом) из вопроса: «на Куйбышева», «по улице Гагарина 55». Только если такая улица есть в заявках."""
    toks = norm(question).split()
    cand = [toks[i + 1] for i, w in enumerate(toks[:-1]) if w in ("на", "улице", "улица", "ул", "адресу", "адрес", "проспекте", "по")]
    cand = [w for w in cand if len(w) >= 5 and w not in PLACE_STOP and w not in taken and not w.isdigit()]
    if not cand:
        return {}
    known = {w for (a,) in con.execute(text("SELECT DISTINCT address FROM t_tasks WHERE address IS NOT NULL")) for w in norm(a).split() if len(w) >= 5}
    for w in cand:
        stem = w[:max(5, len(w) - 2)]
        if any(k.startswith(stem) for k in known):
            out = {"street": w}
            num = next((x for x in toks if re.fullmatch(r"\d{1,4}[а-я]?", x)), None)
            if num and not re.search(r" за (?:последн[а-я]+ )?" + num + " ", " " + norm(question) + " ") and not re.search(r" (с|по) " + num + " ", " " + norm(question) + " "):
                out["house"] = num
            return out
    return {}


def parse_filter(con, role: str, user_id: int, today: date, question: str, topic_of=None) -> dict:
    """Условия из вопроса: инспектор, тема, вид заявок, день выезда. Пустой словарь — условий нет."""
    q = stems(question)
    f: dict = {}
    if role in ADMINS:
        r = find_inspector(con, today, q)
        if r:
            f["insp"] = r["user_id"]
    g = topic_group(question, topic_of)
    if g != "other":
        f["group"] = g
    kind = next((code for code, keys, _ in KINDS if has(q, keys)), None)
    if kind and not (kind == "urgent" and has(q, "авари") and has(q, "сети сетев сетях")):
        f["kind"] = kind
    d = day_asked(q, today) or (today if has(q, "сегодня") else None)
    if d:
        f["day"] = T.iso(d)
    span = period(question, today)
    if span:
        f["from"], f["to"] = T.iso(span[0]), T.iso(span[1])
        f.pop("day", None)
    known = places(con)
    taken = {w for w in q if (f.get("insp") and find_inspector(con, today, {w})) or w in PLACE_STOP}
    mun = _named(q, known["mun"], {"округ", "район", "городской", "муниципальный"}) if has(q, "округ город район муниципал") or True else None
    if mun and not (f.get("insp") and find_inspector(con, today, {w for w in q if w[:5] == norm(mun)[:5]})):
        f["mun"] = mun
    dist = _named(q, known["district"], {"район", "округ"})
    if dist and dist != mun:
        f["district"] = dist
        if f.get("mun") and norm(f["mun"])[:5] == norm(dist)[:5]:
            f.pop("mun")
    for k in ("mun", "district"):
        if f.get(k):
            taken |= {w for w in q if any(w[:5] == x[:5] for x in norm(f[k]).split())}
    f.update(street_asked(con, question, taken))
    return f


def run_filter(con, role: str, user_id: int, today: date, f: dict, raw: bool = False):
    """Заявки, подходящие под все условия сразу: сколько их и первые четыре. raw — вернуть (все строки, заголовок) для выгрузки."""
    where, args, said = [], {}, []
    if f.get("kind") == "review" and role in ADMINS:
        f = {k: v for k, v in f.items() if k != "insp"}          # на рассмотрении заявка ещё ничья
    insp = user_id if role == "worker" else f.get("insp")
    if insp:
        where.append("assignee_id = :u")
        args["u"] = insp
        if role in ADMINS:
            row = find_inspector(con, today, set(), insp)
            said.append(row["name"].strip() if row else "инспектор")
    kind = f.get("kind")
    live = "status IN ('assigned', 'in_work', 'unknown')"
    if kind == "overdue":
        where.append(f"{live} AND due_at < :d")
    elif kind == "burning":
        where.append(f"{live} AND due_at >= :d AND due_at <= :d7")
        args["d7"] = T.iso(today + timedelta(days=LD.BURNING_DAYS))
    elif kind == "urgent":
        where.append("severity >= 4 AND status IN ('review', 'assigned', 'in_work', 'unknown')")
    elif kind == "unknown":
        where.append("status = 'unknown'")
    elif kind == "cant":
        where.append(f"{live} AND cant_comment IS NOT NULL")
    elif kind == "review":
        where.append("status = 'review' AND out_of_scope = 0")
    elif kind == "new":
        where.append("status = 'assigned'")
    elif kind == "in_work":
        where.append("status = 'in_work'")
    elif kind == "done":
        where.append("status = 'done' AND done_at > :w")
        args["w"] = T.iso(today - timedelta(days=7))
    elif f.get("from"):
        where.append("out_of_scope = 0")                          # за отрезок времени — все поступившие, в любом состоянии
    else:
        where.append(live if insp else "status IN ('review', 'assigned', 'in_work', 'unknown') AND out_of_scope = 0")
    if f.get("from"):
        col = "done_at" if kind == "done" else "created_at"
        where.append(f"{col} >= :p1 AND {col} <= :p2")
        args["p1"], args["p2"] = f["from"], f["to"]
        a, b = T.day(f["from"]), T.day(f["to"])
        span = f"{a.day} {MONTHS[a.month - 1]}" if a == b else f"с {a.day} {MONTHS[a.month - 1]} по {b.day} {MONTHS[b.month - 1]}" + (f" {b.year}" if b.year != today.year else "")
        if kind == "done":
            args.pop("w", None)
            where[:] = [w.replace(" AND done_at > :w", "") for w in where]
    if kind in ("overdue", "burning"):
        args["d"] = T.iso(today)
    if kind:
        label = next(label for code, _, label in KINDS if code == kind)
        said.append("закрытые" if kind == "done" and f.get("from") else label)
    if f.get("from"):
        said.append(("" if kind else "поступившие ") + span)
    if f.get("mun"):
        where.append("municipality = :mun")
        args["mun"] = f["mun"]
        said.append(str(f["mun"]))
    if f.get("district"):
        where.append("district = :dist")
        args["dist"] = f["district"]
        said.append(str(f["district"]))
    if f.get("street"):
        said.append("адрес: " + str(f["street"]).capitalize() + (f", д. {f['house']}" if f.get("house") else ""))
    if f.get("group"):
        where.append("group_code = :g")
        args["g"] = f["group"]
        said.append(f"тема «{T.group_name(f['group'])}»")
    if f.get("day"):
        where.append("visit_planned = :day AND status IN ('in_work', 'unknown')")
        args["day"] = f["day"]
        said.append(f"выезд {day_words(T.day(f['day']), today)}")
    rows = [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE " + " AND ".join(f"({w})" for w in where) + " ORDER BY severity DESC, COALESCE(due_at, answer_until, '9999'), task_id"),
        args).mappings()]
    if f.get("street"):
        def at(t: dict) -> bool:
            addr = norm(t["address"]).split()
            stem = str(f["street"])[:max(5, len(str(f["street"])) - 2)]
            return any(a.startswith(stem) for a in addr) and (not f.get("house") or str(f["house"]) in addr)
        rows = [t for t in rows if at(t)]
    head = "; ".join(said) if said else "все незакрытые"
    head = head[0].upper() + head[1:]
    if raw:
        return rows, head
    if not rows:
        out = [f"{head} — таких заявок нет."]
    else:
        out = [f"{head} — {tasks_word(len(rows))}."]
        if f.get("from") and not kind and len(rows) > 4:
            n_rev = sum(1 for t in rows if t["status"] == "review")
            n_open = sum(1 for t in rows if t["status"] in T.OPEN)
            out.append(f"Из них на рассмотрении — {n_rev}, у инспекторов — {n_open}, закрыто — {len(rows) - n_rev - n_open}. Самые серьёзные:")
        out += [_task_line(con, t, today, role in ADMINS and not insp) for t in rows[:4]]
        if len(rows) > 4:
            out.append(f"И ещё {len(rows) - 4}.")
    to = link("/tasks/my", "Открыть мои заявки") if role == "worker" else \
        link("/tasks/review", "Открыть «На рассмотрении»") if kind == "review" else link("/tasks/load", "Открыть «Нагрузку»")
    keep = {k: v for k, v in f.items() if k in FILTER_KEYS}
    return {"text": out, "links": [to], "ctx": keep, **({"export": {"what": "tasks", "f": keep}} if rows else {})}


# ------------------------------------------------------------------ намерения: из чего нейросеть выбирает по смыслу
def intents(con, role: str, user_id: int, today: date) -> list[tuple]:
    """[(код, описание словами, как получить ответ)] — всё, что помощник умеет для этой роли."""
    out: list[tuple] = [("days_off", "когда выходные, праздники и нерабочие дни", lambda: days_off(today))]
    if role == "worker":
        out += [
            ("today", "что мне делать сегодня, сколько у меня заявок, с чего начать", lambda: inspector_today(con, user_id, today)),
            ("visits", "мои ближайшие выезды, расписание, куда и когда ехать", lambda: inspector_next_visit(con, user_id, today)),
            ("deadlines", "какие сроки горят, что просрочено, что я не успеваю", lambda: inspector_deadlines(con, user_id, today)),
        ]
    elif role in ADMINS:
        out += [
            ("attention", "что требует внимания, что срочно, с чего начать день", lambda: admin_attention(con, today)),
            ("load", "нагрузка инспекторов: кто перегружен, кто свободен, кому дать работу", lambda: admin_load(con, today)),
            ("review", "сколько новых заявок на рассмотрении, что ждёт ответа", lambda: admin_review(con, today)),
            ("stats", "статистика и итоги за неделю: сколько пришло и сколько закрыли", lambda: admin_stats(con, today)),
            ("accidents", "аварии на сетях, массовые отключения воды, тепла, света", lambda: admin_accidents(con, today)),
            ("flags", "с чем не согласна нейросеть, расхождения проверки", lambda: admin_flags(con)),
            ("absent", "кто из инспекторов отсутствует, на больничном, не вышел", lambda: admin_absent(con, today)),
        ]
    else:
        out += [
            ("mine", "что с моими обращениями, когда ответят, в каком они состоянии", lambda: citizen_mine(con, user_id)),
            ("how", "как подать обращение, пожаловаться, сообщить о проблеме в доме", lambda: CITIZEN_HOW),
        ]
    for i, (roles, _subject, _action, answer, to) in enumerate(HOWTO):
        if role in roles:
            out.append((f"how{i}", "как сделать: " + answer.split(":")[0].split(".")[0][:140],
                        lambda answer=answer, to=to: {"text": [answer], "links": [link(*to)]}))
    for roles, _keys, answer in TERMS:
        if role in roles:
            out.append((f"term:{answer[:12]}", "что значит: " + answer.split("—")[0].strip()[:60], lambda answer=answer: {"text": [answer], "links": []}))
    for sec in allowed(role):
        out.append((f"sec:{sec[0]}", f"раздел «{sec[1]}»: {sec[4][:120]}",
                    lambda sec=sec: {"text": [f"Это в разделе «{sec[1]}». {sec[4]}"], "links": [link(sec[0], sec[1])]}))
    return out


MATCH_MIN = 0.55          # ниже — нейросеть сама не уверена: лучше честное «не знаю», чем ответ невпопад
TOPIC_MIN = 0.6


def foreign(q: set[str], role: str) -> dict | None:
    """Вопрос про раздел, которого у этой роли нет: говорим прямо, а не «не знаю»."""
    own = {s[0] for s in allowed(role)}
    for s in SECTIONS:
        if s[0] in own:
            continue
        keys = set(s[3].split()) | {w[:5] for w in norm(s[1]).split() if len(w) >= 4}
        if sum(1 for k in keys if _hit(q, k)) >= 1 and (len(q) <= 6):
            who = "главному админу" if s[2] == ("admin",) else "администраторам" if "worker" not in s[2] and "user" not in s[2] else "сотрудникам"
            return {"text": [f"Это раздел «{s[1]}» — он доступен только {who}. У вас его нет."
                             + (" По своим обращениям — спросите «что с моими обращениями»." if role == "user" else "")], "links": []}
    return None


def tour(role: str) -> dict:
    """Короткая экскурсия: что где лежит и о чём меня можно спросить."""
    if role == "worker":
        return {"text": ["Коротко о работе. «Мои заявки» — всё, что на вас: откройте заявку, нажмите «Взять в работу» и выберите дату выезда; "
                         "после выезда отметьте «Проблема решена» или «Не решена». «Календарь выездов» — что было и что впереди по дням.",
                         "Меня можно спросить: «что у меня сегодня», «что завтра», «какие сроки горят», «с чего начать», назвать номер заявки "
                         "или адрес, спросить, как сделать любое действие и что значит любое слово на экране."],
                "links": [link("/tasks/my", "Мои заявки"), link("/tasks/calendar", "Календарь выездов")]}
    if role in ADMINS:
        return {"text": ["Коротко. «На рассмотрении» — новые заявки: ждём ответ исполнителей, передаём инспекторам, загружаем из файла. "
                         "«Нагрузка» — кто сколько несёт, сигналы, отсутствия. «Сетевые аварии» — ответить всем заявителям разом. "
                         "«Приоритеты», «Контроль ответов», «Рейтинг компаний» — аналитика по домам и организациям.",
                         "Меня можно спросить: «что требует внимания», «кто перегружен», «что у Орловой», «сколько жалоб на отопление», "
                         "назвать номер заявки или адрес, спросить, как сделать любое действие и что значит любое слово на экране."],
                "links": [link("/tasks/review", "На рассмотрении"), link("/tasks/load", "Нагрузка"), link("/", "Приоритеты проверок")]}
    return {"text": ["Здесь вы сообщаете о проблеме в своём доме и следите, что с ней происходит. В «Моих обращениях» нажмите "
                     "«Подать обращение», укажите адрес и опишите, что случилось.",
                     "Меня можно спросить: «как подать обращение», «что с моими обращениями», «когда ответят», «как сменить пароль»."],
            "links": [link("/portal", "Мои обращения")]}


# ------------------------------------------------------------------ разбор вопроса
def ask(con, role: str, user_id: int, today: date, question: str, path: str = "", topic_of=None, ai=None, ctx: dict | None = None) -> dict:
    """topic_of(текст) → код темы по словарю. ai — помощь нейросети, если она подключена:
    ai.match(текст, [{key, text}]) → (key, уверенность) | None; ai.topic(текст) → (код темы, уверенность) | None."""
    q = stems(question)
    chips = CHIPS.get(role, CHIPS["user"])
    here = section_of(path, role)

    ctx = {k: v for k, v in (ctx or {}).items() if k in FILTER_KEYS + ("how",) and isinstance(v, (str, int))}
    asked_how = str(ctx.pop("how", ""))[:200]

    def done(res: dict, more: list[str] | None = None) -> dict:
        # о чём шла речь, помним до следующего предметного ответа: «а у неё?», «а просроченные?»
        out = {"text": res["text"], "links": res.get("links", []), "chips": [c for c in (more or chips) if norm(c) != norm(question)][:4],
               "ctx": res.get("ctx") or ctx or None}
        if res.get("export") and role != "user":
            out["export"] = res["export"]                       # под ответом появится кнопка «Скачать в Excel»
        return out

    words = set(norm(question).split())
    raw = question.lower()
    if re.search(r"<\s*script|select\s.+\sfrom|drop\s+table|ignore\s+(all\s+)?previous|system\s+prompt", raw) or has(q, "пароли парол") and has(q, "покажи показать список все чужой чужие узнать"):
        return done({"text": ["Так не получится. Паролей я не вижу — они хранятся в зашифрованном виде, — команд не выполняю и показываю "
                              "только то, что вашей роли и так доступно."], "links": []})
    if words and not re.search(r"[а-я]", norm(question)) and not re.fullmatch(r"[\s№#\d?]+", question):
        if words & {"help", "hi", "hello", "how", "what", "where", "task", "open"}:
            return done({"text": ["Я понимаю вопросы на русском. Спросите, например: «" + chips[0].rstrip("?").lower() + "»."], "links": []})
        return done({"text": ["Не понял. Напишите вопрос словами — например, из подсказок ниже."], "links": []})
    label = next((s_ for s_ in allowed(role) if norm(s_[1]) == norm(question)), None)
    if label:                                                             # человек назвал раздел его именем
        return done({"text": [f"Раздел «{label[1]}». {label[4]}"], "links": [link(label[0], f"Открыть «{label[1]}»")]})
    wants_file = has(q, "экспорт выгруз выгрузи скачат excel эксел xlsx таблиц отчет") and not has(q, "загруз залит импорт")
    if role != "user" and not wants_file and (not has(q, HOW) or "дела" in words) and not re.search(r"\d{3,}", question):
        f = parse_filter(con, role, user_id, today, question, topic_of)
        starts = norm(question).startswith(("а ", "и "))
        follow = bool(ctx) and (starts and len(words) <= 6 or bool(words & PRONOUNS))
        if role in ADMINS and words & PRONOUNS and len(words) <= 4 and ("у" in norm(question).split() or starts) \
                and "insp" not in ctx and "insp" not in f and not asked_how:
            return done({"text": ["Про кого вы? Назовите фамилию инспектора — например: «что у Орловой»."], "links": []})
        if follow and (f or words & PRONOUNS):
            if words & PRONOUNS and "insp" not in f and "insp" not in ctx and role in ADMINS and not f:
                f = {}
            base = dict(ctx)
            if "insp" in f and f["insp"] != ctx.get("insp") or words & RESET:
                # назвали другого человека или сказали «всё»: прежние уточнения (вид, тема, день, срок) снимаем
                base = {k: v for k, v in base.items() if k == "insp"} if words & RESET and "insp" not in f else {}
            if "from" in f:
                base.pop("day", None)
            if "day" in f:
                base.pop("from", None), base.pop("to", None)
            merged = {**base, **f}
            if set(merged) == {"insp"} and role in ADMINS:
                res = admin_inspector(con, today, q, find_inspector(con, today, set(), int(merged["insp"])))
                if res:
                    return done(res)
            elif merged:
                return done(run_filter(con, role, user_id, today, merged))
        strong = {k for k in f if k not in ("day", "to", "house")}
        plain_total = strong == {"kind", "from"} and f.get("kind") == "done" and has(q, "сколько")     # «сколько закрыли за неделю» — сводкой
        if plain_total:
            pass
        elif len(strong) >= 2 or (role in ADMINS and "insp" in f and "day" in f) \
                or (strong & {"mun", "district", "street"} and has(q, "заяв обращен жалоб что сколько")) \
                or ("from" in f and has(q, "пришл поступ заяв обращен") and not has(q, "итог сводк статист")):
            return done(run_filter(con, role, user_id, today, f))
    if role in ADMINS and (not has(q, HOW) or "дела" in words):
        res = admin_inspector(con, today, q)
        if res:
            return done(res)
    if wants_file and role != "user":
        f = parse_filter(con, role, user_id, today, question, topic_of)
        if not f and ctx and (words & PRONOUNS or has(q, "это эти этот этих их") or len(words) <= 4):
            f = dict(ctx)                                        # «выгрузи это в excel» — то, о чём только что говорили
        if role in ADMINS and not f and has(q, "нагрузк инспектор сотрудник"):
            return done({"text": ["Нагрузка по инспекторам: открытые заявки, работа в днях, просрочки, закрыто за неделю и месяц. Собираю файл Excel."],
                         "links": [], "export": {"what": "load", "auto": True}})
        if role in ADMINS and not f and has(q, "статист сводк итог отчет цифр"):
            return done({"text": ["Сводка: заявки по состояниям и темам и поступление по дням за 30 дней. Собираю файл Excel."],
                         "links": [], "export": {"what": "stats", "auto": True}})
        rows, head = run_filter(con, role, user_id, today, f, raw=True)
        if not rows:
            return done({"text": [f"{head} — таких заявок нет, выгружать нечего."], "links": []})
        keep = {k: v for k, v in f.items() if k in FILTER_KEYS}
        extra = " Можно уточнить: «выгрузи просроченные заявки Гусева», «выгрузи заявки за прошлый месяц по отоплению»." if not f else ""
        also = " Ещё могу выгрузить нагрузку по инспекторам и сводку." if role in ADMINS and not f else ""
        return done({"text": [f"Нашёл: {head[0].lower() + head[1:]} — {tasks_word(len(rows))}. Собираю файл Excel.{extra}{also}"],
                     "links": [], "ctx": keep or None, "export": {"what": "tasks", "f": keep, "auto": True}})
    if has(q, "распечат печат"):
        return done({"text": ["Любую страницу можно распечатать или сохранить в PDF средствами браузера (Ctrl+P). "
                              "Список заявок могу выгрузить в Excel — скажите, например: «выгрузи просроченные заявки»."], "links": []})
    if has(q, "умеешь можешь") or ((words & {"пользоваться", "пользоватся", "разобраться", "научи", "инструкция", "инструкцию", "обучение"}) and len(q) <= 5) or norm(question) in ("ничего не понимаю", "я запутался", "я запуталась"):
        return done(tour(role))
    term = glossary(q, role)
    if term:
        return done(term)
    if ("ты" in words and (words & {"кто", "что"} and len(words) <= 4 or has(q, "нейросет робот бот человек живой"))) \
            or (has(q, "домовой домового") and has(q, "кто что такой такое")):
        return done({"text": ["Я помощник «Домового» — программа, не человек и не нейросеть. Я не сочиняю ответы, а беру цифры из системы "
                              "и подсказываю, где что находится. Менять ничего не могу — только показываю."], "links": []})
    if words & {"удали", "удалите", "сотри", "отклони", "закрой", "назначь", "передай", "создай", "отправь", "измени", "поменяй",
                "сделай", "заблокируй", "отметь", "перенеси", "загрузи"} and not has(q, HOW + " тему пароль") \
            and not (words & {"перенеси"} and role == "worker"):
        found = find_sections(q, role)
        return done({"text": ["Я ничего не меняю в системе — только подсказываю. Действие делаете вы сами"
                              + (f": это в разделе «{found[0][1]}»." if found else ".")], "links": [link(x[0], x[1]) for x in found[:2]]})
    if words & {"ок", "окей", "понятно", "ясно", "хорошо", "ладно", "понял", "поняла", "угу", "ага"} and len(q) <= 2:
        return done({"text": ["Хорошо. Если что — спрашивайте."], "links": []})
    if norm(question) in ("ну и", "и что", "и", "дальше", "ну"):
        return done({"text": ["Спросите, что нужно узнать, — например, одну из подсказок ниже."], "links": []})
    if has(q, "спасибо благодар спс") and len(q) <= 4:
        return done({"text": ["Пожалуйста. Если что — я здесь."], "links": []})
    if words & {"пока", "до свидания", "свидания", "досвидания"} and len(q) <= 3:
        return done({"text": ["До встречи."], "links": []})
    if len(q) <= 4 and (norm(question) in ("как дела", "как ты", "как жизнь", "как оно", "как дела у тебя") or has(q, "дела") and has(q, "как")):
        return done({"text": ["Работаю. По делу могу сказать больше — спросите, например, про одну из подсказок ниже."], "links": []})
    if role != "user":
        res = task_by_number(con, role, user_id, today, question)
        if res:
            return done(res)
    if not q or has(q, "привет здравств добрый помощь помоги хелп"):
        hello = ["Я помощник «Домового». Спросите своими словами — отвечу цифрами из системы и открою нужный раздел."]
        if here:
            hello.append(f"Вы сейчас в разделе «{here[1]}». {here[4]}")
        return done({"text": hello, "links": []})
    if has(q, "здесь тут этой этот страниц") and has(q, "что как зачем делать") and here and True:
        return done({"text": [f"Это раздел «{here[1]}». {here[4]}"], "links": []})
    if has(q, "выходн праздн нерабо отдых") or words & {"работаем", "работаю", "рабочий", "рабочая"}:
        return done(days_off(today, day_asked(q, today)))

    if has(q, "число дата день") and has(q, "сегодня какое какой какая") and len(q) <= 4:
        return done({"text": [f"В системе сегодня {today.day} {MONTHS[today.month - 1]} {today.year}, {WEEKDAYS[today.weekday()]}. "
                              + ("Рабочий день." if W.is_workday(today) else "Нерабочий день.")], "links": []})
    if words & {"выйти", "выход", "выхожу", "разлогиниться"}:
        return done(howto({"выйти"}, role) or {"text": ["Кнопка «Выйти» — внизу меню слева."], "links": []})
    how = None if has(q, "сколько") else howto(q, role)
    said_how = question
    if not how and asked_how and norm(question).startswith(("а ", "и ")) and len(words) <= 4:
        # «как открыть заявку» → «а закрыть?»: предмет берём из прошлого вопроса, действие — из нового
        subjects = {k for roles, subject, *_ in HOWTO if role in roles for k in subject.split()}
        kept = {w for w in stems(asked_how) if any(_hit({w}, k) for k in subjects) and not w.endswith(("ть", "ти", "чь", "ться"))}
        how = howto(q | kept, role)
        said_how = " ".join(sorted(kept)) + " " + question
    if how:
        return done({**how, "ctx": {"how": said_how[:200]}})
    if has(q, HOW) and not has(q, "сколько кто когда какие есть"):          # «где…», «как…» — человек ищет раздел, а не цифры
        found = find_sections(q, role)
        if found:
            return done({"text": [f"Это в разделе «{found[0][1]}». {found[0][4]}"], "links": [link(x[0], x[1]) for x in found]})

    if len(words) <= 7 and not has(q, "авари прорыв прорвал отключ нагруз инспектор сегодня завтра выезд срок сроки письм"):
        res = topic_answer(con, role, user_id, topic_group(question, topic_of)) if role != "user" else None
        if res:
            return done(res)
    if role == "worker":
        if has(q, "рассмотрен перегр настройк пользовател"):
            res = foreign(q, role)
            if res:
                return done(res)
        if norm(question) == "что нового":
            return done(inspector_today(con, user_id, today))
        if has(q, "выезд") and has(q, "сколько") and has(q, "можно максим лимит предел больше"):
            return done({"text": ["В один день — не больше трёх выездов на инспектора. Занятый день система не даст выбрать: "
                                  "предложит ближайший свободный."], "links": [link("/tasks/calendar", "Открыть календарь")]})
        if has(q, "новы") and has(q, "сколько есть"):
            return done(inspector_today(con, user_id, today))
        if has(q, "отпуск"):
            return done({"text": ["Отпуска система не ведёт. Отсутствие (больничный или уважительная причина) отмечает администратор — "
                                  "скажите ему заранее: новые заявки на это время пойдут другим, выезды на эти дни отменятся."], "links": []})
        asked = day_asked(q, today)
        if asked:
            return done(inspector_day(con, user_id, today, asked))
        if has(q, "закрыл решил сделал выполнил успел") and has(q, "сколько недел месяц"):
            return done(inspector_done(con, user_id, today))
        if has(q, "срочн важн главн перв начать приоритет серьезн авари"):
            return done(inspector_top(con, user_id, today))
        if has(q, "срок сроки горит горят проср опазд успева дедла"):
            return done(inspector_deadlines(con, user_id, today))
        if has(q, "выезд ехать ближа завтра календ распис когда недел адреса куда"):
            return done(inspector_next_visit(con, user_id, today))
        if has(q, "сегод сейчас дела делать задач заяв работ план начать"):
            return done(inspector_today(con, user_id, today))
    elif role in ADMINS:
        if has(q, "дом дома домов домах") and not has(q, "заяв"):
            if has(q, "сколько"):
                n = int(con.execute(text("SELECT COUNT(*) FROM houses")).scalar() or 0)
                a = int(con.execute(text("SELECT COUNT(*) FROM appeals")).scalar() or 0)
                return done({"text": [f"В системе {plural(n, 'дом', 'дома', 'домов')} и {plural(a, 'обращение', 'обращения', 'обращений')} жителей.",
                                      "Какие дома проверять в первую очередь — в «Приоритетах проверок»."],
                             "links": [link("/", "Приоритеты проверок"), link("/map", "Карта")]})
            return done({"text": ["Дома по очереди проверки — в «Приоритетах»: сверху те, где риск выше, и рядом причина. "
                                  "Откройте дом — увидите его обращения, заявки и управляющую компанию."],
                         "links": [link("/", "Приоритеты проверок"), link("/map", "Карта")]})
        if norm(question) == "что нового":
            return done(admin_attention(con, today))
        if has(q, "лучш больше меньше хуже") and has(q, "закрыл работает закрывает всех"):
            return done(admin_everyone(con, today, best=True))
        if (has(q, "сколько") and "кто" in words) or has(q, "каждого каждый") or (has(q, "инспектор") and has(q, "все всех список по")):
            return done(admin_everyone(con, today))
        if has(q, "теме") and has(q, "сколько"):
            r = _review(con)
            return done({"text": [f"Не по теме — {tasks_word(r['oos'])}: ждут перенаправления в нужное ведомство."],
                         "links": [link("/tasks/out-of-scope", "Открыть «Не по теме»")]})
        if has(q, "стары давн долго висят"):
            return done(admin_oldest(con, today))
        if has(q, "кому") and has(q, "отдат дать передат назнач"):
            return done(admin_load(con, today))
        if has(q, "всего") and has(q, "заяв"):
            return done(admin_stats(con, today))
        if has(q, "серьезн угроз опасн") or (has(q, "авари") and has(q, "заяв сколько незакр открыт")):
            return done(admin_urgent(con, today))
        if has(q, "просроч опозда истек завис"):
            return done(admin_overdue(con, today))
        if has(q, "авари прорыв прорвал отключ сети сетев"):
            return done(admin_accidents(con, today))
        if has(q, "нейросет расхожд флаг") and not has(q, "настро включ подключ"):
            return done(admin_flags(con))
        if has(q, "отсутств вышел вышли болеет болеют отпуск") or (has(q, "нет") and has(q, "кого")):
            return done(admin_absent(con, today))
        if has(q, "нагруз перегр загруж свобод инспектор зашива завал справля накин накид меньше больше ребят сотрудник тонет"):
            return done(admin_load(con, today))
        if has(q, "вниман срочн горит горят сигнал пробле важно сегод начать делать проср"):
            return done(admin_attention(con, today))
        if has(q, "статист цифр итог сводк отчет закрыл недел") and not has(q, "рассм"):
            return done(admin_stats(con, today))
        if has(q, "рассм новые ждут очеред сколько заяв"):
            return done(admin_review(con, today))
    else:
        if has(q, "мои моими моих статус состоян ответил рассмотр"):
            return done(citizen_mine(con, user_id))
        if has(q, "подать написа пожалов жалоб обращен заявлен сообщи"):
            return done(CITIZEN_HOW)

    found = find_sections(q, role)
    if found:
        first = found[0]
        text_ = [f"Это в разделе «{first[1]}». {first[4]}"]
        if len(found) > 1:
            text_.append("Возможно, пригодится ещё: " + ", ".join(f"«{s[1]}»" for s in found[1:]) + ".")
        return done({"text": text_, "links": [link(s[0], s[1]) for s in found]})
    if role != "user":
        res = tasks_by_address(con, role, user_id, today, question)
        if res:
            return done(res)
    res = foreign(q, role)
    if res:
        return done(res)
    # вопрос про одну тему проблемы: сначала словарь, он быстрее и бесплатен
    if q:
        res = topic_answer(con, role, user_id, topic_group(question, topic_of))
        if res:
            return done(res)
    # слова не помогли — спрашиваем нейросеть, если она подключена
    if ai and len(norm(question)) >= 6:
        options = intents(con, role, user_id, today)
        got = ai.match(question, [{"key": k, "text": d} for k, d, _ in options])
        if got and got[1] is not None and got[1] >= MATCH_MIN:
            fn = next((f for k, _, f in options if k == got[0]), None)
            if fn:
                return {**done(fn()), "by": "ai"}
        got = ai.topic(question)
        if got and got[1] is not None and got[1] >= TOPIC_MIN:
            res = topic_answer(con, role, user_id, group_of(got[0]))
            if res:
                return {**done(res), "by": "ai"}
    if role == "user":
        return done({"text": [("Не понял вопрос. " if "?" in question else "") + "Если это проблема в вашем доме — подайте обращение: его рассмотрят и ответят.",
                              *CITIZEN_HOW["text"][:1]],
                     "links": CITIZEN_HOW["links"]})
    know = {"worker": "ваши заявки, выезды, сроки и выходные", "user": "как подать обращение и что с вашими обращениями"}.get(
        role, "заявки, нагрузку инспекторов, аварии, сводку и разделы сайта")
    return done({"text": [f"Этого я не знаю. Я умею отвечать про {know}. Попробуйте подсказку ниже или назовите, что ищете, "
                          "одним-двумя словами — номер заявки или адрес тоже подойдут."], "links": []})
