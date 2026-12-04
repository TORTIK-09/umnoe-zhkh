"""Явные результаты работ в ответах. Обещание и отсутствие ответа не доказывают неисполнение."""
import csv
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from ..nlp.normalize import _morph, lemma, lemmas

REFUSAL = re.compile(
    r"\b(?:отказано\b|(?:заявител\w*|собственник\w*|жител\w*|граждан\w*|компани\w*|"
    r'организаци\w*|управляющ\w*|ук|общество)(?:\s+[«"][^»"]{1,90}[»"])?\s+(?:письменно\s+)?отказал(?:ся|ась|ись|а|и)?\b|'
    r"отказал(?:ся|ась|ись)\s+(?:от\b|предоставить|допустить|выполнить|проводить)|"
    r"(?:поступил|получен|получил[аи]?|получили|направлен)\s+(?:письменный\s+|мотивированный\s+)?отказ\b|"
    r"отказ\s+(?:(?:от|со стороны)\s+)?(?:заявителя|собственника|компании|управляющей (?:организации|компании)|ук)\b|"
    r"(?:заявитель\w*\s+отозва\w*\s+(?:жалобу|обращение)|(?:жалоба|обращение)\s+отозван[ао])\b)"
)
ACTION = r"(?:выполнен[аоы]?|устранен[аоы]?|восстановлен[аоы]?|завершен[аоы]?|отремонтирован[аоы]?)"
FAILED = re.compile(rf"\bне\s+(?:были?\s+|была\s+|было\s+)?{ACTION}\b|\bостал(?:ся|ась|ись)\s+неустраненн\w*")
REPAIR = (r"(?:работы|работа|ремонт(?:ные работы)?|уборка|замена|прочистка|промывка|обрезка|"
          r"перерасчет|утечка|освещение|водоснабжение|неисправност\w*|нарушени\w*|протечк\w*|"
          r"дефект\w*|недостатки|проблем\w*|кровл\w*)")
DONE_VERB = rf"(?:{ACTION}|проведен[аоы]?|произведен[аоы]?)"
DONE = re.compile(rf"\b(?:{DONE_VERB}\s+{REPAIR}|{REPAIR}\s+(?:(?:были?|была|было|полностью|оперативно)\s+)?{DONE_VERB})\b")
# Фактическое состояние объекта или завершённое физическое действие.
OBJECT = (r"(?:лифт\w*|труб[ауы]|горк[аиу]|двер[ьи]|доводчик|кровл[яюи]|плитк[ауи]|"
          r"фасад\w*|подъезд\w*|помещени[еяй]|территори[яию]|подвал\w*|проезды|ламп\w*|"
          r"светильник\w*|оборудование|водоснабжение|электроснабжение|отопление|стояк\w*|"
          r"засор\w*|течь|ограждени[ея]|площадк[аиу]|освещение|радиатор\w*)")
PHYSICAL = (r"(?:отремонтирован|восстановлен|заменен|очищен|продезинфицирован|демонтирован|"
            r"прочищен|откачан|откачен|налажен|устранен)[аоы]?")
# Между объектом и результатом в ответах часто стоят адрес или дата.
GAP = r"(?:[ \t]+[\w№«»-]+){0,5}[ \t]+"
EVIDENCE = re.compile(
    r"\b(?:устранены (?:ук|застройщиком)|надписи закрашены|произведено отключение (?:от )?отопления|"
    r"неоднократно производилась механизированная уборка|работы по (?:устранению|ремонту)[^.!?;]{0,100}"
    r"(?:были осуществлены|выполнены)|выполнение (?:указанных |данных )?работ подтверждается фотофиксацией|"
    r"(?:подается|подаются) по нормативу,? надлежащего качества,? что подтверждено вами|"
    r"приведен[аоы]? в нормативное санитарное состояние|"
    r"(?:произведены|выполнены) самостоятельно,? что подтверждается фотофиксацией)\b"
)
DOCUMENT_REFUSED = re.compile(r"\b(?:составить|выдать|предоставить) (?:запрашиваемый )?акт"
                              r"[^.!?;]{0,75}не представляется возможным\b")
PHYSICAL_FAILED = re.compile(rf"\b{OBJECT}(?:\s+так и)?\s+не\s+(?:был[аои]?\s+)?{PHYSICAL}\b")
PHYSICAL_DONE = re.compile(rf"\b(?:{PHYSICAL}{GAP}{OBJECT}|{OBJECT}{GAP}{PHYSICAL})\b")
OPERATING = re.compile(r"\b(?:лифт|лифты|лифтовое оборудование|водоснабжение|отопление|освещение)"
                       r"(?:\s+(?:мкд|дома|снова|уже|вновь))?\s+"
                       r"(?:работа(?:ет|ют)|функциониру(?:ет|ют)) в (?:штатном|нормативном) режиме\b")
FAILURE = re.compile(r"\b(?:работы (?:так и |до сих пор )?не (?:проводились|проведены|производились)|"
                     r"(?:неисправность|протечка|течь|засор|проблема) (?:до сих пор |по-прежнему )?сохраняется|"
                     r"вопрос (?:до настоящего времени|до сих пор) не (?:разрешен|решен)|"
                     r"(?:лифт|освещение|отопление) (?:до сих пор|по-прежнему) не работает)\b")
PARTIAL = re.compile(r"\b(?:частично|оставшаяся часть работ|часть работ (?:будет|предстоит)|"
                     r"остальн\w* работ\w* (?:будут|запланированы))\b")
PENDING_WORK = re.compile(r"\b(?:будет|будут)\s+(?:\w+\s+){0,2}(?:выполнен|отремонтирован|вымыт|устранен|"
                          r"промыт|восстановлен|заменен|демонтирован)[аоы]?\b")
NEGATED_AFTER = re.compile(r"^\s+не\s+был[иоа]?\b")
CONDITIONAL = re.compile(r"\b(?:чтобы|если|в случае|при условии|могут быть|может быть|будут|будет|должн\w*|"
                         r"должен|должно|могут|можно|предстоит|следует|предписано|надлежит|планируется|запланирован\w*|необходимо|требуется)\b")


