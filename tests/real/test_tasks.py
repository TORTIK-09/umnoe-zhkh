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


def test_deadline_counts_from_promotion_for_any_channel(con):
    t = _appeal(con, date(2026, 11, 2), "Холодные батареи", "heating")
    assert T.task_row(con, t)["answer_until"] == "2026-11-06"
    T.promote(con, [t], date(2026, 11, 10))
    row = T.task_row(con, t)
    assert row["status"] == "assigned" and row["due_at"] == "2026-12-10" and row["visit_due"] == "2026-11-14"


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
    T.finish(con, t, uid, D, "solved", "Устранено")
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
    T.start(con, t, uid, D)
    with pytest.raises(T.TaskError):
        T.cant(con, t, uid, D, " ")
    row = T.cant(con, t, uid, D, "Подрядчик придёт только через две недели")
    assert row["assignee_id"] == uid and row["status"] == "in_work" and row["cant_comment"]


def test_finish_not_solved_needs_measures(con):
    t = _appeal(con, D, "Течёт кровля", "roof")
    T.promote(con, [t], D)
    uid = T.task_row(con, t)["assignee_id"]
    with pytest.raises(T.TaskError):
        T.finish(con, t, uid, D, "not_solved", "")
    assert T.finish(con, t, uid, D, "not_solved", "Выдано предписание, срок 10 дней")["status"] == "done"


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
            T.finish(con, prev, 1, today, "solved", "Устранено")
        prev = _appeal(con, today, "Запах газа в подъезде, срочно", "gas", house=n)
        T.promote(con, [prev], today)
        rows = {r["task_id"]: r for r in T.replan(con, 1, today)}
        if n < 5:
            assert rows[roof]["bucket"] != "today" and not rows[roof]["pinned"], n
        else:
            assert rows[roof]["bucket"] == "today" and rows[roof]["pinned"]
            assert rows[roof]["position"] < rows[prev]["position"]              # срочное — строкой ниже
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
    assert rows[a]["pinned"] and rows[a]["position"] < rows[b]["position"]
    assert "закреплена" in rows[a]["why"]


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
    assert {"review", "assigned", "done", "redirected", "resolved_reply", "accepted"} <= set(st)
    assert con.execute(text("SELECT COUNT(*) FROM t_letters WHERE sent_at IS NULL")).scalar() == 0
    loads = [x["points"] for x in T.load_of(con, D)]
    assert max(loads) - min(loads) <= 16          # расходятся только тем, кто сколько успел закрыть
    # срок считается от передачи, а не от поступления
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE due_at IS NOT NULL AND "
                            "julianday(due_at) - julianday(promoted_at) != 30")).scalar() == 0
