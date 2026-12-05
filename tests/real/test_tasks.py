"""Заявки инспектора: рабочие дни, серьёзность, объём работы, распределение, план дня, состояния."""
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import tasks as T
from domovoy.real.workdays import add_workdays

D = date(2026, 11, 9)          # понедельник


# ------------------------------------------------------------------ рабочие дни
def test_workdays_skip_weekend_and_holiday():
    assert add_workdays(date(2026, 11, 13), 3) == date(2026, 11, 18)      # пятница + 3 → среда
    assert add_workdays(date(2026, 11, 2), 3) == date(2026, 11, 6)        # 4 ноября — праздник
    assert add_workdays(date(2026, 11, 9), 3) == date(2026, 11, 12)
    assert add_workdays(date(2027, 2, 19), 1) == date(2027, 2, 20)        # рабочая суббота из-за переноса
    assert add_workdays(date(2027, 2, 20), 1) == date(2027, 2, 24)        # 22 и 23 февраля — выходные
    assert add_workdays(date(2026, 12, 30), 1) == date(2027, 1, 11)       # новогодние каникулы


# ------------------------------------------------------------------ серьёзность и объём работы
@pytest.mark.parametrize("txt, group, sev", [
    ("Лопнула труба, заливает подъезд", "water", 5),
    ("Запаха газа нет, но плита старая", "gas", 3),                      # отрицание — не авария
    ("Трубу прорвало в прошлом году, починили", "water", 2),             # прошедшее — не авария
    ("Дом признан аварийным, когда расселят?", "facade", 3),             # статус, а не авария
    ("Вот-вот упадёт козырёк над входом", "facade", 4),
    ("Выбивает автомат каждый вечер", "electric", 3),
    ("Окурки у подъезда", "yard", 1),
    ("Не убирают подъезд", "common", 2),
])
def test_severity(txt, group, sev):
    assert T.grade(txt, group).severity == sev


def test_emergency_goes_stale_after_three_days():
    assert T.effective_severity(5, D, D + timedelta(days=1)) == (5, False)
    assert T.effective_severity(5, D, D + timedelta(days=90)) == (3, True)
    assert T.effective_severity(4, D, D + timedelta(days=90)) == (4, False)


def test_severity_has_evidence_from_the_text():
    txt = "Здравствуйте. Вчера вечером лопнула труба в подвале, вода идёт до сих пор."
    g = T.grade(txt, "water")
    assert g.severity == 5 and g.evidence and g.evidence.strip("…") in txt


@pytest.mark.parametrize("txt, group, points", [
    ("Прошу сделать перерасчёт за отопление", "heating", 1),
    ("Течёт кровля над пятым этажом", "roof", 5),
    ("Не убирают подъезд", "common", 2),
    ("Холодные батареи", "heating", 3),
])
def test_points(txt, group, points):
    assert T.grade(txt, group).points == points


def test_norm_deadline_raises_severity_floor():
    g = T.grade("Течёт кровля над пятым этажом", "roof")
    assert g.norm_key == "roof" and g.severity >= 3 and T.norm_info(g.norm_key)["label"] == "за 1 сутки"
    assert T.grade("Запах газа в подъезде", "gas").norm_key == "pipes"


def test_repeat_adds_a_point():
    assert T.grade("Течёт кровля", "roof", repeated=True).points == 6


# ------------------------------------------------------------------ распределение
def _batch(spec):
    out, i = [], 0
    for pts, cls, n in spec:
        for _ in range(n):
            i += 1
            out.append({"task_id": i, "points": pts, "class": cls, "severity": 2, "house_id": None})
    return out


def test_distribution_gives_everyone_a_share_of_each_kind():
    ins = [T.Inspector(u) for u in (1, 2, 3, 4)]
    T.distribute(_batch([(5, "heavy", 6), (3, "survey", 2), (2, "simple", 2), (1, "paper", 12)]), ins)
    assert [i.load for i in ins] == [13, 13, 13, 13]
    for cls in ("heavy", "survey", "simple", "paper"):
        n = [i.by_class.get(cls, 0) for i in ins]
        assert max(n) - min(n) <= 1