def signals(text):
    """Ищем признаки в пределах фразы, исключая условные и будущие действия."""
    flags = set()
    if not isinstance(text, str):
        return flags
    body = " ".join(text.lower().replace("ё", "е").split())
    for phrase in re.split(r"[.!?;\n]+", body):
        short = phrase.strip()
        if re.fullmatch(r"(?:статус\s*:\s*)?(?:выполнено|устранено|проблема решена|вопрос решен)", short):
            flags.add("done")
        if re.fullmatch(r"(?:статус\s*:\s*)?отказ", short):
            flags.add("refused")
        for pattern, kind in ((REFUSAL, "refused"), (FAILED, "unfulfilled"), (FAILURE, "unfulfilled"),
                              (PHYSICAL_FAILED, "unfulfilled"),
                              (DONE, "done"), (EVIDENCE, "done"), (PHYSICAL_DONE, "done"), (OPERATING, "done")):
            for match in pattern.finditer(phrase):
                prefix = phrase[:match.start()]
                if kind == "done" and (CONDITIONAL.search(match.group()) or re.search(r"\bне\b", match.group())):
                    continue
                if CONDITIONAL.search(prefix) or re.search(r"\bне\s+(?:был[оаи]?\s+)?$", prefix):
                    continue
                if re.match(r"^\s+(?:будут|будет|в случае|при условии)\b", phrase[match.end():]):
                    continue
                if kind == "done" and NEGATED_AFTER.match(phrase[match.end():]):
                    flags.add("unfulfilled")
                else:
                    flags.add(kind)
    if "done" in flags and (PARTIAL.search(body) or PENDING_WORK.search(body)):
        flags.discard("done")
        flags.add("unknown")
    return flags


def answer_status(text):
    flags = signals(text)
    if "refused" in flags:
        return "refused"
    if len(flags) == 1:
        return flags.pop()
    return "unknown"


# Subjects used for matching a reported result to the resident's issue. Keep objects
# distinct where the same repair or cleaning verb can refer to an adjacent facility.
SUBJECTS = {
    "heat": r"отоплен|отаплива|теплоснабж|теплоносител|дома (?:очень )?холодно|батаре[яиюй]|радиатор",
    "water": r"[хг]вс\b|водоснабж|горяч\w* вод|холодн\w* вод|подач\w* вод|вод[аыу]\b",
    "gas": r"газ(?:оснабж|ификац|а?\b)|газов\w* (?:плит|колон)",
    "electricity": r"электроснабж|электроэнерг|электричеств",
    "pump": r"насос", "lift": r"лифт", "gate": r"шлагбаум|ворот[аы]",
    "door": r"двер|доводчик|домофон|считывател|магнитн\w* держател",
    "glass": r"стек(?:ло|ла)|зеркал", "lamp": r"освещен|ламп|светильник|фонар|горит свет",
    "pipe": r"труб(?:[ауыое]|\b)", "sewer": r"канализац|засор|кнс\b",
    "drain": r"водосто[кч]|желоб|ливнев", "roof": r"кров(?:л|ель)|крыш[аеиуы]|сосул|мосуль|козыр",
    "yard": r"двор(?:а|е|у|ом|\b)|(?:придомов|внутридомов)\w* территор",
    "stairs": r"ступен|крыльц|лестниц|входн\w* групп", "tile": r"плитк|брусчат",
    "playground": r"детск\w* площадк|игров\w* площадк|качел|горк[аеуи]",
    "cover": r"покрыти", "hatch": r"люк[аиу]?\b", "graffiti": r"графф?ити|надпис|закрашивани",
    "road": r"дорог[аеуи]|проезд", "sidewalk": r"тр[оа]туар",
    "wall": r"стен[ауы]|фасад", "panel": r"электрощит|щитк",
    "fence": r"ограждени|забор|перил",
    "leak": r"протеч|протек|теч[ьи]|залити|залива|подтоп|затоп",
    "generator": r"генератор", "records": r"техпаспорт|техническ\w* (?:паспорт|документац)",
    "poster": r"объявлени", "block": r"бетонн\w* блок|данный блок",
    "pothole": r"провал|выбоин|ям[ауыое]\b", "register": r"гис ?жкх|лицев\w* счет", "lawn": r"газон|трав[ауыое]|покос|выкашив",
    "vehicle": r"парковк|автомобил|транспортн\w* средств|перемещени\w* (?:указанного )?тс",
    "inspection": r"инспекционн\w* визит|проверк[ауи]|документарн\w* проверк", "waste": r"мусоропровод", "joint": r"фуговк|межпанельн\w* шв|шв(?:ов|ы)\b",
    "button": r"кнопк", "wastebin": r"урн[ауые]|песочниц|песочн\w*|песок", "bench": r"скам(?:ейк|ь)",
    "towel": r"полотенцесушител", "pavement": r"отмостк",
    "pests": r"крыса|крысу|крысы|крыс\b|грызун|дератизац|дезинсекц|таракан",
    "fastener": r"болт|креплени|проволок",
    "cable": r"кабел|провод(?:а|ов)\b", "bicycle": r"велосипед",
    "sign": r"табличк|информационн\w* (?:доск|досок)",

}
SUBJECT = re.compile(r"\b(?:" + "|".join(f"(?P<{key}>{terms})" for key, terms in SUBJECTS.items()) + ")")
STREET_ABBR = re.compile(r"\b(ул|г|д|кв|пер|просп|им|обл|ст|стр|корп|пос)\.(?=\s)")
SENTENCE_END = re.compile(r"(?<!\d)\.(?!\d)|\.(?=\s*[а-яa-z])|[!?;]")
PAST_RESULT = re.compile(
    r"\b(?:отремонтирован|восстановлен|заменен|устранен|нормализован|налажен|ликвидирован|"
    r"очищен|расчищен|подключен|демонтирован|закреплен|отрегулирован|закрашен|вставлен|запущен)[аоы]?\b|"
    r"\b(?:установлен[аы]? (?:нов\w* |циркуляционн\w* |дверн\w* |входн\w* ){0,3}"
    r"(?:насос|двер|доводчик|табличк|труб|ламп|светильник|стеклопакет)\w*|убрали|отремонтировали|восстановили)\b|"
    r"\b(?:работа(?:ет|ют)|функциониру(?:ет|ют)|подается|осуществляется) (?:штатно|в штатном режиме)\b|"
    r"\b(?:наход\w* в исправном (?:техническом )?состоянии|приведен[аоы]? в нормативное санитарное состояние)\b|"
    r"\b(?:выполнен|произведен|проведен)[аоы]? (?:ремонт|замена|очистка|герметизация|регулировка|"
    r"настройка|подтяжка|протяжка|промывка|прочистка|окраска|обрезка)\b|"
    r"\b(?:вы подтвердили исправность|перебои .{1,40}отсутствуют|(?:водоснабжение|отопление) нормативных параметров)\b|"
    r"\bработы по (?:ликвидации|ремонту|восстановлению|устранению|уборке|очистке|закрашиванию)\b.{2,450}?"
    r"\b(?:произведены|выполнены|завершены)\b"
)
NOT_EVIDENCE = re.compile(
    r"\b(?:пока не|не (?:был[аио]? )?|не подтвержд\w*|якобы|со слов заявителя|"
    r"не представлено|без подтверждения|по графику|при необходимости)\b"
)
HISTORICAL = re.compile(r"\b(?:ранее|прежде|уже|после чего|в прошлом)\b.{0,65}\bдемонтирова")
BILLING = re.compile(r"начисл|перерасчет|расчет|платеж|плат[уаы]\b|оплат|платят|квитанц")
INFO = re.compile(r"\b(?:пояснить|объяснить|разъяснить|узнать|разобраться|почему|зачем|к кому|как рассчитыва|как учитыва)")
WANTS_ACTION = re.compile(r"\b(?:прошу|просим|требую|требуем|необходимо)\s+(?:вас\s+)?(?:сделать|провести|устранить|исправить|пересчитать|вернуть|отремонтировать|восстановить|заменить|установить)")
CALCULATION = re.compile(r"(?:=|составил[аио]?|начислено|размере)\s*[\d ]+(?:[,.]\d+)?\s*(?:руб|₽)")
VOTE_RESULT = re.compile(r"кворум.{0,25}(?:отсутств|собран|достиг)|проголосовал\w*\s+[\d,.]+\s*%|"
                         r"решени[ея] (?:не )?был[ои] принят[оы]")
