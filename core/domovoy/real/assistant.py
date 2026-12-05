"""Помощник: отвечает на вопрос человека живыми цифрами из системы и ведёт в нужный раздел.

Языковой модели здесь нет: вопрос разбирается по словам (без регистра, «ё» и окончаний), ответ собирается
из тех же расчётов, что и страницы. Поэтому помощник работает без сети, ничего не отправляет наружу и не
выдумывает: чего не знает — говорит прямо и предлагает раздел, где это видно.

Ответ: {"text": строки, "links": [{to, label}], "chips": подсказки следующих вопросов}.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import text

from . import load as LD
from . import tasks as T
from . import workdays as W

ADMINS = ("administrator", "admin")
WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")

# Разделы сайта: кому доступны, как их называют люди и для чего они. Порядок — от частого к редкому.
SECTIONS = (
    ("/tasks/my", "Мои заявки", ("worker",), "заявк задач работ списо журна мои взять",
     "Здесь ваши заявки: что нужно сделать сегодня, новые и назначенные выезды. Заявку открывают, берут в работу и отмечают итог."),
    ("/tasks/calendar", "Календарь выездов", ("worker",), "календ выезд распис когда дата перен план недел месяц",
     "Здесь выезды по дням: что было, что сегодня и что впереди. Отсюда же видно, какие дни заняты."),
    ("/tasks/review", "На рассмотрении", ADMINS, "рассм новые заявк ответ муниц управл переда инспек отклон загруз файл excel письм",
     "Здесь новые заявки, пока ждём ответ муниципалитета и управляющей компании. Отсюда их передают инспектору, отклоняют, "
     "отмечают ответ и загружают заявки из файла."),
    ("/tasks/out-of-scope", "Не по теме", ADMINS, "теме чужие перенаправ полномоч ведомств",
     "Здесь заявки не по нашей части: их перенаправляют в нужное ведомство."),
    ("/tasks/load", "Нагрузка", ADMINS, "нагруз загруж перегр инспек кто свобод отсут больни перебр переда успева сигнал статис",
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
    ("/answers", "Контроль ответов", ADMINS, "контро ответ отписк сроки ответа не ответ",
     "Здесь видно, как организации отвечают жителям: вовремя ли и по существу ли."),
    ("/orgs", "Рейтинг управляющих компаний", ADMINS, "рейтинг управляющ компани худш лучш предписан",
     "Здесь управляющие компании по порядку: у кого больше нерешённых проблем."),
    ("/worker", "Обработка жалоб", ("worker",) + ADMINS, "жалоб портал обработ принять",
     "Здесь жалобы, поданные жителями через портал: их принимают в работу и отмечают выполненными."),
    ("/admin", "Пользователи и почта", ("admin",), "пользо сотруд аккаун учетн роль роли заблок создат добав пароль",
     "Здесь учётные записи сотрудников: создать, сменить роль, заблокировать."),
    ("/settings", "Настройки системы", ("admin",), "настро почта smtp нейрос интегр ключ папка",
     "Здесь почта, нейросеть, интеграции с внешними системами и папка для загрузки заявок."),
    ("/portal", "Мои обращения", ("user",), "обращ жалоб подать написа заявл статус ответ",
     "Здесь вы подаёте обращение и следите, что с ним происходит."),
    ("/profile", "Профиль", ("worker", "user") + ADMINS, "профил пароль имя почта аккаун тема оформл",
     "Здесь ваши данные и смена пароля."),
)

CHIPS = {
    "worker": ["Что у меня сегодня?", "Когда ближайший выезд?", "Какие сроки горят?", "Когда выходные?"],
    "administrator": ["Что требует внимания?", "Кто перегружен?", "Сколько заявок на рассмотрении?", "Есть ли аварии?"],
    "admin": ["Что требует внимания?", "Кто перегружен?", "Сколько заявок на рассмотрении?", "Где настройки почты?"],
    "user": ["Как подать обращение?", "Что с моими обращениями?", "Где сменить пароль?"],
}


# «Как сделать»: (роли, слова предмета, слова действия, ответ, куда вести). Нужны и предмет, и действие (или «как», «где»).
HOW = "как где куда каким можно нужно хочу надо"
HOWTO = (
    (ADMINS, "excel эксел файл json таблиц", "загруз импорт добав залить " + HOW,
     "Заявки из файла загружаются во вкладке «На рассмотрении» кнопкой «Загрузить заявки из файла». Подойдёт Excel или JSON: "
     "система покажет, какую колонку чем считает, и даст поправить. Повторная загрузка того же файла заявки не дублирует.",
     ("/tasks/review", "Открыть «На рассмотрении»")),
    (ADMINS, "больничн отсутств отпуск заболел болеет", "отмет постав оформ указ " + HOW,
     "Откройте «Нагрузку», найдите инспектора и нажмите «Отметить отсутствие»: вид (больничный или уважительная причина), срок и "
     "причина. Новые заявки на это время пойдут другим, назначенные на эти дни выезды отменятся, старые заявки останутся за ним.",
     ("/tasks/load", "Открыть «Нагрузку»")),
    (ADMINS, "заявк", "передат переброс перекин переназнач забрат",
     "Заявки передаются в «Нагрузке»: откройте заявки инспектора, отметьте нужные и выберите, кому передать. Там же кнопка "
     "«Выровнять нагрузку» — система сама предложит, что перебросить.", ("/tasks/load", "Открыть «Нагрузку»")),
    (ADMINS, "письм", "отправ послат разосл " + HOW,
     "Подготовленные письма отправляет главный админ: вкладка «На рассмотрении», внизу блок «Письма» → «Отправить подготовленные "
     "письма». Текст для ручной отправки — в карточке заявки, блок «Шаблон сообщения».", ("/tasks/review", "Открыть «На рассмотрении»")),
    (ADMINS, "ответ", "отмет внести записат",
     "Ответ муниципалитета или управляющей компании отмечается во вкладке «На рассмотрении»: кнопка «Отметить ответ» у заявки. "
     "«Решено» закрывает заявку, «не решено» сразу передаёт её инспектору.", ("/tasks/review", "Открыть «На рассмотрении»")),
    (("worker",), "выезд дат визит", "перенес перенос сдвин измен поменя отмени",
     "Откройте заявку в «Моих заявках» и нажмите «Перенести». Дату можно менять не позже чем за два дня до выезда. Если уже "
     "поздно — нажмите «Не успеваю» и напишите причину: администратор передаст заявку другому.", ("/tasks/my", "Открыть мои заявки")),
    (("worker",), "заявк выезд", "взять принять начать назнач",
     "Откройте новую заявку и нажмите «Взять в работу» — система спросит дату выезда. В один день помещается не больше трёх выездов.",
     ("/tasks/my", "Открыть мои заявки")),
    (("worker",), "итог решен результат фото файл предписан закрыт", "отмет прилож добав загруз закрыт " + HOW,
     "После выезда откройте заявку и отметьте итог: «Решено» или «Не решено» с пояснением. К «Не решено» можно приложить фото или "
     "документ предписания и назначить повторный выезд.", ("/tasks/my", "Открыть мои заявки")),
    (("worker",), "успева", "",
     "Если не успеваете по заявке — откройте её и нажмите «Не успеваю», напишите причину. Администратор увидит это и решит, "
     "кому передать.", ("/tasks/my", "Открыть мои заявки")),
)


def howto(q: set[str], role: str) -> dict | None:
    for roles, subject, action, answer, to in HOWTO:
        if role in roles and has(q, subject) and (not action or has(q, action)):
            return {"text": [answer], "links": [link(*to)]}
    return None


# ------------------------------------------------------------------ слова
def norm(s: str) -> str:
    return re.sub(r"[^a-zа-я0-9 ]+", " ", str(s or "").lower().replace("ё", "е")).strip()


def stems(s: str) -> set[str]:
    """Слова вопроса. Сравниваются с ключами по началу слова: ключ «перегр» ловит «перегружен», «перегрузка»."""
    return {w for w in norm(s).split() if len(w) >= 2}


def _hit(q: set[str], key: str) -> bool:
    return key in q if len(key) < 3 else any(w.startswith(key) for w in q)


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


def days_off(today: date) -> dict:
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
    return {"text": out, "links": [link("/tasks/load", "Нагрузка"), link("/", "Приоритеты проверок"), link("/orgs", "Рейтинг компаний")]}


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


# ------------------------------------------------------------------ разбор вопроса
def ask(con, role: str, user_id: int, today: date, question: str, path: str = "") -> dict:
    q = stems(question)
    chips = CHIPS.get(role, CHIPS["user"])
    here = section_of(path, role)

    def done(res: dict, more: list[str] | None = None) -> dict:
        return {"text": res["text"], "links": res.get("links", []), "chips": [c for c in (more or chips) if norm(c) != norm(question)][:4]}

    if not q or has(q, "привет здравств добрый помощь помоги умеешь можешь"):
        hello = ["Я помощник «Домового». Спросите своими словами — отвечу цифрами из системы и открою нужный раздел."]
        if here:
            hello.append(f"Вы сейчас в разделе «{here[1]}». {here[4]}")
        return done({"text": hello, "links": []})
    if has(q, "здесь тут этой этот страниц") and has(q, "что как зачем делать") and here and True:
        return done({"text": [f"Это раздел «{here[1]}». {here[4]}"], "links": []})
    if has(q, "выходн праздн нерабо отдых"):
        return done(days_off(today))

    how = howto(q, role)
    if how:
        return done(how)
    if has(q, HOW) and not has(q, "сколько кто когда какие есть"):          # «где…», «как…» — человек ищет раздел, а не цифры
        found = find_sections(q, role)
        if found:
            return done({"text": [f"Это в разделе «{found[0][1]}». {found[0][4]}"], "links": [link(x[0], x[1]) for x in found]})

    if role == "worker":
        if has(q, "срок сроки горит горят проср опазд успева дедла"):
            return done(inspector_deadlines(con, user_id, today))
        if has(q, "выезд ехать ближа завтра календ распис когда недел"):
            return done(inspector_next_visit(con, user_id, today))
        if has(q, "сегод сейчас дела делать задач заявк работ план начать"):
            return done(inspector_today(con, user_id, today))
    elif role in ADMINS:
        if has(q, "авари прорыв отключ сети сетев"):
            return done(admin_accidents(con, today))
        if has(q, "нагруз перегр загруж свобод отсутств больничн инспектор"):
            return done(admin_load(con, today))
        if has(q, "вниман срочн горит горят сигнал пробле важно сегод начать делать проср"):
            return done(admin_attention(con, today))
        if has(q, "статист цифр итог сводк отчет закрыл недел") and not has(q, "рассм"):
            return done(admin_stats(con, today))
        if has(q, "рассм новые ждут очеред сколько заявк"):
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
    if role == "user":
        return done({"text": ["Если вы описываете проблему в доме — подайте обращение: его рассмотрят и ответят.", *CITIZEN_HOW["text"][:1]],
                     "links": CITIZEN_HOW["links"]})
    return done({"text": ["Не понял вопрос. Я знаю про заявки, сроки, выезды, нагрузку и разделы сайта — попробуйте одну из подсказок ниже "
                          "или назовите, что ищете, одним-двумя словами."], "links": []})
