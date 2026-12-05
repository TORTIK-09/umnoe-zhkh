"""Нагрузка: обзор, сигналы, переброс, отсутствие, выезд к 4-му дню, сцена показа."""
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import load as LD
from domovoy.real import tasks as T

D = date(2026, 11, 9)


@pytest.fixture
def con():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
                       "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"))
        for u in (1, 2, 3):
            c.execute(text("INSERT INTO portal_users VALUES (:u, :n, 'worker', 1, NULL)"), {"u": u, "n": f"Инспектор {u}"})
        T.ensure_schema(c)
        yield c


_n = [0]


def _task(c, d: date, group: str = "common", txt: str = "Не убирают подъезд", to: int | None = None) -> int:
    """Заявка, переданная инспектору в день d (в любом порядке дат)."""
    _n[0] += 1
    a = {"appeal_id": _n[0], "day": T.iso(d), "house_id": 1000 + _n[0], "municipality": "Калининград", "group_code": group,
         "channel": "portal", "text": txt, "address": f"ул. Тестовая, д. {_n[0]}"}
    tid = int(c.execute(text(T.INSERT_TASK), {**T.TASK_DEFAULTS, **T.new_task(a)}).lastrowid)
    T.promote(c, [tid], d)
    if to is not None:
        c.execute(text("UPDATE t_tasks SET assignee_id = :u WHERE task_id = :t"), {"u": to, "t": tid})
    return tid


def _close(c, t, uid, d, note="Устранено"):
    """Весь путь инспектора: взял в работу с датой выезда, проблема решена."""
    if T.task_row(c, t)["status"] == "assigned":
        T.start(c, t, uid, d, d)
    return T.resolve(c, t, uid, d, True, note)


def _owner(c, tid):
    return T.task_row(c, tid)["assignee_id"]


def test_manual_reassign_needs_reason_and_logs_who(con):
    t = _task(con, D, to=1)
    with pytest.raises(T.TaskError):
        LD.reassign(con, [t], 2, " ", D, actor_id=9)
    assert LD.reassign(con, [t], 2, "Просьба инспектора", D, actor_id=9) == {"moved": 1, "skipped": 0, "full": [], "limit": 3}
    assert _owner(con, t) == 2
    e = con.execute(text("SELECT actor_id, from_user, to_user, reason, source FROM t_events WHERE kind = 'moved'")).first()
    assert tuple(e) == (9, 1, 2, "Просьба инспектора", "manual")
    assert T.task_row(con, t)["moves"] == 0                                  # ручной перенос в счётчик не идёт


def test_manual_reassign_rejects_absent_or_unknown_target_and_moves_in_work(con):
    t = _task(con, D, to=1)
    T.start(con, t, 1, D, D)
    with pytest.raises(T.TaskError):
        LD.reassign(con, [t], 77, "Причина", D, 9)
    LD.set_inspector(con, 3, D, 9, absent=True)
    with pytest.raises(T.TaskError):
        LD.reassign(con, [t], 3, "Причина", D, 9)
    assert LD.reassign(con, [t], 2, "Причина", D, 9)["moved"] == 1           # администратор переносит любые
    LD.reassign(con, [t], None, "В распределение", D, 9)
    assert _owner(con, t) == 1                                               # мимо прежнего (2) и отсутствующего (3)


def test_rebalance_moves_only_fresh_unstarted_unpinned(con):
    old = [_task(con, D - timedelta(days=5), to=1) for _ in range(6)]        # залежавшиеся
    started = _task(con, D, to=1)
    T.start(con, started, 1, D, D)
    fresh = [_task(con, D, to=1) for _ in range(12)]
    dry = LD.rebalance(con, D, dry_run=True)
    assert dry["moved"] > 0 and all(_owner(con, t) == 1 for t in fresh)       # предпросмотр ничего не меняет
    res = LD.rebalance(con, D)
    assert res["moved"] == dry["moved"] and res["gap_after"] <= max(LD.REBALANCE_GAP, res["gap_before"] - 0.1)
    assert all(_owner(con, t) == 1 for t in old) and _owner(con, started) == 1
    moved = [t for t in fresh if _owner(con, t) != 1]
    assert len(moved) == res["moved"] and all(T.task_row(con, t)["moves"] == 1 for t in moved)
    assert LD.rebalance(con, D)["moved"] == 0                                 # второй раз двигать нечего — без пинг-понга