OUTAGE_CAUSE = re.compile(r"\b(?:в связи с|по причине|причиной .{0,30}(?:стала?|явля)|из-за)\s+"
                          r"(?:производств|проведени|авари|ремонт|повреждени|замен)")
REDRESS = re.compile(r"\bперерасчет\w*\b")
BILLING_DONE = re.compile(r"\b(?:произведен|выполнен|сделан|осуществлен)\s+перерасчет|"
                          r"перерасчет (?:платы )?(?:произведен|выполнен|сделан|осуществлен)\b")
MISSED_DEADLINE = re.compile(r"несмотря на установленн\w* срок|срок\w* (?:уже )?(?:прош|истек)|"
                             r"до сих пор.{0,35}не исполнен|были установлены сроки")
STILL_MISSING = re.compile(r"не (?:производились|проводились|восстановлен\w*|исполнен\w*)|никаких изменений|так и не")
DEFERRED = re.compile(r"запланирован|будут выполнен|будет (?:\w+ ){0,2}установлен|находится в стадии обработки")
CURRENT_REFUSAL = re.compile(
    r'\b(?:ук|управляющ\w* компани\w*|компани\w*|организаци\w*|заявител\w*|'
    r'собственник\w*)(?:\s+[«"][^»"]{1,90}[»"])?\s+отказыва(?:ется|ются)\s+'
    r'(?:решать|ремонтировать|выполнять|устранять|предоставить|допустить|предоставлять|обслуживать|от\b)'
)
WITHDRAWN = re.compile(r"\b(?:заявк[уа]|обращение|жалобу)\s+(?:в ук\s+)?отозвал[аи]?\b")
SERVICE_WITHHELD = re.compile(r"(?:восстановление|возобновление) (?:газо|водо|тепло|электро)снабжения"
                              r".{0,35}возможн\w* только после устранения")
UNSUCCESSFUL = re.compile(r"не привел[аио]? к восстановлению|повторно находится в нерабочем состоянии")


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.lower().replace("ё", "е").replace("ë", "е").split()).split("рекомендуем направлять обращения")[0]


def _subjects(text):
    subjects = {match.lastgroup for match in SUBJECT.finditer(text)}
    if re.search(r"(?:уборк\w*|убира\w*|убрать|гряз\w*|пол\w*) (?:снег |мусор |листву )?(?:в |указанного )?подъезд|в подъезде (?:очень )?гряз", text):
        subjects.add("inside")
    return subjects


# Requests for material documents and official action have their own completion
# evidence. Reporting a repaired door does not deliver the requested inspection act.
REQUESTED_OUTPUTS = (
    (r"(?:предоставить|выдать|выслать|составить|направить|прислать) (?:\w+ ){0,3}(?:акт|копию|выписк|протокол)",
     r"(?:акт|копия|выписк\w*|протокол) (?:\w+ ){0,2}(?:прилага|направлен|выдан|предоставлен|составлен)"),
    (r"привлечь.{0,130}к административной ответственности|выдать предписание",
     r"привлечен\w* к административной ответственности|выдано предписание|предписание выдано"),
    (r"провести (?:комплексную |тепловизионное )?(?:диагностику|тепловизионное обследование)",
     r"(?:проведен[аоы]?|выполнен[аоы]?) (?:комплексная |тепловизионное )?(?:диагностика|обследование)"),
    (r"сообщить (?:фамилии|должности)", r"ответственн\w* (?:является|назначен)"),
)
REQUESTED_OUTPUTS = tuple((re.compile(ask), re.compile(done)) for ask, done in REQUESTED_OUTPUTS)
ADDRESS_STREET = re.compile(r"(?:\bул(?:иц[аеыу])?\.?\s*|по адресу\s+)([а-я-]+),?\s+(?:д(?:ом)?\.?\s*)?(\d+[а-я]?)\b")
ADDRESS_HOUSE = re.compile(r"(?:дом\w*|мкд)\s*№?\s*(\d+[а-я]?)\s+(?:по |на )?ул(?:иц[аеыу])?\.?\s*([а-я-]+)")


