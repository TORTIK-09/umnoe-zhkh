"""Справочник организаций и наблюдаемая история управления домами настоящего города."""
from __future__ import annotations

import csv
import hashlib
import random
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from ..nlp.normalize import lemma
from . import base, org_quality

ALIASES = Path(__file__).with_name("orgs.csv")
FORMS = r"ООО|АО|ОАО|ПАО|ЗАО|МУП|МП|ТСЖ|ТСН|ЖСК|ГП|ГБУ|МКУ|МБУ|МКП"
QUOTED = re.compile(rf'\b({FORMS})\s*[«"“]([^«»"“”\n]{{2,80}})[»"”]', re.I)
DENIED_BEFORE = re.compile(r"(?:не осуществля\w*|прекратил\w* управление|ранее управлял\w*)\s*$", re.I)
DENIED_AFTER = re.compile(r"^\s*[,—-]?\s*(?:с\s+(?:\d{2}\.\d{2}\.\d{4}|[а-яё]+\s+\d{4})(?:\s+года)?\s+)?"
                         r"(?:не (?:приступил\w* к управлени\w*|управля\w*|осуществля\w* управлени\w*|является управляющ\w*)|"
                         r"прекратил\w* управлени\w*)", re.I)
REMOVED = re.compile(r"исключ[а-яё]*\s+из\s+(?:реестр[а-яё]*[^;!?]{0,80}?(?:из\s+)?)?"
                     r"перечн[а-яё]*\s+(?:многоквартирн[а-яё]*\s+)?дом[а-яё]*[\s,]*$", re.I)
SERVICE_CONTRACT = re.compile(r"непосредственн[а-яё]*\s+способ\s+управления[^;.!?]{0,80}договор\s+с\s*$", re.I)
SELF_MANAGED = re.compile(r"\bнепосредственн[а-яё]*\s+(?:(?:способ|форм)[а-яё]*\s+)?управлен[а-яё]*", re.I)
SERVICE_BEFORE = re.compile(
    r"(?:договор[^.!?;]{0,185}(?:содержанию|ремонту)[^.!?;]{0,140}заключ[её]н[а-яё]*\s+с|"
    r"подписания\s+договора\s+обслуживания[^.!?;]{0,90}обратиться\s+в|"
    r"обратиться\s+в\s+обслуживающ[а-яё]*)\s*$", re.I)
SERVICE_AFTER = re.compile(
    r"^\s*(?:\(далее[^)]{0,75}\)\s*)?(?:(?:является|выступает)\s+(?:обслуживающ|подрядн)[а-яё]*\s+организац"
    r"|на\s+оказание\s+услуг\s+по\s+содержанию)", re.I)
RESOURCE = re.compile(r"ВОДОКАНАЛ|ТЕПЛОСЕТЬ|ГАЗИФИКАЦ|ЭНЕРГОСБЫТ|РОССЕТИ|ВЫВОЗ ТБО")
MANAGER = re.compile(r"\b(УК|УО|ЖЭУ|ТСЖ|ТСН|ЖСК|ДОМОУПРАВЛЕНИЕ)\b")


def normalize(name: str) -> str:
    if not name or base.personal_org_name(name):
        return ""
    name = base.norm_org(name)
    name = re.sub(r"^ДЛ\s+|^ЮЛ\s+", "", name)
    name = name.replace("УПРАВЛЯЮЩАЯ КОМПАНИЯ", "УК")
    name = re.sub(r"\s*[-–—№]\s*|[^\w+]+", " ", name).strip()
    name = re.sub(r"\s*\+\s*", "+", name)
    if "СКРЫТ" in name or not re.fullmatch(rf"(?:{FORMS}) .+", name):
        return ""
    if name.partition(" ")[2] in {"УК", "ЖЭУ", "ТСЖ", "ЖСК", "ЖЭК", "УО"}:
        return ""
    return name


# Адрес именно того дома, о котором говорится в формуле управления.
ADDRESS_START = re.compile(r"(?:многоквартирн\w* дом\w*|жил\w* дом\w*|\bмкд|\bдом\w*)\s*"
                           r"(?=№|\d|по (?:адресу|ул)|расположенн)", re.I)