def test_distribution_of_5000_is_fast_and_even():
    import time
    ins = [T.Inspector(u) for u in range(1, 11)]
    batch = _batch([(5, "heavy", 600), (3, "survey", 1400), (2, "simple", 1800), (1, "paper", 1200)])
    t0 = time.time()
    picks = T.distribute(batch, ins)
    assert time.time() - t0 < 2 and len(picks) == 5000
    loads = [i.load for i in ins]
    assert (max(loads) - min(loads)) <= 0.1 * (sum(loads) / len(loads))
    for cls in ("heavy", "survey", "simple", "paper"):
        n = [i.by_class[cls] for i in ins]
        assert max(n) - min(n) <= 0.1 * (sum(n) / len(n))


def test_capacity_and_absence():
    ins = [T.Inspector(1, capacity=8), T.Inspector(2, capacity=4), T.Inspector(3, absent=True)]
    T.distribute(_batch([(2, "simple", 60)]), ins)
    assert ins[2].load == 0
    assert abs(ins[0].load - 2 * ins[1].load) <= 4


def test_same_house_goes_to_same_inspector_and_result_is_stable():
    def run():
        ins = [T.Inspector(u) for u in (1, 2, 3)]
        tasks = [{"task_id": i, "points": 3, "class": "survey", "severity": 2, "house_id": 7 if i in (1, 9) else None}
                 for i in range(1, 10)]
        return T.distribute(tasks, ins)
    a, b = run(), run()
    assert a == b
    owner = {t: u for t, u, _ in a}
    assert owner[1] == owner[9]


def test_urgent_avoids_inspector_with_pinned_day():
    ins = [T.Inspector(1, pinned_today=6), T.Inspector(2)]
    picks = T.distribute([{"task_id": 1, "points": 3, "class": "survey", "severity": 5, "house_id": None}], ins)
    assert picks[0][1] == 2


# ------------------------------------------------------------------ маленькая база
@pytest.fixture
def con():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
                       "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"))
        for u in (1, 2):
            c.execute(text("INSERT INTO portal_users VALUES (:u, :n, 'worker', 1, NULL)"), {"u": u, "n": f"Инспектор {u}"})
        for h in range(1, 40):
            c.execute(text("INSERT INTO houses VALUES (:h, 'Калининград', :a)"), {"h": h, "a": f"ул. Тестовая, д. {h}"})
        T.ensure_schema(c)
        yield c


_next = [0]


def _appeal(c, d: date, txt: str, group: str, house: int | None = None) -> int:
    _next[0] += 1
    c.execute(text("INSERT INTO appeals VALUES (:i, :d, :h, 'other', 'portal', :t, NULL, :g, 'Калининград')"),
              {"i": _next[0], "d": T.iso(d), "h": house or _next[0] % 30 + 1, "t": txt, "g": group})
    T.sync(c, d)
    return int(c.execute(text("SELECT task_id FROM t_tasks WHERE appeal_id = :i"), {"i": _next[0]}).scalar())


def _close(c, t, uid, d, note="Устранено"):
    """Весь путь инспектора: взял в работу с датой выезда, проблема решена."""
    if T.task_row(c, t)["status"] == "assigned":
        T.start(c, t, uid, d, d)
    return T.resolve(c, t, uid, d, True, note)


def test_deadline_is_30_days_from_arrival_of_the_request_and_includes_waiting(con):
    t = _appeal(con, date(2026, 11, 2), "Холодные батареи", "heating")
    row = T.task_row(con, t)
    assert row["answer_until"] == "2026-11-06" and row["due_at"] == "2026-12-02"
    T.promote(con, [t], date(2026, 11, 10))
    row = T.task_row(con, t)
    assert row["status"] == "assigned" and row["due_at"] == "2026-12-02" and row["visit_due"] == "2026-11-14"


def test_replies_change_state(con):
    a, b, c_ = (_appeal(con, D, "Холодные батареи", "heating") for _ in range(3))
    assert T.apply_reply(con, a, "municipality", "solved", D)["status"] == "resolved_reply"
    assert T.apply_reply(con, b, "uk", "accepted", D)["status"] == "accepted"
    assert T.apply_reply(con, c_, "municipality", "not_solved", D)["status"] == "assigned"
    with pytest.raises(T.TaskError):
        T.apply_reply(con, a, "municipality", "maybe", D)


def test_no_answer_in_three_workdays_goes_to_inspector(con):
    t = _appeal(con, D, "Холодные батареи", "heating")
    T.tick(con, D + timedelta(days=3))
    assert T.task_row(con, t)["status"] == "review"
    T.tick(con, D + timedelta(days=4))
    assert T.task_row(con, t)["status"] == "assigned"