def _addresses(text):
    text = re.sub(r"(\d) ([а-д])(?=\s*[,.(])", r"\1\2", text)
    return set(ADDRESS_STREET.findall(text)) | {(street, number) for number, street in ADDRESS_HOUSE.findall(text)}


def _request_subjects(request):
    # A door leading to a staircase is one object. Mentioning its destination
    # does not request a second repair.
    return _subjects(re.sub(r"(?:на|ведущ\w* на) пожарную лестницу|со стороны двора|со двора", "", request))


# Direct requests specify both the operation and its target. A reported operation
# on that same target can be incompatible (e.g. disassembly versus replacement).
OPERATIONS = {
    "wash": (r"промыть|прочистить|очистить|расчистить|промывку|прочистку",
             r"промыт[аоы]?|прочищен[аоы]?|очищен[аоы]?|расчищен[аоы]?|прочистил[аи]?|очистил[аи]?"),
    "paint": (r"покрасить|окрасить|закрасить|покраску", r"(?:по|за|о)крашен[аоы]?|(?:по|за|о)красил[аи]?"),
    "seal": (r"заделать|загерметизировать|герметизацию", r"заделан[аоы]?|заделал[аи]?|загерметизирован[аоы]?"),
    "replace": (r"заменить|замену|поменять", r"заменен[аоы]?|заменил[аи]?|поменял[аи]?|установлен[аоы]? нов\w+"),
    "install": (r"установить|установку|вставить", r"установлен[аоы]?|установил[аи]?|вставлен[аоы]?|смонтирован[аоы]?"),
    "remove": (r"демонтировать|демонтаж|снести|снять", r"демонтирован[аоы]?|демонтировал[аи]?|снесен[аоы]?|снят[аоы]?"),
    "repair": (r"отремонтировать|починить|восстановить", r"отремонтирова(?:л[аи]?|н[аоы]?)|почин(?:ил[аи]?|ен[аоы]?)|"
               r"восстанов(?:ил[аи]?|лен[аоы]?)|исправ(?:ен|на|но|ны)|(?:в исправном состоянии|в штатном режиме)|"
               r"ремонт.{0,85}(?:произведен|выполнен)[аоы]?|(?:выполнен|произведен)[аоы]? ремонт"),
}
WANT_OPERATION = re.compile(r"\b(?:прошу|просим|просьба|требую|необходимо|нужно|заявк\w* на)\s+"
                            r"(?:(?:вас|срочно|немедленно|наконец|произвести|провести)\s+){0,3}(?:"
                            + "|".join(f"(?P<{key}>{ask})" for key, (ask, _) in OPERATIONS.items()) + r")\b")
OPERATION_DONE = {key: re.compile(r"\b(?:" + done + r")\b") for key, (_, done) in OPERATIONS.items()}
FIELD_SPLIT = re.compile(r",\s*(?!(?:д\.|кв\.|ул\.|что\b|котор)|\d)")
CLAUSE_PREDICATE = re.compile(r"\b(?:не (?:работает|работают|горит|горят)|бы[лт]|работает|\w+(?:ирован[аоы]?|ен[аоы]?|ли|ла))\b")


def _statements(reply):
    body = re.sub(r"[^.!?;]*\?", " ", reply)
    body = re.sub(r"(\bул\s+[а-я])\.\s+", r"\1 ", STREET_ABBR.sub(r"\1", body))
    for sent in SENTENCE_END.split(body):
        if not sent.strip() or UNVERIFIED.search(sent) or re.search(r"\bчтобы\b", sent):
            continue
        chunk = ""
        for part in FIELD_SPLIT.split(sent):
            # Keep address insertions and reporting frames with the predicate. Start a
            # new assertion when both coordinated clauses have their own predicate.
            if (CLAUSE_PREDICATE.search(part) and CLAUSE_PREDICATE.search(chunk)
                    and any(_noun(w) for w in re.findall(r"[а-я]+", part)[:6])):
                yield chunk
                chunk = ""
            chunk = f"{chunk}, {part}" if chunk else part
        if chunk:
            yield chunk


@lru_cache(maxsize=16384)
def _noun(word):
    analysis = _morph.parse(word)[0]
    return analysis.normal_form.replace("ё", "е") if analysis.tag.POS == "NOUN" else None


def _requested_operations(request):
    clauses = re.split(r"[.!?;]", request)
    for clause in clauses:
        if not WANT_OPERATION.search(clause):
            continue
        clause = re.sub(r"\bи (?:также )?(?=(?:заменить|установить|отремонтировать|починить|демонтировать|"
                        r"снять|промыть|очистить|покрасить|заделать)\b)", "и прошу ", clause)
        for match in WANT_OPERATION.finditer(clause):
            yield clause, match


def _operation_objects(request):
    for clause, match in _requested_operations(request):
        after = re.split(r"[.!?;,]|\s+и\s+(?=прошу|\w+ть\b)", clause[match.end():], maxsplit=1)[0][:96]
        # Distinguish the direct object from its address or incidental equipment.
        direct = re.split(r"\s+(?:в|на|для|около|у|возле|из-за|к|с|по)\s+", after.strip(), maxsplit=1)[0]
        words = re.findall(r"[а-я]+", direct)
        nouns = {_noun(w) for w in words} - {None, "дом", "помещение", "работа", "вопрос"}
        if nouns:
            yield match.lastgroup, nouns, _subjects(direct)


def _operation_outcome(request, phrases):
    """Assess explicit operation/object pairs, including previously unseen object names."""
    results = []
    for operation, nouns, subjects in _operation_objects(request):
        found = False
        for p in phrases:
            if not OPERATION_DONE[operation].search(p) or CONDITIONAL.search(p) or re.search(r"\bне\b", p):
                continue
            # Generic service synonyms apply if the request has a single named object.
            if nouns <= set(lemmas(p)) or (len(nouns) == 1 and subjects <= {"roof", "heat", "electricity"}
                                            and subjects and subjects <= _subjects(p)):
                found = True
                break
        results.append(found)
    if not results:
        return None
    return all(results)