def cites_house(prefix, address):
    if not address:
        return True
    anchors = list(ADDRESS_START.finditer(prefix))
    if not anchors:
        # Без номера в самой формуле допускаем ссылку на дом обращения. Адресный фрагмент
        # с неизвестной структурой оставляем без доказательства.
        return not re.search(r"по адресу|ул\.\s|дом\s*№", prefix, re.I)
    clause = base.join_house_letters(prefix[anchors[-1].start():]).lower().replace("ё", "е")
    clause = re.split(r"\(далее|включ[её]н|находится в перечне", clause)[0]
    target = base._HOUSE.fullmatch(address)
    if not target:
        return False
    expected = re.sub(r"\s+", "", target["num"].lower())
    if target["korp"]:
        expected += " корп. " + target["korp"].lower()
    clause = clause.replace("–", "-").replace("—", "-")
    numbers = {number for token in base._TOK.findall(clause) if token[0].isdigit()
               for number in base.house_numbers(token)}
    words = base._words(target["street"])
    cited = {lemma(w) for w in re.findall(r"[а-я]+", clause)}
    return expected in numbers and bool(words) and lemma(words[-1]) in cited


STARTED = re.compile(r"^\s*приступил[аои]?\s+к управлению\s+(?P<house>[^!?;]{1,160}?)"
                     r"\s+с\s+(?P<day>\d{2}\.\d{2}\.\d{4})\b", re.I)


def management_starts(answer, address):
    """Only an affirmative commencement for this named entity and the explicitly identified house."""
    starts, rejected = [], set()
    if "приступил" not in answer.lower():
        return starts, rejected
    for org in QUOTED.finditer(answer):
        match = STARTED.match(answer[org.end():org.end() + 230])
        if not match:
            continue
        key = normalize(" ".join(org.groups()))
        if not key:
            continue
        if not address or not ADDRESS_START.search(match["house"]) or not cites_house(match["house"], address):
            rejected.add(key)
            continue
        try:
            day = datetime.strptime(match["day"], "%d.%m.%Y").date()
        except ValueError:
            rejected.add(key)
            continue
        starts.append((key, day.isoformat()))
    return starts, rejected - {key for key, _ in starts}


def service_providers(answer):
    """Names acting only as maintenance contractors in a document discussing direct owner management."""
    if not SELF_MANAGED.search(answer):
        return set()
    providers = set()
    for match in QUOTED.finditer(answer):
        before, after = answer[max(0, match.start() - 345):match.start()], answer[match.end():match.end() + 110]
        if SERVICE_BEFORE.search(before) or SERVICE_AFTER.search(after) or SERVICE_CONTRACT.search(before):
            providers.add(normalize(" ".join(match.groups())))
    return providers - {""}


def answer_mentions(answer, address=None):
    names, excluded = set(), set()
    for match in QUOTED.finditer(answer):
        name = " ".join(match.groups())
        names.add(name)
        before, after = answer[max(0, match.start() - 170):match.start()], answer[match.end():match.end() + 100]
        if (DENIED_BEFORE.search(before) or DENIED_AFTER.match(after)
                or (SERVICE_CONTRACT.search(before) and re.search(r"на оказание услуг по содержанию", after, re.I))):
            excluded.add(normalize(name))
    direct, off_address = set(), set()
    end = 0
    for match in base.UK_DIRECT.finditer(answer):
        names.add(match[1])
        key = normalize(match[1])
        prefix = answer[max(end, match.start() - 300):match.start()]
        if not REMOVED.search(prefix) and cites_house(prefix, address):
            direct.add(key)
        else:
            off_address.add(key)
        end = match.end()
    excluded.update(off_address - direct)
    direct -= {"", *excluded}
    return names, direct, excluded


def load_aliases() -> dict[str, tuple[str, str]]:
    result = {}
    with ALIASES.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            target = row["name"], row["type"]
            for name in (row["alias"], row["name"]):
                key = normalize(name)
                if not key or result.setdefault(key, target) != target:
                    raise ValueError(f"Некорректный вариант названия в orgs.csv: {name}")
    return result


