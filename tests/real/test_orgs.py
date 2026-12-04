import sqlite3

import pytest

from domovoy.real import orgs


@pytest.fixture
def db():
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE r_appeals (appeal_id INTEGER PRIMARY KEY, house_id, answer, group_code, date);
        CREATE TABLE r_groups (code, mkd);
        INSERT INTO r_groups VALUES ('roof',1),('utility',0);
        CREATE TABLE r_protocols (protocol_id, org_raw, subject_kind, date);
        CREATE TABLE r_protocol_houses (protocol_id, house_id, confidence);
    """)
    yield con
    con.close()


def appeal(db, house, answer, group="roof", day="2026-06-30"):
    db.execute("INSERT INTO r_appeals VALUES (NULL,?,?,?,?)", (house, answer, group, day))


def protocol(db, pid, org, house, day, kind="ЮЛ"):
    db.execute("INSERT INTO r_protocols (protocol_id,org_raw,subject_kind,date) VALUES (?,?,?,?)",
               (pid, org, kind, day))
    db.execute("INSERT INTO r_protocol_houses VALUES (?,?,1)", (pid, house))


def periods(db):
    return db.execute("SELECT house_id,name,date_from,date_to,source,confidence FROM o_house_org "
                      "JOIN o_orgs USING(org_id) ORDER BY house_id,date_from").fetchall()


def test_directory_and_confidence(db):
    appeal(db, 1, 'ООО«УКЛР» и ООО «УК ЛР»', day="2025-01-01")
    appeal(db, 2, 'ООО «УК ЛР»')
    appeal(db, 2, 'ООО «Управляющая компания Ленинградского района»')
    appeal(db, 3, 'ООО «Стрела» и АО «Россети Янтарь»')
    appeal(db, 4, 'ООО «УКЛР»', group="utility")
    appeal(db, None, 'ООО «УК ЛР»')
    appeal(db, 5, 'ООО «ЖЭУ № [скрыто]»')
    appeal(db, 6, 'Управление домом осуществляет ООО «УКЛР».')
    protocol(db, 1, "ООО УКЛР", None, "2026-01-01")
    protocol(db, 2, "ООО УКЛР НепровереннаяФамилия", 7, "2026-01-02", "ДЛ")
    protocol(db, 3, "ООО УКЛР", 8, "2026-01-03", "ФЛ")
    result = orgs.build_directory(db)
    assert orgs.build_directory(db) == result
    assert (result["houses"], result["protocols"], result["redacted"]) == (3, 1, 1)
    assert periods(db) == [(h, "ООО УК Ленинградского района", "2026-06-30", None, src, conf)
                           for h, src, conf in [(1, "mention", .3), (2, "mention", .6), (6, "direct", 1.)]]
    assert db.execute("SELECT COUNT(DISTINCT org_id) FROM o_aliases WHERE alias LIKE 'ООО УК%'").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM o_orgs WHERE type='resource'").fetchone()[0] == 2


def test_management_periods_require_confirmation(db):
    db.execute("ALTER TABLE r_protocols ADD COLUMN management_from TEXT")
    protocol(db, 1, "ООО Уют", 10, "2026-05-01")
    protocol(db, 2, "ООО УКЛР", 10, "2026-05-20")
    protocol(db, 3, "ООО УКЛР", 10, "2026-05-31")
    db.execute("UPDATE r_protocols SET management_from='2026-06-01' WHERE protocol_id=3")
    appeal(db, 10, 'Управление домом осуществляет ООО «Уют».')
    orgs.build_directory(db)
    assert periods(db) == [
        (10, "ООО Уют", "2026-05-01", "2026-06-01", "protocol", 1.),
        (10, "ООО УК Ленинградского района", "2026-06-01", None, "management_start", 1.)]
    conflicts = db.execute("SELECT date,reason FROM o_house_conflicts ORDER BY date").fetchall()
    assert conflicts == [("2026-05-20", "unconfirmed_change"), ("2026-06-30", "unconfirmed_change")]
    assert db.execute("SELECT name FROM o_protocol_org JOIN o_orgs USING(org_id) WHERE protocol_id=1").fetchone() == ("ООО Уют",)


def test_ties_and_optional_outcomes(db):
    db.execute("CREATE TABLE a_outcomes (appeal_id PRIMARY KEY, org_raw)")
    appeal(db, 1, 'ООО «Уют»')
    db.execute("INSERT INTO a_outcomes VALUES (1,'ООО УКЛР')")
    orgs.build_directory(db)
    assert not periods(db)
    assert db.execute("SELECT count(*) FROM o_house_conflicts WHERE reason='tie'").fetchone()[0] == 2


def test_near_names_preserve_form_numbers_and_qualifiers():
    manual = orgs.load_aliases()
    resolve = lambda raw: orgs.resolve(orgs.normalize(raw), manual, set())
    assert resolve("ООО УК Ленинградскога района")[2] == "fuzzy"
    for other in ("АО УКЛР", "ООО УКЛР ПЛЮС"):
        assert resolve(other)[0] != resolve("ООО УКЛР")[0]
    assert resolve("ООО ЖЭУ № 23")[0] != resolve("ООО ЖЭУ-29")[0]


def test_denial_and_future_transition_do_not_assign_house(db):
    appeal(db, 1, 'Управление домом не осуществляет ООО «Уют».')
    appeal(db, 2, 'ООО «Уют» не управляет этим домом.')
    db.execute("ALTER TABLE r_protocols ADD COLUMN management_from TEXT")
    protocol(db, 1, "ООО УКЛР", 3, "2026-03-01")
    protocol(db, 2, "ООО Уют", 3, "2026-05-01")
    db.execute("UPDATE r_protocols SET management_from='2026-07-01' WHERE protocol_id=2")
    orgs.build_directory(db)
    assert periods(db) == [(3, "ООО УК Ленинградского района", "2026-03-01", None, "protocol", 1.)]


def test_residential_complex_in_answer_is_not_a_legal_entity(db):
    appeal(db, 3, 'ЖК «Летний сад». Домом управляет ООО «Уют».')
    orgs.build_directory(db)
    assert db.execute("SELECT name FROM o_orgs").fetchall() == [("ООО Уют",)]


def test_other_house_in_direct_formula_does_not_vote_even_weakly(db):
    db.execute("ALTER TABLE r_appeals ADD address_raw TEXT")
    answer = ('Дом № 12 по ул. Морской включен в перечень домов, управление которыми осуществляет ООО «Уют». '
              'Дом № 8 по ул. Лесной включен в перечень домов, управление которыми осуществляет ООО «УКЛР».')
    db.execute("INSERT INTO r_appeals VALUES (1,1,?,'roof','2026-06-30','ул. Лесная, д. 8')", [answer])
    db.execute("INSERT INTO r_appeals VALUES (2,2,?,'roof','2026-06-30','ул. Лесная, д. 12')", [answer])
    orgs.build_directory(db)
    assert periods(db) == [(1, "ООО УК Ленинградского района", "2026-06-30", None, "direct", 1.)]


def test_complex_house_number_is_preserved():
    for value, expected in [('68 "А"', '68а'), ('22–28', '22-28'), ('4/7', '4/7')]:
        _, parts = orgs.base.split_address("ул. Нарвская, д. " + value)
        assert [number for _, number in parts] == [expected]
    assert orgs.normalize('ООО «КУРС +»') == orgs.normalize('ООО «Курс+»')


def test_observation_date_and_repeat_confidence(db):
    db.execute("CREATE TABLE a_outcomes (appeal_id PRIMARY KEY, answer_date, answer_date_source)")
    for house in (1, 1, 2, 3, 4, 5):
        appeal(db, house, 'ООО «Уют»', day="2026-01-10")
    appeal(db, None, '', day="2026-06-30")
    db.executemany("INSERT INTO a_outcomes VALUES (?,?,?)", [
        (1, "2026-01-12", "text"), (2, "2026-02-14", "text"), (3, "2026-01-09", "text"),
        (4, "2026-01-10", "estimated"), (5, "invalid", "text"), (6, "2026-09-10", "text")])
    orgs.build_directory(db)
    assert periods(db) == [
        (1, "ООО Уют", "2026-01-12", "2026-02-14", "mention", .3),
        (1, "ООО Уют", "2026-02-14", None, "mention", .6),
        *((house, "ООО Уют", "2026-06-30", None, "mention", .3) for house in (2, 3, 4))]


def test_real_commencement_requires_an_affirmative_statement_and_matching_house(db):
    db.execute("ALTER TABLE r_appeals ADD address_raw TEXT")
    db.execute("CREATE TABLE a_outcomes (appeal_id PRIMARY KEY, answer_date, answer_date_source)")
    address = 'ул. Лесная, д. 7'
    for i, claim in enumerate((
        'ООО «Уют» не приступило к управлению домом №7 по ул. Лесной с 01.03.2026.',
        'ООО «Уют» приступило к управлению домом №8 по ул. Лесной с 01.03.2026.',
        'ООО «Уют» приступило к управлению домом №7 по ул. Лесной с 01.03.2026.',
    ), 1):
        protocol(db, i, "ООО УКЛР", i, "2026-02-01")
        db.execute("INSERT INTO r_appeals VALUES (?,?,?,'roof','2026-03-10',?)", [i, i, claim, address])
        db.execute("INSERT INTO a_outcomes VALUES (?,'2026-03-11','text')", [i])
    db.execute("INSERT INTO r_appeals VALUES (9,NULL,'','roof','2026-06-30',NULL)")
    result = orgs.build_directory(db)
    assert result["two_sources"] == 1
    assert result["conflicts"] == 0
    assert periods(db) == [
        (1, "ООО УК Ленинградского района", "2026-02-01", None, "protocol", 1.),
        (2, "ООО УК Ленинградского района", "2026-02-01", None, "protocol", 1.),
        (3, "ООО УК Ленинградского района", "2026-02-01", "2026-03-11", "protocol", 1.),
        (3, "ООО Уют", "2026-03-11", None, "management_start", 1.)]


def test_person_labels_never_become_directory_or_alias_records(db):
    # Synthetic personal label. The actual personal names stay in the local workbook.
    person = "Тестовыдуманный Сергей Павлович"
    appeal(db, 1, f'Управление домом осуществляет ООО «{person}».')
    protocol(db, 1, f"ООО {person.upper()}", 2, "2026-02-01")
    assert orgs.base.org_without_names(f"ДЛ ООО Уют ({person});") == ("ДЛ", "ООО Уют")
    assert orgs.base.org_without_names("ДЛ ООО Уют (Тестовыдуманный А.Б.);") == ("ДЛ", "ООО Уют")
    orgs.build_directory(db)
    for table in ("o_orgs", "o_aliases", "o_house_org", "o_protocol_org"):
        assert not db.execute(f"SELECT 1 FROM {table}").fetchall()


def test_audited_variants():
    manual = orgs.load_aliases()
    assert manual[orgs.normalize('ООО «Домофоны плюс»')][1] == "other"
    for form, correct in (
        ("ООО ЖЭУ 7Сервис", "ООО ЖЭУ 7 Сервис"), ("ООО ЖМКР", "ООО ЖКМР"),
        ("ООО Муниципальная управляющая компания г. Калининграда", "ООО МУК г. Калининграда"),
    ):
        assert manual[orgs.normalize(form)] == (correct, "uk")


def test_future_role_and_official_evidence_do_not_backdate_protocols(db):
    db.execute("CREATE TABLE a_outcomes (appeal_id, answer_date, answer_date_source)")
    protocol(db, 1, "ООО Северный маяк", 1, "2026-01-08")
    protocol(db, 2, "ООО УК Пример", 2, "2026-01-09", "ДЛ")
    protocol(db, 3, "ООО УК Пример", 3, "2026-01-10", "ЮЛ")
    appeal(db, 4, 'Управление домом осуществляет ООО «Северный маяк».', day="2026-10-28")
    appeal(db, None, 'Ответ от ООО «УК Пример».', day="2026-09-10")
    appeal(db, None, '', day="2026-11-17")
    db.executemany("INSERT INTO a_outcomes VALUES (?,?,'text')", [(1, "2026-11-02"), (2, "2026-09-12")])
    orgs.build_directory(db)
    starts = dict(db.execute("SELECT house_id,date_from FROM o_house_org"))
    assert starts == {1: "2026-11-02", 2: "2026-09-12", 3: "2026-01-10", 4: "2026-11-02"}
    assert dict(db.execute("SELECT * FROM o_protocol_visibility")) == {
        1: "2026-11-02", 2: "2026-09-12", 3: "2026-01-10"}
    assert db.execute("SELECT date FROM r_protocols WHERE protocol_id=1").fetchone()[0] == "2026-01-08"
    assert db.execute("SELECT uk_from FROM o_org_known JOIN o_orgs USING(org_id) "
                      "WHERE name='ООО СЕВЕРНЫЙ МАЯК'").fetchone()[0] == "2026-11-02"


def test_reliable_evidence_can_correct_a_provisional_owner(db):
    db.execute("CREATE TABLE a_outcomes (appeal_id, answer_date, answer_date_source)")
    for house in (1, 2, 2):
        appeal(db, house, 'ООО «Уют».', day="2026-02-01")
    db.executemany("INSERT INTO a_outcomes VALUES (?,'2026-02-02','text')", [(1,), (2,), (3,)])
    for house in (1, 2):
        protocol(db, house, "ООО УКЛР", house, "2026-02-22")
    result = orgs.build_directory(db)
    assert result["conflicts"] == 1
    assert periods(db) == [
        (1, "ООО Уют", "2026-02-02", "2026-02-22", "mention", .3),
        (1, "ООО УК Ленинградского района", "2026-02-22", None, "protocol", 1.),
        (2, "ООО Уют", "2026-02-02", None, "mention", .6)]


def test_protocol_addresses_respect_town_street_block_and_equal_candidates(tmp_path):
    import pandas as pd
    import openpyxl

    cases = [
        ("Советский проспект, 196, Калининград", 1),
        ("Калининград, ул. Балтийская, 7", 2),
        ("Пионерская улица, д. 9, Калининград", 3),
        ("г. Балтийск, ул. Морская, 4", 4),
        ("г. Пионерский, ул. Морская, 4", 5),
        ("г. Неизвестный, ул. Пионерская, д. 9", None),
        ("ул. Морская, 4", None),
        ("г. Калининград, ул. Левитана 57 корпус 1", None),
        ("г. Калининград, ул. Левитана 57 к.2", 7),
        ("г. Калининград, ул. Левитана 57", 6),
        ("г. Калининград, ул. Другая 57", None),
        ("г. Калининград, ул. Левитана 57 пом. 2", 6),
    ]
    houses = pd.DataFrame([
        (1,"Калининград","пр-кт Советский","196",""), (2,"Калининград","ул. Балтийская","7",""),
        (3,"Калининград","ул. Пионерская","9",""), (4,"Балтийский округ","ул. Морская","4",""),
        (5,"Пионерский округ","ул. Морская","4",""), (6,"Калининград","ул. Левитана","57",""),
        (7,"Калининград","ул. Левитана","57","2"), (8,"Калининград","ул. Левитана","2",""),
    ], columns=["house_id","municipality","street_full","number","korpus"])
    book = openpyxl.Workbook()
    for i, (address, _) in enumerate(cases, 3):
        for col, value in [(5,address),(6,"2026-01-01"),(7,"7.22"),(8,"ООО Уют"),(22,"—")]:
            book.active.cell(i,col,value)
    book.save(tmp_path / orgs.base.NADZOR_FILE)
    _, links = orgs.base.load_protocols(houses,tmp_path)
    assigned = {int(row.protocol_id): int(row.house_id) for row in links.dropna(subset=["house_id"]).itertuples()}
    assert assigned == {pid: house for pid, (_, house) in enumerate(cases, 1) if house is not None}
    assert not links.dropna(subset=["house_id"]).protocol_id.duplicated().any()


def test_real_journal_subjects_contain_no_official_surname():
    import pandas as pd
    import re
    from tests.real.sample_uk_mentions import journal_surnames

    workbook = orgs.base.DATASETS / orgs.base.NADZOR_FILE
    if not workbook.is_file():
        pytest.skip("Local source workbook is unavailable")
    surnames = journal_surnames(workbook)
    assert surnames
    empty_houses = pd.DataFrame(columns=["house_id", "municipality", "street_full", "number", "korpus"])
    protocols, _ = orgs.base.load_protocols(empty_houses)
    leaked = sum(bool(surnames.intersection(re.findall(r"[а-яё]+", value.casefold())))
                 for value in protocols.org_raw)
    assert leaked == 0


def test_direct_answer_attaches_a_short_block_to_its_building_number():
    clause = "Дом №5А к. 2 по ул. Морской включен в перечень домов, "
    assert orgs.cites_house(clause, "ул. Морская, д. 5А, корп. 2")
    for address in ("ул. Морская, д. 5А", "ул. Морская, д. 2", "ул. Морская, д. 5А, корп. 1"):
        assert not orgs.cites_house(clause, address)


def test_removed_house_and_direct_owners_service_contract_do_not_identify_a_manager(db):
    appeal(db, 1, 'Дом исключен из реестра лицензий области из перечня многоквартирных домов, '
                  'управление которыми осуществляет ООО «Уют».')
    appeal(db, 2, 'Выбран непосредственный способ управления и заключен договор с ООО «Уют» '
                  '(далее – УК) на оказание услуг по содержанию и ремонту общего имущества.')
    orgs.build_directory(db)
    assert not periods(db)
    assert db.execute('SELECT name,mentions FROM o_orgs').fetchall() == [('ООО Уют', 2)]


def test_partial_person_label_from_data_is_excluded():
    # Build the partial form from an actual rejected full-name label without logging its words.
    import pandas as pd
    src = orgs.base.DATASETS / orgs.base.APPEALS_FILE
    if not src.is_file():
        pytest.skip("Local source parquet is unavailable")
    answers = pd.read_parquet(src, columns=['answer']).answer.dropna()
    found = False
    for value in answers[answers.str.contains(r'вич[»”"]', case=False)]:
        for record in orgs.QUOTED.finditer(value):
            if orgs.base.full_person(record[2]):
                partial = " ".join(record[2].split()[:2])
                assert not bool(orgs.normalize(record[1] + " " + partial))
                found = True
    assert found


def test_service_provider_role_is_local_to_the_document_and_company(db):
    appeal(db, 1, 'Собственники выбрали непосредственное управление. Договор оказания услуг по содержанию '
                  'общего имущества дома заключен с ООО «Уют».')
    appeal(db, 2, 'Управление домом осуществляет ООО «Уют».')
    appeal(db, 3, 'При непосредственном управлении для подписания договора обслуживания необходимо '
                  'обратиться в ООО «Уют».')
    appeal(db, 4, 'Выбрано непосредственное управление. ООО «Уют» (далее — Общество) является '
                  'обслуживающей организацией данного дома.')
    appeal(db, 5, 'Управление домом осуществляет ООО «УКЛР». В другом доме непосредственное управление. '
                  'Договор оказания услуг по содержанию имущества заключен с ООО «Уют».')
    orgs.build_directory(db)
    assert db.execute("SELECT mentions,type FROM o_orgs WHERE name='ООО Уют'").fetchone() == (5, "uk")
    assert [r[:2] for r in periods(db)] == [(2, "ООО Уют"), (5, "ООО УК Ленинградского района")]
    assert db.execute('SELECT size FROM o_mention_population').fetchone()[0] == 2