def test_return_after_solved_is_flagged(con):
    a = _appeal(con, D, "Не убирают подъезд", "common", house=5)
    T.apply_reply(con, a, "municipality", "solved", D + timedelta(days=1))
    b = _appeal(con, D + timedelta(days=10), "Опять не убирают подъезд", "common", house=5)
    row = T.task_row(con, b)
    assert row["returned"] == 1 and row["severity"] == 3


def test_reject_needs_reason_withdraw_does_not_and_both_are_logged(con):
    a, b = _appeal(con, D, "Вопрос", "uk"), _appeal(con, D, "Вопрос", "uk")
    with pytest.raises(T.TaskError):
        T.reject(con, a, D, "", actor_id=9)
    assert T.reject(con, a, D, "Дубль обращения", actor_id=9)["status"] == "rejected"
    assert T.withdraw(con, b, D, "applicant", actor_id=9)["status"] == "withdrawn"
    ev = con.execute(text("SELECT kind, actor_id, at FROM t_events WHERE kind IN ('rejected', 'withdrawn')")).fetchall()
    assert {e[0] for e in ev} == {"rejected", "withdrawn"} and all(e[1] == 9 and e[2] for e in ev)


def test_out_of_scope_is_flagged_and_answered_by_us_after_seven_days(con):
    t = _appeal(con, D, "Уважаемые парки, как обстоят дела с этим местом?", "public")
    assert T.task_row(con, t)["out_of_scope"] == 1
    T.tick(con, D + timedelta(days=5))
    assert T.task_row(con, t)["status"] == "review"
    T.tick(con, D + timedelta(days=8))
    row = T.task_row(con, t)
    assert row["status"] == "assigned" and row["self_answer"] == 1