def resolve(key, manual, direct_names):
    if key in manual:
        return *manual[key], "manual"
    # Только одна замена буквы в длинном имени. Номер, форма и границы слов сохраняются.
    tokens = key.split()
    if len(key) >= 15:
        shape = [len(t) for t in tokens]
        options = {target for name, target in manual.items()
                   if name.split()[0] == tokens[0] and [len(t) for t in name.split()] == shape
                   and re.findall(r"\d+", name) == re.findall(r"\d+", key)
                   and Levenshtein.distance(name, key, score_cutoff=1) == 1}
        if len(options) == 1:
            return *options.pop(), "fuzzy"
    kind = "other"
    if RESOURCE.search(key):
        kind = "resource"
    elif MANAGER.search(key) or key in direct_names:
        kind = "uk"
    return key, kind, "exact"


def org_id(name: str) -> int:
    # Не перенумеровывать компании при появлении новой записи в справочнике.
    return int.from_bytes(hashlib.sha256(normalize(name).encode()).digest()[:6], "big")


def columns(db, table):
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def house_history(events):
    """Интервалы [date_from, date_to). Смена известной УК требует даты вступления."""
    history, conflicts = [], []
    for house, days in sorted(events.items()):
        current = None
        for day, votes in sorted(days.items()):
            # Приоритет: явная смена, прямая формула, протокол, косвенное упоминание.
            priority = min(level for level, company in votes)
            tier = {company: n for (level, company), n in votes.items() if level == priority}
            winners = [company for company, n in tier.items() if n == max(tier.values())]
            if len(winners) != 1:
                conflicts.extend((house, day, company, "tie") for company in winners)
                continue
            company = winners[0]
            source = ("management_start", "direct", "protocol", "mention")[priority]
            previous_weak = current and current[1] == company and current[4] == "mention"
            confidence = 1.0 if priority < 3 else (0.6 if tier[company] >= 2 or previous_weak else 0.3)
            if current:
                if current[1] != company and priority != 0 and not (current[-1] == 0.3 and priority < 3):
                    conflicts.append((house, day, company, "unconfirmed_change"))
                    continue
                if current[1] == company and confidence <= current[-1]:
                    continue
                current[3] = day
            current = [house, company, day, None, source, confidence]
            history.append(current)
    return history, conflicts


def observation_date(filed, raw_date, source, latest):
    if source == "text" and raw_date:
        try:
            day = date.fromisoformat(raw_date).isoformat()
        except (TypeError, ValueError):
            return latest
        if filed and day >= filed:
            return day
    return latest


