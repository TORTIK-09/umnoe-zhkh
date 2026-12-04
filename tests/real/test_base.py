"""Разбор настоящих наборов данных: группы тем, голоса, адреса и организации журнала надзора."""
import pandas as pd

from domovoy.real import base


def test_groups_cover_house_and_city_topics():
    groups, rules = base.load_groups()
    assert {g["code"] for g in groups} >= {"roof", "uk", "yard", "waste", "public", "utility", "other"}
    assert base.group_of("Многоквартирные дома", "Кровля", rules) == ("roof", "roof")
    assert base.group_of("Многоквартирные дома", "Управляющие организации", rules) == ("uk", None)
    assert base.group_of("Мусор", "Контейнерные площадки, мусорные контейнеры", rules)[0] == "waste"
    assert base.group_of("Дворы и территории общего пользования", "Уличное освещение", rules)[0] == "public"
    assert base.group_of("Газоснабжение", "Газификация", rules) == ("utility", "other")
    assert base.group_of("Неизвестная тема", "что-то", rules) == ("other", "other")
    mkd = {g["code"] for g in groups if g["mkd"]}
    assert "roof" in mkd and "waste" not in mkd and "public" not in mkd


def _appeals(rows):
    df = pd.DataFrame(rows, columns=["person_id", "house_id", "group_code", "date"])
    df["date"] = pd.to_datetime(df["date"])
    df["house_id"] = df["house_id"].astype("Int64")
    return df


def test_voice_joins_same_person_house_group_within_30_days():
    df = _appeals([
        (1, 10, "roof", "2026-01-01"), (1, 10, "roof", "2026-01-20"),   # тот же голос
        (1, 10, "roof", "2026-03-01"),                                  # позже 30 дней — новый
        (2, 10, "roof", "2026-01-05"),                                  # другой человек
        (1, 10, "yard", "2026-01-06"),                                  # другая группа тем
        (1, None, "roof", "2026-01-07"), (1, None, "roof", "2026-01-08"),  # без дома — каждый сам по себе
    ])
    v = base._voices(df)
    assert v[0] == v[1]
    assert len({v[0], v[2], v[3], v[4], v[5], v[6]}) == 6


def test_serial_applicant_needs_20_appeals_within_a_year():
    many = [(1, 1, "roof", d) for d in pd.date_range("2026-01-01", periods=20, freq="10D").strftime("%Y-%m-%d")]
    spread = [(2, 1, "roof", d) for d in pd.date_range("2023-01-01", periods=20, freq="60D").strftime("%Y-%m-%d")]
    s = base._serial(_appeals(many + spread))
    assert s[1] == 1 and s[2] == 0


def test_protocol_address_is_split_into_houses():
    town, parts = base.split_address("ул Житомирская 10-14\nКалининград")
    assert town == "Калининград" and parts == [(["житомирская"], "10-14")]
    town, parts = base.split_address("б-р Л. Шевцовой, д. 27, 31,  ул. О. Кошевого, д. 68-74 Калининград")
    assert (["шевцовой"], "27") in parts and (["шевцовой"], "31") in parts and (["кошевого"], "68-74") in parts
    town, parts = base.split_address("Гурьевский р-н пос. Васильково, ул. 40 лет Победы 8")
    assert town == "Гурьевский округ" and parts[-1][1] == "8" and "победы" in parts[-1][0]
    assert base.split_address("ул Победы, 10 Зеленоградск")[0] == "Зеленоградский округ"


def test_person_names_are_dropped_from_protocol_subject():
    assert base.org_without_names("ДЛ ООО УКЛР Выдумкин А.Н.") == ("ДЛ", "ООО УКЛР")
    assert base.org_without_names("ООО ЖЭУ №12Ц") == ("ЮЛ", "ООО ЖЭУ №12Ц")
    assert base.org_without_names("Дир. Небылицын И.Г. ООО ЖЭУ-23") == ("ЮЛ", "ООО ЖЭУ-23")
    kind, org = base.org_without_names("Сказочкин А.Ш.")
    assert kind == "ФЛ" and org == ""
    kind, org = base.org_without_names('ДЛ ООО "Волшебный дом" Придуманов С.А.')
    assert kind == "ДЛ" and "Придуманов" not in org and "Волшебный дом" in org


def test_surnames_without_initials_in_caps_or_after_a_position_are_dropped():
    for raw in ("ООО УКЛР Выдумкин", "ДЛ ООО УКЛР Выдумкова", "ООО УКЛР ВЫДУМКИН А.Н.", "ООО УКЛР Выдумкин Петр Ильич",
                "ООО УКЛР Сказочкин Е.", "ООО УКЛР генеральный директор Небылицын", "ООО УКЛР Выдумкин Магомед Али оглы"):
        org = base.org_without_names(raw)[1]
        assert org == "ООО УКЛР", (raw, org)
    assert base.org_without_names("ООО Балтийская Жилищная Компания")[1] == "ООО Балтийская Жилищная Компания"
    assert base.org_without_names('ООО "Чайка Сервис"')[1] == "ООО Чайка Сервис"


def test_direct_management_phrase_does_not_find_a_form_inside_a_word():
    m = base.UK_DIRECT.search("Управление домом осуществляет управляющая компания ООО «Уют».")
    assert m and base.norm_org(m.group(1)) == "ООО УЮТ"
    assert base.UK_DIRECT.search("Управление домом осуществляет управляющая компания «Уют».") is None


def test_article_and_decision_are_normalised():
    assert base.article_norm("ч.2 ст.14.1.3") == "14.1.3 ч.2"
    assert base.article_norm("ч.24 ст.19,5") == "19.5 ч.24"
    assert base.article_norm("ч. 24 ст. 19.5") == "19.5 ч.24"
    assert base.article_norm("ч 24.19.5") == "19.5 ч.24"
    assert base.article_norm("ст.7.22") == "7.22"
    assert base.decision_norm(25000) == ("штраф", 25000.0)
    assert base.decision_norm("прекращение (малозначительность)")[0] == "прекращено"
    assert base.decision_norm("предупреждение")[0] == "предупреждение"
    assert base.decision_norm(None)[0] == "нет решения"


def test_protocols_link_to_houses_only_inside_their_municipality():
    houses = pd.DataFrame({
        "house_id": [1, 2, 3], "municipality": ["Калининград", "Гурьевский округ", "Калининград"],
        "street_full": ["ул. Олега Кошевого", "ул. Олега Кошевого", "пр-кт Мира"], "number": ["15", "15", "49-51"],
    })
    idx = {}
    for h in houses.itertuples(index=False):
        idx.setdefault((h.municipality, h.number), []).append((int(h.house_id), base._words(h.street_full)))
    town, parts = base.split_address("г. Калининград, ул. О. Кошевого, 15")
    assert town == "Калининград"
    cands = idx[(town, parts[0][1])]
    assert [hid for hid, words in cands if words[-1] in parts[0][0]] == [1]
