from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import analytics, inference, ingest, security
from app.db import engine

app = FastAPI(title="Activation AI", docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (security, ingest, analytics, inference):
    app.include_router(module.router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def invalid_request(_, exc):
    return JSONResponse(status_code=422, content={"detail": "Проверьте формат и допустимые значения полей",
                                                "fields": [list(error["loc"]) for error in exc.errors()]})


@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}