def test_load_drops_right_after_closing(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    assert {x["user_id"]: x["points"] for x in T.load_of(con, D)}[uid] == 5
    _close(con, t, uid, D)
    assert {x["user_id"]: x["points"] for x in T.load_of(con, D)}[uid] == 0


def test_inspector_cannot_touch_someone_elses_task(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    other = 2 if uid == 1 else 1
    with pytest.raises(T.TaskError) as e:
        T.start(con, t, other, D)
    assert e.value.status == 404


def test_cant_needs_comment_works_in_progress_and_keeps_owner(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    T.start(con, t, uid, D, D)
    with pytest.raises(T.TaskError):
        T.cant(con, t, uid, D, " ")
    row = T.cant(con, t, uid, D, "Подрядчик придёт только через две недели")
    assert row["assignee_id"] == uid and row["status"] == "in_work" and row["cant_comment"]


def test_taking_a_task_requires_a_visit_date(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    with pytest.raises(T.TaskError) as e:
        T.start(con, t, uid, D)
    assert "дату выезда" in str(e.value)
    with pytest.raises(T.TaskError):
        T.start(con, t, uid, D, D - timedelta(days=1))                     # в прошлом нельзя
    row = T.start(con, t, uid, D, D + timedelta(days=2))
    assert row["status"] == "in_work" and row["visit_planned"] == T.iso(D + timedelta(days=2)) and row["visit_no"] == 1


def test_visits_repeat_until_the_problem_is_solved(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    T.start(con, t, uid, D, D + timedelta(days=1))
    with pytest.raises(T.TaskError):
        T.resolve(con, t, uid, D + timedelta(days=1), False, "Выдано предписание")           # нужна дата повторного выезда
    with pytest.raises(T.TaskError):
        T.resolve(con, t, uid, D + timedelta(days=1), False, "", D + timedelta(days=8))       # нужно написать, что сделано
    row = T.resolve(con, t, uid, D + timedelta(days=1), False, "Выдано предписание, срок 7 дней", D + timedelta(days=8))
    assert row["status"] == "in_work" and row["visit_no"] == 2
    assert row["visit_planned"] == T.iso(D + timedelta(days=8)) and row["visited_at"] == T.iso(D + timedelta(days=1))
    row = T.resolve(con, t, uid, D + timedelta(days=8), True, "Предписание исполнено")
    assert row["status"] == "done" and row["result"] == "solved"
    assert [(v["no"], v["outcome"]) for v in T.visits_of(con, t)] == [(1, "not_solved"), (2, "solved")]


def test_overdue_task_stays_open_with_its_inspector(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    late = D + timedelta(days=45)
    row = {r["task_id"]: r for r in T.replan(con, uid, late)}[t]
    assert row["status"] == "assigned" and "Срок истёк" in row["why"]
    assert _close(con, t, uid, late)["status"] == "done"                    # решать всё равно нужно


def test_visit_date_can_be_moved_no_later_than_two_days_before(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    T.start(con, t, uid, D, D + timedelta(days=2))
    assert T.can_reschedule(T.task_row(con, t), D)
    assert T.reschedule(con, t, uid, D, D + timedelta(days=3))["visit_planned"] == T.iso(D + timedelta(days=3))
    assert con.execute(text("SELECT COUNT(*) FROM t_events WHERE kind = 'rescheduled' AND task_id = :t"), {"t": t}).scalar() == 1
    assert T.visits_of(con, t)[0]["planned_for"] == T.iso(D + timedelta(days=3))
    for today in (D + timedelta(days=2), D + timedelta(days=3)):               # за день до выезда и в день выезда — уже нельзя
        assert not T.can_reschedule(T.task_row(con, t), today)
        with pytest.raises(T.TaskError, match="не позже чем за 2 дня"):
            T.reschedule(con, t, uid, today, D + timedelta(days=9))


def test_no_more_than_three_visits_a_day(con):
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id = 2"))
    ids = [_appeal(con, D, "Не убирают подъезд", "common", house=40 + n) for n in range(5)]
    T.promote(con, ids, D)
    day3 = D + timedelta(days=3)
    for t in ids[:3]:
        T.start(con, t, 1, D, day3)
    with pytest.raises(T.TaskError, match="уже 3 выезда"):
        T.start(con, ids[3], 1, D, day3)
    assert T.busy_days(con, 1, D, D + timedelta(days=10)) == {T.iso(day3): 3}
    T.start(con, ids[3], 1, D, D + timedelta(days=6))
    with pytest.raises(T.TaskError, match="уже 3 выезда"):                      # перенести на полный день тоже нельзя
        T.reschedule(con, ids[3], 1, D, day3)
    with pytest.raises(T.TaskError, match="уже 3 выезда"):                      # и повторный выезд на него не назначить
        T.resolve(con, ids[3], 1, D, False, "Выдано предписание", day3)
    T.reschedule(con, ids[0], 1, D, D + timedelta(days=7))                     # место освободилось
    T.start(con, ids[4], 1, D, day3)
    assert sum(1 for r in T.replan(con, 1, D) if r["status"] == "assigned" and r["bucket"] == "today") <= T.VISITS_PER_DAY
    gas = _appeal(con, D, "Запах газа в подъезде", "gas", house=49)           # угроза людям — сверх лимита
    T.promote(con, [gas], D)
    assert T.start(con, gas, 1, D, day3)["visit_planned"] == T.iso(day3)
    assert T.busy_days(con, 1, day3, day3) == {T.iso(day3): 4}


def test_missed_mark_makes_the_task_unknown(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    T.start(con, t, uid, D, D + timedelta(days=1))
    assert T.tick(con, D + timedelta(days=1))["unknown"] == 0                  # в день выезда до конца суток ещё можно отметить
    assert T.tick(con, D + timedelta(days=2))["unknown"] == 1
    row = T.task_row(con, t)
    assert row["status"] == "unknown" and T.visits_of(con, t)[0]["outcome"] == "unknown"
    plan = T.replan(con, uid, D + timedelta(days=2))
    assert plan[0]["task_id"] == t and plan[0]["bucket"] == "today" and "итог не отмечен" in plan[0]["why"]
    with pytest.raises(T.TaskError):
        T.reschedule(con, t, uid, D + timedelta(days=2), D + timedelta(days=9))
    with pytest.raises(T.TaskError, match="что было на месте"):
        T.resolve(con, t, uid, D + timedelta(days=2), True)                    # позже — только с пояснением
    with pytest.raises(T.TaskError, match="почему выезда не было"):
        T.no_visit(con, t, uid, D + timedelta(days=2), "", D + timedelta(days=4))
    row = T.no_visit(con, t, uid, D + timedelta(days=2), "Машина была в ремонте", D + timedelta(days=4))
    assert row["status"] == "in_work" and row["visit_no"] == 1 and row["visit_planned"] == T.iso(D + timedelta(days=4))
    assert [(v["no"], v["outcome"]) for v in T.visits_of(con, t)] == [(1, "missed"), (1, None)]
    T.tick(con, D + timedelta(days=5))
    row = T.resolve(con, t, uid, D + timedelta(days=5), True, "Кровлю починили, течи нет")
    assert row["status"] == "done" and "Отмечено позже" in T.visits_of(con, t)[-1]["note"]


def test_list_puts_dated_visits_first_and_calendar_splits_first_and_repeat(con):
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id = 2"))
    new = _appeal(con, D, "Запах газа в подъезде", "gas", house=11)
    first = _appeal(con, D, "Не убирают подъезд", "common", house=12)
    again = _appeal(con, D, "Холодные батареи", "heating", house=13)
    later = _appeal(con, D, "Не убирают подъезд", "common", house=14)
    T.promote(con, [new, first, again, later], D)
    T.start(con, first, 1, D, D + timedelta(days=2))
    T.start(con, again, 1, D, D)
    T.resolve(con, again, 1, D, False, "Выдано предписание", D + timedelta(days=2))
    T.start(con, later, 1, D, D + timedelta(days=5))
    day2 = D + timedelta(days=2)
    rows = T.replan(con, 1, day2)
    order = [r["task_id"] for r in rows]
    assert set(order[:2]) == {first, again} and order.index(new) < order.index(later)      # выезды на сегодня выше даже аварии
    by = {r["task_id"]: r for r in rows}
    assert by[first]["bucket"] == "today" and by[again]["bucket"] == "today" and by[later]["bucket"] == "scheduled"
    assert "Повторный" in by[again]["why"] and "Первый" in by[first]["why"]
    cal = T.calendar(con, 1, day2, 5)
    assert [r["task_id"] for r in cal[0]["first"]] == [first] and [r["task_id"] for r in cal[0]["repeat"]] == [again]
    assert [r["task_id"] for r in cal[3]["first"]] == [later] and cal[1]["first"] == [] and cal[1]["repeat"] == []
    T.tick(con, D + timedelta(days=4))                                      # день выезда прошёл без отметки
    cal = T.calendar(con, 1, D + timedelta(days=4), 3)
    assert cal[0]["first"] == [] and cal[0]["repeat"] == []                 # такие заявки — «Неизвестно», а не «выезд сегодня»
    assert {T.task_row(con, x)["status"] for x in (first, again)} == {"unknown"}


# ------------------------------------------------------------------ план дня и защита
def test_urgent_every_day_cannot_postpone_forever(con):
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id = 2"))      # один инспектор
    roof = _appeal(con, D, "Нужен ремонт кровли, шифер старый", "roof", house=30)
    T.promote(con, [roof], D)
    assert {r["task_id"]: r["bucket"] for r in T.replan(con, 1, D)}[roof] == "today"
    prev = None
    for n in range(1, 6):
        today = D + timedelta(days=n)
        if prev:
            _close(con, prev, 1, today)
        prev = _appeal(con, today, "Запах газа в подъезде, срочно", "gas", house=n)
        T.promote(con, [prev], today)
        rows = {r["task_id"]: r for r in T.replan(con, 1, today)}
        if n < 5:
            assert rows[roof]["bucket"] != "today" and not rows[roof]["pinned"], n
        else:
            assert rows[roof]["bucket"] == "today" and rows[roof]["pinned"]
            assert rows[prev]["position"] < rows[roof]["position"]              # выше закреплённой — только авария и угроза людям
            assert rows[prev]["bucket"] == "today"
    assert T.task_row(con, roof)["assignee_id"] == 1                             # владелец не менялся


def test_task_close_to_deadline_is_pinned_and_first(con):
    a = _appeal(con, D, "Не убирают подъезд", "common")
    T.promote(con, [a], D)
    uid = T.task_row(con, a)["assignee_id"]
    late = D + timedelta(days=24)                                                # до срока 6 дней
    b = _appeal(con, late, "Запах газа в подъезде", "gas")
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id != :u"), {"u": uid})
    T.promote(con, [b], late)
    rows = {r["task_id"]: r for r in T.replan(con, uid, late)}
    assert rows[a]["pinned"] and rows[a]["bucket"] == "today" and "закреплена" in rows[a]["why"]
    assert rows[b]["position"] < rows[a]["position"]                            # срок не поднимает заявку выше угрозы людям
    c2 = _appeal(con, late, "Не убирают подъезд", "common", house=77)
    T.promote(con, [c2], late)
    rows = {r["task_id"]: r for r in T.replan(con, uid, late)}
    assert rows[a]["position"] < rows[c2]["position"]                           # а среди обычных закреплённая — первая


def test_overdue_ordinary_task_never_outranks_emergency_or_threat(con):
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id = 2"))
    old = _appeal(con, D, "Не убирают подъезд", "common", house=50)
    T.promote(con, [old], D)
    late = D + timedelta(days=45)                                                # срок истёк 15 дней назад
    fire = _appeal(con, late, "Прорвало трубу, заливает подвал, вода прибывает", "water", house=51)
    gas = _appeal(con, late, "Запах газа в подъезде", "gas", house=52)
    T.promote(con, [fire, gas], late)
    rows = {r["task_id"]: r for r in T.replan(con, 1, late)}
    assert rows[fire]["sev_now"] == 5 and rows[gas]["sev_now"] >= 4
    assert rows[old]["priority"] <= T.TOP_REST < rows[gas]["priority"]
    assert max(rows[fire]["position"], rows[gas]["position"]) < rows[old]["position"]
    assert rows[fire]["position"] <= rows[gas]["position"] or rows[gas]["sev_now"] == 5


def test_reserve_is_kept_for_urgent(con):
    con.execute(text("UPDATE portal_users SET active = 0 WHERE user_id = 2"))
    ids = [_appeal(con, D, "Не убирают подъезд", "common", house=h) for h in range(1, 6)]     # 5 × 2 балла
    T.promote(con, ids, D)
    today = [r for r in T.replan(con, 1, D) if r["bucket"] == "today"]
    assert sum(r["pts"] for r in today) <= 6                                     # 8 баллов × 75%


def test_late_visit_raises_priority(con):
    t = _appeal(con, D, "Холодные батареи", "heating")
    T.promote(con, [t], D)
    row = T.task_row(con, t)
    assert T.priority(row, D + timedelta(days=6)) > T.priority(dict(row, visited_at="2026-11-10"), D + timedelta(days=6))


def test_seed_fills_states_without_sending_letters(con):
    for u in range(3, 9):
        con.execute(text("INSERT INTO portal_users VALUES (:u, :n, 'worker', 1, NULL)"), {"u": u, "n": f"Инспектор {u}"})
    groups = ["roof", "heating", "common", "uk", "public", "waste", "water", "electric"]
    for i in range(1, 801):
        d = D - timedelta(days=i % 38)
        con.execute(text("INSERT INTO appeals VALUES (:i, :d, :h, 'other', 'portal', 'Холодные батареи', NULL, :g, 'Калининград')"),
                    {"i": 10_000 + i, "d": T.iso(d), "h": 1000 + i, "g": groups[i % len(groups)]})
    res = T.seed_demo(con, D, "box@example.org")
    assert res["tasks"] == 800
    st = dict(con.execute(text("SELECT status, COUNT(*) FROM t_tasks GROUP BY 1")).fetchall())
    assert {"review", "assigned", "in_work", "done", "redirected", "resolved_reply", "accepted"} <= set(st)
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'in_work' AND visit_planned IS NULL")).scalar() == 0
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'in_work' AND visit_no > 1")).scalar() > 0
    assert con.execute(text("SELECT COUNT(*) FROM t_letters WHERE sent_at IS NULL")).scalar() == 0
    loads = [x["points"] for x in T.load_of(con, D)]
    assert max(loads) - min(loads) <= 16          # расходятся только тем, кто сколько успел закрыть
    # срок — 30 дней с поступления, у каждой заявки
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE due_at IS NULL OR "
                            "julianday(due_at) - julianday(created_at) != 30")).scalar() == 0


def test_complaint_after_inspector_closed_the_task_is_a_repeat_appeal(con):
    first = _appeal(con, D, "Течёт кровля", "roof", house=60)
    T.promote(con, [first], D)
    _close(con, first, T.task_row(con, first)["assignee_id"], D + timedelta(days=2))
    again = _appeal(con, D + timedelta(days=10), "Снова течёт кровля", "roof", house=60)
    row = T.task_row(con, again)
    assert row["returned"]                                  # раньше так считалось только после ответа «решено» или «принято»