def test_rebalance_respects_move_limit_and_deadline_pin(con):
    ids = [_task(con, D, to=1) for _ in range(10)]
    con.execute(text("UPDATE t_tasks SET moves = 2 WHERE task_id IN (:a, :b)"), {"a": ids[0], "b": ids[1]})
    con.execute(text("UPDATE t_tasks SET due_at = :d WHERE task_id = :t"), {"d": T.iso(D + timedelta(days=7)), "t": ids[2]})
    LD.rebalance(con, D)
    assert all(_owner(con, t) == 1 for t in ids[:3])


def test_absent_inspector_keeps_started_and_old_tasks_and_gets_nothing_new(con):
    fresh = [_task(con, D, to=1) for _ in range(4)]
    started = _task(con, D, to=1)
    T.start(con, started, 1, D, D)
    old = _task(con, D - timedelta(days=6), to=1)
    res = LD.set_inspector(con, 1, D, 9, absent=True)
    assert res["moved"] == 4 and set(res["left"]) == {started, old}
    assert all(_owner(con, t) in (2, 3) for t in fresh) and _owner(con, started) == 1 and _owner(con, old) == 1
    new = _task(con, D)
    assert _owner(con, new) in (2, 3)


def test_capacity_bounds(con):
    with pytest.raises(T.TaskError):
        LD.set_inspector(con, 1, D, 9, capacity=0)
    assert LD.set_inspector(con, 1, D, 9, capacity=4)["capacity"] == 4
    assert {r["user_id"]: r["capacity"] for r in LD.overview(con, D)}[1] == 4


def test_overview_and_signals(con):
    a = _task(con, D - timedelta(days=25), to=1)                              # до срока 5 дней
    b = _task(con, D - timedelta(days=40), to=1)                              # просрочена
    c_ = _task(con, D, to=2)
    T.cant(con, c_, 2, D, "Подрядчик выйдет через две недели")
    done = _task(con, D, to=2)
    _close(con, done, 2, D)
    rows = {r["user_id"]: r for r in LD.overview(con, D)}
    assert rows[1]["burning"] == 1 and rows[1]["overdue"] == 1 and rows[1]["tasks"] == 2 and rows[1]["points"] == 4
    assert rows[2]["cant"] == 1 and rows[2]["done_week"] == 1 and rows[2]["done_week_points"] == 2
    sig = LD.signals(con, D)
    assert [t["task_id"] for t in sig["burning"]] == [a] and [t["task_id"] for t in sig["overdue"]] == [b]
    assert [t["task_id"] for t in sig["cant"]] == [c_] and sig["counts"] == {"unknown": 0, "cant": 1, "burning": 1, "overdue": 1}


def test_visit_by_day_four(con):
    on_time = _task(con, D - timedelta(days=10), "heating", "Холодные батареи", to=1)
    late = _task(con, D - timedelta(days=10), "heating", "Холодные батареи", to=1)
    never = _task(con, D - timedelta(days=10), "heating", "Холодные батареи", to=1)
    _task(con, D, "heating", "Холодные батареи", to=1)                        # срок выезда ещё не наступил — в долю не идёт
    _task(con, D - timedelta(days=10), to=1)                                  # срок выезда прошёл, не выезжали
    for t, when in ((on_time, D - timedelta(days=7)), (late, D - timedelta(days=2))):
        T.start(con, t, 1, when, when)
        T.resolve(con, t, 1, when, False, "Выдано предписание", when + timedelta(days=20))
    v = LD.visits(con, D)
    assert (v["on_time"], v["late"], v["waiting"]) == (1, 3, 1) and v["share"] == 0.25
    assert v["avg_wait_days"] == 5.5 and never


