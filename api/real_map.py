"""API карты области (спека 5, пункт 13): границы округов и дома в готовых координатах.

Сотрудникам (инспектор, администратор, админ). Наружу сервер не ходит: границы и адресные точки лежат в
core/domovoy/real/geo/, координаты домов считаются один раз и хранятся в таблице t_house_geo.
"""
from __future__ import annotations

import threading

from fastapi import HTTPException, Query, Request
from sqlalchemy import text

from domovoy.real import geomap as G

RISK = ("риск", "системная")          # «дом в зоне риска»


def register(app, ctx) -> None:
    seen = {"houses": None}
    ready_lock = threading.Lock()

    def prepare() -> None:
        """Координаты домов — при первом обращении к карте и когда в базе появились новые дома."""
        if not G.available():
            raise HTTPException(404, "Геоданные области не собраны: выполните scripts/build_geo.py")
        with ready_lock:
            with ctx.eng.connect() as con:
                now = tuple(con.execute(text("SELECT COUNT(*), COALESCE(MAX(house_id), 0) FROM houses")).one())
            if seen["houses"] == now:
                return
            with ctx.write_lock, ctx.eng.begin() as con:
                G.ensure(con)
            seen["houses"] = now

    def has_table(con, name: str) -> bool:
        return bool(con.execute(text("SELECT 1 FROM sqlite_master WHERE name = :n"), {"n": name}).first())

    def open_by_house(con) -> dict[int, int]:
        if not has_table(con, "t_tasks"):
            return {}
        marks = ",".join(f"'{s}'" for s in G.OPEN)
        return {int(h): int(n) for h, n in con.execute(text(
            f"SELECT house_id, COUNT(*) FROM t_tasks WHERE status IN ({marks}) AND house_id IS NOT NULL GROUP BY house_id"))}

    def risk_by_house(con) -> dict[int, tuple[float, str]]:
        cols = {r[1] for r in con.execute(text("PRAGMA table_info(house_daily)"))}
        if not {"risk_l", "status_l"} <= cols:
            return {}
        return {int(h): (float(r or 0.0), str(s or "")) for h, r, s in con.execute(text(
            "SELECT house_id, risk_l, status_l FROM house_daily WHERE date = (SELECT MAX(date) FROM house_daily)"))}

    @app.get("/api/real/map/regions")
    def regions(request: Request):
        """Границы 22 округов, по каждому — открытые заявки, дома в зоне риска и число домов."""
        ctx.require(request, ctx.STAFF)
        prepare()
        reg = G.regions()
        own = sorted(getattr(request.state, "territories", None) or [])
        with ctx.eng.connect() as con:
            opened, risk = open_by_house(con), risk_by_house(con)
            stat = {r["name"]: {"houses": 0, "open_tasks": 0, "risk_houses": 0} for r in reg["items"]}
            placed = set()
            for hid, region in con.execute(text("SELECT house_id, region FROM t_house_geo")):
                s = stat.get(region)
                if s is None:
                    continue
                placed.add(int(hid))
                s["houses"] += 1
                s["open_tasks"] += opened.get(int(hid), 0)
                s["risk_houses"] += int(risk.get(int(hid), (0, ""))[1] in RISK)
            # заявки без дома на карте считаем по округу самой заявки
            if has_table(con, "t_tasks"):
                marks = ",".join(f"'{s}'" for s in G.OPEN)
                for hid, mun, n in con.execute(text(
                        f"SELECT house_id, municipality, COUNT(*) FROM t_tasks WHERE status IN ({marks}) GROUP BY house_id, municipality")):
                    if (hid is None or int(hid) not in placed) and mun in stat:
                        stat[mun]["open_tasks"] += int(n)
            cov = G.coverage(con)
        names = {r["name"] for r in reg["items"]}
        return ctx.J({
            "width": reg["width"], "height": reg["height"], "attribution": G.ATTRIBUTION,
            "home": [t for t in own if t in names],
            "regions": [{"name": r["name"], "d": r["d"], "cx": r["cx"], "cy": r["cy"], "box": r["box"], **stat[r["name"]]}
                        for r in reg["items"]],
            "coverage": cov,
        })

    @app.get("/api/real/map/houses")
    def houses(request: Request, region: str = Query("")):
        """Дома округа (или всей области, если округ не задан) точками: x, y и вид положения."""
        ctx.require(request, ctx.STAFF)
        prepare()
        names = {r["name"] for r in G.regions()["items"]}
        if region and region not in names:
            raise HTTPException(404, "Такого округа на карте нет")
        with ctx.eng.connect() as con:
            opened, risk = open_by_house(con), risk_by_house(con)
            # без JOIN: у таблицы houses нет индекса по номеру дома, соединение на 9 тысячах домов идёт секунды
            info = {int(h): (a, d) for h, a, d in con.execute(text("SELECT house_id, address, district FROM houses"))}
            rows = con.execute(text(
                "SELECT house_id, x, y, kind, place, region FROM t_house_geo " + ("WHERE region = :r " if region else "") +
                "ORDER BY house_id"), {"r": region}).fetchall()
        out = []
        for hid, x, y, kind, place, reg_name in rows:
            if int(hid) not in info:
                continue
            address, mun = info[int(hid)]
            item = {"house_id": int(hid), "x": x, "y": y, "address": address, "kind": kind}
            if opened.get(int(hid)):
                item["open_tasks"] = opened[int(hid)]
            if int(hid) in risk:
                item["risk"], item["status"] = round(risk[int(hid)][0], 1), risk[int(hid)][1]
            if place and place != reg_name:
                item["place"] = place
            if kind != "house":
                item["note"] = G.APPROX[kind]
            elif mun != reg_name:
                item["note"] = f"в данных дом записан за «{mun}», по адресу найден здесь"
            if not region:
                item["region"] = reg_name
            out.append(item)
        return ctx.J({"region": region or None, "houses": out})
