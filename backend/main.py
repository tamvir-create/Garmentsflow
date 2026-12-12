"""FastAPI application.

* ``/api/*``  -> forwarded to the dispatcher (backend/api/dispatcher.py)
* ``/ui/*``   -> the HTML/CSS/JavaScript frontend (frontend/ folder)
* ``/static`` -> images (static/ folder)
* ``/``       -> frontend/index.html
"""


import json

from backend.api.dispatcher import dispatch, dumps
from backend.api.http_common import SECURITY_HEADERS
from backend.api.registry import UploadedFile
from backend.core.config import resource_dir
from backend.core.db import Database
from backend.services.auth_service import COOKIE_NAME


def create_app(db: Database):
    from fastapi import FastAPI, Request
    from fastapi.responses import FileResponse, Response
    from fastapi.staticfiles import StaticFiles
    from starlette.concurrency import run_in_threadpool

    root = resource_dir()
    app = FastAPI(title="GARMENT FLOW", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers[key] = value
        if not request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-cache"   # always load the newest frontend files
        return response

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
    async def api(path: str, request: Request):
        body, files = {}, {}
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            raw = await request.body()
            if raw:
                try:
                    body = json.loads(raw)
                except ValueError:
                    return Response(dumps({"error": {"message": "The request body is not valid JSON.", "details": []}}),
                                    status_code=400, media_type="application/json")
        elif content_type.startswith("multipart/form-data"):
            form = await request.form()
            for key, value in form.multi_items():
                if hasattr(value, "filename"):
                    files[key] = UploadedFile(value.filename or "upload.xlsx", await value.read())
                else:
                    body[key] = value
        result = await run_in_threadpool(dispatch, db, request.method, "/" + path, dict(request.query_params),
                                         dict(request.headers), dict(request.cookies), body, files)
        response = Response(content=result.content, status_code=result.status, media_type=result.content_type,
                            headers=result.headers)
        if result.set_session:
            token, max_age = result.set_session
            response.set_cookie(COOKIE_NAME, token, max_age=max_age, httponly=True, samesite="strict", path="/")
        if result.clear_session:
            response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(root / "frontend" / "index.html")

    app.mount("/ui", StaticFiles(directory=root / "frontend"), name="ui")
    app.mount("/static", StaticFiles(directory=root / "static"), name="static")
    return app
