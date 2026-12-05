"""Нагрузка инспекторов (спека 4, часть 4): обзор, история, сигналы, переброс, отсутствие.

Главное правило переброса: перебрасывается новое, а не залежавшееся. Сама система переносит только
заявки, назначенные не раньше двух дней назад, не начатые и не закреплённые, и не больше двух раз.
Администратор руками переносит любые открытые заявки — с причиной.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from . import tasks as T

REBALANCE_GAP = 1.0        # выравниваем, если разница загрузки больше одного дня работы
FRESH_DAYS = 2             # «свежая» заявка: назначена не раньше двух дней назад
MAX_AUTO_MOVES = 2
BURNING_DAYS = 7


def _open(con, where: str = "", params: dict | None = None) -> list[dict]:
    return [dict(r) for r in con.execute(text(
        "SELECT * FROM t_tasks WHERE status IN ('assigned', 'in_work', 'unknown')" + (f" AND {where}" if where else "")), params or {}).mappings()]


def movable(t: dict, today: date) -> bool:
    """Можно ли перенести заявку автоматически."""
    assigned = T.day(t.get("assigned_at"))
    return (t["status"] == "assigned" and assigned is not None and (today - assigned).days <= FRESH_DAYS
            and not T.is_pinned(t, today) and int(t.get("moves") or 0) < MAX_AUTO_MOVES)


def _move(con, t: dict, to: int, today: date, actor_id: int | None, source: str, reason: str, auto: bool) -> None:
    con.execute(text("UPDATE t_tasks SET assignee_id = :u, planned_on = NULL, moves = moves + :m, cant_comment = NULL, "
                     "cant_at = NULL WHERE task_id = :t"), {"u": to, "m": 1 if auto else 0, "t": t["task_id"]})
    T.log_event(con, int(t["task_id"]), "moved", actor_id, source, reason, from_user=t.get("assignee_id"), to_user=to, today=today)


def reassign(con, ids: list[int], to: int | None, reason: str, today: date, actor_id: int) -> dict:
    """Перенос руками: любые открытые заявки, причина обязательна. to пусто — в распределение, мимо прежнего инспектора."""
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise T.TaskError("Напишите причину переноса", 422)
    want = sorted({int(i) for i in ids})
    if not want:
        raise T.TaskError("Отметьте хотя бы одну заявку", 422)
    rows = _open(con, f"task_id IN ({', '.join(map(str, want))})")
    if not rows:
        raise T.TaskError("Среди отмеченных нет открытых заявок")
    insp = {i.user_id: i for i in T.inspectors(con, today)}
    moved = 0
    full: list[dict] = []            # не переданы: у нового инспектора на день выезда уже три выезда

    def fits(t: dict, uid: int) -> bool:
        vp = T.day(t.get("visit_planned"))
        if t["status"] != "in_work" or vp is None or vp < today or not T.day_is_full(con, uid, vp, t, today):
            return True
        full.append({"task_id": int(t["task_id"]), "address": t.get("address"), "date": T.iso(vp), "name": insp[uid].name})
        return False

    if to is not None:
        target = insp.get(int(to))
        if not target:
            raise T.TaskError("Такого инспектора нет", 404)
        if target.absent:
            raise T.TaskError("Этот инспектор отмечен отсутствующим — выберите другого")
        for t in rows:
            if int(t["assignee_id"] or 0) != target.user_id and fits(t, target.user_id):
                _move(con, t, target.user_id, today, actor_id, "manual", reason[:500], auto=False)
                moved += 1
    else:
        for t in rows:
            pool = [i for i in insp.values() if not i.absent and i.user_id != int(t["assignee_id"] or 0)]
            if not pool:
                raise T.TaskError("Некому передать: на месте нет других инспекторов")
            pick = T.distribute([{"task_id": t["task_id"], "house_id": None, "class": t["class"], "severity": t["severity"],
                                  "points": int(t["points_manual"] or t["points"])}], pool)
            if not fits(t, pick[0][1]):
                continue
            _move(con, t, pick[0][1], today, actor_id, "manual", reason[:500], auto=False)
            moved += 1
    return {"moved": moved, "skipped": len(want) - moved - len(full), "full": full, "limit": T.VISITS_PER_DAY}


def rebalance(con, today: date, actor_id: int | None = None, dry_run: bool = False) -> dict:
    """Выровнять загрузку: от самого загруженного к самому свободному, только свежие заявки, начиная с поздних по сроку."""
    insp = [i for i in T.inspectors(con, today) if not i.absent]
    if len(insp) < 2:
        return {"moved": 0, "moves": [], "gap_before": 0.0, "gap_after": 0.0}
    load = {i.user_id: float(i.load) for i in insp}
    cap = {i.user_id: max(i.capacity, 1) for i in insp}
    names = {i.user_id: i.name for i in insp}
    pool: dict[int, list[dict]] = {u: [] for u in load}
    for t in _open(con):
        if int(t["assignee_id"] or 0) in pool and movable(t, today):
            pool[int(t["assignee_id"])].append(t)
    for lst in pool.values():
        lst.sort(key=lambda t: (t.get("due_at") or "", t["task_id"]), reverse=True)

    def days(u):
        return load[u] / cap[u]

    def gap():
        return max(days(u) for u in load) - min(days(u) for u in load)

    before, moves = gap(), []
    for _ in range(2000):
        hi, lo = max(load, key=lambda u: (days(u), -u)), min(load, key=lambda u: (days(u), u))
        if days(hi) - days(lo) <= REBALANCE_GAP or not pool[hi]:
            break
        t = pool[hi][0]
        pts = int(t["points_manual"] or t["points"])
        if (load[hi] - pts) / cap[hi] < (load[lo] + pts) / cap[lo] - REBALANCE_GAP:      # перенос перевернул бы перекос
            pool[hi].pop(0)
            continue
        pool[hi].pop(0)
        load[hi] -= pts
        load[lo] += pts
        moves.append({"task_id": int(t["task_id"]), "from": hi, "from_name": names[hi], "to": lo, "to_name": names[lo], "points": pts})
        if not dry_run:
            _move(con, t, lo, today, actor_id, "system", "выравнивание загрузки", auto=True)
    return {"moved": len(moves), "moves": moves, "gap_before": round(before, 1), "gap_after": round(gap(), 1)}


def set_inspector(con, user_id: int, today: date, actor_id: int, capacity: int | None = None, absent: bool | None = None,
                  districts: list[str] | None = None) -> dict:
    """Норма и отсутствие. При отсутствии свежие неначатые заявки расходятся по остальным;
    начатые, закреплённые и старые остаются — их список возвращается администратору."""
    insp = {i.user_id: i for i in T.inspectors(con, today, with_load=False)}
    me = insp.get(int(user_id))
    if not me:
        raise T.TaskError("Такого инспектора нет", 404)
    if capacity is not None and not 1 <= int(capacity) <= 20:
        raise T.TaskError("Норма — от 1 до 20 баллов в день", 422)
    cap = int(capacity) if capacity is not None else me.capacity
    ab = bool(absent) if absent is not None else me.absent
    con.execute(text("INSERT INTO t_inspectors (user_id, capacity, absent) VALUES (:u, :c, :a) "
                     "ON CONFLICT(user_id) DO UPDATE SET capacity = excluded.capacity, absent = excluded.absent"),
                {"u": int(user_id), "c": cap, "a": int(ab)})
    if absent is not None:                                 # «вернулся» или отметка без срока: срок и причина снимаются
        con.execute(text("UPDATE t_inspectors SET absent_kind = NULL, absent_from = NULL, absent_until = NULL, "
                         "absent_reason = NULL WHERE user_id = :u"), {"u": int(user_id)})
    if districts is not None:                              # районы большого города — необязательное поле, только для отбора
        clean = sorted({" ".join(str(d).split()) for d in districts if str(d).strip()})
        if clean:
            # район можно указать, только если за инспектором закреплён муниципалитет, где районы есть
            from . import districts as DS                  # noqa: PLC0415
            DS.ensure(con)
            own = [t.strip() for t in str(con.execute(text("SELECT district FROM portal_users WHERE user_id = :u"),
                                                     {"u": int(user_id)}).scalar() or "").split(";") if t.strip()]
            names = DS.districts_of(con)
            allowed = {d for m in own for d in names.get(m, [])}
            if not allowed:
                raise T.TaskError("Район указывают, только если за инспектором закреплён муниципалитет, в котором есть районы "
                                  "(например, Калининград)", 422)
            if not set(clean) <= allowed:
                raise T.TaskError("Этих районов нет в муниципалитетах инспектора: " + ", ".join(sorted(set(clean) - allowed)), 422)
        con.execute(text("UPDATE t_inspectors SET districts = :d WHERE user_id = :u"), {"d": ";".join(clean) or None, "u": int(user_id)})
    saved = con.execute(text("SELECT districts FROM t_inspectors WHERE user_id = :u"), {"u": int(user_id)}).scalar() or ""
    out = {"user_id": int(user_id), "capacity": cap, "absent": ab, "moved": 0, "left": [],
           "districts": [d for d in saved.split(";") if d]}
    if absent and not me.absent:
        mine = _open(con, "assignee_id = :u", {"u": int(user_id)})
        fresh = [t for t in mine if movable(t, today)]
        others = [i for i in T.inspectors(con, today) if not i.absent and i.user_id != int(user_id)]
        if others and fresh:
            batch = [{"task_id": t["task_id"], "house_id": None, "class": t["class"], "severity": t["severity"],
                      "points": int(t["points_manual"] or t["points"])} for t in fresh]
            by_id = {int(t["task_id"]): t for t in fresh}
            for tid, uid, _ in T.distribute(batch, others):
                _move(con, by_id[tid], uid, today, actor_id, "system", "инспектор отсутствует", auto=True)
                out["moved"] += 1
            fresh_ids = set(by_id)
        else:
            fresh_ids = set()
        out["left"] = [int(t["task_id"]) for t in mine if int(t["task_id"]) not in fresh_ids]
    return out


def set_absence(con, user_id: int, today: date, actor_id: int, kind: str, date_from, date_until, reason: str,
                dry_run: bool = False) -> dict:
    """Отсутствие по уважительной причине или больничный: срок и причина обязательны.

    На эти дни инспектор не получает новых заявок — они расходятся по остальным, как будто его нет.
    Заявки, которые у него уже есть, остаются за ним (передать их можно обычным переносом), а его выезды,
    назначенные на дни отсутствия, отменяются: заявка возвращается в «у инспектора» с причиной в истории.
    dry_run — только посчитать, что произойдёт."""
    me = {i.user_id: i for i in T.inspectors(con, today, with_load=False)}.get(int(user_id))
    if not me:
        raise T.TaskError("Такого инспектора нет", 404)
    if kind not in T.ABSENCE_KINDS:
        raise T.TaskError("Выберите вид отсутствия: уважительная причина или больничный", 422)
    since, until = T.day(str(date_from or "")[:10] or T.iso(today)), T.day(str(date_until or "")[:10] or None)
    if since is None or until is None:
        raise T.TaskError("Укажите, по какой день инспектор отсутствует", 422)
    if since < today:
        raise T.TaskError("Первый день отсутствия не может быть в прошлом", 422)
    if until < since:
        raise T.TaskError("Последний день отсутствия не может быть раньше первого", 422)
    if (until - since).days > T.ABSENCE_MAX_DAYS:
        raise T.TaskError("Срок отсутствия слишком большой", 422)
    reason = " ".join((reason or "").split())
    if len(reason) < 3 and not dry_run:
        raise T.TaskError("Напишите причину отсутствия", 422)
    why = f"{T.ABSENCE_KINDS[kind].lower()}: {reason}" if reason else T.ABSENCE_KINDS[kind].lower()
    cancelled = T.cancel_visits(con, int(user_id), since, until, today, actor_id, why, dry_run=dry_run)
    mine = _open(con, "assignee_id = :u", {"u": int(user_id)})
    if not dry_run:
        con.execute(text(
            "INSERT INTO t_inspectors (user_id, capacity, absent, absent_kind, absent_from, absent_until, absent_reason) "
            "VALUES (:u, :c, 1, :k, :a, :b, :r) ON CONFLICT(user_id) DO UPDATE SET absent = 1, absent_kind = excluded.absent_kind, "
            "absent_from = excluded.absent_from, absent_until = excluded.absent_until, absent_reason = excluded.absent_reason"),
            {"u": int(user_id), "c": me.capacity, "k": kind, "a": T.iso(since), "b": T.iso(until), "r": reason[:500]})
    return {"user_id": int(user_id), "kind": kind, "kind_name": T.ABSENCE_KINDS[kind], "from": T.iso(since), "until": T.iso(until),
            "active": since <= today, "cancelled": cancelled, "left": len(mine),
            "others": sum(1 for i in T.inspectors(con, today, with_load=False) if not i.absent and i.user_id != int(user_id))}


def overview(con, today: date) -> list[dict]:
    """Строка на инспектора: загрузка, состав, закрыто за 7 и 30 дней, закреплённые, «срок горит», «не успеваю»."""
    out = []
    open_rows = _open(con)
    done = {int(r[0]): r for r in con.execute(text(
        "SELECT assignee_id, SUM(done_at > :w), SUM(CASE WHEN done_at > :w THEN COALESCE(points_manual, points) ELSE 0 END), "
        "COUNT(*), SUM(COALESCE(points_manual, points)) FROM t_tasks WHERE status = 'done' AND done_at > :m GROUP BY assignee_id"),
        {"w": T.iso(today - timedelta(days=7)), "m": T.iso(today - timedelta(days=30))}) if r[0] is not None}
    extra = {int(r[0]): {"territories": r[1], "districts": r[2]} for r in con.execute(text(
        "SELECT u.user_id, u.district, i.districts FROM portal_users u LEFT JOIN t_inspectors i ON i.user_id = u.user_id"))}
    for i in T.inspectors(con, today):
        mine = [t for t in open_rows if int(t["assignee_id"] or 0) == i.user_id]
        planned = T.plan(mine, i.capacity, today)
        today_pts = sum(r["pts"] for r in planned if r["bucket"] == "today")
        left = [(T.day(t["due_at"]) - today).days for t in mine if t.get("due_at")]
        d = done.get(i.user_id)
        out.append({
            "user_id": i.user_id, "name": i.name, "capacity": i.capacity, "absent": i.absent, "away": i.away,
            "districts": [d for d in (extra.get(i.user_id, {}).get("districts") or "").split(";") if d],
            "territories": [d for d in (extra.get(i.user_id, {}).get("territories") or "").split(";") if d],
            "points": i.load, "days": round(i.load / max(i.capacity, 1), 1), "tasks": len(mine),
            "by_class": {k: int(i.by_class.get(k, 0)) for k in ("paper", "simple", "survey", "heavy")},
            "in_work": sum(1 for t in mine if t["status"] == "in_work"),
            "unknown": sum(1 for t in mine if t["status"] == "unknown"),
            "pinned": sum(1 for r in planned if r["pinned"]),
            "burning": sum(1 for x in left if 0 <= x <= BURNING_DAYS), "overdue": sum(1 for x in left if x < 0),
            "cant": sum(1 for t in mine if t.get("cant_comment")),
            "today_points": today_pts, "overloaded": today_pts > i.capacity,
            "movable": sum(1 for t in mine if movable(t, today)),
            "done_week": int(d[1] or 0) if d else 0, "done_week_points": int(d[2] or 0) if d else 0,
            "done_month": int(d[3] or 0) if d else 0, "done_month_points": int(d[4] or 0) if d else 0,
        })
    return out


def signals(con, today: date, limit: int = 100) -> dict:
    """Что требует внимания администратора: «не успеваю», «срок горит», просроченные."""
    rows = _open(con)
    cant = sorted([t for t in rows if t.get("cant_comment")], key=lambda t: (t.get("cant_at") or "", t["task_id"]), reverse=True)
    with_due = [(t, (T.day(t["due_at"]) - today).days) for t in rows if t.get("due_at")]
    burning = sorted([t for t, n in with_due if 0 <= n <= BURNING_DAYS], key=lambda t: (t["due_at"], t["task_id"]))
    overdue = sorted([t for t, n in with_due if n < 0], key=lambda t: (t["due_at"], t["task_id"]))
    # день выезда прошёл, а инспектор не отметил итог: забыл или не приехал — разбираться администратору
    unknown = sorted([t for t in rows if t["status"] == "unknown"], key=lambda t: (t.get("visit_planned") or "", t["task_id"]))
    return {"unknown": unknown[:limit], "cant": cant[:limit], "burning": burning[:limit], "overdue": overdue[:limit],
            "counts": {"unknown": len(unknown), "cant": len(cant), "burning": len(burning), "overdue": len(overdue)}}


def visits(con, today: date, days: int = 30) -> dict:
    """Выезд к 4-му дню: доля выездов в срок и среднее ожидание от передачи до выезда."""
    rows = con.execute(text("SELECT promoted_at, visit_due, visited_at FROM t_tasks WHERE visit_due IS NOT NULL AND promoted_at >= :d"),
                       {"d": T.iso(today - timedelta(days=days))}).fetchall()
    on_time = late = 0
    waits = []
    for promoted, due, visited in rows:
        if visited:
            waits.append((T.day(visited) - T.day(promoted)).days)
            if visited <= due:
                on_time += 1
            else:
                late += 1
        elif T.day(due) < today:
            late += 1                                   # срок выезда прошёл, выезда не было
    judged = on_time + late
    return {"on_time": on_time, "late": late, "waiting": len(rows) - judged,
            "share": round(on_time / judged, 3) if judged else None,
            "avg_wait_days": round(sum(waits) / len(waits), 1) if waits else None, "target_days": T.VISIT_DAYS, "period_days": days}


def history(con, today: date, days: int = 30) -> list[dict]:
    """Загрузка по дням, восстановленная по датам заявок: открыто на конец дня и закрыто за день (в баллах, по всем инспекторам)."""
    start = today - timedelta(days=days - 1)
    rows = con.execute(text("SELECT assigned_at, done_at, status, COALESCE(points_manual, points) FROM t_tasks "
                            "WHERE assigned_at IS NOT NULL")).fetchall()
    out = []
    for n in range(days):
        d = T.iso(start + timedelta(days=n))
        opened = sum(int(p) for a, dn, st, p in rows if a <= d and (st in T.OPEN or (dn and dn > d)))
        closed = sum(int(p) for a, dn, st, p in rows if dn == d)
        out.append({"date": d, "points_open": opened, "points_done": closed})
    return out


def snapshot(con, today: date) -> None:
    """Снимок загрузки на сегодня в t_load_daily (перезаписывает строку дня)."""
    for r in overview(con, today):
        d = con.execute(text("SELECT COUNT(*), COALESCE(SUM(COALESCE(points_manual, points)), 0) FROM t_tasks WHERE status = 'done' "
                             "AND assignee_id = :u AND done_at = :d"), {"u": r["user_id"], "d": T.iso(today)}).first()
        con.execute(text(
            "INSERT INTO t_load_daily (date, user_id, points_open, tasks_open, n_paper, n_simple, n_survey, n_heavy, points_done, tasks_done) "
            "VALUES (:d, :u, :po, :to, :a, :b, :c, :e, :pd, :td) ON CONFLICT(date, user_id) DO UPDATE SET points_open = excluded.points_open, "
            "tasks_open = excluded.tasks_open, n_paper = excluded.n_paper, n_simple = excluded.n_simple, n_survey = excluded.n_survey, "
            "n_heavy = excluded.n_heavy, points_done = excluded.points_done, tasks_done = excluded.tasks_done"),
            {"d": T.iso(today), "u": r["user_id"], "po": r["points"], "to": r["tasks"], "a": r["by_class"]["paper"],
             "b": r["by_class"]["simple"], "c": r["by_class"]["survey"], "e": r["by_class"]["heavy"], "pd": int(d[1]), "td": int(d[0])})


def flood(con, today: date, n: int = 5000) -> dict:
    """Сцена для показа: «утром пришло n заявок». Берёт прошлые обращения, которых ещё нет среди заявок,
    и заводит их сегодняшним днём на рассмотрение. Писем не отправляет."""
    ac = T._columns(con, "appeals")
    grp = "a.group_code" if "group_code" in ac else "NULL"
    mun = "COALESCE(a.municipality, h.district)" if "municipality" in ac else "h.district"
    addr = "COALESCE(h.address, a.raw_address)" if "address" in T._columns(con, "houses") else "a.raw_address"
    rows = con.execute(text(
        f"SELECT a.appeal_id, a.house_id, {mun} AS municipality, {grp} AS group_code, a.topic, a.channel, a.text, {addr} AS address, "
        f"{'h.street' if 'street' in T._columns(con, 'houses') else 'NULL'} AS street "
        f"FROM appeals a LEFT JOIN houses h ON h.house_id = a.house_id WHERE a.appeal_id NOT IN (SELECT appeal_id FROM t_tasks) "
        f"AND a.day < :d ORDER BY a.day DESC, a.appeal_id DESC LIMIT :n"), {"d": T.iso(today), "n": int(n)}).mappings().all()
    demo = T.rules()["demo_groups"]
    from . import districts as DS                      # noqa: PLC0415
    DS.ensure(con)
    where = DS.lookup(con)
    batch = []
    for r in rows:
        a = dict(r, day=T.iso(today))
        a["group_code"] = a["group_code"] or demo.get(a.get("topic") or "other", "other")
        a["district"] = where.get(a.get("municipality"), a.pop("street", None))
        batch.append({**T.TASK_DEFAULTS, **T.new_task(a)})
    if batch:
        con.execute(text(T.INSERT_TASK), batch)
    return {"created": len(batch), "in_scope": sum(1 for t in batch if not t["out_of_scope"])}
