"""API «Домового». Читает готовую базу; ничего не пересчитывает, кроме переобучения весов."""
from __future__ import annotations

import json
import math
import os
import re
import threading
from datetime import date as date_cls, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError

from domovoy import config, store
from domovoy.learn import weights as learn
from domovoy.rank import explain, score
from domovoy.real.districts import inspector_districts
from domovoy.real import holidays as calendar_watch
from domovoy.scope.level import IN_APARTMENT
from domovoy.topics import TOPICS, TOPIC_NAMES

ROOT = Path(__file__).resolve().parent.parent
F = config.FEATURES
MODES = {"fixed": "f", "learned": "l"}
SCOPES = ("apartment", "entrance", "house", "network")
CHANNELS = [
    {"code": "portal", "name": "Портал"}, {"code": "dispatch", "name": "Диспетчерская"},
    {"code": "email", "name": "Электронная почта"}, {"code": "social", "name": "Соцсети"},
    {"code": "uk_journal", "name": "Журнал УК"},
]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ADDRESS_WORDS = re.compile(r"[^\W_]+")
# обращение по имени в начале ответа: в наборе это псевдоним заявителя, показывать его незачем
GREETING = re.compile(r"^\s*Уважаем\w+(?:\s*\(ая\))?\s+[^!,.\n]{0,90}[!,]\s*")
# Индексы, без которых запросы «на дату» читают таблицы целиком. Те же — в store.save;
# здесь они досоздаются для баз, собранных раньше.
INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_hd_date ON house_daily(date)",
    "CREATE INDEX IF NOT EXISTS ix_hd_house ON house_daily(house_id, date)",
    "CREATE INDEX IF NOT EXISTS ix_pd_house ON pair_daily(house_id, date)",
    "CREATE INDEX IF NOT EXISTS ix_pd_date ON pair_daily(date)",
    "CREATE INDEX IF NOT EXISTS ix_ap_house ON appeals(house_id, registered_at)",
    "CREATE INDEX IF NOT EXISTS ix_ap_reg ON appeals(registered_at)",
    "CREATE INDEX IF NOT EXISTS ix_ap_id ON appeals(appeal_id)",
    "CREATE INDEX IF NOT EXISTS ix_ap_channel ON appeals(channel, registered_at)",
    "CREATE INDEX IF NOT EXISTS ix_ap_topic ON appeals(topic, registered_at)",
    "CREATE INDEX IF NOT EXISTS ix_inc_house ON incidents(house_id)",
    "CREATE INDEX IF NOT EXISTS ix_nl_inc ON net_links(incident_id)",
    "CREATE INDEX IF NOT EXISTS ix_uk_date ON uk_daily(date)",
    "CREATE INDEX IF NOT EXISTS ix_insp_house ON inspections(house_id, date)",
)


def clean(o):
    """Приводит ответ к честному JSON: numpy → обычные типы, NaN/бесконечность → null."""
    if o is None or isinstance(o, (str, bool, int)):
        return o
    if isinstance(o, float):
        return float(o) if math.isfinite(o) else None
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if isinstance(o, np.generic):
        return clean(o.item())
    if isinstance(o, np.ndarray):
        return [clean(v) for v in o.tolist()]
    if o is pd.NA or o is pd.NaT:
        return None
    if isinstance(o, (datetime, date_cls)):
        return o.isoformat()
    return str(o)


def J(content, status: int = 200) -> Response:
    return Response(json.dumps(clean(content), ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                    status_code=status, media_type="application/json")


def _s(v) -> str | None:
    return v if isinstance(v, str) and v else None


def _r(v, nd: int = 3) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, nd) if math.isfinite(v) else None


def _i(v) -> int | None:
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None


