"""API справочника «улица → район» (спека 4). Только администратору: добавить, изменить, убрать улицу."""
from __future__ import annotations

from fastapi import Body, HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import districts as DS


def refresh_tasks(con) -> int:
    """Проставить район открытым заявкам заново — после правки справочника."""
    if "street" not in {r[1] for r in con.execute(text("PRAGMA table_info(houses)"))}:
        return 0
    where = DS.lookup(con)
    n = 0
    for tid, mun, street, old in con.execute(text(
            "SELECT t.task_id, t.municipality, h.street, t.district FROM t_tasks t JOIN houses h ON h.house_id = t.house_id "
            "WHERE t.status IN ('review', 'assigned', 'in_work', 'unknown')")).fetchall():
        new = where.get(mun, street)
        if new != old:
            con.execute(text("UPDATE t_tasks SET district = :d WHERE task_id = :t"), {"d": new, "t": tid})
            n += 1
    return n


def register(app, ctx) -> None:
    @app.get("/api/real/districts")
    def listing(request: Request, municipality: str = Query(""), district: str = Query(""), q: str = Query(""),
                limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            DS.ensure(con)
            rows = [dict(r) for r in con.execute(text(
                "SELECT municipality, street_key, street_name, district, also, source, updated_at FROM t_street_districts "
                "ORDER BY municipality, street_name")).mappings()]
            names = DS.districts_of(con)
            total_all, empty_all = len(rows), sum(1 for r in rows if not r["district"])
            needle = DS.norm_street(q) if q.strip() else ""
            if municipality:
                rows = [r for r in rows if r["municipality"] == municipality]
            if district == "-":
                rows = [r for r in rows if not r["district"]]
            elif district:
                rows = [r for r in rows if r["district"] == district]
            if needle:
                rows = [r for r in rows if all(w in r["street_key"] for w in needle.split())]
            for r in rows:
                r["also"] = [x for x in (r["also"] or "").split(";") if x]
                r["manual"] = r.pop("source") == "manual"
            return ctx.J({"total": len(rows), "items": rows[offset:offset + limit], "municipalities": sorted(names),
                          "districts": names, "all": total_all, "without_district": empty_all})
        return ctx.write(run)

    @app.get("/api/real/districts/names")
    def names(request: Request):
        """Какие районы есть в каких муниципалитетах — для формы инспектора."""
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            DS.ensure(con)
            return ctx.J({"districts": DS.districts_of(con)})
        return ctx.write(run)

    @app.post("/api/real/districts")
    def save(request: Request, municipality: str = Body(...), street_name: str = Body(...), district: str | None = Body(None)):
        sess = ctx.require(request, ctx.ADMINS)

        def run(con, today):
            DS.ensure(con)
            try:
                row = DS.upsert(con, municipality.strip(), street_name, district, int(sess["user_id"]))
            except ValueError as e:
                raise HTTPException(422, str(e))
            return {**row, "tasks_updated": refresh_tasks(con)}
        return ctx.J({"ok": True, **ctx.write(run)})

    @app.post("/api/real/districts/delete")
    def delete(request: Request, municipality: str = Body(...), street_key: str = Body(...)):
        ctx.require(request, ctx.ADMINS)

        def run(con, today):
            DS.ensure(con)
            if not DS.remove(con, municipality, street_key):
                raise HTTPException(404, "Такой улицы в справочнике нет")
            return {"tasks_updated": refresh_tasks(con)}
        return ctx.J({"ok": True, **ctx.write(run)})