def test_history_and_snapshot(con):
    t = _task(con, D - timedelta(days=3), to=1)
    _task(con, D - timedelta(days=1), to=1)
    _close(con, t, 1, D - timedelta(days=1))
    h = {x["date"]: x for x in LD.history(con, D, 7)}
    assert h[T.iso(D - timedelta(days=2))]["points_open"] == 2
    assert h[T.iso(D - timedelta(days=1))] == {"date": T.iso(D - timedelta(days=1)), "points_open": 2, "points_done": 2}
    LD.snapshot(con, D)
    LD.snapshot(con, D)                                                       # повтор не плодит строк
    assert con.execute(text("SELECT COUNT(*) FROM t_load_daily WHERE date = :d"), {"d": T.iso(D)}).scalar() == 3


def test_flood_creates_review_tasks_from_old_appeals_without_letters(con):
    for i in range(1, 301):
        con.execute(text("INSERT INTO appeals VALUES (:i, '2025-03-01', :h, 'other', 'portal', 'Холодные батареи', NULL, 'heating', 'Калининград')"),
                    {"i": 50_000 + i, "h": 9000 + i})
    res = LD.flood(con, D, 200)
    assert res == {"created": 200, "in_scope": 200}
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks WHERE status = 'review' AND created_at = :d"), {"d": T.iso(D)}).scalar() == 200
    assert con.execute(text("SELECT COUNT(*) FROM t_letters")).scalar() == 0
    assert LD.flood(con, D, 200)["created"] == 100 and LD.flood(con, D, 200)["created"] == 0


def test_reassign_respects_three_visits_a_day_and_unknown_is_a_signal(con):
    day3 = D + timedelta(days=3)
    theirs = [_task(con, D, "common", "Не убирают подъезд", to=2) for _ in range(3)]
    for t in theirs:
        T.start(con, t, 2, D, day3)
    mine = _task(con, D, "common", "Не убирают подъезд", to=1)
    urgent = _task(con, D, "gas", "Запах газа в подъезде", to=1)
    for t in (mine, urgent):
        T.start(con, t, 1, D, day3)
    r = LD.reassign(con, [mine, urgent], 2, "отпуск", D, 9)
    assert r["moved"] == 1 and [f["task_id"] for f in r["full"]] == [mine]      # обычная не прошла, угроза людям — прошла
    assert _owner(con, mine) == 1 and _owner(con, urgent) == 2
    T.tick(con, day3 + timedelta(days=1))
    sig = LD.signals(con, day3 + timedelta(days=1))
    assert sig["counts"]["unknown"] == 5 and {t["status"] for t in sig["unknown"]} == {"unknown"}
    by = {i["user_id"]: i["unknown"] for i in LD.overview(con, day3 + timedelta(days=1))}
    assert (by[1], by[2]) == (1, 4)