def _informed(request, reply, requested, phrases):
    utilities = {"water", "heat", "electricity", "gas"}
    expected_service = requested & utilities
    explained_service = _subjects(reply) & utilities
    if expected_service and explained_service and expected_service.isdisjoint(explained_service):
        return False
    if not INFO.search(request) or WANTS_ACTION.search(request):
        return False
    if re.search(r"(?:как|когда|кем) .{0,35}(?:когда|кем|как|выполнена|проведена)", request):
        for p in phrases:
            if (requested & _subjects(p) and re.search(r"\d{1,2}\.\d{1,2}\.\d{4}", p)
                    and re.search(r"специалистами|подрядчиком|компанией", p)
                    and re.search(r"подтвержда\w* актом|акт прилагается|приложен акт", p)
                    and not CONDITIONAL.search(p)):
                return True
    if re.search(r"кто .{0,25}(?:ответствен|отвечает)|к кому обращаться", request):
        if any((requested & _subjects(p) or "знак" in p and "sign" in requested)
               and re.search(r"(?:осуществляется|возлагается) .{0,30}(?:правообладател|собственник|управляющ)|"
                             r"ответственн\w* (?:за .{0,35})?является", p) for p in phrases):
            return True
    if BILLING.search(request) and BILLING.search(reply) and any(CALCULATION.search(p) and not CONDITIONAL.search(p) for p in phrases):
        return True
    if re.search(r"узнать (?:результат|решение|итог)", request) and VOTE_RESULT.search(reply):
        return True
    return "отключ" in request and any("отключ" in p and OUTAGE_CAUSE.search(p)
                                       and expected_service & _subjects(p) for p in phrases)


UNVERIFIED = re.compile(
    r"не исключено|предположительно|не подтвержден\w*|подтверждени\w* (?:исполнения |выполнения )?(?:нет|отсутствует)|"
    r"нет (?:сведений|данных|доказательств)|(?:нет|отсутствует) (?:документальное )?подтверждение|"
    r"неизвестно,? (?:был|выполн|устран|произвед|проведен)|не удалось (?:подтвердить|установить)|"
    r"сведени[йя].{0,80}(?:отсутствуют|не поступали|не поступили|не представлены)|ли (?:работы|ремонт)"
)
PAST_DISPUTED = re.compile(r"(?:после так называемого ремонта|ремонт.{0,45}не ?качествен|устранить недостатки ремонта)")


# Inflected names of tasks and their completed actions share the project's cached
# Russian lemmatizer. Outcomes still require an assertion about the requested task.
ACTIVITIES = {
    "clean": {"снег", "наледь", "гололед", "лед", "уборка", "очистка", "неубранный",
              "убирать", "чистить", "почистить", "посыпать", "реагент", "расчистка", "пескосоляной", "противогололедный"},
    "mow": {"трава", "газон", "покос", "выкашивание", "косить", "скосить", "сорняк"},
    "bill": {"перерасчет", "начисление", "начислить", "начислять"},
    "repair": {"отремонтировать", "починить", "ремонт", "сломать", "сломаться", "повредить",
               "оторваться", "разбить", "разрушить", "восстановить", "неисправность"},
}
PERFORMED = {"выполнить", "произвести", "провести", "завершить", "осуществить", "закончить"}
TASK_ACTION = {
    "clean": {"очистить", "расчистить", "почистить", "убрать", "вывезти", "посыпать", "обработать"},
    "mow": {"скосить", "выкосить", "покосить", "окосить"},
    "bill": {"пересчитать", "скорректировать", "сторнировать"},
    "repair": {"отремонтировать", "устранить", "восстановить", "починить"},
}
ACTIVITY_NOUNS = {
    "clean": {"расчистка", "очистка", "уборка", "подсыпка", "удаление"},
    "mow": {"покос", "окос", "скашивание", "выкашивание"},
    "bill": {"перерасчет", "корректировка"}, "repair": {"ремонт", "устранение", "восстановление"},
}
SURFACES = {"inside", "roof", "stairs", "sidewalk", "road", "yard", "vehicle"}
PROOF = re.compile(r"фото(?:графи|фиксац|материал|съемк)|фото .{0,55}прилага|акты? выполненных работ|"
                   r"(?:что|вы) подтвер(?:дили|ждено)")
GOOD_STATE = re.compile(r"(?:находится|находятся|приведен[аоы]?) в (?:надлежащем|надлежащее|нормативное) "
                        r"(?:(?:техническом|санитарном|санитарное) )?(?:виде|состоянии|состояние)")
REGULAR_CLEAN = re.compile(r"(?:расчистк|уборк|очистк).{0,65}(?:производятся|производится|осуществляется) дворником")
OBSERVED_DEFECT = re.compile(
    r"(?:имеет|имеются|обнаружены|выявлены) (?:многочисленные |значительные )?(?:повреждения|выбоины|трещины)|"
    r"находится в (?:ненадлежащем|нерабочем) (?:техническом )?состоянии|"
    r"(?:подтопления|протечки|перебои) продолжают|не устраняют (?:причину|проблему)|"
    r"выявлены нарушения .{0,140}(?:в том числе|выраженн)|в очередной раз вышел .{0,50}привод"
)
FAILED_ATTEMPT = re.compile(r"провести не представилось возможным|не удалось (?:провести|разместить|зарегистрировать)|"
                            r"меры по перемещению .{1,310}не представляется возможным|"
                            r"(?:услуга|уборка|работы) .{0,55}не (?:оказан|проводил|осуществлял)")
PREVIOUS_CASE = re.compile(r"(?:ранее|не ?однократно|повторно) .{0,65}(?:обращ|заяв|ремонт)|"
                           r"уже (?:не раз |ранее )?(?:обращ|заяв|ремонтир|писал|звонил)|"
                           r"(?:после|несмотря на) .{0,45}(?:ремонт|обращ|заяв|срок)|"
                           r"в (?:вашем|предыдущем) ответе|(?:заявку|обращение) пода|должн[аоы]? был[аио]?|"
                           r"проблема по обращению|был получен ответ|несколько раз приезжали|первичное залитие|"
                           r"обращал[аи]сь .{0,120}(?:лет|год)|обещали до|(?:был дан|установленн\w*) срок|"
                           r"после этого|повторн\w* (?:обращение|возражение)|"
                           r"ранее (?:была? )?(?:подана|направлена) заявка|"
                           r"(?:за|год|месяц) .{0,14}назад .{0,20}обращал|исполнения предписания|"
                           r"многочисленн\w* обращени|по (?:нашей|моей) заявке|обеща(?:ли|ла|но) .{0,65}(?:убрать|сделать|выполнить)")
