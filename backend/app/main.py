import asyncio
import logging
from contextlib import suppress
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.api.v1 import router as v1
from app.core.config import Settings
from app.db import open_database

logger = logging.getLogger("vellamai")


def create_app(config: Settings | None = None) -> FastAPI:
    settings = config or Settings.load()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logger.setLevel(settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        database = open_database(settings)
        application.state.db = database
        task = None
        application.state.weather = {"enabled": False}
        try:
            database.ready()
            if settings.mode == "demo" and settings.hackathon_mode:
                from app.intelligence.weather_feed import initial_status, poll
                application.state.weather = initial_status(database)
                task = asyncio.create_task(poll(application))
            logger.info("startup database=%s", settings.mode)
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            database.close()

    api = FastAPI(title="AQUASENTINAL", version="1.0.0", description="Operational flood reporting, intelligence records and human-authorized rescue coordination. For v1 mutations send X-Vellamai-Request: 1; protected routes require the session cookie.", lifespan=lifespan)
    api.state.settings = settings
    if settings.mode == "demo":
        api.include_router(router, prefix="/api")
    else:
        from app.api.routes import live, ready
        api.add_api_route("/api/health/live", live, methods=["GET"])
        api.add_api_route("/api/health/ready", ready, methods=["GET"])
    api.include_router(v1, prefix="/api")

    @api.get("/api/v1/weather-feed", tags=["Weather monitoring"])
    def weather_feed(request: Request):
        return request.app.state.weather

    @api.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Invalid request", "fields": [
            list(item["loc"]) for item in exc.errors()
        ]}, status_code=422)

    @api.middleware("http")
    async def log_request(request: Request, call_next):
        request_id = uuid4().hex
        start = time.monotonic()
        try:
            if (request.url.path.startswith("/api/v1/") and request.method not in {"GET","HEAD","OPTIONS"}
                and request.headers.get("X-Vellamai-Request") != "1"):
                response = JSONResponse({"detail":"Required request header missing"},status_code=403)
            else:
                response = await call_next(request)
        except Exception as exc:
            logger.error("request_id=%s error=%s", request_id, type(exc).__name__)
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = "no-store"
        logger.info("request_id=%s method=%s route=%s status=%s duration_ms=%.1f",
                    request_id, request.method, getattr(request.scope.get("route"), "path", "-"),
                    response.status_code, (time.monotonic() - start) * 1000)
        return response

    def openapi_schema():
        if api.openapi_schema:
            return api.openapi_schema
        schema=get_openapi(title=api.title,version=api.version,description=api.description,routes=api.routes)
        schema.setdefault("components",{}).setdefault("securitySchemes",{})["SessionCookie"]={
            "type":"apiKey","in":"cookie","name":"vellamai_session"
        }
        public_reads={"/weather-feed","/risk-zones","/observations","/predictions","/notifications","/geo/search","/geo/rainfall","/geo/terrain","/geo/waterways","/geo/zones","/risk/status","/risk/model-metrics","/risk/assessments","/risk/zones/{zone_id}/analysis","/agents/catalog","/realtime/status"}
        public_writes={"/auth/login","/auth/register","/auth/logout","/reports","/risk/predict","/offline/sync"}
        for path,methods in schema["paths"].items():
            if not path.startswith("/api/v1"):
                continue
            suffix=path[len("/api/v1"):]
            for method,operation in methods.items():
                if method not in {"get","post","patch","put","delete"}:
                    continue
                if method!="get":
                    operation.setdefault("parameters",[]).append({
                        "name":"X-Vellamai-Request","in":"header","required":True,
                        "schema":{"type":"string","default":"1","enum":["1"]}
                    })
                if not ((method=="get" and suffix in public_reads) or
                        (method=="post" and suffix in public_writes)):
                    operation["security"]=[{"SessionCookie":[]}]
                    operation["responses"].setdefault("401",{"description":"Authentication required"})
                    operation["responses"].setdefault("403",{"description":"Role or scope denied"})
                operation["responses"].setdefault("409",{"description":"Conflict or invalid state transition"})
        api.openapi_schema=schema
        return schema

    api.openapi=openapi_schema

    # In single-container production deploys (e.g., Render), serve built SPA on same origin.
    from pathlib import Path
    from fastapi.staticfiles import StaticFiles
    spa_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if spa_dist.is_dir():
        api.mount("/", StaticFiles(directory=str(spa_dist), html=True), name="spa")

    return api


app = create_app()