# ------------------------------------------------------------------ отсутствие со сроком: уважительная причина, больничный
def test_absence_with_term_keeps_old_tasks_cancels_visits_and_skips_new(con):
    old = [_task(con, D, to=1) for _ in range(3)]
    first = _task(con, D, to=1)
    T.start(con, first, 1, D, D + timedelta(days=2))                       # первый выезд попадает на больничный
    again = _task(con, D, to=1)
    T.start(con, again, 1, D, D)
    T.resolve(con, again, 1, D, False, "Выдано предписание", D + timedelta(days=3))   # повторный выезд — тоже
    later = _task(con, D, to=1)
    T.start(con, later, 1, D, D + timedelta(days=10))                      # выезд после больничного остаётся

    look = LD.set_absence(con, 1, D, 9, "sick", "", T.iso(D + timedelta(days=4)), "", dry_run=True)
    assert [c["task_id"] for c in look["cancelled"]] == [first, again] and look["left"] == 6
    assert T.task_row(con, first)["status"] == "in_work"                   # предпросмотр ничего не меняет

    res = LD.set_absence(con, 1, D, 9, "sick", "", T.iso(D + timedelta(days=4)), "ОРВИ, лист нетрудоспособности")
    assert res["active"] and res["kind_name"] == "Больничный" and res["left"] == 6 and res["others"] == 2
    assert [(c["task_id"], c["repeat"]) for c in res["cancelled"]] == [(first, False), (again, True)]
    for t in (first, again):
        row = T.task_row(con, t)
        assert row["status"] == "assigned" and row["visit_planned"] is None and row["assignee_id"] == 1
    assert T.task_row(con, again)["visit_no"] == 2                         # номер выезда не теряется
    assert T.task_row(con, later)["status"] == "in_work"
    assert all(_owner(con, t) == 1 for t in old)                           # старые заявки остаются за ним
    e = con.execute(text("SELECT actor_id, reason FROM t_events WHERE kind = 'visit_cancelled' AND task_id = :t"), {"t": first}).first()
    assert e[0] == 9 and "больничный: ОРВИ" in e[1] and "отменён" in e[1]
    assert [v["outcome"] for v in T.visits_of(con, again)] == ["not_solved", "cancelled"]

    assert all(_owner(con, _task(con, D + timedelta(days=k))) in (2, 3) for k in range(5))   # новые — мимо него
    row = {r["user_id"]: r for r in LD.overview(con, D)}[1]
    assert row["absent"] and row["away"]["kind"] == "sick" and row["away"]["until"] == T.iso(D + timedelta(days=4))

    with pytest.raises(T.TaskError, match="отсутствие"):                   # на дни отсутствия выезд не назначить
        T.start(con, first, 1, D, D + timedelta(days=1))
    T.start(con, again, 1, D, D + timedelta(days=7))
    assert T.task_row(con, again)["visit_no"] == 2 and len(T.visits_of(con, again)) == 3


def test_absence_ends_by_itself_and_can_be_ended_early(con):
    LD.set_absence(con, 1, D, 9, "valid", "", T.iso(D + timedelta(days=2)), "Вызов в суд свидетелем")
    assert {i.user_id: i.absent for i in T.inspectors(con, D + timedelta(days=2))}[1] is True
    assert {i.user_id: i.absent for i in T.inspectors(con, D + timedelta(days=3))}[1] is False    # срок вышел
    T.tick(con, D + timedelta(days=3))
    assert con.execute(text("SELECT absent, absent_kind FROM t_inspectors WHERE user_id = 1")).first() == (0, None)

    LD.set_absence(con, 2, D, 9, "sick", "", T.iso(D + timedelta(days=9)), "Больничный лист")
    LD.set_inspector(con, 2, D, 9, absent=False)                           # «вернулся» раньше срока
    i = {i.user_id: i for i in T.inspectors(con, D)}[2]
    assert not i.absent and i.away is None


def test_future_absence_starts_on_its_day(con):
    res = LD.set_absence(con, 1, D, 9, "valid", T.iso(D + timedelta(days=5)), T.iso(D + timedelta(days=6)), "Донорский день")
    assert res["active"] is False
    i = {i.user_id: i for i in T.inspectors(con, D)}[1]
    assert not i.absent and i.away["active"] is False                      # пока на месте и получает заявки
    assert {i.user_id: i.absent for i in T.inspectors(con, D + timedelta(days=5))}[1] is True


def test_absence_checks_input(con):
    ok = T.iso(D + timedelta(days=3))
    for kind, since, until, reason in (("vacation", "", ok, "Причина"), ("sick", "", "", "Причина"),
                                       ("sick", T.iso(D - timedelta(days=1)), ok, "Причина"),
                                       ("sick", ok, T.iso(D), "Причина"), ("sick", "", ok, " "),
                                       ("sick", "", T.iso(D + timedelta(days=500)), "Причина")):
        with pytest.raises(T.TaskError):
            LD.set_absence(con, 1, D, 9, kind, since, until, reason)
    with pytest.raises(T.TaskError):
        LD.set_absence(con, 77, D, 9, "sick", "", ok, "Причина")
