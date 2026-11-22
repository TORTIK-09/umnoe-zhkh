"""Сборка текста обращения из независимых частей, стили письма и шум."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from domovoy.sim import phrases as P
from domovoy.sim.city import Rand


@dataclass
class RenderedText:
    text: str
    address_text: str
    heldout: bool
    typos: bool = False
    core: str = ""
    has_number: bool = True
    old_street: bool = False


@dataclass
class TextEnv:
    heldout_from: datetime
    street_type: dict = field(default_factory=dict)   # улица -> «ул.» / «пр-т» / …
    old_names: dict = field(default_factory=dict)     # улица -> старое название


# вероятности частей по стилям
STYLE = {
    "official": dict(greet=.70, intro=.60, dur=.60, place=.50, scope=.30, detail=.25, vuln=.10, blame=.25,
                     emo=.05, demand=.90, esc=.10, sign=.50, life=.0, typo=.05),
    "emotional": dict(greet=.35, intro=.10, dur=.65, place=.35, scope=.35, detail=.40, vuln=.25, blame=.50,
                      emo=.85, demand=.50, esc=.25, sign=.10, life=.10, typo=.22),
    "verbose": dict(greet=.80, intro=.40, dur=.75, place=.60, scope=.45, detail=.50, vuln=.35, blame=.50,
                    emo=.50, demand=.75, esc=.22, sign=.50, life=.85, typo=.15),
    "terse": dict(greet=.04, intro=.0, dur=.50, place=.35, scope=.08, detail=.06, vuln=.03, blame=.06,
                  emo=.04, demand=.12, esc=.02, sign=.0, life=.0, typo=.18),
    "slang": dict(greet=.30, intro=.20, dur=.55, place=.25, scope=.30, detail=.25, vuln=.10, blame=.40,
                  emo=.60, demand=.30, esc=.10, sign=.0, life=.03, typo=.40),
    "caps": dict(greet=.20, intro=.05, dur=.60, place=.30, scope=.30, detail=.35, vuln=.20, blame=.45,
                 emo=.80, demand=.50, esc=.25, sign=.05, life=.05, typo=.30),
    "sloppy": dict(greet=.30, intro=.15, dur=.60, place=.40, scope=.30, detail=.30, vuln=.18, blame=.35,
                   emo=.40, demand=.50, esc=.12, sign=.10, life=.20, typo=.85),
}
REGISTER = {"official": "off", "emotional": "col", "verbose": "col", "terse": "col", "slang": "sl", "caps": "col",
            "sloppy": "col"}

_KEY_ROWS = ("йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю")
_NEAR: dict[str, str] = {}
for _row in _KEY_ROWS:
    for _i, _ch in enumerate(_row):
        _NEAR[_ch] = (_row[_i - 1] if _i else "") + (_row[_i + 1] if _i + 1 < len(_row) else "")
_WORD = re.compile(r"[а-яё]{4,}", re.IGNORECASE)
_MISSPELL = [(re.compile(rf"(?<![а-яё]){re.escape(a)}(?![а-яё])", re.IGNORECASE), b) for a, b in P.MISSPELL]
_SLANG = [(re.compile(rf"(?<![а-яё-]){re.escape(a)}(?![а-яё-])"), b) for a, b in P.SLANG_SUBST]


_TIME_WORDS = ("вчера", "год", "месяц", "недел", " лет", "ноч", "вечер", "утр", "дожд", "зимой", "снег",
               "минут", "час", "день", "дня", "ливень", "после ")


def _pick(pool: dict, reg: str, R: Rand) -> str:
    """Формулировка нужного регистра; разговорный стиль иногда берёт соседний регистр."""
    if reg == "sl" and R.chance(0.35):
        reg = "col"
    elif reg == "col" and "off" in pool and R.chance(0.12):
        reg = "off"
    if reg not in pool:
        reg = "col"
    return R.choice(pool[reg])


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _plural_days(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "день"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "дня"
    return "дней"


def duration_phrase(days: int, event_date, R: Rand) -> str:
    if days <= 0:
        return R.choice(["с утра", "сегодня", "с сегодняшнего утра", "с ночи", "уже несколько часов", "с обеда"])
    if days == 1:
        return R.choice(["со вчерашнего дня", "второй день", "со вчерашнего вечера", "уже сутки", "вторые сутки"])
    if days == 2:
        return R.choice(["третий день", "уже третий день", "третьи сутки", P.WEEKDAY_FROM[event_date.weekday()]])
    if days <= 6:
        return R.choice([f"{P.ORD_DAY[days + 1]} день", f"уже {days + 1} {_plural_days(days + 1)}",
                         P.WEEKDAY_FROM[event_date.weekday()], f"{P.ORD_DAY[days + 1]} день подряд"])
    month = P.MONTH_GEN[event_date.month - 1]
    if days <= 10:
        return R.choice(["уже неделю", "больше недели", "целую неделю", "с прошлой недели",
                         f"с {event_date.day} {month}"])
    if days <= 17:
        return R.choice(["вторую неделю", "уже две недели", "почти две недели", f"с {event_date.day} {month}"])
    if days <= 25:
        return R.choice(["третью неделю", "уже три недели", f"с {event_date.day} {month}"])
    if days <= 45:
        return R.choice(["уже месяц", "больше месяца", "целый месяц", "уже пятую неделю"])
    if days <= 75:
        return R.choice(["второй месяц", "уже два месяца", "почти два месяца"])
    if days <= 150:
        return R.choice(["уже несколько месяцев", "третий месяц", "не первый месяц"])
    return R.choice(["уже полгода", "больше полугода", "много месяцев"])


def duration_short(days: int, event_date, R: Rand) -> str:
    if days <= 0:
        return R.choice(["с утра", "с ночи", "сегодня", "", ""])
    if days == 1:
        return R.choice(["со вчера", "2-й день", "вторые сутки", "со вчерашнего дня"])
    if days <= 6:
        return R.choice([f"{days + 1}-й день", f"{days + 1} сут.", P.WEEKDAY_SHORT[event_date.weekday()],
                         f"{days + 1} дн."])
    if days <= 30:
        return R.choice(["неделю" if days <= 10 else f"{days} дн.", f"с {event_date.day:02d}.{event_date.month:02d}",
                         "давно"])
    return R.choice(["больше месяца", f"с {event_date.day:02d}.{event_date.month:02d}", "давно"])


def explicit_date(event_date, R: Rand) -> str:
    month = P.MONTH_GEN[event_date.month - 1]
    return R.choice([f"с {event_date.day} {month}", f"ещё с {event_date.day} {month}",
                     f"с {event_date.day:02d}.{event_date.month:02d}",
                     f"начиная с {event_date.day} {month}"])


def _floor(apartment: int, floors: int) -> int:
    return ((apartment - 1) % (floors * 4)) // 4 + 1


def place_phrase(raw, house, R: Rand) -> str:
    e, f, apt = raw.entrance, _floor(raw.apartment, house.floors), raw.apartment
    scope = raw.scope
    if scope == "house":
        return R.choice([f"Подъезд {e}", f"Я из {e} подъезда", f"{e}-й подъезд", f"Пишу из квартиры {apt}"])
    if scope == "entrance":
        forms = [f"Это {e} подъезд", f"Подъезд {e}", f"{e}-й подъезд", f"В {e} подъезде", f"Подъезд №{e}",
                 f"{e} подъезд, {f} этаж", f"Подъезд {e}, этаж {f}"]
        if e in P.ORD_PREP:
            forms.append(f"{'Во' if e == 2 else 'В'} {P.ORD_PREP[e]} подъезде")
        return R.choice(forms)
    forms = [f"Квартира {apt}", f"Кв. {apt}", f"Живу на {f} этаже", f"{e} подъезд, {f} этаж", f"Это {f} этаж",
             f"Квартира {apt}, {f} этаж", f"Подъезд {e}, квартира {apt}", f"Кв. {apt}, {e} подъезд"]
    if f in P.ORD_PREP:
        forms.append(f"Мы на {P.ORD_PREP[f]} этаже")
    return R.choice(forms)


# ---------------------------------------------------------------------- адрес
def _street_typo(name: str, R: Rand) -> str:
    if len(name) < 5:
        return name
    i = R.randint(1, len(name) - 2)
    x = R.u()
    if x < 0.3:
        return name[:i] + name[i + 1:]
    if x < 0.55:
        return name[:i] + name[i + 1] + name[i] + name[i + 2:]
    if x < 0.8:
        swap = {"а": "о", "о": "а", "е": "и", "и": "е", "ё": "е"}
        for j in range(i, len(name)):
            if name[j] in swap:
                return name[:j] + swap[name[j]] + name[j + 1:]
        return name[:i] + name[i] + name[i:]
    return name[:i] + name[i] + name[i:]


_STREET_FORMS = {
    "ул.": (("ул. {s}", "улица {s}", "ул {s}", "{s}", "{s} ул."), (0.38, 0.12, 0.10, 0.36, 0.04)),
    "пр-т": (("пр-т {s}", "проспект {s}", "пр. {s}", "{s}", "пр {s}"), (0.30, 0.20, 0.12, 0.33, 0.05)),
    "пер.": (("пер. {s}", "переулок {s}", "{s} пер.", "{s}", "пер {s}"), (0.35, 0.20, 0.12, 0.28, 0.05)),
    "б-р": (("б-р {s}", "бульвар {s}", "{s} бульвар", "{s}", "бул. {s}"), (0.30, 0.25, 0.10, 0.28, 0.07)),
}
_P_NO_NUMBER = {"portal": 0.03, "dispatch": 0.025, "email": 0.05, "social": 0.0}
_P_APT = {"portal": 0.22, "dispatch": 0.12, "email": 0.60, "social": 0.08}


def address_variant(house, apartment: int, channel: str, R: Rand, env: TextEnv, clean: bool = False):
    """Вариант записи адреса -> (строка, есть ли номер дома, использовано ли старое название)."""
    if clean:
        return house.address, True, False
    name = house.street
    old = False
    if name in env.old_names and R.chance(0.30):
        name, old = env.old_names[name], True
    if R.chance(0.06 if channel == "social" else 0.04):
        name = _street_typo(name, R)
    forms, weights = _STREET_FORMS.get(env.street_type.get(house.street, "ул."), _STREET_FORMS["ул."])
    street = R.weighted(forms, weights).format(s=name)
    n, k = house.number, house.korpus
    if R.chance(_P_NO_NUMBER.get(channel, 0.03)):
        out, has_number = street, False
    else:
        has_number = True
        bare = False
        if not k:
            x = R.u()
            if x < 0.30:
                hp = f"д. {n}"
            elif x < 0.50:
                hp = f"д.{n}"
            elif x < 0.65:
                hp = f"дом {n}"
            elif x < 0.95 or n > 20:
                hp, bare = f"{n}", True
            elif x < 0.985:
                hp = f"д {n}"
            else:
                hp = f"{P.ORD_NOM[n]} дом"
        else:
            x = R.u()
            if x < 0.18:
                hp = f"д. {n}, к. {k}"
            elif x < 0.33:
                hp = f"д.{n} к.{k}"
            elif x < 0.53:
                hp = f"{n}/{k}"
            elif x < 0.68:
                hp = f"{n}к{k}"
            elif x < 0.73:
                hp = f"{n} к{k}"
            elif x < 0.83:
                hp = f"дом {n} корпус {k}"
            elif x < 0.91:
                hp = f"д. {n} корп. {k}"
            elif x < 0.96 or n > 20:
                hp = f"{n}, корпус {k}"
            else:
                hp = f"{P.ORD_NOM[n]} дом, {k} корпус"
        sep = ", " if R.chance(0.6 if hp[0] in "дп" else 0.25) else " "
        out = f"{street}{sep}{hp}"
        if R.chance(_P_APT.get(channel, 0.2)):
            x = R.u()
            if bare and x < 0.12:
                out += f"-{apartment}"
            elif x < 0.5:
                out += f", кв. {apartment}"
            elif x < 0.7:
                out += f" кв {apartment}"
            elif x < 0.85:
                out += f", кв.{apartment}"
            else:
                out += f", квартира {apartment}"
    if channel in ("portal", "email") and R.chance(0.08):
        out = R.choice(["г. Новоречинск, ", "Новоречинск, ", "г.Новоречинск "]) + out
    if R.chance(0.55 if channel == "social" else 0.15):
        out = out.lower()
    return out, has_number, old


# ------------------------------------------------------------------------ шум
def _typo_once(text: str, R: Rand) -> str:
    words = list(_WORD.finditer(text))
    if not words:
        return text
    x = R.u()
    if x < 0.10 and " " in text:                       # слитное написание
        spaces = [i for i, ch in enumerate(text) if ch == " "]
        i = R.choice(spaces)
        return text[:i] + text[i + 1:]
    m = R.choice(words)
    i = R.randint(m.start() + 1, m.end() - 2)
    ch = text[i]
    if x < 0.40:                                        # соседняя клавиша
        near = _NEAR.get(ch.lower())
        if near:
            return text[:i] + R.choice(near) + text[i + 1:]
        return text[:i] + text[i + 1:]
    if x < 0.62:                                        # пропуск буквы
        return text[:i] + text[i + 1:]
    if x < 0.78:                                        # удвоение
        return text[:i] + ch + text[i:]
    return text[:i] + text[i + 1] + ch + text[i + 2:]   # перестановка


def add_typos(text: str, R: Rand, heavy: bool) -> tuple[str, bool]:
    changed = False
    if heavy:
        for rx, repl in _MISSPELL:
            if R.chance(0.45):
                new = rx.sub(repl, text, count=1)
                if new != text:
                    text, changed = new, True
    n = 1 + (len(text) // 70 if heavy else int(R.chance(0.3)))
    for _ in range(min(n, 6)):
        new = _typo_once(text, R)
        if new != text:
            text, changed = new, True
    return text, changed


def _abbreviate(text: str, R: Rand, p: float) -> str:
    for a, b in P.ABBREV:
        if a in text and R.chance(p):
            text = text.replace(a, b)
    return text


def _slangify(text: str, R: Rand) -> str:
    text = text.lower()
    for rx, repl in _SLANG:
        if R.chance(0.5):
            text = rx.sub(repl, text)
    if R.chance(0.5):
        text = text.replace(",", "")
    return text


# -------------------------------------------------------------------- сборка
def _join(sents: list[str], style: str, R: Rand) -> str:
    out = []
    loose = style in ("slang", "terse")
    for s in sents:
        s = s.strip()
        if not s:
            continue
        if out and out[-1].endswith(",") and s[1:2].islower():
            s = s[0].lower() + s[1:]
        if s[-1] in ".!?:,":
            end = ""
        elif style in ("emotional", "caps"):
            end = R.weighted([".", "!", "!!!", "..."], [0.60, 0.28, 0.07, 0.05])
        elif loose:
            end = R.weighted(["", ".", ",", "!"], [0.35, 0.40, 0.15, 0.10])
        else:
            end = "."
        keep = (loose and R.chance(0.7)) or (out and out[-1].endswith(","))
        out.append((s if keep else _cap(s)) + end)
    text = " ".join(out)
    if loose:
        text = text.rstrip(",")
    return text


def _core(raw, R: Rand, env: TextEnv | None, base: RenderedText | None, terse: bool = False):
    bank = P.DESCRIPTIONS[(raw.topic, raw.subtopic)]
    if base is not None and base.core and not terse:
        return base.core, base.heldout
    if terse:
        return R.choice(bank.terse), False
    late = env is not None and raw.registered_at >= env.heldout_from
    if late and R.chance(0.5):
        return R.choice(bank.heldout), True
    return R.choice(bank.normal), False


def _short_fio(fio: str) -> str:
    parts = fio.split()
    return f"{parts[0]} {parts[1][0]}.{parts[2][0]}." if len(parts) == 3 else fio


def _resident(raw, person, house, R: Rand, core: str, style: str, days: int) -> list[str]:
    S = STYLE[style]
    reg = REGISTER[style]
    kind = raw.kind
    vf = 0.6 + 0.8 * person.verbosity
    sents: list[str] = []

    def opt(key: str, mult: float = 1.0) -> bool:
        return R.u() < S[key] * vf * mult

    if R.u() < S["greet"]:
        sents.append(_pick(P.GREETING, reg, R) + R.weighted(["", "!", ","], [0.5, 0.4, 0.1]))

    if kind == "thanks":
        sents.append(core)
        if R.chance(0.4):
            sents.append(R.choice(P.THANKS_TAIL))
        if opt("sign"):
            sents.append(R.choice(P.SIGN[:5]).format(fio=person.fio, short=_short_fio(person.fio),
                                                     apt=raw.apartment, ent=raw.entrance, phone=person.phone))
        return sents
    if kind == "question":
        sents.append(core + ("?" if raw.subtopic == "question" else ""))
        if raw.subtopic == "bill" and R.chance(0.5):
            sents.append(R.choice(["Прошу разобраться", "Объясните, откуда такая сумма", "Прошу сделать перерасчёт",
                                   "Кто это считал?", "Платить не буду, пока не объясните"]))
        elif R.chance(0.4):
            sents.append(R.choice(P.QUESTION_TAIL))
        return sents
    if raw.topic == "other":                         # эмоции без конкретики
        sents.append(core)
        for _ in range(R.randint(1, 2)):
            sents.append(_pick(P.EMOTION, reg, R))
        if R.chance(0.3):
            sents.append(_pick(P.BLAME, reg, R))
        if R.chance(0.2):
            sents.append(_pick(P.ESCALATION, reg, R))
        return sents

    # --- главное предложение: описание + срок ---
    dur = ""
    if raw.backdated:
        dur = explicit_date(raw.event_date, R)
    elif raw.ctx == "":                              # нет события — срок называют приблизительно
        if R.chance(0.3):
            dur = R.choice(["уже месяц", "которую неделю", "не первый месяц", "постоянно", "уже полгода",
                            "вторую неделю"])
    elif days >= 0 and R.u() < S["dur"]:
        dur = duration_phrase(days, raw.event_date, R)
    if dur and not raw.backdated and any(w in core for w in _TIME_WORDS):
        dur = ""                                     # в описании уже есть своё «когда»
    tail = ""
    if S["intro"] and R.u() < S["intro"]:
        main = f"{_pick(P.INTRO, reg, R)} {core}"
        if dur and R.chance(0.5):
            main += f" {dur}"
        elif dur and days >= 1:
            tail = R.choice(P.DURATION_TAIL).format(dur=dur)
    elif dur:
        x = R.u()
        if x < 0.42:
            main = f"{dur} {core}"
        elif x < 0.84 or days < 1:
            main = f"{core} {dur}"
        else:
            main, tail = core, R.choice(P.DURATION_TAIL).format(dur=dur)
    else:
        main = core
    sents.append(main)
    if tail:
        sents.append(tail)
    if raw.backdated and R.chance(0.4):
        sents.append(R.choice(P.BACKDATED_NOTE))

    is_neighbors = kind == "neighbors"
    if not is_neighbors and opt("place"):
        sents.append(place_phrase(raw, house, R))

    middle: list[str] = []
    if not is_neighbors and raw.scope in P.SCOPE and opt("scope"):
        middle.append(R.choice(P.SCOPE[raw.scope]))
    if raw.is_return and R.chance(0.8):
        if raw.n_prior >= 2 and R.chance(0.5):
            k = min(raw.n_prior, 5)
            middle.append(R.choice(P.REPEAT_NTH).format(ord=P.ORD_TIMES[k], ordn=P.ORD_NEUT[k]))
        else:
            middle.append(_pick(P.REPEAT, reg, R))
    elif raw.n_prior >= 1 and R.chance(0.45):
        k = min(raw.n_prior, 5)
        middle.append(R.choice(P.REPEAT_NTH).format(ord=P.ORD_TIMES[k], ordn=P.ORD_NEUT[k]))
    elif days > 14 and R.chance(0.12):
        middle.append(R.choice(P.REPEAT_SOFT))
    if raw.subtopic in P.DANGER and opt("detail", 1.6):
        middle.append(R.choice(P.DANGER[raw.subtopic]))
    if not is_neighbors and opt("vuln"):
        middle.append(_pick(P.VULNERABLE, reg, R))
    if not is_neighbors and opt("blame", 1.6 if raw.is_return else 1.0):
        middle.append(_pick(P.BLAME, reg, R))
    if opt("emo"):
        middle.append(_pick(P.EMOTION, reg, R))
    if S["life"] and opt("life"):
        middle.append(R.choice(P.LIFE))
    if raw.ctx == "warranty" and R.chance(0.5):
        middle.append(_pick(P.WARRANTY, reg, R))
    R.shuffle(middle)
    sents.extend(middle)

    if isinstance(raw.extra_topic, str):
        extra = R.choice(P.DESCRIPTIONS[(raw.extra_topic, raw.extra_subtopic)].normal)
        sents.append(f"{R.choice(P.EXTRA_CONNECT)} {extra}")

    if is_neighbors:
        if R.chance(0.6):
            sents.append(R.choice(P.DEMAND_NEIGHBORS))
    elif opt("demand"):
        sents.append(_pick(P.DEMAND, reg, R))
    if opt("esc", 2.0 if (raw.is_return or days > 14) else 1.0):
        sents.append(_pick(P.ESCALATION, reg, R))
    if S["sign"] and opt("sign"):
        sents.append(R.choice(P.SIGN).format(fio=person.fio, short=_short_fio(person.fio), apt=raw.apartment,
                                             ent=raw.entrance, phone=person.phone))
    return sents


def _operator(raw, R: Rand, core: str, terse_core: str, days: int, use_full: bool) -> str:
    apt, e = raw.apartment, raw.entrance
    dur = "" if raw.kind in ("thanks", "question") else (
        f"с {raw.event_date.day:02d}.{raw.event_date.month:02d}" if raw.backdated
        else (duration_short(days, raw.event_date, R) if R.chance(0.6) else ""))
    if use_full:
        text = R.choice(P.OPERATOR_VERBOSE).format(apt=apt, core=core, Core=_cap(core))
        if dur:
            text += f" {dur}" if text[-1] != "." else f" {_cap(dur)}"
    else:
        tc = terse_core
        x = R.u()
        if x < 0.28:
            text = f"кв {apt} {tc}" + (f" {dur}" if dur else "")
        elif x < 0.50:
            text = f"кв.{apt}, {tc}" + (f", {dur}" if dur else "")
        elif x < 0.68:
            text = f"{tc}" + (f" {dur}" if dur else "") + f", кв. {apt}"
        elif x < 0.82 and raw.scope in ("entrance", "house"):
            text = f"{tc}, под. {e}" + (f", {dur}" if dur else "")
        elif x < 0.92:
            text = f"{tc}" + (f" {dur}" if dur else "")
        else:
            text = f"под.{e} кв.{apt} — {tc}" + (f" {dur}" if dur else "")
    notes = []
    if raw.kind in ("problem", "duplicate"):
        if raw.is_return and R.chance(0.7):
            notes.append(R.choice(P.OPERATOR_REPEAT))
        elif raw.n_prior >= 1 and R.chance(0.4):
            notes.append(R.choice(P.OPERATOR_REPEAT))
        if raw.subtopic in P.DANGER and raw.subtopic in ("gas_smell", "sparks", "trapped", "plaster_fall",
                                                          "balcony", "basement_flood") and R.chance(0.3):
            notes.append(R.choice(P.OPERATOR_URGENT))
        if R.chance(0.05):
            notes.append(R.choice(P.OPERATOR_VULN))
        if R.chance(0.08 if raw.is_return else 0.02):
            notes.append(R.choice(P.OPERATOR_ESC))
        if R.chance(0.12 if raw.is_return else 0.02):
            notes.append(R.choice(P.OPERATOR_BLAME))
        if isinstance(raw.extra_topic, str):
            notes.append("также " + R.choice(P.DESCRIPTIONS[(raw.extra_topic, raw.extra_subtopic)].terse))
    for note in notes:
        text += R.choice([", ", ". ", "; "]) + note
    if R.chance(0.45):
        text = _cap(text)
    return text


def render(raw_row, person, house, rng: Rand, env: TextEnv | None = None,
           base: RenderedText | None = None) -> RenderedText:
    """Текст одного обращения. base — уже отрисованное обращение, которое повторяет это (дубль)."""
    raw, R = raw_row, rng
    env = env or TextEnv(heldout_from=datetime.max)
    channel = raw.channel
    days = (raw.registered_at.date() - raw.event_date).days
    operator = channel in ("dispatch", "uk_journal")
    clean = bool(raw.clean)
    typos = False

    if raw.kind == "collective":
        core, heldout = _core(raw, R, env, None)
        dur = "" if any(w in core for w in _TIME_WORDS) else R.choice(
            ["уже месяц", "больше месяца", "уже несколько месяцев", "с прошлого года", "давно"])
        sents = [R.choice(P.COLLECTIVE_OPEN).format(addr=house.address), f"{core} {dur}".strip(),
                 R.choice(P.BLAME["off"]), R.choice(P.COLLECTIVE_DEMAND)]
        if R.chance(0.5):
            sents.append(R.choice(P.COLLECTIVE_ESCALATION))
        sents.append(R.choice(P.COLLECTIVE_CLOSE).format(n=R.randint(12, 60)))
        text = _join(sents, "official", R)
        return RenderedText(text, house.address, heldout, False, core, True, False)

    if operator:
        use_full = R.chance(0.6 if base is not None else 0.28) and not clean
        core, heldout = _core(raw, R, env, base) if use_full else ("", False)
        terse_core, _ = _core(raw, R, env, None, terse=True)
        text = _operator(raw, R, core, terse_core, days, use_full)
        if not use_full:
            core = ""                                # дубль в другом канале подберёт своё описание
        if not clean and R.chance(0.15):
            text, typos = add_typos(text, R, heavy=False)
        addr, has_number, old = ("", True, False)
        if channel == "dispatch":
            addr, has_number, old = address_variant(house, raw.apartment, channel, R, env, clean)
        return RenderedText(text, addr, heldout, typos, core, has_number, old)

    style = "official" if clean else person.style
    if not clean:
        if channel == "social" and style in ("official", "verbose"):
            style = "emotional" if style == "official" else "slang"
        elif channel == "email" and style in ("terse", "slang"):
            style = "official" if style == "terse" else "emotional"
    core, heldout = _core(raw, R, env, base)
    sents = _resident(raw, person, house, R, core, style, days)
    text = _join(sents, style, R)

    if not clean:
        if style in ("terse", "sloppy", "slang") and R.chance(0.5):
            text = _abbreviate(text, R, 0.6)
        if style == "slang":
            text = _slangify(text, R)
            if R.chance(0.3):
                text = text.rstrip(".,!") + R.choice([" )))", " (((", "!!!", " ...", " ???"])
        elif style == "terse" and R.chance(0.6):
            text = text.lower().rstrip(".")
        if person.person_id % 3 != 0:                 # большинство не пишет «ё»
            text = text.replace("ё", "е").replace("Ё", "Е")
        if R.u() < STYLE[style]["typo"]:
            text, typos = add_typos(text, R, heavy=style == "sloppy")

    addr, has_number, old = address_variant(house, raw.apartment, channel, R, env, clean)
    if channel == "email":
        x = R.u()
        if x < 0.88:
            line = R.choice(P.ADDRESS_IN_BODY).format(addr=addr)
            if R.chance(0.5):
                text = f"{text}\n{line}"
            else:
                head, sep, rest = text.partition(". ")
                text = f"{head}{sep}{line}. {rest}" if sep else f"{line}. {text}"
        else:
            addr, has_number, old = "", False, False
    elif channel == "social":
        x = R.u()
        if x < 0.50:
            text = R.choice([f"{text} {addr}", f"{addr}. {text}", f"{addr}: {text}", f"{text}\n{addr}"])
        elif x < 0.70:
            street = env.old_names[house.street] if old else house.street
            addr = R.choice([f"на {street}", f"ул {street}", f"{street}"]).lower()
            text = R.choice([f"{text} ({addr})", f"{addr} — {text}", f"{text} это {addr}"])
            has_number = False
        else:
            addr, has_number, old = "", False, False
        if R.chance(0.18):
            text += " " + " ".join(R.sample(P.SOCIAL_TAGS, R.randint(1, 2)))
        if R.chance(0.08):
            text = f"{R.choice(P.SOCIAL_MENTIONS)} {text}"
    if not clean and style == "caps":
        if R.chance(0.6):
            text = text.upper()
        else:
            parts = text.split(". ")
            parts[0] = parts[0].upper()
            text = ". ".join(parts)
    elif not clean and style == "emotional" and R.chance(0.08):
        words = text.split(" ")
        i = R.randint(0, len(words) - 1)
        words[i] = words[i].upper()
        text = " ".join(words)
    return RenderedText(text, addr, heldout, typos, core, has_number, old)


def email_subject(raw_row, rendered: RenderedText, rng: Rand) -> str:
    """Тема письма: житель пишет её сам, поэтому это не скрытая правда."""
    R = rng
    x = R.u()
    if raw_row.kind == "collective":
        return R.choice(["Коллективная жалоба", "Коллективное обращение жильцов", "Обращение жильцов дома"])
    if raw_row.kind == "thanks" and x < 0.6:
        return R.choice(["Благодарность", "Спасибо", "Спасибо за работу"])
    if x < 0.55:
        return R.choice(P.EMAIL_SUBJECT)
    core = rendered.core or R.choice(P.DESCRIPTIONS[(raw_row.topic, raw_row.subtopic)].normal)
    return _cap(core.split(",")[0])[:60] + R.choice(["", "", "", "!", "!!!"])
