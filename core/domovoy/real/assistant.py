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


# «Как сделать»: (роли, слова предмета, слова действия, ответ, куда вести). Нужны и предмет, и действие (или «как», «где»).
HOW = "как где куда каким можно нужно хочу надо"
HOWTO = (
    (ADMINS, "excel эксел файл json таблиц", "загруз импорт добав залить " + HOW,
     "Заявки из файла загружаются во вкладке «На рассмотрении» кнопкой «Загрузить заявки из файла». Подойдёт Excel или JSON: "
     "система покажет, какую колонку чем считает, и даст поправить. Повторная загрузка того же файла заявки не дублирует.",
     ("/tasks/review", "Открыть «На рассмотрении»")),
    (ADMINS, "больничн отпуск заболел болеет", "",
     "Откройте «Нагрузку», найдите инспектора и нажмите «Отметить отсутствие»: вид (больничный или уважительная причина), срок и "
     "причина. Новые заявки на это время пойдут другим, назначенные на эти дни выезды отменятся, старые заявки останутся за ним.",
     ("/tasks/load", "Открыть «Нагрузку»")),
    (("admin",), "инспектор сотрудник пользовател учетн аккаунт человек", "создат добав завест зарегистр нового новый",
     "Откройте «Пользователи и почта» → «Создать пользователя»: почта, имя и роль (инспектор, администратор). Пароль человек "
     "получит письмом. Районы инспектору закрепляются потом во вкладке «Районы».", ("/admin", "Открыть «Пользователей»")),
    (("administrator",), "инспектор сотрудник пользовател учетн аккаунт", "создат добав завест зарегистр нового новый",
     "Учётные записи создаёт главный админ — попросите его. Вы можете закрепить за инспектором районы во вкладке «Районы».",
     ("/tasks/districts", "Открыть «Районы»")),
    (ADMINS, "ушла перешла попала передал досталась распредел", "почему зачем как кому",
     "Заявка уходит инспектору сама в трёх случаях: за три рабочих дня не пришёл ответ; муниципалитет или управляющая компания "
     "ответили «не решено»; это авария или угроза людям. Кому именно — решает система: по закреплённому району, затем по "
     "нагрузке, чтобы работа у всех была ровной. Почему заявка у конкретного человека — написано в её истории.",
     ("/tasks/load", "Открыть «Нагрузку»")),
    (ADMINS, "пос гис онф сэд госуслуг интеграц", "",
     "Внешние системы (ПОС, ГИС ЖКХ, ОНФ, СЭД «Дело») подключает главный админ: «Настройки системы» → «Интеграции». Там "
     "включают источник и выпускают для него ключ; описание полей для подключения — там же.", ("/settings/integrations", "Открыть «Интеграции»")),
    (ADMINS, "заяв", "передат переброс перекин переназнач забрат",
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
    (("worker",), "заяв выезд", "взять принять начать назнач",
     "Откройте новую заявку и нажмите «Взять в работу» — система спросит дату выезда. В один день помещается не больше трёх выездов.",
     ("/tasks/my", "Открыть мои заявки")),
    (("worker",), "итог решен результат фото файл предписан закрыт", "отмет прилож добав загруз закрыт " + HOW,
     "После выезда откройте заявку и отметьте итог: «Решено» или «Не решено» с пояснением. К «Не решено» можно приложить фото или "
     "документ предписания и назначить повторный выезд.", ("/tasks/my", "Открыть мои заявки")),
    (("worker",), "заболел заболела болею больничн температур плохо", "",
     "Сообщите администратору — он отметит больничный со сроком. Новые заявки на это время пойдут другим инспекторам, выезды, "
     "назначенные на эти дни, отменятся, а ваши старые заявки останутся за вами. Срочное можно передать кнопкой «Не успеваю» в заявке.",
     ("/tasks/my", "Открыть мои заявки")),
    (("user",), "ответят ответ ждать долго срок рассмотр", "когда сколько как",
     "Срок зависит от проблемы: сначала обращение уходит управляющей компании и муниципалитету, а если они не решат — к инспектору. "
     "Аварии и угрозы людям берутся в работу сразу. Что происходит с вашим обращением, видно в «Моих обращениях»; о каждом "
     "изменении придёт письмо.", ("/portal", "Открыть мои обращения")),
    (("worker",), "успева", "",
     "Если не успеваете по заявке — откройте её и нажмите «Не успеваю», напишите причину. Администратор увидит это и решит, "
     "кому передать.", ("/tasks/my", "Открыть мои заявки")),
)


# Слова системы: что они значат. (роли, ключи, объяснение, куда вести)
STAFF = ("worker",) + ADMINS
TERMS = (
    (STAFF, "неизвестн", "«Неизвестно» — день выезда прошёл, а итог не отмечен: система не знает, состоялся ли выезд. Инспектору нужно "
     "открыть заявку и отметить «Решено» или «Не решено»; администратор видит такие заявки в сигналах «Нагрузки»."),
    (ADMINS, "рассмотрен", "«На рассмотрении» — новая заявка, по которой ждём ответ муниципалитета и управляющей компании. Три рабочих "
     "дня без ответа или ответ «не решено» — и заявка сама уходит инспектору."),
    (ADMINS, "теме", "«Не по теме» — обращение не про жилой дом и не по части жилищного надзора (дороги, остановки, уличный свет). "
     "Такую заявку перенаправляют в нужное ведомство, заявителю уходит уведомление."),
    (STAFF, "повторн", "«Повторное обращение» — житель пишет снова по дому и теме, по которым заявку недавно закрыли: значит, проблема "
     "не решена. «Повторный выезд» — другое: инспектор отметил «Не решено» и назначил следующий выезд по той же заявке."),
    (STAFF, "серьезност серьезн", "Серьёзность — от 1 до 5: 5 — авария, 4 — угроза людям, 3 — серьёзно, 2 — обычная, 1 — мелочь. "
     "Её ставит система по словам обращения; аварии и угрозы людям идут в работу первыми, выше любого срока."),
    (STAFF, "объем балл единиц", "Объём работы — условные единицы: сколько сил требует заявка (бумажный ответ — мало, обследование дома — "
     "много). По ним считается нагрузка: норма инспектора — столько единиц в день, а не столько заявок."),
    (STAFF, "закреплен", "«Закреплена» — выезд по заявке уже назначен на ближайшие дни, поэтому система не перебрасывает её другому "
     "инспектору при выравнивании нагрузки."),
    (STAFF, "горит горят", "«Срок горит» — до срока по заявке осталось семь дней или меньше. «Срок прошёл» — заявка просрочена."),
    (ADMINS, "приоритет риск", "Приоритет дома — оценка риска: чем чаще и серьёзнее жители дома жалуются и чем хуже отвечает его управляющая "
     "компания, тем выше дом в очереди проверок. Рядом с каждым домом написано, из чего сложилась оценка."),
)


def glossary(q: set[str], role: str) -> dict | None:
    if not (has(q, "значит означа такое зачем") or (has(q, "что") and has(q, "это"))):
        return None
    for roles, keys, answer in TERMS:
        if role in roles and has(q, keys):
            return {"text": [answer], "links": []}
    return None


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
    return {"text": out, "links": [link("/tasks/load", "Нагрузка"), link("/", "Приоритеты проверок"), link("/orgs", "Рейтинг компаний")]}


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
    m = re.search(r"(?:заявк\w*|номер\w*|№|#)\s*(?:№|#|номер)?\s*(\d{1,7})\b", question.lower()) or re.fullmatch(r"\s*№?\s*(\d{1,7})\s*\??\s*", question)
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
        return {"text": [f"По теме «{name}» у вас открыто {tasks_word(at_work)}."], "links": [link("/tasks/my", "Открыть мои заявки")]}
    urgent = int(con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE group_code = :g AND severity >= 4 AND status IN "
                                  "('review', 'assigned', 'in_work', 'unknown')"), {"g": group}).scalar() or 0)
    out = [f"Тема «{name}»: на рассмотрении — {int(c.get('review', 0))}, у инспекторов — {at_work}"
           + (f", из них серьёзных — {urgent}." if urgent else ".")]
    out.append("Где по этой теме пишут чаще обычного — в «Новых темах»; сами обращения — в «Обращениях».")
    return {"text": out, "links": [link("/tasks/review", "На рассмотрении"), link("/topics", "Новые темы"), link("/appeals", "Обращения")]}