ONGOING = re.compile(r"по-прежнему|так и (?:не|остал)|до сих пор|(?:проблема|протечка) сохраняется|"
                     r"продолжа(?:ет|ют) (?:течь|протекать|заливать)|(?:проблема|вопрос) .{0,40}не решен|"
                     r"ситуация не меняется|никаких (?:результатов|действий)|никакой реакции|"
                     r"ни ?какой реакции|лишь частично|снова (?:залив|затоп)|ничего не сделано|"
                     r"(?:повторное|второе|третье) залитие|на обращения никак не реагируют|"
                     r"ничего не изменил|(?:по|до) настоящее?(?:го)? врем(?:я|ени)|"
                     r"(?:залити|подтоплени|течи|нарушени|коле[яи])\w* .{0,24}(?:продолжа|сохраня)|"
                     r"не демонтирован\w* и продолжа|не (?:вывезен|очищен)[аоы]?|"
                     r"привело к разрушению|не принес.{0,6} результат")
NEXT_ACTION = re.compile(r"запланирован|\bбуд[уе]т|назначен|заказал|в стадии обработки|передана подряд|"
                         r"находится на контроле|назначена новая дата|запросил.{0,30}заключение|"
                         r"занимается подбором|новый .{0,40}подбирается|направлены запросы|"
                         r"находится на диагностике|срок завершения .{0,45}до")


# Non-repair requests use a delivered service, document or observation as their
# outcome. Sending an unrelated letter and inspecting without findings do not qualify.
SERVICE_GOALS = (
    (r"(?:записать|записаться|записи|запись).{0,30}(?:прием|консультаци)|(?:личн\w* прием|консультаци\w*).{0,30}запис",
     r"\b(?:вы|вас|заявител\w*) (?:записан[аоы]?|записали) на (?:личный прием|консультацию)"),
    (r"(?:участие|участвовать|проголосовать|бюллетень).{0,45}голосован|проголосовать",
     r"(?:направля(?:ем|ет|ю)|направлен|приложен|передан) (?:свой )?заполненный бюллетень"),
    (r"дератизац|дезинсекц|обработк\w* (?:от )?(?:грызунов|крыс|тараканов)|крыс(?:ы|а|у|ами)\b",
     r"(?:дератизаци[яю]|дезинсекци[яю]|обработк[ау]).{0,120}(?:проводилась|проведена|произведена|прошла|выполнена)|"
     r"(?:проведен[аы]?|выполнен[аы]?|произведен[аы]?) .{0,45}(?:дератизаци|дезинсекци|обработк)"),
)
SERVICE_GOALS = tuple((re.compile(goal), re.compile(done)) for goal, done in SERVICE_GOALS)
DOCUMENT_ITEM = re.compile(r"\b(?:выписк\w*|акт\w*|справк\w*|копи[яюи]|бюллетен\w*|отчет\w*)\b")
OBSERVED_CLEAR = re.compile(r"(?:не (?:обнаружен[аоы]?|выявлен[аоы]?)|отсутству(?:ет|ют)|"
                            r"освобожден[аоы]? от)\b")
HAZARDS = {"bicycle", "graffiti", "leak", "pothole", "pests"}
REMEDY_DENIED = re.compile(r"(?:отказались|отказался|отказалась)[,;] (?:поэтому|в связи с этим)|"
                           r"(?:ответил\w*|ответ[, :]*(?:был)?|заявил\w*)[, :]+что (?:никто |они )?"
                           r"(?:ничего )?(?:делать|ремонтировать|выполнять) не (?:будут|собира\w*)")
NEGATIVE_OBSERVATION = re.compile(r"(?:меры|работы) (?:со стороны .{1,45})?не (?:приняты|выполнены|проведены)|"
                                  r"(?:проверка|обследование) .{0,50}не был[ао]? проведен[ао]?")
UNABLE = re.compile(r"(?:не смог(?:ли|ла)?|не могут|не удается) (?:отремонтировать|восстановить|устранить|починить)")


def _service_result(request, phrases, requested):
    for goal, done in SERVICE_GOALS:
        if not goal.search(request):
            continue
        for p in phrases:
            # The scheduled appointment itself is delivered once booked.
            clause = p.split(" и будет")[0]
            if "таракан" in request and "дератизац" in clause or "крыс" in request and "дезинсекц" in clause:
                continue
            if re.search(r"в квартир|на кухне", request) and "подвал" in clause and not re.search(r"в квартир|на кухне", clause):
                continue
            if done.search(clause) and not CONDITIONAL.search(clause) and not re.search(r"\bне\b", clause):
                return True
    # Match the requested document itself, not just a generic accompanying answer.
    if re.search(r"(?:прошу|просьба|просим) .{0,45}(?:предоставить|выслать|прислать|направить|выдать)", request):
        wanted = {lemma(w) for w in DOCUMENT_ITEM.findall(request)}
        for p in phrases:
            if (wanted & {lemma(w) for w in DOCUMENT_ITEM.findall(p)} and
                    re.search(r"направлен[аоы]?|прилага(?:ется|ем)|выдан[аоы]?|прикладываем", p)
                    and not CONDITIONAL.search(p) and not re.search(r"\bне\b", p)):
                return True
    hazards = requested & HAZARDS
    if len(hazards) == 1 and not WANTS_ACTION.search(request):
        return any(hazards & _subjects(p) and OBSERVED_CLEAR.search(p)
                   and re.search(r"при (?:осмотре|обследовании|проверке)|по результатам (?:осмотра|проверки)",
                                 p) and not CONDITIONAL.search(p) for p in phrases)
    return False


def _tasks(terms):
    return {task for task, context in ACTIVITIES.items() if not context.isdisjoint(terms)}