def build_directory(db: sqlite3.Connection) -> dict[str, int]:
    """Полностью заменяет свои таблицы за одну транзакцию. Общие r_* только читаются."""
    manual = load_aliases()
    counts, direct_names = Counter(), set()
    observations, transfers = [], []
    mentioned_on, direct_on = {}, {}
    mentions = []
    redacted = unlinked_mentions = 0
    latest = db.execute("SELECT max(d) FROM (SELECT max(date) d FROM r_appeals "
                        "UNION ALL SELECT max(date) FROM r_protocols)").fetchone()[0]
    outcome_cols = columns(db, "a_outcomes")
    dated = {"answer_date", "answer_date_source"} <= outcome_cols
    extracted = "org_raw" in outcome_cols
    join = "LEFT JOIN a_outcomes o USING (appeal_id)" if "appeal_id" in outcome_cols else ""
    address = "a.address_raw" if "address_raw" in columns(db, "r_appeals") else "NULL"
    answer_date = "o.answer_date, o.answer_date_source" if join and dated else "NULL, NULL"
    outcome_org = "o.org_raw" if join and extracted else "NULL"
    query = (f"SELECT a.house_id, a.answer, g.mkd, {address}, {outcome_org}, "
             f"a.date, {answer_date}, a.appeal_id FROM r_appeals a LEFT JOIN r_groups g ON g.code=a.group_code {join}")
    for house, answer, mkd, address_raw, outcome_name, filed, raw_date, date_source, appeal_id in db.execute(query):
        names, direct, excluded = answer_mentions(answer or "", address_raw)
        contractors = service_providers(answer or "")
        confirmed, wrong_house = management_starts(answer or "", address_raw)
        excluded.update(contractors - direct)
        excluded.update(wrong_house - direct)
        if outcome_name:
            names.add(outcome_name)
        redacted += sum("СКРЫТ" in name.upper() for name in names)
        keys = {normalize(name) for name in names} - {""}
        unlinked_mentions += len({base.norm_org(name) for name in names if not normalize(name)})
        keys.update(direct)
        counts.update(keys)
        # A legal-entity mention still counts for coverage. A contractor-only role is outside the UK audit.
        elsewhere = {normalize(m[1]) for m in base.UK_DIRECT.finditer(answer or "")} if contractors else set()
        mentions.extend(("answer", appeal_id, key) for key in keys - (contractors - elsewhere))
        confirmed_keys = {key for key, _ in confirmed}
        direct_names.update(direct | confirmed_keys)
        observed = observation_date(filed, raw_date, date_source, latest)
        for key in keys:
            mentioned_on[key] = min(mentioned_on.get(key, observed), observed)
        for key in direct:
            direct_on[key] = min(direct_on.get(key, observed), observed)
        for key, start in confirmed:
            effective = max(observed, start)
            direct_on[key] = min(direct_on.get(key, effective), effective)
        if house and latest and (mkd or direct or confirmed):
            if observed <= latest:
                # A confirmed future start cannot cast a weak vote before it takes effect.
                appointed = {key for key, _ in confirmed}
                observations.append((house, observed, direct - appointed, keys - excluded - appointed if mkd else set()))
                transfers.extend((house, max(observed, start), key) for key, start in confirmed
                                 if key not in excluded and start <= latest)

    verified_names = set(counts) | set(manual)
    protocol_org = {}
    starts = "management_from" if "management_from" in columns(db, "r_protocols") else "NULL"
    protocols = {}
    for pid, raw, subject, day, start in db.execute(
            f"SELECT protocol_id, org_raw, subject_kind, date, {starts} FROM r_protocols"):
        key = normalize(raw)
        # Для должностного лица не переносим непроверенную строку с возможной фамилией.
        if subject == "ФЛ":
            continue
        if not key or (subject == "ДЛ" and key not in verified_names):
            unlinked_mentions += 1
            redacted += int("СКРЫТ" in (raw or "").upper())
            continue
        counts[key] += 1
        verified = mentioned_on[key] if subject == "ДЛ" and key not in manual else day
        protocols[pid] = key, day, start, max(day, verified)
        mentions.append(("protocol", pid, key))

    catalog, aliases, resolved, uk_from = {}, {}, {}, {}
    for key in sorted(counts):
        name, kind, source = resolve(key, manual, direct_names)
        oid = org_id(name)
        resolved[key] = oid
        catalog.setdefault(oid, [name, kind, 0])[2] += counts[key]
        aliases[key] = (oid, source)
        if kind == "uk":
            known = date.min.isoformat() if source in {"manual", "fuzzy"} or MANAGER.search(key) else direct_on[key]
            uk_from[oid] = min(known, uk_from.get(oid, known))
    for key, (name, kind) in manual.items():
        oid = org_id(name)
        if oid in catalog:
            aliases.setdefault(key, (oid, "manual"))

    events = defaultdict(lambda: defaultdict(Counter))
    for house, day, direct, keys in observations:
        # Каждый документ голосует за компанию один раз, даже при нескольких вариантах названия.
        primary = {resolved[k] for k in direct}
        weak = {resolved[k] for k in keys} - primary
        for level, candidates in ((1, primary), (3, weak)):
            for oid in candidates:
                if catalog[oid][1] == "uk":
                    visible = max(day, uk_from[oid])
                    if visible <= latest:
                        events[house][visible][level, oid] += 1

    direct_by_house = defaultdict(set)
    protocol_by_house = defaultdict(set)
    for house, days in events.items():
        direct_by_house[house].update(oid for votes in days.values() for level, oid in votes if level == 1)
    for house, day, key in transfers:
        oid = resolved[key]
        if catalog[oid][1] == "uk":
            events[house][day][0, oid] += 1
            direct_by_house[house].add(oid)

    protocol_visibility = {}
    for pid, (key, day, _, verified) in protocols.items():
        oid = resolved[key]
        protocol_org[pid] = oid
        protocol_visibility[pid] = max(day, verified, uk_from.get(oid, day))
    for pid, house in db.execute("SELECT DISTINCT protocol_id, house_id FROM r_protocol_houses "
                                 "WHERE house_id IS NOT NULL AND confidence > 0"):
        if pid not in protocols:
            continue
        oid = protocol_org[pid]
        if catalog[oid][1] != "uk":
            continue
        _, _, start, _ = protocols[pid]
        day = protocol_visibility[pid]
        if day > latest:
            continue
        if start:
            # При наличии подтверждённой даты переход не виден раньше регистрации документа.
            try:
                effective = max(date.fromisoformat(day), date.fromisoformat(start)).isoformat()
            except (TypeError, ValueError):
                continue
            if effective > latest:
                continue
            events[house][effective][0, oid] += 1
        else:
            events[house][day][2, oid] += 1
        protocol_by_house[house].add(oid)

    paired = agreed = disjoint = 0
    paired_houses = {}
    for house in direct_by_house.keys() & protocol_by_house.keys():
        direct, by_protocol = direct_by_house[house], protocol_by_house[house]
        if direct:
            paired_houses[house] = len(direct) == 1 and direct == by_protocol
            paired += 1
            agreed += int(paired_houses[house])
            disjoint += int(direct.isdisjoint(by_protocol))
    sample = random.Random(301203).sample(sorted(paired_houses), min(50, paired))
    periods, conflicts = house_history(events)
    population = sorted((source, doc, key, resolved[key], catalog[resolved[key]][0])
                        for source, doc, key in mentions if catalog[resolved[key]][1] == "uk")
    tables = [
        ("o_mention_population", "size INTEGER, sha256 TEXT", [(len(population), org_quality.rows_hash(population))]),
        ("o_orgs", "org_id INTEGER PRIMARY KEY, name TEXT, type TEXT, mentions INTEGER",
         [(oid, *row) for oid, row in catalog.items()]),
        ("o_aliases", "alias TEXT PRIMARY KEY, org_id INTEGER, source TEXT",
         [(alias, *row) for alias, row in aliases.items()]),
        ("o_org_known", "org_id INTEGER PRIMARY KEY, uk_from TEXT NOT NULL", list(uk_from.items())),
        ("o_protocol_visibility", "protocol_id INTEGER PRIMARY KEY, visible_from TEXT NOT NULL",
         list(protocol_visibility.items())),
        ("o_protocol_org", "protocol_id INTEGER PRIMARY KEY, org_id INTEGER", list(protocol_org.items())),
        ("o_house_org", "house_id INTEGER, org_id INTEGER, date_from TEXT, date_to TEXT, "
         "source TEXT, confidence REAL, PRIMARY KEY(house_id,date_from)", periods),
        ("o_house_conflicts", "house_id INTEGER, date TEXT, candidate_org_id INTEGER, reason TEXT", conflicts),
    ]
    db.execute("SAVEPOINT org_directory")
    try:
        for table, schema, rows in tables:
            db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({schema})")
            db.execute(f"DELETE FROM {table}")
            if rows:
                placeholders = ",".join("?" for _ in rows[0])
                db.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
        db.execute("RELEASE org_directory")
    except Exception:
        db.execute("ROLLBACK TO org_directory")
        db.execute("RELEASE org_directory")
        raise
    return {"organizations": len(catalog), "houses": len({r[0] for r in periods}),
            "protocols": len(protocol_org), "conflicts": len(conflicts), "redacted": redacted,
            "conflict_houses": len({row[0] for row in conflicts}), "two_sources": paired,
            "two_sources_unique_agreement": agreed, "two_sources_disjoint": disjoint,
            "mentions_linked": sum(counts.values()), "mentions_total": sum(counts.values()) + unlinked_mentions,
            "agreement_sample_size": len(sample), "agreement_sample_matches": sum(paired_houses[h] for h in sample)}