def group_of(topic: str | None) -> str:
    return T.rules()["demo_groups"].get(topic or "", "other")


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


# ------------------------------------------------------------------ разбор вопроса
def ask(con, role: str, user_id: int, today: date, question: str, path: str = "", topic_of=None, ai=None) -> dict:
    """topic_of(текст) → код темы по словарю. ai — помощь нейросети, если она подключена:
    ai.match(текст, [{key, text}]) → (key, уверенность) | None; ai.topic(текст) → (код темы, уверенность) | None."""
    q = stems(question)
    chips = CHIPS.get(role, CHIPS["user"])
    here = section_of(path, role)

    def done(res: dict, more: list[str] | None = None) -> dict:
        return {"text": res["text"], "links": res.get("links", []), "chips": [c for c in (more or chips) if norm(c) != norm(question)][:4]}

    words = set(norm(question).split())
    term = glossary(q, role)
    if term:
        return done(term)
    if "ты" in words and (words & {"кто", "что"} and len(words) <= 4 or has(q, "нейросет робот бот человек живой")):
        return done({"text": ["Я помощник «Домового» — программа, не человек и не нейросеть. Я не сочиняю ответы, а беру цифры из системы "
                              "и подсказываю, где что находится. Менять ничего не могу — только показываю."], "links": []})
    if has(q, "удали удалит сотри стереть отклони закрой назначь передай создай отправь измени поменяй сделай") and not has(q, HOW + " тему пароль"):
        found = find_sections(q, role)
        return done({"text": ["Я ничего не меняю в системе — только подсказываю. Действие делаете вы сами"
                              + (f": это в разделе «{found[0][1]}»." if found else ".")], "links": [link(x[0], x[1]) for x in found[:2]]})
    if has(q, "спасибо благодар спс") and len(q) <= 4:
        return done({"text": ["Пожалуйста. Если что — я здесь."], "links": []})
    if words & {"пока", "до свидания", "свидания", "досвидания"} and len(q) <= 3:
        return done({"text": ["До встречи."], "links": []})
    if len(q) <= 4 and (norm(question) in ("как дела", "как ты", "как жизнь", "как оно", "что нового", "как дела у тебя") or has(q, "дела") and has(q, "как")):
        return done({"text": ["Работаю. По делу могу сказать больше — спросите, например, про одну из подсказок ниже."], "links": []})
    if role != "user":
        res = task_by_number(con, role, user_id, today, question)
        if res:
            return done(res)
    if not q or has(q, "привет здравств добрый помощь помоги умеешь можешь"):
        hello = ["Я помощник «Домового». Спросите своими словами — отвечу цифрами из системы и открою нужный раздел."]
        if here:
            hello.append(f"Вы сейчас в разделе «{here[1]}». {here[4]}")
        return done({"text": hello, "links": []})
    if has(q, "здесь тут этой этот страниц") and has(q, "что как зачем делать") and here and True:
        return done({"text": [f"Это раздел «{here[1]}». {here[4]}"], "links": []})
    if has(q, "выходн праздн нерабо отдых работаем рабочий"):
        return done(days_off(today, day_asked(q, today)))

    how = howto(q, role)
    if how:
        return done(how)
    if has(q, HOW) and not has(q, "сколько кто когда какие есть"):          # «где…», «как…» — человек ищет раздел, а не цифры
        found = find_sections(q, role)
        if found:
            return done({"text": [f"Это в разделе «{found[0][1]}». {found[0][4]}"], "links": [link(x[0], x[1]) for x in found]})

    if role == "worker":
        if has(q, "отпуск"):
            return done({"text": ["Отпуска система не ведёт. Отсутствие (больничный или уважительная причина) отмечает администратор — "
                                  "скажите ему заранее: новые заявки на это время пойдут другим, выезды на эти дни отменятся."], "links": []})
        asked = day_asked(q, today)
        if asked:
            return done(inspector_day(con, user_id, today, asked))
        if has(q, "срок сроки горит горят проср опазд успева дедла"):
            return done(inspector_deadlines(con, user_id, today))
        if has(q, "выезд ехать ближа завтра календ распис когда недел"):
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
    # вопрос про одну тему проблемы: сначала словарь, он быстрее и бесплатен
    if topic_of and len(q) >= 2:
        res = topic_answer(con, role, user_id, group_of(topic_of(question)))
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
        return done({"text": ["С этим я помочь не могу. Если у вас проблема в доме — подайте обращение: его рассмотрят и ответят.",
                              *CITIZEN_HOW["text"][:1]],
                     "links": CITIZEN_HOW["links"]})
    know = {"worker": "ваши заявки, выезды, сроки и выходные", "user": "как подать обращение и что с вашими обращениями"}.get(
        role, "заявки, нагрузку инспекторов, аварии, сводку и разделы сайта")
    return done({"text": [f"Этого я не знаю. Я умею отвечать про {know}. Попробуйте подсказку ниже или назовите, что ищете, "
                          "одним-двумя словами — номер заявки или адрес тоже подойдут."], "links": []})