def _factual_action(phrase, terms, task):
    # A finite past verb or short participle can assert completion. An infinitive,
    # an action listed in a regulation or a future auxiliary cannot do so.
    for word in re.findall(r"[а-я]+", phrase):
        if not re.search(r"(?:л[аои]?|н[аоы]?|т[аоы]?)$", word):
            continue
        base = lemma(word)
        if base in TASK_ACTION[task] or (base in PERFORMED and terms & ACTIVITY_NOUNS[task]):
            return True
    return False


def _task_result(request, phrases, requested):
    terms = set(lemmas(request))
    tasks = _tasks(terms)
    # A demand for a financial correction requires a completed correction.
    if REDRESS.search(request):
        tasks = {"bill"}
    if not tasks:
        return None
    if "bill" in tasks and requested & {"gas", "heat", "water", "electricity"} and any(
        re.search(r"перерасчет|сняти[яе] плат", p) and re.search(r"необходимост|рекоменд|направлено письмо", p)
        for p in phrases
    ):
        return None
    proof = any(PROOF.search(p) and not UNVERIFIED.search(p) for p in phrases)
    photo_of_site = any(re.search(r"фото .{0,35}прилага", p) for p in phrases)
    completed = set()
    for phrase in phrases:
        clause = phrase.split(", что будет")[0]
        if CONDITIONAL.search(clause) or re.search(r"\bне\b", clause):
            continue
        targets = _subjects(clause)
        same_place = requested & targets
        words = set(lemmas(clause))
        for task in tasks:
            # Positive evidence needs a location/service shared by the two texts;
            # cleaning also permits a matching surface and task across statements.
            if task == "clean":
                requested_place = requested & SURFACES
                if requested_place and targets & SURFACES and requested_place.isdisjoint(targets & SURFACES):
                    continue
                if requested_place & {"roof", "stairs", "inside"} and not requested_place.intersection(targets) & {"roof", "stairs", "inside"}:
                    continue
            if task == "repair" and len(requested - targets) > 1:
                continue
            if task == "clean" and proof and (GOOD_STATE.search(clause) or
                    REGULAR_CLEAN.search(clause) and photo_of_site
                    and len(requested) <= 1) and same_place:
                completed.add(task)
            elif (same_place or task == "bill" or (task == "repair" and proof and "недостаток" in words)
                  or (task == "clean" and not requested & SURFACES and words & ACTIVITIES["clean"])):
                if _factual_action(clause, words, task):
                    completed.add(task)
    if "clean" in completed and requested - SURFACES - {"lawn"}:
        return None
    if not tasks <= completed:
        return None
    return "done"


def _continuing_failure(request, phrases, requested):
    previous_subjects = set()
    for p in phrases:
        subjects = _subjects(p)
        matched = requested & subjects
        if NEGATIVE_OBSERVATION.search(p) and (matched or requested & previous_subjects):
            return True
        if subjects:
            previous_subjects = subjects
        if matched and (OBSERVED_DEFECT.search(p) or FAILED_ATTEMPT.search(p)) and not CONDITIONAL.search(p[:65]):
            return True
        if FAILED_ATTEMPT.search(p) and ("проверк" in request or "инспекцион" in request) and "визит" in p:
            return True
        if re.search(r"не ?оказанн\w* услуг\w* по", p) and _tasks(set(lemmas(request))) & _tasks(set(lemmas(p))):
            return True
        if FAILED_ATTEMPT.search(p) and "проверк" in p and "ситуация не меняется" in request:
            return True
    if UNABLE.search(request) and not any(PAST_RESULT.search(p) and requested & _subjects(p) for p in phrases):
        return any(requested & _subjects(p) and re.search(r"обслуживани|запланирован|передана", p) for p in phrases)
    if not PREVIOUS_CASE.search(request) or not ONGOING.search(request):
        return False
    for pos, p in enumerate(phrases):
        if not NEXT_ACTION.search(p):
            continue
        targets = _subjects(p)
        if pos and re.search(r"указанн\w* работ|срок завершения|для этого|^\s*находится на диагностике", p):
            targets |= _subjects(phrases[pos - 1])
        if (requested & targets or "обследован" in p or "надзорное мероприятие" in p
                or ("демонтаж" in request and "демонтаж" in p and "направлены запросы" in p)):
            return True
    return False


def _reported_subjects(phrases):
    completed = set()
    for phrase in phrases:
        if not CONDITIONAL.search(phrase) and not re.search(r"\bне\b", phrase):
            for pattern in (DONE, EVIDENCE, OPERATING):
                if pattern.search(phrase):
                    completed.update(_subjects(phrase))
        for match in PAST_RESULT.finditer(phrase):
            # Conditions and negation govern their own clause, not other sentences in the reply.
            before = re.split(r"[,]|\bно\b", phrase[:match.start()])[-1]
            context = phrase[max(0, match.start() - 150):min(len(phrase), match.end() + 85)]
            if CONDITIONAL.search(before) or re.search(r"\bне\s+(?:был[аои]? )?$", before):
                continue
            if (NOT_EVIDENCE.search(match.group()) or CONDITIONAL.search(match.group())
                    or NEGATED_AFTER.match(phrase[match.end():])
                    or re.match(r"\s+(?:не (?:подтвержден|будет)|только после|по графику)", phrase[match.end():])):
                continue
            completed.update(_subjects(context))
    return completed


