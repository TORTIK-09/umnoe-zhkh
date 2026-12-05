"""API спеки 3: рейтинг управляющих компаний.

Страница рейтинга — готовый отчёт (web/dist/rating.html), в который вшиваются данные. Отдаётся только
после входа и только администраторам: общая проверка входа не пускает к /api/real/orgs другие роли.
Таблицы o_* лежат либо в базе города (после полной сборки), либо рядом в uk-rating.sqlite3
(python -m domovoy.real.org_build --city <база> --out <папка города>/uk-rating.sqlite3).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]


def register_orgs(app, J, data_dir: Path) -> None:
    def source() -> Path | None:
        for p in (Path(data_dir) / "domovoy.db", Path(data_dir) / "uk-rating.sqlite3"):
            if not p.exists():
                continue
            with closing(sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'o_proof'").fetchone():
                    return p
        return None

    @app.get("/api/real/orgs/page")
    def page():
        from domovoy.real.org_report import DATA_TAG, report_data      # noqa: PLC0415
        db_path = source()
        template = ROOT / "web" / "dist" / "rating.html"
        if db_path is None:
            raise HTTPException(404, "Рейтинг компаний для этого города ещё не посчитан")
        if not template.exists():
            raise HTTPException(503, "Страница рейтинга не собрана: выполните npm run build в папке web")
        html = template.read_text(encoding="utf-8")
        if html.count(DATA_TAG) != 1:
            raise HTTPException(503, "Страница рейтинга устарела: пересоберите интерфейс")
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db_path.name != "domovoy.db":
                city = (Path(data_dir) / "domovoy.db").resolve().as_uri() + "?mode=ro"
                db.execute("ATTACH DATABASE ? AS city", [city])
            data = json.dumps(report_data(db), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        # данные остаются текстом, даже если в названии организации окажется разметка
        return J({"html": html.replace(DATA_TAG, DATA_TAG.replace(">null<", ">" + data.replace("<", "\\u003c") + "<"))})
