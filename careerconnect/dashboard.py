import json
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from phase2.server import create_app, default_directory
from phase2.store import Store

from .jobs import Queue, tracker, workbook
from .worker import rules, run

WEB = Path(__file__).resolve().parents[1] / "web"


def create(directory=None):
    root = directory or default_directory()
    app = create_app(root)
    store = Store(root / "candidate.sqlite3")
    q = Queue(root)

    @asynccontextmanager
    async def lifespan(app):
        stop = threading.Event()
        worker = threading.Thread(target=run, args=(root, stop), daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join(8)

    app.router.lifespan_context = lifespan

    @app.get("/dashboard")
    def dashboard():
        return HTMLResponse(
            '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>CareerConnect</title><link rel=stylesheet href="/ui/style.css"><div id="root"></div><script defer src="/ui/app.js"></script>'
        )

    @app.get("/ui/{name}")
    def ui(name: str):
        if name not in ("app.js", "style.css"):
            raise HTTPException(404)
        return FileResponse(WEB / name)

    @app.get("/state")
    def state():
        latest = store.latest()
        jobs = []
        config = rules(root)
        for row in q.rows():
            data = json.loads(row.pop("payload"))
            row["analysis"] = json.loads(row["analysis"])
            rule = config.get(data["url"], {})
            valid = bool(
                latest
                and latest.verified
                and rule.get("revision") == latest.revision
                and rule.get("job_id") == data["job_id"]
            )
            row["analysis"]["eligible"] = valid and rule.get("eligible") is True
            row["automatic"] = (
                row["analysis"]["eligible"]
                and rule.get("auto_submit") is True
                and rule.get("open") is True
            )
            row["resume"] = bool(row["resume"])
            row["evidence"] = bool(row["evidence"])
            jobs.append({**data, **row})
        return dict(
            jobs=jobs,
            leads=[
                {**json.loads(r["payload"]), "number": r["id"]}
                for r in q.rows(
                    "select id,payload from leads where job is null order by id"
                )
            ],
            worker=q.state(),
            profile=latest.revision if latest and latest.verified else None,
            logs=q.rows("select * from events order by id desc limit 250"),
            ai=os.getenv("CC_AI", "off"),
            artifacts=q.rows(
                "select rowid as number,job,revision from resumes order by rowid desc"
            ),
            allowed=len(config),
        )

    @app.get("/pdf/{number}")
    def pdf(number: int):
        rows = q.rows("select path from resumes where rowid=?", (number,))
        if not rows:
            raise HTTPException(404)
        return FileResponse(rows[0]["path"], media_type="application/pdf")

    @app.get("/excel/{kind}")
    def excel(kind: str):
        data = (
            []
            if kind == "template"
            else [
                {
                    **json.loads(r["payload"]),
                    **{
                        k: r[k]
                        for k in ("status", "attempts", "note", "submitted", "receipt")
                    },
                }
                for r in q.rows()
            ]
        )
        return Response(
            workbook(data),
            headers={
                "Content-Disposition": f'attachment; filename="careerconnect-{kind}.xlsx"'
            },
        )

    @app.post("/api/{action}")
    def api(action: str, request: Request):
        if request.headers.get("x-careerconnect") != "local":
            raise HTTPException(403)
        try:
            data = request.state.payload
            if action == "lookup":
                from .lookup import enrich

                try:
                    return enrich(q, data)
                except (KeyError, TypeError, ValueError):
                    raise HTTPException(
                        422, "Use a public HTTPS posting link without login tokens."
                    ) from None
            if action == "import":
                if q.state() == "running":
                    raise HTTPException(
                        409, "Pause the worker before importing a tracker."
                    )
                try:
                    rows = tracker(data)
                except Exception:
                    raise HTTPException(
                        422,
                        "Check the first sheet for duplicate headers or an invalid .xlsx file.",
                    ) from None
                if not rows:
                    raise HTTPException(422, "No job rows found on the first sheet.")
                return q.add(rows)
            if action == "complete":
                import sqlite3

                try:
                    return q.complete(int(data["number"]), data)
                except sqlite3.IntegrityError:
                    raise HTTPException(
                        409, "That job ID or URL is already queued."
                    ) from None
                except ValueError:
                    raise HTTPException(
                        422,
                        "Pause the worker and check posting history, official URL, job ID and description.",
                    ) from None
            if action == "add":
                return q.add([data])
            if action in ("start", "stop", "pause", "resume", "retry"):
                return {"changed": q.command(action)}
            if action == "requeue":
                return {"changed": q.requeue(data["id"])}
            if action == "approve":
                with q.db() as db:
                    n = db.execute(
                        """update jobs set note='Approved once' where id=? and revision=? and resume=(select path from resumes where rowid=?) and status='READY_TO_SUBMIT'""",
                        (data["id"], data["revision"], data["number"]),
                    ).rowcount
                if not n:
                    raise HTTPException(409)
                return {"approved": True}
            from .sources import handle

            return handle(q, action, data)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                422, "Check input, source and local credentials"
            ) from None

    @app.middleware("http")
    async def payload(request, call_next):
        if request.url.path.startswith("/api/") and request.method == "POST":
            if request.headers.get("x-careerconnect") != "local":
                return Response(status_code=403)
            size = request.headers.get("content-length", "")
            if not size.isdigit() or len(size) > 8 or int(size) > 10000000:
                return Response(status_code=413)
            try:
                request.state.payload = (
                    await request.body()
                    if request.url.path == "/api/import"
                    else await request.json()
                )
            except ValueError:
                return Response(status_code=400)
        result = await call_next(request)
        if request.url.path == "/dashboard":
            result.headers["Content-Security-Policy"] = (
                "default-src 'self'; frame-ancestors 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'"
            )
        return result

    return app