def complaint_status(request, reply):
    """Classify the requested outcome using the evidence available in this pair."""
    request, reply = _text(request), _text(reply)
    requested = _request_subjects(request)
    request_refused = answer_status(request) == "refused" or any(
        (CURRENT_REFUSAL.search(p) or re.search(r"\bотказал[аи]? (?:мне|нам) в |(?:мне|нам) (?:прямо )?отказали в ", p))
        and not CONDITIONAL.search(p) and not re.search(r"\bне отказал", p)
        for p in SENTENCE_END.split(request)
    )
    if REMEDY_DENIED.search(request) and re.search(r"\bук\b|управляющ\w* компани|организаци", request):
        request_refused = True
    if not reply:
        return "refused" if request_refused else "unknown"
    origin, destination = _addresses(request), _addresses(reply)
    if origin and destination and origin.isdisjoint(destination):
        # Only compare unambiguous forms. Grammatical cases can change a street name.
        if len(origin) == len(destination) == 1:
            street, number = next(iter(origin))
            other_street, other_number = next(iter(destination))
            if number != other_number or street[:4] != other_street[:4]:
                return "unknown"
    phrases = list(_statements(reply))
    status = answer_status(". ".join(phrases))
    if re.search(r"\bакт(?:а|ом)?\b", request) and DOCUMENT_REFUSED.search(reply):
        return "refused"
    if any(SERVICE_WITHHELD.search(p) and requested & _subjects(p) for p in phrases):
        return "refused"
    if _informed(request, reply, requested, phrases):
        return "done"
    if any(UNSUCCESSFUL.search(p) and _subjects(p) & requested for p in phrases):
        return "unfulfilled"
    relevant = [p for p in phrases if not requested or not _subjects(p) or requested & _subjects(p)]
    if any(WITHDRAWN.search(p) or CURRENT_REFUSAL.search(p) for p in relevant if not CONDITIONAL.search(p)):
        return "refused"
    if status == "refused" and any(answer_status(p) == "refused" for p in relevant):
        return "refused"
    if status == "unfulfilled" and any(answer_status(p) == "unfulfilled" for p in relevant):
        return "refused" if request_refused else status
    if MISSED_DEADLINE.search(request) and STILL_MISSING.search(request) and DEFERRED.search(reply):
        if any(DEFERRED.search(p) and requested & _subjects(p) for p in phrases):
            return "unfulfilled"
    if any(ask.search(request) and not any(done.search(p) and not CONDITIONAL.search(p) for p in phrases)
           for ask, done in REQUESTED_OUTPUTS):
        return "refused" if request_refused else "unknown"
    if _service_result(request, phrases, requested):
        return "done"
    task_result = _task_result(request, phrases, requested)
    if _continuing_failure(request, phrases, requested) and not task_result and status != "done":
        return "unfulfilled"
    if REDRESS.search(request) and not task_result and not any(BILLING_DONE.search(p) and not CONDITIONAL.search(p)
                                            and not re.search(r"\bне\b", p) for p in phrases):
        return "refused" if request_refused else "unknown"
    operation = _operation_outcome(request, phrases)
    if operation is False:
        return "refused" if request_refused else "unknown"
    if PAST_DISPUTED.search(request) and not re.search(r"недостатки устранены|повторн\w* ремонт.{0,40}выполнен", reply):
        return "unknown"
    completed = _reported_subjects(phrases)
    if completed and requested:
        # A pump can be the cause of an interruption. Either restoring the supply
        # or repairing its named pump can resolve a single outage.
        covered = set(completed)
        if "pump" in requested and requested & {"water", "heat"} and completed & requested & {"pump", "water", "heat"}:
            covered.update(requested & {"pump", "water", "heat"})
        if requested & {"pipe"} and completed & requested & {"water", "sewer"} and not re.search(
            r"(?:заменить|отремонтировать|починить|демонтировать) (?:\w+ ){0,2}труб", request
        ):
            covered.add("pipe")
        if "graffiti" in completed and not re.search(r"ремонт\w* (?:стен|фасад)", request):
            covered.add("wall")
        if HISTORICAL.search(request) and "демонтирован" in reply:
            return "unknown"
        relevant_pending = any((not _subjects(p) or requested & _subjects(p)) and PENDING_WORK.search(p)
                               for p in phrases)
        if requested <= covered and not PARTIAL.search(reply) and not relevant_pending:
            return "done"
        return "unknown"
    if operation and len(request.split()) <= 24 and not PARTIAL.search(reply) and not re.search(r"\b(?:также|отдельно|кроме того)\b", request):
        return "done"
    if task_result and not PARTIAL.search(reply):
        return task_result
    if status == "done" and len(requested) <= 1 and not completed:
        return status
    if request_refused:
        return "refused"
    return "unknown"


# Признаки содержания ответа. Они описывают следующий шаг и не дают баллов за исполнение.
FUTURE_STEP = re.compile(
    r"\b(?:(?:будут|будет)\s+(?:\w+\s+){0,3}(?:проведен|проводи|выполнен|произведен|осуществлен|"
    r"организован|принят|направлен|выдан|демонтирован|рассмотрен|отремонтирован)\w*|"
    r"(?:обследование|ремонт|работы|проверка|выезд|замена)\s+запланирован[ыао]?|"
    r"(?:ремонт|обследование|проверку|промывку) запланировано провести|"
    r"в срок до [^.!?]{1,60}(?:осуществит выезд|выйдет на обследование)|"
    r"срок рассмотрения (?:вашего обращения )?продлен)\b"
)
ROUTED = re.compile(r"\b(?:ваше обращение (?:дополнительно )?(?:было )?(?:пере)?направлено|"
                    r"(?:пере)?направля(?:ю|ем) (?:ваше )?обращение|"
                    r"обращение передано (?:специалистам|на рассмотрение|по компетенции))\b")
ATTACHED = re.compile(r"\b(?:ответ [^.!?]{0,80}(?:во вложении|в приложении|в прикрепленном файле)|"
                      r"(?:во вложении|в приложении) [^.!?]{0,60}ответ|ответ прилагается)\b")


def reply_context(reply):
    if not isinstance(reply, str) or not reply.strip():
        return "no_answer"
    body = " ".join(reply.lower().replace("ё", "е").split()).split("рекомендуем направлять обращения")[0]
    for pattern, kind in ((FUTURE_STEP, "planned"), (ROUTED, "routed"), (ATTACHED, "attachment")):
        if pattern.search(body):
            return kind
    return "other"


def evidence_key(request, reply):
    pair = [s if isinstance(s, str) else "" for s in (request, reply)]
    return hashlib.sha256(json.dumps(pair, ensure_ascii=False).encode()).hexdigest()


def reviewed_outcomes():
    path = Path(__file__).with_name("complaint_review.csv")
    with path.open(encoding="utf-8") as file:
        decisions = {}
        for row in csv.DictReader(file):
            key, outcome = row["sha256"], row["outcome"]
            if outcome not in {"done", "unfulfilled", "refused", "unknown"} or key in decisions:
                raise ValueError(f"Некорректная запись ручной проверки для обращения {row['appeal_id']}")
            decisions[key] = outcome
        return decisions
