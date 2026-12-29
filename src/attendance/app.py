"""Builds the web app."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from attendance import __version__
from attendance.api import admin, attendance, auth, kiosk, people
from attendance.config import Config
from attendance.services import Services

STATIC = Path(__file__).parent / "static"
CSP = (
    "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


def create_app(config: Config | None = None, services: Services | None = None) -> FastAPI:
    services = services or Services(config or Config())

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        services.start()
        yield
        services.stop()

    app = FastAPI(
        title="Attendance",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.services = services

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Another website must not be able to make a signed-in browser change anything here.
        origin = request.headers.get("origin")
        changes = request.method not in ("GET", "HEAD", "OPTIONS")
        if changes and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Request from another site refused."}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = CSP
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError):
        """One readable sentence instead of FastAPI's list of objects."""
        first = error.errors()[0]
        field = str(first["loc"][-1]).replace("_", " ").capitalize()
        message = first["msg"].removeprefix("Value error, ")
        custom = first["type"] == "value_error"
        return JSONResponse({"detail": message if custom else f"{field}: {message}"}, 422)

    for module in (auth, people, attendance, admin, kiosk):
        app.include_router(module.router)

    if (STATIC / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        if path in ("favicon.svg", "manifest.webmanifest"):
            return FileResponse(STATIC / path)
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    return app