def create_app(data_dir: str | Path | None = None, city_key: str | None = None) -> FastAPI:
    data_dir = Path(data_dir or os.environ.get("DOMOVOY_DATA") or ROOT / "data" / "demo")
    if not (data_dir / "domovoy.db").exists():
        raise RuntimeError(f"Нет базы {data_dir / 'domovoy.db'} — сначала выполните сборку (run.ps1 build)")
    eng = create_engine(store.db_url(data_dir), connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_con, _):
        cur = dbapi_con.cursor()
        cur.execute("PRAGMA cache_size = -65536")
        cur.execute("PRAGMA temp_store = MEMORY")
        cur.close()

    # Описание API (/docs, /openapi.json) наружу не отдаём
    app = FastAPI(title="Домовой", docs_url=None, redoc_url=None, openapi_url=None)
    write_lock = threading.Lock()

    allowed_hosts = {"127.0.0.1", "localhost", "[::1]", "::1"}
    allowed_hosts |= {h.strip().lower() for h in (os.environ.get("DOMOVOY_ALLOWED_HOSTS") or "").split(",") if h.strip()}
    if os.environ.get("DOMOVOY_TESTING") == "1":
        allowed_hosts.add("testserver")

    def _hostname(value: str) -> str:
        value = (value or "").strip().lower()
        if value.startswith("["):                       # IPv6 в квадратных скобках
            return value.split("]", 1)[0] + "]"
        return value.rsplit(":", 1)[0] if ":" in value else value

    @app.middleware("http")
    async def _origin_guard(request: Request, call_next):
        # 1) Сервер отвечает только на свои имена: подмена адреса через DNS не даёт чужому сайту читать API.
        host = _hostname(request.headers.get("host") or "")
        if host not in allowed_hosts:
            return JSONResponse({"detail": "Недопустимый адрес сервера. Разрешённые имена задаются в DOMOVOY_ALLOWED_HOSTS."},
                                status_code=403)
        # 2) Изменяющие запросы принимаются только со своих страниц.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and _hostname(origin.split("://", 1)[-1]) not in allowed_hosts:
                return JSONResponse({"detail": "Запрос с чужого сайта отклонён"}, status_code=403)
            if (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
                return JSONResponse({"detail": "Запрос с чужого сайта отклонён"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'")
        return response

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError):
        parts = []
        for e in exc.errors():
            loc = [str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path")]
            parts.append((".".join(loc) + ": " if loc else "") + str(e.get("msg", "неверное значение")))
        return JSONResponse({"detail": "Неверный запрос — " + "; ".join(parts)[:400]}, status_code=422)

    def q(sql: str, **params) -> pd.DataFrame:
        with eng.connect() as con:
            return pd.read_sql(text(sql), con, params=params)

    def qs(sql: str, **params) -> pd.DataFrame:
        """Для таблиц, которые в маленькой базе могут оказаться пустыми без нужных колонок."""
        try:
            return q(sql, **params)
        except (OperationalError, pd.errors.DatabaseError):
            return pd.DataFrame()

    def ex(sql: str, **params) -> None:
        with write_lock, eng.begin() as con:
            con.execute(text(sql), params)

    with eng.begin() as con:
        for stmt in INDEXES:
            try:
                con.execute(text(stmt))
            except OperationalError:
                pass

    meta = {r.key: json.loads(r.value) for r in q("SELECT key, value FROM meta").itertuples()}
    d_min, d_max = date_cls.fromisoformat(meta["date_min"]), date_cls.fromisoformat(meta["date_max"])
    houses = q("SELECT * FROM houses").set_index("house_id")
    # карта области есть у настоящих данных, когда рядом лежат границы округов и дома записаны за этими округами
    from domovoy.real import geomap
    region_map = meta.get("kind") == "real" and geomap.available() and bool(
        set(houses["district"].dropna().unique()) & {r["name"] for r in geomap.regions()["items"]})
    house_ids = set(int(i) for i in houses.index)

    def the_date(d: str | None) -> str:
        if d is None or d == "":
            return d_max.isoformat()
        try:
            if not DATE_RE.match(d):
                raise ValueError
            v = date_cls.fromisoformat(d)
        except ValueError:
            raise HTTPException(422, "Дата должна быть в формате ГГГГ-ММ-ДД")
        if not d_min <= v <= d_max:
            raise HTTPException(422, f"Дата вне диапазона {d_min} — {d_max}")
        return v.isoformat()

    def the_mode(mode: str) -> str:
        if mode not in MODES:
            raise HTTPException(422, "mode: fixed или learned")
        return MODES[mode]

    def the_scope(v) -> str:
        return v if v in SCOPES else "house"

    def shift(d: str, n: int) -> str:
        return (date_cls.fromisoformat(d) + timedelta(days=n)).isoformat()

    def rows(sql: str, **params) -> list:
        """Без pandas: для запросов, которые идут на каждое движение ползунка."""
        with eng.connect() as con:
            return con.execute(text(sql), params).all()

    def dicts(sql: str, **params) -> list[dict]:
        with eng.connect() as con:
            return [dict(r) for r in con.execute(text(sql), params).mappings()]

    house_info = {int(r.Index): (r.address, r.district, r.uk_name, str(r.uk_id))
                  for r in houses[["address", "district", "uk_name", "uk_id"]].itertuples()}
    house_addresses = {hid: " ".join(ADDRESS_WORDS.findall(str(info[0]).casefold().replace("ё", "е")))
                       for hid, info in house_info.items()}
    weights_cache: dict = {}

    def weights_table() -> dict:
        """Веса читаются один раз и перечитываются после переобучения."""
        if not weights_cache:
            manual, auto = {}, {}
            for kind, month, feature, weight, bias, n_marks in rows(
                    "SELECT kind, month, feature, weight, bias, n_marks FROM weights ORDER BY rowid"):
                tgt = manual if kind == "manual" else auto
                m = tgt.setdefault(str(month), {"w": {}, "bias": float(bias), "n": int(n_marks or 0)})
                m["w"][feature] = float(weight)
            weights_cache.update(manual=manual, auto=auto)
        return weights_cache

    def weights_at(d: str, mode: str = "learned") -> tuple[dict, float, int, str]:
        start = dict(config.START_WEIGHTS), config.BIAS, 0, d_min.isoformat()
        if mode == "fixed":
            return start
        t = weights_table()
        for kind in ("manual", "auto"):
            months = [m for m in t[kind] if m <= d]
            if months:
                m = max(months)
                e = t[kind][m]
                return {**config.START_WEIGHTS, **e["w"]}, e["bias"], e["n"], m
        return start

    def inspected_set(d: str, since: str | None = None) -> set[int]:
        if since:
            r = rows("SELECT DISTINCT house_id FROM inspections WHERE date > :a AND date <= :d", a=since, d=d)
        else:
            r = rows("SELECT DISTINCT house_id FROM inspections WHERE date <= :d", d=d)
        return {int(x[0]) for x in r if x[0] is not None}

    def territories(request: Request) -> set[str] | None:
        """Территории, закреплённые за пользователем (их ставит проверка входа); None — без ограничений."""
        t = getattr(request.state, "territories", None)
        return set(t) if t else None

    def check_territory(request: Request, house_id: int) -> None:
        own = territories(request)
        if own is not None and house_info[house_id][1] not in own:
            raise HTTPException(403, "Этот дом не входит в закреплённые за вами территории")

    def ranking_rows(d: str, sfx: str, district=None, uk_id=None, topic=None, status=None, own=None) -> list[tuple]:
        """Все дома на дату по порядку мест: (house_id, risk, rank, status, top, scope, base_rank)."""
        out = rows(f"SELECT house_id, risk_{sfx}, rank_{sfx}, status_{sfx}, top_{sfx}, scope_{sfx}, base_rank "
                   f"FROM house_daily WHERE date = :d ORDER BY rank_{sfx}, house_id", d=d)
        if own is not None:
            out = [r for r in out if house_info[r[0]][1] in own]
        if district:
            out = [r for r in out if house_info[r[0]][1] == district]
        if uk_id not in (None, ""):
            out = [r for r in out if house_info[r[0]][3] == str(uk_id)]
        if topic:
            out = [r for r in out if r[4] == topic]
        if status:
            out = [r for r in out if r[3] == status]
        return out

    def rank_items(page: list[tuple], d: str, sfx: str, mode: str) -> list[dict]:
        if not page:
            return []
        idlist = ",".join(str(int(r[0])) for r in page)
        w, _, _, _ = weights_at(d, mode)
        pcol = "p_fixed" if sfx == "f" else "p_learned"
        top: dict[int, dict] = {}
        for r in dicts(f"SELECT * FROM pair_daily WHERE date = :d AND house_id IN ({idlist})", d=d):
            cur = top.get(r["house_id"])
            if cur is None or (r[pcol] or 0) > (cur[pcol] or 0):
                top[r["house_id"]] = r
        spark: dict[int, list] = {}
        for hid, risk in rows(f"SELECT house_id, risk_{sfx} FROM house_daily WHERE house_id IN ({idlist}) "
                              "AND date > :a AND date <= :d ORDER BY house_id, date", a=shift(d, -30), d=d):
            spark.setdefault(hid, []).append(_r(risk, 2) or 0.0)
        week = dict(rows(f"SELECT house_id, risk_{sfx} FROM house_daily WHERE house_id IN ({idlist}) AND date = :d",
                         d=max(shift(d, -7), d_min.isoformat())))
        insp = inspected_set(d)
        out = []
        for hid, risk, rank, status, topic, scope, base_rank in page:
            hid = int(hid)
            address, district, uk_name, _ = house_info[hid]
            s = spark.get(hid) or [0.0]
            pts = [s[0]] * (30 - len(s)) + s[-30:]  # ровно 30 точек, по одной на день
            risk = _r(risk, 2) or 0.0
            topic = _s(topic)
            out.append({
                "rank": int(rank), "house_id": hid, "address": address, "district": district, "uk_name": uk_name,
                "risk": risk, "delta7": round(risk - (_r(week.get(hid), 2) or 0.0), 2),
                "status": status, "scope": the_scope(scope),
                "top_topic": topic, "top_topic_name": TOPIC_NAMES.get(topic),
                "reason": explain.short_reason(top[hid], w) if hid in top else "Обращений по дому в пределах нормы",
                "spark": pts, "baseline_rank": _i(base_rank), "inspected": hid in insp,
            })
        return out

    # ------------------------------------------------------------------ meta
    uk_list = q("SELECT uk_id, name FROM uks ORDER BY name").to_dict("records")

    @app.get("/api/meta")
    def get_meta(request: Request):
        own = territories(request)
        all_districts = sorted(houses["district"].unique().tolist())
        work_districts = []
        if (inspector_id := getattr(request.state, "inspector_id", None)) is not None:
            with eng.connect() as con:
                work_districts = inspector_districts(con, inspector_id)
        return J({
            "city": meta["city"], "date_min": meta["date_min"], "date_max": meta["date_max"],
            "houses": meta["houses"], "appeals": meta["appeals"], "k": meta["k"],
            "districts": [x for x in all_districts if own is None or x in own],
            "territories": sorted(own) if own is not None else [], "all_districts": all_districts,
            "work_districts": work_districts,
            "uks": uk_list, "topics": store.TOPIC_META,
            "features": [{"code": f, "label": config.FEATURE_LABELS[f]} for f in F],
            "channels": CHANNELS,
            "kind": meta.get("kind", "demo"), "city_key": city_key,
            # настоящие данные: карта области по границам округов (спека 5, пункт 13); вымышленный город — схема
            "has_map": bool(meta.get("has_map", True)) or region_map,
            "map_kind": "region" if region_map else "scheme",
            "has_proof": (data_dir / "proof.json").exists(), "notes": meta.get("notes", []),
            "protocols": meta.get("protocols"),
        })

    # --------------------------------------------------------------- ranking
    @app.get("/api/ranking")
    def get_ranking(request: Request, date: str | None = None, district: str | None = None, uk_id: str | None = None,
                    topic: str | None = None, status: str | None = None, mode: str = "learned",
                    limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                    q: str = Query("", max_length=160)):
        d, sfx = the_date(date), the_mode(mode)
        allr = ranking_rows(d, sfx, district, uk_id, topic, status, own=territories(request))
        terms = ADDRESS_WORDS.findall(q.casefold().replace("ё", "е"))
        if terms:
            allr = [r for r in allr if all(term in house_addresses[r[0]] for term in terms)]
        return J({"date": d, "total": len(allr), "items": rank_items(allr[offset:offset + limit], d, sfx, mode)})

    @app.get("/api/plan")
    def get_plan(request: Request, date: str | None = None, visits: int = Query(20, ge=1, le=200), mode: str = "learned"):
        d, sfx = the_date(date), the_mode(mode)
        insp = inspected_set(d, since=shift(d, -60))
        page = [r for r in ranking_rows(d, sfx, own=territories(request))
                if r[3] in config.STATUS_FLAGGED and r[5] != "network" and int(r[0]) not in insp][:visits]
        groups: dict[str, list] = {}
        for it in rank_items(page, d, sfx, mode):
            groups.setdefault(it["district"], []).append(it)
        return J({"date": d, "visits": visits,
                  "groups": [{"district": k, "items": v} for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1]))]})

    # ------------------------------------------------------------------- map
    def build_map_static() -> dict:
        """Схема города из координат домов: кварталы-районы, оси улиц между двумя рядами домов.

        Генератор кладёт дома по обе стороны горизонтальной улицы, улицы — равномерно по высоте района,
        районы — одинаковыми клетками. Границы районов и оси улиц здесь восстановлены из этого, без
        обращения к генератору; при другой раскладке получится просто рамка вокруг домов.
        """
        h = houses.reset_index()
        top = 14.0  # место над верхним рядом районов под подписи
        lines = []  # (район, улица, y оси, x0, x1)
        for (district, street), g in h.groupby(["district", "street"], sort=True):
            y0, y1 = float(g["y"].min()), float((g["y"] + g["h"]).max())
            hh = float(g["h"].median())
            axis = (y0 + y1) / 2 if y1 - y0 > 1.5 * hh else y1 + 6.0
            label = str(g["address"].iloc[0]).split(",")[0].strip() or str(street)
            lines.append((district, label, axis, float(g["x"].min()), float((g["x"] + g["w"]).max())))
        by_d: dict[str, list] = {}
        for ln in lines:
            by_d.setdefault(ln[0], []).append(ln)
        # общий размер клетки района: шаг улиц × число улиц, ширина — по самому широкому ряду домов
        heights = []
        for ls in by_d.values():
            ys = sorted(ln[2] for ln in ls)
            gaps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 1]
            if gaps:
                heights.append(min(gaps) * len(ys))
        cell_h = float(np.median(heights)) if heights else 0.0
        cell_w = max((max(ln[4] for ln in ls) - min(ln[3] for ln in ls)) for ls in by_d.values()) + 28.0
        districts, streets = [], []
        for name, ls in sorted(by_d.items()):
            g = h[h["district"] == name]
            hx0, hx1 = float(g["x"].min()), float((g["x"] + g["w"]).max())
            hy0, hy1 = float(g["y"].min()), float((g["y"] + g["h"]).max())
            ys = sorted(ln[2] for ln in ls)
            half = cell_h / (2 * len(ys)) if cell_h else 0.0
            y0 = min(hy0 - 8.0, ys[0] - half) if half else hy0 - 14.0
            y1 = max(hy1 + 8.0, ys[-1] + half) if half else hy1 + 14.0
            cx = (hx0 + hx1) / 2
            x0, x1 = min(hx0 - 8.0, cx - cell_w / 2), max(hx1 + 8.0, cx + cell_w / 2)
            districts.append({"name": name, "x": round(x0, 1), "y": round(y0 + top, 1), "w": round(x1 - x0, 1),
                              "h": round(y1 - y0, 1)})
            for _, label, axis, _, _ in ls:
                streets.append({"name": label, "x1": round(x0 + 6, 1), "y1": round(axis + top, 1),
                                "x2": round(x1 - 6, 1), "y2": round(axis + top, 1)})
        min_x = min(d["x"] for d in districts) - 12.0
        min_y = min(d["y"] for d in districts) - 12.0 - top
        dx, dy = -min(0.0, min_x), -min(0.0, min_y)  # при отрицательных координатах сдвигаем всё в плюс
        for d in districts:
            d["x"], d["y"] = round(d["x"] + dx, 1), round(d["y"] + dy, 1)
        for st in streets:
            st["x1"], st["x2"] = round(st["x1"] + dx, 1), round(st["x2"] + dx, 1)
            st["y1"], st["y2"] = round(st["y1"] + dy, 1), round(st["y2"] + dy, 1)
        return {
            "width": round(max(d["x"] + d["w"] for d in districts) + 12.0, 1),
            "height": round(max(d["y"] + d["h"] for d in districts) + 12.0, 1),
            "districts": districts, "streets": streets,
            "houses": [{"house_id": int(r.house_id), "x": round(float(r.x) + dx, 1),
                        "y": round(float(r.y) + top + dy, 1), "w": float(r.w), "h": float(r.h),
                        "address": r.address} for r in h.itertuples(index=False)],
        }

    map_static = J(build_map_static()).body

    @app.get("/api/map/static")
    def get_map_static():
        return Response(map_static, media_type="application/json")

    def net_incidents(d: str, active_days: int = 10) -> list[dict]:
        n = qs("SELECT * FROM net_incidents WHERE detected_at <= :d AND last >= :a ORDER BY detected_at DESC",
               d=d, a=shift(d, -active_days))
        out = []
        for r in n.itertuples(index=False):
            hs = sorted({int(h) for h, s in json.loads(r.house_starts) if s <= d})
            out.append({"net_id": r.net_id, "kind": r.kind, "node_id": str(r.node_id), "topic": r.topic,
                        "topic_name": TOPIC_NAMES.get(r.topic), "started": r.started, "last": min(r.last, d),
                        "houses": hs, "appeals": int(r.appeals)})
        return out

    @app.get("/api/map")
    def get_map(request: Request, date: str | None = None, mode: str = "learned"):
        d, sfx = the_date(date), the_mode(mode)
        own = territories(request)
        hs = [{"house_id": int(h), "risk": _r(risk, 2) or 0.0, "status": status, "scope": the_scope(scope)}
              for h, risk, status, scope in rows(
                  f"SELECT house_id, risk_{sfx}, status_{sfx}, scope_{sfx} FROM house_daily WHERE date = :d", d=d)
              if own is None or house_info[int(h)][1] in own]
        return J({"date": d, "houses": hs, "networks": net_incidents(d)})

    @app.get("/api/networks")
    def get_networks(date: str | None = None):
        return J(net_incidents(the_date(date), 30))

    @app.get("/api/uks")
    def get_uks(date: str | None = None):
        d = the_date(date)
        u = qs("SELECT * FROM uk_daily WHERE date = (SELECT MAX(date) FROM uk_daily WHERE date <= :d)", d=d)
        if u.empty:
            return J([])
        names = q("SELECT uk_id, name FROM uks").set_index("uk_id")["name"]
        u["name"] = u["uk_id"].map(names).fillna("").astype(str)
        u = u.sort_values("ratio", ascending=False, na_position="last")
        return J([{
            "uk_id": r.uk_id, "name": r.name or f"УК № {r.uk_id}", "houses": _i(r.houses) or 0,
            "ratio": _r(r.ratio, 3), "prob_worse": _r(r.prob_worse, 3), "reopen_share": _r(r.reopen_share, 3),
            "median_close_days": _r(r.median_close_days, 1), "flag": bool(_i(r.flag)),
        } for r in u.itertuples(index=False)])

    # ----------------------------------------------------------------- house
    has_answers = "answer" in set(qs("SELECT name FROM pragma_table_info('appeals')").get("name", []))
    group_names = {r.code: r.name for r in qs("SELECT code, name FROM r_groups").itertuples()}
    has_protocols = not qs("SELECT 1 AS x FROM r_protocols LIMIT 1").empty

    def house_protocols(house_id: int, d: str) -> list[dict]:
        if not has_protocols:
            return []
        return dicts("SELECT p.protocol_id, p.date, p.article, p.basis, p.subject_kind, p.org_raw, p.decision, "
                     "p.fine, p.paid, p.appealed, l.confidence FROM r_protocol_houses l "
                     "JOIN r_protocols p ON p.protocol_id = l.protocol_id "
                     "WHERE l.house_id = :h AND p.date <= :d ORDER BY p.date DESC", h=house_id, d=d)

    def appeal_json(a: pd.DataFrame) -> list[dict]:
        out = []
        for r in a.itertuples(index=False):
            t1 = _s(r.topic) or "other"
            topics = [{"topic": t1, "name": TOPIC_NAMES.get(t1, t1), "conf": _r(r.conf) or 0.0}]
            if _s(r.topic2) and r.topic2 != t1:
                topics.append({"topic": r.topic2, "name": TOPIC_NAMES.get(r.topic2, r.topic2), "conf": _r(r.conf2) or 0.0})
            hid = _i(r.house_id)
            try:
                terms = json.loads(r.terms) if _s(r.terms) else []
            except ValueError:
                terms = []
            out.append({
                "appeal_id": int(r.appeal_id), "registered_at": r.registered_at, "channel": r.channel,
                "text": _s(r.text) or "", "raw_address": _s(r.raw_address),
                "house_id": hid if hid in house_ids else None,
                "address": houses.at[hid, "address"] if hid in house_ids else None,
                "addr_confidence": _r(r.addr_confidence) or 0.0, "topics": topics, "terms": terms,
                "facts": {
                    "duration_days": _i(r.f_duration), "place": _s(r.f_place), "repeat": bool(_i(r.f_repeat)),
                    "danger": bool(_i(r.f_danger)), "vulnerable": bool(_i(r.f_vulnerable)),
                    "escalation": bool(_i(r.f_escalation)), "blames_uk": bool(_i(r.f_blames_uk)),
                },
                "incident_id": _i(r.incident_id), "duplicate_of": _i(r.duplicate_of),
                "relevant": bool(_i(r.relevant)),
            })
            if has_answers:        # настоящие данные: ответ ведомства и тема из источника
                out[-1].update({"answer": GREETING.sub("", _s(r.answer) or "", count=1), "subject": _s(r.subject), "subsubject": _s(r.subsubject),
                                "agency": _s(r.agency), "group": _s(r.group_code),
                                "group_name": group_names.get(_s(r.group_code))})
        return out

    def check_house(house_id: int) -> None:
        if house_id not in house_ids:
            raise HTTPException(404, "Такого дома нет в справочнике")

    @app.get("/api/houses/{house_id}")
    def get_house(request: Request, house_id: int, date: str | None = None, mode: str = "learned"):
        check_house(house_id)
        check_territory(request, house_id)
        d, sfx = the_date(date), the_mode(mode)
        pcol = "p_fixed" if sfx == "f" else "p_learned"
        h = houses.loc[house_id]
        w, _, _, _ = weights_at(d, mode)
        today = dicts("SELECT * FROM house_daily WHERE date = :d AND house_id = :h", d=d, h=house_id)
        if not today:
            if meta.get("kind") != "real":
                raise HTTPException(404, "По этому дому нет расчёта на выбранную дату")
            # в большой базе хранятся только дни с риском или обращениями; остальные — спокойный дом
            row = {f"risk_{sfx}": 0.0, f"status_{sfx}": "норма", f"scope_{sfx}": "house", f"rank_{sfx}": 0}
        else:
            row = today[0]
        pairs = dicts("SELECT * FROM pair_daily WHERE date = :d AND house_id = :h", d=d, h=house_id)
        pairs.sort(key=lambda r: -(r[pcol] or 0))
        pair_items, reasons, checklist = [], [], []
        for i, r in enumerate(pairs):
            if i == 0:
                reasons = explain.reasons(r, w)
                checklist = list(TOPICS[r["topic"]].checklist) if r["topic"] in TOPICS else []
            pair_items.append({
                "topic": r["topic"], "topic_name": TOPIC_NAMES.get(r["topic"], r["topic"]),
                "p": round(float(r[pcol]), 3),
                "status": config.status_of(float(r[pcol])), "scope": the_scope(r["scope"]),
                "contributions": explain.contributions(r, w),
            })
        # инциденты дома по состоянию на дату
        end = d + "T23:59:59"
        parts: dict[int, dict] = {}
        for iid, reg, voice, apt, person, entrance, f_entrance in rows(
                "SELECT incident_id, registered_at, voice_id, apartment, person_key, entrance, f_entrance FROM appeals "
                "WHERE house_id = :h AND registered_at <= :e AND incident_id IS NOT NULL", h=house_id, e=end):
            g = parts.setdefault(int(iid), {"n": 0, "last": "", "voices": set(), "apts": set(), "people": set(),
                                            "entr": set()})
            g["n"] += 1
            g["last"] = max(g["last"], reg or "")
            if voice is not None:
                g["voices"].add(voice)
            if apt is not None:
                g["apts"].add(apt)
            if person is not None:
                g["people"].add(person)
            e = _i(entrance) if _i(entrance) is not None else _i(f_entrance)
            if e is not None:
                g["entr"].add(e)
        try:
            net_known = {int(i): n for i, n in rows(
                "SELECT l.incident_id, l.net_id FROM incidents i JOIN net_links l ON l.incident_id = i.incident_id "
                "WHERE i.house_id = :h AND l.known_from <= :d", h=house_id, d=d)}
        except OperationalError:
            net_known = {}
        incidents = []
        for r in dicts("SELECT * FROM incidents WHERE house_id = :h AND started <= :e ORDER BY started DESC",
                       h=house_id, e=end):
            iid = int(r["incident_id"])
            g = parts.get(iid)
            if g is None:
                continue
            entr = sorted(g["entr"])
            units = max(len(g["apts"]), len(g["people"]))
            topic = r["topic"]
            if iid in net_known:
                sc = "network"
            elif units <= 1:
                sc = "apartment" if topic in IN_APARTMENT else "house"
            elif len(entr) >= 2:
                sc = "house"
            else:
                sc = "entrance" if (len(entr) == 1 or units < 3) else "house"
            closed = r.get("closed_at")
            incidents.append({
                "incident_id": iid, "topic": topic, "topic_name": TOPIC_NAMES.get(topic, topic),
                "started": r["started"], "last": g["last"] or r["started"], "appeals": g["n"],
                "voices": len(g["voices"]), "apartments": len(g["apts"]), "entrances": entr, "scope": sc,
                "reopened": _i(r.get("reopened_from")) is not None,
                "closed_at": closed if isinstance(closed, str) and closed <= end else None,
                "net_id": net_known.get(iid),
            })
        k = config.TOP_K
        warm_from = shift(d_min.isoformat(), 60)
        history, first_flagged = [], {"domovoy": None, "baseline_top": None, "baseline_threshold": None}
        for day, risk, cnt, rnk, st, base_rank in rows(
                f"SELECT date, risk_{sfx}, count30, rank_{sfx}, status_{sfx}, base_rank FROM house_daily "
                "WHERE house_id = :h AND date <= :d ORDER BY date", h=house_id, d=d):
            cnt = _i(cnt) or 0
            history.append({"date": day, "risk": _r(risk, 2) or 0.0, "baseline_count": cnt})
            if day < warm_from:        # первые 60 дней окна ещё не заполнены — как и в метриках
                continue
            # «заметил» = статус «риск» и выше, как в сравнении тревог в отчёте
            if first_flagged["domovoy"] is None and st in config.STATUS_FLAGGED:
                first_flagged["domovoy"] = day
            if first_flagged["baseline_top"] is None and (base_rank or k + 1) <= k and cnt > 0:
                first_flagged["baseline_top"] = day
            if first_flagged["baseline_threshold"] is None and cnt >= config.BASELINE_THRESHOLD:
                first_flagged["baseline_threshold"] = day
        rules = qs("SELECT * FROM precursors WHERE month = (SELECT MAX(month) FROM precursors WHERE month <= :d)", d=d)
        recent = {i["topic"] for i in incidents if i["started"][:10] > shift(d, -config.PRECURSOR_WINDOW_DAYS)
                  and i["scope"] != "network"}
        precursors = []
        for r in rules.itertuples(index=False):
            if r.a in recent and r.a in TOPIC_NAMES and r.b in TOPIC_NAMES:
                precursors.append({
                    "from_name": TOPIC_NAMES[r.a], "to_name": TOPIC_NAMES[r.b], "lift": float(r.lift),
                    "text": (f"После темы «{TOPIC_NAMES[r.a]}» в домах города тема «{TOPIC_NAMES[r.b]}» приходит "
                             f"в {r.lift:.1f} раза чаще обычного, как правило через {int(r.median_lag)} дн. "
                             f"({int(r.support)} случаев)"),
                })
        uk_id = _i(h["uk_id"])
        uk = qs("SELECT * FROM uk_daily WHERE uk_id = :u AND date = (SELECT MAX(date) FROM uk_daily WHERE date <= :d)",
                u=uk_id, d=d)
        ukr = uk.iloc[0].to_dict() if len(uk) else {}
        insp = q("SELECT date, result, note, source FROM inspections WHERE house_id = :h AND date <= :d ORDER BY date DESC",
                 h=house_id, d=d)
        passport = {c: (None if c not in h.index or pd.isna(h[c]) else h[c])
                    for c in ["year", "series", "floors", "entrances", "apartments", "roof", "elevator", "gas",
                              "heat_node", "water_section"]}
        if meta.get("kind") == "real":      # паспорта домов в наборах нет: условные значения сборки не показываем
            passport = {c: None for c in passport}
        for c in ("elevator", "gas"):
            if passport[c] is not None and not isinstance(passport[c], str):
                passport[c] = bool(passport[c])
        return J({
            "house_id": house_id, "address": h["address"], "district": h["district"], "passport": passport,
            "uk": {"uk_id": uk_id, "name": h["uk_name"], "ratio": _r(ukr.get("ratio"), 2),
                   "flag": bool(_i(ukr.get("flag"))), "prob_worse": _r(ukr.get("prob_worse"), 3),
                   "reopen_share": _r(ukr.get("reopen_share"), 3),
                   "median_close_days": _r(ukr.get("median_close_days"), 1), "houses": _i(ukr.get("houses"))},
            "risk": _r(row[f"risk_{sfx}"], 2) or 0.0, "status": row[f"status_{sfx}"],
            "scope": the_scope(row[f"scope_{sfx}"]),
            "rank": int(row[f"rank_{sfx}"]), "inspected": bool(len(insp)),
            "reasons": reasons, "checklist": checklist, "pairs": pair_items, "incidents": incidents,
            "history": history,
            "precursors": precursors, "first_flagged": first_flagged,
            "inspections": insp.fillna("").to_dict("records"),
            "protocols": house_protocols(house_id, d),
        })

    @app.get("/api/houses/{house_id}/appeals")
    def get_house_appeals(request: Request, house_id: int, date: str | None = None, topic: str | None = None,
                          limit: int = Query(100, ge=1, le=500)):
        check_house(house_id)
        check_territory(request, house_id)
        d = the_date(date)
        sql = "SELECT * FROM appeals WHERE house_id = :h AND registered_at <= :e"
        if topic:
            sql += " AND topic = :t"
        a = q(sql + " ORDER BY registered_at DESC LIMIT :n", h=house_id, e=d + "T23:59:59", t=topic, n=limit)
        return J(appeal_json(a))

    # --------------------------------------------------------------- appeals
    @app.get("/api/appeals")
    def get_appeals(request: Request, date: str | None = None, channel: str | None = None, topic: str | None = None,
                    uncertain: bool = False, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                    appeal_id: int | None = Query(None, ge=1, le=9_007_199_254_740_991)):
        d = the_date(date)
        where = "registered_at <= :e"
        if channel:
            where += " AND channel = :c"
        if topic:
            where += " AND topic = :t"
        if uncertain:
            where += " AND (uncertain = 1 OR confident_address = 0)"
        p = dict(e=d + "T23:59:59", c=channel, t=topic)
        if appeal_id is not None:
            where += " AND appeal_id = :appeal_id"
            p["appeal_id"] = appeal_id
        own = territories(request)
        if own is not None:
            # обращения домов своих территорий; без дома — только если территория известна из источника
            names = sorted(own)
            keys = ", ".join(f":own{i}" for i in range(len(names)))
            p.update({f"own{i}": n for i, n in enumerate(names)})
            where += f" AND (house_id IN (SELECT house_id FROM houses WHERE district IN ({keys}))"
            where += f" OR (house_id IS NULL AND municipality IN ({keys})))" if has_answers else ")"
        total = int(q(f"SELECT COUNT(*) AS n FROM appeals WHERE {where}", **p)["n"].iloc[0])
        a = q(f"SELECT * FROM appeals WHERE {where} ORDER BY registered_at DESC LIMIT :n OFFSET :o",
              n=limit, o=offset, **p)
        return J({"total": total, "items": appeal_json(a)})

    @app.post("/api/appeals/{appeal_id}/correct")
    def correct(appeal_id: int, topic: str = Body(..., embed=True)):
        if topic not in TOPICS:
            raise HTTPException(422, "Неизвестная тема")
        if q("SELECT 1 AS x FROM appeals WHERE appeal_id = :i", i=appeal_id).empty:
            raise HTTPException(404, "Такого обращения нет")
        ex("INSERT INTO corrections (appeal_id, topic, created_at) VALUES (:i, :t, :c)",
           i=appeal_id, t=topic, c=datetime.now().isoformat(timespec="seconds"))
        ex("UPDATE appeals SET topic = :t, conf = 1.0, uncertain = 0, relevant = :r, topic2 = NULL WHERE appeal_id = :i",
           t=topic, r=int(TOPICS[topic].inspectable), i=appeal_id)
        return {"ok": True}

    # ------------------------------------------------------------ new topics
    @app.get("/api/topics/new")
    def new_topics(date: str | None = None):
        d = the_date(date)
        t = qs("SELECT * FROM new_topics WHERE as_of = (SELECT MAX(as_of) FROM new_topics WHERE as_of <= :d)", d=d)
        if t.empty or t["as_of"].iloc[0] < shift(d, -31):
            return J([])
        names = qs("SELECT cluster_id, name FROM topic_names").drop_duplicates("cluster_id", keep="last")
        names = dict(zip(names["cluster_id"], names["name"]))
        return J([{
            "cluster_id": r.cluster_id, "size": int(r.size), "growth30": int(r.growth30), "first_seen": r.first_seen,
            "terms": json.loads(r.terms), "examples": json.loads(r.examples), "districts": json.loads(r.districts),
            "name": names.get(r.cluster_id),
        } for r in t.sort_values("size", ascending=False).itertuples(index=False)])

    @app.post("/api/topics/new/{cluster_id}/name")
    def name_topic(cluster_id: str, name: str = Body(..., embed=True)):
        name = name.strip()
        if not name:
            raise HTTPException(422, "Название не может быть пустым")
        if qs("SELECT 1 AS x FROM new_topics WHERE cluster_id = :c LIMIT 1", c=cluster_id).empty:
            raise HTTPException(404, "Такой группы нет")
        ex("INSERT INTO topic_names (cluster_id, name) VALUES (:c, :n)", c=cluster_id, n=name[:80])
        return {"ok": True}

    # ------------------------------------------------------------- learning
    @app.post("/api/houses/{house_id}/inspection")
    def add_inspection(request: Request, house_id: int, date: str = Body(...), result: str = Body(...),
                       note: str = Body("")):
        check_house(house_id)
        check_territory(request, house_id)
        d = the_date(date)
        if result not in learn.RESULT_Y:
            raise HTTPException(422, "result: confirmed, partial или rejected")
        p = q("SELECT * FROM pair_daily WHERE date = :d AND house_id = :h ORDER BY p_learned DESC LIMIT 1",
              d=d, h=house_id)
        feats = {f: (_r(p[f].iloc[0], 4) or 0.0) if len(p) else 0.0 for f in F}
        ex("INSERT INTO inspections (house_id, date, result, note, source, topic, features) "
           "VALUES (:h, :d, :r, :n, 'user', :t, :f)", h=house_id, d=d, r=result, n=(note or "")[:500],
           t=_s(p["topic"].iloc[0]) if len(p) else None, f=json.dumps(feats))
        return {"ok": True}

    def weight_items(cur: dict, before: dict | None = None) -> list[dict]:
        if before is None:
            return [{"feature": f, "label": config.FEATURE_LABELS[f], "start": config.START_WEIGHTS[f],
                     "current": round(float(cur[f]), 3)} for f in F]
        return [{"feature": f, "label": config.FEATURE_LABELS[f], "before": round(float(before[f]), 3),
                 "after": round(float(cur[f]), 3)} for f in F]

    @app.get("/api/learn/weights")
    def get_weights(date: str | None = None):
        d = the_date(date)
        w, _, n, month = weights_at(d)
        return J({"month": month, "items": weight_items(w), "n_marks": n})

    @app.post("/api/learn/refit")
    def refit():
        d = d_max.isoformat()
        before, _, _, _ = weights_at(d)
        m = q("SELECT result, features FROM inspections")
        rows = []
        for r, f in zip(m["result"], m["features"]):
            if not isinstance(f, str) or r not in learn.RESULT_Y:
                continue
            try:
                feats = json.loads(f)
            except ValueError:
                continue
            rows.append({**{k: (_r(feats.get(k), 6) or 0.0) for k in F}, "y": learn.RESULT_Y[r]})
        w, b = learn.fit(pd.DataFrame(rows, columns=[*F, "y"]), config.START_WEIGHTS, config.BIAS)
        if not all(math.isfinite(float(w[f])) for f in F) or not math.isfinite(float(b)):
            w, b = dict(config.START_WEIGHTS), config.BIAS
        since = shift(d, -30)
        # всё одной транзакцией: либо новые веса и пересчитанный месяц, либо ничего
        with write_lock, eng.begin() as con:
            con.execute(text("DELETE FROM weights WHERE kind = 'manual'"))
            con.execute(text("INSERT INTO weights (month, feature, weight, bias, n_marks, kind) "
                             "VALUES (:m, :f, :w, :b, :n, 'manual')"),
                        [dict(m=since, f=f, w=float(w[f]), b=float(b), n=len(rows)) for f in F])
            pairs = pd.read_sql(text("SELECT rowid AS rid, * FROM pair_daily WHERE date >= :s"), con, params=dict(s=since))
            if len(pairs):
                pairs[F] = pairs[F].fillna(0.0)
                pairs["p_learned"] = score.pair_prob(pairs, w, b).round(4)
                ids = np.array(sorted(house_ids))
                con.execute(text("UPDATE pair_daily SET p_learned = :p WHERE rowid = :r"),
                            [dict(p=float(p), r=int(r)) for p, r in zip(pairs["p_learned"], pairs["rid"])])
                upd = []
                for day, g in pairs.groupby("date"):
                    hr = score.house_risk(g.rename(columns={"p_learned": "p"})[["house_id", "topic", "scope", "p"]], ids)
                    upd += [dict(risk=float(r.risk), rank=int(r.rank), status=r.status, top=_s(r.top_topic),
                                 scope=the_scope(r.scope), d=day, h=int(r.house_id))
                            for r in hr.itertuples(index=False)]
                con.execute(text("UPDATE house_daily SET risk_l = :risk, rank_l = :rank, status_l = :status, "
                                 "top_l = :top, scope_l = :scope WHERE house_id = :h AND date = :d"), upd)
            weights_cache.clear()
        return J({"n_marks": len(rows), "items": weight_items(w, before)})

    # ----------------------------------------------------------------- proof
    @app.get("/api/proof")
    def proof():
        p = data_dir / "proof.json"
        if not p.exists():
            raise HTTPException(404, "Отчёт о качестве ещё не собран")
        try:
            return J(json.loads(p.read_text(encoding="utf-8")))
        except ValueError:
            raise HTTPException(503, "Отчёт о качестве сейчас пересобирается — обновите страницу через минуту")

    from api.portal import register_portal
    register_portal(app, eng, write_lock, houses, meta, d_max, weights_at, J,
                    cookie_name=f"domovoy_token_{city_key}" if city_key else "domovoy_token")

    from api.ai_settings import register_ai
    register_ai(app, J)

    from api.real_orgs import register_orgs
    register_orgs(app, J, data_dir)

    from api.real_calendar import register as register_calendar
    register_calendar(app, SimpleNamespace(
        J=J, require=lambda request, roles: app.state.require_user(request, allowed_roles=roles),
        ADMINS=("administrator", "admin")))

    # спека 5, пункт 1: производственный календарь подтягивается сам, без участия человека
    # Запуск сервера сеть не ждёт: первый проход расписания делает сам фоновый поток. В тестах и при
    # DOMOVOY_CALENDAR_WATCH=0 поток не запускается — наружу никто не ходит.
    if os.environ.get("DOMOVOY_TESTING") != "1" and os.environ.get("DOMOVOY_CALENDAR_WATCH", "1") != "0":
        calendar_watch.start_watch()

    # спека 5, пункт 11: файлы к заявкам (фото/документы предписаний к «Не решено»)
    from api.real_files import register as register_files
    register_files(app, SimpleNamespace(
        app=app, eng=eng, write_lock=write_lock, J=J, meta=meta, data_dir=str(data_dir),
        require_user=lambda request, roles: app.state.require_user(request, allowed_roles=roles),
        STAFF=("worker", "administrator", "admin")))

    # спека 5, пункт 13: карта области — границы округов и дома по настоящим координатам
    if region_map:
        from api.real_map import register as register_map
        register_map(app, SimpleNamespace(
            eng=eng, write_lock=write_lock, J=J,
            require=lambda request, roles: app.state.require_user(request, allowed_roles=roles),
            STAFF=("worker", "administrator", "admin")))

    app.state.data_dir = str(data_dir)
    from api.real_tasks import register_tasks
    register_tasks(app, eng, write_lock, J, meta, d_max)

    # спека 5, пункт 8б: история заявок и решений внутри дома
    from api.real_houses import register as register_houses
    register_houses(app, eng, write_lock, J, meta, d_max)

    from api.real_answers import register_answers
    register_answers(app, eng, write_lock, J, meta, d_max)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
    def api_unknown(rest: str):
        raise HTTPException(404, "Такого адреса в API нет")

    dist = ROOT / "web" / "dist"
    if (dist / "index.html").exists():
        if (dist / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
        root = dist.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            # Путь проверяется как текст ДО обращения к диску: обратная косая черта, двоеточие или ведущая
            # косая превращают его в сетевой путь Windows или путь на другом диске.
            safe = bool(path) and not any(ch in path for ch in ("\\", ":", "\0")) and not path.startswith("/") \
                and ".." not in path.split("/")
            if safe:
                f = (root / path).resolve()
                if f.is_file() and root in f.parents:
                    return FileResponse(f)
            # index.html не кэшируем: после пересборки интерфейса браузер сразу берёт новые файлы
            return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        @app.get("/", include_in_schema=False)
        def no_ui():
            return J({"detail": "Интерфейс не собран: выполните .\\run.ps1 all (или npm run build в папке web). "
                                "API работает: /api/meta"})

    return app


def load_env_file(path: Path | None = None) -> None:
    """Читает файл .env в корне проекта. Уже заданные переменные окружения не перезаписываются."""
    path = path or ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def app_factory():
    """Один город, если он задан в DOMOVOY_DATA; иначе все собранные города с переключателем."""
    load_env_file()
    if os.environ.get("DOMOVOY_DATA"):
        return create_app()
    from api.cities import city_router
    return city_router(ROOT / "data")
