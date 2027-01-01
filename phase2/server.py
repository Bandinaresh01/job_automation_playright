import os
from pathlib import Path
from secrets import token_hex

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .profile import Candidate, extract
from .store import Conflict, Store

template = Environment(
    loader=FileSystemLoader(Path(__file__).parent), autoescape=True
).get_template("review.html")


def default_directory():
    root = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share"))
        / "CareerConnect"
    )
    return root


def create_app(directory=None):
    root = directory or default_directory()
    store = Store(root / "candidate.sqlite3")
    token = token_hex(32)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def local(request, next_handler):
        if request.method == "POST":
            size = request.headers.get("content-length", "")
            if not size.isdigit() or len(size) > 8 or int(size) > 12000000:
                return HTMLResponse("Upload too large or missing size.", 413)
        response = await next_handler(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"
        )
        return response

    @app.get("/")
    def index():
        return HTMLResponse(template.render(row=store.latest(), token=token))

    @app.post("/{action}")
    async def change(action: str, request: Request):
        async with request.form(max_files=2, max_fields=25) as form:
            if form.get("token") != token:
                return HTMLResponse("Refresh the profile page.", 403)
            try:
                revision = int(form.get("revision", ""))
                current = await run_in_threadpool(store.latest)
                if revision != (current.revision if current else 0):
                    raise Conflict
                if action == "import":
                    pdf = form.get("pdf")
                    tex = form.get("tex")
                    if (
                        not getattr(pdf, "filename", "").lower().endswith(".pdf")
                        or pdf.size > 10000000
                    ):
                        raise ValueError("Choose a PDF up to 10 MB.")
                    raw = await pdf.read()
                    latex = None
                    if getattr(tex, "filename", ""):
                        if (
                            not tex.filename.lower().endswith(".tex")
                            or not 0 < tex.size <= 1000000
                        ):
                            raise ValueError("Choose a .tex file up to 1 MB.")
                        latex = await tex.read()
                    source, candidate = await run_in_threadpool(extract, raw)
                    await run_in_threadpool(
                        store.save,
                        revision,
                        candidate,
                        upload={"pdf": raw, "template": latex, "source": source},
                    )
                elif action == "edit" and current:
                    values = {
                        k: v
                        for k, v in form.items()
                        if k not in {"token", "revision", "approve"}
                    }
                    values.setdefault(
                        "achievements", current.fields.get("achievements", "")
                    )
                    if set(values) != set(Candidate.model_fields):
                        raise ValueError("Incomplete form.")
                    candidate = Candidate(**values)
                    await run_in_threadpool(
                        store.save, revision, candidate, form.get("approve") == "yes"
                    )
                else:
                    return HTMLResponse("Unknown action.", 404)
            except Conflict:
                return HTMLResponse("Profile changed. Reload before editing.", 409)
            except ValidationError:
                return HTMLResponse(
                    "Invalid fields. Limit each to 20,000 characters.", 422
                )
            except (ValueError, TypeError) as error:
                message = (
                    str(error)
                    if type(error) is ValueError
                    and str(error).startswith(
                        (
                            "Choose ",
                            "Enter ",
                            "Use ",
                            "Select ",
                            "Too much ",
                            "Incomplete ",
                        )
                    )
                    else "Check the submitted fields."
                )
                return HTMLResponse(
                    template.render(
                        row=current,
                        token=token,
                        error=message,
                        edits=dict(form) if action == "edit" else None,
                    ),
                    422,
                )
        return RedirectResponse("/", 303)

    @app.get("/verified")
    def verified():
        candidate = store.verified_candidate()
        if candidate is None:
            return JSONResponse({"detail": "Review required"}, 409)
        return candidate.model_dump(exclude_defaults=True)

    return app
