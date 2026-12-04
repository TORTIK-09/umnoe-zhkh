"""The shared queue for requests outside housing supervision."""

from fastapi import Body, Query, Request
from sqlalchemy import text

from domovoy.real import redirect, tasks


def register(app, ctx) -> None:
    @app.get("/api/real/tasks/out-of-scope")
    def out_of_scope(request: Request, municipality: str = Query("", max_length=160),
                     q: str = Query("", max_length=200), limit: int = Query(50, ge=1, le=500),
                     offset: int = Query(0, ge=0)):
        ctx.require_user(request, ctx.STAFF)

        def run(con, today):
            if con.execute(text(
                "SELECT 1 FROM t_tasks WHERE status='review' AND out_of_scope=1 AND redirect_until < :today LIMIT 1"
            ), {"today": tasks.iso(today)}).first():
                tasks.tick(con, today)
            rows = con.execute(text(
                "SELECT task_id, appeal_id, address, municipality, group_code, created_at, redirect_until "
                "FROM t_tasks WHERE status='review' AND out_of_scope=1 AND assignee_id IS NULL "
                "ORDER BY redirect_until, task_id"
            )).mappings()
            needle = q.strip().casefold()
            municipalities = set()
            items = []
            for row in rows:
                district = row["municipality"]
                if district:
                    municipalities.add(district)
                if municipality and district != municipality:
                    continue
                address = row["address"] or "Адрес не указан"
                group_name = tasks.group_name(row["group_code"])
                searchable = f'{address} {group_name} {row["appeal_id"]}'.casefold()
                if needle not in searchable:
                    continue
                until = redirect.deadline(row)
                items.append({
                    "task_id": row["task_id"], "appeal_id": row["appeal_id"],
                    "municipality": district, "address": address, "group_name": group_name,
                    "created_at": row["created_at"], "days_left": (until - today).days,
                })
            return ctx.J({
                "today": tasks.iso(today), "total": len(items), "items": items[offset:offset + limit],
                "municipalities": sorted(municipalities),
            })

        return ctx.write(run)

    @app.post("/api/real/tasks/scope")
    def scope(request: Request, ids: list[int] = Body(..., max_length=10_000), out_of_scope: bool = Body(...)):
        # Returning a request to the general list is safe for inspectors; marking it out of scope stays with administrators.
        user = ctx.require_user(request, ctx.ADMINS if out_of_scope else ctx.STAFF)
        return ctx.write(lambda con, today: ctx.J({
            "ok": True, "changed": redirect.change_scope(con, ids, out_of_scope, today, int(user["user_id"])),
        }))

    @app.get("/api/real/tasks/{task_id}/redirect-draft")
    def draft(request: Request, task_id: int):
        ctx.require_user(request, ctx.STAFF)

        def run(con, today):
            task = redirect.open_task(con, task_id)
            source = con.execute(text("SELECT text FROM appeals WHERE appeal_id=:id"),
                                 {"id": task["appeal_id"]}).scalar() or ""
            result = ctx.J({
                "applicant_email": task["applicant_email"], "description": source,
                "days_left": (redirect.deadline(task) - today).days,
                **redirect.drafts(task, source),
            })
            result.headers["Cache-Control"] = "no-store"
            return result

        # The shared write wrapper translates TaskError and serializes access with redirects.
        return ctx.write(run)

    @app.post("/api/real/tasks/{task_id}/applicant-email")
    def applicant_email(request: Request, task_id: int, applicant_email: str = Body(..., embed=True, max_length=300)):
        user = ctx.require_user(request, ctx.STAFF)
        ctx.write(lambda con, today: redirect.save_email(con, task_id, applicant_email, today, int(user["user_id"])))
        return ctx.J({"ok": True})

    @app.post("/api/real/tasks/{task_id}/redirected")
    def redirected(request: Request, task_id: int, notice_text: str | None = Body(None, max_length=8000),
                   without_notice: bool = Body(False), to_note: str = Body("", max_length=300),
                   expected_email: str | None = Body(None, max_length=254)):
        user = ctx.require_user(request, ctx.STAFF)
        queued = ctx.write(lambda con, today: redirect.record_redirect(
            con, task_id, today, int(user["user_id"]), notice_text, without_notice, to_note, expected_email,
        ))
        return ctx.J({"ok": True, "notice_queued": queued})
